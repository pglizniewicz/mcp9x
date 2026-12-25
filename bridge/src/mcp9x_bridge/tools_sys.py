"""The tool sys_reset: restart, shut down or log off the guest, or reset the
machine through the driver of the Full profile."""

from __future__ import annotations

import asyncio
import struct
from collections.abc import Mapping
from typing import Any

from mcp.server.mcpserver import MCPServer

from . import proto
from .client import GuestClient
from .errors import BridgeError
from .runtime import (
    DESTRUCTIVE,
    Bridge,
    Guest,
    Refusal,
    in_range,
)

# The mode 'hard' is the reset by the driver of the Full profile: such a
# call needs CAP_HARD_RESET. The net thread of the daemon accepts it, so it
# is not refused during a ui stall, and it has a busy flag of its own.
MODE_HARD = "hard"
MODES = {"restart": 0, "shutdown": 1, "logoff": 2, MODE_HARD: proto.RESET_HARD}
# The modes after which a call with `wait_s` waits for the next run of
# Windows.
RESTARTS = ("restart", MODE_HARD)
# Longest wait of one sys_reset call for the guest to answer again.
WAIT_MAX_S = 900
# The wait of the mode 'hard' when the call names none. After such a reset
# Windows can run ScanDisk before it starts, and Windows 95 OSR2 waits
# about a minute for a key before it runs ScanDisk (docs/TESTING.md).
WAIT_HARD_S = 240
# Pause between two attempts to reach the guest while it restarts.
POLL_S = 1.0
# No attempt is started with less than this much of the wait left: it
# would be given up before a daemon that runs could answer.
_ATTEMPT_MIN_S = 0.25

_RESET_REQUEST = struct.Struct("<IB")

# Who answers a SYS_HEALTH after a reset (daemon_after_reset).
SAME_WORKER = "same worker"
NEW_WORKER = "new worker"
NEW_WINDOWS = "new windows"

_TICK_MASK = 0xFFFFFFFF
_TICK_HALF = 0x80000000


def _not_before(tick: int, other: int) -> bool:
    """True when `tick` is `other` or later, in the 32 bits of the count."""
    return ((tick - other) & _TICK_MASK) < _TICK_HALF


def daemon_after_reset(before: Mapping[str, object], now: Mapping[str, object]) -> str:
    """Tells which daemon gave the health answer `now`.

    `before` is the health answer read before the reset. Three fields are
    compared: `tick` (GetTickCount, the time since Windows started),
    `uptime_ms` of the worker and `restarts`, the count of worker restarts
    that the supervisor keeps. The daemon takes `tick` and `uptime_ms` from
    one reading of the tick count, so `tick - uptime_ms`, the tick at which
    the worker started, is the same in every answer of one worker. No clock
    of the host takes part, because the clock of an emulated guest can run
    slower than the clock of the host.

    SAME_WORKER: the worker of before the reset (same start tick, same
    restart count, the tick count went on). NEW_WORKER: the supervisor of
    before started another worker and Windows went on: the restart count
    grew and the worker started at a tick after `before`. NEW_WINDOWS:
    everything else. The tick count went back, or another supervisor
    answers: its restart count did not grow, or its worker started at a
    tick that lies before the reset. The second part catches a reset that
    was called so soon after the start of Windows that the tick count of
    the next run has passed the old one at the first answer.

    A restart of Windows is taken for the same worker only when the worker
    of the next run started at the same millisecond of the tick count, with
    the same restart count, and the tick count has passed the old one.
    """
    tick0 = int(str(before["tick"]))
    tick1 = int(str(now["tick"]))
    start0 = (tick0 - int(str(before["uptime_ms"]))) & _TICK_MASK
    start1 = (tick1 - int(str(now["uptime_ms"]))) & _TICK_MASK
    restarts0 = int(str(before["restarts"]))
    restarts1 = int(str(now["restarts"]))
    if not _not_before(tick1, tick0):
        return NEW_WINDOWS
    if start1 == start0 and restarts1 == restarts0:
        return SAME_WORKER
    if restarts1 > restarts0 and _not_before(start1, tick0):
        return NEW_WORKER
    return NEW_WINDOWS


