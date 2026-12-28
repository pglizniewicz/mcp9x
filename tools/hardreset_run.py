#!/usr/bin/env python3
"""Tests the mode hard of SYS_RESET on one guest (PLAN.md 4.2.3).

    uv run --project bridge python tools/hardreset_run.py \\
        --guest 10.0.9.98 --vm win98se-p55t2p4-mcp9x --image win98.img \\
        --label win98se/plain plain

The tool runs where the guest is reachable, as tools/vxdprobe_run.py does,
whose class Run it uses. It runs one case, because most cases end with a
reset of the machine. The guest has the daemon in --dir, and for most
cases the driver beside it. Some cases need a test build of the driver or
a debug build of the daemon; the case says which. A case with the wrong
build ends with readings that are not as expected.

Times are those of the emulator (the field `ms` of its info reply), from
the moment before the request is sent to the reset that the emulator
counts. The clock of a guest runs at another speed than the clock of the
host, and a driver in a loop stops the clock of Windows.

"The disk" is a reflink copy of the two disk images of the VM, made when
the emulator counts the reset. The emulator writes each sector to the image
when the guest writes it.

Cases with the driver of the product:

    plain      Writes a file of --megabytes to C: and D: and asks for the
               reset at once. The machine is reset; the files are whole on
               the disk, the copies of the FAT are equal, and the log of the
               daemon is whole and ends with the line of the reset. Windows
               starts again, and the daemon of the next run reads the files.
    stalled    The same while HANG16.EXE holds Win16Mutex. A reset of the
               mode restart is refused first.
    aftersoft  The same after a reset of the mode restart that has not
               returned: Notepad asks whether to save a text.
    ladder     As aftersoft, and then HANG16.EXE takes Win16Mutex: a
               further reset of the mode restart is refused, and the reset
               of the mode hard resets the machine.
    refused    Sends two requests of a wrong length, which the daemon
               refuses, and a well-formed one, whose expected status
               --status names. With another status than OK the case
               expects no reset; with OK, the default, the machine is
               reset.
    own        VXDCALL sets the time-out through a handle of its own, opens
               and closes a second handle, and waits: the reset comes after
               the time of MCP9X_RESET_ARM_MS.
    closed     VXDCALL sets the time-out and closes its handle: no reset.
    killed     VXDCALL sets the time-out, and the tool ends it: no reset.
    exited     VXDCALL sets the time-out and ends without a close: no reset.
    unload     The daemon has no driver (Driver=0). VXDCALL loads the
               driver, sets the time-out and closes its handle, so that
               Windows unloads the driver: no reset, and Windows runs on.
    openfile   Writes MCPFLUSH.DAT of 79 sectors to C: and D: through the
               daemon, which closes each file. Then copies and starts
               NETPROBE.EXE. When Windows has run for 60 s, NETPROBE.EXE
               opens both files, appends 79 sectors to each and keeps
               them open, and the reset is asked for at once. The wait
               makes the tick count of the next run, which the case reads
               about 10 s after the daemon listens, lower than the one
               before the reset. In starts with a version and a control
               copy of this tool whose cases did not wait, C: was without
               the mark and had one lost cluster, most likely of a file
               that Windows writes in its directory APPLOG while
               NETPROBE.EXE starts (docs/TESTING.md, "No ScanDisk after
               the reset").
               The machine is reset, and every sector of the append is on
               the disk, in the chain of its file.
               The size in the directory entry and the mark of a cleanly
               closed volume at the reset are printed as results, without
               an expectation, and so is what the daemon of the next run
               reads from the files and whether it can append to them.
    closedfile As openfile, but NETPROBE.EXE closes both files before the
               reset is asked for: the directory entries have the size of
               both writes, and the daemon of the next run reads both
               writes and can append to the files.

NETPROBE.EXE creates its own log file in the temporary directory of the
guest when it starts and keeps it open. With --probe-log committed the
two cases make it write to that file once and call FlushFileBuffers for
the handle, before the wait.

Cases with a debug build of the daemon:

    first      DBG_RESET_HOLD makes the thread of the daemon sleep between
               its two calls of the driver: the reset comes after the time
               of MCP9X_RESET_ARM_MS.
    foreign    The same, and VXDCALL opens and closes a handle of its own
               during the sleep.

Cases with a test build of the driver (src/vxd/reset.c, src/vxd/pulse.asm):

    hang       MCP9X_VXD_HANG: the flush of C: does not return. The reset
               comes after the time of MCP9X_RESET_UNIT_MS. With the value
               1 the daemon answers until then and refuses a second
               request with E_BUSY; with the value 2 Windows does not run.
    notimer    MCP9X_VXD_NOTIMER_UNIT, and MCP9X_VXD_HANG for the same
               unit: the driver gets no time-out for the unit --unit and
               must not flush it. The reset comes at once; with --unit 3
               the file on C: is whole.
    delay      MCP9X_VXD_NOTIMER_UNIT=2, and MCP9X_VXD_HANG=1 for the same
               unit: the test of the wait of the daemon before its first
               call of the driver (DELAY_MS in src/daemon/hardreset.c). The
               driver resets without a flush of a volume, so the time to
               the reset is that of the daemon. The response to the request
               arrives with the status OK; the reset comes at least
               DELAY_MS less 50 ms after the request (one tick of the clock
               of Windows 95 lasts 55 ms); the log on the disk at the reset
               ends with the line of the reset. A daemon without the wait
               resets too early.
    noarm      MCP9X_VXD_NOTIMER_ARM, and a debug build of the daemon with
               DBG_RESET_HOLD: the first call of the driver returns an
               error, and the thread of the daemon makes the second call
               without writing and closing the log and without the sleep.
    nopulse    NOPULSE: the pulse resets nothing. The log of the daemon has
               the error of the driver, and a second request is accepted.
    armbusy    MCP9X_VXD_HANG=1: while the flush waits, VXDCALL asks for
               the time-out through a handle of its own and is refused
               with ERROR_BUSY (170). The reset comes after the time of
               MCP9X_RESET_UNIT_MS.
    runbusy    MCP9X_VXD_HANG=1: while the flush waits, VXDCALL asks for
               the reset through a handle of its own and is refused with
               ERROR_BUSY. The reset comes at the same time.
    ownerclose MCP9X_VXD_HANG=1: VXDCALL sets the time-out, asks for the
               reset in a second thread and closes the handle 5 s later.
               The reset comes after the time of MCP9X_RESET_UNIT_MS.

After a reset the emulated network card of the bench can stay without
interrupts while Windows runs (docs/TESTING.md, "Phase 4: starts that stop
at the logo, and starts without the network"). The tool looks for that
state after the reset: when the daemon does not listen while the screen
shows the desktop and tools/picstate.py names the state "lost", the tool
prints a line "BENCH" and ends with the exit status 4, or with 1 when
another reading was not as expected. The mark of the test files is in
mark.txt, which the tool writes before the request. After a cold start of
the emulator, the case resume with --resume MARK makes the checks of the
next run of Windows. The case resume reads MCPRESET.DAT, which the cases
openfile and closedfile do not write, so after a line "BENCH" one of these
two cases must be run again.

--expect none|early|unit|arm|late names what the case must see: no reset
in --quiet seconds (none), a reset at once (early), a reset after the
time-out of a volume (unit) or of the first call (arm), or a reset after
the sleep of DBG_RESET_HOLD, 120 to 140 s after the request (late). Each
case has a default, which is right for the builds named above; a control
build is run with the expectation of the right build, and its readings
are then not as expected.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import socket
import struct
import subprocess
import sys
import time
import uuid
from pathlib import Path

import fatstate
import vxdprobe_run as base
from deploy import read_file, write_file
from mcp9x_bridge import fsmsg, proto, uimsg
from mcp9x_bridge.client import GuestClient
from mcp9x_bridge.errors import BridgeError, GuestError
from vxdprobe_run import ROOT, Run, say

# The probes of NETPROBE.EXE that the cases openfile and closedfile start (src/fixtures/netprobe.c).
base.PROBES.update({"O": "topen", "S": "twrite", "m": "tclose", "A": "append"})

RESET = struct.Struct("<IB")
SECTOR = 512
FLUSH_SECTORS = 79  # the sectors of one write of the S probe of NETPROBE.EXE
FILE_CASE_TICK = 60000  # the cases openfile and closedfile open the test files when Windows has run this long, in ms
# The times of include/mcp9x_vxd.h and of src/daemon/hardreset.c, in ms.
ARM_MS = 30000
UNIT_MS = 60000
DELAY_MS = 500
# A reset "at once": the delay of the daemon, the log and the flush of two
# volumes. The longest flush of one volume after a write of 8 MB took 1.8 s
# with the usual disk speed of the bench (docs/TESTING.md, "Phase 4, step 3").
EARLY_MS = (DELAY_MS - 100, 20000)
# The ranges of time in which a reset after a time-out is expected. The
# start of the wait is the moment before
# the request is sent; the driver sets the time-out DELAY_MS later, and
# after the reads of the keyboard controller the pulse follows.
SLACK_MS = (-500, 4000)
# The case delay: the shortest time from the request to the reset, and the
# longest one without a flush of a volume. In 9 runs of the case notimer
# with --unit 2 the reset came 510 to 543 ms after the request.
WAIT_MS = (DELAY_MS - 50, 5000)
HOLD_MS = 120000  # DBG_RESET_HOLD of the cases first, foreign and noarm
STARTED_MS = 5000  # the longest time in which VXDCALL starts and sets its time-out


def window(base_ms: int) -> tuple[int, int]:
    return DELAY_MS + base_ms + SLACK_MS[0], DELAY_MS + base_ms + SLACK_MS[1]


def sector(letter: str, tag: str, number: int) -> bytes:
    """One sector of test data, in the format that tools/fatstate.py reads."""
    head = b"MCPFLUSH" + f"{letter}{tag}{number:04X}".encode()
    return head + bytes((number + i) & 0xFF for i in range(len(head), SECTOR))


def port_open(host: str, port: int) -> bool:
    try:
        socket.create_connection((host, port), 1.0).close()
    except OSError:
        return False
    return True


class ResetRun(Run):
    def __init__(self, client: GuestClient, args: argparse.Namespace) -> None:
        super().__init__(client, args)
        self.out = ROOT / "records" / "hardreset" / args.label
        self.out.mkdir(parents=True, exist_ok=True)
        self.vm_dir = Path.home() / "sw/86box/Virtual Machines" / args.vm
        self.images = {"C": args.image, "D": "scratch.img"}
        self.work = Path(args.work) / args.label
        self.work.mkdir(parents=True, exist_ok=True)
        self.tag = args.resume or uuid.uuid4().hex[:8].upper()
        self.card_lost = False
        self.sectors = args.megabytes * 2048
        self.files: dict[str, bytes] = {}
        self.tick_before = 0
        self.before: tuple[int, int] = (0, 0)
        self.sent_ms = 0

    # -- the emulator --------------------------------------------------

    def info(self) -> dict[str, object]:
        return self.machine(lambda a: a.info())

    def copy_disk(self, name: str) -> None:
        for letter, image in self.images.items():
            target = self.work / f"{name}-{letter}.img"
            subprocess.run(["cp", "--reflink=always", str(self.vm_dir / image), str(target)], check=True)

    def start_wait(self) -> None:
        """Notes the reset counters and the time of the emulator."""
        info = self.info()
        self.before = int(str(info["soft_resets"])), int(str(info["hard_resets"]))
        self.sent_ms = int(str(info["ms"]))

    async def wait_reset(self, limit_ms: int, during=None) -> int | None:
        """Waits until the emulator counts a reset, at most limit_ms of its
        time after start_wait(). Returns the time of the reset after
        start_wait() in ms, or None. `during` is awaited between two looks
        and gets the time since start_wait()."""
        while True:
            info = self.info()
            now = int(str(info["soft_resets"])), int(str(info["hard_resets"]))
            if now != self.before:
                self.copy_disk("reset")
                return int(str(info["last_reset_ms"])) - self.sent_ms
            passed = int(str(info["ms"])) - self.sent_ms
            if passed >= limit_ms:
                return None
            if during is not None:
                await during(passed)
            await asyncio.sleep(0.25)

    # -- the daemon ----------------------------------------------------

    async def status_of(self, payload: bytes) -> int:
        try:
            await self.client.request(proto.SYS_RESET, payload, timeout_ms=5000)
        except GuestError as exc:
            return exc.status
        return proto.OK

    async def hard(self) -> int:
        """Notes the time of the emulator and sends the request."""
        self.tick_before = await self.tick()
        self.start_wait()
        return await self.status_of(RESET.pack(proto.RESET_HARD, 0))

    async def write_files(self) -> None:
        self.make_files()
        for letter, data in self.files.items():
            await write_file(self.client, f"{letter}:\\MCPRESET.DAT", data)
        (self.out / "mark.txt").write_text(self.tag + "\n")
        say(f"  wrote {self.sectors * SECTOR} bytes to MCPRESET.DAT on C: and D:, mark {self.tag}")

    def make_files(self) -> None:
        for letter in self.images:
            self.files[letter] = b"".join(sector(letter, self.tag, n) for n in range(self.sectors))

    def card(self) -> str:
        """The state of the interrupt line of the network card (tools/picstate.py)."""
        done = subprocess.run(
            [sys.executable, "-I", str(ROOT / "tools" / "picstate.py"), self.args.vm],
            capture_output=True, text=True, check=False,
        )  # fmt: skip
        return (done.stdout.strip().splitlines() or [f"no output, exit status {done.returncode}"])[-1]

    def log_of(self, name: str) -> str:
        image = f"{self.work / f'{name}-C.img'}@@{63 * SECTOR}"
        path = "::/" + self.dir[3:].replace("\\", "/") + "/MCP9X.LOG"
        # mtools refuses a FAT16 volume that Windows has marked as in use: Windows 95 OSR2 and
        # later clear a bit of the second entry of the FAT while a volume has data to write.
        done = subprocess.run(["env", "MTOOLS_SKIP_CHECK=1", "mtype", "-i", image, path], capture_output=True, check=False)
        return done.stdout.decode("latin-1")

    def examine(self, letters: str = "CD") -> None:
        """The state of the disk at the reset."""
        for letter in letters:
            image = self.work / f"reset-{letter}.img"
            got = fatstate.examine_files(image, letter + self.tag, [("MCPRESET.DAT", self.sectors)])
            state, lines = fatstate.examine(image, name="MCPRESET.DAT")
            (self.out / f"reset-{letter}.txt").write_text("\n".join(lines) + "\n")
            say(f"  disk {letter}: {got}, FAT differences {state['fat_differences']}")
            self.expect(
                f"{letter}:\\MCPRESET.DAT is whole on the disk at the reset: all {self.sectors} sectors at "
                "their place, the size and the end of the chain",
                got["whole"] == 1 and got["placed"] == self.sectors,
            )
            self.expect(f"the copies of the FAT of {letter}: are equal", state["fat_differences"] == 0)

    def examine_log(self, last: str) -> None:
        name = self.dir[3:].replace("\\", "/") + "/MCP9X.LOG"
        state, _ = fatstate.examine(self.work / "reset-C.img", name=name)
        text = self.log_of("reset")
        lines = text.splitlines()
        (self.out / "reset-log.txt").write_text(text)
        say(f"  log at the reset: size {state.get('size')}, needs {state.get('need')} clusters, chain {state.get('chain')}")
        say(f"  its last lines: {lines[-3:]}")
        self.expect(
            "the chain of the log is as long as its size needs",
            state.get("size") is not None and state.get("chain") == state.get("need"),
        )
        self.expect(f"the log ends with the line {last!r}", bool(lines) and lines[-1].endswith(last))

    async def after_restart(self, read_back: str = "CD") -> None:
        """Waits for the next run of Windows and reads the files through its daemon."""
        limit = time.monotonic() + self.args.restart_wait
        desktop = 0.0  # since when the screen shows the desktop
        while time.monotonic() < limit and not port_open(self.args.guest, self.args.port):
            await asyncio.sleep(5)
            if "desktop" not in self.screen():
                desktop = 0.0
            elif not desktop:
                desktop = time.monotonic()
            elif time.monotonic() - desktop > 150:
                break
        if not port_open(self.args.guest, self.args.port):
            screen, card = self.screen(), self.card()
            say(f"  no connection after the reset: screen {screen}, interrupt line of the card: {card}")
            self.machine(lambda a: a.screenshot(str(self.out / "noconnection.png")))
            if "desktop" in screen and card.startswith("lost"):
                self.card_lost = True
                todo = "the checks of the next run need --resume" if read_back else "the case must be run again"
                say(f"  BENCH: Windows runs and the emulated card raises no interrupt; {todo}")
                return
            self.expect("Windows starts again and its daemon listens", False)
            return
        self.expect("Windows starts again and its daemon listens", True)
        await asyncio.sleep(10)
        if not self.expect("the daemon opens a session", await self.session(120)):
            return
        if self.tick_before:
            tick = await self.tick()
            self.expect(
                f"its tick count is lower than before the reset ({tick} against {self.tick_before})",
                tick < self.tick_before,
            )
        for letter in read_back:
            try:
                data = await read_file(self.client, f"{letter}:\\MCPRESET.DAT")
                what = f"{len(data)} bytes"
            except GuestError as exc:
                data, what = b"", str(exc)
            self.expect(
                f"the daemon of the next run reads {letter}:\\MCPRESET.DAT as it was written ({what})",
                data == self.files[letter],
            )
        text = (await read_file(self.client, self.path("MCP9X.LOG"))).decode("latin-1")
        lines = text.splitlines()
        at = max((n for n, line in enumerate(lines) if line.endswith("reset: the driver resets the machine")), default=-1)
        ticks = [int(line.split(" ", 1)[0]) for line in lines[at : at + 2] if line[:1].isdigit()]
        self.expect(
            "in the log the line of the reset is followed by a line of the next run of Windows, with a lower tick count",
            at >= 0 and len(ticks) == 2 and ticks[1] < ticks[0],
        )
        say(f"  the log around the reset: {lines[max(at - 1, 0) : at + 3]}")

    async def fixture(self, name: str) -> None:
        data = (ROOT / "build" / "fixtures" / name).read_bytes()
        await write_file(self.client, self.path(name), data)

    async def lines_of(self, name: str) -> list[str]:
        try:
            return (await read_file(self.client, self.path(name))).decode("latin-1").splitlines()
        except (BridgeError, GuestError) as exc:
            return [f"not read: {exc}"]

    # -- what a case sees ----------------------------------------------

    def timed(self, got: int | None, low: int, high: int) -> bool:
        text = "no reset" if got is None else f"reset after {got} ms"
        return self.expect(f"the reset comes {low} to {high} ms after the request ({text})", got is not None and low <= got <= high)

    async def see(self, default: str, during=None) -> int | None:
        """Waits for what --expect names (default: `default`) and checks it.
        Returns the time of the reset, or None."""
        kind = self.args.expect or default
        quiet = self.args.quiet * 1000
        if kind == "none":
            got = await self.wait_reset(quiet, during)
            self.expect(f"no reset in {self.args.quiet} s ({'none' if got is None else f'one after {got} ms'})", got is None)
            return got
        if kind == "late":
            got = await self.wait_reset(HOLD_MS + EARLY_MS[1], during)
            self.timed(got, HOLD_MS, HOLD_MS + EARLY_MS[1])
            return got
        low, high = {"early": EARLY_MS, "unit": window(UNIT_MS), "arm": window(ARM_MS)}[kind]
        got = await self.wait_reset(max(high, quiet) + 5000, during)
        self.timed(got, low, high)
        return got


async def stall(run: ResetRun) -> bool:
    await run.fixture("HANG16.EXE")
    await run.exec(f"{run.path('HANG16.EXE')} 3")
    limit = time.monotonic() + 60
    health: dict[str, object] = {}
    while time.monotonic() < limit:
        health = await run.client.health()
        if int(str(health["ui_stall_ms"])) > 3000:
            break
        await asyncio.sleep(1)
    held = run.expect(
        f"the daemon reports a ui stall while HANG16 holds Win16Mutex (ui_stall_ms {health.get('ui_stall_ms')})",
        int(str(health.get("ui_stall_ms", 0))) > 3000,
    )
    status = await run.status_of(RESET.pack(0, 1))
    run.expect(f"a reset of the mode restart is refused with E_UI_STALLED (status {status})", status == proto.E_UI_STALLED)
    return held


WM_GETTEXTLENGTH = 0x000E
EM_GETMODIFY = 0x00B8
EM_SETMODIFY = 0x00B9
NOTEPAD_TEXT = b"text that was not saved"


async def window_nodes(run: ResetRun) -> list[dict[str, object]]:
    """The top-level windows of the guest and their children."""
    answer = await run.client.request(proto.UI_WINDOW_TREE, uimsg.pack_window_tree(0, 2, 0, 400, 40, 2000, "", "", "cp1252"))
    nodes, _ = uimsg.parse_window_tree(answer, "cp1252")
    return nodes


async def notepad_with_changes(run: ResetRun) -> int:
    """Starts Notepad with text that is marked as changed, so that it asks before Windows ends.

    Returns the process id of Notepad, or 0 when the preparation failed.

    The text and the mark are set with messages to the edit control. Keys
    typed on the emulator did not reach Notepad in the runs of 2026-12-25,
    and with the mark alone, on a document without text, Windows restarted
    without a question.
    """
    await run.exec("NOTEPAD.EXE")
    edit = 0
    pid = 0
    for _ in range(15):
        await asyncio.sleep(1)
        nodes = await window_nodes(run)
        tops = {node["hwnd"]: node["pid"] for node in nodes if node["class"] == "Notepad"}
        edits = [node for node in nodes if node["class"] == "Edit" and node["parent"] in tops]
        if edits:
            edit = int(str(edits[0]["hwnd"]))
            pid = int(str(tops[edits[0]["parent"]]))
            break
    if not run.expect(f"Notepad has its edit control (window {edit:X}h)", edit != 0):
        return 0
    await run.client.request(proto.UI_SET_TEXT, uimsg.pack_set_text(edit, 3000, NOTEPAD_TEXT))
    entries = [uimsg.msg_send(edit, EM_SETMODIFY, 1, 0), uimsg.msg_send(edit, EM_GETMODIFY, 0, 0), uimsg.msg_send(edit, WM_GETTEXTLENGTH, 0, 0)]
    results, _ = uimsg.parse_messages(await run.client.request(proto.UI_MESSAGES, uimsg.pack_messages(entries, 3000)))
    values = [value for value, _ in results]
    marked = len(values) == 3 and values[1] != 0 and values[2] == len(NOTEPAD_TEXT)
    held = run.expect(f"Notepad has {len(NOTEPAD_TEXT)} characters of text that is marked as changed (the three messages return {values})", marked)
    return pid if held else 0


async def soft_that_waits(run: ResetRun) -> bool:
    pid = await notepad_with_changes(run)
    if not pid:
        return False
    before = [node for node in await window_nodes(run) if node["class"] == "#32770" and node["pid"] == pid]
    status = await run.status_of(RESET.pack(0, 0))
    run.expect(f"a reset of the mode restart without force is accepted (status {status})", status == proto.OK)
    await asyncio.sleep(10)
    again = await run.status_of(RESET.pack(0, 0))
    say(f"  the screen 10 s later: {run.screen()}")
    if not run.expect(f"Windows still runs, and a second such reset is refused with E_BUSY (status {again})", again == proto.E_BUSY):
        return False
    asks = [node for node in await window_nodes(run) if node["class"] == "#32770" and node["pid"] == pid]
    return run.expect(
        f"Notepad asks: its process has a dialog window that it did not have before the reset (before {len(before)}, now {[node['text'] for node in asks]})",
        not before and len(asks) == 1,
    )


async def soft_that_waits_then_stall(run: ResetRun) -> bool:
    """A reset of the mode restart waits until the question of Notepad is answered, then HANG16 takes Win16Mutex."""
    return await soft_that_waits(run) and await stall(run)


async def reset_case(run: ResetRun, before=None) -> None:
    if before is not None and not await before(run):
        return
    await run.write_files()
    status = await run.hard()
    if not run.expect(f"the daemon accepts the request (status {status})", status == proto.OK):
        return
    await run.client.close()
    got = await run.see("early")
    if got is None:
        return
    run.examine()
    run.examine_log("reset: the driver resets the machine")
    await run.after_restart()


async def case_plain(run: ResetRun) -> None:
    await reset_case(run)


async def case_stalled(run: ResetRun) -> None:
    await reset_case(run, stall)


async def case_aftersoft(run: ResetRun) -> None:
    await reset_case(run, soft_that_waits)


async def case_ladder(run: ResetRun) -> None:
    await reset_case(run, soft_that_waits_then_stall)


async def netprobe(run: ResetRun) -> bool:
    """Copies NETPROBE.EXE to the guest and starts it. The probe driver is not loaded."""
    await run.kill("NETPROBE.EXE")
    await run.wait_gone("NETPROBE.EXE", 10)
    await run.fixture("NETPROBE.EXE")
    await run.exec(f'"{run.path("NETPROBE.EXE")}" {run.args.probe_port}')
    limit = time.monotonic() + 30
    version = None
    while version is None and time.monotonic() < limit:
        version = run.np.ask("v", 2.0)
        if version is None:
            await asyncio.sleep(1)
    return run.expect(f"NETPROBE.EXE responds ({version})", version is not None)


def examine_flush(run: ResetRun, stamp: str, closed: bool) -> None:
    """Examines the test files in the copies of the disks at the reset.

    stamp has the 8 digits of the tick count that NETPROBE.EXE wrote into the sectors of the append.
    """
    both = 2 * FLUSH_SECTORS * SECTOR
    for letter in run.images:
        state, lines = fatstate.examine(run.work / f"reset-{letter}.img")
        (run.out / f"reset-{letter}.txt").write_text("\n".join(lines) + "\n")
        writes = state["writes"]
        assert isinstance(writes, dict)
        write = writes.get(letter + stamp, {})
        run.expect(
            f"every sector of the append is on {letter}:, at its place in the chain of the file, the chain has its "
            f"end mark, and the copies of the FAT are equal ({write.get('placed', 0)} of {FLUSH_SECTORS} sectors)",
            write.get("placed", 0) == FLUSH_SECTORS and bool(state.get("chain_ends")) and state["fat_differences"] == 0,
        )
        if closed:
            run.expect(
                f"the directory entry of the closed file on {letter}: has the size of both writes, {both} bytes, "
                f"and the chain is as long as that size needs (size {state.get('size')})",
                state.get("size") == both and state.get("chain") == state.get("need"),
            )
        say(
            f"  RESULT {letter}: at the reset: the directory entry has the size {state.get('size')}, which needs "
            f"{state.get('need')} clusters, the chain has {state.get('chain')} clusters, {write.get('inside', 0)} of "
            f"the {FLUSH_SECTORS} appended sectors are inside the size; mark of a cleanly closed volume: "
            f"{'set' if state['clean'] else 'NOT set'}"
        )


async def read_flush(run: ResetRun, closed: bool) -> None:
    """Prints what the daemon of the next run of Windows reads from the test files and whether it can append to them."""
    for letter in run.images:
        path = f"{letter}:\\MCPFLUSH.DAT"
        try:
            data = await read_file(run.client, path)
        except (BridgeError, GuestError) as exc:
            say(f"  RESULT after the restart: {path} is not read: {exc}")
            if closed:
                run.expect(f"the daemon of the next run reads both writes from {path}", False)
            continue
        good = 0
        for number, at in enumerate(range(0, len(data), SECTOR)):
            one = data[at : at + SECTOR]
            if len(one) == SECTOR and one[:9] == b"MCPFLUSH" + letter.encode() and one[17:21] == f"{number:04X}".encode():
                good += fatstate.right(one)
        say(f"  RESULT after the restart: {path} has {len(data)} bytes, {good} sectors of the two writes at their place")
        if closed:
            run.expect(
                f"the daemon of the next run reads both writes from {path}",
                len(data) == 2 * FLUSH_SECTORS * SECTOR and good == 2 * FLUSH_SECTORS,
            )
        size = len(data)
        accepted = 0
        for part in (b"appended", bytes(32768)):
            try:
                payload = fsmsg.pack_fs_write(path, size, 0, part, base.CODEC)
                size += fsmsg.parse_fs_write(await run.client.request(proto.FS_WRITE, payload))
                accepted += 1
                answer = f"accepted, the file has {size} bytes"
            except GuestError as exc:
                answer = f"refused: {exc}"
            say(f"  RESULT a write of {len(part)} bytes at the end of {path}: {answer}")
        if closed:
            run.expect(f"the daemon appends to {path} twice", accepted == 2)


async def file_case(run: ResetRun, closed: bool) -> None:
    for letter in run.images:
        data = b"".join(sector(letter, run.tag, n) for n in range(FLUSH_SECTORS))
        await write_file(run.client, f"{letter}:\\MCPFLUSH.DAT", data)
    (run.out / "mark.txt").write_text(run.tag + "\n")
    say(f"  wrote {FLUSH_SECTORS * SECTOR} bytes to MCPFLUSH.DAT on C: and D: through the daemon, mark {run.tag}")
    if not await netprobe(run):
        return
    if run.args.probe_log == "committed":
        wrote = await run.probe("A")
        if not run.expect(
            f"A writes 1024 bytes to the log file of NETPROBE.EXE and flushes the handle ({wrote.detail} bytes)",
            wrote.ok and wrote.detail == 1024,
        ):
            return
    tick = await run.tick()
    while tick < FILE_CASE_TICK:
        await asyncio.sleep(min(5.0, (FILE_CASE_TICK - tick) / 1000 + 0.2))
        tick = await run.tick()
    say(f"  the tick count of the guest is {tick}")
    opened = await run.probe("O")
    if not run.expect(
        f"O opens both test files, and both existed before (detail {opened.detail:X}h)",
        opened.ok and opened.detail == 0x33,
    ):
        return
    before_ms = int(str(run.info()["ms"]))
    appended = await run.probe("S")
    if not run.expect(
        f"S appends {FLUSH_SECTORS} sectors to each file ({appended.detail} bytes)",
        appended.ok and appended.detail == 2 * FLUSH_SECTORS * SECTOR,
    ):
        return
    answer = run.np.ask("b") or ""
    words = answer.split()
    if not run.expect(
        f"the b line of NETPROBE.EXE has the tick count of its write ({answer!r})",
        len(words) == 5 and words[0] == "b",
    ):
        return
    stamp = f"{int(words[4], 16):08X}"
    if closed and not run.expect("m closes both test files", (await run.probe("m")).ok):
        return
    status = await run.hard()
    say(
        f"  the request is sent {run.sent_ms - before_ms} ms after the S probe was started, by the clock of the "
        f"emulator; the sectors of the append have the tick count {stamp}"
    )
    if not run.expect(f"the daemon accepts the request (status {status})", status == proto.OK):
        return
    await run.client.close()
    if await run.see("early") is None:
        return
    examine_flush(run, stamp, closed)
    run.examine_log("reset: the driver resets the machine")
    await run.after_restart(read_back="")
    if run.card_lost or not await run.session(5):
        return
    await read_flush(run, closed)


async def case_openfile(run: ResetRun) -> None:
    await file_case(run, closed=False)


async def case_closedfile(run: ResetRun) -> None:
    await file_case(run, closed=True)


async def case_refused(run: ResetRun) -> None:
    hard = proto.RESET_HARD
    for what, payload in (
        ("4 bytes", struct.pack("<I", hard)),
        ("6 bytes", RESET.pack(hard, 0) + b"\0"),
    ):
        status = await run.status_of(payload)
        run.expect(f"a request of the mode hard with {what} is refused with E_BAD_ARGS (status {status})", status == proto.E_BAD_ARGS)
    wanted = getattr(proto, run.args.status)
    run.start_wait()
    status = await run.status_of(RESET.pack(hard, 0))
    run.expect(f"the request is answered with {run.args.status} (status {status})", status == wanted)
    if wanted != proto.OK:
        run.args.expect = run.args.expect or "none"
        run.args.quiet = min(run.args.quiet, 45)
        await run.see("none")
        run.expect("the daemon still answers", await run.session(10))


async def hold(run: ResetRun) -> bool:
    try:
        await run.client.request(proto.DBG_RESET_HOLD, struct.pack("<I", HOLD_MS))
    except GuestError as exc:
        return run.expect(f"the daemon takes DBG_RESET_HOLD ({exc})", False)
    return True


async def case_first(run: ResetRun) -> None:
    if not await hold(run):
        return
    status = await run.hard()
    if run.expect(f"the daemon accepts the request (status {status})", status == proto.OK):
        got = await run.see("arm")
        if got is not None and got < HOLD_MS:
            run.examine_log("reset: the driver resets the machine")


async def case_foreign(run: ResetRun) -> None:
    await run.fixture("VXDCALL.EXE")
    if not await hold(run):
        return
    status = await run.hard()
    if not run.expect(f"the daemon accepts the request (status {status})", status == proto.OK):
        return
    await asyncio.sleep(3)
    await run.exec(f'"{run.path("VXDCALL.EXE")}" {run.path("VXDCALL.OUT")} a6')
    await asyncio.sleep(4)
    lines = await run.lines_of("VXDCALL.OUT")
    run.expect(f"VXDCALL has opened and closed its handle ({lines})", lines == ["done, version: error 0"])
    await run.see("arm")


async def vxdcall(run: ResetRun, number: int) -> None:
    await run.fixture("VXDCALL.EXE")
    run.tick_before = await run.tick()
    run.start_wait()
    await run.exec(f'"{run.path("VXDCALL.EXE")}" {run.path("VXDCALL.OUT")} a{number}')


async def case_own(run: ResetRun) -> None:
    await vxdcall(run, 1)
    await asyncio.sleep(5)
    lines = await run.lines_of("VXDCALL.OUT")
    run.expect(
        f"VXDCALL has set the time-out and closed a second handle ({lines})",
        lines == ["time-out set, error 0", "second handle opened and closed, error 0"],
    )
    await run.client.close()
    low, high = window(ARM_MS)
    kind = run.args.expect or "arm"
    if kind == "arm":
        got = await run.wait_reset(high + STARTED_MS + 5000)
        run.timed(got, low - DELAY_MS, high + STARTED_MS)
    else:
        await run.see(kind)


async def quiet_case(run: ResetRun, number: int, lines: list[str], kill: bool = False) -> None:
    await vxdcall(run, number)
    await asyncio.sleep(5)
    if kill:
        seen = await run.lines_of("VXDCALL.OUT")
        run.expect(f"VXDCALL has set the time-out ({seen})", seen == ["time-out set, error 0"])
        await run.kill("VXDCALL.EXE")
    got = await run.see("none")
    if got is not None:
        return
    if not run.expect("the daemon still answers", await run.session(20)):
        say(f"  the screen: {run.screen()}")
        return
    await asyncio.sleep(max(0.0, 70 - run.args.quiet))
    seen = await run.lines_of("VXDCALL.OUT")
    run.expect(f"VXDCALL wrote {lines} ({seen})", seen == lines)
    run.expect("Windows has run on: its tick count is higher", await run.tick() > run.tick_before)


async def case_closed(run: ResetRun) -> None:
    await quiet_case(
        run, 2, ["time-out set, error 0", "handle closed, driver in memory: 1", "done, 60 s after the close"]
    )


async def case_killed(run: ResetRun) -> None:
    await quiet_case(run, 3, ["time-out set, error 0"], kill=True)


async def case_exited(run: ResetRun) -> None:
    await quiet_case(run, 4, ["time-out set, error 0", "ends without a close"])


async def case_unload(run: ResetRun) -> None:
    session = await run.client.connect()
    if not run.expect("the daemon has no driver", not session.caps & proto.CAP_HARD_RESET):
        return
    await quiet_case(
        run, 5, ["time-out set, error 0", "handle closed, driver in memory: 0", "done, 60 s after the close"]
    )


async def case_hang(run: ResetRun) -> None:
    status = await run.hard()
    if not run.expect(f"the daemon accepts the request (status {status})", status == proto.OK):
        return
    seen: dict[str, int] = {"answers": 0, "busy": 0, "other": 0}

    async def during(passed: int) -> None:
        if not 5000 <= passed <= 50000 or run.args.hang != 1:
            return
        try:
            await run.client.health()
            seen["answers"] += 1
            again = await run.status_of(RESET.pack(proto.RESET_HARD, 0))
            seen["busy" if again == proto.E_BUSY else "other"] += 1
        except BridgeError:
            pass
        await asyncio.sleep(4)

    await run.see("unit", during)
    if run.args.hang == 1:
        run.expect(
            f"while the flush waits, the daemon answers and refuses each further request with E_BUSY ({seen})",
            seen["answers"] >= 5 and seen["busy"] == seen["answers"] and seen["other"] == 0,
        )


async def case_notimer(run: ResetRun) -> None:
    await run.write_files()
    status = await run.hard()
    if not run.expect(f"the daemon accepts the request (status {status})", status == proto.OK):
        return
    await run.client.close()
    got = await run.see("early")
    if got is not None and got < UNIT_MS and run.args.unit > 2:
        run.examine("C")


async def case_delay(run: ResetRun) -> None:
    run.start_wait()
    try:
        await run.client.request(proto.SYS_RESET, RESET.pack(proto.RESET_HARD, 0), timeout_ms=5000)
        answer = "status 0"
    except GuestError as exc:
        answer = f"status {exc.status}"
    except BridgeError as exc:
        answer = f"no response: {type(exc).__name__}"
    run.expect(f"the response to the request arrives with the status OK ({answer})", answer == "status 0")
    await run.client.close()
    # A driver that flushes the unit of MCP9X_VXD_HANG resets after UNIT_MS.
    got = await run.wait_reset(UNIT_MS + 10000)
    run.timed(got, *WAIT_MS)
    if got is not None:
        run.examine_log("reset: the driver resets the machine")


async def case_noarm(run: ResetRun) -> None:
    if not await hold(run):
        return
    status = await run.hard()
    if run.expect(f"the daemon accepts the request (status {status})", status == proto.OK):
        await run.see("early")


async def case_nopulse(run: ResetRun) -> None:
    status = await run.hard()
    if not run.expect(f"the daemon accepts the request (status {status})", status == proto.OK):
        return
    run.args.expect = run.args.expect or "none"
    run.args.quiet = min(run.args.quiet, 30)
    if await run.see("none") is not None:
        return
    if not run.expect("the daemon still answers", await run.session(20)):
        return
    await asyncio.sleep(5)
    lines = [line.split(" ", 1)[-1] for line in await run.lines_of("MCP9X.LOG")]
    at = max((n for n, line in enumerate(lines) if line == "reset: the driver resets the machine"), default=-1)
    run.expect(
        f"in the log the line of the reset is followed by the error of the driver ({lines[max(at, 0) :][:3]})",
        at >= 0 and lines[at + 1 : at + 2] == ["reset: the machine was not reset, error 31"],
    )
    again = await run.status_of(RESET.pack(proto.RESET_HARD, 0))
    run.expect(f"a second request is accepted (status {again})", again == proto.OK)


async def during_hang(run: ResetRun, number: int, wanted: list[str]) -> None:
    """A second program calls the driver while the flush of the daemon's request waits."""
    await run.fixture("VXDCALL.EXE")
    status = await run.hard()
    if not run.expect(f"the daemon accepts the request (status {status})", status == proto.OK):
        return
    await asyncio.sleep(8)
    await run.exec(f'"{run.path("VXDCALL.EXE")}" {run.path("VXDCALL.OUT")} a{number}')
    await asyncio.sleep(6)
    lines = await run.lines_of("VXDCALL.OUT")
    run.expect(f"VXDCALL wrote {wanted} ({lines})", lines[: len(wanted)] == wanted)
    await run.see("unit")


