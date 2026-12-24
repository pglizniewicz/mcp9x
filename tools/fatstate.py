#!/usr/bin/env python3
"""Reads the state of a FAT volume and of one test file from a disk image.

    python3 -I tools/fatstate.py IMAGE [--start SECTOR] [--file PATH] [--fsck DIR]

The image is a raw disk; the volume starts at --start (default 63). The
tool only reads. It prints

    fats      whether the copies of the FAT are the same, from entry 2 on
    shutdown  two bits of FAT entry 1: Windows sets the first one at a
              clean shutdown (bit 15 / 27) and clears the second one after
              a disk error (bit 14 / 26)
    free      the free clusters counted in the FAT and, on FAT32, the
              number in the FSInfo sector
    file      size in the directory entry of the file (--file, a path of
              short names; the default is the test file of NETPROBE) and
              its chain in each copy of the FAT
    data      where the test data of NETPROBE is: which of its sectors
              are in the image, how many of them are at their place in the
              chain of the file, and whether the bytes are right
    fsck      with --fsck, the output of "fsck.fat -n" for a copy of the
              volume, which is written to DIR and removed

NETPROBE (src/fixtures/netprobe.c) writes the test data in sectors of 512
bytes: "MCPFLUSH", a letter, 8 hexadecimal digits that are the same in all
sectors of one write, 4 hexadecimal digits with the number of the sector
in the file, and then the bytes (number + position) & FFh. In the bulk
files (letters A and B) the numbers go on from one file to the next. The
lines "data" compare every write with the chain of --file only.
"""

from __future__ import annotations

import argparse
import mmap
import re
import struct
import subprocess
import sys
from array import array
from pathlib import Path

SECTOR = 512
MARK = b"MCPFLUSH"


