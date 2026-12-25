#!/usr/bin/env python3
"""Shows whether the unload of the driver makes a _PageFree that fails.

    ~/sw/86box/tools/vmnet.sh exec uv run --project bridge python \\
        tools/pagefree_run.py --guest ADDRESS --cycles COUNT --frees CALLS
    python3 tools/pagefree_run.py --compare OUTPUT

MCP9X.VXD drops what the service _PageFree of the virtual machine manager
returns, and after its unload nothing of it is left to ask. This tool
runs FREERUN.EXE (src/fixtures/freerun.c) on the guest, which loads the
device FREEHOOK.VXD (src/fixtures/freehook.h) and then loads and unloads
MCP9X.VXD COUNT times. FREEHOOK.VXD stands in place of the service while it
is loaded and stores the return address, the handle and the result of each
call that an unload makes.

The daemon must run with Driver=0, and MCP9X.VXD must be in the directory
of the daemon. The tool reads that file back and stops when it is not the
file given with --driver (build/MCP9X.VXD of the tree when not given),
because it takes two things from the file: the place of the device
descriptor block, and the places of the calls of _PageFree (the bytes
CD 20 55 00 01 00). A call of an unload is "of the driver" when its return
address is the block of the loaded driver, which the service Get_DDB
names, plus the distance of one of these places from the block. Every
other call between the start and the end of an unload is a call of other
code: it is counted, printed and in no condition.

--frees is the number of calls of _PageFree that one unload of the driver
makes: 3 for the driver of the product (mem_exit() frees the window and a
buffer, disk_exit() a buffer), 0 for a driver without memory of its own.

A cycle is "failed" when a call of the driver returned 0. It is "clean"
when it is not failed, the four results of CreateFileA are those of
VXDLOAD.EXE (2, 0, 0, 2), the block was found, FREEHOOK.VXD stored every
call of the unload (it stores 32), and the driver made --frees calls. It
is "other" in every other case.

The last line of the output is the verdict. It begins with "VERDICT: " and
one of three states, and names the build of the daemon and the driver file:

  NOT met     one cycle or more is failed.
  not judged  no cycle is failed, and: FREEHOOK.VXD was not loaded, or was
              not unloaded at the end, or Windows did not take the header
              of its hook procedure; or a cycle is "other"; or the fixture
              made another number of cycles; or --frees is 0, because a
              driver that frees nothing shows nothing about a free (such a
              run shows the calls of other code only).
  met         COUNT of COUNT cycles are clean and --frees is 1 or more.

A run that did not reach its end has the verdict "not judged" too, with
"the run did not reach its end" as its reason.

The lines "run" and "RESULT" name the build of the daemon that runs on
the guest and the start of the SHA-256 of its file and of the driver
file. --daemon-file FILE and --daemon-build NAME give the file that the
guest should run and the name of its build; without them the tool
compares with build/MCP9X.EXE ("release") and build/debug/MCP9X.EXE
("debug") of the tree.

--compare judges the output of a run that has ended, without a guest.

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
BY_WINDOWS = 1  # FREEHOOK_BY_WINDOWS
STARTED = time.monotonic()

SUMMARY = re.compile(
    r"(\S+): (\d+) cycles, (\d+) clean, (\d+) failed, (\d+) other; "
    r"expected (\d+), hook state (\d+); "
    r"(\d+) calls of _PageFree from the driver, (\d+) returned 0; "
    r"(\d+) other calls in the unloads, (\d+) returned 0; (\d+) ms",
    re.ASCII,
)
RUN = re.compile(
    r"run: (\d+) cycles, (\d+) calls of _PageFree for each unload, "
    r"daemon (\S+) \(([^)]*)\), driver ([0-9a-f]{16})",
    re.ASCII,
)

MET, UNMET, UNJUDGED = "met", "NOT met", "not judged"


def say(text: str) -> None:
    print(f"{time.monotonic() - STARTED:8.1f} s  {text}", flush=True)


class Stop(Exception):
    """The run cannot go on."""


@dataclass
class Run:
    """What the output of a run says."""

    asked: int = 0
    frees: int = 0
    daemon: str = ""
    build: str = ""
    driver: str = ""
    summary: re.Match[str] | None = None
    loaded: bool = False
    unloaded: bool = False
    hook: str = ""  # the last line of the fixture about the hook driver
    failed: str = ""  # the line of the first failed cycle
    other: str = ""  # the line of the first other cycle


def parse(text: str) -> Run:
    run = Run()
    for line in text.splitlines():
        found = RUN.search(line)
        if found:
            run.asked, run.frees = int(found[1]), int(found[2])
            run.daemon, run.build, run.driver = found[3], found[4], found[5]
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
        raise Stop(f"{driver.name} is no LE file")
    count = int.from_bytes(data[le + 0x44 : le + 0x48], "little")
    table = le + int.from_bytes(data[le + 0x40 : le + 0x44], "little")
    start = int.from_bytes(data[le + 0x80 : le + 0x84], "little")
    found: list[int] = []
    for number in range(count):
        size, _, _, first, _ = struct.unpack_from("<5I", data, table + 24 * number)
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
    return found


def result_line(run: Run) -> str:
    if run.summary is None:
        text = f"no line with the counts; {run.hook or 'no line of the hook driver'}"
    else:
        s = run.summary
        text = (
            f"{s[2]} cycles, {s[3]} clean, {s[4]} failed, {s[5]} other; {s[8]} calls "
            f"of _PageFree from the driver, {s[9]} returned 0; other calls in the "
            f"unloads: {s[10]}, {s[11]} returned 0"
        )
    return (
        f"RESULT cycles: {text}; daemon: {run.build or 'build not known'}; "
        f"driver: {run.driver or 'not known'}"
    )


def judge(run: Run) -> tuple[str, str]:
    s = run.summary
    if s is not None and int(s[4]):
        return UNMET, (
            f"{s[4]} of {s[2]} cycles have a call of _PageFree from the driver that "
            f"returned 0" + (f"; {run.failed}" if run.failed else "")
        )
    if not run.loaded:
        return UNJUDGED, f"FREEHOOK.VXD was not loaded ({run.hook or 'no line of it'})"
    if s is None:
        return UNJUDGED, "the fixture wrote no line with the counts"
    if not run.unloaded:
        return UNJUDGED, f"FREEHOOK.VXD was not unloaded at the end ({run.hook})"
    if int(s[7]) != BY_WINDOWS:
        return UNJUDGED, (
            f"Windows did not take the header of the hook procedure (state {s[7]})"
        )
    cycles, clean, other, expected = int(s[2]), int(s[3]), int(s[5]), int(s[6])
    if run.asked and (cycles != run.asked or expected != run.frees):
        return UNJUDGED, (
            f"the fixture made {cycles} cycles with {expected} expected calls, not "
            f"{run.asked} with {run.frees}"
        )
    if other or clean != cycles or cycles == 0:
        return UNJUDGED, (
            f"{other} of {cycles} cycles are neither clean nor failed"
            + (f"; {run.other}" if run.other else "")
        )
    if expected == 0:
        return UNJUDGED, (
            f"{clean} of {cycles} cycles without a call of _PageFree from the driver: "
            f"its unload frees nothing (--frees 0), so the run shows the calls of "
            f"other code only"
        )
    return MET, (
        f"{clean} of {cycles} cycles without a failed _PageFree: {expected} calls "
        f"from the driver in each, none returned 0"
    )


def verdict(state: str, text: str, run: Run) -> str:
    return (
        f"VERDICT: {state}: {text}; daemon: {run.build or 'build not known'}; "
        f"driver: {run.driver or 'not known'}"
    )


def report(run: Run, out=print) -> int:
    out(result_line(run))
    state, text = judge(run)
    out(verdict(state, text, run))
    return {MET: 0, UNMET: 1, UNJUDGED: 3}[state]


async def program(client, command: str, file: str, seconds: float) -> list[str]:
    """Starts a fixture that writes lines to a file and "done" at the end,
    and returns the lines."""
    # The fixture writes "done" before it closes the file, so the file of
    # the last run can still be open.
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
        raise Stop("build/fixtures/FREEHOOK.VXD has no header of a hook procedure")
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
            f"run: {args.cycles} cycles, {args.frees} calls of _PageFree for each "
            f"unload, daemon {path.rsplit(chr(92), 1)[-1]} ({build}), driver "
            f"{hashlib.sha256(there).hexdigest()[:16]}"
        )
        if there != driver.read_bytes():
            raise Stop(f"the driver file of the guest is not {driver}")
        say(
            f"the driver file calls _PageFree in {len(sites)} place(s); a call of "
            f"an unload is of the driver when it returns to the device descriptor "
            f"block of the loaded driver plus one of: "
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
        # The guest answers after the cycles.
        await client.ping(b"end")
        text = "\n".join(lines)
    finally:
        await client.close()
    done = parse(text)
    done.asked, done.frees = args.cycles, args.frees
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
        parser.error("no mcp9x_bridge: start the tool with uv run --project bridge")
    if args.cycles < 1 or not 0 <= args.frees <= STORED:
        parser.error(f"--cycles is 1 or more, --frees is 0 to {STORED}")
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
