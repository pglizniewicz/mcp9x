#!/usr/bin/env python3
"""Sets three fields of a VxD that wlink has linked (a page count, the flags of the first entry, the module name) and appends a checksum.

    python3 -I tools/vxdfix.py FILE [--check]

wlink writes 0 as the number of preload pages in the LE header and the
flags 01h for the entry of the device descriptor block in the entry
table. In the four VxDs of Windows 98 SE that were read, the first field
holds the total number of pages of the objects that have the preload
flag, and the second holds the flags 03h (docs/TESTING.md, "The probe
driver").

wlink pads a module name of fewer than 8 characters with spaces. Windows
does not unload a driver with such a module name when its last handle is
closed; with the name without the spaces it does (docs/TESTING.md, "Phase
4, step 3: the file of the driver"). The tool removes the spaces.

The tool also appends 40 bytes: "M9XS", the length of the file before
them (32-bit) and the SHA-256 of that part. The daemon compares them with
the file before it loads the driver (src/daemon/vxdsum.h).

The tool writes the three fields and the checksum into the file; with --check it writes
nothing and fails when the file has other values. In both cases it fails
when an object is neither executable nor shared: Windows does not load
such a driver (the same chapter).

Offsets in the LE header: the object table at 40h (offset) and 44h
(count), the resident name table at 58h, the entry table at 5Ch, the
number of preload pages at 84h. An object table entry has six 32-bit
fields: virtual size, base address, flags, first page, pages, reserved.
The first record of the resident name table is the module name: its
length (1 byte), its characters and an ordinal (2 bytes); a length of 0
ends the table.
"""

from __future__ import annotations

import hashlib
import struct
import sys

LE_OBJECT_TABLE = 0x40
LE_RESIDENT_NAMES = 0x58
LE_ENTRY_TABLE = 0x5C
LE_PRELOAD_PAGES = 0x84
OBJECT_EXECUTABLE = 0x0004
OBJECT_SHARED = 0x0020
OBJECT_PRELOAD = 0x0040
ENTRY_32BIT = 3
ENTRY_EXPORTED_SHARED = 0x03
SUM_MAGIC = b"M9XS"
SUM_SIZE = 40


def checksum(body: bytes) -> bytes:
    """The 40 bytes that follow `body` in the file."""
    return SUM_MAGIC + struct.pack("<I", len(body)) + hashlib.sha256(body).digest()


def split(data: bytes) -> tuple[bytes, bytes]:
    """The file before its checksum, and the checksum (empty when there is none)."""
    if data[-SUM_SIZE:-SUM_SIZE + len(SUM_MAGIC)] == SUM_MAGIC:
        return data[:-SUM_SIZE], data[-SUM_SIZE:]
    return data, b""


def fix(data: bytearray) -> list[tuple[str, str, str]]:
    """Sets the fields in `data`. Returns the name, the old and the new value of each."""
    le = struct.unpack_from("<I", data, 0x3C)[0]
    if data[le : le + 2] != b"LE":
        raise ValueError("no LE header")
    table, count = struct.unpack_from("<II", data, le + LE_OBJECT_TABLE)
    objects = [struct.unpack_from("<6I", data, le + table + 24 * i) for i in range(count)]
    for number, (_, _, flags, _, _, _) in enumerate(objects, 1):
        if not flags & (OBJECT_EXECUTABLE | OBJECT_SHARED):
            raise ValueError(f"object {number} has the flags {flags:04X}h, neither executable nor shared")
    pages = sum(npages for _, _, flags, _, npages, _ in objects if flags & OBJECT_PRELOAD)
    old_pages = struct.unpack_from("<I", data, le + LE_PRELOAD_PAGES)[0]
    struct.pack_into("<I", data, le + LE_PRELOAD_PAGES, pages)

    # The first bundle of the entry table has a count (1 byte), a type
    # (1 byte) and an object number (2 bytes); each entry then has flags
    # (1 byte) and an offset (4 bytes). Ordinal 1 is the first entry.
    entry = le + struct.unpack_from("<I", data, le + LE_ENTRY_TABLE)[0]
    if data[entry] < 1 or data[entry + 1] != ENTRY_32BIT:
        raise ValueError(f"the entry table starts with a bundle of {data[entry]} entries of type {data[entry + 1]}")
    old_flags = data[entry + 4]
    data[entry + 4] = ENTRY_EXPORTED_SHARED

    # The table keeps its place and its size; the bytes that the shorter
    # name does not use are 0.
    names = le + struct.unpack_from("<I", data, le + LE_RESIDENT_NAMES)[0]
    length = data[names]
    old_name = bytes(data[names + 1 : names + 1 + length])
    name = old_name.rstrip(b" ")
    if name != old_name:
        if any(data[names + 1 + length : names + 4 + length]):
            raise ValueError("the resident name table has more than the module name")
        record = bytes([len(name)]) + name
        data[names : names + 1 + length] = record.ljust(1 + length, b"\0")
    return [
        ("preload pages", str(old_pages), str(pages)),
        ("flags of entry 1", f"{old_flags:02X}h", f"{ENTRY_EXPORTED_SHARED:02X}h"),
        ("module name", repr(old_name.decode("latin-1")), repr(name.decode("latin-1"))),
    ]


def main() -> int:
    args = [a for a in sys.argv[1:] if a != "--check"]
    check = len(args) != len(sys.argv) - 1
    if len(args) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    path = args[0]
    try:
        with open(path, "rb") as f:
            body, old_sum = split(f.read())
        data = bytearray(body)
        fields = fix(data)
        fields.append(("checksum", old_sum.hex() or "none", checksum(data).hex()))
    except (OSError, ValueError, IndexError, struct.error) as exc:
        print(f"vxdfix: {path}: {exc}", file=sys.stderr)
        return 1
    if check:
        wrong = [f"{name} {old}, expected {new}" for name, old, new in fields if old != new]
        if wrong:
            print(f"vxdfix: {path}: {'; '.join(wrong)}", file=sys.stderr)
        return 1 if wrong else 0
    with open(path, "wb") as f:
        f.write(data + checksum(data))
    print(f"vxdfix: {path}: " + ", ".join(f"{name} {old} -> {new}" for name, old, new in fields[:-1]) + ", checksum appended")
    return 0


if __name__ == "__main__":
    sys.exit(main())
