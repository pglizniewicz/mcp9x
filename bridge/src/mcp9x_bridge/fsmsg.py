"""Payloads of the FS commands (docs/PROTOCOL.md, section FS)."""

from __future__ import annotations

import struct
from datetime import UTC, datetime, timedelta

from .text import Cursor, pack_blob, pack_text, pack_u32

# Largest `length` of one FS_READ request.
READ_MAX = 0x100000

ATTRIBUTE_NAMES = {
    0x0001: "readonly",
    0x0002: "hidden",
    0x0004: "system",
    0x0010: "directory",
    0x0020: "archive",
    0x0100: "temporary",
    0x0800: "compressed",
}
ATTRIBUTE_DIRECTORY = 0x0010

# Values of GetDriveType.
DRIVE_TYPE_NAMES = {
    0: "unknown",
    1: "no_root_dir",
    2: "removable",
    3: "fixed",
    4: "remote",
    5: "cdrom",
    6: "ramdisk",
}

_FILETIME_EPOCH = datetime(1601, 1, 1, tzinfo=UTC)
_U32_PAIR = struct.Struct("<II")


def filetime_to_iso(low: int, high: int) -> str | None:
    """Converts a FILETIME (100 ns units since 1601, UTC) to ISO 8601 text.

    Returns None for the value 0, which the file system gives for a time
    that it does not keep.
    """
    ticks = low | high << 32
    if ticks == 0:
        return None
    try:
        moment = _FILETIME_EPOCH + timedelta(microseconds=ticks // 10)
    except OverflowError:
        return None
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def attribute_names(attributes: int) -> list[str]:
    """Names of the file attribute bits that are set."""
    return [name for bit, name in ATTRIBUTE_NAMES.items() if attributes & bit]


def _entry(attributes: int, size: int) -> dict[str, object]:
    return {
        "is_directory": bool(attributes & ATTRIBUTE_DIRECTORY),
        "size": size,
        "attributes": attribute_names(attributes),
    }


def pack_fs_list(directory: str, pattern: str, max_items: int, codec: str) -> bytes:
    return pack_text(directory, codec) + pack_text(pattern, codec) + pack_u32(max_items)


def parse_fs_list(payload: bytes, codec: str) -> dict[str, object]:
    """Returns `truncated` and `entries` of an FS_LIST response."""
    cursor = Cursor(payload)
    truncated = bool(cursor.u8())
    entries = []
    for _ in range(cursor.u32()):
        attributes = cursor.u32()
        size_low, size_high = cursor.u32(), cursor.u32()
        mtime_low, mtime_high = cursor.u32(), cursor.u32()
        entry: dict[str, object] = {"name": cursor.text(codec)}
        entry["short_name"] = cursor.text(codec)
        entry.update(_entry(attributes, size_low | size_high << 32))
        entry["modified"] = filetime_to_iso(mtime_low, mtime_high)
        entries.append(entry)
    cursor.expect_end()
    return {"truncated": truncated, "entries": entries}


def pack_path(path: str, codec: str) -> bytes:
    """Request of FS_STAT, FS_DELETE, FS_MKDIR and FS_RMDIR."""
    return pack_text(path, codec)


def parse_fs_stat(payload: bytes) -> dict[str, object]:
    cursor = Cursor(payload)
    attributes = cursor.u32()
    size_low, size_high = cursor.u32(), cursor.u32()
    times = [filetime_to_iso(cursor.u32(), cursor.u32()) for _ in range(3)]
    cursor.expect_end()
    result = _entry(attributes, size_low | size_high << 32)
    result.update(created=times[0], accessed=times[1], modified=times[2])
    return result


def pack_fs_read(path: str, offset: int, length: int, codec: str) -> bytes:
    return (
        pack_text(path, codec)
        + _U32_PAIR.pack(offset & 0xFFFFFFFF, offset >> 32)
        + pack_u32(length)
    )


def parse_fs_read(payload: bytes) -> tuple[int, bytes]:
    """Returns the size of the file and the bytes read."""
    cursor = Cursor(payload)
    size_low, size_high = cursor.u32(), cursor.u32()
    data = cursor.blob()
    cursor.expect_end()
    return size_low | size_high << 32, data


def fs_write_prefix(path: str, offset: int, flags: int, codec: str) -> bytes:
    """The FS_WRITE request up to the `blob` of the data."""
    return (
        pack_text(path, codec)
        + _U32_PAIR.pack(offset & 0xFFFFFFFF, offset >> 32)
        + bytes([flags])
    )


def pack_fs_write(path: str, offset: int, flags: int, data: bytes, codec: str) -> bytes:
    return fs_write_prefix(path, offset, flags, codec) + pack_blob(data)


def parse_fs_write(payload: bytes) -> int:
    """Returns the number of bytes written."""
    cursor = Cursor(payload)
    written = cursor.u32()
    cursor.expect_end()
    return written


def pack_fs_move(source: str, destination: str, codec: str) -> bytes:
    return pack_text(source, codec) + pack_text(destination, codec)


def parse_fs_drives(payload: bytes, codec: str) -> list[dict[str, object]]:
    cursor = Cursor(payload)
    drives = []
    for _ in range(cursor.u32()):
        letter, kind, ready = cursor.u8(), cursor.u8(), cursor.u8()
        total_kb, free_kb = cursor.u32(), cursor.u32()
        drives.append(
            {
                "letter": chr(letter),
                "type": DRIVE_TYPE_NAMES.get(kind, str(kind)),
                "ready": bool(ready),
                "total_kb": total_kb,
                "free_kb": free_kb,
                "label": cursor.text(codec),
                "file_system": cursor.text(codec),
            }
        )
    cursor.expect_end()
    return drives
