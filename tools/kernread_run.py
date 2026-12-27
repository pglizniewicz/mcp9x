#!/usr/bin/env python3
"""Compares what HW_KERN_READ returns with pages whose content is known.

    ~/sw/86box/tools/vmnet.sh exec uv run --project bridge python \\
        tools/kernread_run.py --guest ADDRESS
    python3 tools/kernread_run.py --compare OUTPUT

The command HW_KERN_READ returns memory of the system (linear addresses
from C0000000h on), which MCP9X.VXD copies page by page. This tool reads
pages whose content it knows: those of the device KERNPAT.VXD
(src/fixtures/kernpat.h). The device reserves 10 pages of addresses in the
arena of the system, puts memory that Windows never pages out at the
pages 1 to 8 of the reservation, and fills these 8 pages (32768 bytes)
with a pattern. The pages 0 and 9 of the reservation have no memory.
KERNHOLD.EXE (src/fixtures/kernhold.c) loads the device, writes the
addresses to a file, and keeps the handle of the load open until the tool
writes the file C:\\MCP9X\\KERNPAT.TXT.END, which the lines of the tool and
of KERNHOLD.EXE call "the .END file".

The daemon must have loaded MCP9X.VXD with access to physical memory
(Driver=1, and CAP_HW_PHYSMEM in the hello; without that capability the
daemon answers the memory commands with E_UNSUPPORTED): the tool neither
loads nor changes the driver. It reads C:\\MCP9X\\MCP9X.VXD only to name
the file in its lines; with --driver FILE
it stops when the file of the guest is not FILE. It writes KERNPAT.VXD and
KERNHOLD.EXE of build/fixtures to C:\\MCP9X, starts "KERNHOLD.EXE
C:\\MCP9X\\KERNPAT.TXT SECONDS" (--hold, 300 when not given) and waits up
to 15 s for the first line of that file. It makes no read unless the line
reports a loaded device with step 2 and 8 pattern pages that begin one
page after the start of a reservation at C0000000h or above.

In the lines "group", "refusals" and "edges", and in the lines ZERO and
REFUSED, a count follows its label ("reads 67", "returned E_VXD: 7"), so
a line reads the same with 0, 1 and many.

Every read is one HW_KERN_READ. The reads of six groups are inside the
pattern pages, and the tool compares each answer byte for byte with the
pattern:

  whole       the 8 pages in one read.
  boundaries  at each of the 7 page boundaries inside the pattern, the
              reads that begin m bytes before the boundary and end n bytes
              after it, for (m, n) = (1, 1), (1, 2), (2, 1), (3, 4),
              (7, 9), (1, 4095), (4095, 1), (4095, 4097), (1, 4097) and
              (4097, 1), as far as they are inside the pattern pages: 67
              reads.
  unaligned   from the offsets 1, 2, 3, 5, 7FFh, FFFh, 1001h and 2FFDh of
              the pattern to its last byte, and 1, 2, 3, 4, 7, 4095, 4096,
              4097, 8191, 8192, 8193 and 12289 bytes from the offset FFEh:
              20 reads.
  single      1 byte: the first and the last byte of the pattern, and the
              byte before and the byte after each of the 7 boundaries: 16
              reads.
  random      300 reads with a start anywhere in the pattern and a length
              from 1 byte to the rest of the pattern, from
              random.Random(SEED) (--seed, 20261226 when not given).
  again       the 8 pages in one read, after all other reads.

Each group has one line with the number of its reads, the bytes that
they asked for, the bytes that differ from the pattern, the reads with
such a byte, the reads that the daemon answered with E_VXD (the driver
returned an error for pages that have memory) and the reads with a status
other than OK and E_VXD ("another status"). For the first 8 reads of a
group that differ or have no data, a line names the group, the address
and the length. For a read that differs, the line also names the offset
of the first differing byte, that byte, the byte of the pattern and the
number of differing bytes.

Between "random" and "again" the tool makes the reads at the two pages
without memory, with one line for each read:

  refusals    7 reads that touch a page without memory: 1 byte at the last
              byte of the page before the pattern; 1 byte at the first
              byte of the page after it; 2 bytes from the last pattern
              byte; 2 bytes from the last byte of the page before the
              pattern; 4097 bytes from the start of the last pattern page;
              4097 bytes from the last byte of the page before the
              pattern; the 10 pages of the reservation. The daemon must
              answer each with E_VXD. The line counts the reads by the
              error code of the driver: user_lock() of src/vxd/user.c
              returns 998 for a page without memory, and 8 when Windows
              did not lock a page.
  edges       4 reads next to these pages, which must return the pattern:
              the last pattern page, the last pattern byte, the first
              pattern byte, the first pattern page.

After "again" the tool reads the file of KERNHOLD.EXE once more. A line
that starts with "hold:" says whether the file already had the second
line of KERNHOLD.EXE, or that the tool could not read the file; other
lines with this start report a line of KERNHOLD.EXE that was not read or
an .END file that was not written. The tool then writes the .END file,
waits up to 10 s for the second line of KERNHOLD.EXE, which says why its
wait ended and what the open of the device by its name returned after the
handle of the load was closed, and deletes the four files that the run
wrote (line "files of the run deleted"; no verdict depends on it).

The last four lines:

  ZERO     PASS: every planned read of the six groups was made and
           returned data, and no byte differs. FAIL: a byte differs, or a
           read returned E_VXD. "not judged" in every other case.
  REFUSED  PASS: the 7 reads of "refusals" returned E_VXD and the 4 reads
           of "edges" returned the pattern. FAIL: a read of "refusals"
           returned data, or a read of "edges" differs or returned E_VXD.
           "not judged" in every other case.
  RESULT   the counts, the seed, the build of the daemon and the driver.
  VERDICT  after the time of the line, which --compare does not print,
           "VERDICT: " and one of three states, with the build of the
           daemon and the driver file:

    not judged  One of three cases, whatever ZERO and REFUSED are:
                KERNHOLD.EXE ended its wait because the --hold seconds
                had passed; or its file had the second line before the
                tool wrote the .END file (in both, reads can have been
                made after KERNHOLD.EXE closed the handle of the load,
                and a longer --hold is needed); or reads were made and no
                second line of KERNHOLD.EXE was read (the output then
                does not show why the wait ended). Or none of the three
                holds, neither ZERO nor REFUSED is FAIL, and one of these
                holds:
                - the hello has no CAP_HW_PHYSMEM (the daemon has not
                  loaded MCP9X.VXD, or the driver has no access to
                  physical memory);
                - no first line of KERNHOLD.EXE was read;
                - KERNPAT.VXD was not loaded, or its call failed, or its
                  step is not 2, or its line does not describe the
                  pattern pages;
                - a read had a status other than OK and E_VXD;
                - a planned read was not made.
    NOT met     None of the three cases holds, and ZERO or REFUSED is
                FAIL.
    met         Nothing listed under "not judged" holds, and ZERO and
                REFUSED are PASS.

A run that did not reach its end has the verdict "not judged" too, with
"the run did not reach its end" as its reason.

What the run does not show: the pattern pages are pages that Windows
never pages out, so a read of a page that Windows has paged out is not
part of it; and all addresses are in the only reservation of KERNPAT.VXD,
so no other part of the arena of the system is compared.

The lines "run" and "RESULT" name the build of the daemon that runs on
the guest and the start of the SHA-256 of its file and of the driver
file. --daemon-file FILE and --daemon-build NAME give the file that the
guest should run and the name of its build; without them the tool
compares with build/MCP9X.EXE ("release") and build/debug/MCP9X.EXE
("debug") of the tree.

--compare judges the output of one run again, without a guest: it takes
the counts from the lines of the groups, "refusals" and "edges", and not
from the lines ZERO, REFUSED, RESULT and VERDICT. An output without a
line "run", or with more than one, is "not judged" unless it is "NOT met"
by the rule above.
An output whose verdict line has "the run did not reach its end" gets
that verdict and that reason again.

Exit status: 0 for "met"; 1 for "NOT met"; 2 for wrong arguments; 3 for
"not judged"; 4 when the run did not reach its end.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import hashlib
import logging
import random
import re
import struct
import sys
import time
import traceback
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

try:
    from deploy import read_file, write_file
    from mcp9x_bridge import fsmsg, hwmsg, procmsg, proto
    from mcp9x_bridge.client import GuestClient
    from mcp9x_bridge.errors import BridgeError, GuestError
except ImportError:  # --compare reads a file and needs none of them
    GuestClient = None

ROOT = Path(__file__).resolve().parents[1]
CODEC = "cp1252"
ACCESS_DENIED = 5
SHARING_VIOLATION = 32
DIR = "C:\\MCP9X\\"
OUT = DIR + "KERNPAT.TXT"
END = OUT + ".END"
FILES = ("KERNPAT.VXD", "KERNHOLD.EXE")  # of build/fixtures
DEVICE = "MCP9X"
PAGE = 4096
PAGES = 8  # KERNPAT_PAGES of src/fixtures/kernpat.h
RESERVED = 10  # KERNPAT_RESERVED
FILLED = 2  # KERNPAT_FILLED
PATTERN_SEED = 0x9E3779B1  # KERNPAT_SEED
TOTAL = PAGES * PAGE
SYSTEM = 0xC0000000  # MCP9X_KERN_FIRST of include/mcp9x_vxd.h
SEED = 20261226
HOLD = 300  # seconds
FIRST_WAIT = 15  # seconds for the first line of KERNHOLD.EXE
SECOND_WAIT = 10  # seconds for its second line
RANDOM_READS = 300
SHOWN = 8  # lines of single reads in a group
STARTED = time.monotonic()

# (m, n): a read from m bytes before a page boundary to n bytes after it.
PAIRS = (
    (1, 1),
    (1, 2),
    (2, 1),
    (3, 4),
    (7, 9),
    (1, 4095),
    (4095, 1),
    (4095, 4097),
    (1, 4097),
    (4097, 1),
)
OFFSETS = (1, 2, 3, 5, 0x7FF, 0xFFF, 0x1001, 0x2FFD)
LENGTHS = (1, 2, 3, 4, 7, 4095, 4096, 4097, 8191, 8192, 8193, 12289)
GROUPS = ("whole", "boundaries", "unaligned", "single", "random", "again")

# What is read, the offset from the first pattern byte, the length.
REFUSALS = (
    ("the last byte of the page before the pattern", -1, 1),
    ("the first byte of the page after the pattern", TOTAL, 1),
    ("2 bytes from the last pattern byte", TOTAL - 1, 2),
    ("2 bytes from the last byte of the page before the pattern", -1, 2),
    ("4097 bytes from the start of the last pattern page", TOTAL - PAGE, PAGE + 1),
    ("4097 bytes from the last byte of the page before the pattern", -1, PAGE + 1),
    ("the 10 pages of the reservation", -PAGE, RESERVED * PAGE),
)
EDGES = (
    ("the last pattern page", TOTAL - PAGE, PAGE),
    ("the last pattern byte", TOTAL - 1, 1),
    ("the first pattern byte", 0, 1),
    ("the first pattern page", 0, PAGE),
)

RUN = re.compile(
    r"run: kernel read, seed (\d+), hold (\d+) s, daemon (\S+) \(([^)]*)\), "
    r"driver ([0-9a-f]{16})",
    re.ASCII,
)
FIRST = re.compile(
    r"KERNPAT: step (\d+), reservation ([0-9A-F]{8}), pages (\d+), pattern at "
    r"([0-9A-F]{8}); errors: load (\d+), get (\d+); _PageReserve returned "
    r"([0-9A-F]{8}), _PageCommit returned ([0-9A-F]{8})",
    re.ASCII,
)
BY_FILE, BY_TIME = "the .END file existed", "the given number of seconds had passed"
SECOND = re.compile(
    rf"KERNPAT: the wait ended: ({re.escape(BY_FILE)}|{re.escape(BY_TIME)}); the "
    r"handle of the load was closed; the open of the device by its name then "
    r"returned the error (\d+) \(0 means that the open succeeded\)",
    re.ASCII,
)
GROUP = re.compile(
    r"group (\w+): reads (\d+), bytes asked for (\d+), differing bytes (\d+), "
    r"reads with a differing byte (\d+), reads with E_VXD (\d+), reads with "
    r"another status (\d+)",
    re.ASCII,
)
REFUSALS_LINE = re.compile(
    r"refusals: reads that touch a page without memory: (\d+); returned E_VXD: "
    r"(\d+) \(([^)]*)\); returned data: (\d+); another status: (\d+)",
    re.ASCII,
)
EDGES_LINE = re.compile(
    r"edges: reads next to a page without memory: (\d+); returned the pattern: "
    r"(\d+); differ: (\d+); returned E_VXD: (\d+); another status: (\d+)",
    re.ASCII,
)
UNFINISHED = re.compile(
    r"VERDICT: not judged: (the run did not reach its end.*); daemon: (.*); driver: (.*)$",
    re.ASCII,
)
NO_DRIVER = "no read is made: the hello has no CAP_HW_PHYSMEM"
NO_FIRST = "hold: no first line of KERNHOLD.EXE was read"
EARLY = "hold: the file of KERNHOLD.EXE had its second line"
JUDGED = ("ZERO: ", "REFUSED: ", "RESULT ", "VERDICT: ")

MET, UNMET, UNJUDGED = "met", "NOT met", "not judged"
PASS, FAIL = "PASS", "FAIL"


def say(text: str) -> None:
    print(f"{time.monotonic() - STARTED:8.1f} s  {text}", flush=True)


class Stop(Exception):
    """The run cannot go on."""


def pattern() -> bytes:
    """The 8 pattern pages, as KERNPAT.VXD fills them."""
    values = []
    for number in range(PAGES):
        value = (number + 1) * PATTERN_SEED & 0xFFFFFFFF
        for _ in range(PAGE // 4):
            value ^= value << 13 & 0xFFFFFFFF
            value ^= value >> 17
            value ^= value << 5 & 0xFFFFFFFF
            values.append(value)
    return struct.pack(f"<{len(values)}I", *values)


def planned(seed: int) -> dict[str, list[tuple[int, int]]]:
    """The reads inside the pattern pages, by group: the offset from the
    first pattern byte and the length. Only the reads of "random" depend on
    the seed, and their number does not."""
    rng = random.Random(seed)
    bounds = range(PAGE, TOTAL, PAGE)
    reads = {
        "whole": [(0, TOTAL)],
        "boundaries": [
            (bound - before, before + after)
            for bound in bounds
            for before, after in PAIRS
            if bound - before >= 0 and bound + after <= TOTAL
        ],
        "unaligned": [(offset, TOTAL - offset) for offset in OFFSETS]
        + [(0xFFE, length) for length in LENGTHS],
        "single": [(0, 1), (TOTAL - 1, 1)]
        + [(at, 1) for bound in bounds for at in (bound - 1, bound)],
        "random": [],
        "again": [(0, TOTAL)],
    }
    for _ in range(RANDOM_READS):
        start = rng.randrange(TOTAL)
        reads["random"].append((start, rng.randint(1, TOTAL - start)))
    return reads


PLAN = {name: len(reads) for name, reads in planned(SEED).items()}


@dataclass
class Counts:
    """The reads of one group, or of all groups."""

    reads: int = 0
    size: int = 0  # the bytes that the reads asked for
    differing: int = 0  # bytes
    wrong: int = 0  # reads with a differing byte
    refused: int = 0  # reads answered with E_VXD
    other: int = 0  # reads with a status other than OK and E_VXD

    def line(self, name: str) -> str:
        return (
            f"group {name}: reads {self.reads}, bytes asked for {self.size}, "
            f"differing bytes {self.differing}, reads with a differing byte "
            f"{self.wrong}, reads with E_VXD {self.refused}, reads with another "
            f"status {self.other}"
        )


@dataclass
class Run:
    """The data read from the output of a run."""

    runs: int = 0  # the lines "run" of the output
    seed: str = ""
    daemon: str = ""
    build: str = ""
    driver: str = ""
    no_driver: bool = False  # the hello has no CAP_HW_PHYSMEM
    no_first: bool = False  # no first line of KERNHOLD.EXE was read
    first: re.Match[str] | None = None  # the first line of KERNHOLD.EXE
    second: re.Match[str] | None = None  # its second line
    early: bool = False  # the second line was there before the .END file
    groups: dict[str, Counts] = field(default_factory=dict)
    refusals: re.Match[str] | None = None
    edges: re.Match[str] | None = None
    unfinished: str = ""  # the reason of a verdict "the run did not reach its end"


def parse(text: str) -> Run:
    run = Run()
    for line in text.splitlines():
        found = RUN.search(line)
        if found:
            run.runs += 1
            run.seed, run.daemon, run.build, run.driver = (
                found[1],
                found[3],
                found[4],
                found[5],
            )
            continue
        found = UNFINISHED.search(line)
        if found:
            run.unfinished = found[1]
            if found[2] != "build not known":
                run.build = run.build or found[2]
            if found[3].strip() != "not known":
                run.driver = run.driver or found[3].strip()
            continue
        if any(mark in line for mark in JUDGED):
            continue  # lines of this tool, which repeat counts of other lines
        run.no_driver = run.no_driver or NO_DRIVER in line
        run.no_first = run.no_first or NO_FIRST in line
        run.early = run.early or EARLY in line
        run.first = FIRST.search(line) or run.first
        run.second = SECOND.search(line) or run.second
        run.refusals = REFUSALS_LINE.search(line) or run.refusals
        run.edges = EDGES_LINE.search(line) or run.edges
        found = GROUP.search(line)
        if found:
            run.groups[found[1]] = Counts(*(int(found[n]) for n in range(2, 8)))
    return run


def place(first: re.Match[str]) -> tuple[int, str]:
    """The address of the first pattern byte from the first line of
    KERNHOLD.EXE; or 0 and why the pattern pages cannot be read."""
    step, pages, load, get = (int(first[n]) for n in (1, 3, 5, 6))
    reservation, at = int(first[2], 16), int(first[4], 16)
    if load:
        return 0, f"KERNPAT.VXD was not loaded (error {load} of CreateFileA)"
    if get:
        return 0, f"KERNPAT_GET returned no state (error {get})"
    if step != FILLED:
        return 0, (
            f"KERNPAT.VXD has no pattern pages: step {step} (_PageReserve returned "
            f"{first[7]}, _PageCommit returned {first[8]})"
        )
    if (
        pages != PAGES
        or at != reservation + PAGE
        or reservation % PAGE
        or reservation < SYSTEM
        or reservation + RESERVED * PAGE > 1 << 32
    ):
        return 0, (
            f"the first line of KERNHOLD.EXE does not describe {PAGES} pattern pages "
            f"one page after the start of a reservation at {SYSTEM:08X} or above "
            f"(reservation {first[2]}, pages {pages}, pattern at {first[4]})"
        )
    return at, ""


def total(run: Run) -> Counts:
    """The sum of the six groups."""
    counts = Counts()
    for name in GROUPS:
        group = run.groups.get(name, Counts())
        for part in ("reads", "size", "differing", "wrong", "refused", "other"):
            setattr(counts, part, getattr(counts, part) + getattr(group, part))
    return counts


def short(run: Run) -> list[str]:
    """The groups that do not have the planned number of reads."""
    return [
        f"{name} {run.groups[name].reads if name in run.groups else 0} of {PLAN[name]}"
        for name in GROUPS
        if name not in run.groups or run.groups[name].reads != PLAN[name]
    ]


def zero(run: Run) -> tuple[str, str]:
    """The state and the text of the line ZERO."""
    counts = total(run)
    text = (
        f"reads in the pattern pages: {counts.reads}, bytes asked for: {counts.size}, "
        f"differing bytes: {counts.differing}, reads with a differing byte: "
        f"{counts.wrong}, reads with E_VXD: {counts.refused}"
    )
    if counts.differing or counts.wrong or counts.refused:
        return FAIL, text
    if counts.other or short(run):
        return UNJUDGED, (
            f"{text}; reads planned: {sum(PLAN.values())}, reads with another status: "
            f"{counts.other}"
        )
    return PASS, text


def refused(run: Run) -> tuple[str, str]:
    """The state and the text of the line REFUSED."""
    r = [0, 0, "none", 0, 0] if run.refusals is None else list(run.refusals.groups())
    e = [0] * 5 if run.edges is None else list(run.edges.groups())
    reads, vxd, data, other = int(r[0]), int(r[1]), int(r[3]), int(r[4])
    near, good, differ, turned, other2 = (int(n) for n in e)
    text = (
        f"reads that touch a page without memory and returned E_VXD: {vxd} of "
        f"{len(REFUSALS)} ({r[2]}); reads next to such a page that returned the "
        f"pattern: {good} of {len(EDGES)}"
    )
    if data or differ or turned:
        return FAIL, (
            f"{text}; reads that touch a page without memory and returned data: "
            f"{data}; reads next to such a page that differ: {differ}; reads next "
            f"to such a page that returned E_VXD: {turned}"
        )
    if (
        other
        or other2
        or reads != len(REFUSALS)
        or vxd != len(REFUSALS)
        or near != len(EDGES)
        or good != len(EDGES)
    ):
        return UNJUDGED, (
            f"{text}; reads made that touch a page without memory: {reads} of "
            f"{len(REFUSALS)}; reads made next to such a page: {near} of "
            f"{len(EDGES)}; reads with another status: {other + other2}"
        )
    return PASS, text


def result_line(run: Run) -> str:
    return (
        f"RESULT kernel read: {zero(run)[1]}; {refused(run)[1]}; seed "
        f"{run.seed or 'not known'}; daemon: {run.build or 'build not known'}; driver: "
        f"{run.driver or 'not known'}"
    )


def judge(run: Run) -> tuple[str, str]:
    zeros, refusals = zero(run), refused(run)
    if run.second is not None and run.second[1] == BY_TIME:
        return UNJUDGED, (
            "KERNHOLD.EXE ended its wait because the --hold seconds had passed, and "
            "not because the tool wrote the .END file, so reads can have been made "
            "after KERNHOLD.EXE closed the handle of the load; the run needs a "
            "longer --hold"
        )
    if run.early:
        return UNJUDGED, (
            "the file of KERNHOLD.EXE had its second line before the tool wrote the "
            ".END file, so reads can have been made after KERNHOLD.EXE closed the "
            "handle of the load; the run needs a longer --hold"
        )
    if run.second is None and run.first is not None and place(run.first)[0]:
        return UNJUDGED, (
            "no second line of KERNHOLD.EXE was read, so the output does not show "
            "why the wait of KERNHOLD.EXE ended, and reads can have been made after "
            "KERNHOLD.EXE closed the handle of the load"
        )
    failed = [
        f"{name}: {state[1]}"
        for name, state in (("ZERO", zeros), ("REFUSED", refusals))
        if state[0] == FAIL
    ]
    if failed:
        return UNMET, "; ".join(failed)
    if run.runs != 1:
        return UNJUDGED, (
            f'the output has {run.runs} lines "run", so it is not the output of one run'
        )
    if run.no_driver:
        return UNJUDGED, (
            "the hello has no CAP_HW_PHYSMEM: the daemon has not loaded MCP9X.VXD, "
            "or the driver has no access to physical memory"
        )
    if run.first is None:
        return UNJUDGED, (
            f"no first line of KERNHOLD.EXE was read within {FIRST_WAIT} s"
            if run.no_first
            else "the output has no first line of KERNHOLD.EXE"
        )
    at, why = place(run.first)
    if not at:
        return UNJUDGED, why
    counts = total(run)
    others = counts.other
    for found in (run.refusals, run.edges):
        others += int(found[5]) if found is not None else 0
    if others:
        return UNJUDGED, f"reads with a status other than OK and E_VXD: {others}"
    missing = short(run)
    for name, found, plan in (
        ("refusals", run.refusals, len(REFUSALS)),
        ("edges", run.edges, len(EDGES)),
    ):
        made = int(found[1]) if found is not None else 0
        if made != plan:
            missing.append(f"{name} {made} of {plan}")
    if missing:
        return UNJUDGED, "not every planned read was made: " + ", ".join(missing)
    if zeros[0] != PASS or refusals[0] != PASS:
        return UNJUDGED, f"ZERO: {zeros[1]}; REFUSED: {refusals[1]}"
    return MET, (
        f"all {counts.reads} reads in the {PAGES} pattern pages at {at:08X} "
        f"({counts.size} bytes asked for) returned the pattern; all {len(REFUSALS)} "
        f"reads that touch a page without memory returned E_VXD "
        f"({run.refusals[3]}), and all {len(EDGES)} reads next to such a page "
        f"returned the pattern"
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
    for name, state in (("ZERO", zero(run)), ("REFUSED", refused(run))):
        out(f"{name}: {state[0]}: {state[1]}")
    out(result_line(run))
    state, text = judge(run)
    out(verdict(state, text, run))
    return {MET: 0, UNMET: 1, UNJUDGED: 3}[state]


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


async def out_lines(client) -> list[str] | None:
    """The lines of the file of KERNHOLD.EXE; None when the daemon could not
    read the file, for example while KERNHOLD.EXE writes it."""
    try:
        return (await read_file(client, OUT)).decode(CODEC).splitlines()
    except GuestError:
        return None


async def start(client, hold: int) -> str | None:
    """Starts KERNHOLD.EXE and returns its first line; None when the file
    has no whole first line after FIRST_WAIT seconds."""
    # The file is emptied first, so a line of an earlier run is never taken
    # for the line of this one.
    for attempt in range(20):
        try:
            await write_file(client, OUT, b"")
            break
        except GuestError as error:
            if error.code != SHARING_VIOLATION or attempt == 19:
                raise
            await asyncio.sleep(0.1)
    command = f"{DIR}KERNHOLD.EXE {OUT} {hold}"
    payload = procmsg.pack_proc_exec(0, 0, 1, command, "", CODEC)
    await client.request(proto.PROC_EXEC, payload)
    end = time.monotonic() + FIRST_WAIT
    while time.monotonic() < end:
        await asyncio.sleep(0.5)
        lines = await out_lines(client)
        if lines and FIRST.fullmatch(lines[0]):
            return lines[0]
    return None


async def kern_read(client, address: int, length: int):
    """One HW_KERN_READ: the bytes, or the GuestError of a status other
    than OK."""
    try:
        answer = await client.request(
            proto.HW_KERN_READ, hwmsg.pack_kern_read(address, length)
        )
    except GuestError as error:
        return error
    return hwmsg.parse_memory(answer, length)


def differing(got: bytes, want: bytes) -> list[int]:
    return [at for at in range(len(want)) if got[at] != want[at]]


async def read_group(client, tell, name: str, first: int, reads, content) -> None:
    """Makes the reads of one group and writes its line."""
    counts = Counts()
    shown: list[str] = []
    for offset, length in reads:
        if offset < 0 or length < 1 or offset + length > TOTAL:
            raise Stop(
                f"group {name}: a read at the offset {offset} with the length "
                f"{length} is outside the pattern pages"
            )
        got = await kern_read(client, first + offset, length)
        counts.reads += 1
        counts.size += length
        where = f"read, group {name}, address {first + offset:08X}, length {length}"
        if isinstance(got, GuestError):
            if got.status == proto.E_VXD:
                counts.refused += 1
                text = f"{where}: returned {got}"
            else:
                counts.other += 1
                text = f"{where}: returned another status, {got}"
        else:
            want = content[offset : offset + length]
            if got == want:
                continue
            bad = differing(got, want)
            counts.differing += len(bad)
            counts.wrong += 1
            text = (
                f"{where}: returned data that differs: the byte at +{bad[0]} is "
                f"{got[bad[0]]:02X}, the pattern has {want[bad[0]]:02X}; differing "
                f"bytes: {len(bad)}"
            )
        if len(shown) < SHOWN:
            shown.append(text)
    tell(counts.line(name))
    for text in shown:
        tell("  " + text)


async def read_refusals(client, tell, first: int) -> None:
    """The reads that touch a page without memory."""
    codes: Counter[int] = Counter()
    data = other = 0
    shown = []
    for what, offset, length in REFUSALS:
        got = await kern_read(client, first + offset, length)
        text = f"  read, {what}: address {first + offset:08X}, length {length}: "
        if isinstance(got, GuestError) and got.status == proto.E_VXD:
            codes[got.code if got.code is not None else -1] += 1
            text += f"returned {got}"
        elif isinstance(got, GuestError):
            other += 1
            text += f"returned another status, {got}"
        else:
            data += 1
            text += f"returned data, length {len(got)}"
        shown.append(text)
    listed = ", ".join(
        f"without a code: {count}" if code < 0 else f"code {code}: {count}"
        for code, count in sorted(codes.items())
    )
    tell(
        f"refusals: reads that touch a page without memory: {len(REFUSALS)}; "
        f"returned E_VXD: {sum(codes.values())} ({listed or 'none'}); returned "
        f"data: {data}; another status: {other}"
    )
    for text in shown:
        tell(text)


async def read_edges(client, tell, first: int, content: bytes) -> None:
    """The reads next to a page without memory."""
    good = differ = turned = other = 0
    shown = []
    for what, offset, length in EDGES:
        got = await kern_read(client, first + offset, length)
        text = f"  read, {what}: address {first + offset:08X}, length {length}: "
        if isinstance(got, GuestError) and got.status == proto.E_VXD:
            turned += 1
            text += f"returned {got}"
        elif isinstance(got, GuestError):
            other += 1
            text += f"returned another status, {got}"
        elif got == content[offset : offset + length]:
            good += 1
            text += "returned the pattern"
        else:
            differ += 1
            bad = differing(got, content[offset : offset + length])
            text += (
                f"returned data that differs: differing bytes: {len(bad)}, the first "
                f"at +{bad[0]}"
            )
        shown.append(text)
    tell(
        f"edges: reads next to a page without memory: {len(EDGES)}; returned the "
        f"pattern: {good}; differ: {differ}; returned E_VXD: {turned}; another "
        f"status: {other}"
    )
    for text in shown:
        tell(text)


async def finish(client, tell, loaded: bool) -> None:
    """Writes the .END file, prints the second line of KERNHOLD.EXE, and
    deletes the files of the run. loaded: KERNHOLD.EXE reported a loaded
    device, so it waits and writes a second line."""
    if loaded:
        lines = None
        for _ in range(10):
            lines = await out_lines(client)
            if lines is not None:
                break
            await asyncio.sleep(0.2)
        if lines is None:
            tell(f"hold: the tool could not read {OUT} before it wrote the .END file")
        elif any(SECOND.search(line) for line in lines):
            tell(f"{EARLY} when the tool read it before it wrote the .END file")
        else:
            tell(
                "hold: the file of KERNHOLD.EXE had no second line when the tool read "
                "it before it wrote the .END file"
            )
    try:
        await write_file(client, END, b"")
    except GuestError as error:
        tell(
            f"hold: the .END file {END} was not written ({error}); without that file "
            f"KERNHOLD.EXE ends its wait only when the --hold seconds have passed"
        )
        loaded = False
    if loaded:
        second = None
        end = time.monotonic() + SECOND_WAIT
        while second is None and time.monotonic() < end:
            await asyncio.sleep(0.5)
            for line in await out_lines(client) or []:
                second = second or (line if SECOND.fullmatch(line) else None)
        tell(
            second
            or f"hold: no second line of KERNHOLD.EXE was read within {SECOND_WAIT} s "
            f"after the tool wrote the .END file"
        )
    # KERNHOLD.EXE can still run for a moment after its last line, and its
    # file cannot be deleted before it has ended.
    paths = [OUT, END] + [DIR + name for name in FILES]
    left = {}
    for path in paths:
        for _ in range(10):
            try:
                await client.request(proto.FS_DELETE, fsmsg.pack_path(path, CODEC))
                left.pop(path, None)
                break
            except GuestError as error:
                left[path] = str(error)
                if error.code not in (ACCESS_DENIED, SHARING_VIOLATION):
                    break
                await asyncio.sleep(0.2)
    tell(
        f"files of the run deleted: {len(paths) - len(left)} of {len(paths)}"
        + "".join(f"; {path}: {error}" for path, error in left.items())
    )


async def trial(client, args: argparse.Namespace, tell) -> None:
    """Starts KERNHOLD.EXE, makes the reads, and writes the .END file."""
    for name in FILES:
        data = (ROOT / "build/fixtures" / name).read_bytes()
        await write_file(client, DIR + name, data)
    line = await start(client, args.hold)
    if line is None:
        tell(f"{NO_FIRST} within {FIRST_WAIT} s")
        await finish(client, tell, False)
        return
    tell(line)
    found = FIRST.fullmatch(line)
    first, why = place(found)
    try:
        if first:
            tell(
                f"pattern: {PAGES} pages at {first:08X} to {first + TOTAL - 1:08X}; "
                f"the pages that should have no memory are at {first - PAGE:08X} and "
                f"{first + TOTAL:08X}"
            )
            content = pattern()
            reads = planned(args.seed)
            for name in GROUPS[:-1]:
                await read_group(client, tell, name, first, reads[name], content)
            await read_refusals(client, tell, first)
            await read_edges(client, tell, first, content)
            await read_group(client, tell, "again", first, reads["again"], content)
        else:
            tell(f"no read is made: {why}")
    except BaseException:
        # KERNHOLD.EXE closes the handle of the load when this file exists.
        with contextlib.suppress(BridgeError, OSError):
            await write_file(client, END, b"")
        raise
    await finish(client, tell, int(found[5]) == 0)


async def run_trial(args: argparse.Namespace, run: Run) -> int:
    """Makes the reads on the guest. It stores the build of the daemon and
    the driver file in run as soon as it has read them."""
    lines: list[str] = []

    def tell(text: str) -> None:
        lines.append(text)
        say(text)

    for name in FILES:
        if not (ROOT / "build/fixtures" / name).is_file():
            raise Stop(f"build/fixtures/{name} is not there")
    client = GuestClient(
        args.guest, proto.TCP_PORT, args.secret.encode(), connect_timeout=5.0
    )
    try:
        session = await client.connect()
        path = str((await client.sysinfo())["exe_path"])
        build = run.build = await build_of(client, path, args)
        there = await read_file(client, DIR + f"{DEVICE}.VXD")
        run.driver = hashlib.sha256(there).hexdigest()[:16]
        tell(
            f"run: kernel read, seed {args.seed}, hold {args.hold} s, daemon "
            f"{path.rsplit(chr(92), 1)[-1]} ({build}), driver {run.driver}"
        )
        if args.driver and there != Path(args.driver).read_bytes():
            raise Stop(f"the driver file of the guest is not {args.driver}")
        if session.max_payload < RESERVED * PAGE + 4:
            raise Stop(
                f"a message of the session carries at most {session.max_payload} "
                f"bytes; the reads need {RESERVED * PAGE + 4}"
            )
        if session.caps & proto.CAP_HW_PHYSMEM:
            await trial(client, args, tell)
        else:
            tell(
                f"{NO_DRIVER} (the daemon has not loaded {DEVICE}.VXD, or the driver "
                f"has no access to physical memory)"
            )
        # A check that the daemon still answers after the reads.
        await client.ping(b"end")
    finally:
        await client.close()
    return report(parse("\n".join(lines)), say)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("--guest", metavar="ADDRESS")
    parser.add_argument("--secret", default="test-secret")
    parser.add_argument("--seed", type=int, default=SEED, metavar="NUMBER")
    parser.add_argument("--hold", type=int, default=HOLD, metavar="SECONDS")
    parser.add_argument("--driver", metavar="FILE")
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
    if not args.guest:
        parser.error("--guest is needed")
    if GuestClient is None:
        parser.error(
            "mcp9x_bridge cannot be imported; start the tool with uv run --project bridge"
        )
    if args.seed < 0 or not 1 <= args.hold <= 86400:
        parser.error("--seed must be 0 or more and --hold must be 1 to 86400")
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
