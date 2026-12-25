#!/usr/bin/env python3
"""Looks for memory and linear addresses that the driver does not free.

    ~/sw/86box/tools/vmnet.sh exec uv run --project bridge python \\
        tools/memleak_run.py --guest ADDRESS (--hours HOURS | --loads COUNT)

With --hours the daemon must have loaded the driver, with PhysMem=1. The
tool calls the memory commands with random addresses and lengths until the
time is over: three of four calls read RAM or ROM, the others read memory
of the system, write to the 16 bytes at 4F0h that the BIOS reserves for
programs, or ask for device memory without the flag, which the driver
refuses.

With --loads the daemon must run with Driver=0, and MCP9X.VXD must be in the
directory of the daemon. VXDLOAD.EXE then loads and unloads it in two halves
of COUNT // 2, so COUNT must be even.

Before, after and in between (with --hours every --every minutes, with
--loads after the first half) VXDLOAD.EXE loads
the probe driver MCPPROBE.VXD and prints its counts of pages and the
address of a reservation that the probe makes and gives back
(src/fixtures/mcpprobe.h). The first reading is not compared: the first
load of a driver takes memory that Windows keeps.

The exit status is 0 when the reservation had the same address in all the
readings after the first one, and the numbers of locked and of committed
pages grew by at most --pages; it is 1 otherwise.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import random
import re
import sys
import time
from collections import Counter
from pathlib import Path

from deploy import read_file, write_file
from mcp9x_bridge import hwmsg, procmsg, proto
from mcp9x_bridge.client import GuestClient
from mcp9x_bridge.errors import GuestError

ROOT = Path(__file__).resolve().parents[1]
CODEC = "cp1252"
SHARING_VIOLATION = 32
DIR = "C:\\MCP9X\\"
OUT = DIR + "VXDLOAD.TXT"
FREE_AREA = 0x4F0
VIDEO = 0xA0000
ROM = 0xF0000
MEGABYTE = 0x100000
# The VMM has its code from this linear address on.
KERNEL = 0xC0001000
LONGEST = 0x10000
STARTED = time.monotonic()
MEMORY = re.compile(
    r"locked (\d+), committed (\d+), reservation at ([0-9A-F]{8})", re.ASCII
)


def say(text: str) -> None:
    print(f"{time.monotonic() - STARTED:8.1f} s  {text}", flush=True)


class Trial:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.random = random.Random(args.seed)
        self.client = GuestClient(
            args.guest, proto.TCP_PORT, args.secret.encode(), connect_timeout=5.0
        )
        self.readings: list[tuple[int, int, str]] = []
        self.counts: Counter[str] = Counter()
        self.top = 0

    async def vxdload(self, names: str, seconds: float) -> list[str]:
        """Runs VXDLOAD.EXE and returns the lines that it wrote."""
        # VXDLOAD.EXE writes "done" before it closes the file, so the file of
        # the last run can still be open.
        for attempt in range(20):
            try:
                await write_file(self.client, OUT, b"")
                break
            except GuestError as error:
                if error.code != SHARING_VIOLATION or attempt == 19:
                    raise
                await asyncio.sleep(0.1)
        payload = procmsg.pack_proc_exec(
            0, 0, 1, f"{DIR}VXDLOAD.EXE {OUT} {names}", "", CODEC
        )
        await self.client.request(proto.PROC_EXEC, payload)
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            await asyncio.sleep(1)
            try:
                lines = (await read_file(self.client, OUT)).decode(CODEC).splitlines()
            except GuestError:
                continue
            if lines and lines[-1] == "done":
                return lines[:-1]
        raise SystemExit("VXDLOAD.EXE did not end in time")

    async def reading(self) -> None:
        (line,) = await self.vxdload("?", 60)
        say(line)
        found = MEMORY.search(line)
        if found is None:
            raise SystemExit("the probe driver did not answer")
        self.readings.append((int(found[1]), int(found[2]), found[3]))

    async def call(self) -> None:
        rnd = self.random
        kind = rnd.randrange(20)
        length = rnd.choice((1, 2, 4, 64, 256, 4096, rnd.randrange(1, LONGEST)))
        if kind < 15:
            low, high = rnd.choice(((0, VIDEO), (ROM, MEGABYTE), (0x110000, self.top)))
            address = rnd.randrange(low, high - length)
            name = "read"
            request = hwmsg.pack_phys_read(address, length, device=False)
            command = proto.HW_PHYS_READ
        elif kind < 17:
            name = "system"
            address = KERNEL + rnd.randrange(0x2000000)
            request = hwmsg.pack_kern_read(address, length)
            command = proto.HW_KERN_READ
        elif kind < 19:
            name = "write"
            request = hwmsg.pack_phys_write(FREE_AREA, rnd.randbytes(16))
            command = proto.HW_PHYS_WRITE
        else:
            name = "refused"
            request = hwmsg.pack_phys_read(VIDEO, length, device=False)
            command = proto.HW_PHYS_READ
        try:
            await self.client.request(command, request)
        except GuestError as error:
            if error.status != proto.E_VXD:
                raise
            name += f" {error.code}"
        self.counts[name] += 1

    async def soak(self) -> None:
        session = await self.client.connect()
        if not session.caps & proto.CAP_HW_PHYSMEM:
            raise SystemExit("the hello has no CAP_HW_PHYSMEM")
        # The highest address of the RAM: the memory manager knows no page
        # above it, so the driver refuses a read there.
        low, high = 2, 4096
        while high - low > 1:
            middle = (low + high) // 2
            try:
                await self.client.request(
                    proto.HW_PHYS_READ,
                    hwmsg.pack_phys_read(middle * MEGABYTE - 4096, 1, device=False),
                )
                low = middle
            except GuestError as error:
                if error.status != proto.E_VXD:
                    raise
                high = middle
        self.top = low * MEGABYTE
        say(f"RAM up to {self.top:08X}")
        saved = hwmsg.parse_memory(
            await self.client.request(
                proto.HW_PHYS_READ, hwmsg.pack_phys_read(FREE_AREA, 16, device=False)
            ),
            16,
        )
        end = time.monotonic() + self.args.hours * 3600
        while time.monotonic() < end:
            stop = min(end, time.monotonic() + self.args.every * 60)
            began, calls = time.monotonic(), self.counts.total()
            while time.monotonic() < stop:
                await self.call()
            took, calls = time.monotonic() - began, self.counts.total() - calls
            say(f"{calls} calls, {took / calls * 1000:.2f} ms each; {self.counts}")
            await self.reading()
        await self.client.request(
            proto.HW_PHYS_WRITE, hwmsg.pack_phys_write(FREE_AREA, saved)
        )

    async def loads(self) -> None:
        session = await self.client.connect()
        if session.caps & proto.CAP_VXD_DYNAMIC:
            raise SystemExit("the daemon has loaded the driver; it must run Driver=0")
        half = self.args.loads // 2
        for _ in range(2):
            for line in await self.vxdload(f"MCP9X*{half}", 60 + half):
                say(line)
            await self.reading()

    async def run(self) -> int:
        await self.client.connect()
        for name in ("VXDLOAD.EXE", "MCPPROBE.VXD"):
            data = (ROOT / "build/fixtures" / name).read_bytes()
            await write_file(self.client, DIR + name, data)
        await self.reading()
        await self.reading()
        await (self.soak() if self.args.hours else self.loads())
        locked, committed, places = zip(*self.readings[1:], strict=True)
        grown = locked[-1] - locked[0], committed[-1] - committed[0]
        good = len(set(places)) == 1 and max(grown) <= self.args.pages
        say(
            f"{'as expected' if good else 'NOT AS EXPECTED'}: "
            f"{len(set(places))} address(es) of the reservation, "
            f"locked pages {grown[0]:+d}, committed pages {grown[1]:+d}"
        )
        return 0 if good else 1


async def main_async(args: argparse.Namespace) -> int:
    trial = Trial(args)
    try:
        return await trial.run()
    finally:
        await trial.client.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("--guest", required=True, metavar="ADDRESS")
    parser.add_argument("--secret", default="test-secret")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--every", type=float, default=10, metavar="MINUTES")
    parser.add_argument("--pages", type=int, default=64)
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("--hours", type=float)
    what.add_argument("--loads", type=int, metavar="COUNT")
    logging.getLogger("mcp9x_bridge").setLevel(logging.ERROR)
    args = parser.parse_args()
    if args.loads is not None and (args.loads < 2 or args.loads % 2):
        parser.error("--loads needs an even number, 2 or more")
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    sys.exit(main())
