"""The tool sys_reset, through an MCP client in process and the fake daemon."""

from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING

import pytest
from mcp9x_bridge import proto
from mcp9x_bridge.audit import AuditLog
from mcp9x_bridge.tools_sys import (
    NEW_WINDOWS,
    NEW_WORKER,
    SAME_WORKER,
    WAIT_HARD_S,
    daemon_after_reset,
    late_note,
)
from support import audit_lines, sent, tools_for, wait_until

if TYPE_CHECKING:
    from pathlib import Path

    from fakeguest import FakeGuest


async def test_sys_reset_sends_the_mode_and_the_force_flag(
    guest: FakeGuest, tmp_path: Path
) -> None:
    log = tmp_path / "audit.jsonl"
    async with tools_for(guest, audit=AuditLog(log)) as tools:
        restart = await tools.call("sys_reset")
        down = await tools.call("sys_reset", mode="shutdown", force=True)
        # A wait is used with the mode restart only.
        off = await tools.call("sys_reset", mode="logoff", wait_s=30)
    assert (restart["mode"], restart["force"], restart["accepted"]) == (
        "restart",
        False,
        True,
    )
    assert "sys_health" in restart["note"]
    assert (down["mode"], down["force"]) == ("shutdown", True)
    assert "restarted" not in off
    assert guest.resets == [(0, 0), (1, 1), (2, 0)]
    lines = audit_lines(log)
    assert [(line["tool"], line["status"]) for line in lines] == [
        ("sys_reset", "OK")
    ] * 3
    assert all(line["destructive"] is True for line in lines)


