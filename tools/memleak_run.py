#!/usr/bin/env python3
"""Looks for memory that the driver or the daemon does not give back.

    ~/sw/86box/tools/vmnet.sh exec uv run --project bridge python \\
        tools/memleak_run.py --guest ADDRESS (--loads COUNT | --hours HOURS)
    python3 tools/memleak_run.py --compare OUTPUT [--reference OUTPUT]

With --loads the daemon must run with Driver=0, and MCP9X.VXD must be in the
directory of the daemon. VXDLOAD.EXE then loads and unloads it in two halves
of COUNT // 2, so COUNT must be even.

With --hours the tool sends messages until the time is over; --traffic names
them:

  calls  the memory commands with random addresses and lengths. The daemon
         must have loaded the driver, with PhysMem=1. Three of four calls
         read RAM or ROM, the others read memory of the system, write to
         the 16 bytes at 4F0h that the BIOS reserves for programs, or ask
         for device memory without the flag, which the driver refuses.
         --trace FILE stores the lengths of the payloads of the request and
         of the response of each call.
  ping   one SYS_PING for each call of the trace --like FILE. Its payload
         has the larger of the two lengths of the call, because the daemon
         returns what it gets.
  tcp    one message to TCPPEER.EXE (src/fixtures/tcppeer.c), a program
         without code of MCP9X, for each call of the trace. The message and
         its answer have the lengths of the two frames of the call.

ping and tcp send the N messages of the trace in order, and message i not
before the fraction i / N of the time has passed. They send fewer than N
when they are slower than the calls were.

A run has these steps. It uses once what it uses later (with calls the
search for the top of the RAM, with tcp the start of TCPPEER.EXE and five
messages) and takes a first reading. Then follow --warm seconds of SYS_PING
with data, --rest seconds without traffic, a reading, the same rest, the
base reading, the work, the same rest and the last reading. With --hours
there is a reading every --every minutes too, and with --loads there is one
after the first half. With --warm-calls the warm-up is made of the calls of
the run, after one read of physical memory and one of memory of the system
with the largest length, in place of SYS_PING. A leak of the calls that
stops growing within the warm-up is then before the base reading and does
not show.

A reading is the line of the probe driver MCPPROBE.VXD (its counts of pages
and the address of a reservation that it makes and gives back,
src/fixtures/mcpprobe.h), the counters VMM\\cpg... of HKEY_DYN_DATA\\PerfStats,
and the lines of PROCMEM.EXE (src/fixtures/procmem.c) for the processes of
the daemon and, with --traffic tcp, of TCPPEER.EXE. With --hours a reading
also has the address of the window of MCP9X.VXD, in a line "WINDOW" (see
below). On Windows 98 SE cpgLockedNoncache is a number of pages and the
other counters are bytes, which the tool divides by 4096. Windows 95 retail
has no counter cpgLockedNoncache, and its other counters are bytes too; the
tool has not run on another system. The growth of a counter is its value at
the last reading minus its value at the base reading. The locked pages
outside the disk cache are cpgLocked minus cpgDiskcache. A line "SAMPLE" has
the numbers of a reading in pages.

The conditions, each with a line of its own:

  cycles         (--loads) VXDLOAD.EXE reports COUNT of COUNT loads as
                 expected. It judges a load by four results of CreateFileA.
                 The driver does not report a _PageFree that fails, so such
                 a failure does not show here.
  private pages  (--hours) the daemon has two processes or more, and each
                 has the same process id at the base and at the last
                 reading, and no more committed private pages. The
                 condition is "not judged" when PROCMEM.EXE lists fewer
                 than two at the base reading or none at the last.
  cpgCommit, cpgSwap  (--loads, with a reference run) the growth is at most
                 --pages above that of the reference run, which loads a
                 driver that has no memory of its own.
  cpgLocked      (--hours, with a reference run) the growth is at most
                 --pages above that of the reference run, which should
                 be a run with --traffic ping of the same length; the
                 tool does not check the kind of traffic or the length.
  address        (--hours, with --soak) the window of MCP9X.VXD has the
                 same address in every reading of the run, from the first
                 one, which is before the warm-up, to the last. The
                 condition is "not judged" when a reading has no address.
  locked outside the disk cache  (--hours, with --soak GROWTH) the growth is
                 at most --pages above GROWTH, or above 0 when GROWTH is
                 negative. GROWTH is the growth of these pages in a run with
                 --traffic ping on the same guest; its result line has it.

The reference run is the output of another run of this tool, given with
--reference. --compare judges the output of a run that has ended, without a
guest. A condition whose readings are missing or do not fit their units is
"not judged". The number of addresses of the reservation of the probe
driver is printed and is no condition. Addresses that a driver reserves
without memory and does not free change this number. Windows itself also
changes it during a series of loads, and between two readings of a run that
has no loads.

The window: MCP9X.VXD reserves 4 pages of addresses once, when it is loaded,
and keeps the address in a static variable that no command returns. Once
the driver is loaded, the instruction of its mem_init() that stores the
result of the service _PageReserve holds the address of that variable. The
tool finds the instruction in the driver file (--driver,
build/MCP9X.VXD of the tree when not given) and the device descriptor block
in its map file (--map), and the probe driver (its call MCPPROBE_FIND) reads
the block of the loaded device MCP9X, the code and the variable. No address
is taken ("WINDOW: not read", with the cause) when, for example, MCP9X.VXD
on the guest is not the --driver file, the driver or the map file is not
as the tool expects, no such device is loaded, the control procedure is
not at its place in the block, the code before the address is not that of
the driver file or is not in committed pages, or the value is no page of
the system arena. With --no-window the tool does not ask the probe driver
for it.

The line "traffic" has the longest time that one message and its answer
took, and the time in the traffic at which that message was sent.

The line "run" names the build of the daemon that runs on the guest (the
release or the debug build of the tree, by the content of its file) with
the start of the SHA-256 of that file, and the start of the SHA-256 of
MCP9X.VXD in the directory of the daemon. The result line repeats them.

The exit status is 0 when every condition that was judged is met. It is 1
when one is not met, 2 for wrong arguments, 3 when none is unmet and one was
not judged, and 4 when the run did not reach its end. Without --reference
the conditions on cpgCommit, cpgSwap and cpgLocked are "not compared" and do
not change the status, so the status 0 of such a run does not cover them.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import logging
import random
import re
import struct
import sys
import time
import traceback
from array import array
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

try:
    from deploy import read_file, write_file
    from mcp9x_bridge import hwmsg, procmsg, proto, regmsg
    from mcp9x_bridge.client import GuestClient
    from mcp9x_bridge.errors import BridgeError, GuestError
except ImportError:  # --compare reads two files and needs none of them
    GuestClient = None

ROOT = Path(__file__).resolve().parents[1]
CODEC = "cp1252"
SHARING_VIOLATION = 32
DIR = "C:\\MCP9X\\"
OUT = DIR + "VXDLOAD.TXT"
TEXT = DIR + "PROCMEM.TXT"
PEER = "TCPPEER.EXE"
FREE_AREA = 0x4F0
VIDEO = 0xA0000
ROM = 0xF0000
MEGABYTE = 0x100000
# The VMM has its code from this linear address on.
KERNEL = 0xC0001000
LONGEST = 0x10000
PAGE = 4096
FRAME = 24  # the header of a frame of the daemon
STATS = (
    "cpgLocked",
    "cpgLockedNoncache",
    "cpgCommit",
    "cpgOther",
    "cpgSwap",
    "cpgDiskcache",
    "cpgFree",
    "cpgSwapfileInUse",
)
IN_PAGES = frozenset({"cpgLockedNoncache"})
SHOWN = (
    "cpgLocked",
    "cpgLockedNoncache",
    "cpgDiskcache",
    "cpgCommit",
    "cpgSwap",
    "cpgOther",
)
WARM_LENGTHS = (4, 256, 4096, 16384)
DEVICE = "MCP9X"
SYSTEM_ARENA = 0xC0000000
CODE = 20  # MCPPROBE_CODE of src/fixtures/mcpprobe.h
# push 4; push PR_SYSTEM; the service _PageReserve of the VMM; add esp, 12;
# mov [...], eax
RESERVE = bytes.fromhex("6a04 6800000880 cd201d010100 83c40c a3")
SERVICE = bytes.fromhex("cd201d010100")  # Windows rewrites it at its first run
STARTED = time.monotonic()
SAID: list[str] = []

MARK = re.compile(r"reading (\d+)(?: \((\w+)\))?$")
MEMORY = re.compile(
    r"locked (\d+), committed (\d+), reservation at ([0-9A-F]{8})", re.ASCII
)
STAT = re.compile(r"(cpg\w+) (\d+)", re.ASCII)
PROCESS = re.compile(
    r"PROCMEM: (.+) pid ([0-9A-F]{8}): committed (\d+) pages", re.ASCII
)
LOADS = re.compile(r": (\d+) of (\d+) loads as expected, \d+ ms", re.ASCII)
TRAFFIC = re.compile(
    r"traffic: (\d+) messages(?: of (\d+))?, (\d+) bytes to the guest, "
    r"(\d+) bytes from the guest, (\d+) s"
    r"(?:, slowest answer (\d+\.\d+) s at (\d+) s)?",
    re.ASCII,
)
FOUND = re.compile(
    r"@: step (\d+), block ([0-9A-F]{8}), control ([0-9A-F]{8}), "
    r"code ([0-9A-F]*), address ([0-9A-F]{8}), value ([0-9A-F]{8})",
    re.ASCII,
)
WINDOW = re.compile(r"WINDOW: (?:([0-9A-F]{8})|not read: (.*))$", re.ASCII)
RUN = re.compile(
    r"run: (loads|calls|ping|tcp) (\d+(?:\.\d+)?)\b.*\bdaemon (\S+)"
    r"(?: \((\w+ build [0-9a-f]{16})\))?(?:, driver ([0-9a-f]{16}))?",
    re.ASCII,
)

MET, UNMET, UNJUDGED, LEFT = (
    "as expected",
    "NOT AS EXPECTED",
    "not judged",
    "not compared",
)


def say(text: str) -> None:
    SAID.append(text)
    print(f"{time.monotonic() - STARTED:8.1f} s  {text}", flush=True)


class Stop(Exception):
    """The run cannot go on."""


class NotJudged(Exception):
    """A condition cannot be judged from the readings."""


@dataclass
class Reading:
    label: str = ""
    number: int = 0
    probe: tuple[int, int, str] | None = None
    stats: dict[str, int] = field(default_factory=dict)
    # process id -> (file, committed private pages)
    processes: dict[str, tuple[str, int]] = field(default_factory=dict)
    window: str | None = None  # the address of the window of MCP9X.VXD
    no_window: str = ""  # why there is none


@dataclass
class Run:
    """What the tool reads from the output of a run."""

    kind: str = ""  # loads, calls, ping or tcp; "hours" when the output has no kind
    amount: float = 0  # the COUNT of --loads or the HOURS of --hours; 0 without one
    daemon: str = ""
    build: str = ""  # which build of the daemon, with the start of its SHA-256
    driver: str = ""  # the start of the SHA-256 of MCP9X.VXD on the guest
    marked: bool = False
    readings: list[Reading] = field(default_factory=list)
    good: int = 0
    cycles: int = 0
    traffic: tuple[int, int, int, int, int] | None = None
    slowest: tuple[float, int] | None = None  # seconds, and when in the traffic

    def ends(self) -> tuple[Reading, Reading]:
        """The base and the last reading. In an output without marks, the
        second reading is the base."""
        if not self.marked:
            if len(self.readings) < 3:
                raise NotJudged(f"{len(self.readings)} readings")
            return self.readings[1], self.readings[-1]
        found = []
        for label in ("base", "last"):
            readings = [r for r in self.readings if r.label == label]
            if len(readings) != 1:
                raise NotJudged(f"no {label} reading")
            found.append(readings[0])
        return found[0], found[1]

    def growth(self, name: str) -> int:
        base, last = self.ends()
        return pages(last, name) - pages(base, name)

    def growth_outside(self) -> int:
        """The growth of the locked pages outside the disk cache."""
        return self.growth("cpgLocked") - self.growth("cpgDiskcache")

    def daemon_processes(self, reading: Reading) -> dict[str, int]:
        return {
            pid: count
            for pid, (file, count) in reading.processes.items()
            if file.upper().endswith(self.daemon.upper())
        }


def parse(text: str) -> Run:
    run = Run()
    current: Reading | None = None
    for line in text.splitlines():
        found = RUN.search(line)
        if found:
            run.kind, run.amount, run.daemon = found[1], float(found[2]), found[3]
            run.build, run.driver = found[4] or "", found[5] or ""
            continue
        found = MARK.search(line)
        if found:
            run.marked = True
            current = Reading(found[2] or "", int(found[1]))
            run.readings.append(current)
            continue
        found = MEMORY.search(line)
        if found:
            if current is None or current.probe is not None or not run.marked:
                current = Reading(number=len(run.readings) + 1)
                run.readings.append(current)
            current.probe = (int(found[1]), int(found[2]), found[3])
            continue
        if "PerfStats:" in line and current is not None:
            current.stats = {name: int(value) for name, value in STAT.findall(line)}
            continue
        found = PROCESS.search(line)
        if found and current is not None:
            current.processes[found[2]] = (found[1], int(found[3]))
            continue
        found = WINDOW.search(line)
        if found and current is not None:
            current.window, current.no_window = found[1], found[2] or ""
            continue
        found = LOADS.search(line)
        if found:
            run.good += int(found[1])
            run.cycles += int(found[2])
            continue
        found = TRAFFIC.search(line)
        if found:
            run.traffic = (
                int(found[1]),
                int(found[2] or found[1]),
                int(found[3]),
                int(found[4]),
                int(found[5]),
            )
            run.slowest = (float(found[6]), int(found[7])) if found[6] else None
    if not run.kind:
        run.kind = "loads" if run.cycles else "hours"
    return run


@dataclass
class Place:
    """The place in the code of the driver file that holds the address of
    the variable with the address of the window."""

    offset: int  # of the address in the code, from the device descriptor block
    static: int  # of the variable, from the start of its object
    code: bytes  # the CODE bytes before the address
    mask: bytes  # 0 where the loaded code differs from the file
    control: int  # of the control procedure, from the block


def fixups(data: bytes, le: int, index: int) -> dict[int, tuple[int, int]]:
    """The fixups of page `index` (from 0) of an LE file: offset in the page
    -> (object, offset in the object)."""

    def number(at: int, size: int) -> int:
        return int.from_bytes(data[at : at + size], "little")

    table, records = le + number(le + 0x68, 4), le + number(le + 0x6C, 4)
    at, end = (
        records + number(table + 4 * index, 4),
        records + number(table + 4 * index + 4, 4),
    )
    found = {}
    while at < end:
        source, flags = data[at], data[at + 1]
        at += 2
        if flags & 0x03:
            raise Stop("the driver file has a fixup that names another file")
        count = 0
        places = []
        if source & 0x20:  # a list of places follows the target
            count = data[at]
            at += 1
        else:
            places = [int.from_bytes(data[at : at + 2], "little", signed=True)]
            at += 2
        size = 2 if flags & 0x40 else 1
        target = number(at, size), 0
        at += size
        if source & 0x0F != 2:  # not a selector alone
            size = 4 if flags & 0x10 else 2
            target = target[0], number(at, size)
            at += size
        for i in range(count):
            places.append(
                int.from_bytes(data[at + 2 * i : at + 2 * i + 2], "little", signed=True)
            )
        at += 2 * count
        for place in places:
            found[place] = target
    return found


def window_place(driver: Path, listing: Path) -> Place:
    """Finds the instruction that stores the address of the window. Raises
    Stop when the file is not built as the tool expects."""
    try:
        data = driver.read_bytes()
        text = listing.read_text(errors="replace")
    except OSError as error:
        raise Stop(str(error)) from error
    symbols = {
        name: int(at, 16)
        for at, name in re.findall(
            r"^0001:([0-9a-f]{8})[+*]?\s+(\S+)\s*$", text, re.MULTILINE
        )
    }
    block, init = symbols.get(f"{DEVICE}_DDB"), symbols.get("mem_init_")
    if block is None or init is None:
        raise Stop(f"{listing.name} lists no {DEVICE}_DDB or no mem_init_")
    le = int.from_bytes(data[0x3C:0x40], "little")
    if data[le : le + 2] != b"LE":
        raise Stop(f"{driver.name} is no LE file")
    size, _, _, first, _ = struct.unpack_from(
        "<5I", data, le + int.from_bytes(data[le + 0x40 : le + 0x44], "little")
    )
    start = int.from_bytes(data[le + 0x80 : le + 0x84], "little") + (first - 1) * PAGE
    code = data[start : start + size]
    if code[block + 12 : block + 20] != DEVICE.ljust(8).encode():
        raise Stop(
            f"{driver.name} has no block of the device {DEVICE} where {listing.name} lists it"
        )
    found = [
        match.start()
        for match in re.finditer(re.escape(RESERVE), code)
        if init <= match.start() < init + 64
    ]
    if len(found) != 1:
        raise Stop(
            f"{driver.name} reserves 4 pages of the system arena in {len(found)} "
            f"place(s) at the start of mem_init(); one is expected"
        )
    operand = found[0] + len(RESERVE)

    def target(offset: int) -> tuple[int, int] | None:
        return fixups(data, le, first - 1 + offset // PAGE).get(offset % PAGE)

    static, control = target(operand), target(block + 24)
    if static is None or static[0] == first or control is None or control[0] != 1:
        raise Stop(
            f"{driver.name} has no fixup at the address of the window or at the control procedure"
        )
    mask = bytearray(b"\xff" * CODE)
    at = code[operand - CODE : operand].find(SERVICE)
    mask[at : at + len(SERVICE)] = bytes(len(SERVICE))
    for offset in range(operand - CODE - 3, operand):
        if target(offset) is not None:
            raise Stop(
                f"{driver.name} has another fixup in the code before the address of the window"
            )
    return Place(
        operand - block,
        static[1],
        code[operand - CODE : operand],
        bytes(mask),
        control[1] - block,
    )


def window_text(line: str, place: Place) -> str:
    """The address of the window from the line of MCPPROBE_FIND, or "not
    read" and the cause."""
    found = FOUND.search(line)
    if found is None:
        return f"not read: the probe driver wrote {line.strip()!r}"
    step, block, control = int(found[1]), int(found[2], 16), int(found[3], 16)
    at, value = int(found[5], 16), int(found[6], 16)
    if step == 0:
        return f"not read: no device {DEVICE} is loaded"
    if control - block != place.control:
        return (
            f"not read: the control procedure of the device is at its block "
            f"{control - block:+#x}, in the driver file at {place.control:+#x}"
        )
    if step == 1:
        return "not read: the code of the device is not in committed pages"
    if step == 2:
        return (
            f"not read: the code before the address is {found[4]}, in the driver "
            f"file {place.code.hex().upper()}"
        )
    if step == 3:
        return f"not read: the address {at:08X} in the code is in no committed page"
    if step != 4:
        return f"not read: step {step} of the probe driver is not known"
    if value in (0, 0xFFFFFFFF):
        return f"not read: the variable of the driver has {value:08X}, no window"
    if value % PAGE or value < SYSTEM_ARENA:
        return f"not read: the variable of the driver has {value:08X}, no page of the system arena"
    return f"{value:08X}"