async def case_armbusy(run: ResetRun) -> None:
    await during_hang(run, 2, ["time-out set, error 170", "handle closed, driver in memory: 1"])


async def case_runbusy(run: ResetRun) -> None:
    await during_hang(run, 8, ["reset: returned, error 170"])


async def case_ownerclose(run: ResetRun) -> None:
    await vxdcall(run, 7)
    await asyncio.sleep(12)
    lines = await run.lines_of("VXDCALL.OUT")
    say(f"  VXDCALL wrote {lines}")
    run.expect(
        "VXDCALL has set the time-out and has asked to close the handle",
        lines[:2] == ["time-out set, error 0", "closes the handle during the reset"],
    )
    say(f"  RESULT the close during the reset: {lines[2:] or 'CloseHandle has not returned after 5 s'}")
    kind = run.args.expect or "unit"
    if kind == "unit":
        low, high = window(UNIT_MS)
        got = await run.wait_reset(high + STARTED_MS + 5000)
        run.timed(got, low - DELAY_MS, high + STARTED_MS)
    else:
        await run.see(kind)


async def case_resume(run: ResetRun) -> None:
    run.make_files()
    await run.after_restart()


CASES = {
    "armbusy": case_armbusy,
    "ownerclose": case_ownerclose,
    "resume": case_resume,
    "runbusy": case_runbusy,
    "plain": case_plain,
    "stalled": case_stalled,
    "aftersoft": case_aftersoft,
    "ladder": case_ladder,
    "openfile": case_openfile,
    "closedfile": case_closedfile,
    "refused": case_refused,
    "first": case_first,
    "foreign": case_foreign,
    "own": case_own,
    "closed": case_closed,
    "killed": case_killed,
    "exited": case_exited,
    "unload": case_unload,
    "hang": case_hang,
    "notimer": case_notimer,
    "delay": case_delay,
    "noarm": case_noarm,
    "nopulse": case_nopulse,
}


