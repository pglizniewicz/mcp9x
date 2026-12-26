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
tool reads the file from there and writes the two fixtures there. It
stops when the file is not the one given with --driver (build/MCP9X.VXD
of the tree when not given), because it takes two things from the file:
the place of the device descriptor block, and the places of the calls of
_PageFree (the bytes CD 20 55 00 01 00; FREERUN.EXE takes 16 places at
most). A call of an unload is "of the driver" when FREEHOOK.VXD stored it
and its return address is the device descriptor block of the loaded
driver, which FREEHOOK.VXD gets from the service Get_DDB, plus the
distance of one of these places from the block. Every other call between
the start and the end of an unload is counted as a call of other code,
and the output shows it for the cycles that it prints; its result does
not change the class of the cycle.

--frees is the number of calls of _PageFree that one unload of the driver
makes: 3 for the driver of the product (mem_exit() frees the window and a
buffer, and disk_exit() frees a buffer), 0 for a driver without memory of
its own.

A cycle is "failed" when a stored call of the driver returned 0. It is
"clean" when it is not failed, the four results of CreateFileA are those
of VXDLOAD.EXE (2, 0, 0, 2), both calls of FREEHOOK.VXD succeeded, the
block was found, FREEHOOK.VXD stored every call of the unload (it stores
32), and the driver made --frees calls. It is "other" in every other case.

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
              calls of other code).
  met         COUNT of COUNT cycles are clean and --frees is 1 or more.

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
from the line "run" of the output. An output without that line, or with
more than one, is "not judged" unless a cycle of its last run is failed.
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
    return (
        f"RESULT cycles: {text}; daemon: {run.build or 'build not known'}; "
        f"driver: {run.driver or 'not known'}"
    )


def judge(run: Run) -> tuple[str, str]:
    s = run.summary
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
        for name in ("FREEHOOK.VXD", "FREERUN.EXE"):
            data = (ROOT / "build/fixtures" / name).read_bytes()
            await write_file(client, DIR + name, data)
        command = f"FREERUN.EXE {OUT} {DEVICE} {args.cycles} {args.frees} " + (
            ",".join(str(site) for site in sites) or "-"
        )
        lines = await program(client, command, OUT, 120 + args.cycles * 0.2)
        for line in lines:
            say(line)
        # A check that the daemon still answers after the cycles.
        await client.ping(b"end")
        text = "\n".join(lines)
    finally:
        await client.close()
    done = parse(text)
    done.runs, done.asked, done.frees = 1, args.cycles, args.frees
    done.build, done.driver = run.build, run.driver
    return report(done, say)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("--guest", metavar="ADDRESS")
    parser.add_argument("--secret", default="test-secret")
    parser.add_argument("--cycles", type=int, metavar="COUNT")
    parser.add_argument("--frees", type=int, metavar="CALLS")
    parser.add_argument("--driver", default=ROOT / "build/MCP9X.VXD", metavar="FILE")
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