def pages(reading: Reading, name: str) -> int:
    """The value of a counter in pages, when the counters of the reading
    fit their units."""
    where = f"the {reading.label} reading" if reading.label else "a reading"
    stats = reading.stats
    if name not in stats:
        raise NotJudged(f"no {name} in {where}")
    for other, value in stats.items():
        if other not in IN_PAGES and value % PAGE:
            raise NotJudged(f"{other} is {value} in {where}, no multiple of {PAGE}")
    outside = stats.get("cpgLockedNoncache")
    if outside is not None:
        if "cpgLocked" not in stats or "cpgDiskcache" not in stats:
            raise NotJudged(f"no cpgLocked or no cpgDiskcache in {where}")
        locked, cache = stats["cpgLocked"] // PAGE, stats["cpgDiskcache"] // PAGE
        if locked != outside + cache:
            raise NotJudged(
                f"cpgLocked {locked} is not cpgLockedNoncache {outside} + "
                f"cpgDiskcache {cache} in {where}"
            )
    return stats[name] if name in IN_PAGES else stats[name] // PAGE


def consistent(stats: dict[str, int]) -> bool:
    try:
        pages(Reading(stats=stats), "cpgLocked")
    except NotJudged:
        return False
    return True


def sample_line(reading: Reading) -> str:
    """One line with the numbers of a reading, in pages."""
    label = f" ({reading.label})" if reading.label else ""
    parts = [f"SAMPLE {reading.number}{label}:"]
    if reading.probe:
        locked, committed, place = reading.probe
        window = reading.window or "not read"
        parts.append(
            f"window {window}; probe reservation {place}, locked {locked}, "
            f"committed {committed};"
        )
    try:
        counters = [f"{name} {pages(reading, name)}" for name in reading.stats]
        if "cpgLocked" in reading.stats and "cpgDiskcache" in reading.stats:
            outside = pages(reading, "cpgLocked") - pages(reading, "cpgDiskcache")
            counters.append(f"locked outside the disk cache {outside}")
        parts.append("pages: " + ", ".join(counters) + ";")
    except NotJudged as error:
        parts.append(f"counters not in pages ({error});")
    private = [f"{pid} {count}" for pid, (_, count) in reading.processes.items()]
    parts.append("private: " + (", ".join(private) or "not read"))
    return " ".join(parts)


