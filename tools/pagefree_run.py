#!/usr/bin/env python3
"""Shows whether a call of _PageFree fails when the driver is unloaded.

    ~/sw/86box/tools/vmnet.sh exec uv run --project bridge python \\
        tools/pagefree_run.py --guest ADDRESS --cycles COUNT --frees CALLS
    python3 tools/pagefree_run.py --compare OUTPUT

MCP9X.VXD ignores what the service _PageFree of the virtual machine
manager returns, and after the unload the driver cannot be asked for the
result. This tool runs FREERUN.EXE (src/fixtures/freerun.c) on the guest,
which loads the device FREEHOOK.VXD (src/fixtures/freehook.h) and then
loads and unloads MCP9X.VXD COUNT times. While FREEHOOK.VXD is loaded,
Windows calls its hook procedure in place of the handler of the service;
the procedure calls that handler and stores the return address, the handle
and the result of the first 32 calls that an unload makes.

The daemon must run with Driver=0, and MCP9X.VXD must be in C:\\MCP9X: the
tool reads the file from there and writes the fixtures there
(FREEHOOK.VXD, FREERUN.EXE and, without --no-window, MCPPROBE.VXD). It
stops when the file is not the one given with --driver (build/MCP9X.VXD
of the tree when not given), because it takes these things from the file:
the place of the device descriptor block, the places of the calls of
_PageFree (the bytes CD 20 55 00 01 00; FREERUN.EXE takes 16 places at
most) and, without --no-window, the place in the code that holds the
address of the window variable. A call of an unload is "of the driver"
when FREEHOOK.VXD stored it and its return address is the device
descriptor block of the loaded driver, which FREEHOOK.VXD gets from the
service Get_DDB, plus the distance of one of the places of the calls from
the block. Every other call between
the start and the end of an unload is counted as a call of other code,
and the output shows it for the cycles that it prints; its result does
not change the class of the cycle.

--frees is the number of calls of _PageFree that one unload of the driver
makes: 3 for the driver of the product (mem_exit() frees the window and a
buffer, and disk_exit() frees a buffer), 0 for a driver without memory of
its own.

The window: the driver keeps the address of its window reservation in a
static variable, and that address is the handle that mem_exit() passes to
_PageFree. Unless --no-window is given, the tool finds the instruction of
the driver file that holds the address of the variable, as
tools/memleak_run.py does (--driver and its map file --map, which is the
file MCP9XVXD.map beside the driver file when not given), and FREERUN.EXE
loads MCPPROBE.VXD too and reads the variable in each cycle, before the
unload (MCPPROBE_FIND). A stored call of the driver is "for the window"
when its handle is that address. The counts for the window cover only the
cycles in which the address was read. The line "ADDRESS OF THE WINDOW in
cycle 1" has the address of the window in the first cycle, or "not read"
and the cause, by the checks of tools/memleak_run.py. A driver without
mem_init() (--frees 0) needs --no-window.

A cycle is "failed" when a stored call of the driver returned 0, or when
the address of the window was read and the number of stored calls of the
driver for the window is not 1. It is "clean" when it is not failed, the
four results of CreateFileA are those of VXDLOAD.EXE (2, 0, 0, 2), both
calls of FREEHOOK.VXD succeeded, the block was found, FREEHOOK.VXD stored
every call of the unload (it stores 32), the driver made --frees calls and,
without --no-window, the address of the window was read. It is "other" in
every other case.

The last line of the output is the verdict. After the time of the line,
which --compare does not print, it has "VERDICT: " and one of three
states, and it names the build of the daemon and the driver file:

  NOT met     one cycle or more is failed.
  not judged  no cycle is failed, and: FREEHOOK.VXD was not loaded, or was
              not unloaded at the end; or FREERUN.EXE wrote no line with
              the counts; or the state of the hook is not 1 (Windows did
              not store the handler that was there before the hook
              through the header of the hook procedure, or the first
              cycle got no state); or a cycle is "other"; or FREERUN.EXE
              made another number of cycles or expected another number of
              calls than the run asked for; or --frees is 0, because such
              a run cannot show whether a free fails (it shows only the
              calls of other code); or, without --no-window, the address
              of the window in cycle 1 was not read, or FREERUN.EXE wrote
              no counts for the window, or they do not show exactly one
              call for the window in each of the COUNT cycles.
  met         COUNT of COUNT cycles are clean and --frees is 1 or more.
              Without --no-window each of the COUNT cycles then had
              exactly one call of the driver for the window, and it did
              not return 0.

A run that did not reach its end has the verdict "not judged" too, with
"the run did not reach its end" as its reason.

The lines "run" and "RESULT" name the build of the daemon that runs on
the guest and the start of the SHA-256 of its file and of the driver
file. --daemon-file FILE and --daemon-build NAME give the file that the
guest should run and the name of its build; without them the tool
compares with build/MCP9X.EXE ("release") and build/debug/MCP9X.EXE
("debug") of the tree.

--compare judges the output of one run again, without a guest. It takes
the request (COUNT and CALLS), the build of the daemon and the driver
from the line "run" of the output. An output without a line "run", or
with more than one, is "not judged" unless a cycle of its last run is
failed. Whether the run reads the address of the window is taken from
the line "the run reads the address of the window in each cycle": an
output without that line is judged as a run with --no-window.
An output whose verdict line has "the run did not reach its end" gets
that verdict and that reason again.

Exit status: 0 for "met"; 1 for "NOT met"; 2 for wrong arguments; 3 for
"not judged"; 4 when the run did not reach its end.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import logging
import re
import struct
import sys
import time
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    from deploy import read_file, write_file
    from mcp9x_bridge import procmsg, proto
    from mcp9x_bridge.client import GuestClient
    from mcp9x_bridge.errors import BridgeError, GuestError
except ImportError:  # --compare reads a file and needs none of them
    GuestClient = None

ROOT = Path(__file__).resolve().parents[1]
CODEC = "cp1252"
SHARING_VIOLATION = 32
DIR = "C:\\MCP9X\\"
OUT = DIR + "FREERUN.TXT"
DEVICE = "MCP9X"
PAGE = 4096
FREE = bytes.fromhex("cd2055000100")  # the service _PageFree of the VMM
HEADER = bytes.fromhex("eb06ff25")  # before a hook procedure: two jumps
STORED = 32  # FREEHOOK_ENTRIES of src/fixtures/freehook.h
SITES = 16  # SITES of src/fixtures/freerun.c
BY_WINDOWS = 1  # FREEHOOK_BY_WINDOWS
BY_DEVICE = 2  # FREEHOOK_BY_DEVICE
STARTED = time.monotonic()

SUMMARY = re.compile(
    r"(\S+): (\d+) cycles, (\d+) clean, (\d+) failed, (\d+) other; "
    r"(\d+) calls of the driver expected in each unload, hook state (\d+); "
    r"(\d+) calls of _PageFree of the driver, (\d+) returned 0; "
    r"(\d+) calls of other code in the unloads, (\d+) returned 0; (\d+) ms",
    re.ASCII,
)
RUN = re.compile(
    r"run: (\d+) cycles, (\d+) calls of the driver expected in each unload, "
    r"daemon (\S+) \(([^)]*)\), driver ([0-9a-f]{16})",
    re.ASCII,
)
ASKED = "the run reads the address of the window in each cycle"
WINDOW_COUNTS = re.compile(
    r"window: cycles with the address of the window read: (\d+), of these with "
    r"exactly one call of the driver for the window: (\d+); calls of the driver "
    r"for the window in these cycles: (\d+), returned 0: (\d+)$",
    re.ASCII,
)
FIRST_LABEL = "ADDRESS OF THE WINDOW in cycle 1"
WINDOW_FIRST = re.compile(
    FIRST_LABEL + r": (?:([0-9A-F]{8})|not read: (.*))$", re.ASCII
)
# A line of the fixture as this tool prints it, after the time.
PRINTED = re.compile(r"\s*\d+\.\d s  (.*)$", re.ASCII)
FIND_ERROR = re.compile(r"window of cycle 1: error (\d+) of MCPPROBE_FIND; ", re.ASCII)
UNFINISHED = re.compile(
    r"VERDICT: not judged: (the run did not reach its end.*); daemon: (.*); driver: (.*)$",
    re.ASCII,
)

MET, UNMET, UNJUDGED = "met", "NOT met", "not judged"


def say(text: str) -> None:
    print(f"{time.monotonic() - STARTED:8.1f} s  {text}", flush=True)


class Stop(Exception):
    """The run cannot go on."""


@dataclass
class Run:
    """The data read from the output of a run."""

    runs: int = 0  # the lines "run" of the output
    asked: int = 0
    frees: int = 0
    daemon: str = ""
    build: str = ""
    driver: str = ""
    summary: re.Match[str] | None = None
    loaded: bool = False
    unloaded: bool = False
    hook: str = ""  # the last line of FREERUN.EXE about FREEHOOK.VXD
    failed: str = ""  # the line of the first failed cycle
    other: str = ""  # the line of the first other cycle
    unfinished: str = ""  # the reason of a verdict "the run did not reach its end"
    window: bool = False  # the run read the address of the window in each cycle
    counts: re.Match[str] | None = None  # the line of FREERUN.EXE for the window
    first: str = ""  # the window of cycle 1: its address, or "not read: ..."
    cycle: str = ""  # the line "window of cycle 1" of FREERUN.EXE
    sites: str = ""  # the line "places" of FREERUN.EXE: the counts of each site


def parse(text: str) -> Run:
    run = Run()
    for line in text.splitlines():
        found = RUN.search(line)
        if found:
            run.runs += 1
            run.asked, run.frees = int(found[1]), int(found[2])
            run.daemon, run.build, run.driver = found[3], found[4], found[5]
            continue
        found = UNFINISHED.search(line)
        if found:
            run.unfinished = found[1]
            if found[2] != "build not known":
                run.build = run.build or found[2]
            if found[3].strip() != "not known":
                run.driver = run.driver or found[3].strip()
            continue
        if any(mark in line for mark in ("RESULT ", "VERDICT: ")):
            continue  # lines of this tool, which quote lines of the fixture
        if ASKED in line:
            run.window = True
            continue
        printed = PRINTED.match(line)
        body = (printed[1] if printed else line).strip()
        found = WINDOW_FIRST.match(body)
        if found:
            run.first = found[1] or f"not read: {found[2]}"
            continue
        found = WINDOW_COUNTS.match(body)
        if found:
            run.counts = found
            continue
        if body.startswith("window of "):
            # The line after the line of a cycle: what MCPPROBE_FIND returned.
            if body.startswith("window of cycle 1:"):
                run.cycle = body
            for label in ("failed", "other"):
                if body.startswith(f"window of first {label} cycle "):
                    setattr(run, label, f"{getattr(run, label)}; {body}")
            continue
        if body.startswith("places:"):
            run.sites = body
            continue
        found = SUMMARY.search(line)
        if found:
            run.summary = found
        at = line.find("hook: ")
        if at >= 0:
            run.hook = line[at:].strip()
            run.loaded = run.loaded or run.hook == "hook: loaded"
            run.unloaded = run.hook == "hook: unloaded"
        for label in ("failed", "other"):
            at = line.find(f"first {label} cycle ")
            if at >= 0:
                setattr(run, label, line[at:].strip())
    return run


def places(driver: Path) -> list[int]:
    """The return addresses of the calls of _PageFree in the driver file,
    each as its distance from the device descriptor block."""
    try:
        data = driver.read_bytes()
    except OSError as error:
        raise Stop(str(error)) from error
    le = int.from_bytes(data[0x3C:0x40], "little")
    if data[le : le + 2] != b"LE":
        raise Stop(f"{driver.name} is not an LE file")
    count = int.from_bytes(data[le + 0x44 : le + 0x48], "little")
    table = le + int.from_bytes(data[le + 0x40 : le + 0x44], "little")
    start = int.from_bytes(data[le + 0x80 : le + 0x84], "little")
    found: list[int] = []
    for number in range(count):
        try:
            size, _, _, first, _ = struct.unpack_from("<5I", data, table + 24 * number)
        except struct.error as error:
            raise Stop(f"{driver.name} is not a whole LE file: {error}") from error
        code = data[start + (first - 1) * PAGE :][:size]
        blocks = [
            at
            for at in range(max(0, len(code) - 0x50 + 1))
            if code[at + 4 : at + 6] == b"\x00\x04"
            and code[at + 12 : at + 20] == DEVICE.ljust(8).encode()
        ]
        calls = [match.start() for match in re.finditer(re.escape(FREE), code)]
        if number == 0:
            if len(blocks) != 1:
                raise Stop(
                    f"{driver.name} has {len(blocks)} device descriptor blocks of "
                    f"{DEVICE} in its first object"
                )
            found = [at + len(FREE) - blocks[0] for at in calls]
        elif calls:
            raise Stop(f"{driver.name} calls _PageFree in object {number + 1}")
    if len(found) > SITES:
        raise Stop(
            f"{driver.name} calls _PageFree in {len(found)} places; FREERUN.EXE "
            f"takes {SITES}"
        )
    return found


def window_place(driver: Path, listing: Path | None) -> tuple[Any, Any]:
    """The module tools/memleak_run.py and the place in the driver file that
    holds the address of the variable with the window. Without a listing the
    map file is MCP9XVXD.map beside the driver file."""
    # tools/ is the directory of this file, so the import finds the other tool.
    import memleak_run

    listing = listing or driver.with_name("MCP9XVXD.map")
    try:
        return memleak_run, memleak_run.window_place(driver, listing)
    except memleak_run.Stop as error:
        raise Stop(
            f"the place in the driver file that holds the address of the window "
            f"variable was not found with the map file {listing}: {error}"
        ) from error


def first_window(memleak: Any, line: str, place: Any) -> str:
    """The address of the window from the line "window of cycle 1" of
    FREERUN.EXE, or "not read" and the cause."""
    failed = FIND_ERROR.match(line)
    if failed and int(failed[1]):
        return f"not read: MCPPROBE_FIND returned the error {failed[1]}"
    if memleak.FOUND.search(line) is None:
        return f"not read: FREERUN.EXE wrote {line.strip()!r}"
    return str(memleak.window_text(line, place))


def result_line(run: Run) -> str:
    if run.summary is None:
        text = (
            f"FREERUN.EXE wrote no line with the counts; "
            f"{run.hook or 'it wrote no line about FREEHOOK.VXD'}"
        )
    else:
        s = run.summary
        text = (
            f"{s[2]} cycles, {s[3]} clean, {s[4]} failed, {s[5]} other; {s[8]} calls "
            f"of _PageFree of the driver, {s[9]} returned 0; {s[10]} calls of other "
            f"code in the unloads, {s[11]} returned 0"
        )
        if run.window and run.counts is not None:
            w = run.counts
            text += (
                f"; window: cycles with the address of the window read: {w[1]}, of "
                f"these with exactly one call of the driver for the window: {w[2]}; "
                f"calls of the driver for the window in these cycles: {w[3]}, "
                f"returned 0: {w[4]}"
            )
    return (
        f"RESULT cycles: {text}; daemon: {run.build or 'build not known'}; "
        f"driver: {run.driver or 'not known'}"
    )


def judge(run: Run) -> tuple[str, str]:
    s = run.summary
    if s is not None and int(s[4]) and run.window:
        return UNMET, (
            f"failed cycles: {s[4]} of {s[2]}; in a failed cycle a call of _PageFree "
            f"of the driver returned 0, or the number of stored calls of the driver "
            f"with the address of the window as the handle was not 1"
            + (f"; {run.failed}" if run.failed else "")
        )
    if s is not None and int(s[4]):
        return UNMET, (
            f"{s[4]} of {s[2]} cycles have a call of _PageFree of the driver that "
            f"returned 0" + (f"; {run.failed}" if run.failed else "")
        )
    if run.runs != 1:
        return UNJUDGED, (
            f'the output has {run.runs} lines "run", so it is not the output of one '
            f"run with its request"
        )
    if not run.hook:
        return UNJUDGED, "the output has no line of FREERUN.EXE about FREEHOOK.VXD"
    if not run.loaded:
        return UNJUDGED, f"FREEHOOK.VXD was not loaded ({run.hook})"
    if s is None:
        return UNJUDGED, "FREERUN.EXE wrote no line with the counts"
    if not run.unloaded:
        return UNJUDGED, f"FREEHOOK.VXD was not unloaded at the end ({run.hook})"
    if int(s[7]) == BY_DEVICE:
        return UNJUDGED, (
            f"Windows did not store the handler that was there before the hook "
            f"through the header of the hook procedure (hook state {s[7]})"
        )
    if int(s[7]) != BY_WINDOWS:
        return UNJUDGED, (
            f"FREEHOOK_READ of the first cycle returned no state of the hook (hook "
            f"state {s[7]})"
        )
    cycles, clean, other, expected = int(s[2]), int(s[3]), int(s[5]), int(s[6])
    if cycles != run.asked or expected != run.frees:
        return UNJUDGED, (
            f"FREERUN.EXE reports {cycles} cycles and {expected} expected calls of "
            f"the driver in each unload; the run asked for {run.asked} cycles and "
            f"{run.frees} calls"
        )
    if other or clean != cycles or cycles == 0:
        return UNJUDGED, (
            f"{other} of {cycles} cycles are neither clean nor failed"
            + (f"; {run.other}" if run.other else "")
        )
    if expected == 0:
        return UNJUDGED, (
            f"{clean} of {cycles} cycles had no call of _PageFree of the driver: its "
            f"unload frees nothing (--frees 0), so the run shows only the calls of "
            f"other code"
        )
    if run.window:
        w = run.counts
        if not run.first or run.first.startswith("not read"):
            return UNJUDGED, (
                "the address of the window in cycle 1 was "
                + (run.first or "not read: the output has no line for it")
            )
        if w is None:
            return UNJUDGED, "FREERUN.EXE wrote no line with the counts for the window"
        if int(w[1]) != cycles:
            return UNJUDGED, (
                f"cycles with the address of the window read: {w[1]} of {cycles}"
            )
        if int(w[2]) != cycles or int(w[3]) != cycles or int(w[4]):
            return UNJUDGED, (
                f"the counts for the window do not agree with the number of clean "
                f"cycles, {cycles}: cycles with exactly one call of the driver for "
                f"the window: {w[2]}; calls of the driver for the window: {w[3]}, "
                f"returned 0: {w[4]}"
            )
        return MET, (
            f"{clean} of {cycles} cycles had no failed _PageFree of the driver: each "
            f"had {expected} calls of the driver, and none returned 0; in each cycle "
            f"exactly one of these calls had the address of the window as its handle"
        )
    return MET, (
        f"{clean} of {cycles} cycles had no failed _PageFree of the driver: each had "
        f"{expected} calls of the driver, and none returned 0"
    )


def verdict(state: str, text: str, run: Run) -> str:
    return (
        f"VERDICT: {state}: {text}; daemon: {run.build or 'build not known'}; "
        f"driver: {run.driver or 'not known'}"
    )


def report(run: Run, out=print) -> int:
    if run.unfinished:
        out(verdict(UNJUDGED, run.unfinished, run))
        return 4
    out(result_line(run))
    state, text = judge(run)
    out(verdict(state, text, run))
    return {MET: 0, UNMET: 1, UNJUDGED: 3}[state]


async def program(client, command: str, file: str, seconds: float) -> list[str]:
    """Starts a fixture that writes lines to a file and "done" at the end,
    and returns the lines."""
    # FREERUN.EXE writes "done" before it closes the file, so a FREERUN.EXE
    # that was started before can still have the file open.
    for attempt in range(20):
        try:
            await write_file(client, file, b"")
            break
        except GuestError as error:
            if error.code != SHARING_VIOLATION or attempt == 19:
                raise
            await asyncio.sleep(0.1)
    payload = procmsg.pack_proc_exec(0, 0, 1, DIR + command, "", CODEC)
    await client.request(proto.PROC_EXEC, payload)
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        await asyncio.sleep(1)
        try:
            lines = (await read_file(client, file)).decode(CODEC).splitlines()
        except GuestError:
            continue
        if lines and lines[-1] == "done":
            return lines[:-1]
    raise Stop("FREERUN.EXE did not end in time")


async def build_of(client, path: str, args: argparse.Namespace) -> str:
    """Which build the file of the running daemon is."""
    try:
        data = await read_file(client, path)
    except GuestError as error:
        return f"file not read: {error}"
    start = hashlib.sha256(data).hexdigest()[:16]
    if args.daemon_file:
        files = [(args.daemon_build or "given", Path(args.daemon_file))]
    else:
        files = [
            ("release", ROOT / "build/MCP9X.EXE"),
            ("debug", ROOT / "build/debug/MCP9X.EXE"),
        ]
    for name, file in files:
        try:
            if file.read_bytes() == data:
                return f"{name} build {start}"
        except OSError:
            pass
    return f"other build {start}"


async def run_trial(args: argparse.Namespace, run: Run) -> int:
    """Makes the cycles on the guest. It stores the build of the daemon and
    the driver file in run as soon as it has read them."""
    driver = Path(args.driver)
    sites = places(driver)
    memleak = place = None
    if not args.no_window:
        memleak, place = window_place(driver, Path(args.map) if args.map else None)
    hook = (ROOT / "build/fixtures/FREEHOOK.VXD").read_bytes()
    if hook.count(HEADER) != 1:
        raise Stop(
            "build/fixtures/FREEHOOK.VXD does not have exactly one header of a hook "
            "procedure"
        )
    client = GuestClient(
        args.guest, proto.TCP_PORT, args.secret.encode(), connect_timeout=5.0
    )
    try:
        session = await client.connect()
        if session.caps & proto.CAP_VXD_DYNAMIC:
            raise Stop("the daemon has loaded the driver; it must run with Driver=0")
        path = str((await client.sysinfo())["exe_path"])
        build = run.build = await build_of(client, path, args)
        there = await read_file(client, DIR + f"{DEVICE}.VXD")
        run.driver = hashlib.sha256(there).hexdigest()[:16]
        say(
            f"run: {args.cycles} cycles, {args.frees} calls of the driver expected in "
            f"each unload, daemon {path.rsplit(chr(92), 1)[-1]} ({build}), driver "
            f"{run.driver}"
        )
        if there != driver.read_bytes():
            raise Stop(f"the driver file of the guest is not {driver}")
        say(
            f"the driver file calls _PageFree in {len(sites)} place(s); a call made "
            f"during an unload is of the driver when its return address is the device "
            f"descriptor block of the loaded driver plus one of: "
            + (", ".join(f"{site:+d}" for site in sites) or "(none)")
        )
        names = ["FREEHOOK.VXD", "FREERUN.EXE"]
        if place is not None:
            names.append("MCPPROBE.VXD")
            say(
                f"{ASKED}: the code of the driver file holds, at the offset "
                f"{place.offset:+d} from the device descriptor block, the address of a "
                f"variable; the variable holds the address of the window, and "
                f"MCPPROBE.VXD reads it before each unload"
            )
        for name in names:
            data = (ROOT / "build/fixtures" / name).read_bytes()
            await write_file(client, DIR + name, data)
        command = f"FREERUN.EXE {OUT} {DEVICE} {args.cycles} {args.frees} " + (
            ",".join(str(site) for site in sites) or "-"
        )
        if place is not None:
            command += f" {place.offset}:{place.code.hex()}:{place.mask.hex()}"
        lines = await program(client, command, OUT, 120 + args.cycles * 0.2)
        first = ""
        for line in lines:
            say(line)
            if place is not None and line.startswith("window of cycle 1:"):
                first = first_window(memleak, line, place)
                say(f"{FIRST_LABEL}: {first}")
        # A check that the daemon still answers after the cycles.
        await client.ping(b"end")
        text = "\n".join(lines)
    finally:
        await client.close()
    done = parse(text)
    done.runs, done.asked, done.frees = 1, args.cycles, args.frees
    done.build, done.driver = run.build, run.driver
    done.window, done.first = place is not None, first
    return report(done, say)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("--guest", metavar="ADDRESS")
    parser.add_argument("--secret", default="test-secret")
    parser.add_argument("--cycles", type=int, metavar="COUNT")
    parser.add_argument("--frees", type=int, metavar="CALLS")
    parser.add_argument("--driver", default=ROOT / "build/MCP9X.VXD", metavar="FILE")
    parser.add_argument("--map", metavar="FILE")
    parser.add_argument("--no-window", action="store_true")
    parser.add_argument("--daemon-file", metavar="FILE")
    parser.add_argument("--daemon-build", metavar="NAME")
    parser.add_argument("--compare", metavar="OUTPUT")
    logging.getLogger("mcp9x_bridge").setLevel(logging.ERROR)
    args = parser.parse_args()
    if args.compare:
        try:
            return report(parse(Path(args.compare).read_text(errors="replace")))
        except OSError as error:
            parser.error(f"{args.compare}: {error}")
    if not args.guest or args.cycles is None or args.frees is None:
        parser.error("--guest, --cycles and --frees are needed")
    if GuestClient is None:
        parser.error(
            "mcp9x_bridge cannot be imported; start the tool with uv run --project bridge"
        )
    if args.cycles < 1 or not 0 <= args.frees <= STORED:
        parser.error(f"--cycles must be 1 or more and --frees must be 0 to {STORED}")
    run = Run()
    try:
        return asyncio.run(run_trial(args, run))
    except Stop as error:
        say(verdict(UNJUDGED, f"the run did not reach its end: {error}", run))
    except (BridgeError, OSError, EOFError, ValueError, LookupError) as error:
        traceback.print_exc()
        say(verdict(UNJUDGED, f"the run did not reach its end: {error!r}", run))
    return 4


if __name__ == "__main__":
    sys.exit(main())
