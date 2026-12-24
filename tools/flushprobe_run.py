#!/usr/bin/env python3
"""Measures the flush of the volumes before a hard reset (PLAN.md 4.2.3).

    uv run --project bridge python tools/flushprobe_run.py \\
        --guest 10.0.9.98 --vm win98se-p55t2p4-mcp9x --image win98.img \\
        --label win98se/calls setup calls

The tool runs where the guest is reachable, as tools/vxdprobe_run.py does,
whose classes it uses. C:\\MCPFLUSH.DAT and D:\\MCPFLUSH.DAT of 512 bytes
are on the guest before it starts, or NETPROBE creates them (--new-files).
The test data and the probes are described in src/fixtures/netprobe.c, the
driver in src/fixtures/mcpprobe.h, the reading of a disk image in
tools/fatstate.py.

"The disk" below is a reflink copy of the two disk images of the VM. The
emulator writes each sector to the image when the guest writes it. The
copy of a reset is made when the reset counter of the emulator changes,
and a second one 1 s later shows whether anything was written meanwhile.

Steps, run in the order given:

    setup    end a NETPROBE that runs on the guest, copy the fixtures there,
             start NETPROBE, load the driver, open the test files
    calls    _VolFlush without a reset: units without changed data, then
             --rounds writes and flushes with Windows running and --rounds
             while HANG16 holds Win16Mutex
    commit   what writes the size of an open file to its directory entry:
             after a write and _VolFlush, FlushFileBuffers of the handle, of
             a second handle, and the volume locks up to level 3; with
             Windows running and while HANG16 holds Win16Mutex
    guard    what calls the callback of a time-out: _VolFlush replaced by a
             wait and by a loop, for a global and an asynchronous time-out,
             while HANG16 holds Win16Mutex
    locked   _VolFlush of D: while the daemon, another process, holds a lock
             of level 1 or 0 of D:, with Windows running and while HANG16
             holds Win16Mutex
    reset    the write, the wait of --delay ms, what --commit names, the
             _VolFlush of the --units and the pulse, in one thread, while
             HANG16 holds Win16Mutex
    guardreset  the pulse from the callback of the time-out (--async,
             --hang wait|spin), while HANG16 holds Win16Mutex
    bulk     _VolFlush after the write of a file of --bulk megabytes and of
             64 small files on each drive, and of the test files, in one
             thread, without a reset: --rounds with Windows running and
             --rounds while HANG16 holds Win16Mutex

With --bulk the step reset writes these files as well.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import re
import socket
import subprocess
import time
from pathlib import Path

import fatstate
import vmctl
import vxdprobe_run as base
from deploy import read_file
from mcp9x_bridge import fsmsg, hwmsg, proto
from mcp9x_bridge.client import GuestClient
from mcp9x_bridge.errors import BridgeError, GuestError
from vxdprobe_run import ROOT, Run, say

base.PROBES.update({
    "O": "topen", "S": "twrite", "q": "tcommit", "m": "tclose", "B": "vxdflush",
    "R": "writeflush", "z": "vxdflushed", "y": "vxdrelease", "7": "tcommit2", "8": "tlock", "9": "thold",
})  # fmt: skip

SECTORS = 79  # FLUSH_SECTORS of netprobe.c
PULSE_AFTER, GUARD_PULSE, GUARD_ASYNC, HANG_WAIT, HANG_SPIN = 1, 2, 4, 8, 16
SPIN_MS = 10000
C_AND_D = 0b1100
FLUSH_LIMIT_MS = 2000
BULK_BLOCK, BULK_SMALL = 16384, 64  # as in netprobe.c
BULK_LETTERS = {"C": "A", "D": "B"}
BULK_LIMIT_S = 300


class FlushRun(Run):
    def __init__(self, client: GuestClient, args: argparse.Namespace) -> None:
        super().__init__(client, args)
        self.out = ROOT / "records" / "flushprobe" / args.label
        self.out.mkdir(parents=True, exist_ok=True)
        self.vm_dir = Path.home() / "sw/86box/Virtual Machines" / args.vm
        self.images = {"C": args.image, "D": "scratch.img"}
        self.work = ROOT / ".cache/bench/p4/flush/images" / args.label
        self.work.mkdir(parents=True, exist_ok=True)
        self.tick_before = 0
        self.old_marks: set[str] = set()  # the marks of writes that are older than that of the reset step
        self.sent = 0.0  # when the command of the reset was sent

    def copy_disk(self, name: str) -> None:
        for letter, image in self.images.items():
            subprocess.run(
                ["cp", "--reflink=always", str(self.vm_dir / image), str(self.work / f"{name}-{letter}.img")],
                check=True,
            )

    def examine(self, name: str, with_fsck: bool = False) -> dict[str, dict[str, object]]:
        out = {}
        for letter in self.images:
            image = self.work / f"{name}-{letter}.img"
            got, lines = fatstate.examine(image)
            if with_fsck:
                lines += fatstate.fsck(image, 63, self.work)
            (self.out / f"{name}-{letter}.txt").write_text("\n".join(lines) + "\n")
            out[letter] = got
            last = last_write(got)
            free = f", FSInfo difference {got['fsinfo_difference']}" if "fsinfo_difference" in got else ""
            if letter == "C":
                self.examine_log(name, image)
            say(
                f"  disk {name} {letter}: size {got.get('size')} (needs {got.get('need')} clusters), chain "
                f"{got.get('chain')}, ends {got.get('chain_ends')}, FAT differences {got['fat_differences']}, "
                f"clean {got['clean']}{free}; write with the highest tick count {last if last[0] else 'none'}"
            )
        return out

    def examine_log(self, name: str, image: Path) -> None:
        """The state of the log of the daemon, which the daemon keeps open."""
        log = f"{self.args.dir[3:]}\\MCP9X.LOG".replace("\\", "/")
        got, lines = fatstate.examine(image, name=log)
        (self.out / f"{name}-log.txt").write_text("\n".join(line for line in lines if line[:4] == "file") + "\n")
        say(
            f"  RESULT log {name}: size {got.get('size')} in the directory entry, which needs {got.get('need')} "
            f"clusters, chain {got.get('chain')}"
        )

    def same(self, one: str, two: str) -> bool:
        def cmp(letter: str) -> int:
            files = [self.work / f"{name}-{letter}.img" for name in (one, two)]
            return subprocess.run(["cmp", "-s", *files], check=False).returncode

        return all(cmp(letter) == 0 for letter in self.images)

    def set(self, units: int, flags: int, guard: int = 0, delay: int = 0, commit: int = 0, bulk: int = 0) -> None:
        line = f"= {units:X} {flags:X} {guard} {delay} {commit} {bulk}"
        answer = self.np.ask(line)
        if answer != line:
            raise SystemExit(f"NETPROBE answered {answer!r} to {line!r}")

    def flushed(self) -> dict[str, object]:
        """The McpProbeFlushed that NETPROBE read last."""
        line = self.np.ask("j") or ""
        words = line.split()[1:]
        got: dict[str, object] = {"units": {}}
        for word in words:
            if "=" in word:
                name, _, value = word.partition("=")
                got[name] = int(value, 16 if name == "done" else 10)
            elif ":" in word:
                unit, _, values = word.partition(":")
                error, ms = values.split(",")
                got["units"][int(unit)] = (int(error), int(ms))  # type: ignore[index]
        say(f"  {line}")
        return got

    def examine_bulk(self, name: str, marks: dict[str, str]) -> bool:
        """Reads the bulk files from the disk copies called name.

        marks has the mark of the write by its letter. True when every file
        is complete on both drives.
        """
        files = [("MCPBULK.DAT", self.args.bulk * 2048)]
        files += [(f"MCPBULK/F{n:02X}.DAT", BULK_BLOCK // 512) for n in range(BULK_SMALL)]
        whole = True
        for letter in self.images:
            mark = marks.get(BULK_LETTERS[letter], "")
            got = fatstate.examine_files(self.work / f"{name}-{letter}.img", mark, files)
            say(
                f"  RESULT bulk {name} {letter}: {got['image']} of {got['sectors']} sectors on the disk, "
                f"{got['placed']} in their place, {got['found']} of {len(files)} files in the directory, "
                f"{got['whole']} complete"
            )
            whole = whole and got["whole"] == len(files)
        return whole

    def marks(self, name: str) -> set[str]:
        """The marks of all writes of NETPROBE that are in the disk copies called name."""
        found: set[str] = set()
        for letter in self.images:
            volume = fatstate.Volume(self.work / f"{name}-{letter}.img", 63)
            found |= {data[8:17].decode("latin-1") for data in volume.marked().values()}
        return {mark for mark in found if re.fullmatch("[A-D][0-9A-F]{8}", mark)}

    def written(self) -> tuple[int, int, dict[str, str]]:
        """What NETPROBE reports about its last writes: the time and the bytes of the bulk files, the marks by letter."""
        answer = self.np.ask("b")
        if answer is None:
            raise SystemExit("NETPROBE does not answer b")
        _, ms, size, bulk, test = answer.split()
        return int(ms), int(size), {letter: letter + (bulk if letter in "AB" else test) for letter in "ABCD"}

    async def free(self) -> bool:
        """A step that measures with Windows running starts with this check: a HANG16 of an earlier step still runs."""
        return self.expect("a USER call of NETPROBE returns: Windows runs", (await self.probe("u", 10)).ok)

    async def hold(self) -> bool:
        await self.exec(f"{self.path('HANG16.EXE')} 3")
        return self.expect("a USER call of NETPROBE does not return: HANG16 holds Win16Mutex", await self.stalled(20))


def last_write(state: dict[str, object], old: set[str] | None = None) -> tuple[str, dict[str, int]]:
    """The mark of the write to the test file with the highest tick count, and what fatstate reports about it.

    Marks in old are left out.
    """
    writes = state["writes"]
    assert isinstance(writes, dict)
    marks = [mark for mark in writes if mark[0] in "CD" and mark not in (old or set())]
    return (max(marks), writes[max(marks)]) if marks else ("", {})


def complete(state: dict[str, object], write: dict[str, int], sectors: int = SECTORS) -> bool:
    """Every sector of the write is on the disk, in the chain of the file."""
    return bool(write.get("placed", 0) == sectors and state["chain_ends"] and state["fat_differences"] == 0)


async def step_setup(run: FlushRun) -> None:
    await base.step_setup(run)
    run.expect("V opens the driver", (await run.probe("V", 30)).ok)
    await run.get("I")
    opened = await run.probe("O")
    if not run.expect("O opens both test files", opened.ok and opened.detail & 3 == 3):
        raise SystemExit("no test files")


async def flush_round(run: FlushRun, name: str, stalled: bool) -> None:
    if not run.expect("S writes to both files", (await run.probe("S")).ok):
        return
    run.copy_disk(f"{name}-written")
    result = await run.probe("B", 20)
    user = run.np.state("u") if stalled else None
    run.copy_disk(f"{name}-flushed")
    got = run.flushed()
    units: dict[int, tuple[int, int]] = got["units"]  # type: ignore[assignment]
    run.expect(
        f"_VolFlush of C and D returns 0 within {FLUSH_LIMIT_MS} ms"
        + (" while the USER call still waits" if stalled else ""),
        result.ok
        and set(units) == {2, 3}
        and all(error == 0 and ms < FLUSH_LIMIT_MS for error, ms in units.values())
        and (user is None or user.state == 1),
    )
    run.examine(f"{name}-written")
    marks = run.written()[2]
    for letter, state in run.examine(f"{name}-flushed").items():
        writes = state["writes"]
        assert isinstance(writes, dict)
        run.expect(
            f"after the flush every sector of the write is on {letter}:, in the chain",
            complete(state, writes.get(marks[letter], {})),
        )


async def step_calls(run: FlushRun) -> None:
    if not await run.free():
        return
    say("=== units without changed data")
    run.set(C_AND_D, 0)
    await run.probe("B", 20)
    run.flushed()
    say("=== the other units, without A: and B:")
    run.set(0x3FFFFF0, 0)
    run.expect("_VolFlush of the units E: to Z: returns", (await run.probe("B", 30)).ok)
    run.flushed()
    run.set(C_AND_D, 0)
    for number in range(1, run.rounds + 1):
        say(f"=== Windows runs, round {number}")
        await flush_round(run, f"run{number}", False)
    if not await run.hold():
        return
    for number in range(1, run.rounds + 1):
        say(f"=== HANG16 holds Win16Mutex, round {number}")
        await flush_round(run, f"stall{number}", True)


async def step_bulk(run: FlushRun) -> None:
    """The time of _VolFlush after a write of several megabytes and the write to the test files."""
    if not await run.free():
        return
    for stalled in (False, True):
        if stalled and not await run.hold():
            return
        for number in range(1, run.rounds + 1):
            name = f"{'stall' if stalled else 'run'}{number}"
            say(f"=== bulk, {'HANG16 holds Win16Mutex' if stalled else 'Windows runs'}, round {number}")
            run.set(C_AND_D, 0, bulk=run.args.bulk)
            run.np.ask("p")  # the next p has the longest pause of the loop from here on
            result = await run.probe("R", BULK_LIMIT_S, patient=True)
            if not run.expect(f"the write and the flush return within {BULK_LIMIT_S} s", result.ok):
                say(f"  {result}; no reading of this round, the step ends")
                return
            user = run.np.state("u") if stalled else None
            pause = (run.np.ask("p") or "").split()
            longest = f"{pause[3]} ms" if len(pause) == 5 else "not known"
            say(f"  RESULT loop {name}: the longest pause of the network loop of NETPROBE was {longest}")
            run.copy_disk(f"{name}-bulk")
            got = run.flushed()
            ms, size, marks = run.written()
            units: dict[int, tuple[int, int]] = got["units"]  # type: ignore[assignment]
            say(
                f"  RESULT bulk {name}: {size} bytes written in {ms} ms, _VolFlush of C and D took "
                f"{got.get('total')} ms: {units}"
            )
            run.expect(
                "_VolFlush of C and D returns 0" + (" while the USER call still waits" if stalled else ""),
                set(units) == {2, 3}
                and all(error == 0 for error, _ in units.values())
                and (user is None or user.state == 1),
            )
            whole = run.examine_bulk(f"{name}-bulk", marks)
            same = all(state["fat_differences"] == 0 for state in run.examine(f"{name}-bulk").values())
            run.expect(
                "after the flush every bulk file is complete on the disk, and the FATs are equal", whole and same
            )
            await asyncio.sleep(10)


COMMITS = {"none": 0, "own": 1, "second": 2, "lock": 3, "hold": 4, "close": 5}
COMMIT_PROBES = {"own": "q", "second": "7", "lock": "8", "hold": "9"}


async def step_commit(run: FlushRun) -> None:
    if not run.args.stalled_only and not await run.free():
        return
    run.set(C_AND_D, 0)
    for stalled in (True,) if run.args.stalled_only else (False, True):
        when = "stall" if stalled else "run"
        if stalled and not await run.hold():
            return
        for kind in run.args.kinds.split(","):
            key = COMMIT_PROBES[kind]
            say(f"=== {kind}, {'HANG16 holds Win16Mutex' if stalled else 'Windows runs'}")
            run.expect("S writes to both files", (await run.probe("S")).ok)
            await run.probe("B", 20)
            run.copy_disk(f"{when}-{kind}-flushed")
            result = await run.probe(key, 10)
            run.copy_disk(f"{when}-{kind}-commit")
            before = run.examine(f"{when}-{kind}-flushed")
            after = run.examine(f"{when}-{kind}-commit")
            for letter in run.images:
                size, need = after[letter]["size"], after[letter]["chain"]
                say(
                    f"  RESULT {kind}, {when}, {letter}: {result}; size in the directory entry "
                    f"{before[letter]['size']} -> {size}, chain {need} clusters, {after[letter]['need']} needed"
                )
            if result.state == 1:
                say("  the call has not returned; the step ends")
                return
            if kind == "hold":
                say(f"  B with the locks held: {await run.probe('B', 10)}")
                run.flushed()
                return
            run.expect("S and B work after it", (await run.probe("S")).ok and (await run.probe("B", 20)).ok)


async def step_guard(run: FlushRun) -> None:
    if not await run.hold():
        return
    guard = 2000
    for hang, hang_flag in (("wait", HANG_WAIT), ("loop", HANG_SPIN)):
        for kind, kind_flag in (("global", 0), ("asynchronous", GUARD_ASYNC)):
            say(f"=== {hang}, {kind} time-out of {guard} ms")
            run.set(0, hang_flag | kind_flag, guard)
            say(f"  B: {run.np.start('B')}")
            await asyncio.sleep(4)
            if hang == "wait":
                await run.probe("z")
                run.flushed()
                await run.probe("y")
            limit = time.monotonic() + 30
            result = run.np.state("B")
            while result.state != 2 and time.monotonic() < limit:
                await asyncio.sleep(0.5)
                result = run.np.state("B")
            say(f"  B: {result}")
            got = run.flushed()
            fired = int(str(got.get("fired", 0)))
            say(
                f"  RESULT {hang}, {kind}: accepted {got.get('guard')}, "
                f"{f'callback after {fired} ms' if fired else 'no callback'}, call {got.get('total')} ms"
            )
            if hang == "wait" or kind == "asynchronous":
                run.expect("the callback runs within 500 ms of its time", guard <= fired + 60 and fired <= guard + 500)


async def step_locked(run: FlushRun) -> None:
    """Level 0 needs a volume without open files; level 1 is offered by the daemon on Windows 98 SE only."""
    if not await run.free():
        return
    d = hwmsg.drive_number("D")
    run.set(1 << d, 0, 3000)
    for stalled in (False, True):
        if stalled and not await run.hold():
            return
        for level in (1, 0):
            say(f"=== level {level} lock of D: by the daemon{', HANG16 holds Win16Mutex' if stalled else ''}")
            if level == 0:
                await run.probe("m")
            else:
                await run.probe("O")
                await run.probe("S")
            try:
                await run.client.request(proto.HW_VOL_LOCK, hwmsg.pack_vol_lock(d, level, 1))
            except (BridgeError, GuestError) as exc:
                say(f"  RESULT locked, level {level}, stalled {stalled}: no lock ({exc})")
                continue
            result = await run.np.run("B", 8.0)
            say(f"  B: {result}")
            if result.state == 1:
                await run.probe("z")
            run.flushed()
            say(
                f"  RESULT locked, level {level}, stalled {stalled}: _VolFlush "
                f"{'returned' if result.state == 2 else 'HAS NOT RETURNED after 8 s'}"
            )
            try:
                await run.client.request(proto.HW_VOL_UNLOCK, hwmsg.pack_vol_unlock(d))
                say("  the daemon has released the lock")
            except (BridgeError, GuestError) as exc:
                say(f"  HW_VOL_UNLOCK: {exc}")
            await asyncio.sleep(1)
            say(f"  B: {run.np.state('B')}")


def watch(run: FlushRun, key: str, limit: float) -> tuple[float, str]:
    """Starts the probe and copies the disks when the reset counter changes.

    Returns two values: the time in seconds from the command to the change
    of the counter, or -1 when it did not change, and the text to print.
    """
    before = run.counters()
    auto = vmctl.Automation("unix:" + run.sock, timeout=60.0)
    auto.connect(wait=30.0)
    try:
        sent = run.sent = time.monotonic()
        answer = run.np.ask(key, 0.3)
        while time.monotonic() - sent < limit:
            info = auto.info()
            if (int(info["soft_resets"]), int(info["hard_resets"])) != before:
                counted = time.monotonic() - sent
                run.copy_disk("reset")
                copied = time.monotonic() - sent
                time.sleep(1.0)
                run.copy_disk("reset1s")
                return counted, (
                    f"{key} sent, answer {answer!r}; the reset is counted {counted * 1000:.0f} ms after it, "
                    f"the disks are copied after {copied * 1000:.0f} ms"
                )
            time.sleep(0.01)
        return -1.0, f"{key} sent, answer {answer!r}: no reset in {limit:.0f} s"
    finally:
        auto.close()


async def watched_reset(run: FlushRun, key: str, limit: float) -> float | None:
    run.tick_before = await run.tick()
    await run.client.close()
    counted, text = watch(run, key, limit)
    say(f"  {text}")
    if counted < 0:
        return None
    run.expect("nothing is written to the disks in the second after the reset", run.same("reset", "reset1s"))
    for letter in run.images:
        (run.work / f"reset1s-{letter}.img").unlink()
    return counted


def port_open(host: str, port: int) -> bool:
    try:
        socket.create_connection((host, port), 1.0).close()
    except OSError:
        return False
    return True


async def watch_boot(run: FlushRun) -> float | None:
    """Watches the screen from the reset until the daemon listens.

    Prints each change of the description of the screen and saves a picture
    whenever the picture has changed; its name has the time in tenths of a
    second. No key is pressed. Returns the time from the reset command to
    the open port in seconds.
    """
    last = ""
    picture = b""
    new = run.out / "boot.new.png"
    while time.monotonic() - run.sent < run.args.restart_wait:
        at = time.monotonic() - run.sent
        run.machine(lambda a: a.screenshot(str(new)))
        if new.read_bytes() != picture:
            picture = new.read_bytes()
            new.replace(run.out / f"boot{at * 10:05.0f}.png")
        screen = run.screen()
        if screen != last:
            say(f"  {at:6.1f} s after the command: {screen}")
            last = screen
        if at > 5 and port_open(run.args.guest, run.args.port):
            return time.monotonic() - run.sent
        await asyncio.sleep(0.5)
    return None


async def after_restart(run: FlushRun) -> None:
    """Waits for the next run of Windows and reads the test files through the daemon."""
    seconds = await watch_boot(run)
    if not run.expect("Windows starts again and its daemon listens, without a key press", seconds is not None):
        return
    say(f"  RESULT restart: the daemon listens {seconds:.1f} s after the command")
    await asyncio.sleep(25)
    if not run.expect("the daemon opens a session", await run.session(60)):
        return
    run.expect("its tick count is lower than before the reset", await run.tick() < run.tick_before)
    for letter in run.images:
        data = await read_file(run.client, f"{letter}:\\MCPFLUSH.DAT")
        good = 0
        for number, at in enumerate(range(0, len(data), 512)):
            sector = data[at : at + 512]
            if sector[:9] == b"MCPFLUSH" + letter.encode() and int(sector[17:21], 16) == number:
                good += fatstate.right(sector)
        say(f"  RESULT after the restart: {letter}:\\MCPFLUSH.DAT has {len(data)} bytes, {good} sectors of the write")
        size = len(data)
        for part in (b"appended", bytes(32768)):
            try:
                payload = fsmsg.pack_fs_write(f"{letter}:\\MCPFLUSH.DAT", size, 0, part, base.CODEC)
                size += fsmsg.parse_fs_write(await run.client.request(proto.FS_WRITE, payload))
                answer = f"accepted, the file has {size} bytes"
            except GuestError as exc:
                answer = f"refused: {exc}"
            say(f"  RESULT a write of {len(part)} bytes at the end of {letter}:\\MCPFLUSH.DAT: {answer}")


def report_disk(run: FlushRun, flushed: bool, control: bool) -> None:
    """The state of the disks at the reset, from the copies."""
    for letter, state in run.examine("reset", with_fsck=True).items():
        last = last_write(state, run.old_marks)[1]
        whole = complete(state, last)
        if flushed and run.args.new_files and run.args.commit == "none":
            on_disk = last.get("image", 0) == SECTORS and state["fat_differences"] == 0
            run.expect(
                f"every sector of the write is on {letter}:, and the new file has size 0 and no cluster",
                on_disk and state.get("size") == 0 and state.get("chain") == 0,
            )
        elif flushed:
            run.expect(f"every sector of the write is on {letter}:, in the chain, and the FATs are equal", whole)
        elif control:
            run.expect(f"without a flush the write is not complete on {letter}:", not whole)
        say(
            f"  RESULT {letter}: {last.get('image', 0)} of {SECTORS} sectors on the disk, {last.get('placed', 0)} "
            f"in the chain, {last.get('inside', 0)} "
            f"inside the size {state.get('size')}, chain {state.get('chain')} clusters, {state.get('need')} needed, "
            f"FAT differences {state['fat_differences']}, clean {state['clean']}, "
            f"FSInfo difference {state.get('fsinfo_difference', 'none')}"
        )


async def step_reset(run: FlushRun) -> None:
    args = run.args
    if not await run.hold():
        return
    run.copy_disk("before")
    run.examine("before")
    run.old_marks = run.marks("before")
    units = int(args.units, 16)
    run.set(units, PULSE_AFTER, 0, args.delay, COMMITS[args.commit], args.bulk)
    say(f"  units {units:X}h, delay {args.delay} ms, commit {args.commit}, bulk {args.bulk} MB")
    counted = await watched_reset(run, "R", (BULK_LIMIT_S if args.bulk else 30) + args.delay / 1000)
    if not run.expect("the emulator counts a reset", counted is not None):
        return
    run.old_marks |= {mark for mark in run.marks("reset") if int(mark[1:], 16) < run.tick_before}
    await after_restart(run)
    flushed = bool(units) or args.commit not in ("none", "close")
    control = not flushed and args.delay == 0 and args.commit == "none"
    report_disk(run, flushed, control)
    if args.bulk:
        marks = {mark[0]: mark for mark in sorted(run.marks("reset") - run.old_marks)}
        whole = run.examine_bulk("reset", marks)
        if units & C_AND_D == C_AND_D:
            run.expect("every bulk file is complete on the disk at the reset", whole)
        elif control:
            run.expect("without a flush not every bulk file is complete on the disk", not whole)


async def step_guardreset(run: FlushRun) -> None:
    args = run.args
    if not await run.hold():
        return
    flags = GUARD_PULSE | (GUARD_ASYNC if args.use_async else 0) | (HANG_SPIN if args.hang == "spin" else HANG_WAIT)
    run.set(0, flags, 2000)
    counted = await watched_reset(run, "B", 30)
    say(
        f"  RESULT hang {args.hang}, {'asynchronous' if args.use_async else 'global'} guard of 2000 ms: "
        f"{'no reset' if counted is None else f'reset after {counted:.2f} s'}"
    )
    if args.use_async or args.hang == "wait":
        run.expect(
            "the guard resets the machine 2 to 3 s after the call", counted is not None and 1.9 <= counted <= 3.0
        )
    if counted is not None:
        await after_restart(run)


STEPS = {
    "setup": step_setup,
    "calls": step_calls,
    "commit": step_commit,
    "guard": step_guard,
    "locked": step_locked,
    "reset": step_reset,
    "guardreset": step_guardreset,
    "bulk": step_bulk,
}


async def main_async(args: argparse.Namespace) -> None:
    client = GuestClient(
        args.guest, args.port, args.secret.encode(),
        connect_timeout=3.0, backoff_initial=0.3, backoff_max=1.0,
    )  # fmt: skip
    run = FlushRun(client, args)
    try:
        if not await run.session(args.wait):
            raise SystemExit(f"the daemon of {args.guest} does not respond")
        session = await client.connect()
        say(
            f"guest {args.guest} ({args.label}): Windows {session.os_major}.{session.os_minor} build {session.os_build}"
        )
        for name in args.steps:
            say(f"##### {name}")
            await STEPS[name](run)
    finally:
        run.np.close()
        await client.close()
        say(f"readings as expected: {run.held}; not as expected: {run.missed}")


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("steps", nargs="+", choices=sorted(STEPS), metavar="STEP")
    parser.add_argument("--guest", required=True, metavar="HOST", help="address of the daemon")
    parser.add_argument("--vm", required=True, help="name of the VM of start-auto.sh")
    parser.add_argument("--image", required=True, help="file name of the disk image with C:")
    parser.add_argument("--label", required=True, help="directory name under records/flushprobe")
    parser.add_argument("--port", type=int, default=proto.TCP_PORT)
    parser.add_argument("--probe-port", type=int, default=9801, help="port of NETPROBE")
    parser.add_argument("--secret", default="test-secret", help="shared secret of the daemon")
    parser.add_argument("--dir", default="C:\\MCP9X", help="directory of the fixtures on the guest")
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--vxd", metavar="FILE", help="driver file that setup copies as MCPPROBE.VXD")
    parser.add_argument("--wait", type=float, default=0, metavar="SECONDS")
    parser.add_argument("--restart-wait", type=float, default=300, metavar="SECONDS")
    parser.add_argument("--units", default="0", metavar="HEX", help="reset: bit N flushes unit N (C = 4)")
    parser.add_argument("--kinds", default="own,second,lock", help="commit: the kinds in their order")
    parser.add_argument("--stalled-only", action="store_true", help="commit: only while HANG16 holds Win16Mutex")
    parser.add_argument("--delay", type=int, default=0, metavar="MS", help="reset: the wait after the write")
    parser.add_argument("--commit", choices=sorted(COMMITS), default="none", help="reset: what follows the wait")
    parser.add_argument(
        "--bulk", type=int, default=0, metavar="MB", choices=range(32),
        help="bulk, reset: the size of the large file on each drive, at most 31",
    )  # fmt: skip
    parser.add_argument(
        "--new-files",
        action="store_true",
        help="reset: the test files were not on the guest before setup; changes what is expected",
    )
    parser.add_argument("--async", dest="use_async", action="store_true", help="guardreset: asynchronous time-out")
    parser.add_argument("--hang", choices=("wait", "spin"), default="wait", help="guardreset: what does not return")
    logging.getLogger("mcp9x_bridge").setLevel(logging.ERROR)
    args = parser.parse_args()
    if "bulk" in args.steps and not args.bulk:
        parser.error("the step bulk needs --bulk")
    asyncio.run(main_async(args))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