def traffic_text(run: Run) -> str:
    if run.traffic is None:
        return "traffic not known"
    sent, of, to, back, seconds = run.traffic
    count = f"{sent} messages" if of == sent else f"{sent} of {of} messages"
    text = f"{count}, {to} bytes to the guest, {back} from the guest, {seconds} s"
    if run.slowest is not None:
        text += f", slowest answer {run.slowest[0]:.2f} s at {run.slowest[1]} s"
    return text


def result_line(run: Run) -> str:
    """One line with what a run measured."""
    if run.kind == "loads":
        parts = [f"{run.good} of {run.cycles} loads as expected"]
    else:
        parts = [traffic_text(run)]
    try:
        base, last = run.ends()
    except NotJudged as error:
        return f"RESULT {run.kind}: {parts[0]}; {error}"
    counters = []
    for name in SHOWN:
        if name not in base.stats or name not in last.stats:
            counters.append(f"{name} not read")
            continue
        try:
            counters.append(f"{name} {pages(last, name) - pages(base, name):+d}")
        except NotJudged as error:
            counters = [str(error)]
            break
    try:
        counters.append(f"locked outside the disk cache {run.growth_outside():+d}")
    except NotJudged:
        pass
    parts.append("pages from the base to the last reading: " + ", ".join(counters))
    if base.probe and last.probe:
        places = {
            r.probe[2] for r in run.readings[run.readings.index(base) :] if r.probe
        }
        parts.append(
            f"probe: locked {last.probe[0] - base.probe[0]:+d}, "
            f"committed {last.probe[1] - base.probe[1]:+d}, "
            f"{len(places)} address(es) of the reservation"
        )
    if run.kind != "loads":
        windows = {r.window for r in run.readings}
        if None in windows:
            parts.append("window of the driver: not read in every reading")
        else:
            parts.append(
                f"window of the driver: {len(windows)} address(es) in the "
                f"{len(run.readings)} readings of the run"
            )
    before, after = run.daemon_processes(base), run.daemon_processes(last)
    private = [
        f"{pid} {after[pid] - count:+d}" if pid in after else f"{pid} gone"
        for pid, count in before.items()
    ]
    parts.append(
        f"private pages of {run.daemon or 'the processes'}: "
        + (", ".join(private) or "not read")
    )
    parts.append(
        f"daemon: {run.build or 'build not known'}; driver: {run.driver or 'not known'}"
    )
    return f"RESULT {run.kind}: " + "; ".join(parts)