async def wait_for_restart(
    client: GuestClient,
    before: Mapping[str, object],
    wait_s: float,
    poll_s: float = POLL_S,
) -> dict[str, Any]:
    """Waits until the daemon of a restarted Windows answers.

    `before` is the health answer read before the reset; daemon_after_reset
    decides for each later answer whether Windows was restarted.

    The wait ends `wait_s` seconds after the call: an attempt that is not
    over by then is given up. Returns `restarted`, `seconds` and, when
    restarted, `uptime_ms` of the new daemon; otherwise `answers`: whether
    the last attempt got an answer, and then `daemon`: SAME_WORKER or
    NEW_WORKER, the daemon that gave it.
    """
    loop = asyncio.get_running_loop()
    start = loop.time()
    end = start + wait_s
    answers = False
    daemon = ""
    while True:
        try:
            async with asyncio.timeout_at(end):
                try:
                    await client.connect(force=True)
                    health = await client.health()
                except BridgeError:
                    health = None
        except TimeoutError:
            # The wait is over and the attempt got no answer in its time.
            answers = False
            break
        answers = health is not None
        if health is not None:
            daemon = daemon_after_reset(before, health)
            if daemon == NEW_WINDOWS:
                return {
                    "restarted": True,
                    "seconds": round(loop.time() - start, 1),
                    "uptime_ms": int(str(health["uptime_ms"])),
                }
        await asyncio.sleep(max(0.0, min(poll_s, end - loop.time())))
        if end - loop.time() < _ATTEMPT_MIN_S:
            break
    result: dict[str, Any] = {
        "restarted": False,
        "seconds": round(loop.time() - start, 1),
        "answers": answers,
    }
    if answers:
        result["daemon"] = daemon
    return result


def late_note(mode: str, wait_s: int, result: Mapping[str, object]) -> str:
    """The note of a sys_reset whose wait ended without a restart.

    `result` is the return value of wait_for_restart.
    """
    if not result["answers"]:
        if mode == MODE_HARD:
            return (
                f"No daemon answered at the end of the {wait_s} s. The machine "
                "may still be running ScanDisk in DOS before Windows starts, or "
                "it may be waiting for a key at a question of ScanDisk or at "
                "the start menu of Windows. Call sys_health to see the state of "
                "the machine."
            )
        return (
            f"No daemon answered at the end of the {wait_s} s. The "
            "guest may still be restarting, or it stopped on the way. "
            "Call sys_health for its state."
        )
    if mode == MODE_HARD:
        return (
            f"The machine was not reset within {wait_s} s: the tick count of "
            "Windows continued to rise. The driver may still be writing the "
            "cached data to disk, which can take up to 60 s for each volume; "
            "another sys_reset with the mode 'hard' fails with E_BUSY in that "
            "time. If the reset failed, the log of the daemon (MCP9X.LOG, "
            "when Log=1 is set in MCP9X.INI) has the error that the driver "
            "returned."
        )
    if result["daemon"] == NEW_WORKER:
        return (
            f"Windows did not restart within {wait_s} s: its tick "
            "count went on. The supervisor of the daemon started the "
            "worker again in that time, so Windows ended the worker "
            "and then stopped on the way, or the worker ended for "
            "another reason. sys_health and ui_get_window_tree show "
            "the state of the guest."
        )
    return (
        f"Windows did not restart within {wait_s} s: the daemon of "
        "before the call still answers, and its tick count went "
        "on. The likely cause is a question dialog of a program, "
        "such as whether to save a document: ui_get_window_tree "
        "shows it and ui_click answers it. Until the dialog is "
        "closed, another sys_reset with the mode restart, shutdown "
        "or logoff fails with E_BUSY."
    )


