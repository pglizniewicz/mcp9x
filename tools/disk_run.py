#!/usr/bin/env python3
"""Compares the disk commands of the driver with the images of the disks.

    ~/sw/86box/tools/vmnet.sh exec uv run --project bridge python \\
        tools/disk_run.py --guest ADDRESS --image IMAGE [--image IMAGE]

The guest runs a daemon with Driver=1 that has loaded the driver. The images
are the raw files of its hard disks, in the order of the disks. The emulator
writes a sector to the image before it reports the end of the write to the
guest, so the image has what the disk has. The tool writes no sector; in step 4
Windows copies files to D:, so use a guest whose state is restored after the
run.

Steps:

1. The size of each disk is compared with the size of its image.
2. Ranges at random sectors and at the ends of each disk. The image is read
   before and after the daemon; the answer must be equal to one of the two.
   A range that Windows changes in between is read up to four times.
3. A read of sectors past the end is refused quickly.
4. The same as step 2 while Windows copies files to D:, for the sectors that
   the copy does not change, and for all others with four attempts.
5. Repetition: many short reads; the time of a read must not grow.

In the steps 2 to 5 a second task sends SYS_PING; the tool prints the longest time
without an answer. The exit status is 0 when every reading was as expected,
and 1 otherwise.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import random
import sys
import time
from pathlib import Path

from mcp9x_bridge import fsmsg, hwmsg, procmsg, proto
from mcp9x_bridge.client import GuestClient
from mcp9x_bridge.errors import GuestError

CODEC = "cp1252"
SECTOR = 512
ATTEMPTS = 4
# The most sectors of one HW_DISK_READ.
PART = 64
STARTED = time.monotonic()


def say(text: str) -> None:
    print(f"{time.monotonic() - STARTED:7.1f} s  {text}", flush=True)


class Trial:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.failed = 0
        self.random = random.Random(args.seed)
        self.images = [Path(name) for name in args.image]
        self.sizes: list[int] = []
        # The longest time of a SYS_PING since the last step, in seconds.
        self.slowest = 0.0
        self.client = GuestClient(
            args.guest,
            proto.TCP_PORT,
            args.secret.encode(),
            connect_timeout=5.0,
            request_timeout_ms=60000,
        )

    def expect(self, what: str, good: bool) -> None:
        self.failed += not good
        say(f"  {'as expected' if good else 'NOT AS EXPECTED'}: {what}")

    def image(self, disk: int, lba: int, count: int) -> bytes:
        with open(self.images[disk], "rb") as file:
            file.seek(lba * SECTOR)
            return file.read(count * SECTOR)

    def with_data(self, disk: int, size: int) -> list[int]:
        """The first sectors of the parts of an image that are not empty."""
        empty = bytes(PART * SECTOR)
        with open(self.images[disk], "rb") as file:
            parts = range(0, size - 2 * PART, PART)
            return [lba for lba in parts if file.read(len(empty)) != empty]

    async def read(self, disk: int, lba: int, count: int) -> bytes:
        answer = await self.client.request(
            proto.HW_DISK_READ, hwmsg.pack_disk_read(disk, lba, count, False)
        )
        return hwmsg.parse_memory(answer, count * SECTOR)

    async def error(self, disk: int, lba: int, count: int) -> int:
        """The code of the driver for a read that must fail; 0 when it
        succeeds."""
        try:
            await self.read(disk, lba, count)
        except GuestError as error:
            if error.status != proto.E_VXD:
                raise
            return error.code
        return 0

    async def same(self, disk: int, lba: int, count: int) -> int:
        """The attempt in which the answer was equal to the image; 0 for
        none."""
        for attempt in range(1, ATTEMPTS + 1):
            before = self.image(disk, lba, count)
            answer = await self.read(disk, lba, count)
            if answer in (before, self.image(disk, lba, count)):
                return attempt
        return 0

    async def pings(self) -> None:
        while True:
            began = time.monotonic()
            await self.client.ping(b"disk")
            self.slowest = max(self.slowest, time.monotonic() - began)
            await asyncio.sleep(0.1)

    def say_pings(self) -> None:
        say(f"  the longest answer to SYS_PING: {self.slowest * 1000:.0f} ms")
        self.slowest = 0.0

    async def info(self) -> None:
        say("step 1: the disks")
        for disk, path in enumerate(self.images):
            answer = await self.client.request(
                proto.HW_DISK_INFO, hwmsg.pack_disk_info(disk)
            )
            found = hwmsg.parse_disk_info(answer)
            real = path.stat().st_size // SECTOR
            say(f"  disk {disk}: {found}; the image has {real} sectors")
            self.sizes.append(found.sectors)
            # A BIOS can count whole cylinders of its own geometry only, and
            # it can leave the last one out.
            cylinder = found.heads * found.per_track
            whole = real // cylinder * cylinder
            self.expect(
                f"{real - found.sectors} sectors less than the image",
                found.sectors in (real, whole, whole - cylinder),
            )
            self.expect("the number of disks", found.disks == len(self.images))
        self.expect(
            "a disk that does not exist: code 20",
            await self.error(len(self.images), 0, 1) == 20,
        )

    async def places(self, number: int) -> None:
        for disk, size in enumerate(self.sizes):
            ranges = [(0, 1), (0, PART), (size - 1, 1), (size - PART, PART)]
            used = self.with_data(disk, size)
            for i in range(number):
                count = self.random.choice((1, 2, 6, 7, 8, 13, 63, PART))
                lba = self.random.randrange(size - count)
                # A read of an empty range cannot show a wrong address, so
                # every second range has data in the image.
                while i % 2 and not any(self.image(disk, lba, count)):
                    lba = self.random.choice(used) + self.random.randrange(PART)
                ranges.append((lba, count))
            began = time.monotonic()
            result = [0] * (ATTEMPTS + 1)
            full = 0
            for lba, count in ranges:
                full += any(self.image(disk, lba, count))
                attempt = await self.same(disk, lba, count)
                result[attempt] += 1
                if not attempt:
                    say(f"    differs every time: sector {lba}, {count} sectors")
            total = sum(count for _, count in ranges)
            took = time.monotonic() - began
            say(
                f"  disk {disk}: {len(ranges)} ranges, {total * SECTOR // 1024} KB "
                f"in {took:.1f} s; equal in the attempt 1 to {ATTEMPTS}: {result[1:]}"
            )
            self.expect(f"{result[0]} ranges differ every time", result[0] == 0)
            self.expect(f"{full} ranges have data in the image", full >= number // 2)
        self.say_pings()

    async def past_the_end(self) -> None:
        say("step 3: past the end")
        for disk, size in enumerate(self.sizes):
            for lba, count in ((size, 1), (size - 3, 7), (0x0FFFFFFF, 1)):
                began = time.monotonic()
                code = await self.error(disk, lba, count)
                took = time.monotonic() - began
                self.expect(
                    f"disk {disk}, sector {lba}, {count} sectors: "
                    f"code {code} after {took * 1000:.0f} ms",
                    code == 27 and took < 2,
                )
        self.say_pings()

    async def traffic(self) -> None:
        say("step 4: during a copy of files to D:")
        target = "D:\\MCP9XRUN"
        with contextlib.suppress(GuestError):
            await self.client.request(proto.FS_MKDIR, fsmsg.pack_path(target, CODEC))
        source = str((await self.client.sysinfo())["windows_dir"])
        command = f"command.com /c copy /b {source}\\*.* {target}"
        payload = procmsg.pack_proc_exec(0, 0, 1, command, "", CODEC)
        await self.client.request(proto.PROC_EXEC, payload)
        first = self.images[-1].stat().st_mtime
        await self.places(60)
        again = self.images[-1].stat().st_mtime
        self.expect("Windows wrote to the last disk during the reads", again > first)

    async def repeat(self) -> None:
        say(f"step 5: {self.args.repeat} reads of a sector")
        times = []
        first = self.image(0, 0, 1)
        for _ in range(self.args.repeat):
            began = time.monotonic()
            answer = await self.read(0, 0, 1)
            times.append(time.monotonic() - began)
            if answer != first:
                self.expect("the same bytes each time", False)
                return
        tenth = max(len(times) // 10, 1)
        start, end = sorted(times[:tenth]), sorted(times[-tenth:])
        say(
            f"  median of the first tenth {start[tenth // 2] * 1000:.1f} ms, "
            f"of the last tenth {end[tenth // 2] * 1000:.1f} ms"
        )
        self.expect(
            "the reads do not become slower",
            end[tenth // 2] < 2 * start[tenth // 2] + 0.001,
        )
        self.say_pings()

    async def run(self) -> None:
        session = await self.client.connect()
        if not session.caps & proto.CAP_HW_DISK:
            raise SystemExit("the hello has no CAP_HW_DISK")
        await self.info()
        pings = asyncio.create_task(self.pings())
        try:
            say("step 2: random ranges")
            await self.places(200)
            await self.past_the_end()
            await self.traffic()
            await self.repeat()
        finally:
            pings.cancel()
        await self.client.ping(b"end")


async def main_async(args: argparse.Namespace) -> int:
    trial = Trial(args)
    try:
        await trial.run()
    finally:
        await trial.client.close()
    say(f"{trial.failed} readings not as expected")
    return 1 if trial.failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("--guest", required=True, metavar="ADDRESS")
    parser.add_argument("--image", required=True, action="append", metavar="FILE")
    parser.add_argument("--secret", default="test-secret")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--repeat", type=int, default=1000, metavar="COUNT")
    logging.getLogger("mcp9x_bridge").setLevel(logging.ERROR)
    return asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