def judge_cycles(run: Run) -> tuple[str, str]:
    asked = int(run.amount) or run.cycles
    if not asked or run.cycles != asked:
        return UNJUDGED, f"VXDLOAD.EXE reported {run.cycles} loads of {asked}"
    text = (
        f"{run.good} of {asked} loads as expected by the four results of "
        "CreateFileA; a _PageFree that fails does not show in them"
    )
    return (MET if run.good == asked else UNMET), text


def judge_private(run: Run) -> tuple[str, str]:
    try:
        base, last = run.ends()
    except NotJudged as error:
        return UNJUDGED, str(error)
    before, after = run.daemon_processes(base), run.daemon_processes(last)
    if len(before) < 2 or not after:
        return UNJUDGED, (
            f"PROCMEM.EXE lists {len(before)} process(es) of "
            f"{run.daemon or 'the daemon'} at the base reading, 2 expected"
        )
    if set(before) != set(after):
        return UNMET, (
            f"the processes of the daemon changed: {' '.join(sorted(before))} at "
            f"the base reading, {' '.join(sorted(after))} at the last"
        )
    grown = {pid: after[pid] - before[pid] for pid in sorted(before)}
    text = ", ".join(f"{pid} {before[pid]} {n:+d}" for pid, n in grown.items())
    return (MET if max(grown.values()) <= 0 else UNMET), f"{text} committed pages"


