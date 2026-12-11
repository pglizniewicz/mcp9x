"""Payloads of the PROC commands (docs/PROTOCOL.md, section PROC)."""

from __future__ import annotations

import struct

from .text import Cursor, pack_blob, pack_text

# Largest `length` of PROC_READ_MEM and largest `max_output` of PROC_EXEC.
READ_MAX = 0x100000
# PROC_EXEC: the command is shorter than this many bytes.
COMMAND_MAX = 1024

_U32_2 = struct.Struct("<II")
_U32_3 = struct.Struct("<III")


def parse_proc_list(payload: bytes, codec: str) -> list[dict[str, object]]:
    cursor = Cursor(payload)
    processes = []
    for _ in range(cursor.u32()):
        pid, parent_pid, threads, priority = (cursor.u32() for _ in range(4))
        processes.append(
            {
                "pid": pid,
                "parent_pid": parent_pid,
                "threads": threads,
                "priority": priority,
                "exe": cursor.text(codec),
            }
        )
    cursor.expect_end()
    return processes


def pack_proc_kill(pid: int, exit_code: int) -> bytes:
    return _U32_2.pack(pid, exit_code)


def pack_proc_exec(
    flags: int, wait_ms: int, max_output: int, command: str, directory: str, codec: str
) -> bytes:
    return (
        _U32_3.pack(flags, wait_ms, max_output)
        + pack_text(command, codec)
        + pack_text(directory, codec)
    )


def parse_proc_exec(payload: bytes) -> dict[str, object]:
    """Returns pid, exited, exit_code (None while the process runs) and output.

    The `exit_code` field is present in every response; it has a meaning
    only when `exited` is set.
    """
    cursor = Cursor(payload)
    pid = cursor.u32()
    exited = bool(cursor.u8())
    exit_code = cursor.u32()
    output = cursor.blob()
    cursor.expect_end()
    return {
        "pid": pid,
        "exited": exited,
        "exit_code": exit_code if exited else None,
        "output": output,
    }


def pack_proc_read_mem(pid: int, address: int, length: int) -> bytes:
    return _U32_3.pack(pid, address, length)


def parse_blob(payload: bytes) -> bytes:
    """A response that is one `blob` (PROC_READ_MEM, HW_SECTOR_READ)."""
    cursor = Cursor(payload)
    data = cursor.blob()
    cursor.expect_end()
    return data


def pack_proc_write_mem(pid: int, address: int, data: bytes) -> bytes:
    return _U32_2.pack(pid, address) + pack_blob(data)
