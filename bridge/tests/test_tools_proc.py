"""The process tools, through an MCP client in process and the fake daemon."""

from __future__ import annotations

from pathlib import Path

from fakeguest import FakeGuest
from mcp9x_bridge import proto
from mcp9x_bridge.audit import AuditLog
from support import audit_lines, tool_commands, tools_for

GENERAL_AND_PROCMEM = proto.W_GENERAL | proto.W_PROCMEM


async def test_proc_list_names_the_daemon(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        listing = await tools.call("proc_list")
    by_name = {process["name"]: process for process in listing["processes"]}
    by_pid = {process["pid"]: process for process in listing["processes"]}
    assert listing["count"] == len(listing["processes"]) == 5
    # The worker of the daemon is the last one; its parent is the supervisor.
    supervisor = by_pid[by_name["MCP9X.EXE"]["parent_pid"]]
    assert supervisor["name"] == "MCP9X.EXE"
    assert supervisor["parent_pid"] == by_name["EXPLORER.EXE"]["pid"]
    assert by_name["MCP9X.EXE"] == {
        "pid": guest.win.daemon_pid,
        "parent_pid": supervisor["pid"],
        "threads": 6,
        "priority": 8,
        "exe": "C:\\MCP9X\\MCP9X.EXE",
        "name": "MCP9X.EXE",
    }


async def test_proc_exec_starts_a_program_and_proc_kill_ends_it(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest) as tools:
        started = await tools.call("proc_exec", command="notepad.exe")
        pid = started["pid"]
        assert pid in guest.win.processes
        assert guest.win.desk.top[0].cls == "Notepad"
        killed = await tools.call("proc_kill", pid=pid, exit_code=7)
        assert pid not in guest.win.processes
        assert "Notepad" not in [window.cls for window in guest.win.desk.top]
        again = await tools.error("proc_kill", pid=pid)
        own = await tools.error("proc_kill", pid=guest.win.daemon_pid)
        unknown = await tools.error("proc_exec", command="C:\\NONE\\TOOL.EXE /x")
        empty = await tools.error("proc_exec", command="  ")
        hidden = await tools.error("proc_exec", command="notepad", window="tray")
    assert started == {"pid": pid, "exited": False, "exit_code": None}
    assert killed == {"pid": pid, "ok": True}
    assert "E_WIN32 87" in again
    assert "No process has this pid" in again
    assert "the one of the daemon itself" in own
    assert "E_WIN32 2" in unknown
    assert "was not found" in unknown
    assert "command is empty" in empty
    assert "normal, hidden or minimized" in hidden


async def test_proc_exec_decodes_captured_output_from_the_oem_code_page(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest) as tools:
        echo = await tools.call(
            "proc_exec", command="echo Za\u017c\u00f3\u0142\u0107", capture_output=True
        )
        version = await tools.call(
            "proc_exec", command="ver", capture_output=True, max_output=10
        )
    # The fake prints in code page 852; the same bytes in 1250 read otherwise.
    assert echo["output"] == "Za\u017c\u00f3\u0142\u0107\r\n"
    assert (echo["exited"], echo["exit_code"], echo["output_bytes"]) == (True, 0, 8)
    assert version["output"] == "\r\nWindows "
    assert version["output_bytes"] == 10


async def test_proc_exec_sets_the_deadline_above_the_wait(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        # The fake answers E_TIMEOUT when the deadline of the request does
        # not exceed the wait, as the daemon does for a program that runs on.
        waited = await tools.call("proc_exec", command="notepad", wait_ms=20000)
        too_long = await tools.error("proc_exec", command="notepad", wait_ms=700000)
    assert waited["exited"] is False
    assert "wait_ms must be from 0 to 600000" in too_long


async def test_proc_read_memory(guest: FakeGuest) -> None:
    pid = guest.win.daemon_pid
    guest.win.processes[pid].image[2:6] = b"\x90\x00\x03\x00"
    async with tools_for(guest) as tools:
        head = await tools.call(
            "proc_read_memory", pid=pid, address="0x400000", length=6
        )
        raw = await tools.call(
            "proc_read_memory", pid=pid, address=0x400002, length=2, encoding="base64"
        )
        outside = await tools.error(
            "proc_read_memory", pid=pid, address=0x10000, length=16
        )
        text = await tools.error("proc_read_memory", pid=pid, address="base", length=1)
    assert head == {
        "pid": pid,
        "address": 0x400000,
        "bytes": 6,
        "encoding": "hex",
        "hex": "4d5a90000300",
    }
    assert raw["base64"] == "kAA="
    assert "E_WIN32 299" in outside
    assert "address is not a number" in text


async def test_proc_write_memory_needs_procmem_on_both_sides(
    guest: FakeGuest, tmp_path: Path
) -> None:
    pid = guest.win.daemon_pid
    arguments = {"pid": pid, "address": "0x400010", "data_hex": "de ad be ef"}
    log = tmp_path / "audit.jsonl"
    async with tools_for(guest) as tools:
        bridge_off = await tools.error("proc_write_memory", **arguments)
    assert "write class procmem is off in the configuration of the bridge" in bridge_off
    assert guest.connections == 0

    async with tools_for(
        guest, audit=AuditLog(log), write_classes=GENERAL_AND_PROCMEM
    ) as tools:
        daemon_off = await tools.error("proc_write_memory", **arguments)
        assert "write class procmem is off on the daemon" in daemon_off
        assert "key ProcMem" in daemon_off
        assert tool_commands(guest) == []
    guest.write_classes = GENERAL_AND_PROCMEM
    async with tools_for(
        guest, audit=AuditLog(log), write_classes=GENERAL_AND_PROCMEM
    ) as tools:
        written = await tools.call("proc_write_memory", **arguments)
        bad = await tools.error(
            "proc_write_memory", pid=pid, address=0x400010, data_hex="xyz"
        )
    assert written == {"pid": pid, "address": 0x400010, "bytes_written": 4, "ok": True}
    assert guest.win.processes[pid].image[0x10:0x14] == b"\xde\xad\xbe\xef"
    assert "not hexadecimal text" in bad
    assert [(line["tool"], line["status"]) for line in audit_lines(log)] == [
        ("proc_write_memory", "refused"),
        ("proc_write_memory", "OK"),
        ("proc_write_memory", "refused"),
    ]


async def test_process_changes_need_the_write_class(guest: FakeGuest) -> None:
    async with tools_for(guest, write_classes=0) as tools:
        kill = await tools.error("proc_kill", pid=guest.win.daemon_pid + 1)
        run = await tools.error("proc_exec", command="notepad")
        listing = await tools.call("proc_list")
    assert "write class general is off" in kill
    assert "write class general is off" in run
    assert listing["count"] == 5
    assert tool_commands(guest) == [proto.PROC_LIST]