def judge_address(run: Run) -> tuple[str, str]:
    try:
        base, last = run.ends()
    except NotJudged as error:
        return UNJUDGED, str(error)
    # The driver reserves its window when it is loaded, before the first
    # reading, so the warm-up is no reason for another address.
    readings = run.readings[: run.readings.index(last) + 1]
    since = run.readings[run.readings.index(base) : run.readings.index(last) + 1]
    probes = len({r.probe[2] for r in since if r.probe})
    beside = f"; the reservation of the probe driver had {probes} address(es), from the base on, no condition"
    for reading in readings:
        if reading.window is None:
            why = reading.no_window or "the output has no line WINDOW for it"
            return (
                UNJUDGED,
                f"reading {reading.number} has no address of the window: {why}{beside}",
            )
    places = [(r.number, r.window) for r in readings]
    if len({place for _, place in places}) == 1:
        text = f"the window of {DEVICE}.VXD at {places[0][1]} in the {len(places)} readings of the run"
        return MET, text + beside
    changes = [
        f"{place} from reading {number} on"
        for (number, place), (_, before) in zip(places[1:], places, strict=False)
        if place != before
    ]
    return (
        UNMET,
        f"the window of {DEVICE}.VXD at {places[0][1]} at the first reading, {', '.join(changes)}{beside}",
    )


def judge_outside(run: Run, other: int, limit: int) -> tuple[str, str]:
    try:
        mine = run.growth_outside()
    except NotJudged as error:
        return UNJUDGED, str(error)
    most = max(0, other) + limit
    text = (
        f"{mine:+d} pages (cpgLocked minus cpgDiskcache), at most "
        f"max(0, {other:+d}) {limit:+d} = {most:+d}"
    )
    return (MET if mine <= most else UNMET), text


def same_kind(run: Run, reference: Run) -> None:
    loads = run.kind == "loads", reference.kind == "loads"
    if loads[0] != loads[1]:
        raise NotJudged(f"the reference is a run of the kind {reference.kind}")
    if loads[0] and run.cycles != reference.cycles:
        raise NotJudged(f"the reference has {reference.cycles} loads, not {run.cycles}")


def judge_excess(run: Run, reference: Run, name: str, limit: int) -> tuple[str, str]:
    try:
        same_kind(run, reference)
        mine = run.growth(name)
    except NotJudged as error:
        return UNJUDGED, str(error)
    try:
        other = reference.growth(name)
    except NotJudged as error:
        return UNJUDGED, f"reference: {error}"
    text = f"{mine:+d} pages, reference {other:+d}, excess {mine - other:+d}, at most {limit:+d}"
    return (MET if mine - other <= limit else UNMET), text


def probe_locked(run: Run) -> str:
    try:
        base, last = run.ends()
    except NotJudged:
        return "not read"
    if base.probe is None or last.probe is None:
        return "not read"
    return f"{last.probe[0] - base.probe[0]:+d}"


def beside(run: Run, reference: Run) -> str:
    """The numbers that are printed with the condition cpgLocked."""
    parts = []
    for name in ("cpgLockedNoncache", "cpgDiskcache"):
        try:
            parts.append(
                f"{name} {run.growth(name):+d} and {reference.growth(name):+d}"
            )
        except NotJudged:
            parts.append(f"{name} not read")
    parts.append(
        f"locked by the probe {probe_locked(run)} and {probe_locked(reference)}"
    )
    return (
        "; ".join(parts)
        + f"; run: {traffic_text(run)}; reference: {traffic_text(reference)}"
    )


def report(
    run: Run,
    reference: Run | None,
    limit: int,
    out: Callable[[str], None] = print,
    soak: int | None = None,
) -> int:
    """Prints the result line and a line for each condition. Returns the
    exit status."""
    out(result_line(run))
    if reference is not None:
        out("reference " + result_line(reference))
    verdicts: list[tuple[str, str, str]] = []
    if run.kind == "loads":
        verdicts.append(("cycles", *judge_cycles(run)))
        compared = ("cpgCommit", "cpgSwap")
    else:
        verdicts.append(("private pages", *judge_private(run)))
        compared = ("cpgLocked",)
    for name in compared:
        if reference is None:
            verdicts.append((name, LEFT, "no reference run"))
        else:
            verdicts.append((name, *judge_excess(run, reference, name, limit)))
    if soak is not None and run.kind != "loads":
        verdicts.append(("address", *judge_address(run)))
        verdicts.append(
            ("locked outside the disk cache", *judge_outside(run, soak, limit))
        )
    for name, state, text in verdicts:
        out(f"{name}: {state}: {text}")
    if reference is not None and run.kind != "loads":
        out("beside cpgLocked, run and reference: " + beside(run, reference))
    unmet = [name for name, state, _ in verdicts if state == UNMET]
    unjudged = [name for name, state, _ in verdicts if state == UNJUDGED]
    parts = []
    if unmet:
        parts.append(f"{UNMET}: {', '.join(unmet)}")
    if unjudged:
        parts.append(f"{UNJUDGED}: {', '.join(unjudged)}")
    out("VERDICT: " + ("; ".join(parts) or MET))
    return 1 if unmet else 3 if unjudged else 0


