"""Payloads of the HW commands that need no driver (docs/PROTOCOL.md, HW)."""

from __future__ import annotations

import struct

from .text import Cursor, pack_blob

SECTOR_SIZE = 512
# Largest number of sectors of one HW_SECTOR_READ or HW_SECTOR_WRITE.
SECTORS_MAX = 64
PORT_WIDTHS = (1, 2, 4)

_PORT_READ = struct.Struct("<HB")
_PORT_WRITE = struct.Struct("<HBI")
_SECTOR_READ = struct.Struct("<BIH")
_SECTOR_WRITE = struct.Struct("<BI")
_VOL_LOCK = struct.Struct("<BBH")


def pack_port_read(port: int, width: int) -> bytes:
    return _PORT_READ.pack(port, width)


def parse_port_read(payload: bytes) -> int:
    cursor = Cursor(payload)
    value = cursor.u32()
    cursor.expect_end()
    return value


def pack_port_write(port: int, width: int, value: int) -> bytes:
    return _PORT_WRITE.pack(port, width, value)


def pack_sector_read(drive: int, sector: int, count: int) -> bytes:
    return _SECTOR_READ.pack(drive, sector, count)


def pack_sector_write(drive: int, sector: int, data: bytes) -> bytes:
    return _SECTOR_WRITE.pack(drive, sector) + pack_blob(data)


def pack_vol_lock(drive: int, level: int, permissions: int) -> bytes:
    return _VOL_LOCK.pack(drive, level, permissions)


def pack_vol_unlock(drive: int) -> bytes:
    return bytes([drive])


def drive_number(letter: str) -> int:
    """The drive number of the HW commands for a letter: 0 = A:, 2 = C:."""
    name = letter.strip().rstrip(":\\").upper()
    if len(name) != 1 or not "A" <= name <= "Z":
        raise ValueError(f"{letter!r} is not a drive letter")
    return ord(name) - ord("A")
