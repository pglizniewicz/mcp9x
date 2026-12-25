#!/usr/bin/env python3
"""Shows the interrupt line of the emulated network card, as 86Box holds it.

    python3 tools/picstate.py VM [--binary FILE] [--samples COUNT]

86Box counts for each interrupt line how many devices assert it, and the
emulated RTL8029AS keeps a record of whether it asserts its line. A restart of
the guest clears the count and not the state of the card (docs/TESTING.md,
"Phase 4: starts that stop at the logo, and starts without the network"). In
the start after such a restart, a guest whose card asserted its line at that
moment had no network. By the code of 86Box the card then raises no interrupt
until a hard reset or a cold start of the emulator; the end of that state
was not measured.

The tool reads the memory of the emulator process and does not stop it. It
takes COUNT samples, 2 ms apart, and prints each different state with the
number of its samples. The last line names the state of the card:

  lost       the card asserts its line, and no line has a count above 0
  asserted   the card asserts its line, and a line has a count above 0
  idle       the card does not assert its line
  changing   the card changed its line during the sample

"asserted" in nearly all samples means that nothing serves the interrupt.
After a restart in that state the count can be -1.

The offsets of the structures are those of the 86Box commit 9470f9792. The
binary needs its symbols. The exit status is 0 when the state was read.
"""

from __future__ import annotations

import argparse
import collections
import struct
import subprocess
import time
from pathlib import Path
from typing import BinaryIO

BINARY = Path.home() / "sw/86box/86Box-auto-9470f979/86Box"
SYMBOLS = ("pic", "pic2", "devices", "device_priv", "rtl8029as_device")
# The number of entries of `devices` and of `device_priv`.
DEVICES = 512
# Offsets in pic_t: imr, isr and irr, and the count for each line.
PIC_SIZE = 0x38
PIC_IMR, PIC_ISR, PIC_IRR = 4, 5, 6
PIC_LINES = 24
# Offset in nic_t: whether the card asserts its line.
NIC_ASSERTED = 17


def process_of(vm: str) -> int:
    found = subprocess.run(
        ["pgrep", "-f", f"86Box -P .*/{vm} "],
        stdout=subprocess.PIPE,
        text=True,
        check=False,
    ).stdout.split()
    if len(found) != 1:
        raise SystemExit(f"{len(found)} emulators run {vm}")
    return int(found[0])


def symbols(binary: Path) -> dict[str, int]:
    out = subprocess.run(
        ["nm", str(binary)], stdout=subprocess.PIPE, text=True, check=True
    ).stdout
    rows = (line.split() for line in out.splitlines())
    found = {row[2]: int(row[0], 16) for row in rows if len(row) == 3}
    missing = [name for name in SYMBOLS if name not in found]
    if missing:
        raise SystemExit(f"{binary} has no symbol {', '.join(missing)}")
    return found


class Emulator:
    def __init__(self, memory: BinaryIO, symbols: dict[str, int]) -> None:
        self.memory = memory
        self.symbols = symbols
        self.card = self._card()

    def read(self, address: int, size: int) -> bytes:
        self.memory.seek(address)
        return self.memory.read(size)

    def _card(self) -> int:
        """The address of the nic_t of the RTL8029AS."""
        form = f"<{DEVICES}Q"
        kinds, data = (
            struct.unpack(form, self.read(self.symbols[name], DEVICES * 8))
            for name in ("devices", "device_priv")
        )
        for kind, address in zip(kinds, data, strict=True):
            if kind == self.symbols["rtl8029as_device"]:
                return address
        raise SystemExit("the machine has no RTL8029AS")

    def sample(self) -> tuple[str, str]:
        """The state of the card, and the registers of both controllers."""
        before = self.read(self.card + NIC_ASSERTED, 1)[0]
        text: list[str] = []
        counts: list[int] = []
        for name in ("pic", "pic2"):
            raw = self.read(self.symbols[name], PIC_SIZE)
            lines = struct.unpack_from("<8i", raw, PIC_LINES)
            counts += lines
            text.append(
                f"{name}: imr {raw[PIC_IMR]:02X} isr {raw[PIC_ISR]:02X} "
                f"irr {raw[PIC_IRR]:02X} lines {' '.join(map(str, lines))}"
            )
        asserted = self.read(self.card + NIC_ASSERTED, 1)[0]
        if before != asserted:
            state = "changing"
        elif not asserted:
            state = "idle"
        else:
            state = "asserted" if max(counts) > 0 else "lost"
        return state, f"card asserted {asserted}; {'; '.join(text)}"


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("vm")
    parser.add_argument("--binary", type=Path, default=BINARY)
    parser.add_argument("--samples", type=int, default=200, metavar="COUNT")
    args = parser.parse_args()
    seen: collections.Counter[tuple[str, str]] = collections.Counter()
    process = Path(f"/proc/{process_of(args.vm)}/mem")
    with process.open("rb", buffering=0) as memory:
        emulator = Emulator(memory, symbols(args.binary))
        for _ in range(args.samples):
            seen[emulator.sample()] += 1
            time.sleep(0.002)
    states: collections.Counter[str] = collections.Counter()
    for (state, text), count in seen.most_common():
        print(f"{count:4} x {text}")
        states[state] += count
    print(" ".join(f"{state} {count}" for state, count in states.most_common()))


if __name__ == "__main__":
    main()