class Volume:
    def __init__(self, image: Path, start: int) -> None:
        self.file = image.open("rb")
        self.map = mmap.mmap(self.file.fileno(), 0, access=mmap.ACCESS_READ)
        self.start = start
        boot = self.sector(0)
        if boot[510:512] != b"\x55\xaa" or struct.unpack_from("<H", boot, 11)[0] != SECTOR:
            raise SystemExit(f"{image}: no FAT boot sector at sector {start}")
        self.per_cluster = boot[13]
        reserved, fats, root_entries, total16 = struct.unpack_from("<HBHH", boot, 14)
        size16 = struct.unpack_from("<H", boot, 22)[0]
        total32 = struct.unpack_from("<I", boot, 32)[0]
        self.sectors = total16 or total32
        self.fat32 = size16 == 0
        fat_sectors = size16 or struct.unpack_from("<I", boot, 36)[0]
        self.root = reserved + fats * fat_sectors
        self.root_sectors = (root_entries * 32 + SECTOR - 1) // SECTOR
        self.data = self.root + self.root_sectors
        self.clusters = (self.sectors - self.data) // self.per_cluster
        self.root_cluster = struct.unpack_from("<I", boot, 44)[0] if self.fat32 else 0
        self.fsinfo = struct.unpack_from("<H", boot, 48)[0] if self.fat32 else 0
        if not self.fat32 and self.clusters < 4085:
            raise SystemExit(f"{image}: FAT12 is not supported")
        self.fats = []
        for number in range(fats):
            at = (start + reserved + number * fat_sectors) * SECTOR
            table = array("I" if self.fat32 else "H")
            table.frombytes(self.map[at : at + (self.clusters + 2) * table.itemsize])
            self.fats.append(table)
        self.mask = 0x0FFFFFFF if self.fat32 else 0xFFFF
        self.end = 0x0FFFFFF8 if self.fat32 else 0xFFF8

    def sector(self, number: int) -> bytes:
        at = (self.start + number) * SECTOR
        return self.map[at : at + SECTOR]

    def first_sector(self, cluster: int) -> int:
        return self.data + (cluster - 2) * self.per_cluster

    def chain(self, fat: int, cluster: int) -> list[int]:
        out: list[int] = []
        while 2 <= cluster < self.clusters + 2 and len(out) <= self.clusters:
            out.append(cluster)
            cluster = self.fats[fat][cluster] & self.mask
        return out

    def ends(self, fat: int, chain: list[int]) -> bool:
        return bool(chain) and self.fats[fat][chain[-1]] & self.mask >= self.end

    def entries(self, directory: int | None):
        """The entries of the directory whose first cluster is given, or of the root directory for None."""
        if directory is None and not self.fat32:
            sectors = list(range(self.root, self.root + self.root_sectors))
        else:
            first = self.root_cluster if directory is None else directory
            sectors = [self.first_sector(c) + i for c in self.chain(0, first) for i in range(self.per_cluster)]
        for number in sectors:
            data = self.sector(number)
            for at in range(0, SECTOR, 32):
                entry = data[at : at + 32]
                if entry[0] == 0:
                    return
                if entry[0] != 0xE5 and entry[11] & 0x0F != 0x0F:
                    yield entry

    def find(self, path: str) -> tuple[int, int] | None:
        """The size and the first cluster of a file; path has short names, separated by '/'."""
        directory: int | None = None
        got = None
        for name in path.upper().split("/"):
            stem, _, ext = name.partition(".")
            wanted = f"{stem:8}{ext:3}".encode("ascii")
            entry = next((e for e in self.entries(directory) if e[:11] == wanted), None)
            if entry is None:
                return None
            high, low, size = struct.unpack_from("<H4xHI", entry, 20)
            directory = low | (high << 16 if self.fat32 else 0)
            got = size, directory
        return got

    def marked(self) -> dict[int, bytes]:
        """Every sector of the volume that starts with the mark, by its number."""
        out = {}
        low = self.start * SECTOR
        high = low + self.sectors * SECTOR
        at = self.map.find(MARK, low, high)
        while at >= 0:
            if at % SECTOR == 0:
                out[(at - low) // SECTOR] = self.map[at : at + SECTOR]
            at = self.map.find(MARK, at + 1, high)
        return out


def ranges(numbers: list[int]) -> str:
    """The numbers in their order, consecutive ones as FIRST-LAST."""
    parts: list[list[int]] = []
    for n in numbers:
        if parts and n == parts[-1][1] + 1:
            parts[-1][1] = n
        else:
            parts.append([n, n])
    return " ".join(f"{a}-{b}" if b > a else str(a) for a, b in parts) or "none"


def right(data: bytes) -> bool:
    number = int(data[17:21], 16)
    return data[21:] == bytes((number + i) & 0xFF for i in range(21, SECTOR))


def examine(image: Path, start: int = 63, name: str = "MCPFLUSH.DAT") -> tuple[dict[str, object], list[str]]:
    """What the image holds, as values and as the lines that the tool prints."""
    v = Volume(image, start)
    got: dict[str, object] = {}
    out = [f"volume    {'FAT32' if v.fat32 else 'FAT16'}, {v.clusters} clusters of {v.per_cluster * SECTOR} bytes"]
    different = [i for i in range(2, v.clusters + 2) if any(f[i] != v.fats[0][i] for f in v.fats[1:])]
    got["fat_differences"] = len(different)
    out.append(f"fats      {len(v.fats)} copies, different entries: {len(different)} ({ranges(different[:200])})")
    clean, fault_free = (1 << 27, 1 << 26) if v.fat32 else (1 << 15, 1 << 14)
    got["clean"] = all(fat[1] & clean for fat in v.fats)
    for number, fat in enumerate(v.fats):
        out.append(
            f"shutdown  FAT {number + 1}: {'clean' if fat[1] & clean else 'NOT clean'}, "
            f"{'no disk error' if fat[1] & fault_free else 'DISK ERROR'}"
        )
    free = sum(1 for n in v.fats[0][2:] if n & v.mask == 0)
    got["free"] = free
    text = f"free      {free} clusters in the FAT"
    if v.fat32:
        said = struct.unpack_from("<I", v.sector(v.fsinfo), 488)[0]
        got["fsinfo_difference"] = said - free
        text += f", {said} in FSInfo (difference {said - free})"
    out.append(text)
    found = v.find(name)
    chain: list[int] = []
    if found is None:
        out.append(f"file      no {name}")
    else:
        size, first = found
        chains = [v.chain(n, first) for n in range(len(v.fats))]
        chain = chains[0]
        need = -(-size // (v.per_cluster * SECTOR))
        got |= {"size": size, "need": need, "chain": len(chain), "cluster": v.per_cluster * SECTOR}
        got["chain_ends"] = all(v.ends(n, one) for n, one in enumerate(chains))
        out.append(f"file      {name}: {size} bytes in the directory entry, which need {need} clusters")
        if first == 0:
            out.append("file      no first cluster in the directory entry")
        for number, one in enumerate(chains if first else []):
            out.append(
                f"file      chain in FAT {number + 1}: {len(one)} clusters ({ranges(one)}), "
                f"{'ends with an end mark' if v.ends(number, one) else 'NO END MARK'}"
            )
    place = {v.first_sector(c) + i: n * v.per_cluster + i for n, c in enumerate(chain) for i in range(v.per_cluster)}
    writes: dict[bytes, list[tuple[int, int, bool]]] = {}
    for sector, data in v.marked().items():
        if re.fullmatch(rb"[0-9A-F]{12}", data[9:21]):
            writes.setdefault(data[8:17], []).append((int(data[17:21], 16), sector, right(data)))
    if not writes:
        out.append("data      no sector of the test data in the image")
    got["writes"] = {}
    for tag, sectors in sorted(writes.items()):
        numbers = sorted({n for n, _, _ in sectors})
        placed = {n for n, s, ok in sectors if ok and place.get(s) == n}
        wrong = sum(1 for _, _, ok in sectors if not ok)
        inside = {n for n in placed if found and (n + 1) * SECTOR <= found[0]}
        got["writes"][tag.decode()] = {  # type: ignore[index]
            "image": len(numbers), "placed": len(placed), "inside": len(inside), "wrong": wrong,
        }  # fmt: skip
        out.append(
            f"data      write {tag.decode()}: {len(numbers)} sectors in the image ({ranges(numbers)}), "
            f"{len(placed)} at their place in the chain, {len(inside)} of these inside the size, "
            f"{wrong} with wrong bytes"
        )
    return got, out


def examine_files(image: Path, mark: str, files: list[tuple[str, int]], start: int = 63) -> dict[str, int]:
    """The state of the files that one write filled with marked sectors.

    The numbers of the sectors go on from one file to the next. files has
    the path and the number of sectors of each file, in the order of the
    write. mark is the letter and the 8 digits of the write; sectors with
    another mark do not count.
    """
    v = Volume(image, start)
    written = {
        s: int(d[17:21], 16)
        for s, d in v.marked().items()
        if d[8:17] == mark.encode() and re.fullmatch(rb"[0-9A-F]{4}", d[17:21]) and right(d)
    }
    got = {
        "sectors": sum(n for _, n in files),
        "image": len(set(written.values())),
        "placed": 0,
        "found": 0,
        "whole": 0,
    }
    first_number = 0
    for path, sectors in files:
        entry = v.find(path)
        if entry is not None:
            got["found"] += 1
            size, first = entry
            chain = v.chain(0, first)
            at = [v.first_sector(c) + i for c in chain for i in range(v.per_cluster)][:sectors]
            placed = sum(1 for n, s in enumerate(at) if written.get(s) == first_number + n)
            got["placed"] += placed
            got["whole"] += placed == sectors and size == sectors * SECTOR and v.ends(0, chain)
        first_number += sectors
    return got


def fsck(image: Path, start: int, work: Path) -> list[str]:
    """The output of "fsck.fat -n" for the volume."""
    v = Volume(image, start)
    part = work / f"{image.name}.part"
    subprocess.run(
        ["dd", f"if={image}", f"of={part}", "bs=1M", "iflag=skip_bytes,count_bytes", "conv=sparse",
         f"skip={start * SECTOR}", f"count={v.sectors * SECTOR}", "status=none"],
        check=True,
    )  # fmt: skip
    done = subprocess.run(["fsck.fat", "-n", str(part)], capture_output=True, text=True, check=False)
    part.unlink()
    lines = [line.replace(str(part), image.name) for line in (done.stdout + done.stderr).splitlines()]
    return [f"fsck      {line}" for line in lines] + [f"fsck      exit status {done.returncode}"]


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("image", type=Path)
    parser.add_argument("--start", type=int, default=63, metavar="SECTOR")
    parser.add_argument(
        "--file", default="MCPFLUSH.DAT", metavar="PATH", help="a path of short names that are separated by /"
    )
    parser.add_argument("--fsck", type=Path, metavar="DIR")
    args = parser.parse_args()
    lines = examine(args.image, args.start, args.file)[1]
    if args.fsck:
        lines += fsck(args.image, args.start, args.fsck)
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
