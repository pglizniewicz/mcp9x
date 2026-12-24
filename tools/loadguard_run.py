#!/usr/bin/env python3
"""Checks that the daemon answers at the next start after a driver has
stopped Windows during its load or its unload (PLAN.md 4.2.1).

    ~/sw/86box/tools/vmnet.sh exec uv run --project bridge python \\
        tools/loadguard_run.py --guest ADDRESS --vm VM build/fixtures/hang/MCP9X.VXD

The guest runs a debug build of the daemon that RunServices starts. The
caller saves the VM before and restores it afterwards (vmbackup.sh). This
is necessary: the test guests start without ScanDisk, and after the resets
of a run one cluster can be allocated to two files.

The waits for an answer and the times of the starts are emulated time, which
the emulator reports: on a busy host the emulator is slower, and a start
then takes longer on the clock of the host. The tool prints both times. The
fixed pauses, for example the 10 s in step 1, are time of the host.

Steps:

1. The bad driver is written as MCP9X.VXD, and MCP9X.INI gets Driver=1. The
   tool waits 10 s, so that Windows has written both files to the disk.
2. The worker is ended (DBG_EXIT). The next worker loads the bad driver,
   and no daemon answers for 30 s.
3. The VM is power cycled. The daemon answers, has no driver and reports
   HEALTH_DRIVER_SKIPPED; MCP9XVXD.TRY, MCP9X.VXD and Driver=1 are there.
4. The tool expects the same after a second power cycle.
5. The driver of the build replaces the bad one, MCP9XVXD.TRY is deleted
   and the worker is ended: the daemon loads the driver. When the file
   differs from what the tool wrote, for example because one of its
   clusters is allocated to two files, the daemon must not load it.

Without a driver on the command line the tool uses the driver of the build
and checks whether a load that ended prevents the next one: the worker is
ended, and the VM is power cycled as soon as the next worker answers with
the driver loaded. After the start the daemon must have loaded
the driver, without HEALTH_DRIVER_SKIPPED. This is done three times.

With --control the daemon is a control build whose guard lacks a part. The
expected result is then that no daemon answers in step 3, or, in the trial
without a bad driver, that the daemon reports HEALTH_DRIVER_SKIPPED. The run
ends there.

The exit status is 0 when every reading was as expected, and 1 otherwise.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import re
import subprocess
import sys
import time
from pathlib import Path

from deploy import read_file, write_file
from mcp9x_bridge import fsmsg, proto
from mcp9x_bridge.client import GuestClient
from mcp9x_bridge.errors import BridgeError, GuestError

ROOT = Path(__file__).resolve().parents[1]
CODEC = "cp1252"
MARKER = "MCP9XVXD.TRY"
STARTED = time.monotonic()


def say(text: str) -> None:
    print(f"{time.monotonic() - STARTED:7.1f} s  {text}", flush=True)


class Check:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.failed = 0
        self.client = GuestClient(
            args.guest,
            proto.TCP_PORT,
            args.secret.encode(),
            connect_timeout=2.0,
            backoff_initial=0.3,
            backoff_max=1.0,
        )

    def expect(self, what: str, good: bool) -> None:
        self.failed += not good
        say(f"  {'as expected' if good else 'NOT AS EXPECTED'}: {what}")

    def machine(self, *command: str) -> str:
        return subprocess.run(
            [
                sys.executable,
                "-I",
                str(ROOT / "tools" / "vmctl.py"),
                self.args.vm,
                *command,
            ],
            check=True,
            stdout=subprocess.PIPE,
            text=True,
        ).stdout

    def emulated(self) -> float:
        """The emulated time since the start of the VM, in seconds."""
        return float(json.loads(self.machine("status"))["ms"]) / 1000

    def picture(self, name: str) -> None:
        if self.args.out:
            path = Path(self.args.out) / f"{name}.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            self.machine("shot", str(path.resolve()))

    def path(self, name: str) -> str:
        return f"{self.args.dir}\\{name}"

    async def file(self, name: str) -> bytes | None:
        try:
            return await read_file(self.client, self.path(name))
        except GuestError:
            return None

    async def answers(
        self, seconds: float, ticks: int = 1 << 32, poll: float = 1.0
    ) -> float | None:
        """Waits for a session with a daemon whose Windows has run for less
        than `ticks` milliseconds. Returns the emulated time it took, or None."""
        began, host = self.emulated(), time.monotonic()
        while self.emulated() - began < seconds:
            try:
                await asyncio.wait_for(self.client.connect(force=True), 5.0)
                health = await asyncio.wait_for(self.client.health(), 5.0)
                if int(str(health["tick"])) < ticks:
                    took = self.emulated() - began
                    say(
                        f"  {took:.1f} s emulated, {time.monotonic() - host:.1f} s host"
                    )
                    return took
                await asyncio.sleep(poll)
            except (BridgeError, TimeoutError):
                await asyncio.sleep(poll)
        say(f"  {seconds:g} s emulated, {time.monotonic() - host:.1f} s host")
        return None

    async def end_worker(self) -> None:
        await self.client.request(proto.DBG_EXIT, (42).to_bytes(4, "little"))
        while self.client.connected:
            await asyncio.sleep(0.1)

    async def log_lines(self) -> None:
        """Prints what the last worker wrote to the log about the driver."""
        log = (await self.file("MCP9X.LOG") or b"").decode(CODEC, "replace")
        for line in log[log.rindex("worker: start") :].splitlines():
            if "driver:" in line:
                say(f"  MCP9X.LOG: {line}")

    async def report(self, bad: bytes) -> None:
        """Checks the readings after a start of Windows with the bad driver."""
        assert self.client.session is not None
        flags = (await self.client.health())["flag_names"]
        marker = await self.file(MARKER)
        ini = await self.file("MCP9X.INI") or b""
        await self.log_lines()
        caps = self.client.session.caps & (proto.CAP_VXD_DYNAMIC | proto.CAP_VXD_STATIC)
        self.expect("the daemon has no driver", not caps)
        self.expect(
            f"SYS_HEALTH has the flags {flags}", "HEALTH_DRIVER_SKIPPED" in str(flags)
        )
        self.expect(f"{MARKER} is there: {marker!r}", marker is not None)
        self.expect("MCP9X.VXD is the bad driver", await self.file("MCP9X.VXD") == bad)
        self.expect(
            "MCP9X.INI has Driver=1", re.search(rb"(?m)^Driver=1", ini) is not None
        )

    async def prepare(self, driver: bytes) -> None:
        """Writes this driver and Driver=1, and waits for the disk."""
        if await self.answers(60) is None:
            raise SystemExit("no daemon answers")
        assert self.client.session is not None
        if not self.client.session.caps & proto.CAP_DEBUG:
            raise SystemExit("the daemon is not a debug build")
        ini = await self.file("MCP9X.INI") or b""
        ini = re.sub(rb"(?m)^Driver=.*\r?\n", b"", ini)
        ini = re.sub(rb"(?m)^(\[mcp9x\]\r?\n)", rb"\1Driver=1\r\n", ini, count=1)
        await write_file(self.client, self.path("MCP9X.INI"), ini)
        await write_file(self.client, self.path("MCP9X.VXD"), driver)
        self.expect(f"no {MARKER} before the load", await self.file(MARKER) is None)
        await asyncio.sleep(10)

    async def run(self) -> None:
        bad = Path(self.args.driver).read_bytes()
        say(f"step 1: {self.args.driver}, {len(bad)} bytes")
        await self.prepare(bad)

        before = int(str((await self.client.health())["tick"]))
        say("step 2: the worker ends, and the next one loads the bad driver")
        await self.end_worker()
        took = await self.answers(30)
        self.expect("no daemon answers for 30 s", took is None)
        self.picture("loaded")

        for number, step in enumerate((3, 4), 1):
            say(f"step {step}: power cycle {number}")
            self.machine("reset", "hard")
            # The daemon from before the reset can still answer once.
            took = await self.answers(self.args.wait, before)
            self.picture(f"start{number}")
            if self.args.control:
                self.expect(f"no daemon answers for {self.args.wait:g} s", took is None)
                return
            if took is None:
                self.expect(f"a daemon answers within {self.args.wait:g} s", False)
                return
            self.expect(f"the daemon answers after {took:.0f} s", True)
            await self.report(bad)
            await asyncio.sleep(30)  # so that the tick after the reset is lower
            before = int(str((await self.client.health())["tick"]))

        say("step 5: the driver of the build, and no marker")
        good = (ROOT / "build" / "MCP9X.VXD").read_bytes()
        await write_file(self.client, self.path("MCP9X.VXD"), good)
        payload = fsmsg.pack_path(self.path(MARKER), CODEC)
        await self.client.request(proto.FS_DELETE, payload)
        await self.end_worker()
        self.expect("the next worker answers", await self.answers(60) is not None)
        await asyncio.sleep(1)  # the io worker writes the lines to the file
        await self.log_lines()
        assert self.client.session is not None
        loaded = bool(self.client.session.caps & proto.CAP_VXD_DYNAMIC)
        if await self.file("MCP9X.VXD") == good:
            self.expect("the daemon has loaded the driver", loaded)
        else:
            say("  MCP9X.VXD differs from what the tool wrote: the disk may be damaged")
            self.expect("the daemon has not loaded the damaged driver", not loaded)
        flags = str((await self.client.health())["flag_names"])
        self.expect(
            f"SYS_HEALTH has the flags {flags}",
            ("HEALTH_DRIVER" not in flags)
            if loaded
            else ("HEALTH_DRIVER_DAMAGED" in flags),
        )
        self.expect(f"no {MARKER}", await self.file(MARKER) is None)

    async def run_good(self) -> None:
        """Runs the trial without a bad driver: power cycles right after a load."""
        good = (ROOT / "build" / "MCP9X.VXD").read_bytes()
        say(f"the driver of the build, {len(good)} bytes")
        await self.prepare(good)
        for number in range(1, 2 if self.args.control else 4):
            say(f"power cycle {number}, right after the next worker has answered")
            before = int(str((await self.client.health())["tick"]))
            await self.end_worker()
            # Windows writes a deletion to the disk by itself after a while, so
            # the power cycle must come as soon as possible.
            took = await self.answers(60, poll=0.05)
            self.expect("the next worker answers", took is not None)
            assert self.client.session is not None
            loaded = bool(self.client.session.caps & proto.CAP_VXD_DYNAMIC)
            self.machine("reset", "hard")
            # Without a load there is no marker, and the cycle tests nothing.
            self.expect("the driver was loaded before the power cycle", loaded)
            took = await self.answers(self.args.wait, before)
            if took is None:
                self.expect(f"a daemon answers within {self.args.wait:g} s", False)
                return
            self.expect(f"the daemon answers after {took:.0f} s", True)
            await asyncio.sleep(1)  # the io worker writes the lines to the file
            await self.log_lines()
            flags = str((await self.client.health())["flag_names"])
            skipped = "HEALTH_DRIVER_SKIPPED" in flags
            self.expect(
                f"SYS_HEALTH has the flags {flags}", skipped == self.args.control
            )
            if self.args.control:
                say(f"  {MARKER}: {await self.file(MARKER)!r}")
                return
            if await self.file("MCP9X.VXD") != good:
                self.expect("MCP9X.VXD is damaged: the trial ends", False)
                return
            loaded = bool(self.client.session.caps & proto.CAP_VXD_DYNAMIC)
            self.expect("the daemon has loaded the driver", loaded)
            await asyncio.sleep(30)  # so that the tick after the reset is lower


async def main_async(args: argparse.Namespace) -> int:
    check = Check(args)
    try:
        await (check.run() if args.driver else check.run_good())
    finally:
        await check.client.close()
    say(f"{check.failed} readings not as expected")
    return 1 if check.failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("driver", nargs="?", help="the driver that stops Windows")
    parser.add_argument("--guest", required=True, metavar="ADDRESS")
    parser.add_argument("--vm", required=True, help="name of the VM")
    parser.add_argument("--secret", default="test-secret")
    parser.add_argument(
        "--dir", default="C:\\MCP9X", help="directory of the daemon on the guest"
    )
    parser.add_argument("--wait", type=float, default=180, metavar="SECONDS")
    parser.add_argument(
        "--out", metavar="DIRECTORY", help="directory for the screenshots"
    )
    parser.add_argument(
        "--control", action="store_true", help="the guard of the daemon lacks a part"
    )
    logging.getLogger("mcp9x_bridge").setLevel(logging.ERROR)
    return asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