async def test_sys_reset_checks_before_sending(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        mode = await tools.error("sys_reset", mode="reboot")
        wait = await tools.error("sys_reset", wait_s=901)
    async with tools_for(guest, write_classes=0) as tools:
        off = await tools.error("sys_reset")
    assert "mode must be 'restart', 'shutdown', 'logoff' or 'hard'" in mode
    assert "wait_s must be from 0 to 900; it is 901" in wait
    assert "write class general is off in the configuration of the bridge" in off
    assert guest.resets == []
    assert sent(guest, proto.SYS_RESET) == 0


async def test_second_sys_reset_is_busy_while_the_first_has_not_returned(
    guest: FakeGuest,
) -> None:
    guest.reset_holds = True
    async with tools_for(guest) as tools:
        await tools.call("sys_reset")
        busy = await tools.error("sys_reset", force=True)
    # E_BUSY has two causes; the hint names both.
    assert "E_BUSY" in busy
    assert "An earlier sys_reset has not finished" in busy
    assert "a worker of the daemon is still in an earlier request" in busy
    assert guest.resets == [(0, 0)]


async def test_sys_reset_waits_until_the_restarted_guest_answers(
    guest: FakeGuest,
) -> None:
    guest.reset_restarts = True
    guest.restart_delay = 0.3
    guest.uptime_offset_ms = 600000
    async with tools_for(guest) as tools:
        done = await tools.call("sys_reset", force=True, wait_s=20)
        ping = await tools.call("sys_ping", data="back")
        health = await tools.call("sys_health")
    assert (done["mode"], done["force"], done["accepted"]) == ("restart", True, True)
    assert done["restarted"] is True
    assert 0 < done["seconds"] < 10
    assert done["uptime_ms"] < 10000
    assert "note" not in done
    assert ping["ok"] is True
    # The supervisor of the new run of Windows has restarted no worker.
    assert health["health"]["restarts"] == 0
    assert guest.resets == [(0, 1)]


async def test_sys_reset_soon_after_the_start_of_windows_is_a_restart(
    guest: FakeGuest,
) -> None:
    # Windows had run for a tenth of a second when the reset was called.
    # The daemon of the next run answers when its tick count has passed
    # that: the count alone does not show the restart.
    guest.reset_restarts = True
    guest.restart_delay = 0.1
    guest.tick_base_ms = 100
    async with tools_for(guest) as tools:
        before = await tools.call("sys_health")
        done = await tools.call("sys_reset", force=True, wait_s=20)
        health = await tools.call("sys_health")
    assert done["restarted"] is True
    assert "note" not in done
    assert health["health"]["tick"] > before["health"]["tick"]
    assert health["health"]["restarts"] == 0


def answer(tick: int, uptime_ms: int, restarts: int) -> dict[str, object]:
    return {"tick": tick, "uptime_ms": uptime_ms, "restarts": restarts}


@pytest.mark.parametrize(
    ("before", "now", "daemon"),
    [
        # The same worker, also when the guest clock is slow: 2 s later.
        (answer(600000, 500000, 0), answer(602000, 502000, 0), SAME_WORKER),
        (answer(600000, 500000, 3), answer(600001, 500001, 3), SAME_WORKER),
        # The supervisor started the worker again; Windows went on.
        (answer(600000, 500000, 0), answer(609000, 1000, 1), NEW_WORKER),
        (answer(600000, 500000, 3), answer(609000, 8999, 5), NEW_WORKER),
        # The tick count went back: Windows restarted.
        (answer(600000, 500000, 0), answer(31000, 900, 0), NEW_WINDOWS),
        (answer(600000, 500000, 3), answer(31000, 900, 0), NEW_WINDOWS),
        # A reset 2 s after the daemon of this run started, and the first
        # answer of the next run at a later tick: another supervisor (the
        # restart count did not grow) whose worker started at another tick.
        (answer(32000, 2000, 0), answer(33000, 1500, 0), NEW_WINDOWS),
        (answer(32000, 2000, 2), answer(33000, 1500, 0), NEW_WINDOWS),
        # The same, and the worker of the next run ended once: its start
        # lies before the tick of the reset, which no worker of the old run
        # that started after the reset can have.
        (answer(40000, 10000, 0), answer(41000, 9500, 1), NEW_WINDOWS),
        # Windows had run for more than 24.8 days: the count is in the upper
        # half of its 32 bits, and after the restart it is small.
        (answer(0xF0000000, 5000, 0), answer(31000, 900, 0), NEW_WINDOWS),
        # The count passed 2**32 without a restart: the same worker.
        (answer(0xFFFFFF00, 5000, 0), answer(0x00000100, 5512, 0), SAME_WORKER),
    ],
)
def test_daemon_after_reset(
    before: dict[str, object], now: dict[str, object], daemon: str
) -> None:
    assert daemon_after_reset(before, now) == daemon


async def test_sys_reset_reports_a_guest_that_did_not_restart(guest: FakeGuest) -> None:
    # A program asks about unsaved data: Windows does not restart.
    guest.reset_holds = True
    guest.uptime_offset_ms = 600000
    async with tools_for(guest) as tools:
        done = await tools.call("sys_reset", wait_s=1)
    assert (done["accepted"], done["restarted"], done["answers"]) == (True, False, True)
    assert done["daemon"] == "same worker"
    assert "the daemon of before the call still answers" in done["note"]
    assert "a question dialog of a program" in done["note"]
    assert "ui_get_window_tree" in done["note"]
    assert "uptime_ms" not in done


async def test_sys_reset_does_not_take_a_slow_guest_clock_for_a_restart(
    guest: FakeGuest,
) -> None:
    # The daemon of before the reset answers for the whole wait, and the
    # clock of the guest runs at a tenth of the speed of the host: its
    # uptime falls behind the time of the host by 0.9 s every second.
    guest.reset_holds = True
    guest.uptime_offset_ms = 600000
    guest.clock_rate = 0.1
    async with tools_for(guest) as tools:
        before = time.monotonic()
        done = await tools.call("sys_reset", wait_s=5)
        took = time.monotonic() - before
        health = await tools.call("sys_health")
    assert (done["restarted"], done["answers"]) == (False, True)
    assert "the daemon of before the call still answers" in done["note"]
    # The wait lasted its time; the bound leaves a second for a busy host.
    assert 4.7 <= done["seconds"] <= 6.0
    assert 4.7 <= took < 6.5
    # One poll a second, each answered by the same worker.
    assert 3 <= sent(guest, proto.SYS_HEALTH) - 1 <= 7
    assert health["health"]["restarts"] == 0
    assert guest.resets == [(0, 0)]


async def test_sys_reset_does_not_take_a_restart_of_the_worker_for_one_of_windows(
    guest: FakeGuest,
) -> None:
    # The worker of the daemon ends during the wait and its supervisor
    # starts the next one: the uptime of the worker starts at zero, the
    # tick count of Windows goes on.
    guest.reset_holds = True
    guest.uptime_offset_ms = 600000
    guest.restart_delay = 0.2
    async with tools_for(guest) as tools:
        call = asyncio.create_task(tools.call("sys_reset", wait_s=4))
        await wait_until(lambda: bool(guest.resets))
        guest.end_worker()
        done = await call
        health = await tools.call("sys_health")
    assert (done["restarted"], done["answers"]) == (False, True)
    assert done["daemon"] == "new worker"
    assert "started the worker again" in done["note"]
    assert "question dialog" not in done["note"]
    assert health["health"]["restarts"] == 1
    assert health["health"]["uptime_ms"] < 10000
    assert health["health"]["tick"] > 3600000


async def test_sys_reset_wait_ends_on_time_when_the_guest_stops_answering(
    guest: FakeGuest,
) -> None:
    # After the reset the guest accepts connections and answers nothing,
    # as a machine that is going down. A request waits 6 s for its answer;
    # the wait of 3 s ends after 3 s (the bound leaves a second for a busy
    # host).
    guest.reset_holds = True
    async with tools_for(guest) as tools:
        before = time.monotonic()
        call = asyncio.create_task(tools.call("sys_reset", wait_s=3))
        await wait_until(lambda: bool(guest.resets))
        guest.silent = True
        done = await call
        took = time.monotonic() - before
    assert (done["restarted"], done["answers"]) == (False, False)
    assert "No daemon answered at the end of the 3 s" in done["note"]
    assert 2.7 <= done["seconds"] <= 4.2
    assert 2.7 <= took < 4.6


async def test_sys_reset_during_a_ui_stall(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        guest.set_ui_stalled(True)
        stalled = await tools.error("sys_reset")
    assert "E_UI_STALLED" in stalled
    assert guest.resets == []


async def test_the_default_of_wait_s_is_240_for_the_hard_mode_and_0_for_the_others(
    guest: FakeGuest, tmp_path: Path
) -> None:
    log = tmp_path / "audit.jsonl"
    async with tools_for(guest, audit=AuditLog(log)) as tools:
        for mode in ("restart", "shutdown", "logoff"):
            await tools.call("sys_reset", mode=mode)
        await tools.error("sys_reset", mode="hard")
        await tools.error("sys_reset", mode="hard", wait_s=0)
    waits = [line["arguments"]["wait_s"] for line in audit_lines(log)]
    assert waits == [0, 0, 0, 240, 0]
    assert WAIT_HARD_S == 240


async def test_the_hard_mode_sends_its_number_and_waits_for_the_next_windows(
    guest: FakeGuest, tmp_path: Path
) -> None:
    log = tmp_path / "audit.jsonl"
    guest.caps |= proto.CAP_HARD_RESET
    guest.reset_restarts = True
    guest.restart_delay = 0.3
    guest.uptime_offset_ms = 600000
    async with tools_for(guest, audit=AuditLog(log)) as tools:
        # The force flag is not sent: the daemon does not read it.
        done = await tools.call("sys_reset", mode="hard", force=True)
        health = await tools.call("sys_health")
    assert (done["mode"], done["accepted"], done["restarted"]) == ("hard", True, True)
    assert 0 < done["seconds"] < 10
    assert "note" not in done
    assert health["health"]["restarts"] == 0
    assert guest.resets == [(proto.RESET_HARD, 0)]
    assert proto.RESET_HARD == 3
    (line,) = audit_lines(log)
    assert (line["tool"], line["status"], line["destructive"]) == (
        "sys_reset",
        "OK",
        True,
    )
    assert line["arguments"] == {"mode": "hard", "force": True, "wait_s": WAIT_HARD_S}


async def test_the_hard_mode_is_accepted_where_the_other_modes_are_refused(
    guest: FakeGuest,
) -> None:
    guest.caps |= proto.CAP_HARD_RESET
    guest.reset_holds = True
    guest.hard_holds = True
    async with tools_for(guest) as tools:
        # A reset of another mode has not returned.
        await tools.call("sys_reset")
        busy = await tools.error("sys_reset")
        guest.set_ui_stalled(True)
        stalled = await tools.error("sys_reset", mode="logoff")
        hard = await tools.call("sys_reset", mode="hard", wait_s=0)
        again = await tools.error("sys_reset", mode="hard", wait_s=0)
    assert "E_BUSY" in busy
    assert "E_UI_STALLED" in stalled
    assert (hard["mode"], hard["accepted"]) == ("hard", True)
    assert "restarted" not in hard
    assert "writes the cached data of the volumes to disk" in hard["note"]
    # The busy flag of the mode hard is its own, and so is the hint.
    assert "E_BUSY" in again
    assert "An earlier sys_reset with the mode 'hard' has not finished" in again
    assert "question" not in again
    assert guest.resets == [(0, 0), (proto.RESET_HARD, 0)]


async def test_the_hard_mode_reports_a_machine_that_was_not_reset(
    guest: FakeGuest,
) -> None:
    guest.caps |= proto.CAP_HARD_RESET
    guest.hard_holds = True
    guest.uptime_offset_ms = 600000
    async with tools_for(guest) as tools:
        done = await tools.call("sys_reset", mode="hard", wait_s=1)
    assert (done["accepted"], done["restarted"], done["answers"]) == (True, False, True)
    assert done["daemon"] == "same worker"
    assert "The machine was not reset within 1 s" in done["note"]
    assert "up to 60 s for each drive" in done["note"]


def test_the_note_after_a_hard_reset_without_an_answer_names_scandisk() -> None:
    silent = {"restarted": False, "answers": False}
    hard = late_note("hard", 240, silent)
    assert "at the end of the 240 s" in hard
    assert "may still be running ScanDisk in DOS" in hard
    assert "waiting for a key" in hard
    # A requested restart begins with a shutdown of Windows, so its note
    # does not name ScanDisk.
    assert "ScanDisk" not in late_note("restart", 90, silent)


def test_the_note_after_a_hard_reset_that_did_not_happen() -> None:
    for daemon in (SAME_WORKER, NEW_WORKER):
        note = late_note("hard", 240, {"answers": True, "daemon": daemon})
        assert "The machine was not reset within 240 s" in note
        assert "may still be writing" in note
        assert "up to 60 s for each drive" in note
        assert "fails with E_BUSY" in note
        assert "question dialog" not in note
