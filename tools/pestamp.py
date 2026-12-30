#!/usr/bin/env python3
"""Sets the time stamps of a PE program to zero.

    python3 -I tools/pestamp.py FILE [--check]

wlink writes the time of the link into the file header and into every
table of the resource directory, and the resource compiler writes the
time of its run into the version resource. Two builds of the same
sources of MCP9X.EXE differed in these fields and in no other byte
(docs/TESTING.md, "After Phase 4: the time stamps of MCP9X.EXE"). With
zeros in them the two builds are the same file.

The fields:

  * IMAGE_FILE_HEADER.TimeDateStamp;
  * TimeDateStamp of every IMAGE_RESOURCE_DIRECTORY table;
  * dwFileDateMS and dwFileDateLS of the VS_FIXEDFILEINFO of every
    version resource.

The tool writes zeros into these fields of the file and changes no
other byte; with --check it writes nothing and fails when one of them
is not zero.

In both cases it refuses a file that is no PE32 program, a file whose
optional header gives a number of data directories other than 16 or
is too small for 16 of them, a file with two sections whose address
ranges overlap (the size of a section is the larger of VirtualSize
and SizeOfRawData), a file whose IMAGE_OPTIONAL_HEADER.CheckSum is
not zero (the checksum would not match the changed file), and a file
whose import directory or resource directory it cannot read. It also
refuses a file with a time stamp that it does not set: a file with an
export directory, a debug directory, a load configuration, a
directory of bound imports or a directory of delay imports, and a
file with an import descriptor whose TimeDateStamp is not zero.
MCP9X.EXE has none of these.

Exit status: 0 when the fields are zero (after the tool has set them,
or with --check); 1 when --check found a field that is not zero; 2
when the file was refused or could not be read or written, or when the
arguments are wrong.
"""

from __future__ import annotations

import struct
import sys

RT_VERSION = 16
VERSION_KEY = "VS_VERSION_INFO\0".encode("utf-16-le")
VERSION_SIGNATURE = 0xFEEF04BD
FIXED_INFO_SIZE = 52
MAX_TABLES = 1024
MAX_DEPTH = 8
# IMAGE_NUMBEROF_DIRECTORY_ENTRIES: MCP9X.EXE, which wlink writes, has
# this number of data directories. A file with another number is
# refused, so that a smaller number in the optional header cannot keep
# the tool from reading a directory.
DIRECTORIES = 16
# Data directories that hold a time stamp which the tool does not set.
UNKNOWN_STAMPS = (
    (0, "an export directory"),
    (6, "a debug directory"),
    (10, "a load configuration"),
    (11, "a directory of bound imports"),
    (13, "a directory of delay imports"),
)


class Refused(Exception):
    """The file is not one that the tool can handle."""


def unpack(fmt: str, data: bytes, at: int, what: str) -> tuple[int, ...]:
    if at < 0 or at + struct.calcsize(fmt) > len(data):
        raise Refused(f"the file ends inside {what}")
    return struct.unpack_from(fmt, data, at)