class Trial:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.random = random.Random(args.seed)
        self.client = GuestClient(
            args.guest, proto.TCP_PORT, args.secret.encode(), connect_timeout=5.0
        )
        self.counts: Counter[str] = Counter()
        self.top = 0
        self.number = 0
        self.daemon = ""
        self.largest = 0
        self.names = ""
        self.sent = 0
        self.to_guest = 0
        self.from_guest = 0
        self.began = 0.0
        self.trace = array("I")
        self.saved = b""
        self.slowest = (0.0, 0.0)
        self.place: Place | None = None
        self.no_place = ""
        if args.no_window:
            self.no_place = "--no-window"
        elif args.hours is not None:
            try:
                self.place = window_place(Path(args.driver), Path(args.map))
            except Stop as error:
                self.no_place = str(error)
        self.like: array[int] | None = None
        self.reader: asyncio.StreamReader | None = None
        self.writer: asyncio.StreamWriter | None = None

    async def build(self, path: str) -> str:
        """Which build of the tree the file of the running daemon is."""
        try:
            data = await read_file(self.client, path)
        except GuestError as error:
            return f"file not read: {error}"
        start = hashlib.sha256(data).hexdigest()[:16]
        for name, file in (
            ("release", "build/MCP9X.EXE"),
            ("debug", "build/debug/MCP9X.EXE"),
        ):
            try:
                if (ROOT / file).read_bytes() == data:
                    return f"{name} build {start}"
            except OSError:
                pass
        return f"other build {start}"

    async def vxdload(self, names: str, seconds: float) -> list[str]:
        """Runs VXDLOAD.EXE and returns the lines that it wrote."""
        lines = await self.program(f"VXDLOAD.EXE {OUT} {names}", OUT, seconds)
        if lines is None:
            raise Stop("VXDLOAD.EXE did not end in time")
        return lines

    async def program(
        self, command: str, file: str, seconds: float
    ) -> list[str] | None:
        """Starts a fixture that writes lines to a file and "done" at the
        end. Returns the lines, or None when it did not end in time."""
        # The fixture writes "done" before it closes the file, so the file of
        # the last run can still be open.
        for attempt in range(20):
            try:
                await write_file(self.client, file, b"")
                break
            except GuestError as error:
                if error.code != SHARING_VIOLATION or attempt == 19:
                    raise
                await asyncio.sleep(0.1)
        payload = procmsg.pack_proc_exec(0, 0, 1, DIR + command, "", CODEC)
        await self.client.request(proto.PROC_EXEC, payload)
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            await asyncio.sleep(1)
            try:
                lines = (await read_file(self.client, file)).decode(CODEC).splitlines()
            except GuestError:
                continue
            if lines and lines[-1] == "done":
                return lines[:-1]
        return None

    async def stats(self) -> tuple[dict[str, int], list[str]]:
        """The counters, and a text for each one that was not read."""
        root = regmsg.root_value("HKDD")
        values, missing = {}, []
        for name in STATS:
            try:
                # A counter has a value only once the tool has requested its start.
                for key in ("PerfStats\\StartStat", "PerfStats\\StatData"):
                    answer = await self.client.request(
                        proto.REG_GET,
                        regmsg.pack_reg_value_ref(root, key, "VMM\\" + name, CODEC),
                    )
                data = regmsg.parse_reg_get(answer)[1]
                values[name] = int.from_bytes(data[:4], "little")
            except GuestError as error:
                missing.append(f"{name} not read ({error})")
        return values, missing

    async def reading(self, label: str = "") -> None:
        self.number += 1
        say(f"reading {self.number}" + (f" ({label})" if label else ""))
        names = "?"
        if self.place is not None:
            place = self.place
            names += f"{DEVICE}:{place.offset}:{place.code.hex()}:{place.mask.hex()}"
        lines = await self.vxdload(names, 60)
        for line in lines:
            say(line)
        if not lines or MEMORY.search(lines[0]) is None:
            raise Stop("the probe driver did not answer")
        if self.place is not None:
            say(
                "WINDOW: " + window_text(lines[1] if len(lines) > 1 else "", self.place)
            )
        elif self.args.hours is not None:
            say(f"WINDOW: not read: {self.no_place}")
        # The counters are read one after the other, and Windows can change
        # them in between.
        for _ in range(3):
            values, missing = await self.stats()
            if consistent(values):
                break
        say(
            "PerfStats: " + ", ".join([f"{n} {v}" for n, v in values.items()] + missing)
        )
        lines = await self.program(f"PROCMEM.EXE {TEXT} {self.names}", TEXT, 60)
        for text in lines if lines is not None else ["did not end in time"]:
            say("PROCMEM: " + text)
        say(
            sample_line(parse("\n".join(SAID)).readings[-1]) + f"; messages {self.sent}"
        )

    async def call(self) -> tuple[int, int]:
        """One call of the driver. Returns the lengths of the payloads of
        the request and of the response."""
        rnd = self.random
        kind = rnd.randrange(20)
        length = rnd.choice((1, 2, 4, 64, 256, 4096, rnd.randrange(1, LONGEST)))
        if kind < 15:
            low, high = rnd.choice(((0, VIDEO), (ROM, MEGABYTE), (0x110000, self.top)))
            address = rnd.randrange(low, high - length)
            name = "read"
            request = hwmsg.pack_phys_read(address, length, device=False)
            command = proto.HW_PHYS_READ
        elif kind < 17:
            name = "system"
            address = KERNEL + rnd.randrange(0x2000000)
            request = hwmsg.pack_kern_read(address, length)
            command = proto.HW_KERN_READ
        elif kind < 19:
            name = "write"
            request = hwmsg.pack_phys_write(FREE_AREA, rnd.randbytes(16))
            command = proto.HW_PHYS_WRITE
        else:
            name = "refused"
            request = hwmsg.pack_phys_read(VIDEO, length, device=False)
            command = proto.HW_PHYS_READ
        try:
            answer = await self.client.request(command, request)
        except GuestError as error:
            if error.status != proto.E_VXD:
                raise
            name += f" {error.code}"
            answer = error.payload
        self.counts[name] += 1
        return len(request), len(answer)

    async def message(self, stop: float) -> bool:
        """Sends the next message. Returns False when the trace has no
        other one."""
        began = time.monotonic()
        if self.like is None:
            asked, answered = await self.call()
            if self.args.trace:
                self.trace.extend((asked, answered))
        else:
            count = len(self.like) // 2
            if self.sent >= count:
                return False
            due = self.began + self.sent * self.args.hours * 3600 / count
            if due > time.monotonic():
                await asyncio.sleep(max(0.0, min(due, stop) - time.monotonic()))
                return True
            asked, answered = self.like[2 * self.sent], self.like[2 * self.sent + 1]
            if self.args.traffic == "ping":
                asked = answered = min(max(asked, answered), self.largest)
                await self.client.ping(bytes(asked))
            else:
                await self.exchange(asked, answered)
        took = time.monotonic() - began
        if took > self.slowest[0]:
            self.slowest = (took, began - self.began)
        self.sent += 1
        self.to_guest += FRAME + asked
        self.from_guest += FRAME + answered
        return True

    async def exchange(self, asked: int, answered: int) -> None:
        """One message to TCPPEER.EXE and its answer, with the lengths of
        two frames with these payloads."""
        assert self.reader is not None and self.writer is not None
        size, back = FRAME + asked, FRAME + answered
        self.writer.write(struct.pack("<II", size, back) + bytes(size - 8))
        try:
            await asyncio.wait_for(self.writer.drain(), 120)
            await asyncio.wait_for(self.reader.readexactly(back), 120)
        except (TimeoutError, OSError, asyncio.IncompleteReadError) as error:
            raise Stop(f"{PEER} did not answer: {error!r}") from error

    async def first_use(self) -> None:
        """Uses once, before the first reading, what the run uses later."""
        session = await self.client.connect()
        self.largest = session.max_payload
        if self.args.loads:
            if session.caps & proto.CAP_VXD_DYNAMIC:
                raise Stop("the daemon has loaded the driver; it must run Driver=0")
            return
        if self.args.traffic == "calls":
            if not session.caps & proto.CAP_HW_PHYSMEM:
                raise Stop("the hello has no CAP_HW_PHYSMEM")
            # The highest address of the RAM: the memory manager has no
            # page above it, so the driver refuses a read there.
            low, high = 2, 4096
            while high - low > 1:
                middle = (low + high) // 2
                try:
                    await self.client.request(
                        proto.HW_PHYS_READ,
                        hwmsg.pack_phys_read(middle * MEGABYTE - 4096, 1, device=False),
                    )
                    low = middle
                except GuestError as error:
                    if error.status != proto.E_VXD:
                        raise
                    high = middle
            self.top = low * MEGABYTE
            say(f"RAM up to {self.top:08X}")
            self.saved = hwmsg.parse_memory(
                await self.client.request(
                    proto.HW_PHYS_READ,
                    hwmsg.pack_phys_read(FREE_AREA, 16, device=False),
                ),
                16,
            )
        if self.args.traffic == "tcp":
            data = (ROOT / "build/fixtures" / PEER).read_bytes()
            await write_file(self.client, DIR + PEER, data)
            command = f"{DIR}{PEER} {self.args.port}"
            await self.client.request(
                proto.PROC_EXEC, procmsg.pack_proc_exec(0, 0, 1, command, "", CODEC)
            )
            for attempt in range(40):
                try:
                    self.reader, self.writer = await asyncio.open_connection(
                        self.args.guest, self.args.port
                    )
                    break
                except OSError as error:
                    if attempt == 39:
                        raise Stop(f"no connection to {PEER}: {error}") from error
                    await asyncio.sleep(0.5)
            for length in (*WARM_LENGTHS, self.largest):
                await self.exchange(length, length)

    async def warm_up(self) -> None:
        end = time.monotonic() + self.args.warm
        count = 0
        if self.args.warm_calls:
            # The largest read of each kind first; a read of the system can
            # fail where no memory is.
            longest = LONGEST - 1
            for command, request in (
                (
                    proto.HW_PHYS_READ,
                    hwmsg.pack_phys_read(0x110000, longest, device=False),
                ),
                (proto.HW_KERN_READ, hwmsg.pack_kern_read(KERNEL, longest)),
            ):
                try:
                    await self.client.request(command, request)
                except GuestError as error:
                    if error.status != proto.E_VXD:
                        raise
            while time.monotonic() < end:
                await self.call()
                count += 1
            say(
                f"warm-up: 2 reads of {longest} bytes and {count} calls in "
                f"{self.args.warm:.0f} s; {self.counts}"
            )
            self.counts.clear()
            return
        lengths = (*WARM_LENGTHS, self.largest)
        while time.monotonic() < end:
            await self.client.ping(bytes(lengths[count % len(lengths)]))
            count += 1
        say(
            f"warm-up: {count} pings with up to {self.largest} bytes in {self.args.warm:.0f} s"
        )

    def store(self) -> None:
        """Moves the lengths of the calls since the last time to the file of
        --trace."""
        if self.trace:
            with open(self.args.trace, "ab") as file:
                if sys.byteorder != "little":
                    self.trace.byteswap()
                self.trace.tofile(file)
            del self.trace[:]

    async def soak(self) -> None:
        self.began = time.monotonic()
        end = self.began + self.args.hours * 3600
        more = True
        while more and time.monotonic() < end:
            stop = min(end, time.monotonic() + self.args.every * 60)
            began, sent = time.monotonic(), self.sent
            while more and time.monotonic() < stop:
                more = await self.message(stop)
            took, sent = time.monotonic() - began, self.sent - sent
            if self.like is None and sent:
                say(f"{sent} calls, {took / sent * 1000:.2f} ms each; {self.counts}")
            self.store()
            count = f" of {len(self.like) // 2}" if self.like is not None else ""
            say(
                f"traffic: {self.sent} messages{count}, {self.to_guest} bytes to the "
                f"guest, {self.from_guest} bytes from the guest, "
                f"{time.monotonic() - self.began:.0f} s, slowest answer "
                f"{self.slowest[0]:.2f} s at {self.slowest[1]:.0f} s"
            )
            if more and time.monotonic() < end:
                await self.reading()

    async def last_use(self) -> None:
        """After the last reading, restores the 16 bytes and ends
        TCPPEER.EXE."""
        if self.saved:
            await self.client.request(
                proto.HW_PHYS_WRITE, hwmsg.pack_phys_write(FREE_AREA, self.saved)
            )
        if self.writer is not None:
            self.writer.write(struct.pack("<II", 0, 0))
            await self.writer.drain()

    async def loads(self) -> None:
        half = self.args.loads // 2
        for part in range(2):
            for line in await self.vxdload(f"MCP9X*{half}", 60 + half):
                say(line)
            if part == 0:
                await self.reading()

    async def run(self) -> int:
        await self.client.connect()
        info = await self.client.sysinfo()
        path = str(info["exe_path"])
        self.daemon = path.rsplit("\\", 1)[-1]
        files = f"daemon {self.daemon} ({await self.build(path)})"
        try:
            driver = await read_file(self.client, DIR + f"{DEVICE}.VXD")
        except GuestError as error:
            driver = None
            files += f", driver not read ({error})"
        if driver is not None:
            files += f", driver {hashlib.sha256(driver).hexdigest()[:16]}"
            if self.place is not None and driver != Path(self.args.driver).read_bytes():
                self.place = None
                self.no_place = (
                    f"the driver file of the guest is not {self.args.driver}"
                )
        self.names = self.daemon + (f" {PEER}" if self.args.traffic == "tcp" else "")
        for name in ("VXDLOAD.EXE", "MCPPROBE.VXD", "PROCMEM.EXE"):
            data = (ROOT / "build/fixtures" / name).read_bytes()
            await write_file(self.client, DIR + name, data)
        if self.args.loads:
            say(f"run: loads {self.args.loads}, {files}")
        else:
            say(f"run: {self.args.traffic} {self.args.hours} h, {files}")
            if self.place is None:
                say(f"the address of the window is not read: {self.no_place}")
        await self.first_use()
        await self.reading("first")
        await self.warm_up()
        for label in ("rest", "base"):
            await asyncio.sleep(self.args.rest)
            await self.reading(label)
        run = parse("\n".join(SAID))
        rest, base = run.readings[-2], run.readings[-1]
        try:
            settling = ", ".join(
                f"{name} {pages(base, name) - pages(rest, name):+d}"
                for name in ("cpgLocked", "cpgCommit")
            )
        except NotJudged as error:
            settling = str(error)
        say(f"settling, from the reading before the base to the base: {settling}")
        await (self.loads() if self.args.loads else self.soak())
        await asyncio.sleep(self.args.rest)
        await self.reading("last")
        await self.last_use()
        return report(
            parse("\n".join(SAID)),
            self.args.reference,
            self.args.pages,
            say,
            self.args.soak,
        )


