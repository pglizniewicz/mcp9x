#!/usr/bin/env python3
"""Runs WRPROBE on one guest and reads the sectors that it names from the disk images (PLAN.md 4.2.4).

    uv run --project bridge python tools/wrprobe_run.py \\
        --guest 10.0.9.97 --vm win98-p55t2p4-mcp9x --image disk.img \\
        --label win98/nolock --file 64 --dump 1:@0 -- \\
        'fr:D\\WRTEST.DAT:0' w:1:@0:41 r:1:@0 'fr:D\\WRTEST.DAT:0'

The tool runs where the guest is reachable, as tools/vxdprobe_run.py does,
whose class Run it uses. The guest has the daemon and the driver in --dir.
The tool judges nothing: it prints what WRPROBE wrote to its output file,
what the screen shows, and what the images hold before and after the
steps.

With --file N the tool first writes the file D:\\WRTEST.DAT of N sectors
through the daemon and waits until the image of the second disk has all of
them. Sector K of the file starts with the text "WRTFILE" and the number K
as 8 digits.

In a step and in --dump these words stand for the number of a sector of the
second disk, and the tool replaces each word with that number:

    @K      sector K of the file (K is decimal)
    @free   a sector of the volume, 20000 sectors after the start of the
            file, that held only zero bytes before the steps
    @first  the first sector of the first partition
    @last   the last sector of the first partition
    @after  the sector after the first partition

With --file the tool also reads the layout of the FAT volume from the image
and gives these words (the file must have 4 clusters or more, one after the
other; C is its first cluster):

    @dir     the sector of the root directory with the entry of the file
    @diroff  the offset of that entry in the sector
    @fat     the sector of the first FAT with the entry of the cluster C
    @fatb    the same sector of the second FAT
    @fatoff  the offset of that entry in the sector
    @swap    the bytes of three FAT entries, for C, C+1 and C+2, that put
             the third cluster of the file in front of the second
    @cone    the offset in the file of its second cluster
    @ctwo    the offset in the file of its third cluster
    @othree  the offset in the file of its fourth cluster
    @dthree  the first sector of its fourth cluster

"The image" is a reflink copy of an image file of the VM, made while the
emulator is held.

A step w writes to the second disk only. Before the steps the tool reads
sector 0 of both disks through the daemon and compares them with the two
images. When they are not the sectors of these images, or when the two are
equal, the tool makes no step.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import re
import struct
import subprocess
import time
from pathlib import Path

from deploy import read_file, write_file
from mcp9x_bridge import fsmsg, hwmsg, proto
from mcp9x_bridge.client import GuestClient
from mcp9x_bridge.errors import BridgeError, GuestError
from vxdprobe_run import CODEC, ROOT, Run, press_keys, say

SECTOR = 512
FILE = "D:\\WRTEST.DAT"
FREE_AFTER = 20000


def file_sector(number: int) -> bytes:
    head = b"WRTFILE%08X" % number
    return head + bytes((7 * i + number) & 0xFF for i in range(len(head), SECTOR))


def probe_sector(tag: int, lba: int) -> bytes:
    """The sector that the step w of WRPROBE writes."""
    head = b"WRPROBE" + bytes([tag]) + b"%08X" % lba
    return head + bytes((i ^ tag) & 0xFF for i in range(len(head), SECTOR))


class Volume:
    """The layout of the FAT volume of the first partition, read from an image."""

    def __init__(self, content: bytes, start: int) -> None:
        boot = content[start * SECTOR : (start + 1) * SECTOR]
        self.per_cluster = boot[13]
        reserved, = struct.unpack_from("<H", boot, 14)
        self.fats = boot[16]
        root_entries, total16 = struct.unpack_from("<HH", boot, 17)
        fat16, = struct.unpack_from("<H", boot, 22)
        total32, fat32, = struct.unpack_from("<I", boot, 32)[0], struct.unpack_from("<I", boot, 36)[0]
        self.fat_sectors = fat16 or fat32
        self.fat = start + reserved
        root_sectors = (root_entries * 32 + SECTOR - 1) // SECTOR
        self.data = self.fat + self.fats * self.fat_sectors + root_sectors
        clusters = ((total16 or total32) - (self.data - start)) // self.per_cluster
        self.bits = 12 if clusters < 4085 else 16 if clusters < 65525 else 32
        self.entry = self.bits // 8
        if self.bits == 32:
            root = struct.unpack_from("<I", boot, 44)[0]
            first = self.data + (root - 2) * self.per_cluster
            self.root = range(first, first + self.per_cluster)
        else:
            self.root = range(self.fat + self.fats * self.fat_sectors, self.data)

    def text(self) -> str:
        return (f"FAT{self.bits}, {self.per_cluster} sector(s) in a cluster, {self.fats} FATs of {self.fat_sectors} sectors from sector {self.fat:X}h, "
                f"root directory from sector {self.root[0]:X}h, data from sector {self.data:X}h")

    def chain(self, content: bytes, copy: int, cluster: int, count: int) -> list[int]:
        """Returns `count` entries of a FAT, starting with the entry of `cluster`."""
        at = (self.fat + copy * self.fat_sectors) * SECTOR + cluster * self.entry
        return [int.from_bytes(content[at + i * self.entry : at + (i + 1) * self.entry], "little") for i in range(count)]

    def names(self, content: bytes, sector: int) -> list[str]:
        """The short names of the entries in use in a sector of a directory."""
        out = []
        for i in range(0, SECTOR, 32):
            entry = content[sector * SECTOR + i : sector * SECTOR + i + 32]
            if entry[0] in (0x00, 0xE5) or entry[11] == 0x0F:
                continue
            out.append(entry[:8].decode("latin-1").rstrip() + "." + entry[8:11].decode("latin-1").rstrip())
        return out


def describe(data: bytes, lba: int) -> str:
    """What a sector of an image holds."""
    if data == bytes(SECTOR):
        return "only zero bytes"
    if data[:7] == b"WRTFILE":
        try:
            number = int(data[7:15], 16)
        except ValueError:
            number = -1
        return f"sector {number} of the file" if data == file_sector(number) else "starts as a sector of the file, differs from it"
    if data[:7] == b"WRPROBE":
        tag = data[7]
        whole = data == probe_sector(tag, lba)
        return f"written by WRPROBE with the byte {tag:02X}" + ("" if whole else ", differs from what the step writes for this sector")
    return "other data, starts with " + data[:16].hex()


class ProbeRun(Run):
    def __init__(self, client: GuestClient, args: argparse.Namespace) -> None:
        super().__init__(client, args)
        self.out = ROOT / "records" / "wrprobe" / args.label
        self.out.mkdir(parents=True, exist_ok=True)
        self.vm_dir = Path.home() / "sw/86box/Virtual Machines" / args.vm
        self.images = [args.image, "scratch.img"]
        self.work = Path(args.work) / args.label
        self.work.mkdir(parents=True, exist_ok=True)
        self.words: dict[str, int] = {}
        self.texts: dict[str, str] = {}
        self.volume: Volume | None = None
        self.cluster = 0

    def copy(self, disk: int, name: str) -> Path:
        """Holds the emulator, copies the image of a disk and lets the emulator run."""
        target = self.work / f"{name}-{disk}.img"
        target.unlink(missing_ok=True)

        def held(auto) -> None:
            auto.call("hold")
            try:
                subprocess.run(["cp", "--reflink=always", str(self.vm_dir / self.images[disk]), str(target)], check=True)
            finally:
                auto.call("release")

        self.machine(held)
        return target

    def partition(self, image: Path) -> tuple[int, int]:
        """The start and the number of sectors of the first partition."""
        with image.open("rb") as f:
            table = f.read(SECTOR)
        start, count = struct.unpack_from("<II", table, 0x1BE + 8)
        say(f"  first partition of the second disk: type {table[0x1BE + 4]:02X}, sectors {start} to {start + count - 1}; the image has {image.stat().st_size // SECTOR} sectors")
        return start, count

    async def make_file(self, sectors: int) -> None:
        data = b"".join(file_sector(n) for n in range(sectors))
        await write_file(self.client, FILE, data)
        limit = time.monotonic() + 60
        while True:
            image = self.copy(1, "file")
            content = image.read_bytes()
            at = content.find(file_sector(0))
            placed = at >= 0 and at % SECTOR == 0 and content[at : at + len(data)] == data
            if placed or time.monotonic() >= limit:
                break
            await asyncio.sleep(2)
        start, count = self.partition(image)
        self.words = {"first": start, "last": start + count - 1, "after": start + count}
        if not placed:
            say(f"  the image does not hold the {sectors} sectors of {FILE} one after the other (sector 0 at byte {at})")
            return
        first = at // SECTOR
        for n in range(sectors):
            self.words[str(n)] = first + n
        free = first + FREE_AFTER
        if free <= start + count - 1 and content[free * SECTOR : (free + 1) * SECTOR] == bytes(SECTOR):
            self.words["free"] = free
        say(f"  {FILE}: {sectors} sectors, in the image from sector {first:X}h; @free is {self.words.get('free', -1):X}h")
        self.layout(content, start, first, sectors)

    def layout(self, content: bytes, start: int, first: int, sectors: int) -> None:
        """The words for the sectors that hold the directory entry and the FAT entries of the file."""
        v = Volume(content, start)
        say(f"  the volume: {v.text()}")
        if v.bits == 12 or (first - v.data) % v.per_cluster or sectors < 4 * v.per_cluster:
            say("  no words for the directory and the FAT: FAT12, or the file does not start at a cluster, or it has fewer than 4 clusters")
            return
        c = (first - v.data) // v.per_cluster + 2
        name = FILE.rsplit("\\", 1)[1].upper().split(".")
        short = name[0].ljust(8).encode() + name[1].ljust(3).encode()
        found = [(s, i) for s in v.root for i in range(0, SECTOR, 32) if content[s * SECTOR + i : s * SECTOR + i + 11] == short]
        chains = [v.chain(content, copy, c, 3) for copy in range(v.fats)]
        at = c * v.entry
        if len(found) != 1 or v.fats != 2 or chains != [[c + 1, c + 2, c + 3]] * 2 or at % SECTOR + 3 * v.entry > SECTOR:
            say(f"  no words for the directory and the FAT: entries of the file {found}, FAT entries from the cluster {c:X}h {chains}")
            return
        self.volume, self.cluster = v, c
        self.words.update({
            "dir": found[0][0], "diroff": found[0][1], "fat": v.fat + at // SECTOR, "fatb": v.fat + v.fat_sectors + at // SECTOR, "fatoff": at % SECTOR,
            "cone": v.per_cluster * SECTOR, "ctwo": 2 * v.per_cluster * SECTOR, "othree": 3 * v.per_cluster * SECTOR, "dthree": first + 3 * v.per_cluster,
        })  # fmt: skip
        self.texts["swap"] = b"".join(n.to_bytes(v.entry, "little") for n in (c + 2, c + 3, c + 1)).hex().upper()
        say(f"  the file starts at the cluster {c:X}h; its entry is in the sector {found[0][0]:X}h at {found[0][1]:X}h; the FAT entry of the cluster is in the "
            f"sectors {self.words['fat']:X}h and {self.words['fatb']:X}h at {at % SECTOR:X}h; @swap is {self.texts['swap']}")

    def meta(self, name: str) -> None:
        """What the directory sector and the two FATs of an image hold for the file."""
        if not self.volume:
            return
        image = self.work / f"{name}-1.img"
        if not image.exists():
            image = self.copy(1, name)
        content = image.read_bytes()
        v, c = self.volume, self.cluster
        say(f"  image {name}: the directory sector {self.words['dir']:X}h has the names {v.names(content, self.words['dir'])}")
        for copy in range(v.fats):
            say(f"  image {name}: FAT {copy + 1}, entries of the clusters {c:X}h to {c + 3:X}h: " + " ".join(f"{n:X}" for n in v.chain(content, copy, c, 4)))

    def replace(self, text: str) -> str:
        def word(match: re.Match[str]) -> str:
            name = match.group(1)
            if name in self.texts:
                return self.texts[name]
            if name not in self.words:
                raise SystemExit(f"the tool has no sector for @{name}")
            return f"{self.words[name]:X}"

        return re.sub(r"@([0-9]+|[a-z]+)", word, text)

    def dump(self, name: str, places: list[str]) -> None:
        copies: dict[int, Path] = {}
        for place in places:
            disk_text, lba_text = self.replace(place).split(":")
            disk, lba = int(disk_text), int(lba_text, 16)
            if disk not in copies:
                copies[disk] = self.copy(disk, name)
            with copies[disk].open("rb") as f:
                f.seek(lba * SECTOR)
                data = f.read(SECTOR)
            say(f"  image {name}, disk {disk} sector {lba:X}h ({place}): {describe(data, lba)}")

    async def same_disks(self) -> bool:
        """Whether the disks 0 and 1 of the driver are the two images of the VM."""
        seen = []
        for disk in (0, 1):
            answer = await self.client.request(proto.HW_DISK_READ, hwmsg.pack_disk_read(disk, 0, 1, False))
            seen.append(hwmsg.parse_memory(answer, SECTOR))
        held = []
        for disk in (0, 1):
            with self.copy(disk, "check").open("rb") as f:
                held.append(f.read(SECTOR))
        same = seen == held and seen[0] != seen[1]
        say(f"  sector 0 of the disks 0 and 1 through the driver {'is' if same else 'IS NOT'} that of the two images, and the two {'differ' if seen[0] != seen[1] else 'ARE EQUAL'}")
        return same

    async def steps(self, steps: list[str], deadline: float, second: list[str] | None = None) -> bool:
        """Runs WRPROBE and prints its output file. Returns whether it wrote the line "done".

        With `second` a second WRPROBE starts right after the first, with its own
        output file; the steps `sleep` of the two put their calls in an order.
        """
        await self.fixture("WRPROBE.EXE")
        runs = [("WRPROBE", "WRPROBE.OUT", steps)]
        if second:
            runs.append(("WRPROBE 2", "WRPROBE2.OUT", second))
        # An output file of an earlier start has the line "done": without
        # this the loop below can read it before the new program has made
        # its file (seen on Windows Me, 2026-12-25).
        for _, file, _ in runs:
            try:
                await self.client.request(proto.FS_DELETE, fsmsg.pack_path(self.path(file), CODEC))
            except GuestError as exc:
                if exc.status_name != "E_WIN32" or exc.code != 2:
                    raise
        commands = []
        for _, file, its in runs:
            commands.append(f"WRPROBE.EXE {file} " + " ".join(self.replace(s) for s in its))
            await self.exec(commands[-1])
        limit = time.monotonic() + deadline
        lines: list[list[str]] = [[] for _ in runs]
        answered = True
        while True:
            try:
                for n, (_, file, _) in enumerate(runs):
                    lines[n] = (await read_file(self.client, self.path(file))).decode("latin-1").splitlines()
                answered = True
            except (BridgeError, GuestError) as exc:
                if answered:
                    say(f"  the output file was not read: {exc}")
                answered = False
            if all("done" in got for got in lines) or time.monotonic() >= limit:
                break
            await asyncio.sleep(1)
        for (name, _, _), got in zip(runs, lines, strict=True):
            for line in got:
                say(f"  {name}: {line}")
        (self.out / "wrprobe.txt").write_text("\n".join(line for command, got in zip(commands, lines, strict=True) for line in [command, *got]) + "\n")
        done = all("done" in got for got in lines)
        say(f"  WRPROBE {'wrote all its lines' if done else f'did not end in {deadline:.0f} s'}; the screen: {self.screen()}")
        self.machine(lambda a: a.screenshot(str(self.out / "screen.png")))
        return done

    async def fixture(self, name: str) -> None:
        data = (ROOT / "build" / "fixtures" / name).read_bytes()
        await write_file(self.client, self.path(name), data)


async def main_async(args: argparse.Namespace) -> int:
    keys = asyncio.create_task(press_keys(args.vm)) if args.keys else None
    client = GuestClient(
        args.guest, args.port, args.secret.encode(),
        connect_timeout=3.0, backoff_initial=0.3, backoff_max=1.0,
    )  # fmt: skip
    run = ProbeRun(client, args)
    try:
        if not await run.session(args.wait):
            raise SystemExit(f"the daemon of {args.guest} does not answer")
        session = await client.connect()
        say(f"guest {args.guest} ({args.label}): Windows {session.os_major}.{session.os_minor} build {session.os_build}")
        if args.file:
            await run.make_file(args.file)
        else:
            start, count = run.partition(run.copy(1, "file"))
            run.words = {"first": start, "last": start + count - 1, "after": start + count}
        second = args.second.split() if args.second else None
        if any(re.match(r"wp?:(?!1:)", step) for step in args.steps + (second or [])):
            raise SystemExit("a step w or wp writes to disk 1 only")
        if not await run.same_disks():
            return 2
        if args.dump:
            run.dump("before", args.dump)
        run.meta("before")
        done = await run.steps(args.steps, args.deadline, second)
        if args.dump:
            run.dump("after", args.dump)
        run.meta("after")
        if args.file and "0" in run.words:
            image = run.work / "after-1.img"
            if not image.exists():
                image = run.copy(1, "after")
            with image.open("rb") as f:
                f.seek(run.words["0"] * SECTOR)
                kept = sum(f.read(SECTOR) == file_sector(n) for n in range(args.file))
            say(f"  image after: {kept} of the {args.file} sectors of the file are as the tool wrote them")
        return 0 if done else 1
    finally:
        if keys:
            keys.cancel()
        run.np.close()
        await client.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("steps", nargs="+", metavar="STEP", help="steps of WRPROBE (src/fixtures/wrprobe.c)")
    parser.add_argument("--guest", required=True, metavar="HOST", help="address of the daemon")
    parser.add_argument("--vm", required=True, help="name of the VM of start-auto.sh")
    parser.add_argument("--image", required=True, help="file name of the image of C: in the directory of the VM")
    parser.add_argument("--label", required=True, help="directory name under records/wrprobe")
    parser.add_argument("--work", default=str(ROOT / ".cache/bench/p4/diskw/images"), help="directory for the copies of the images")
    parser.add_argument("--file", type=int, default=0, metavar="SECTORS", help="size of the file that the tool writes first")
    parser.add_argument("--dump", action="append", metavar="DISK:SECTOR", help="a sector to read from the image before and after the steps (disk 0 or 1)")
    parser.add_argument("--second", metavar="STEPS", help="steps of a second WRPROBE that starts right after the first, in one argument")
    parser.add_argument("--deadline", type=float, default=60, metavar="SECONDS", help="how long the tool waits for the last line of WRPROBE")
    parser.add_argument("--port", type=int, default=proto.TCP_PORT)
    parser.add_argument("--probe-port", type=int, default=9801, help=argparse.SUPPRESS)
    parser.add_argument("--secret", default="test-secret", help="shared secret of the daemon")
    parser.add_argument("--dir", default="C:\\MCP9X", help="directory of the daemon on the guest")
    parser.add_argument("--rounds", type=int, default=1, help=argparse.SUPPRESS)
    parser.add_argument("--wait", type=float, default=0, metavar="SECONDS", help="keep trying this long until the daemon answers")
    parser.add_argument("--keys", action="store_true", help="press Shift on the VM every 150 s (for Windows 95 guests)")
    logging.getLogger("mcp9x_bridge").setLevel(logging.ERROR)
    return asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
