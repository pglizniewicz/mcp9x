#!/usr/bin/env python3
"""Sets two fields of a VxD that wlink has linked: a page count and the flags of the first entry.

    python3 -I tools/vxdfix.py FILE [--check]

wlink writes 0 as the number of preload pages in the LE header and the
flags 01h for the entry of the device descriptor block in the entry
table. In the four VxDs of Windows 98 SE that were read, the first field
holds the total number of pages of the objects that have the preload
flag, and the second holds the flags 03h (docs/TESTING.md, "The probe
driver"). The tool writes both values into the file; with --check it
writes nothing and fails when the file has other values.

Offsets in the LE header: the object table at 40h (offset) and 44h
(count), the entry table at 5Ch, the number of preload pages at 84h. An
object table entry has six 32-bit fields: virtual size, base address,
flags, first page, pages, reserved.
"""

from __future__ import annotations

import struct
import sys

LE_OBJECT_TABLE = 0x40
LE_ENTRY_TABLE = 0x5C
LE_PRELOAD_PAGES = 0x84
OBJECT_PRELOAD = 0x0040
ENTRY_32BIT = 3
ENTRY_EXPORTED_SHARED = 0x03


def fix(data: bytearray) -> tuple[int, int, int, int]:
    """Returns the old and the new number of preload pages and the old and the new entry flags."""
    le = struct.unpack_from("<I", data, 0x3C)[0]
    if data[le : le + 2] != b"LE":
        raise ValueError("no LE header")
    table, count = struct.unpack_from("<II", data, le + LE_OBJECT_TABLE)
    pages = 0
    for i in range(count):
        _, _, flags, _, npages, _ = struct.unpack_from("<6I", data, le + table + 24 * i)
        if flags & OBJECT_PRELOAD:
            pages += npages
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
    return old_pages, pages, old_flags, ENTRY_EXPORTED_SHARED


def main() -> int:
    args = [a for a in sys.argv[1:] if a != "--check"]
    check = len(args) != len(sys.argv) - 1
    if len(args) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    path = args[0]
    try:
        with open(path, "rb") as f:
            data = bytearray(f.read())
        old_pages, pages, old_flags, flags = fix(data)
    except (OSError, ValueError, struct.error) as exc:
        print(f"vxdfix: {path}: {exc}", file=sys.stderr)
        return 1
    if check:
        if (old_pages, old_flags) != (pages, flags):
            print(
                f"vxdfix: {path}: {old_pages} preload pages and entry flags {old_flags:02X}h, "
                f"expected {pages} and {flags:02X}h",
                file=sys.stderr,
            )
            return 1
        return 0
    with open(path, "wb") as f:
        f.write(data)
    print(f"vxdfix: {path}: preload pages {old_pages} -> {pages}, flags of entry 1 {old_flags:02X}h -> {flags:02X}h")
    return 0


if __name__ == "__main__":
    sys.exit(main())
