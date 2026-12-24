#!/usr/bin/env python3
"""Runs measurements with the probe driver on a guest (docs/TESTING.md, Phase 4, steps 1 and 3).

    uv run --project bridge python tools/vxdprobe_run.py \\
        --guest 10.0.9.98 --vm win98se-p55t2p4-mcp9x --label win98se setup load stall kill none end

The tool runs where the guest is reachable; for the test VMs that is
under `vmnet.sh exec` of 86box-vm-tools. It talks to the daemon of the
guest, which copies and starts the fixtures (NETPROBE.EXE, MCPPROBE.VXD,
HANG16.EXE), to NETPROBE on its own port, and to the emulator of the VM
through its automation socket (the reset counters, the screen, the
registers). The printed output is the record of the run. A line "as
expected" or "NOT AS EXPECTED" names a reading whose expected value was
written down before the run; the last line counts both kinds.

Steps, run in the order given:

    setup     end a NETPROBE that runs on the guest, make the directory
              --dir if it is missing, copy the fixtures there and start
              NETPROBE
    load      Windows loads and unloads the driver, --rounds times; with
              --short NETPROBE opens it by its short path
    stall     device control calls, the unload and the load while HANG16
              holds Win16Mutex, --rounds times
    kill      the process that holds the driver is ended with
              TerminateProcess, --rounds times while it is the only
              holder and --rounds times while a second process holds the
              driver too
    suspend   the driver stays loaded while Windows 95 suspends the
              machine and after the wake key; do not pass --keys
    none      the pulse that resets nothing (command FFh), with the reset
              counters of the emulator before and after it
    reset     the pulse that resets the processor (command FEh); the
              tool then watches the emulator and waits for the daemon of
              the next run of Windows; do not pass --keys
    resetstalled  as reset, while HANG16 holds Win16Mutex
    end       tell NETPROBE to end

The probes themselves are in src/fixtures/netprobe.c and the driver in
src/fixtures/mcpprobe.c. The daemon serves one session: no bridge and no
test run may use the guest meanwhile. After reset and resetstalled the
guest has been reset without a shutdown: restore its saved state.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import socket
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import vmctl
from deploy import write_file
from mcp9x_bridge import fsmsg, procmsg, proto
from mcp9x_bridge.client import GuestClient
from mcp9x_bridge.errors import BridgeError, GuestError

ROOT = Path(__file__).resolve().parent.parent
CODEC = "cp1252"
FIXTURES = ("NETPROBE.EXE", "MCPPROBE.VXD", "HANG16.EXE")
PROBES = {
    "V": "vxdload", "I": "vxdget", "C": "vxdclose", "N": "vxdname", "J": "vxdget2",
    "n": "vxdclose2", "H": "vxdchild", "h": "vxdkill", "Y": "vxdnone", "Z": "vxdreset",
    "l": "vxdshort", "u": "user",
}  # fmt: skip
MSG_LOAD = 0x1B  # the message of a dynamic load
MSG_UNLOAD = 0x1C  # the message of a dynamic unload
ERROR_FILE_NOT_FOUND = 2
ERROR_GEN_FAILURE = 31
STARTED = time.monotonic()


def say(text: str) -> None:
    print(f"{time.monotonic() - STARTED:7.1f} s  {text}", flush=True)


@dataclass
class Result:
    """The result of one probe of NETPROBE.

    The state is 0 when the probe was not run, 1 while it runs, 2 when it
    is done, and -1 when NETPROBE did not answer.
    """

    state: int = -1
    ms: int = 0
    err: int = 0
    detail: int = 0

    @property
    def ok(self) -> bool:
        return self.state == 2 and self.err == 0

    def __str__(self) -> str:
        if self.state == -1:
            return "no answer from NETPROBE"
        if self.state == 0:
            return "not run"
        if self.state == 1:
            return f"still running after {self.ms} ms, detail {self.detail}"
        return f"done in {self.ms} ms, error {self.err}, detail {self.detail}"


@dataclass
class Driver:
    """What MCPPROBE_GET returned: the "i" line of NETPROBE."""

    key: str = ""
    ddb: int = 0
    opens: int = 0
    closes: int = 0
    calls: int = 0
    other: int = 0
    msgs: dict[int, int] = field(default_factory=dict)

    @property
    def loads(self) -> int:
        return self.msgs.get(MSG_LOAD, 0)

    @property
    def unloads(self) -> int:
        return self.msgs.get(MSG_UNLOAD, 0)

    def __str__(self) -> str:
        msgs = ", ".join(f"{n:02X}h: {count}" for n, count in sorted(self.msgs.items()))
        return (
            f"DDB at {self.ddb:08X}h, opens {self.opens}, closes {self.closes}, "
            f"calls {self.calls}, messages {msgs or 'none'}, other messages {self.other}"
        )


class Netprobe:
    """The line-oriented connection to NETPROBE."""

    def __init__(self, host: str, port: int) -> None:
        self.host = host
        self.port = port
        self.sock: socket.socket | None = None
        self.buf = b""

    def close(self) -> None:
        if self.sock is not None:
            self.sock.close()
        self.sock = None
        self.buf = b""

    def ask(self, command: str, timeout: float = 5.0) -> str | None:
        """Sends one command and returns the answer, or None when none arrives in time."""
        try:
            if self.sock is None:
                self.sock = socket.create_connection((self.host, self.port), timeout=timeout)
            self.sock.settimeout(timeout)
            self.sock.sendall(command.encode("ascii") + b"\n")
            while b"\n" not in self.buf:
                chunk = self.sock.recv(8192)
                if not chunk:
                    raise ConnectionError("closed")
                self.buf += chunk
        except OSError:
            # A late answer must not be taken for the answer to a later command.
            self.close()
            return None
        line, _, self.buf = self.buf.partition(b"\n")
        return line.decode("ascii", "replace").strip()

    def states(self, timeout: float = 5.0) -> dict[str, Result] | None:
        line = self.ask("s", timeout)
        if line is None or not line.startswith("s"):
            return None
        out = {}
        for item in line.split()[1:]:
            name, _, values = item.partition("=")
            state, ms, err, detail = (int(v) for v in values.split(","))
            out[name] = Result(state, ms, err, detail)
        return out

    def state(self, key: str) -> Result:
        states = self.states()
        return states[PROBES[key]] if states else Result()

    def start(self, key: str) -> str | None:
        return self.ask(key)

    async def run(self, key: str, seconds: float = 10.0, patient: bool = False) -> Result:
        """Starts a probe and waits until it is done, at most the given time.

        A probe whose last run has not returned is not started again: the
        result is then "still running", or no result when that run ends
        meanwhile. A question about the state that gets no answer within 5 s
        ends the wait, except with `patient`: then the question is repeated
        until the time is over.
        """
        answer = self.start(key)
        if answer != f"ok {key}":
            say(f"  {key}: NETPROBE answered {answer!r}")
            earlier = self.state(key) if answer == f"busy {key}" else Result()
            return earlier if earlier.state == 1 else Result()
        limit = time.monotonic() + seconds
        while True:
            result = self.state(key)
            silent = result.state == -1 and not patient
            if result.state == 2 or silent or time.monotonic() >= limit:
                return result
            await asyncio.sleep(0.1)

    def driver(self) -> Driver | None:
        line = self.ask("i")
        if line is None or line == "i none" or not line.startswith("i "):
            return None
        words = line.split()
        fields = dict(w.split("=", 1) for w in words[2:])
        msgs = {}
        for item in filter(None, fields.get("msgs", "").split(",")):
            number, _, count = item.partition(":")
            msgs[int(number, 16)] = int(count)
        return Driver(
            words[1], int(fields["ddb"], 16), int(fields["opens"]), int(fields["closes"]),
            int(fields["calls"]), int(fields["other"]), msgs,
        )  # fmt: skip


class Run:
    def __init__(self, client: GuestClient, args: argparse.Namespace) -> None:
        self.client = client
        self.args = args
        self.dir: str = args.dir
        self.rounds: int = args.rounds
        self.np = Netprobe(args.guest, args.probe_port)
        self.out = ROOT / "records" / "vxdprobe" / args.label
        self.out.mkdir(parents=True, exist_ok=True)
        self.held = 0
        self.missed = 0
        run_dir = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
        self.sock = os.path.join(run_dir, f"86box-{args.vm}.sock")

    def path(self, name: str) -> str:
        return f"{self.dir}\\{name}"

    def expect(self, what: str, held: bool) -> bool:
        if held:
            self.held += 1
            say(f"  as expected: {what}")
        else:
            self.missed += 1
            say(f"  NOT AS EXPECTED: {what}")
        return held

    # -- the daemon ----------------------------------------------------

    async def session(self, seconds: float) -> bool:
        """Opens a session with the daemon; returns False when none opens in time."""
        started = time.monotonic()
        while True:
            try:
                await self.client.connect(force=True)
                return True
            except BridgeError:
                if time.monotonic() - started >= seconds:
                    return False
                await asyncio.sleep(2)

    async def exec(self, command: str) -> int:
        payload = procmsg.pack_proc_exec(0, 0, 0, command, self.dir, CODEC)
        answer = await self.client.request(proto.PROC_EXEC, payload, timeout_ms=10000)
        pid = int(str(procmsg.parse_proc_exec(answer)["pid"]))
        say(f"  started {command!r}: pid {pid}")
        return pid

    async def pids(self, exe: str) -> list[int]:
        answer = await self.client.request(proto.PROC_LIST)
        wanted = "\\" + exe.upper()
        return [
            int(str(p["pid"]))
            for p in procmsg.parse_proc_list(answer, CODEC)
            if ("\\" + str(p["exe"]).upper()).endswith(wanted)
        ]

    async def kill(self, exe: str) -> None:
        for pid in await self.pids(exe):
            try:
                await self.client.request(proto.PROC_KILL, procmsg.pack_proc_kill(pid, 99))
                say(f"  ended {exe} (pid {pid}) with PROC_KILL")
            except GuestError as exc:
                say(f"  PROC_KILL of {exe} (pid {pid}) did not work: {exc}")

    async def wait_gone(self, exe: str, seconds: float) -> bool:
        limit = time.monotonic() + seconds
        while True:
            try:
                if not await self.pids(exe):
                    return True
            except (BridgeError, GuestError) as exc:
                say(f"  PROC_LIST: {exc}")
            if time.monotonic() >= limit:
                return False
            await asyncio.sleep(0.5)

    async def tick(self) -> int:
        return int(str((await self.client.health())["tick"]))

    # -- the emulator --------------------------------------------------

    def machine(self, call):
        """One short connection to the emulator: its socket takes one client."""
        auto = vmctl.Automation("unix:" + self.sock, timeout=60.0)
        auto.connect(wait=30.0)
        try:
            return call(auto)
        finally:
            auto.close()

    def counters(self) -> tuple[int, int]:
        info = self.machine(lambda a: a.info())
        return int(info["soft_resets"]), int(info["hard_resets"])

    def screen(self) -> str:
        """The description of the screen that "vmctl.py VM screen" prints.

        That command needs Pillow, which the environment of the bridge
        does not have. The command therefore runs in the Python from
        which the environment is made.
        """
        python = Path(sys.base_prefix) / "bin" / "python3"
        done = subprocess.run(
            [str(python), "-I", str(ROOT / "tools" / "vmctl.py"), self.args.vm, "screen"],
            capture_output=True, text=True, timeout=60, check=False,
        )  # fmt: skip
        if done.returncode != 0:
            return f"unknown ({done.stderr.strip().splitlines()[-1:]})"
        return done.stdout.strip()

    def save_machine(self, name: str) -> dict[str, object]:
        """Saves registers (three readings), the first megabyte and a screenshot."""

        def read(auto):
            regs = []
            for _ in range(3):
                regs.append(auto.regs())
                time.sleep(1.0)
            low = b"".join(auto.memr(a, 0x10000) for a in range(0, 0x100000, 0x10000))
            auto.screenshot(str(self.out / f"{name}.png"))
            return {"regs": regs, "info": auto.info(), "low": low}

        got = self.machine(read)
        (self.out / f"{name}.low.bin").write_bytes(got.pop("low"))
        (self.out / f"{name}.json").write_text(json.dumps(got, indent=1))
        return got

    def boot_word(self) -> int:
        """The word at 0040:0072: the firmware reads it after a reset (1234h: warm start)."""
        return int.from_bytes(self.machine(lambda a: a.memr(0x472, 2)), "little")

    # -- NETPROBE ------------------------------------------------------

    async def probe(self, key: str, seconds: float = 10.0, patient: bool = False) -> Result:
        result = await self.np.run(key, seconds, patient)
        say(f"  {key} ({PROBES[key]}): {result}")
        return result

    async def get(self, key: str = "I") -> Driver | None:
        """MCPPROBE_GET through handle A (I) or handle B (J)."""
        result = await self.np.run(key)
        if not result.ok:
            say(f"  {key} ({PROBES[key]}): {result}")
            return None
        driver = self.np.driver()
        if driver is None or driver.key != key:
            say(f"  {key} ({PROBES[key]}): {result}, and the i line has no reading of it")
            return None
        say(f"  {key} ({PROBES[key]}) in {result.ms} ms: {driver}")
        return driver

    async def not_loaded(self, when: str) -> bool:
        """The check that no driver named MCPPROBE is loaded: N must fail with error 2."""
        result = await self.probe("N")
        held = self.expect(
            f"{when}: N opens nothing (error 2)",
            result.state == 2 and result.err == ERROR_FILE_NOT_FOUND,
        )
        if result.ok:
            driver = await self.get("J")
            if driver is not None:
                fresh = driver.opens == 1 and driver.loads == 1
                say(
                    "  the driver that N opened "
                    + ("was loaded by N itself" if fresh else "had been loaded before N")
                )
            await self.probe("n")
        return held

    async def stalled(self, seconds: float) -> bool:
        """Waits until a USER call of NETPROBE has not returned for 1 s."""
        limit = time.monotonic() + seconds
        while time.monotonic() < limit:
            result = await self.np.run("u", 1.0)
            if result.state == 1:
                return True
            await asyncio.sleep(0.3)
        return False


async def step_setup(run: Run) -> None:
    await run.kill("NETPROBE.EXE")
    await run.wait_gone("NETPROBE.EXE", 10)
    try:
        await run.client.request(proto.FS_MKDIR, fsmsg.pack_path(run.dir, CODEC))
        say(f"  made the directory {run.dir}")
    except GuestError as exc:
        say(f"  {run.dir}: {exc}")  # the default directory normally exists already
    for name in FIXTURES:
        source = ROOT / "build" / "fixtures" / name
        if name == "MCPPROBE.VXD" and run.args.vxd:
            source = Path(run.args.vxd)
        data = source.read_bytes()
        await write_file(run.client, run.path(name), data)
        say(f"  copied {name} ({len(data)} bytes)")
    await run.exec(f'"{run.path("NETPROBE.EXE")}" {run.args.probe_port}')
    limit = time.monotonic() + 30
    version = None
    while version is None and time.monotonic() < limit:
        version = run.np.ask("v", 2.0)
        if version is None:
            await asyncio.sleep(1)
    say(f"  NETPROBE: {version}")
    if version is None:
        raise SystemExit("NETPROBE does not answer")


async def step_load(run: Run) -> None:
    await run.not_loaded("before the first load")
    for number in range(1, run.rounds + 1):
        say(f"=== load, round {number}")
        key = "l" if run.args.short else "V"
        run.expect(f"{key} opens the driver by its path", (await run.probe(key, 30)).ok)
        first = await run.get("I")
        run.expect(
            "the first reading has 1 load message, 1 open, no close and no unload message",
            first is not None and (first.loads, first.opens, first.closes, first.unloads) == (1, 1, 0, 0),
        )
        if run.expect("N opens the loaded driver by its name", (await run.probe("N")).ok):
            second = await run.get("J")
            run.expect(
                "through that handle: the same DDB, 2 opens, 1 load message",
                first is not None and second is not None
                and (second.ddb, second.opens, second.loads) == (first.ddb, 2, 1),
            )  # fmt: skip
            run.expect("that handle closes", (await run.probe("n")).ok)
            third = await run.get("I")
            run.expect(
                "the driver then still responds through the first handle: 2 opens, 1 close, no unload message",
                third is not None and (third.opens, third.closes, third.unloads) == (2, 1, 0),
            )
        run.expect("the first handle closes", (await run.probe("C", 30)).ok)
        if not await run.not_loaded("after the close of the first handle"):
            say("  the rounds end here: the driver is still loaded")
            return


async def step_stall(run: Run) -> None:
    for number in range(1, run.rounds + 1):
        say(f"=== stall, round {number}")
        run.expect("V opens the driver", (await run.probe("V", 30)).ok)
        await run.get("I")
        await run.exec(f"{run.path('HANG16.EXE')} 3 25")
        if not run.expect("a USER call of NETPROBE does not return: HANG16 holds Win16Mutex", await run.stalled(20)):
            await run.wait_gone("HANG16.EXE", 60)
            await run.probe("C", 30)
            continue
        for key, what in (
            ("I", "a device control call"),
            ("C", "the close that unloads the driver"),
            ("V", "the open that loads the driver"),
            ("I", "a device control call to the driver loaded in the stall"),
        ):
            result = await run.np.run(key, 5.0)
            user = run.np.state("u")
            say(f"  {key} ({PROBES[key]}): {result}; the USER call: {user}")
            run.expect(f"{what} returns while the USER call still waits", result.ok and user.state == 1)
        health = await run.client.health()
        say(f"  the daemon: tick {health['tick']}, ui_stall_ms {health['ui_stall_ms']}")
        limit = time.monotonic() + 60
        user = run.np.state("u")
        while user.state == 1 and time.monotonic() < limit:
            await asyncio.sleep(0.5)
            user = run.np.state("u")
        say(f"  after the hold, the USER call: {user}")
        run.expect("the USER call returns when HANG16 releases Win16Mutex", user.state == 2)
        await run.wait_gone("HANG16.EXE", 30)
        for name, result in (run.np.states() or {}).items():
            if result.state == 1:
                say(f"  the probe {name} has not returned: {result}")
        driver = await run.get("I")
        run.expect(
            "the driver that was loaded in the stall responds: 1 load message, 1 open",
            driver is not None and (driver.loads, driver.opens) == (1, 1),
        )
        run.expect("the handle closes", (await run.probe("C", 30)).ok)
        await run.not_loaded("after the round")


async def step_kill(run: Run) -> None:
    for number in range(1, run.rounds + 1):
        say(f"=== forced end, round {number}: only the child holds the driver")
        if not run.expect("the child opens the driver by its path", (await run.probe("H", 60)).ok):
            continue
        run.expect("TerminateProcess ends the child", (await run.probe("h", 60)).ok)
        if not await run.not_loaded("after the forced end of the only process with a handle"):
            say("  the rounds end here: the driver is still loaded")
            return
    for number in range(1, run.rounds + 1):
        say(f"=== forced end, round {number}: NETPROBE holds the driver too")
        run.expect("V opens the driver", (await run.probe("V", 30)).ok)
        first = await run.get("I")
        if not run.expect("the child opens the driver by its path", (await run.probe("H", 60)).ok):
            await run.probe("C", 30)
            continue
        both = await run.get("I")
        run.expect(
            "with both handles open: the same DDB, 2 opens, 1 load message",
            first is not None and both is not None
            and (both.ddb, both.opens, both.loads) == (first.ddb, 2, 1),
        )  # fmt: skip
        run.expect("TerminateProcess ends the child", (await run.probe("h", 60)).ok)
        after = await run.get("I")
        run.expect(
            "after the forced end the driver has 1 close, no unload message, and responds to NETPROBE",
            after is not None and (after.opens, after.closes, after.unloads) == (2, 1, 0),
        )
        run.expect("the handle of NETPROBE closes", (await run.probe("C", 30)).ok)
        if not await run.not_loaded("after the close of the last handle"):
            say("  the rounds end here: the driver is still loaded")
            return


async def step_suspend(run: Run) -> None:
    run.expect("V opens the driver", (await run.probe("V", 30)).ok)
    before = await run.get("I")
    say("  waiting for the suspend: no key is pressed, NETPROBE is asked every 10 s")
    started = time.monotonic()
    suspended = False
    while time.monotonic() - started < run.args.suspend_wait:
        await asyncio.sleep(10)
        answer = run.np.ask("p", 3.0)
        if answer is None:
            screen = run.screen()
            say(f"  no answer from NETPROBE {time.monotonic() - started:.0f} s into the wait; screen: {screen}")
            if "black" in screen:
                suspended = True
                break
    if not run.expect(f"the guest suspends within {run.args.suspend_wait:.0f} s without input", suspended):
        await run.probe("C", 30)
        return
    await asyncio.sleep(60)
    say(f"  after 60 s more: screen {run.screen()}; pressing Shift")
    run.machine(lambda a: vmctl.press(a, ["shift"]))
    woke = time.monotonic()
    answer = None
    while answer is None and time.monotonic() - woke < 120:
        await asyncio.sleep(2)
        answer = run.np.ask("p", 3.0)
    say(f"  NETPROBE: {answer!r}, {time.monotonic() - woke:.0f} s after the key")
    if not run.expect("NETPROBE, the process that holds the handle, answers again after the key", answer is not None):
        return
    after = await run.get("I")
    run.expect(
        "through the handle that was opened before the suspend: the same DDB, 1 load message, 1 open, no close, no unload message",
        before is not None and after is not None
        and (after.ddb, after.loads, after.opens, after.closes, after.unloads) == (before.ddb, 1, 1, 0, 0),
    )  # fmt: skip
    if before is not None and after is not None:
        new = {n: c - before.msgs.get(n, 0) for n, c in after.msgs.items() if c != before.msgs.get(n, 0)}
        say("  messages since the reading before the suspend: "
            + (", ".join(f"{n:02X}h: {c}" for n, c in sorted(new.items())) or "none"))  # fmt: skip
    run.expect("the handle closes", (await run.probe("C", 30)).ok)
    await run.not_loaded("after the close")
    say(f"  the daemon answers again: {await run.session(90)}")


async def step_none(run: Run) -> None:
    run.expect("V opens the driver", (await run.probe("V", 30)).ok)
    before = run.counters()
    sent = time.monotonic()
    result = await run.probe("Y", 60)
    say(f"  by the clock of the host the pulse call took at most {time.monotonic() - sent:.1f} s")
    say(f"  the keyboard controller: status {result.detail & 0xFF:02X}h, {result.detail >> 8} status reads before the command")
    run.expect(
        "the pulse without a line returns with error 31: the command was written, the processor runs",
        result.state == 2 and result.err == ERROR_GEN_FAILURE,
    )
    await asyncio.sleep(5)
    after = run.counters()
    say(f"  resets that the emulator counted (soft, hard): before {before}, 5 s after {after}")
    run.expect("the emulator counted no reset", after == before)
    run.expect("the driver responds after the pulse", await run.get("I") is not None)
    run.expect("the handle closes", (await run.probe("C", 30)).ok)
    await run.not_loaded("after the close")


async def reset(run: Run, stalled: bool) -> None:
    name = "resetstalled" if stalled else "reset"
    if not run.expect("V opens the driver", (await run.probe("V", 30)).ok):
        return
    await run.get("I")
    await asyncio.sleep(10)
    tick = await run.tick()
    if stalled:
        await run.exec(f"{run.path('HANG16.EXE')} 3")
        if not run.expect("a USER call of NETPROBE does not return: HANG16 holds Win16Mutex", await run.stalled(20)):
            return
        health = await run.client.health()
        say(f"  the daemon: tick {health['tick']}, ui_stall_ms {health['ui_stall_ms']}")
    before = run.counters()
    screen_before = run.screen()
    say(
        f"  before the pulse: tick {tick}, resets (soft, hard) {before}, screen: {screen_before}, "
        f"word at 0040:0072 {run.boot_word():04X}h"
    )
    if not run.expect(
        "the screen shows a picture before the pulse, neither black nor a text mode",
        not {"black", "text", "unknown"} & set(screen_before.split()),
    ):
        return
    run.machine(lambda a: a.screenshot(str(run.out / f"{name}.before.png")))
    await run.client.close()
    sent = time.monotonic()
    answer = run.np.ask("Z", 1.0)
    say(f"  Z sent; {f'NETPROBE answered {answer!r}' if answer else 'no answer from NETPROBE within 1 s'}")

    counted = None
    bios = None
    timeline = []
    while time.monotonic() - sent < 60:
        now = run.counters()
        screen = run.screen()
        at = time.monotonic() - sent
        timeline.append((round(at, 1), now, screen))
        if counted is None and now[0] > before[0]:
            counted = at
            say(f"  {at:5.1f} s after Z: resets {now}, screen: {screen}")
        if counted is not None and bios is None and (now[1] != before[1] or "text" in screen or "black" in screen):
            bios = at
            say(f"  {at:5.1f} s after Z: resets {now}, screen: {screen}")
        if counted is None and at > 30:
            break
        if bios is not None:
            break
        await asyncio.sleep(1.0)
    (run.out / f"{name}.timeline.json").write_text(json.dumps(timeline, indent=1))

    if counted is None:
        states = run.np.states(3.0)
        probe = states[PROBES["Z"]] if states else Result()
        end = run.counters()
        say(f"  no soft reset counted in 30 s; resets {end}; the Z probe: {probe}")
        run.expect("the emulator counts a reset of the processor within 30 s of the pulse", False)
        if end == before and probe.state == 2 and probe.err == ERROR_GEN_FAILURE:
            say("  RESULT no reset: the command was written, and the processor was not reset")
        else:
            say("  RESULT other: no soft reset was counted, and the pulse call did not return with error 31")
        return
    run.expect("the emulator counts a reset of the processor within 30 s of the pulse", True)
    after = run.counters()
    say(f"  resets since the pulse: soft +{after[0] - before[0]}, hard +{after[1] - before[1]}")

    answered = None
    while time.monotonic() - sent < run.args.restart_wait:
        if await run.session(1):
            try:
                tick_now = await run.tick()
            except (BridgeError, GuestError):
                tick_now = None
            if tick_now is not None and tick_now < tick:
                answered = time.monotonic() - sent
                say(f"  the daemon answers {answered:.0f} s after Z with tick {tick_now}")
                break
        at = time.monotonic() - sent
        if bios is None:
            now = run.counters()
            screen = run.screen()
            if now[1] != before[1] or "text" in screen or "black" in screen:
                bios = at
                say(f"  {at:5.1f} s after Z: resets {now}, screen: {screen}")
        await asyncio.sleep(3)
    end = run.counters()
    screen_end = run.screen()
    say(f"  at the end: resets (soft, hard) {end}, screen: {screen_end}")
    if answered is not None:
        run.expect("Windows starts again and its daemon answers", True)
        say("  RESULT restart completed: the processor was reset and Windows started again")
        return
    run.expect("Windows starts again and its daemon answers", False)
    got = run.save_machine(name)
    readings: list[dict[str, int]] = got["regs"]  # type: ignore[assignment]
    for regs in readings:
        say(f"  registers: {json.dumps(regs)}")
    in_firmware = all(not r["cr0"] & 1 and r["cs"] == 0xF000 for r in readings)
    if bios is None and in_firmware and screen_end == screen_before:
        say(
            "  RESULT hung restart: a soft reset was counted, no hard reset followed, the screen is "
            "described as before the pulse, and the processor is in real mode with CS F000h"
        )
    elif bios is None:
        say(
            "  RESULT other: a soft reset was counted, no hard reset followed, no text or black screen "
            "was seen, and the screen or the registers are not those of a hung restart"
        )
    else:
        say(
            f"  RESULT restart without a daemon: a reset was counted and the firmware started the "
            f"machine ({bios:.0f} s after Z), and no daemon answered in {run.args.restart_wait:.0f} s"
        )


async def step_reset(run: Run) -> None:
    await reset(run, False)


async def step_resetstalled(run: Run) -> None:
    await reset(run, True)


async def step_end(run: Run) -> None:
    say(f"  NETPROBE: {run.np.ask('x', 3.0)!r}")
    run.np.close()
    say(f"  NETPROBE gone: {await run.wait_gone('NETPROBE.EXE', 15)}")


STEPS = {
    "setup": step_setup,
    "load": step_load,
    "stall": step_stall,
    "kill": step_kill,
    "suspend": step_suspend,
    "none": step_none,
    "reset": step_reset,
    "resetstalled": step_resetstalled,
    "end": step_end,
}


async def press_keys(vm: str) -> None:
    """Presses Shift every 150 s, because Windows 95 suspends after some minutes without a key press."""
    while True:
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-I", str(ROOT / "tools" / "vmctl.py"), vm, "keys", "shift",
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )  # fmt: skip
        await process.wait()
        await asyncio.sleep(150)


async def main_async(args: argparse.Namespace) -> None:
    keys = asyncio.create_task(press_keys(args.vm)) if args.keys else None
    client = GuestClient(
        args.guest, args.port, args.secret.encode(),
        connect_timeout=3.0, backoff_initial=0.3, backoff_max=1.0,
    )  # fmt: skip
    run = Run(client, args)
    try:
        if not await run.session(args.wait):
            raise SystemExit(f"the daemon of {args.guest} does not answer")
        session = await client.connect()
        say(
            f"guest {args.guest} ({args.label}): Windows {session.os_major}."
            f"{session.os_minor} build {session.os_build}"
        )
        for name in args.steps:
            say(f"##### {name}")
            await STEPS[name](run)
    finally:
        if keys:
            keys.cancel()
        run.np.close()
        await client.close()
        say(f"readings as expected: {run.held}; not as expected: {run.missed}")


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("steps", nargs="+", choices=sorted(STEPS), metavar="STEP")
    parser.add_argument("--guest", required=True, metavar="HOST", help="address of the daemon")
    parser.add_argument("--vm", required=True, help="name of the VM of start-auto.sh")
    parser.add_argument("--label", required=True, help="directory name under records/vxdprobe")
    parser.add_argument("--port", type=int, default=proto.TCP_PORT)
    parser.add_argument("--probe-port", type=int, default=9801, help="port of NETPROBE")
    parser.add_argument("--secret", default="test-secret", help="shared secret of the daemon")
    parser.add_argument("--dir", default="C:\\MCP9X", help="directory of the fixtures on the guest")
    parser.add_argument("--short", action="store_true", help="the step load opens the driver by its short path (l), not by V")
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument(
        "--vxd", metavar="FILE", help="driver file that setup copies as MCPPROBE.VXD (default: build/fixtures)"
    )
    parser.add_argument(
        "--wait", type=float, default=0, metavar="SECONDS",
        help="keep trying this long until the daemon answers (after a start of the guest)",
    )  # fmt: skip
    parser.add_argument("--suspend-wait", type=float, default=900, metavar="SECONDS")
    parser.add_argument("--restart-wait", type=float, default=600, metavar="SECONDS")
    parser.add_argument(
        "--keys", action="store_true",
        help="press Shift on the VM every 150 s (for Windows 95 guests)",
    )  # fmt: skip
    logging.getLogger("mcp9x_bridge").setLevel(logging.ERROR)
    asyncio.run(main_async(parser.parse_args()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
