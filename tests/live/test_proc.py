"""Live tests of the PROC commands: through the client of the bridge and
through the MCP tools (proc_*).

A test ends every process that it started.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import pytest
from mcp9x_bridge import procmsg, proto

if TYPE_CHECKING:
    from conftest import Guest, GuestRun

MARK = "MCP9X-LIVE-4711"


def daemon_name(guest: Guest) -> str:
    """The file name of the daemon program, in capital letters."""
    return str(guest.system["exe_path"]).rpartition("\\")[2].upper()


def daemons_of(guest: Guest, processes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The processes that run the program of the daemon."""
    name = daemon_name(guest)
    return [process for process in processes if process["name"].upper() == name]


def worker_of(guest: Guest, processes: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The worker process of the daemon: its parent is the supervisor.

    Both run the program of the daemon. Returns None when the list does
    not show the pair.
    """
    daemons = daemons_of(guest, processes)
    pids = {process["pid"] for process in daemons}
    workers = [process for process in daemons if process["parent_pid"] in pids]
    return workers[0] if len(workers) == 1 else None


async def start_lasting(guest: Guest) -> int:
    """Starts a program that runs until it is ended; returns its pid.

    Notepad runs on Windows 9x and on Wine with a display. Without a
    display it ends at once, and PING runs in its place.
    """
    for command, window in (
        ("notepad.exe", "normal"),
        ("ping -n 60 127.0.0.1", "hidden"),
    ):
        started = await guest.call("proc_exec", command=command, window=window)
        pid = started["pid"]
        guest.later(lambda pid=pid: guest.end_process(pid))
        for _ in range(8):
            if not await guest.alive(pid):
                break
            await asyncio.sleep(0.25)
        else:
            return pid
    pytest.skip("no program of this guest keeps running after its start")


def test_process_list_has_the_daemon(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        listing = await guest.call("proc_list")
        processes = listing["processes"]
        assert listing["count"] == len(processes) > 1
        pids = [process["pid"] for process in processes]
        assert len(set(pids)) == len(pids)
        exe = str(guest.system["exe_path"])
        daemons = daemons_of(guest, processes)
        assert daemons, [process["exe"] for process in processes]
        assert all(process["threads"] >= 1 for process in daemons)
        assert all(exe.upper().endswith(p["exe"].upper()) for p in daemons)

        raw = procmsg.parse_proc_list(
            await guest.client.request(proto.PROC_LIST), guest.codec
        )
        assert {process["pid"] for process in daemons} <= {p["pid"] for p in raw}

    guest_run(scenario)


def test_captured_output_of_a_command(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        echo = await guest.call(
            "proc_exec", command=f"echo {MARK}", capture_output=True
        )
        assert echo["exited"] is True
        assert isinstance(echo["exit_code"], int)
        assert MARK in echo["output"]
        assert echo["output_bytes"] >= len(MARK)
        assert echo["pid"] > 0

        short = await guest.call(
            "proc_exec", command=f"echo {MARK}", capture_output=True, max_output=5
        )
        assert short["output_bytes"] == 5
        assert echo["output"].startswith(short["output"])

        windows = str(guest.system["windows_dir"])
        where = await guest.call(
            "proc_exec", command="cd", directory=windows, capture_output=True
        )
        assert windows.upper() in where["output"].upper()

    guest_run(scenario)


def test_a_file_typed_by_the_command_processor(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        path = await guest.scratch_dir() + "\\TYPED.TXT"
        await guest.call("fs_write", path=path, content=f"{MARK} one\r\n{MARK} two\r\n")
        typed = await guest.call(
            "proc_exec", command=f"type {path}", capture_output=True
        )
        assert typed["exited"] is True
        assert typed["output"].split() == [MARK, "one", MARK, "two"]

    guest_run(scenario)


def test_start_wait_and_kill(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        pid = await start_lasting(guest)
        entry = next(p for p in await guest.processes() if p["pid"] == pid)
        assert entry["threads"] >= 1
        assert entry["name"]

        killed = await guest.call("proc_kill", pid=pid, exit_code=3)
        assert killed == {"pid": pid, "ok": True}
        assert await guest.wait_for(lambda: gone(guest, pid), 8.0)

        missing = await guest.error("proc_exec", command="MCP9X-NO-SUCH-PROGRAM.EXE")
        assert "E_WIN32" in missing

    guest_run(scenario)


async def gone(guest: Guest, pid: int) -> bool:
    return not await guest.alive(pid)


def test_wait_that_ends_before_the_program(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        # A program with a window runs on: the wait of 1.5 s ends first.
        started = await guest.call("proc_exec", command="notepad.exe", wait_ms=1500)
        pid = started["pid"]
        guest.later(lambda: guest.end_process(pid))
        if started["exited"]:
            pytest.skip("Notepad ended at once (Wine without a display)")
        assert started == {"pid": pid, "exited": False, "exit_code": None}
        assert await guest.alive(pid)
        await guest.call("proc_kill", pid=pid)
        assert await guest.wait_for(lambda: gone(guest, pid), 8.0)

    guest_run(scenario)


def test_daemon_refuses_to_end_itself(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        worker = worker_of(guest, await guest.processes())
        if worker is None:
            pytest.skip("the process list does not show the worker of the daemon")
        refused = await guest.error("proc_kill", pid=worker["pid"])
        assert "E_BAD_ARGS" in refused
        assert "the daemon itself" in refused
        assert await guest.alive(worker["pid"])
        assert (await guest.call("sys_ping", data="still here"))["ok"] is True

    guest_run(scenario)


def test_memory_of_the_daemon_starts_with_the_exe_header(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        worker = worker_of(guest, await guest.processes())
        if worker is None:
            pytest.skip("the process list does not show the worker of the daemon")
        pid = worker["pid"]
        head = await guest.call(
            "proc_read_memory", pid=pid, address="0x400000", length=64
        )
        assert head["bytes"] == 64
        assert head["hex"].startswith("4d5a")
        raw = procmsg.parse_blob(
            await guest.client.request(
                proto.PROC_READ_MEM, procmsg.pack_proc_read_mem(pid, 0x400000, 64)
            )
        )
        assert raw.hex() == head["hex"]

    guest_run(scenario)


def test_memory_write_needs_the_class_on_the_daemon(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        if guest.session.write_classes & proto.W_PROCMEM:
            pytest.skip("the daemon has the write class procmem on")
        worker = worker_of(guest, await guest.processes())
        pid = worker["pid"] if worker else 1
        refused = await guest.error(
            "proc_write_memory", pid=pid, address="0x400000", data_hex="4d"
        )
        assert "write class procmem is off on the daemon" in refused
        assert "Nothing was sent" in refused

    guest_run(scenario)
