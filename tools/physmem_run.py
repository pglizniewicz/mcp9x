#!/usr/bin/env python3
"""Compares the memory commands of the driver with the memory of the emulator.

    ~/sw/86box/tools/vmnet.sh exec uv run --project bridge python \\
        tools/physmem_run.py --guest ADDRESS --vm VM

The guest runs a daemon with Driver=1 and PhysMem=1 that has loaded the
driver. The emulator is asked through its automation socket, so its answers
do not depend on Windows (PLAN.md 4.2.2).

Steps:

1. All RAM, without the flag for device memory. The emulator is read before
   and after the daemon; the bytes that are the same both times must have
   that value in the answer of the daemon. Bytes that differ are compared
   again, up to four times. Some differ every time: memory that the request
   itself uses, such as stacks, network buffers and page tables, has other
   values during the call than before and after it. So a few such bytes are
   accepted, but not a page of which a quarter differs. Step 3 has the test
   without this tolerance. The tool prints the pages that the daemon has
   read, and the places of the bytes that differed every time.
2. Ranges with random addresses and lengths, and the area of the ROMs, in
   the same way.
3. Writes: MEMHOLD.EXE holds pages with a known content. The tool finds
   them in the memory of the emulator, writes ranges in them through the
   daemon and compares the pages with the emulator and, at the end, with
   the file in which MEMHOLD.EXE has saved them. Before the end it reads
   the pages many times, in turn with other addresses.
4. Memory of the system: pages at random linear addresses. The tool
   translates the addresses with the page tables, which it reads from the
   emulator.
5. Repetition: many short reads; each must return the same as the first
   one, and the time of a read must not grow.

The exit status is 0 when every reading was as expected, and 1 otherwise.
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
CARDS = 0xC0000
BIOS = 0xF0000
# The VMM has its code from this linear address on.
KERNEL = 0xC0001000
# Windows maps the page tables of the current process to linear addresses from
# FF800000h on. These are the pages with the tables for 4 MB to 2 GB, and the
# page directory. When the emulator is asked, another process than the daemon
# can be the current one, and it has other tables there.
PROCESS_TABLES = {*range(0xFF801, 0xFFA00), 0xFFBFE}
HOLD_PAGES = 20
# MEMHOLD.EXE ends after HOLD_SECONDS on the clock of the guest.
HOLD_SECONDS = 40
HELD_SECONDS = 20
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


class Trial:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.failed = 0
        self.random = random.Random(args.seed)
        run = os.environ.get("XDG_RUNTIME_DIR", "/tmp")
        self.emulator = vmctl.Client(f"{run}/86box-{args.vm}.sock")
        self.top = 0
        self.directory = 0
        # Bytes that differed in the first attempt of compare(), by page.
        self.once: Counter[int] = Counter()
        # The addresses that differed in every attempt.
        self.always: list[int] = []
        self.client = GuestClient(
            args.guest, proto.TCP_PORT, args.secret.encode(), connect_timeout=5.0
        )

    def expect(self, what: str, good: bool) -> None:
        self.failed += not good
        say(f"  {'as expected' if good else 'NOT AS EXPECTED'}: {what}")

    async def phys(self, address: int, length: int, device: bool = False) -> bytes:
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

    def ram(self, address: int, length: int) -> bytes:
        data = b""
        while len(data) < length:
            data += self.emulator.memr(
                address + len(data), min(length - len(data), BLOCK)
            )
        return data

    async def compare(
        self, address: int, length: int, device: bool = False
    ) -> tuple[int, int]:
        """Returns how many bytes stayed the same, and how many of them the
        daemon returned with another value in each of five attempts.

        Windows can change a byte and change it back between the two reads
        of the emulator, so a byte that differs once proves no error.
        held_pages() checks that the driver never returns a wrong page."""
        before = self.ram(address, length)
        answer = await self.phys(address, length, device)
        after = self.ram(address, length)
        if answer == before == after:
            return length, 0
        same = [i for i in range(length) if before[i] == after[i]]
        wrong = {i for i in same if answer[i] != before[i]}
        self.once.update((address + i) // PAGE for i in wrong)
        for _ in range(4):
            if not wrong:
                break
            low, high = min(wrong), max(wrong) + 1
            before = self.ram(address + low, high - low)
            answer = await self.phys(address + low, high - low, device)
            after = self.ram(address + low, high - low)
            wrong = {
                i for i in wrong if before[i - low] == after[i - low] != answer[i - low]
            }
        self.always += (address + i for i in sorted(wrong))
        return len(same), len(wrong)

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
        return found[0]

    def linear_places(self, directory: int) -> dict[int, list[int]]:
        """For each physical page the linear pages that are mapped to it."""
        places: dict[int, list[int]] = {}
        for high, entry in enumerate(
            struct.unpack("<1024I", self.ram(directory, PAGE))
        ):
            if not entry & 1 or entry & 0x80 or (entry & ~0xFFF) >= self.top:
                continue
            table = struct.unpack("<1024I", self.ram(entry & ~0xFFF, PAGE))
            for low, item in enumerate(table):
                if item & 1:
                    places.setdefault(item >> 12, []).append(high << 10 | low)
        return places

    def say_differences(self) -> None:
        """Prints where the bytes that differed were."""
        say(
            f"  {self.once.total()} bytes in {len(self.once)} pages differed in "
            "the first of five attempts; the pages with the most: "
            + ", ".join(f"{page:X}h {n}" for page, n in self.once.most_common(8))
        )
        places = self.linear_places(self.directory) if self.always else {}
        for page in sorted({a // PAGE for a in self.always}):
            offsets = [a % PAGE for a in self.always if a // PAGE == page]
            linear = [f"{n * PAGE:08X}" for n in places.get(page, [])]
            say(
                f"    page {page:X}h at {' '.join(linear) or 'no linear address'}: "
                f"{len(offsets)} bytes from {offsets[0]:03X}h to {offsets[-1]:03X}h "
                "in every attempt"
            )
        most = max(Counter(a // PAGE for a in self.always).values(), default=0)
        self.expect(
            f"at most {most} bytes of one page differ in every attempt",
            most < PAGE // 4,
        )
        self.once.clear()
        self.always.clear()

    async def held_pages(self, frames: list[int], model: list[bytearray]) -> None:
        """Reads the pages of MEMHOLD.EXE, which nothing changes, in turn with
        other addresses, so that the window of the driver has another page
        before each read. No byte may differ, not even once."""
        reads = wrong = 0
        end = time.monotonic() + HELD_SECONDS
        while time.monotonic() < end:
            other = self.random.randrange(0x100000, self.top - 2 * BLOCK)
            # Not every page of the RAM is known to the memory manager.
            await self.allowed(other, self.random.choice((1, PAGE, 4 * PAGE)))
            n = self.random.randrange(HOLD_PAGES)
            wrong += await self.phys(frames[n], PAGE) != model[n]
            reads += 1
        self.expect(f"{wrong} of {reads} reads of a held page differ", wrong == 0)
        self.expect("at least 500 reads of a held page", reads >= 500)

    async def all_ram(self) -> None:
        say("step 1: all RAM, without the flag for device memory")
        pages = []
        total = stable = wrong = 0
        began = time.monotonic()
        for block in range(0, self.top + 2 * BLOCK, BLOCK):
            for address, length in [(block, BLOCK)] + [
                (block + n * PAGE, PAGE) for n in range(BLOCK // PAGE)
            ]:
                try:
                    same, bad = await self.compare(address, length)
                except GuestError as error:
                    if error.status != proto.E_VXD or error.code != 487:
                        raise
                    continue
                total += length
                stable += same
                wrong += bad
                first = address // PAGE
                pages += range(first, first + length // PAGE)
                if length == BLOCK:
                    break
        took = time.monotonic() - began
        say(f"  {ranges(pages)}")
        say(f"  {total // 1024} KB in {took:.1f} s, {total - stable} bytes changed")
        self.say_differences()
        self.expect(
            f"{wrong} of {stable} bytes differ in every attempt",
            wrong < stable / 1000,
        )
        self.expect("at least 90 % of the RAM was read", total > 0.9 * self.top)
        self.expect(
            "no page of the memory of cards", not set(pages) & set(range(0xA0, 0xF0))
        )
        self.expect("no page above the RAM", pages[-1] < self.top // PAGE)
        for address in (0xFEE00000, 0xFFFF0000):
            self.expect(f"{address:08X} is refused", not await self.allowed(address, 1))

    async def pieces(self) -> None:
        say("step 2: random ranges, and the area of the ROMs")
        stable = wrong = 0
        for _ in range(200):
            length = self.random.choice((1, 2, 4, 4095, 4097, 0xFFFF, BLOCK))
            address = self.random.randrange(0x100000, self.top - 2 * BLOCK)
            same, bad = await self.compare(address, length)
            stable += same
            wrong += bad
        self.say_differences()
        self.expect(
            f"{wrong} of {stable} bytes differ in every attempt",
            wrong < stable / 1000,
        )
        # 32 KB of a video BIOS, which need the flag for device memory, and
        # the BIOS of the machine.
        for address, length, device in ((CARDS, 0x8000, True), (BIOS, BLOCK, False)):
            same, bad = await self.compare(address, length, device)
            self.expect(f"{address:08X}: {bad} of {same} bytes differ", bad == 0)
        self.expect(
            f"{CARDS:08X} is refused without the flag",
            not await self.allowed(CARDS, 1),
        )

    async def writes(self) -> None:
        say("step 3: writes to the pages of MEMHOLD.EXE")
        program, saved = "C:\\MCP9X\\MEMHOLD.EXE", "C:\\MCP9X\\MEMHOLD.BIN"
        await write_file(
            self.client, program, (ROOT / "build/fixtures/MEMHOLD.EXE").read_bytes()
        )
        payload = procmsg.pack_proc_exec(
            0, 0, 1, f"{program} {saved} {HOLD_SECONDS}", "", CODEC
        )
        await self.client.request(proto.PROC_EXEC, payload)
        await asyncio.sleep(3)
        whole = self.whole()
        model = [
            bytearray(
                f"MCP9X-MEMHOLD-{n:02d}".encode()
                + bytes((7 * i + n) & 0xFF for i in range(16, PAGE))
            )
            for n in range(HOLD_PAGES)
        ]
        frames = []
        for page in model:
            places = [
                a for a in range(0, len(whole), PAGE) if whole[a : a + PAGE] == page
            ]
            frames.append(places[0] if len(places) == 1 else -1)
        self.expect(f"every page is in the RAM once: {frames}", -1 not in frames)
        if -1 in frames:
            return
        for n, frame in enumerate(frames):
            length = self.random.choice((1, 2, 3, 4, 100, 2000))
            offset = self.random.randrange(16, PAGE - length)
            data = self.random.randbytes(length)
            await self.client.request(
                proto.HW_PHYS_WRITE, hwmsg.pack_phys_write(frame + offset, data)
            )
            model[n][offset : offset + length] = data
        good = [self.ram(f, PAGE) == m for f, m in zip(frames, model, strict=True)]
        self.expect("the emulator has the written bytes", all(good))
        good = [
            await self.phys(f, PAGE) == m for f, m in zip(frames, model, strict=True)
        ]
        self.expect("the daemon reads the written bytes", all(good))
        await self.held_pages(frames, model)
        # The clock of the guest can be slower than that of the host.
        data = b""
        for _ in range(3 * HOLD_SECONDS):
            await asyncio.sleep(1)
            try:
                data = await read_file(self.client, saved)
            except GuestError:
                continue
            if len(data) == HOLD_PAGES * PAGE:
                break
        self.expect("the program has the written bytes", data == b"".join(model))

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
        say("step 4: memory of the system")
        directory = self.directory
        counts = dict.fromkeys(("equal", "changed", "WRONG", "998", "487"), 0)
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
                counts["WRONG"] += 1
                await self.explain(linear, physical, before, data)
        say(f"  {present} of 400 pages were present; answers: {counts}")
        self.expect("no wrong answer", counts["WRONG"] == 0)
        self.expect("pages of the system were read", counts["equal"] > 100)

    async def explain(
        self, linear: int, physical: int, before: bytes, data: bytes
    ) -> None:
        """Prints the bytes of a wrong answer, and what five more reads of the
        same place return, by its linear and by its physical address."""
        places = [i for i in range(len(data)) if data[i] != before[i]]
        first, last = places[0], places[-1] + 1
        say(
            f"  WRONG at {linear:08X}, physical {physical:08X}, bytes {first} to {last - 1}"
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
        say(f"step 5: {self.args.repeat} reads")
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
        await self.all_ram()
        await self.pieces()
        await self.writes()
        await self.kernel()
        await self.repeat()
        await self.client.ping(b"end")


async def main_async(args: argparse.Namespace) -> int:
    trial = Trial(args)
    try:
        await trial.run()
    finally:
        await trial.client.close()
    say(f"{trial.failed} readings not as expected")
    return 1 if trial.failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("--guest", required=True, metavar="ADDRESS")
    parser.add_argument("--vm", required=True, help="name of the VM")
    parser.add_argument("--secret", default="test-secret")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--repeat", type=int, default=3000, metavar="COUNT")
    logging.getLogger("mcp9x_bridge").setLevel(logging.ERROR)
    return asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
