#!/usr/bin/env python3
"""Compares the memory commands of the driver with the memory of the emulator.

    ~/sw/86box/tools/vmnet.sh exec uv run --project bridge python \\
        tools/physmem_run.py --guest ADDRESS --vm VM

The guest runs a daemon with Driver=1 and PhysMem=1 that has loaded the
driver. The emulator is asked through its automation socket, so its answers
do not depend on Windows (PLAN.md 4.2.2). Each command of that socket sees
the machine at the end of a quantum of 1 ms, so a read of the emulator is
the memory of one moment.

The verdict of a run is made of zero lines only. A zero line is a count of
differences that must be 0, without any tolerance:

1. with the test build of the driver (--gate): the bytes of all RAM that
   differ from the emulator at the moment at which the driver copied them
   (step 1), and those of the random ranges of step 2 when that step runs;
2. with the driver of the product: the bytes of the two ROM areas that
   differ in the reads of step 2;
3. with the driver of the product: the reads of the held pattern pages of
   step 3 that differ from the pattern.

At its end the tool prints one line for each zero line of the build: PASS,
FAIL, or NOT JUDGED when the step of the line did not run or did not read
enough. The comparison of memory that Windows uses during the run (the
"sandwich" of the steps 1 and 2 with the driver of the product, and the
answers of step 4) is printed as statistics and has no limit: a right driver
has differences there, and their number does not tell a right driver from a
wrong one. The other checks of the steps are named below; each prints "as
expected" or "NOT AS EXPECTED".

Steps:

1. All RAM, without the flag for device memory, in blocks of 64 KB.
   Checks: at least 90 % of the RAM is read, no page of the memory of cards
   and no page above the RAM is read, and FEE00000h and FFFF0000h are
   refused.
   Statistics with the driver of the product: a read of the driver, a read
   of the emulator, a second read of the driver. A byte is "live" when the
   two reads of the driver differ, and "apart" when they agree and the
   emulator has another value. A block with bytes apart gets up to four
   more rounds, unless more than a window of it is apart. Windows gives
   some memory other values for the time of a call than between the
   calls, and the request writes into memory that it reads
   (its stacks, the buffers of the network, the buffer of the driver); such
   bytes are apart in every round. The tool prints the live bytes and the
   bytes apart with their pages, linear addresses and classes. Each page
   gets a class from the page tables: the first 4 MB, the private arena of
   the daemon, the shared arena, the arena of the system, a page table, or
   no address. The private arena in the tables is that of the process that
   runs when the emulator is asked, and after an answer of the daemon that
   is another process. The tool therefore sends the daemon a ping with
   random bytes and finds the pages that hold these bytes in the memory of
   the emulator. Then it reads the page directory several times while the
   daemon works on reads of 64 KB, and uses the directory in which one of
   these pages is in the private arena: only the worker of the daemon has
   them there (the supervisor is the same program, so the image of the
   program does not tell the two apart). One class does not come from the
   tables: a page that holds bytes of the answer after the answer was sent,
   at another place than its own. The daemon frees the buffer of an answer
   after each request, so these pages often have no address when the tables
   are read.
2. 200 ranges with random addresses and lengths, with the same statistics.
   Check: the driver refuses at most 10 of them (not every page of the RAM
   is known to the memory manager of Windows). Then the areas of the ROMs,
   C0000h (32 KB, with the flag for device memory) and F0000h (64 KB),
   ROM_READS times each, every read after a read of another address: the
   bytes that differ from the emulator are zero line 2. Checks: the
   emulator has the same bytes in both areas after the reads, and C0000h is
   refused without the flag.
3. MEMHOLD.EXE holds HOLD_PAGES pages; from byte 16 of a page on no two of
   them have the same 32-bit value at the same offset. The tool finds
   them in the memory of the emulator, writes ranges into the first
   WRITE_PAGES of them through the daemon and compares them with the
   emulator. Then it reads ranges of
   1 byte to 64 KB that begin and end anywhere inside runs of pages that
   are adjacent in physical memory, each after a read of another address.
   The window of the driver has 4 pages, so a long range is copied in
   several parts. The reads that differ from the pattern are zero line 3;
   the line is judged when there were at least 500 reads, 50 of them longer
   than two windows and 100 that began inside a page. Checks: every page is
   in the RAM once, the emulator and the daemon have the written bytes, no
   read met a page that had moved, the emulator has the pattern in every
   page after the reads, and the file in which MEMHOLD.EXE saves the first
   pages at its end has the written bytes.
4. The command for the memory of the system: 64 bytes at each of 400 random
   linear addresses of the arena of the system. The tool translates the
   addresses with the page tables, which it reads from the emulator, and
   reads the bytes from the emulator before the call. Check: more than 100
   answers equal these bytes. Statistics: the answers that differ although
   the emulator has the same bytes after the call ("apart"); such a place
   is read five more times and sampled with and without running calls.
5. Repetition: many reads of 256 bytes at F0000h. Checks: each returns the
   same as the first one, and the median time of the last tenth of the
   reads is less than twice that of the first tenth plus 1 ms.

With --gate the guest has a test build of the driver (MCP9X_VXD_GATE,
src/vxd/mem.c). That driver waits with the interrupts off after the copy
of each part of a read. The tool finds the waiting thread by the mark in
EAX, reads the part from the emulator and lets the driver go on. In the
steps 1 and 2 every byte of an answer must then equal the byte of the
emulator at the moment of the copy; no byte is excepted (zero line 1). The
pages of the driver's own buffer are read one at a time: in a part of
several pages the copy would overwrite its own source. So are the page
tables that map the window and that buffer: the processor sets bits in
their entries while it copies the pages after them. The reads of the ROM
areas and of the held pages are checks of this build, with 100 reads of
held pages or more. The steps 4 and 5 do not run.

While the driver waits, the tool also learns which memory the call itself
uses: the stack of Ring 0 (ESP), the buffer and the data of the driver, the
page tables of the window and of the buffer, and the buffer of the daemon
that gets the answer. After each answer it reads the block from the emulator
once more. A byte that the driver copied as the emulator had it, and that
has another value after the answer, was changed by the guest after the copy;
the tool counts these bytes by page and by class.

The daemon reads one byte at F0000h through the driver when it starts
(src/daemon/driver.c), before it listens. A test build waits there too.
With --gate --start-gate the tool only waits for that read, lets the driver
go on and ends; it does not connect to the daemon.

The exit status is 0 when every zero line of the build has PASS and every
check was as expected, 1 when a zero line has FAIL or a check was not as
expected, and otherwise 2: a zero line was not judged.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import random
import struct
import sys
import time
from collections import Counter
from pathlib import Path

import vmctl
from deploy import read_file, write_file
from mcp9x_bridge import hwmsg, procmsg, proto
from mcp9x_bridge.client import GuestClient
from mcp9x_bridge.errors import GuestError

ROOT = Path(__file__).resolve().parents[1]
CODEC = "cp1252"
PAGE = 4096
BLOCK = 0x10000
# The window of the driver (WINDOW_PAGES in src/vxd/mem.c).
WINDOW = 4 * PAGE
CARDS = 0xC0000
BIOS = 0xF0000
# The VMM has its code from this linear address on.
KERNEL = 0xC0001000
# Windows maps the page tables of the current process to linear addresses from
# FF800000h on. These are the pages with the tables for 4 MB to 2 GB, and the
# page directory. When the emulator is asked, another process than the daemon
# can be the current one, and it has other tables there.
PROCESS_TABLES = {*range(0xFF801, 0xFFA00), 0xFFBFE}
# Linear page numbers: the end of the first 4 MB (memory of the virtual machine
# of the system), of the private arena of a process and of the shared arena,
# and the first page at which Windows maps the page tables.
LOW_END = 0x400
PRIVATE_END = 0x80000
SHARED_END = 0xC0000
TABLES = 0xFF800
# look() sends this many reads of 64 KB and reads the page directory LOOK_READS
# times during each, to meet the worker of the daemon as the current process.
# MARKER is the length of the random bytes that mark the worker. A later
# request can overwrite the start of these bytes in the memory of the daemon,
# so the tool searches for the bytes from MARKER_SKIP on.
LOOKS = 24
LOOK_READS = 3
MARKER = 48
MARKER_SKIP = 16
# A page holds bytes of an answer when PROBE bytes from one of these offsets
# are in the answer at another place, and the bytes have at least PROBE_KINDS
# different values (not a run of zeros). A page with fewer values counts too
# when it equals another whole page of the answer and is not one value only.
PROBE = 64
PROBE_OFFSETS = (256, 896, 1536, 2176, 2816, 3456)
PROBE_KINDS = 16
# PAGES and SAVED of src/fixtures/memhold.c.
HOLD_PAGES = 1024
WRITE_PAGES = 20
# MEMHOLD.EXE runs this much longer than the reads of step 3, on the clock of
# the guest: the tool needs the time to find the pages and to write.
HOLD_MARGIN = 40
ROUNDS = 5
ROM_READS = 50
# The zero lines: the build that has the line, what the line counts, and the
# parts that a run must have read for a verdict on the line.
ZERO_LINES = {
    1: (True, "test build, the answers against the emulator at the moment of the copy", ("all RAM",)),
    2: (False, "driver of the product, the areas of the ROMs", ("000C0000", "000F0000")),
    3: (False, "driver of the product, the held pattern pages", ("held pages",)),
}
# The lengths of the reads of step 3; a random length is added to the choice.
HELD_LENGTHS = (1, 2, 3, 4, 100, PAGE - 1, PAGE, PAGE + 1, 2 * PAGE)
HELD_LENGTHS += (WINDOW - 1, WINDOW, WINDOW + 1, 2 * WINDOW - 1, 2 * WINDOW + 1)
HELD_LENGTHS += (3 * WINDOW, 3 * WINDOW + 1, BLOCK - 1, BLOCK)
# The value that gate_wait() of src/vxd/mem.c puts into EAX while a test build
# waits.
GATE_MARK = 0x4D395847
GATE_SECONDS = 20.0
# --start-gate waits this long for the read that the daemon makes at its start.
START_SECONDS = 240.0
# Windows 95 enters the suspend state of its power management after 7 to 10
# minutes without a key or the mouse, and the daemon then does not answer. The
# tool presses Shift this often (seconds), between two calls of the driver.
KEY_SECONDS = 120.0
# sample() reads a place SAMPLES times to see its values with and without
# running calls. OTHER is the address of the RAM that those calls read.
SAMPLES = 400
OTHER = 0x00200000
STARTED = time.monotonic()


def say(text: str) -> None:
    print(f"{time.monotonic() - STARTED:7.1f} s  {text}", flush=True)


def ranges(pages: list[int]) -> str:
    """Page numbers as address ranges."""
    parts = []
    first = last = -2
    for page in [*pages, -1]:
        if page == last + 1:
            last = page
            continue
        if first >= 0:
            parts.append(f"{first * PAGE:08X}-{last * PAGE + PAGE - 1:08X}")
        first = last = page
    return ", ".join(parts) or "none"


def pattern(number: int) -> bytes:
    """Page `number` of MEMHOLD.EXE, as the program fills it."""
    value = (number + 1) * 0x9E3779B1 & 0xFFFFFFFF
    values = []
    for _ in range(PAGE // 4 - 4):
        value ^= value << 13 & 0xFFFFFFFF
        value ^= value >> 17
        value ^= value << 5 & 0xFFFFFFFF
        values.append(value)
    text = f"MCP9X-HOLD-{number:04d}".encode() + b"\0"
    return text + struct.pack(f"<{len(values)}I", *values)


def differing(one: bytes, other: bytes) -> list[int]:
    """The offsets at which two answers of the same length differ."""
    found = []
    for start in range(0, len(one), PAGE):
        if one[start : start + PAGE] != other[start : start + PAGE]:
            end = min(start + PAGE, len(one))
            found += (i for i in range(start, end) if one[i] != other[i])
    return found


class Trial:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        # The checks that were made, and those that were not as expected.
        self.checks = 0
        self.failed = 0
        # For each zero line the parts that were read: the number of
        # differences and the text of the reading.
        self.zero: dict[int, dict[str, tuple[int, str]]] = {}
        self.random = random.Random(args.seed)
        run = os.environ.get("XDG_RUNTIME_DIR", "/tmp")
        self.emulator = vmctl.Client(f"{run}/86box-{args.vm}.sock")
        self.top = 0
        self.directory = 0
        self.key_time = 0.0
        self.directories: list[int] = []
        # For each physical page its linear pages, from the page tables, and
        # whether the daemon was the current process when they were read.
        self.places: dict[int, list[int]] = {}
        self.daemon_seen = False
        # Random bytes that the tool sends in a ping, and the pages that
        # held them afterwards.
        self.marker = os.urandom(MARKER)
        self.marked: set[int] = set()
        # Bytes whose two reads of the driver differed, by page.
        self.live: Counter[int] = Counter()
        # Bytes apart in the first round and in all rounds, by page, and the
        # first and the last offset of those of the first round.
        self.once: Counter[int] = Counter()
        self.every: Counter[int] = Counter()
        self.span: dict[int, tuple[int, int]] = {}
        # Blocks with so many bytes apart that they got one round only.
        self.coarse = 0
        # With --gate: the physical addresses of the flag that lets the driver
        # go on and of the three values that the driver tells (s_gate), the
        # pages of the driver's buffer, the pages that are read one at a
        # time, the number of parts, and what the emulator had at the copy of
        # the last read.
        self.flag = 0
        self.told = 0
        self.buffer: set[int] = set()
        self.alone: set[int] = set()
        self.parts = 0
        self.at_copy = b""
        # The pages that a call itself uses, with their names; the linear
        # pages of the daemon's buffer that were seen; the bytes that changed
        # after the copy, by page; and a request to read the page tables at
        # the next wait of the driver.
        self.own: dict[int, str] = {}
        self.copied: set[int] = set()
        self.reply: set[int] = set()
        self.later: Counter[int] = Counter()
        self.want_map = False
        self.client = GuestClient(
            args.guest, proto.TCP_PORT, args.secret.encode(), connect_timeout=5.0
        )

    def expect(self, what: str, good: bool) -> None:
        """A check that is no zero line."""
        self.checks += 1
        self.failed += not good
        say(f"  {'as expected' if good else 'NOT AS EXPECTED'}: {what}")

    def count(self, line: int, part: str, differ: int, what: str) -> None:
        """A part of a zero line: `differ` differences, which must be 0."""
        self.zero.setdefault(line, {})[part] = (differ, what)
        say(f"  zero line {line}{'' if differ == 0 else ', NOT ZERO'}: {what}")

    def verdict(self) -> int:
        """Prints a line for each zero line of the build and the number of
        checks that were not as expected, and returns the exit status."""
        failed = open_lines = 0
        for line, (gate, name, needed) in ZERO_LINES.items():
            if gate != self.args.gate:
                continue
            parts = self.zero.get(line, {})
            readings = "; ".join(what for _, what in parts.values())
            if any(differ for differ, _ in parts.values()):
                failed += 1
                say(f"zero line {line} ({name}): FAIL: {readings}")
            elif all(part in parts for part in needed):
                say(f"zero line {line} ({name}): PASS: {readings}")
            else:
                open_lines += 1
                missing = ", ".join(part for part in needed if part not in parts)
                say(
                    f"zero line {line} ({name}): NOT JUDGED: no reading of "
                    f"{missing}" + (f"; {readings}" if readings else "")
                )
        say(
            "the zero lines 2 and 3 need the driver of the product and are not "
            "part of this run"
            if self.args.gate
            else "zero line 1 needs the test build (--gate) and is not part of this run"
        )
        say(f"other checks: {self.failed} of {self.checks} not as expected")
        if failed or self.failed:
            return 1
        return 2 if open_lines else 0

    def awake(self) -> None:
        """Presses Shift when the last press is KEY_SECONDS old."""
        if time.monotonic() - self.key_time >= KEY_SECONDS:
            self.key_time = time.monotonic()
            vmctl.press(self.emulator, ["shift"])

    def find_copies(
        self, address: int, offsets: list[int], memory: bytes, answer: bytes
    ) -> None:
        """Marks the pages with one of the offsets whose content in `memory`
        (read from the emulator after `answer` was sent) has bytes of the
        answer at another place than their own: the answer went through
        them, as through a buffer of the daemon or of the network."""
        for start in sorted({offset // PAGE * PAGE for offset in offsets}):
            page = memory[start : start + PAGE]
            if len(page) == PAGE and len(set(page)) > 1:
                same = [
                    other
                    for other in range(0, len(answer) - PAGE + 1, PAGE)
                    if other != start and answer[other : other + PAGE] == page
                ]
                if same:
                    self.copied.add((address + start) // PAGE)
                    continue
            for inside in PROBE_OFFSETS:
                own = start + inside
                probe = memory[own : own + PROBE]
                if len(probe) < PROBE or len(set(probe)) < PROBE_KINDS:
                    continue
                at = answer.find(probe)
                while at == own:
                    at = answer.find(probe, at + 1)
                if at >= 0:
                    self.copied.add((address + start) // PAGE)
                    break

    def ram(self, address: int, length: int) -> bytes:
        data = b""
        while len(data) < length:
            data += self.emulator.memr(
                address + len(data), min(length - len(data), BLOCK)
            )
        return data

    def waiting(self) -> dict[str, int] | None:
        """The registers of the guest when a test build waits after a copy."""
        registers = self.emulator.regs()
        if registers["eax"] != GATE_MARK or not 0 < registers["ecx"] <= WINDOW:
            return None
        return registers

    async def gated(self, address: int, length: int, device: bool) -> bytes:
        """A read of a test build: reads each part from the emulator while
        the driver waits after its copy, and lets the driver go on."""
        pending = await self.client.submit(
            proto.HW_PHYS_READ, hwmsg.pack_phys_read(address, length, device)
        )
        answer = asyncio.ensure_future(pending.result())
        copied = b""
        limit = time.monotonic() + GATE_SECONDS
        while len(copied) < length:
            # The reader of the client runs here; a refused read has no part.
            await asyncio.sleep(0)
            if answer.done():
                break
            registers = self.waiting()
            if registers is None:
                if time.monotonic() > limit:
                    raise RuntimeError(f"no part of {address:08X} in {GATE_SECONDS} s")
                continue
            if registers["ebx"] != address + len(copied):
                raise RuntimeError(
                    f"the driver waits with the part {registers['ebx']:08X}, "
                    f"not {address + len(copied):08X}"
                )
            if not self.flag:
                self.first_wait(registers)
            self.at_wait(registers)
            copied += self.ram(registers["ebx"], registers["ecx"])
            self.parts += 1
            self.emulator.memw(self.flag, (1).to_bytes(4, "little"))
            # The driver clears the flag when it goes on.
            while self.emulator.memr(self.flag, 4) != bytes(4):
                if time.monotonic() > limit:
                    raise RuntimeError("the driver does not go on")
            limit = time.monotonic() + GATE_SECONDS
        data = hwmsg.parse_memory(await answer, length)
        self.at_copy = copied
        return data

    def start_gate(self) -> None:
        """Lets a test build go on that waits in the read of the daemon's
        start."""
        limit = time.monotonic() + START_SECONDS
        while True:
            registers = self.waiting()
            if registers and registers["ebx"] == BIOS and registers["ecx"] == 1:
                break
            if time.monotonic() > limit:
                raise SystemExit(
                    f"no wait of the driver at {BIOS:08X} in {START_SECONDS:.0f} s"
                )
            time.sleep(0.5)
        self.top = int(str(self.emulator.call("info")["mem_kb"])) * 1024
        self.directory = self.find_directory(self.whole())
        flag = self.translate(registers["edi"], self.directory)
        if not flag:
            raise SystemExit("the flag of the driver has no page")
        self.emulator.memw(flag, (1).to_bytes(4, "little"))
        limit = time.monotonic() + GATE_SECONDS
        while self.emulator.memr(flag, 4) != bytes(4):
            if time.monotonic() > limit:
                raise SystemExit("the driver does not go on")
        say("the driver went on after the read of the daemon's start")

    def table_of(self, linear: int) -> int:
        """The physical page with the page table for a linear address."""
        (entry,) = struct.unpack("<I", self.ram(self.directory + (linear >> 22) * 4, 4))
        return entry >> 12

    def first_wait(self, registers: dict[str, int]) -> None:
        """The first wait of a test build: where its flag and its values
        are, and which memory a call uses."""
        flag = self.translate(registers["edi"], self.directory)
        told = self.translate(registers["esi"], self.directory)
        stack = self.translate(registers["esp"], self.directory)
        if not flag or not told or not stack or registers["esi"] % PAGE > PAGE - 12:
            raise RuntimeError("the flag, the values or the stack of the driver have no page")
        buffer, window, _ = struct.unpack("<3I", self.ram(told, 12))
        frames = [
            self.translate(buffer + n * PAGE, self.directory)
            for n in range(WINDOW // PAGE)
        ]
        if None in frames:
            raise RuntimeError("the buffer of the driver has no page")
        self.flag, self.told = flag, told
        self.buffer = {frame // PAGE for frame in frames if frame is not None}
        tables = {self.table_of(window), self.table_of(buffer)}
        self.alone = self.buffer | tables
        for page in self.buffer:
            self.own[page] = "buffer of the driver"
        for page in {flag // PAGE, told // PAGE}:
            self.own.setdefault(page, "data of the driver")
        self.own.setdefault(stack // PAGE, "stack of Ring 0 of the call")
        for page in tables:
            self.own.setdefault(page, "page table of the window or of the driver's buffer")
        say(
            f"  the driver waits: ESP {registers['esp']:08X} in page "
            f"{stack // PAGE:X}h, buffer at {buffer:08X} in the pages "
            f"{sorted(f'{page:X}h' for page in self.buffer)}, window at "
            f"{window:08X}, their page tables in "
            f"{sorted(f'{page:X}h' for page in tables)}, data in page "
            f"{told // PAGE:X}h"
        )
        self.want_map = True

    def at_wait(self, registers: dict[str, int]) -> None:
        """Each wait of a test build: the pages of the daemon's buffer that
        get this part, and the page tables when they are wanted. The daemon
        is the current process here."""
        (caller,) = struct.unpack("<I", self.ram(self.told + 8, 4))
        last = (caller + registers["ecx"] - 1) // PAGE
        for page in range(caller // PAGE, last + 1):
            if page not in self.reply:
                self.reply.add(page)
                frame = self.translate(page * PAGE, self.directory)
                if frame is not None:
                    self.own.setdefault(frame // PAGE, "buffer of the daemon for the answer")
        if self.want_map:
            self.want_map = False
            self.places = self.walk(self.directory)
            self.daemon_seen = True
            # This checks the way in which the tool finds the worker without
            # a test build. At the first wait no ping was sent yet.
            if self.marked:
                say(
                    "  the page tables were read while the driver waited; a page "
                    f"with the bytes of the ping {'is' if self.worker() else 'IS NOT'} "
                    "in the private arena"
                )

    async def phys(self, address: int, length: int, device: bool = False) -> bytes:
        if self.args.gate:
            return await self.gated(address, length, device)
        answer = await self.client.request(
            proto.HW_PHYS_READ, hwmsg.pack_phys_read(address, length, device)
        )
        return hwmsg.parse_memory(answer, length)

    async def allowed(self, address: int, length: int) -> bool:
        try:
            await self.phys(address, length)
        except GuestError as error:
            if error.status != proto.E_VXD or error.code != 487:
                raise
            return False
        return True

    async def elsewhere(self) -> None:
        """A read of another address, so that the window of the driver has
        other pages before the next read."""
        other = self.random.randrange(0x100000, self.top - 2 * BLOCK)
        # Not every page of the RAM is known to the memory manager.
        await self.allowed(other, self.random.choice((1, PAGE, WINDOW)))

    async def sandwich(
        self, address: int, length: int, device: bool
    ) -> tuple[list[int], list[int]]:
        """The offsets of the live bytes and of the bytes apart of one round."""
        one = await self.phys(address, length, device)
        between = self.ram(address, length)
        two = await self.phys(address, length, device)
        if one == two == between:
            return [], []
        live = differing(one, two)
        moving = set(live)
        apart = [i for i in differing(one, between) if i not in moving]
        self.find_copies(address, live + apart, between, one)
        return live, apart

    async def compare(
        self, address: int, length: int, device: bool = False
    ) -> tuple[int, int]:
        """Returns how many bytes were equal in both reads of the driver, and
        how many of them the emulator had with another value in between.

        With --gate: how many bytes were read, and how many of them the
        emulator had with another value at the moment of the copy."""
        self.awake()
        if self.args.gate:
            answer = await self.phys(address, length, device)
            if len(self.at_copy) != length:
                raise RuntimeError(f"{len(self.at_copy)} bytes of {length} were copied")
            wrong = differing(answer, self.at_copy)
            self.note(address, wrong, self.once)
            self.note(address, wrong, self.every)
            # What the guest changed after the copy.
            after = self.ram(address, length)
            changed = differing(self.at_copy, after)
            self.later.update((address + i) // PAGE for i in changed)
            self.find_copies(address, changed, after, answer)
            return length, len(wrong)
        live, apart = await self.sandwich(address, length, device)
        self.live.update((address + i) // PAGE for i in live)
        self.note(address, apart, self.once)
        always = set(apart)
        # More than a window of bytes apart is no memory of a call.
        if len(apart) > WINDOW:
            self.coarse += 1
        else:
            for _ in range(ROUNDS - 1):
                if not always:
                    break
                always &= set((await self.sandwich(address, length, device))[1])
        self.note(address, sorted(always), self.every)
        return length - len(live), len(apart)

    def note(self, address: int, offsets: list[int], pages: Counter[int]) -> None:
        """Counts bytes that differ by page, and keeps where they were."""
        for offset in offsets:
            page, place = divmod(address + offset, PAGE)
            pages[page] += 1
            if pages is self.once:
                low, high = self.span.get(page, (place, place))
                self.span[page] = (min(low, place), max(high, place))

    def whole(self) -> bytes:
        return b"".join(self.ram(a, BLOCK) for a in range(0, self.top, BLOCK))

    def find_directory(self, whole: bytes) -> int:
        """The physical address of the page directory. The emulator does not
        report CR3. Windows maps the page tables into the arena of the system
        by an entry of the directory that points to the directory itself."""
        found = []
        for page in range(len(whole) // PAGE):
            entries = struct.unpack_from("<1024I", whole, page * PAGE)
            if any(e & 1 and e >> 12 == page for e in entries[0x300:]):
                places = [self.translate(a, page * PAGE) for a in (0xF0000, KERNEL)]
                if places[0] == 0xF0000 and places[1] is not None:
                    found.append(page * PAGE)
        # There can be a second one, such as an old copy (Windows 95 OSR2). The
        # tool uses the entries of the system arena only, which must be equal.
        arenas = {
            tuple(
                entry & 0xFFFFF001 if entry >> 12 != place // PAGE else 0
                for entry in struct.unpack_from("<256I", whole, place + 0x300 * 4)
            )
            for place in found
        }
        self.expect(
            f"page directories with one system arena: {[hex(p) for p in found]}",
            len(arenas) == 1,
        )
        self.directories = found
        return found[0]

    def walk(self, directory: int, content: bytes = b"") -> dict[int, list[int]]:
        """For each physical page the linear pages that are mapped to it.
        `content` is a page directory that was read before. Its entries for
        the first 2 GB point to the page tables of the process that was the
        current one at that moment, also when another process runs now."""
        entries = struct.unpack("<1024I", content or self.ram(directory, PAGE))
        places: dict[int, list[int]] = {}
        for high, entry in enumerate(entries):
            if not entry & 1 or entry & 0x80 or (entry & ~0xFFF) >= self.top:
                continue
            table = struct.unpack("<1024I", self.ram(entry & ~0xFFF, PAGE))
            for low, item in enumerate(table):
                if item & 1:
                    places.setdefault(item >> 12, []).append(high << 10 | low)
        return places

    def worker(self, places: dict[int, list[int]] | None = None) -> bool:
        """Whether these page tables have a page with the bytes of the ping
        in the private arena, which only the worker of the daemon has."""
        places = self.places if places is None else places
        return any(
            LOW_END <= n < PRIVATE_END
            for page in self.marked
            for n in places.get(page, [])
        )

    def linear_places(self, directory: int) -> dict[int, list[int]]:
        """For each physical page the linear pages that are mapped to it."""
        return self.walk(directory)

    async def look(self) -> None:
        """Reads the page tables for the classes of the pages. A test build
        is asked while it waits. Otherwise the tool reads the page directory
        while the daemon works on requests, and uses a directory of a moment
        at which the worker of the daemon was the current process."""
        await self.client.ping(self.marker)
        whole = self.whole()
        mark = self.marker[MARKER_SKIP:]
        self.marked = set()
        at = whole.find(mark)
        while at >= 0:
            self.marked.add(at // PAGE)
            at = whole.find(mark, at + 1)
        if self.args.gate:
            self.want_map = True
            await self.phys(BIOS, 1)
            return
        # The directories that were seen, by their entries for the first
        # 2 GB without the bits that the processor sets.
        seen: dict[tuple[int, ...], tuple[int, bytes]] = {}
        for _ in range(LOOKS):
            pending = await self.client.submit(
                proto.HW_PHYS_READ, hwmsg.pack_phys_read(OTHER, BLOCK, device=False)
            )
            answer = asyncio.ensure_future(pending.result())
            for _ in range(LOOK_READS):
                await asyncio.sleep(0)
                for directory in self.directories:
                    content = self.ram(directory, PAGE)
                    entries = struct.unpack("<512I", content[: PAGE // 2])
                    key = tuple(entry & 0xFFFFF001 for entry in entries)
                    seen.setdefault(key, (directory, content))
            await answer
        places: dict[int, list[int]] = {}
        for directory, content in seen.values():
            places = self.walk(directory, content)
            if self.worker(places):
                self.places, self.daemon_seen = places, True
                say(
                    "  the page tables are those of the worker of the daemon "
                    f"({len(seen)} processes were met in {LOOKS * LOOK_READS} "
                    f"looks; {len(self.marked)} pages had the bytes of the ping)"
                )
                return
        self.places, self.daemon_seen = places, False
        say(
            f"  in {LOOKS * LOOK_READS} looks at the page directory the worker of "
            f"the daemon was not the current process ({len(seen)} processes were "
            f"met; {len(self.marked)} pages had the bytes of the ping): a page of "
            "a private arena is of a process that is not known"
        )

    def kind(self, page: int) -> str:
        """The class of a physical page: what a call itself uses (--gate),
        a page through which an answer went, and otherwise where the page
        tables map it."""
        if page in self.own:
            return self.own[page]
        if page in self.copied:
            return "holds bytes of the answer"
        linear = self.places.get(page, [])
        if any(n >= TABLES for n in linear):
            return "page table"
        if any(LOW_END <= n < PRIVATE_END for n in linear):
            return "private arena of the daemon" if self.daemon_seen else "private arena"
        if any(PRIVATE_END <= n < SHARED_END for n in linear):
            return "shared arena"
        if any(n < LOW_END for n in linear):
            return "first 4 MB"
        return "arena of the system" if linear else "no address"

    def by_kind(self, pages: Counter[int]) -> str:
        """Pages and bytes of each class, the class with the most bytes first."""
        kinds: dict[str, list[int]] = {}
        for page, count in pages.items():
            entry = kinds.setdefault(self.kind(page), [0, 0])
            entry[0] += 1
            entry[1] += count
        return (
            "; ".join(
                f"{kind}: {entry[0]} pages, {entry[1]} bytes"
                for kind, entry in sorted(kinds.items(), key=lambda item: -item[1][1])
            )
            or "none"
        )

    def where(self, page: int) -> str:
        linear = [f"{n * PAGE:08X}" for n in self.places.get(page, [])]
        return " ".join(linear) or "no linear address"

    async def say_differences(self, read: int, stable: int) -> tuple[int, str]:
        """Reads the page tables, then prints the bytes that differed."""
        await self.look()
        return self.report(read, stable)

    def report(self, read: int, stable: int) -> tuple[int, str]:
        """Prints the bytes that differed, by page and by class. Returns the
        number of bytes of the first round that differed from the emulator,
        and the text of that reading."""
        once, every = self.once, self.every
        if self.args.gate:
            say(
                f"  changed after the copy: {self.later.total()} bytes in "
                f"{len(self.later)} pages"
            )
            say(f"    by class: {self.by_kind(self.later)}")
            for page, count in self.later.most_common(60):
                say(
                    f"    page {page:X}h, {self.kind(page)}, at {self.where(page)}: "
                    f"{count} bytes changed after the copy"
                )
            if len(self.later) > 60:
                say(f"    and {len(self.later) - 60} more pages")
            what = "differ from the emulator at the moment of the copy"
        else:
            live = self.live.total()
            say(
                f"  live: {live} bytes in {len(self.live)} pages; the pages with "
                "the most: "
                + ", ".join(f"{page:X}h {n}" for page, n in self.live.most_common(8))
            )
            say(
                f"  statistics: {live} of {read} bytes are live, "
                f"{100 * live / max(read, 1):.3f} %"
            )
            say(
                f"  apart in the first round: {once.total()} bytes in "
                f"{len(once)} pages, at most {max(once.values(), default=0)} in "
                f"one page; apart in all {ROUNDS} rounds: {every.total()} bytes "
                f"in {len(every)} pages, at most {max(every.values(), default=0)} "
                "in one page"
            )
            if self.coarse:
                say(
                    f"  {self.coarse} blocks had more than {WINDOW} bytes apart "
                    "and got one round"
                )
            say(f"    live by class: {self.by_kind(self.live)}")
            say(f"    apart in the first round by class: {self.by_kind(once)}")
            say(f"    apart in all rounds by class: {self.by_kind(every)}")
            for page, count in self.live.most_common(40):
                say(
                    f"    live page {page:X}h, {self.kind(page)}, at "
                    f"{self.where(page)}: {count} bytes"
                )
            if len(self.live) > 40:
                say(f"    and {len(self.live) - 40} more live pages")
            what = (
                "are equal in both reads of the driver and differ from the "
                "emulator"
            )
        for page in sorted(once)[:120]:
            low, high = self.span[page]
            say(
                f"    page {page:X}h, {self.kind(page)}, at {self.where(page)}: "
                f"{once[page]} bytes from {low:03X}h to {high:03X}h"
                + ("" if self.args.gate else f", {every[page]} in all rounds")
            )
        if len(once) > 120:
            say(f"    and {len(once) - 120} more pages")
        differ, reading = once.total(), f"{once.total()} of {stable} bytes {what}"
        if not self.args.gate:
            say(f"  statistics: {reading}")
        self.later.clear()
        self.live.clear()
        self.once.clear()
        self.every.clear()
        self.span.clear()
        self.coarse = 0
        return differ, reading

    async def all_ram(self) -> None:
        say("step 1: all RAM, without the flag for device memory")
        pages = []
        total = stable = 0
        began = time.monotonic()
        for block in range(0, self.top + 2 * BLOCK, BLOCK):
            single = [(block + n * PAGE, PAGE) for n in range(BLOCK // PAGE)]
            # The buffer of the driver and the page tables of the call are
            # read one page at a time (--gate).
            alone = bool(self.alone & {a // PAGE for a, _ in single})
            for address, length in ([] if alone else [(block, BLOCK)]) + single:
                try:
                    same, _ = await self.compare(address, length)
                except GuestError as error:
                    if error.status != proto.E_VXD or error.code != 487:
                        raise
                    continue
                total += length
                stable += same
                first = address // PAGE
                pages += range(first, first + length // PAGE)
                if length == BLOCK:
                    break
        took = time.monotonic() - began
        say(f"  {ranges(pages)}")
        say(
            f"  {total // 1024} KB in {took:.1f} s"
            + (f", {self.parts} parts" if self.args.gate else "")
        )
        differ, reading = await self.say_differences(total, stable)
        covered = total > 0.9 * self.top
        if self.args.gate and (covered or differ):
            self.count(1, "all RAM", differ, f"all RAM: {reading}")
        elif self.args.gate:
            say(f"  not judged: all RAM: {reading}")
        self.expect("at least 90 % of the RAM was read", covered)
        self.expect(
            "no page of the memory of cards", not set(pages) & set(range(0xA0, 0xF0))
        )
        self.expect("no page above the RAM", pages[-1] < self.top // PAGE)
        for address in (0xFEE00000, 0xFFFF0000):
            self.expect(f"{address:08X} is refused", not await self.allowed(address, 1))

    async def pieces(self) -> None:
        say("step 2: random ranges, and the areas of the ROMs")
        total = stable = refused = 0
        for _ in range(200):
            length = self.random.choice((1, 2, 4, 4095, 4097, 0xFFFF, BLOCK))
            address = self.random.randrange(0x100000, self.top - 2 * BLOCK)
            first, last = address // PAGE, (address + length - 1) // PAGE
            if length > PAGE and self.alone & set(range(first, last + 1)):
                continue
            try:
                same, _ = await self.compare(address, length)
            except GuestError as error:
                if error.status != proto.E_VXD or error.code != 487:
                    raise
                # Not every page of the RAM is known to the memory manager.
                refused += 1
                say(f"  {address:08X}, {length} bytes: refused with the error 487")
                continue
            total += length
            stable += same
        differ, reading = await self.say_differences(total, stable)
        if self.args.gate:
            self.count(1, "random ranges", differ, f"random ranges: {reading}")
        self.expect(f"at most 10 of the 200 ranges were refused ({refused})", refused <= 10)
        # 32 KB of a video BIOS, which need the flag for device memory, and
        # the BIOS of the machine. Nothing writes to them.
        for address, length, device in ((CARDS, 0x8000, True), (BIOS, BLOCK, False)):
            rom = self.ram(address, length)
            wrong = reads = 0
            for _ in range(ROM_READS):
                await self.elsewhere()
                answer = await self.phys(address, length, device)
                wrong += len(differing(answer, rom))
                reads += 1
            reading = (
                f"{address:08X}: {wrong} bytes differ in {reads} reads of "
                f"{length} bytes"
            )
            same = self.ram(address, length) == rom
            if self.args.gate:
                self.expect(reading, wrong == 0)
            elif same or wrong:
                self.count(2, f"{address:08X}", wrong, reading)
            else:
                say(f"  not judged: {reading}")
            self.expect(
                f"{address:08X}: the emulator has the same bytes after the reads",
                same,
            )
        self.expect(
            f"{CARDS:08X} is refused without the flag",
            not await self.allowed(CARDS, 1),
        )

    async def held_reads(
        self, frames: list[int], model: list[bytearray], runs: list[tuple[int, int]]
    ) -> None:
        """Reads ranges inside the runs of held pages, each after a read of
        another address. A read with a byte that differs from the pattern
        counts for zero line 3."""
        number = {frame: n for n, frame in enumerate(frames)}
        reads = wrong = moved = long = inside = 0
        end = time.monotonic() + self.args.held
        while time.monotonic() < end:
            self.awake()
            await self.elsewhere()
            start, pages = self.random.choices(runs, [n for _, n in runs])[0]
            length = self.random.choice(
                (*HELD_LENGTHS, self.random.randrange(1, BLOCK + 1))
            )
            length = min(length, pages * PAGE)
            address = start + self.random.randrange(pages * PAGE - length + 1)
            first, last = address // PAGE, (address + length - 1) // PAGE
            known = b"".join(model[number[p * PAGE]] for p in range(first, last + 1))
            known = known[address % PAGE :][:length]
            answer = await self.phys(address, length)
            reads += 1
            long += length > 2 * WINDOW
            inside += address % PAGE != 0
            if answer == known:
                continue
            if self.ram(address, length) != known:
                moved += 1
                continue
            wrong += 1
            if wrong <= 5:
                places = differing(answer, known)
                say(
                    f"    WRONG: {length} bytes at {address:08X}: {len(places)} "
                    f"bytes differ, the first at offset {places[0]:X}h, the last "
                    f"at {places[-1]:X}h"
                )
        reading = f"{wrong} of {reads} reads of held pages differ"
        enough = 100 if self.args.gate else 500
        mixed = long >= enough // 10 and inside >= enough // 5
        if self.args.gate:
            self.expect(reading, wrong == 0)
        elif wrong or (reads >= enough and mixed):
            self.count(3, "held pages", wrong, reading)
        else:
            say(f"  not judged: {reading}")
        self.expect(f"{moved} reads met a held page that had moved", moved == 0)
        self.expect(f"at least {enough} reads of held pages", reads >= enough)
        self.expect(
            f"{long} reads were longer than two windows, {inside} began inside "
            "a page",
            mixed,
        )

    async def held(self) -> None:
        say(f"step 3: the {HOLD_PAGES} pages of MEMHOLD.EXE")
        program, saved = "C:\\MCP9X\\MEMHOLD.EXE", "C:\\MCP9X\\MEMHOLD.BIN"
        seconds = self.args.held + HOLD_MARGIN
        await write_file(
            self.client, program, (ROOT / "build/fixtures/MEMHOLD.EXE").read_bytes()
        )
        payload = procmsg.pack_proc_exec(0, 0, 1, f"{program} {saved} {seconds}", "", CODEC)
        await self.client.request(proto.PROC_EXEC, payload)
        await asyncio.sleep(3)
        whole = self.whole()
        model = [bytearray(pattern(n)) for n in range(HOLD_PAGES)]
        starts = {bytes(page[:32]): n for n, page in enumerate(model)}
        frames = [-1] * HOLD_PAGES
        twice = 0
        for place in range(0, len(whole), PAGE):
            n = starts.get(whole[place : place + 32], -1)
            if n >= 0 and whole[place : place + PAGE] == model[n]:
                twice += frames[n] >= 0
                frames[n] = place
        missing = frames.count(-1)
        self.expect(
            f"every page is in the RAM once ({missing} missing, {twice} twice)",
            not missing and not twice,
        )
        if missing:
            return
        runs: list[tuple[int, int]] = []
        for frame in sorted(frames):
            if runs and runs[-1][0] + runs[-1][1] * PAGE == frame:
                runs[-1] = (runs[-1][0], runs[-1][1] + 1)
            else:
                runs.append((frame, 1))
        say(
            f"  {len(runs)} runs of adjacent pages between {min(frames):08X} and "
            f"{max(frames) + PAGE - 1:08X}; the longest has "
            f"{max(n for _, n in runs)} pages, "
            f"{sum(n >= BLOCK // PAGE for _, n in runs)} have 16 or more"
        )
        for n in range(WRITE_PAGES):
            length = self.random.choice((1, 2, 3, 4, 100, 2000))
            offset = self.random.randrange(16, PAGE - length)
            data = self.random.randbytes(length)
            await self.client.request(
                proto.HW_PHYS_WRITE, hwmsg.pack_phys_write(frames[n] + offset, data)
            )
            model[n][offset : offset + length] = data
        good = [self.ram(f, PAGE) == m for f, m in zip(frames, model, strict=True)]
        self.expect("the emulator has the written bytes, and all other pages", all(good))
        good = [
            await self.phys(f, PAGE) == m
            for f, m in zip(frames[:WRITE_PAGES], model, strict=False)
        ]
        self.expect("the daemon reads the written bytes", all(good))
        await self.held_reads(frames, model, runs)
        good = [self.ram(f, PAGE) == m for f, m in zip(frames, model, strict=True)]
        self.expect(
            f"the emulator has the pattern in every page after the reads "
            f"({good.count(False)} differ)",
            all(good),
        )
        # The clock of the guest can be slower than that of the host.
        data = b""
        for _ in range(3 * seconds):
            await asyncio.sleep(1)
            try:
                data = await read_file(self.client, saved)
            except GuestError:
                continue
            if len(data) == WRITE_PAGES * PAGE:
                break
        self.expect(
            "the program has the written bytes", data == b"".join(model[:WRITE_PAGES])
        )

    def translate(self, linear: int, directory: int) -> int | None:
        """The physical address of a linear one, from the page tables."""
        (entry,) = struct.unpack("<I", self.ram(directory + (linear >> 22) * 4, 4))
        if not entry & 1:
            return None
        if entry & 0x80:
            return (entry & 0xFFC00000) | (linear & 0x3FFFFF)
        table = entry & ~0xFFF
        (entry,) = struct.unpack("<I", self.ram(table + (linear >> 12 & 0x3FF) * 4, 4))
        return (entry & ~0xFFF) | (linear & 0xFFF) if entry & 1 else None

    async def kernel(self) -> None:
        say("step 4: the command for the memory of the system")
        directory = self.directory
        counts = dict.fromkeys(("equal", "changed", "apart", "998", "487"), 0)
        present = 0
        # Most addresses of the arena have no memory, so three of four are
        # taken from the page tables.
        mapped = [
            page
            for frame, pages in self.linear_places(directory).items()
            for page in pages
            if page >= 0xC0000
            and page not in PROCESS_TABLES
            and frame < self.top // PAGE
        ]
        for number in range(400):
            linear = PAGE * (
                self.random.choice(mapped)
                if number % 4
                else 0xC0000 + self.random.randrange(0x2000)
            )
            physical = self.translate(linear, directory)
            present += physical is not None
            before = self.ram(physical, 64) if physical is not None else None
            try:
                answer = await self.client.request(
                    proto.HW_KERN_READ, hwmsg.pack_kern_read(linear, 64)
                )
            except GuestError as error:
                if error.status != proto.E_VXD:
                    raise
                counts[str(error.code)] = counts.get(str(error.code), 0) + 1
                continue
            data = hwmsg.parse_memory(answer, 64)
            if before is None or physical != self.translate(linear, directory):
                counts["changed"] += 1
            elif data == before:
                counts["equal"] += 1
            elif self.ram(physical, 64) != before:
                counts["changed"] += 1
            else:
                counts["apart"] += 1
                await self.explain(linear, physical, before, data)
        say(f"  {present} of 400 pages were present; answers: {counts}")
        say(
            f"  statistics: {counts['apart']} answers differ from the emulator, "
            "which has the same bytes before and after the call"
        )
        self.expect(
            f"more than 100 answers equal the emulator ({counts['equal']})",
            counts["equal"] > 100,
        )

    async def explain(
        self, linear: int, physical: int, before: bytes, data: bytes
    ) -> None:
        """Prints the bytes of an answer that is apart from the emulator, and
        what five more reads of the same place return, by its linear and by
        its physical address."""
        places = [i for i in range(len(data)) if data[i] != before[i]]
        first, last = places[0], places[-1] + 1
        say(
            f"  apart at {linear:08X}, physical {physical:08X}, bytes {first} to {last - 1}"
        )
        say(f"    emulator {before[first:last].hex()}, daemon {data[first:last].hex()}")
        for _ in range(5):
            kern = await self.client.request(
                proto.HW_KERN_READ, hwmsg.pack_kern_read(linear, 64)
            )
            phys = await self.phys(physical, 64)
            now = self.ram(physical, 64)
            say(
                f"    emulator {now[first:last].hex()}, "
                f"linear {hwmsg.parse_memory(kern, 64)[first:last].hex()}, "
                f"physical {phys[first:last].hex()}"
            )
        await self.sample(physical, first, last)

    async def sample(self, physical: int, first: int, last: int) -> None:
        """Prints which values the emulator reads at a place while the daemon
        makes no call of the driver, and while it reads 64 KB of other
        memory. A place that Windows changes for the time of a call has
        another value for the caller than it has between the calls."""
        idle: Counter[str] = Counter()
        busy: Counter[str] = Counter()
        for _ in range(SAMPLES):
            idle[self.ram(physical, 64)[first:last].hex()] += 1
        for _ in range(SAMPLES // 4):
            pending = await self.client.submit(
                proto.HW_PHYS_READ,
                hwmsg.pack_phys_read(OTHER, 0x10000, device=False),
            )
            for _ in range(4):
                busy[self.ram(physical, 64)[first:last].hex()] += 1
            await pending.result()
        say(f"    the emulator without calls: {dict(idle)}")
        say(f"    the emulator during reads of other memory: {dict(busy)}")

    async def repeat(self) -> None:
        say(f"step 5: {self.args.repeat} reads of 256 bytes at {BIOS:08X}")
        times = []
        first = await self.phys(0xF0000, 256)
        for _ in range(self.args.repeat):
            began = time.monotonic()
            answer = await self.phys(0xF0000, 256)
            times.append(time.monotonic() - began)
            if answer != first:
                self.expect("the same bytes each time", False)
                return
        tenth = max(len(times) // 10, 1)
        start, end = sorted(times[:tenth]), sorted(times[-tenth:])
        say(
            f"  median of the first tenth {start[tenth // 2] * 1000:.2f} ms, "
            f"of the last tenth {end[tenth // 2] * 1000:.2f} ms"
        )
        self.expect(
            "the reads do not become slower",
            end[tenth // 2] < 2 * start[tenth // 2] + 0.001,
        )

    async def run(self) -> None:
        session = await self.client.connect()
        if not session.caps & proto.CAP_HW_PHYSMEM:
            raise SystemExit("the hello has no CAP_HW_PHYSMEM")
        if not session.write_classes & proto.W_PHYSMEM:
            raise SystemExit("the daemon has the write class physmem off")
        self.top = int(str(self.emulator.call("info")["mem_kb"])) * 1024
        say(f"RAM of the machine: {self.top // 1024} KB")
        self.directory = self.find_directory(self.whole())
        steps = set(self.args.steps)
        if self.args.gate:
            steps -= {4, 5}
            await self.phys(BIOS, 1)
            self.expect(
                f"the driver waits after a copy; its buffer has the pages "
                f"{sorted(hex(page) for page in self.buffer)}",
                len(self.buffer) == WINDOW // PAGE,
            )
        for number, step in enumerate(
            (self.all_ram, self.pieces, self.held, self.kernel, self.repeat), 1
        ):
            if number in steps:
                await step()
        await self.client.ping(b"end")


async def main_async(args: argparse.Namespace) -> int:
    trial = Trial(args)
    if args.start_gate:
        trial.start_gate()
        return 0
    try:
        await trial.run()
    finally:
        await trial.client.close()
    return trial.verdict()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("--guest", required=True, metavar="ADDRESS")
    parser.add_argument("--vm", required=True, help="name of the VM")
    parser.add_argument("--secret", default="test-secret")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--repeat", type=int, default=3000, metavar="COUNT")
    parser.add_argument(
        "--steps",
        type=lambda text: [int(part) for part in text.split(",")],
        default=[1, 2, 3, 4, 5],
        metavar="LIST",
        help="the steps to run, such as 2,3 (default: all five)",
    )
    parser.add_argument(
        "--held",
        type=int,
        default=25,
        metavar="SECONDS",
        help="how long step 3 reads the held pages (default 25)",
    )
    parser.add_argument(
        "--gate",
        action="store_true",
        help="the guest has a test build of the driver with MCP9X_VXD_GATE",
    )
    parser.add_argument(
        "--start-gate",
        action="store_true",
        help="with --gate: only let the driver go on that waits in the read of "
        "the daemon's start, then end",
    )
    logging.getLogger("mcp9x_bridge").setLevel(logging.ERROR)
    return asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
