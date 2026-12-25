#!/usr/bin/env python3
"""Checks the commands HW_DISK_LOCK, HW_DISK_WRITE and HW_DISK_UNLOCK on one guest against the disk images (PLAN.md 4.2.4).

    uv run --project bridge python tools/diskwrite_run.py \\
        --guest 10.0.9.97 --vm win98-p55t2p4-mcp9x --image disk.img --label win98 \\
        --work .cache/diskwrite

The tool runs where the guest is reachable, as tools/wrprobe_run.py does,
whose class ProbeRun it uses. The guest has the daemon with Driver=1 and the
write class sector, and a second hard disk with one volume D: (the image
scratch.img of the VM). Use a guest whose state is restored after the run:
the tool writes sectors of the second disk. With --blank the second disk
has no volume (an image without a partition table), and the tool makes the
steps at the end of this text.

"The image" is a reflink copy of an image file of the VM, made while the
emulator is held. Before the first write of a sector the tool reads sector
0 of both disks through the daemon and compares them with the two images.
When they are not the sectors of these images, or when the two are equal,
the tool ends without a write of a sector. Without --blank it has written
its file on D: through the file commands of the daemon by then.

Steps:

1. WRPROBE asks Windows for the 26 drive letters, and lets the driver ask:
   the answers are the same, and D: is on the second disk. Without a lock a
   write to the second disk is refused, and the image is unchanged. The
   first disk, which Windows runs from, gets no lock, and a write to it is
   refused.
2. A file of D: is in the cache of Windows, with a change that Windows has
   not written. The tool locks the second disk and writes two sectors of the
   file, 130 sectors in a free part of the volume, sector 40 in front of the
   volume, and the last sector that the driver addresses. Each write is compared with the
   image and with a read through the daemon. The tool then reads the file while
   the disk is locked, and prints what the daemon answers.
3. With the lock held by the daemon, WRPROBE, another process, asks the
   driver for a write: the driver refuses it, and the image is unchanged.
   This is the step that a driver without the check of the lock fails.
4. After the unlock the file reads as the image holds it, at once and 8 s
   later, and a write is refused.
5. The daemon holds locks of one kind: no disk lock while a volume is
   locked, and no volume lock while a disk is locked.
6. A lock ends with its session: the next session takes the lock, and the
   log of the daemon has the line of the release.

Steps with --blank:

1. The answers about the drive letters are the same, and no letter is on
   the second disk. Without a lock call the daemon refuses a write.
2. The lock call succeeds. The tool writes the first sector, sector 40,
   130 sectors in the middle and the last sector, and compares each with
   the image and with a read through the daemon.
3. WRPROBE, another process, asks the driver for a write: the driver makes
   it, because Windows has no drive on the disk. The step shows what the
   rule of the driver allows, and fails with a driver that refuses every
   process that does not own a lock.
4. After the unlock the daemon refuses a write.
5. The daemon's record of the lock ends with the session that took the lock.

The exit status is 0 when every reading was as expected, 1 otherwise, and 2
when the disks are not the expected ones or the tool does not find its file
or the free sectors in the image.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import re
import subprocess

from deploy import read_file
from mcp9x_bridge import fsmsg, hwmsg, proto
from mcp9x_bridge.client import GuestClient
from mcp9x_bridge.errors import BridgeError, GuestError
from vxdprobe_run import press_keys, say
from wrprobe_run import FILE, SECTOR, ProbeRun, describe, file_sector, probe_sector

CODEC = "cp1252"
FILE_SECTORS = 64
ERR_NOT_LOCKED = 158
# The sector in front of the first partition that the tool writes.
OUTSIDE = 40
LONG = 130


def tool_sector(tag: int, lba: int) -> bytes:
    """A sector that this tool writes: its tag and its number, then a pattern."""
    head = b"DISKWRT" + bytes([tag]) + b"%08X" % lba
    return head + bytes((3 * i + tag + lba) & 0xFF for i in range(len(head), SECTOR))


def log_of_image(image: str) -> str:
    """The log of the daemon in a copy of the image of C:."""
    # Windows 95 OSR2 and later mark a FAT16 volume as in use while they run.
    done = subprocess.run(
        ["env", "MTOOLS_SKIP_CHECK=1", "mtype", "-i", f"{image}@@32256", "::/MCP9X/MCP9X.LOG"],
        capture_output=True, check=False,
    )  # fmt: skip
    return done.stdout.decode("latin-1")


class WriteRun(ProbeRun):
    def __init__(self, client: GuestClient, args: argparse.Namespace) -> None:
        super().__init__(client, args)
        self.sectors = 0  # of the second disk
        self.disks = 0  # hard disks of the machine
        self.zero_sector = b""  # sector OUTSIDE of the first disk, before the steps

    async def log_text(self) -> str:
        """The log of the daemon: through the daemon, or from the image when the daemon cannot read its open file."""
        try:
            return (await read_file(self.client, self.path("MCP9X.LOG"))).decode("latin-1")
        except BridgeError as error:
            say(f"  the daemon did not read its log ({error}); the tool reads it from the image")
        return log_of_image(str(self.copy(0, "log")))

    async def status_of(self, cmd: int, payload: bytes, timeout_ms: int | None = None) -> tuple[str, int | None, bytes]:
        """The status name, the error value and the payload of one request."""
        try:
            answer = await self.client.request(cmd, payload, timeout_ms=timeout_ms)
        except GuestError as error:
            return error.status_name, error.code, error.payload
        return "OK", None, answer

    async def lock(self, disk: int) -> tuple[str, int | None]:
        status, code, _ = await self.status_of(proto.HW_DISK_LOCK, hwmsg.pack_disk_lock(disk))
        return status, code

    async def unlock(self, disk: int) -> tuple[str, int | None]:
        status, code, _ = await self.status_of(proto.HW_DISK_UNLOCK, hwmsg.pack_disk_lock(disk))
        return status, code

    async def write(self, disk: int, lba: int, data: bytes) -> tuple[str, int | None]:
        """One HW_DISK_WRITE for each 64 sectors; stops at the first that fails."""
        for done in range(0, len(data), 64 * SECTOR):
            part = data[done : done + 64 * SECTOR]
            status, code, _ = await self.status_of(proto.HW_DISK_WRITE, hwmsg.pack_disk_write(disk, lba + done // SECTOR, part))
            if status != "OK":
                return status, code
        return "OK", None

    async def read(self, disk: int, lba: int, count: int) -> bytes:
        data = b""
        for done in range(0, count, 64):
            part = min(64, count - done)
            answer = await self.client.request(proto.HW_DISK_READ, hwmsg.pack_disk_read(disk, lba + done, part, False))
            data += hwmsg.parse_memory(answer, part * SECTOR)
        return data

    def image(self, disk: int, name: str, lba: int, count: int) -> bytes:
        """Sectors of a new copy of an image."""
        with self.copy(disk, name).open("rb") as f:
            f.seek(lba * SECTOR)
            return f.read(count * SECTOR)

    async def file_read(self, offset: int) -> tuple[str, int | None, bytes]:
        status, code, answer = await self.status_of(proto.FS_READ, fsmsg.pack_fs_read(FILE, offset, 24, CODEC))
        return status, code, fsmsg.parse_fs_read(answer)[1] if status == "OK" else b""

    async def written(self, what: str, lba: int, data: bytes) -> None:
        """A write under the lock: the status, the image and a read through the daemon."""
        status, code = await self.write(1, lba, data)
        count = len(data) // SECTOR
        self.expect(f"{what}: the write of {count} sectors at {lba:X}h returns OK (it returns {status} {code})", status == "OK")
        held = self.image(1, "step", lba, count)
        self.expect(f"{what}: the image has the {count} sectors", held == data)
        self.expect(f"{what}: a read through the daemon returns them", await self.read(1, lba, count) == data)

    async def refused(self, what: str, disk: int, lba: int, wanted: str) -> None:
        before = self.image(disk, "step", lba, 1)
        status, code = await self.write(disk, lba, tool_sector(0xEE, lba))
        self.expect(f"{what}: the write to disk {disk} sector {lba:X}h returns {wanted} (it returns {status} {code})", status == wanted)
        self.expect(f"{what}: the image keeps the sector ({describe(before, lba)})", self.image(disk, "step", lba, 1) == before)

    async def drive_letters(self, on_second: bool) -> None:
        """The step kmap of WRPROBE: the driver's answers about the letters, and the unit 81h in them."""
        done = await self.steps(["kmap"], 60)
        lines = (self.out / "wrprobe.txt").read_text().splitlines()
        self.expect("WRPROBE ended", done)
        self.expect("the driver gets the answers about the 26 drive letters that a program gets", "kmap: 0 of 26 drives differ" in lines)
        there = [line[5] for line in lines if re.match(r"kmap [A-Z]: .*; driver carry 0 ax [0-9A-F]{4} length \d+ flags [0-9A-F]{2} unit 81 ", line)]
        if on_second:
            self.expect(f"in the driver's answers D: is on the unit 81h (letters on it: {' '.join(there) or 'none'})", "D" in there)
        else:
            self.expect(f"in the driver's answers no letter is on the unit 81h (letters on it: {' '.join(there) or 'none'})", not there)

    async def no_such_disk(self) -> None:
        """The lock of the first number that is no disk: the daemon asks the driver first, because Windows would give the lock."""
        status, code = await self.lock(self.disks)
        self.expect(f"the lock of disk {self.disks}, which the machine does not have, returns E_VXD 20 (it returns {status} {code})", (status, code) == ("E_VXD", 20))
        if status == "OK":
            say(f"    the tool gives the lock back: {await self.unlock(self.disks)}")

    async def session_end(self, sector: bytes) -> None:
        """The session ends while it holds the lock of disk 1; the next one takes the lock and writes."""
        await self.client.close()
        await asyncio.sleep(1)
        await self.client.connect()
        await self.refused("in the next session", 1, OUTSIDE, "E_DENIED")
        status, code = await self.lock(1)
        self.expect(f"the next session gets the lock of disk 1 (it returns {status} {code})", status == "OK")
        await self.written("in the next session", OUTSIDE, sector)
        status, code = await self.unlock(1)
        self.expect(f"its unlock returns OK (it returns {status} {code})", status == "OK")

    async def log_and_disk_0(self) -> int:
        await asyncio.sleep(3)
        log = await self.log_text()
        self.expect("the log of the daemon has the release of the lock of disk 1", "hw: released the lock of disk 1" in log)
        self.expect("the log has no failed unlock call", "an unlock call failed" not in log)
        self.expect("disk 0 is unchanged at the sector that the tool tried", self.image(0, "step", OUTSIDE, 1) == self.zero_sector)
        say(f"  the screen: {self.screen()}")
        self.machine(lambda a: a.screenshot(str(self.out / "screen.png")))
        return 1 if self.missed else 0

    async def run_blank(self) -> int:
        """The steps for a second disk without a volume."""
        last = self.sectors - 1
        middle = self.sectors // 2

        say("step 1: the drive letters, and no lock call")
        await self.drive_letters(on_second=False)
        await self.refused("without a lock call", 1, OUTSIDE, "E_DENIED")

        await self.no_such_disk()

        say("step 2: the lock call, and the writes")
        status, code = await self.lock(1)
        if not self.expect(f"the lock of disk 1 returns OK (it returns {status} {code})", status == "OK"):
            return 1
        status, code = await self.lock(1)
        self.expect(f"a second lock call of the session returns E_BUSY (it returns {status} {code})", status == "E_BUSY")
        await self.written("the first sector of the disk", 0, tool_sector(0xE0, 0))
        await self.written("sector 40", OUTSIDE, tool_sector(0xC0, OUTSIDE))
        await self.written("the middle of the disk", middle, b"".join(tool_sector(0xB0, middle + n) for n in range(LONG)))
        await self.written("the last sector of the disk", last, tool_sector(0xD0, last))
        status, code, _ = await self.status_of(proto.HW_DISK_WRITE, hwmsg.pack_disk_write(1, last, bytes(2 * SECTOR)))
        self.expect(f"a write past the end returns E_VXD 27 (it returns {status} {code})", (status, code) == ("E_VXD", 27))
        self.expect("the last sector is as before that write", self.image(1, "step", last, 1) == tool_sector(0xD0, last))

        say("step 3: another process asks the driver for a write (Windows has no drive on the disk)")
        done = await self.steps(["ls:1:C", f"w:1:{OUTSIDE + 1:X}:45", f"r:1:{OUTSIDE + 1:X}"], 60)
        lines = (self.out / "wrprobe.txt").read_text().splitlines()
        self.expect("WRPROBE ended", done)
        self.expect("the driver names no owner of a lock of disk 1", any(line.startswith("ls disk 1 owner 0;") for line in lines))
        self.expect("the driver makes the write of the other process", any(line.startswith("w disk 1") and line.endswith("error 0") for line in lines))
        after = self.image(1, "step", OUTSIDE + 1, 1)
        self.expect(f"the image has its sector ({describe(after, OUTSIDE + 1)})", after == probe_sector(0x45, OUTSIDE + 1))

        say("step 4: the unlock")
        status, code = await self.unlock(1)
        self.expect(f"the unlock returns OK (it returns {status} {code})", status == "OK")
        await self.refused("after the unlock", 1, OUTSIDE, "E_DENIED")
        status, code = await self.unlock(1)
        self.expect(f"a second unlock returns E_BAD_ARGS (it returns {status} {code})", status == "E_BAD_ARGS")

        say("step 5: the session ends with the lock")
        status, code = await self.lock(1)
        self.expect(f"the lock of disk 1 returns OK (it returns {status} {code})", status == "OK")
        await self.session_end(tool_sector(0xC1, OUTSIDE))
        return await self.log_and_disk_0()

    async def run(self) -> int:
        first = self.words["0"]
        free = self.words["free"]
        last = self.sectors - 1

        say("step 1: the drive letters, no lock, and the disk of Windows")
        await self.drive_letters(on_second=True)
        await self.refused("without a lock", 1, OUTSIDE, "E_DENIED")
        status, code = await self.lock(0)
        self.expect(f"the lock of disk 0 is refused with a code of Windows (it returns {status} {code})", status == "E_WIN32")
        await self.no_such_disk()
        await self.refused("disk 0", 0, OUTSIDE, "E_DENIED")

        say("step 2: the lock, and the writes")
        status, code, data = await self.file_read(0)
        self.expect(f"the file reads before the lock ({status} {code})", data == file_sector(0)[:24])
        await self.client.request(proto.FS_WRITE, fsmsg.pack_fs_write(FILE, SECTOR, 0, b"\x55" * 16, CODEC))
        status, code = await self.lock(1)
        if not self.expect(f"the lock of disk 1 returns OK (it returns {status} {code})", status == "OK"):
            return 1
        status, code = await self.lock(1)
        self.expect(f"a second lock call of the session returns E_BUSY (it returns {status} {code})", status == "E_BUSY")
        both = tool_sector(0xA0, first) + tool_sector(0xA1, first + 1)
        await self.written("two sectors of the file", first, both)
        long = b"".join(tool_sector(0xB0, free + n) for n in range(LONG))
        await self.written("a free part of the volume", free, long)
        await self.written("in front of the volume", OUTSIDE, tool_sector(0xC0, OUTSIDE))
        await self.written("the last sector of the disk", last, tool_sector(0xD0, last))
        status, code, _ = await self.status_of(proto.HW_DISK_WRITE, hwmsg.pack_disk_write(1, last, bytes(2 * SECTOR)))
        self.expect(f"a write past the end returns E_VXD 27 (it returns {status} {code})", (status, code) == ("E_VXD", 27))
        self.expect("the last sector is as before that write", self.image(1, "step", last, 1) == tool_sector(0xD0, last))
        status, code, data = await self.file_read(0)
        say(f"  seen: a read of the file while the session holds the disk returns {status} {code}, {len(data)} bytes {data.hex()}")

        say("step 3: another process asks the driver for a write (the daemon holds the lock)")
        before = self.image(1, "step", OUTSIDE + 1, 1)
        done = await self.steps(["ls:1:D", f"w:1:{OUTSIDE + 1:X}:45", f"r:1:{OUTSIDE + 1:X}"], 60)
        lines = (self.out / "wrprobe.txt").read_text().splitlines()
        self.expect("WRPROBE ended", done)
        self.expect("the driver tells the other process that it does not own the lock of disk 1", any(line.startswith("ls disk 1 owner 0;") for line in lines))
        self.expect(f"the driver refuses its write with {ERR_NOT_LOCKED}", any(line.startswith("w disk 1") and line.endswith(f"error {ERR_NOT_LOCKED}") for line in lines))
        after = self.image(1, "step", OUTSIDE + 1, 1)
        self.expect(f"the image keeps the sector ({describe(after, OUTSIDE + 1)})", after == before and after != probe_sector(0x45, OUTSIDE + 1))

        say("step 4: the unlock")
        status, code = await self.unlock(1)
        self.expect(f"the unlock returns OK (it returns {status} {code})", status == "OK")
        for when in ("at once", "8 s later"):
            for offset, tag in ((0, 0xA0), (SECTOR, 0xA1)):
                status, code, data = await self.file_read(offset)
                want = tool_sector(tag, first + offset // SECTOR)[:24]
                self.expect(f"{when} the file at {offset:X}h reads as the disk holds it ({status} {code}, {data.hex()})", data == want)
            if when == "at once":
                await asyncio.sleep(8)
        self.expect("8 s later the image still has the two sectors", self.image(1, "step", first, 2) == both)
        rest = self.image(1, "step", first + 2, FILE_SECTORS - 2)
        self.expect("the other sectors of the file are as the tool wrote them", rest == b"".join(file_sector(n) for n in range(2, FILE_SECTORS)))
        await self.refused("after the unlock", 1, OUTSIDE, "E_DENIED")
        status, code = await self.unlock(1)
        self.expect(f"a second unlock returns E_BAD_ARGS (it returns {status} {code})", status == "E_BAD_ARGS")

        say("step 5: locks of one kind")
        volume = hwmsg.pack_vol_lock(3, 0, 0)
        status, code, _ = await self.status_of(proto.HW_VOL_LOCK, volume)
        self.expect(f"the lock of the volume D: returns OK (it returns {status} {code})", status == "OK")
        status, code = await self.lock(1)
        self.expect(f"the lock of disk 1 then returns E_BUSY (it returns {status} {code})", status == "E_BUSY")
        status, code, _ = await self.status_of(proto.HW_VOL_UNLOCK, hwmsg.pack_vol_unlock(3))
        self.expect(f"the unlock of D: returns OK (it returns {status} {code})", status == "OK")
        status, code = await self.lock(1)
        self.expect(f"the lock of disk 1 returns OK (it returns {status} {code})", status == "OK")
        status, code, _ = await self.status_of(proto.HW_VOL_LOCK, volume)
        self.expect(f"the lock of D: then returns E_BUSY (it returns {status} {code})", status == "E_BUSY")

        say("step 6: the session ends with the lock")
        await self.session_end(tool_sector(0xC1, OUTSIDE))
        status, code, data = await self.file_read(0)
        self.expect(f"the file reads after it ({status} {code})", data == tool_sector(0xA0, first)[:24])
        return await self.log_and_disk_0()


async def main_async(args: argparse.Namespace) -> int:
    keys = asyncio.create_task(press_keys(args.vm)) if args.keys else None
    client = GuestClient(
        args.guest, args.port, args.secret.encode(),
        connect_timeout=3.0, backoff_initial=0.3, backoff_max=1.0,
    )  # fmt: skip
    run = WriteRun(client, args)
    try:
        if not await run.session(args.wait):
            raise SystemExit(f"the daemon of {args.guest} does not answer")
        session = await client.connect()
        say(f"guest {args.guest} ({args.label}): Windows {session.os_major}.{session.os_minor} build {session.os_build}")
        if not args.blank:
            await run.make_file(FILE_SECTORS)
            if "0" not in run.words or "free" not in run.words:
                say("  the file or the free sectors were not found in the image")
                return 2
        if not await run.same_disks():
            return 2
        info = hwmsg.parse_disk_info(await client.request(proto.HW_DISK_INFO, hwmsg.pack_disk_info(1)))
        by_chs = info.cylinders * info.heads * info.per_track
        run.sectors = info.sectors
        run.disks = info.disks
        say(
            f"  disk 1: the driver addresses {info.sectors} sectors, the image has {run.copy(1, 'size').stat().st_size // SECTOR};"
            f" the geometry covers {by_chs}, so the last sector is written by {'its number (function 43h)' if info.sectors > by_chs else 'cylinder, head and sector (function 03h)'}"
        )
        run.zero_sector = run.image(0, "step", OUTSIDE, 1)
        if run.zero_sector != bytes(SECTOR):
            say(f"  sector {OUTSIDE} of disk 0 is not empty; the tool goes on and expects it unchanged")
        try:
            status = await (run.run_blank() if args.blank else run.run())
        except BridgeError as error:
            say(f"  NOT AS EXPECTED: the run ended with {error!r}; the screen: {run.screen()}")
            return 1
        say(f"as expected: {run.held}, NOT AS EXPECTED: {run.missed}")
        return status
    finally:
        if keys:
            keys.cancel()
        await client.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--guest", required=True, metavar="HOST", help="address of the daemon")
    parser.add_argument("--vm", required=True, help="name of the VM of start-auto.sh")
    parser.add_argument("--image", required=True, help="file name of the image of C: in the directory of the VM")
    parser.add_argument("--label", required=True, help="directory name under records/wrprobe")
    parser.add_argument("--work", required=True, help="directory for the copies of the images")
    parser.add_argument("--port", type=int, default=proto.TCP_PORT)
    parser.add_argument("--probe-port", type=int, default=9801, help=argparse.SUPPRESS)
    parser.add_argument("--secret", default="test-secret", help="shared secret of the daemon")
    parser.add_argument("--dir", default="C:\\MCP9X", help="directory of the daemon on the guest")
    parser.add_argument("--rounds", type=int, default=1, help=argparse.SUPPRESS)
    parser.add_argument("--wait", type=float, default=0, metavar="SECONDS", help="keep trying this long until the daemon answers")
    parser.add_argument("--keys", action="store_true", help="press Shift on the VM every 150 s (for Windows 95 guests)")
    parser.add_argument("--blank", action="store_true", help="the second disk has no volume: the steps for such a disk")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    raise SystemExit(main())