def read_run(parser: argparse.ArgumentParser, path: str) -> Run:
    try:
        return parse(Path(path).read_text(errors="replace"))
    except OSError as error:
        parser.error(f"{path}: {error}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("--guest", metavar="ADDRESS")
    parser.add_argument("--secret", default="test-secret")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--every", type=float, default=10, metavar="MINUTES")
    parser.add_argument("--pages", type=int, default=16)
    parser.add_argument("--warm", type=float, default=30, metavar="SECONDS")
    parser.add_argument("--rest", type=float, default=15, metavar="SECONDS")
    parser.add_argument("--traffic", choices=("calls", "ping", "tcp"), default="calls")
    parser.add_argument("--trace", metavar="FILE")
    parser.add_argument("--like", metavar="FILE")
    parser.add_argument("--port", type=int, default=9801)
    parser.add_argument("--reference", metavar="OUTPUT")
    parser.add_argument("--warm-calls", action="store_true")
    parser.add_argument("--soak", type=int, metavar="GROWTH")
    parser.add_argument("--driver", default=ROOT / "build/MCP9X.VXD", metavar="FILE")
    parser.add_argument("--map", default=ROOT / "build/MCP9XVXD.map", metavar="FILE")
    parser.add_argument("--no-window", action="store_true")
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("--hours", type=float)
    what.add_argument("--loads", type=int, metavar="COUNT")
    what.add_argument("--compare", metavar="OUTPUT")
    logging.getLogger("mcp9x_bridge").setLevel(logging.ERROR)
    args = parser.parse_args()
    if args.reference:
        args.reference = read_run(parser, args.reference)
    if args.compare:
        return report(
            read_run(parser, args.compare), args.reference, args.pages, soak=args.soak
        )
    if not args.guest:
        parser.error("--guest is needed")
    if GuestClient is None:
        parser.error("no mcp9x_bridge: start the tool with uv run --project bridge")
    if args.loads is not None and (args.loads < 2 or args.loads % 2):
        parser.error("--loads needs an even number, 2 or more")
    if args.hours is None:
        if args.soak is not None or args.warm_calls:
            parser.error("--soak and --warm-calls go with --hours")
        args.traffic = "calls"
    elif (args.traffic == "calls") == bool(args.like):
        parser.error(
            "--traffic ping and tcp need --like, and --traffic calls takes none"
        )
    if args.warm_calls and args.traffic != "calls":
        parser.error("--warm-calls goes with --traffic calls")
    trial_like = None
    if args.like:
        try:
            trial_like = array("I", Path(args.like).read_bytes())
        except (OSError, ValueError) as error:
            parser.error(f"{args.like}: {error}")
        if sys.byteorder != "little":
            trial_like.byteswap()
        if len(trial_like) < 2 or len(trial_like) % 2:
            parser.error(f"{args.like}: no trace of calls")
    if args.trace:
        if args.like or args.hours is None:
            parser.error("--trace goes with --hours and --traffic calls")
        Path(args.trace).write_bytes(b"")
    try:
        return asyncio.run(run_trial(args, trial_like))
    except Stop as error:
        say(f"VERDICT: the run did not reach its end: {error}")
    except (BridgeError, OSError, EOFError, ValueError, LookupError) as error:
        traceback.print_exc()
        say(f"VERDICT: the run did not reach its end: {error!r}")
    return 4


async def run_trial(args: argparse.Namespace, like: array[int] | None) -> int:
    trial = Trial(args)
    trial.like = like
    try:
        return await trial.run()
    finally:
        await trial.client.close()
        if trial.writer is not None:
            trial.writer.close()


if __name__ == "__main__":
    sys.exit(main())