def stamp_fields(data: bytes) -> list[tuple[int, str]]:
    """The file offset and the name of every 32-bit time stamp field."""
    if data[:2] != b"MZ":
        raise Refused("no MZ header")
    (pe,) = unpack("<I", data, 0x3C, "the MZ header")
    if data[pe : pe + 4] != b"PE\0\0":
        raise Refused("no PE header")
    (sections,) = unpack("<H", data, pe + 6, "the file header")
    (optional_size,) = unpack("<H", data, pe + 20, "the file header")
    optional = pe + 24
    (magic,) = unpack("<H", data, optional, "the optional header")
    if magic != 0x10B:
        raise Refused(f"the optional header has the magic {magic:X}h, not 10Bh (PE32)")
    (checksum,) = unpack("<I", data, optional + 64, "the optional header")
    if checksum:
        raise Refused(f"IMAGE_OPTIONAL_HEADER.CheckSum is {checksum:08X}, not zero")
    (count,) = unpack("<I", data, optional + 92, "the optional header")
    if count != DIRECTORIES:
        raise Refused(
            f"the number of data directories in the optional header is {count}, "
            f"not {DIRECTORIES}"
        )
    if optional_size < 96 + 8 * DIRECTORIES:
        raise Refused(
            f"the optional header of {optional_size} bytes does not hold "
            f"{DIRECTORIES} data directories"
        )
    directories = [
        unpack("<II", data, optional + 96 + 8 * i, "the data directories")
        for i in range(DIRECTORIES)
    ]
    for index, name in UNKNOWN_STAMPS:
        if directories[index] != (0, 0):
            raise Refused(f"the file has {name}")
    table = optional + optional_size
    layout = []
    for i in range(sections):
        vsize, vaddr, rsize, raw = unpack(
            "<IIII", data, table + 40 * i + 8, "the section table"
        )
        layout.append((vaddr, max(vsize, rsize), raw, rsize))
    # to_file() takes the first section whose address range holds an
    # address. If two ranges held one address, to_file() could read a
    # directory in the wrong section.
    spans = sorted((vaddr, vaddr + vsize) for vaddr, vsize, _, _ in layout)
    for index in range(1, len(spans)):
        if spans[index][0] < spans[index - 1][1]:
            raise Refused(
                f"the address ranges of two sections overlap at "
                f"{spans[index][0]:X}h"
            )

    def to_file(rva: int, size: int, what: str) -> int:
        for vaddr, vsize, raw, rsize in layout:
            if vaddr <= rva and rva + size <= vaddr + vsize:
                if rva - vaddr + size > rsize or raw + rva - vaddr + size > len(data):
                    raise Refused(f"{what} is not in the file")
                return raw + rva - vaddr
        raise Refused(f"{what} is in no section")

    # The import descriptors end with one of zeros. The size in the data
    # directory is not used, so a size that is too small cannot make the
    # tool skip a descriptor.
    if directories[1][0]:
        rva = directories[1][0]
        while True:
            at = to_file(rva, 20, "the import directory")
            descriptor = unpack("<IIIII", data, at, "the import directory")
            if descriptor == (0, 0, 0, 0, 0):
                break
            if descriptor[1]:
                raise Refused(
                    f"an import descriptor has the time stamp {descriptor[1]:08X}"
                )
            rva += 20

    found = [(pe + 8, "IMAGE_FILE_HEADER.TimeDateStamp")]
    if directories[2] == (0, 0):
        return found
    resources_rva, resources_size = directories[2]
    base = to_file(resources_rva, resources_size, "the resource directory")
    seen: set[int] = set()

    def inside(offset: int, size: int, what: str) -> int:
        if offset < 0 or offset + size > resources_size:
            raise Refused(f"{what} is outside the resource directory")
        return base + offset

    def version(rva: int, size: int) -> None:
        blob = to_file(rva, size, "a version resource")
        (value_size,) = unpack("<H", data, blob + 2, "a version resource")
        fixed = blob + 40
        if (
            size < 40 + FIXED_INFO_SIZE
            or value_size != FIXED_INFO_SIZE
            or data[blob + 6 : blob + 6 + len(VERSION_KEY)] != VERSION_KEY
            or unpack("<I", data, fixed, "a version resource")[0] != VERSION_SIGNATURE
        ):
            raise Refused(
                "a version resource does not begin with a VS_FIXEDFILEINFO of 52 bytes"
            )
        found.append((fixed + 44, "VS_FIXEDFILEINFO.dwFileDateMS"))
        found.append((fixed + 48, "VS_FIXEDFILEINFO.dwFileDateLS"))

    def walk(offset: int, depth: int, kind: int | None) -> None:
        if offset in seen or len(seen) >= MAX_TABLES or depth > MAX_DEPTH:
            raise Refused("the resource directory has a loop or too many tables")
        seen.add(offset)
        at = inside(offset, 16, "a resource directory table")
        found.append(
            (
                at + 4,
                f"IMAGE_RESOURCE_DIRECTORY.TimeDateStamp of the table at {offset:X}h",
            )
        )
        named, ids = unpack("<HH", data, at + 12, "a resource directory table")
        for i in range(named + ids):
            entry = inside(
                offset + 16 + 8 * i, 8, "an entry of a resource directory table"
            )
            ident, where = unpack("<II", data, entry, "a resource directory table")
            below = kind
            if depth == 0:
                below = None if ident & 0x80000000 else ident
            if where & 0x80000000:
                walk(where & 0x7FFFFFFF, depth + 1, below)
            elif below == RT_VERSION:
                leaf = inside(where, 16, "a resource data entry")
                rva, size = unpack("<II", data, leaf, "a resource data entry")
                version(rva, size)

    walk(0, 0, None)
    return found


def main(argv: list[str]) -> int:
    check = "--check" in argv
    paths = [arg for arg in argv if arg != "--check"]
    if len(paths) != 1 or paths[0].startswith("-"):
        print("usage: pestamp.py FILE [--check]", file=sys.stderr)
        return 2
    path = paths[0]
    try:
        with open(path, "rb") as f:
            data = f.read()
        found = stamp_fields(data)
    except (OSError, Refused) as e:
        print(f"pestamp: {path}: {e}", file=sys.stderr)
        return 2
    nonzero = [(at, name) for at, name in found if data[at : at + 4] != b"\0\0\0\0"]
    if check:
        for at, name in nonzero:
            (value,) = struct.unpack_from("<I", data, at)
            print(f"pestamp: {path}: {name} at {at:X}h is {value:08X}, not zero")
        if nonzero:
            return 1
        print(f"pestamp: {path}: time stamp fields: {len(found)}, all zero")
        return 0
    try:
        with open(path, "r+b") as f:
            for at, _ in nonzero:
                f.seek(at)
                f.write(b"\0\0\0\0")
    except OSError as e:
        print(f"pestamp: {path}: {e}", file=sys.stderr)
        return 2
    print(
        f"pestamp: {path}: time stamp fields: {len(found)}, set to zero: {len(nonzero)}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