def register(server: MCPServer, bridge: Bridge) -> None:
    """Adds sys_reset to the server."""

    @server.tool(
        description=(
            "Restart, shut down or log off Windows on the guest (ExitWindowsEx). "
            "`mode` is 'restart' (default), 'shutdown' or 'logoff'; a fourth "
            "mode, 'hard', is at the end of this text. The daemon "
            "answers first and starts the action half a second later, so the "
            "call returns before the connection ends; a second call while the "
            "first action has not finished gives E_BUSY. `force` true ends the "
            "programs without asking them: unsaved data is lost. Without "
            "`force` a program with an unsaved document shows a question "
            "dialog and Windows waits for the answer: the dialog is in the "
            "window tree (ui_get_window_tree) and can be answered with "
            "ui_click. `wait_s` above 0, with the mode restart, waits up to "
            "that many seconds until the daemon of the restarted guest "
            "answers again and reports `restarted`: true when the answer "
            "comes from a new run of Windows (the tick count of the guest "
            "went back, or another supervisor of the daemon answers). "
            "`restarted` false with `answers` true means that Windows did "
            "not restart: `daemon` is 'same worker' when the daemon of "
            "before still answers, usually because of such a question "
            "dialog, and 'new worker' when its supervisor started the "
            "worker again while Windows went on. A "
            "restart takes about 30 to 40 seconds, so 90 is a usual value. "
            "With `wait_s` 0 (the default, except in the mode 'hard') call "
            "sys_health later to see when the guest answers again. After a shutdown the guest does not answer until someone "
            "starts it again. `mode` 'hard' resets the machine through the "
            "driver and does not ask Windows: half a second after the answer "
            "of the daemon the driver writes the cached data of the volumes "
            "C: to Z: to disk and then resets the machine. If the data of a "
            "volume is not written within 60 seconds, the machine is reset "
            "in the middle of that write. Use it "
            "when the desktop is blocked (sys_health reports ui_stalled) and "
            "the other modes fail with E_UI_STALLED, or when an earlier "
            "restart has not finished (E_BUSY). A second call with the mode "
            "'hard' gives E_BUSY while the driver still writes. No program "
            "is closed: "
            "unsaved data is lost, and a file that is open during the reset "
            "can keep an old size, so that the data written to it last is "
            "missing. `force` "
            "has no meaning. `wait_s` is used as with the mode 'restart', "
            f"but a call without it waits up to {WAIT_HARD_S} seconds, "
            "because Windows can check the drives with ScanDisk before it "
            "starts; with `wait_s` 0 the call returns at once. Windows Me "
            "checks the drives after its start, so the daemon can answer "
            "before that check has finished. The "
            "mode 'hard' needs the Full profile (the driver MCP9X.VXD on the "
            "guest). Needs the write class general."
        ),
        annotations=DESTRUCTIVE,
    )
    async def sys_reset(
        mode: str = "restart", force: bool = False, wait_s: int | None = None
    ) -> dict[str, Any]:
        wait = wait_s if wait_s is not None else WAIT_HARD_S if mode == MODE_HARD else 0

        async def body(guest: Guest) -> dict[str, Any]:
            if mode not in MODES:
                raise Refusal("mode must be 'restart', 'shutdown', 'logoff' or 'hard'.")
            in_range(wait, 0, WAIT_MAX_S, "wait_s")
            waits = wait > 0 and mode in RESTARTS
            before: Mapping[str, object] = {}
            if waits:
                before = await bridge.client.health()
            # The daemon does not read the force flag of the mode 'hard'.
            flag = 1 if force and mode != MODE_HARD else 0
            await guest.request(
                proto.SYS_RESET, _RESET_REQUEST.pack(MODES[mode], flag), changes=True
            )
            result: dict[str, Any] = {"mode": mode, "force": force, "accepted": True}
            if not waits:
                result["note"] = (
                    "The daemon accepted the call. Half a second later its "
                    "driver writes the cached data of the volumes to disk and "
                    "then resets the machine. Call sys_health to follow the "
                    "guest."
                    if mode == MODE_HARD
                    else "The daemon accepted the call and starts the action "
                    "half a second later. Call sys_health to follow the guest."
                )
                return result
            result.update(await wait_for_restart(bridge.client, before, wait))
            if not result["restarted"]:
                result["note"] = late_note(mode, wait, result)
            return result

        return await bridge.run(
            "sys_reset",
            {"mode": mode, "force": force, "wait_s": wait},
            body,
            changes=True,
            write_class=proto.W_GENERAL,
            caps=proto.CAP_HARD_RESET if mode == MODE_HARD else 0,
            hints={
                proto.E_BUSY: (
                    "An earlier sys_reset with the mode 'hard' has not "
                    "finished: the driver is still writing the cached data of "
                    "the volumes to disk, which can take up to 60 s for each "
                    "volume, and resets the machine after that."
                    if mode == MODE_HARD
                    else "One of two causes. An earlier sys_reset has not finished: "
                    "Windows is still closing programs, or a program is "
                    "asking about unsaved data (ui_get_window_tree shows its "
                    "dialog). Or a worker of the daemon is still in an "
                    "earlier request that ran past its deadline: sys_health "
                    "then names a busy worker."
                )
            },
        )