async def main_async(args: argparse.Namespace) -> int:
    keys = asyncio.create_task(base.press_keys(args.vm)) if args.keys else None
    client = GuestClient(
        args.guest, args.port, args.secret.encode(),
        connect_timeout=3.0, backoff_initial=0.3, backoff_max=1.0,
    )  # fmt: skip
    run = ResetRun(client, args)
    try:
        if args.case != "resume" and args.resume:
            raise SystemExit("--resume is for the case resume")
        if not await run.session(args.wait):
            raise SystemExit(f"the daemon of {args.guest} does not answer")
        session = await client.connect()
        say(
            f"guest {args.guest} ({args.label}): Windows {session.os_major}.{session.os_minor} build "
            f"{session.os_build}, caps {session.cap_names}, case {args.case}, expects {args.expect or 'the default'}"
        )
        await CASES[args.case](run)
    finally:
        if keys:
            keys.cancel()
        run.np.close()
        await client.close()
        say(f"readings as expected: {run.held}; not as expected: {run.missed}")
    if run.card_lost and not run.missed:
        return 4
    return 1 if run.missed or not run.held else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("case", choices=sorted(CASES))
    parser.add_argument("--guest", required=True, metavar="HOST", help="address of the daemon")
    parser.add_argument("--vm", required=True, help="name of the VM of start-auto.sh")
    parser.add_argument("--image", required=True, help="file name of the image of C: in the directory of the VM")
    parser.add_argument("--label", required=True, help="directory name under records/hardreset")
    parser.add_argument("--work", default=str(ROOT / ".cache/bench/p4/reset/images"), help="directory for the copies of the disks")
    parser.add_argument("--port", type=int, default=proto.TCP_PORT)
    parser.add_argument("--probe-port", type=int, default=9801, help=argparse.SUPPRESS)
    parser.add_argument("--secret", default="test-secret", help="shared secret of the daemon")
    parser.add_argument("--dir", default="C:\\MCP9X", help="directory of the daemon on the guest")
    parser.add_argument("--rounds", type=int, default=1, help=argparse.SUPPRESS)
    parser.add_argument("--megabytes", type=int, default=4, help="size of each test file")
    parser.add_argument(
        "--probe-log", choices=["created", "committed"], default="created",
        help="the log file of NETPROBE.EXE in the cases openfile and closedfile: created and held open, or also written and flushed",
    )  # fmt: skip
    parser.add_argument("--resume", metavar="MARK", help="the mark of the test files of the run that the case resume goes on with")
    parser.add_argument("--expect", choices=["none", "early", "unit", "arm", "late"], help="what the case must see")
    parser.add_argument("--quiet", type=int, default=75, metavar="SECONDS", help="how long --expect none watches")
    parser.add_argument("--status", default="OK", help="the status that the case refused expects, as a name of proto")
    parser.add_argument("--hang", type=int, default=1, choices=[1, 2], help="the value of MCP9X_VXD_HANG of the driver")
    parser.add_argument("--unit", type=int, default=2, help="the value of MCP9X_VXD_NOTIMER_UNIT of the driver")
    parser.add_argument("--wait", type=float, default=0, metavar="SECONDS", help="keep trying this long until the daemon answers")
    parser.add_argument("--restart-wait", type=float, default=600, metavar="SECONDS")
    parser.add_argument("--keys", action="store_true", help="press Shift on the VM every 150 s (for Windows 95 guests)")
    logging.getLogger("mcp9x_bridge").setLevel(logging.ERROR)
    return asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
