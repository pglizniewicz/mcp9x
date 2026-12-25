"""Payloads of the HW commands (docs/PROTOCOL.md, HW)."""

from __future__ import annotations

import struct
from collections.abc import Sequence
from dataclasses import dataclass

from . import proto
from .text import Cursor, PayloadError, pack_blob

SECTOR_SIZE = 512
# Largest number of sectors of one HW_SECTOR_READ or HW_SECTOR_WRITE.
SECTORS_MAX = 64
# Largest number of sectors that the driver passes to the BIOS in one call.
DISK_PART = 7
PORT_WIDTHS = (1, 2, 4)
# Largest number of bytes of one HW_PHYS_READ or HW_KERN_READ.
MEMORY_MAX = 0x10000
# Largest number of bytes that the bridge sends in one HW_PHYS_WRITE: the
# request with its header has to fit into one frame.
MEMORY_WRITE_MAX = 0x8000
# The bytes of an HW_PHYS_WRITE before the data. A frame of a session can be
# smaller than the sum of MEMORY_WRITE_MAX and these bytes (MaxPayload in
# MCP9X.INI).
MEMORY_WRITE_HEAD = 8

_PORT_READ = struct.Struct("<HB")
_PORT_WRITE = struct.Struct("<HBI")
_SECTOR_READ = struct.Struct("<BIH")
_SECTOR_WRITE = struct.Struct("<BI")
_VOL_LOCK = struct.Struct("<BBH")
_PHYS_READ = struct.Struct("<IIB")
_RANGE = struct.Struct("<II")
_IO_STEP = struct.Struct("<BBHI")
_DISK_INFO = struct.Struct("<BBIHHB")
_DISK_READ = struct.Struct("<BIHB")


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


def pack_phys_read(address: int, length: int, device: bool) -> bytes:
    return _PHYS_READ.pack(address, length, proto.PHYS_DEVICE if device else 0)


def pack_phys_write(address: int, data: bytes) -> bytes:
    return address.to_bytes(4, "little") + pack_blob(data)


def pack_disk_info(disk: int) -> bytes:
    return bytes([disk])


@dataclass(frozen=True)
class DiskInfo:
    """The response of HW_DISK_INFO."""

    disks: int
    extended: bool
    sectors: int
    cylinders: int
    heads: int
    per_track: int


def parse_disk_info(payload: bytes) -> DiskInfo:
    if len(payload) != _DISK_INFO.size:
        raise PayloadError(f"HW_DISK_INFO returned {len(payload)} bytes")
    disks, flags, sectors, cylinders, heads, per_track = _DISK_INFO.unpack(payload)
    extended = bool(flags & proto.DISK_EXTENDED)
    return DiskInfo(disks, extended, sectors, cylinders, heads, per_track)


def pack_disk_read(disk: int, lba: int, count: int, flush: bool) -> bytes:
    return _DISK_READ.pack(disk, lba, count, proto.DISK_FLUSH if flush else 0)


def pack_disk_write(disk: int, sector: int, data: bytes) -> bytes:
    return _SECTOR_WRITE.pack(disk, sector) + pack_blob(data)


def pack_disk_lock(disk: int) -> bytes:
    """The request of HW_DISK_LOCK and of HW_DISK_UNLOCK."""
    return bytes([disk])


def pack_kern_read(address: int, length: int) -> bytes:
    return _RANGE.pack(address, length)


def pack_io_seq(steps: Sequence[tuple[str, int, int, int]]) -> bytes:
    """An HW_IO_SEQ request; a step is (op, port, width, value)."""
    ops = {"in": proto.IO_IN, "out": proto.IO_OUT}
    return bytes([len(steps)]) + b"".join(
        _IO_STEP.pack(ops[op], width, port, value) for op, port, width, value in steps
    )


def parse_io_seq(payload: bytes, count: int) -> list[int]:
    """One value for each step; the value of an 'out' step is 0."""
    cursor = Cursor(payload)
    values = [cursor.u32() for _ in range(count)]
    cursor.expect_end()
    return values


def parse_memory(payload: bytes, length: int) -> bytes:
    """The data of an HW_PHYS_READ or HW_KERN_READ response."""
    cursor = Cursor(payload)
    data = cursor.blob()
    cursor.expect_end()
    if len(data) != length:
        raise PayloadError(f"the daemon returned {len(data)} bytes for {length}")
    return data


def drive_number(letter: str) -> int:
    """The drive number of the HW commands for a letter: 0 = A:, 2 = C:."""
    name = letter.strip().rstrip(":\\").upper()
    if len(name) != 1 or not "A" <= name <= "Z":
        raise ValueError(f"{letter!r} is not a drive letter")
    return ord(name) - ord("A")
