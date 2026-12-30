#!/usr/bin/env python3
"""Checks the installation and the removal of MCP9X.EXE on a test VM.

    python3 -I tools/install_check.py VM ADDRESS LABEL [--wake]

    python3 -I tools/install_check.py win98se-p55t2p4-mcp9x 10.0.9.98 win98se

Run it on the host, outside the network namespace of the VMs
(docs/TESTING.md). VM is the name given to start-auto.sh of
86box-vm-tools, ADDRESS the address of the guest, LABEL the name of the
directory records/install/LABEL, where the screenshots and the files of
the run go; `make clean` does not delete that directory. What the tool
prints is the record of the run.

The guest must be at its desktop, without an open window, with the test
daemon installed (C:\\MCP9X\\MCP9XD.EXE, tests/guest/MCP9X.INI), and
nothing else may use the guest or its automation socket meanwhile. The
program under test is the release build (--exe, default
build/MCP9X.EXE) with the sample settings of pkg/MCP9X.INI, in which
only Secret and Bridge are filled in. It is installed in
"C:\\Program Files\\MCP9X", a path with a space. The fixture
PORTHOLD.EXE (--hold, default build/fixtures/PORTHOLD.EXE) has a TCP
port or a view of the memory of the daemon where a step says so, and
with /names it tells the batch files of steps 0 and 10 whether a daemon
exists.

The steps, each with its checks:

 0. /install while another program has the port of the daemon:
    PORTHOLD.EXE has port 9801, and that is the Port of the MCP9X.INI
    in C:\\MCP9XP. First /install /quiet there, from a batch file that
    the test daemon starts. No window is in the middle of the screen in
    30 s. The exit status is 5. No daemon exists when /install has
    returned and 5 s later, by the exit status of PORTHOLD.EXE /names,
    which the batch file runs before it installs the test daemon again.
    The batch file runs PORTHOLD.EXE /names again after it has
    installed the test daemon, and that run must find a daemon. The log
    of the daemon that could not listen has one start of a worker. The
    port of the test daemon refuses connections for 33 s or more, until
    the batch file has installed the test daemon again.
    Then /install there, typed: the status window within 6 s of the
    command, another text in it 9 s after the command and again 2.5 s
    later, the box 28 to 40 s after the command by the clock of the
    emulated machine. The test daemon is
    installed again with a typed command and reads the text of the box.
 1. /install /quiet while the test daemon runs: the test daemon ends and
    the release build answers, with the secret of its own MCP9X.INI.
 2. /uninstall: the port refuses connections; the box on the screen.
 3. Windows is shut down and the machine started again: the port still
    refuses connections.
 4. /install in a directory without MCP9X.INI: a box, no daemon.
 5. /install: the daemon answers without a restart of Windows; the text
    of the box, which stays open; the hello (no debug commands, no
    driver, no hardware write class); the RunServices value; the
    processes; two files in the directory.
 6. While that box is open, a batch file runs /stop and starts the
    program again: the port refuses connections for less than 10 s.
    Then the box is closed.
 7. /stop: the port refuses connections. The program started again: the
    daemon answers and the RunServices value is still there.
 8. The program file is replaced after /stop, by a batch file that the
    daemon starts: the daemon that answers afterwards is the new file.
 9. Windows restarts (SYS_RESET): the daemon answers again, started from
    RunServices. When the step fails, the tool records the screen, the
    state of the emulated network card (tools/picstate.py) and the packet
    counters of the network devices on the host's side, and types three
    commands at Start > Run that write the network settings of Windows
    to files on the guest (PLAN.md section 10, item 24).
10. /install once more. While its box is open and PORTHOLD.EXE has a
    view of the memory of the daemon, a batch file runs /install /quiet
    in a directory whose MCP9X.INI names a Bind address that the
    machine does not have, runs PORTHOLD.EXE /names at once and 5 s
    later, runs /install /quiet of the installed program and PORTHOLD.EXE
    /names again: the exit statuses 4 and 0 of the two /install; no
    daemon after the first and a daemon after the second, by the exit
    statuses of PORTHOLD.EXE; one start of a worker in the log of the
    first; the port refuses connections for less than 30 s (17.5 s on
    Windows 95; 13.5 s with a batch file that ran PORTHOLD.EXE once, for
    the wait of 5 s, and not twice).
11. /install in that directory, typed: a box, less than 10 s after the
    command. It stays open.
12. /uninstall /quiet, the test daemon installed again; it reads the
    text of the box of step 11; the files and the three directories
    are deleted through the test daemon.

Before step 1, on Windows 95, the tool checks that a box is drawn above
a topmost window. The window is the Welcome window of Windows 95, which
the tool starts through the test daemon (WELCOME.EXE) when it is not on
the screen. The command is that of step 4, the box is looked for as in
the other steps, and its screenshot is topmost.png. Step 0 runs while
that window is on the screen, so its status window and its box are
looked for above it too. Afterwards the tool closes the Welcome window
that it started. On the other systems the tool has no topmost window
to test with; it says that the check is left out, and step 0 runs
without one.

Where no daemon runs, the tool types into Start > Run through the
automation socket (as tools/vmctl.py does) and looks at the screen. It
types the command line only when the Run dialog is on the screen. It
saves a screenshot of the status window (status.png, and
status-count.png 9 s after the command) and of each box that a typed
command shows, except that of step 10: topmost.png, portinuse.png,
uninstall.png, noini.png and badbind.png; install.png is the screen of
step 5. A daemon reads
the text of the boxes of steps 0, 5, 10 and 11; the text of the status
window and of the other boxes is checked by a person. The tool closes
a box with Enter where no daemon reads it. The RunServices key is exported with
regedit after steps 2, 4 and 11 and after the /uninstall of step 12,
and the exports are read in step 12.

A batch file gets the exit status of /install through "start /w" and
"if errorlevel"; it writes the statuses to C:\\MCP9X\\ICEXIT.TXT, and
the tool reads that file when a daemon answers again.

A box is on the screen when the picture differs from the one taken
before the command in a rectangle around the middle of the screen, above
the taskbar, that is 120 to 520 pixels wide and 110 to 300 high, has
its middle within 16 pixels of the middle column, and is the same in
two looks half a second apart. The status window is such a rectangle
60 to 104 pixels high, the same in two looks 0.3 s apart: it has no
row with a button. The colours of the
desktop and of the title bar are no part of that test: the desktop of
a Windows 98 SE guest was dark blue after one of its starts, as an
active title bar is (docs/TESTING.md). The tool prints whether the
title bar of the box is that of an active window. It presses Enter only
then, because Enter goes to the window that has the focus. If a box
that Enter should close does not have the focus, the steps stop, and
step 12 closes it. The picture before the
command is taken until two in a row have one size. When a later picture
has another size than it, no box is found; the tool then prints both
sizes and saves the first picture as before.png. That happened once, in
step 2 of a run on Windows 98 SE, and the cause was not found
(docs/TESTING.md).

The tool runs the part that talks to the daemon as a process of its own
inside the namespace (`vmnet.sh exec`), once per step. With --wake it
presses Shift before a step when it has sent no key for a minute: a
Windows 95 guest suspends after some minutes without input and then
does not answer on the network. It presses no key between a command
that it typed and the box of that command: on Windows 95 the box of
/uninstall appeared without the focus when Shift followed the Enter of
Start > Run at once (docs/TESTING.md).

When a step cannot go on, the tool still runs step 12. When Windows does
not reach the "safe to turn off" screen in step 3, the tool stops
without changing the VM, which then has no daemon: the screenshot
shutdown-failed.png shows the screen.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import socket
import struct
import subprocess
import sys
import time
import traceback
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
BOX86 = Path(os.environ.get("BOX86_HOME") or "~/sw/86box").expanduser()
VMNET = BOX86 / "tools" / "vmnet.sh"
START = BOX86 / "tools" / "start-auto.sh"
SAFE_STAYS = 10.0   # s to wait at the "safe to turn off" screen before a reset

KIT = "C:\\MCP9X"                   # the test daemon and the files of this tool
HOME = "C:\\Program Files\\MCP9X"   # the installation under test
BARE = "C:\\MCP9XN"                 # MCP9X.EXE without MCP9X.INI; from step 10 on with a foreign Bind
HELD = "C:\\MCP9XP"                 # MCP9X.EXE whose port another program has
TEST_DAEMON = KIT + "\\MCP9XD.EXE"
RUN_KEY = "Software\\Microsoft\\Windows\\CurrentVersion\\RunServices"
RELEASE_SECRET = "install-check"
# An address of TEST-NET-3 (RFC 5737): no machine of the bench has it.
FOREIGN_BIND = "203.0.113.7"
PORT = 9800
HELD_PORT = 9801                    # the Port of the directory HELD
HOLD_SECONDS = 600                  # for so long PORTHOLD.EXE has that port
EXITS = KIT + "\\ICEXIT.TXT"        # exit statuses that a batch file wrote
CODEC = "cp1252"
WM_CLOSE, WM_COMMAND = 0x0010, 0x0111
WS_EX_TOPMOST = 0x0008
SS_TYPEMASK, SS_ICON = 0x1F, 0x03
WIN_KEY = "0x15b"                   # left Windows key, scancode E0 5B
WAKE_AFTER = 60.0                   # --wake: seconds without a key before Shift
TASKBAR_ROWS = 30                   # rows at the bottom that no box test reads
MIDDLE_COLUMNS = 120                # columns in which the rows of a box are looked for
GAP = 3                             # equal rows or columns that a box may have inside
BOX_WIDTH = (120, 520)              # the least and the largest width of a box, in pixels
BOX_HEIGHT = (110, 300)             # the least and the largest height
STATUS_HEIGHT = (60, 104)           # of the status window, which has no row with a button
WINDOW_SIZE = (100, 40)             # a difference of this width and height is a window
BOX_OFF_CENTRE = 16                 # pixels between its middle and the screen's
NO_DAEMON = 4                       # exit statuses of PORTHOLD.EXE /names: neither name of
A_DAEMON = 7                        # a daemon exists; the mutex and the stop event exist
RUN_DIALOG_WIDTH = 250              # the Run dialog is wider, the Start menu is not

BOX_TEXT_MAX = 640        # the size of the text buffer of cmd_install() in super.c
BOX_INSTALLED = "MCP9X is installed and running."
# The last paragraph of the box of an /install whose daemon does not run.
BOX_VALUE_STAYS = (
    "\n\n/install has set MCP9X to start with Windows, so it will be started the next "
    "time Windows starts. To undo that, run MCP9X.EXE /uninstall."
)
BOX_PORT_IN_USE = (
    f"MCP9X is installed, but it is not running: another program uses port {HELD_PORT} "
    "(Winsock error 10048).\n\nClose that program, or change the Port line under [mcp9x] "
    "in MCP9X.INI and the port in the configuration of the bridge. Then run /install again."
    + BOX_VALUE_STAYS
)
BOX_BAD_BIND = (
    f"MCP9X is installed, but it is not running: {FOREIGN_BIND}, the Bind address of "
    "MCP9X.INI, is not an address of this machine (Winsock error 10049).\n\nIn MCP9X.INI, "
    'set Bind to an address of this machine, or put a ";" in front of the Bind line. Then run '
    "/install again." + BOX_VALUE_STAYS
)

# Exit status of the step "cover" when no check of it failed: a topmost
# window was on the screen already (0), the tool started it, or the
# check is left out.
COVER_STARTED = 3
COVER_LEFT_OUT = 4

EXPORTS = {
    "ICRSU.REG": "after /uninstall (step 2)",
    "ICRSN.REG": "after /install without MCP9X.INI (step 4)",
    "ICRSL.REG": "after /install of a daemon that cannot listen (step 11)",
    "ICRSE.REG": "after the last /uninstall (step 12)",
}
BATCHES = ("ICPORT.BAT", "ICCYC.BAT", "ICSWAP.BAT", "ICNOL.BAT")
# What the tool leaves in the directory KIT besides the exports.
KIT_FILES = (*BATCHES, "ICNEW.EXE", "ICEXIT.TXT", "PORTHOLD.EXE")


def say(text: str) -> None:
    print(text, flush=True)


class Abort(Exception):
    """The run cannot go on; step 12 still runs."""


class Stop(Exception):
    """The VM is in a state that step 12 cannot work in; the run ends."""


class Checks:
    """The checks of a run, kept in a file that both parts append to."""

    def __init__(self, out: Path) -> None:
        self.path = out / "checks.txt"

    def note(self, ok: bool, text: str) -> bool:
        say(f"  {'ok    ' if ok else 'FAILED'} {text}")
        with self.path.open("a", encoding="utf-8") as file:
            file.write(f"{'ok' if ok else 'FAILED'}\t{text}\n")
        return ok

    def summary(self) -> int:
        lines = self.path.read_text(encoding="utf-8").splitlines()
        failed = [line.split("\t", 1)[1] for line in lines if line.startswith("FAILED")]
        say(f"=== {len(lines)} checks, {len(failed)} failed")
        for text in failed:
            say(f"  FAILED {text}")
        return 1 if failed or not lines else 0


def run_around(marks: list[int], at: int) -> tuple[int, int] | None:
    """The run of set marks that holds index `at`, as first and last + 1.

    Up to GAP marks that are not set may lie inside the run. None when
    the mark at `at` and the GAP marks on each side of it are not set.
    """
    near = [i for i in range(max(0, at - GAP), min(len(marks), at + GAP + 1)) if marks[i]]
    if not near:
        return None
    first = last = near[0]
    while any(marks[max(0, first - GAP - 1) : first]):
        first -= 1
    while any(marks[last + 1 : last + GAP + 2]):
        last += 1
    while not marks[first]:
        first += 1
    while not marks[last]:
        last -= 1
    return first, last + 1


def user_ini(extra: str = "") -> bytes:
    """pkg/MCP9X.INI with Secret and Bridge filled in, as a user fills them.

    `extra` is one more line of the section, placed below Secret.
    """
    text = (ROOT / "pkg" / "MCP9X.INI").read_text(encoding="ascii")
    for key, value in (("Secret", RELEASE_SECRET), ("Bridge", "10.0.9.1")):
        if f"\n{key}=\n" not in text:
            raise SystemExit(f"pkg/MCP9X.INI has no empty {key}= line")
        text = text.replace(f"\n{key}=\n", f"\n{key}={value}\n{extra}", 1)
        extra = ""
    return text.replace("\n", "\r\n").encode("ascii")


def names_lines(seconds: int) -> str:
    """Lines of a batch file that run PORTHOLD.EXE /names after `seconds`
    and append its exit status to the file EXITS: NO_DAEMON without a
    daemon, A_DAEMON when the mutex of a supervisor and the stop event
    both exist. MCP9X.EXE itself finds a daemon by these two names. The
    batch file runs the command before the next /install, which stops a
    daemon that it finds. The test daemon reads the file afterwards."""
    return f"start /w {KIT}\\PORTHOLD.EXE 0 {seconds} /names\r\n" + status_lines()


def status_lines() -> str:
    """Lines of a batch file that append the exit status of the command
    before them to the file EXITS.

    "if errorlevel N" holds for a status of N or more: the file gets a
    word for every number up to the status, and "end" after them. Every
    number has a line of its own: of a "for" line with these commands,
    COMMAND.COM of Windows 95 sent the first output to the file and the
    others to the screen (docs/TESTING.md).
    """
    lines = [f"if errorlevel {n} echo exit{n} >> {EXITS}\r\n" for n in range(8)]
    return "".join(lines) + f"echo end >> {EXITS}\r\n"


def statuses(text: str) -> list[int]:
    """The exit statuses in the text of the file EXITS, one for each "end"."""
    found, last = [], -1
    for word in text.split():
        if word == "end":
            found.append(last)
            last = -1
        elif word.startswith("exit") and word[4:].isdigit():
            last = max(last, int(word[4:]))
    return found


def second_build(program: bytes) -> bytes:
    """The program with another time stamp in its header: a second file that runs alike.

    The time stamp is the third field of the file header of the PE
    file, 8 bytes behind the signature that the field at 0x3C names.
    """
    at = struct.unpack_from("<I", program, 0x3C)[0] + 8
    stamp = struct.unpack_from("<I", program, at)[0]
    return program[:at] + struct.pack("<I", (stamp + 1) & 0xFFFFFFFF) + program[at + 4 :]


# ---- the part on the host: the screen and the keyboard of the VM -------


class Host:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.vm: str = args.vm
        self.out = ROOT / "records" / "install" / args.label
        self.out.mkdir(parents=True, exist_ok=True)
        self.checks = Checks(self.out)
        self.checks.path.write_text("", encoding="utf-8")
        self.exported: list[str] = []
        self.last_key = 0.0     # time.monotonic() of the last key sent
        self.typed = 0.0        # time.monotonic() of the Enter of the last typed command
        self.typed_machine = 0.0    # machine() at that Enter
        self.box_machine = 0.0  # seconds of the machine from that Enter to the last box
        self.left_box = False   # the box of step 11 is open, for step 12 to read
        self.before: Image.Image | None = None  # the screen before the typed command
        self.odd_size = False   # a screen of another size than `before` was reported

    def vmctl(self, *words: str, timeout: float = 320.0) -> tuple[int, str]:
        done = subprocess.run(
            [sys.executable, "-I", str(ROOT / "tools" / "vmctl.py"), self.vm, *words],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return done.returncode, (done.stdout + done.stderr).strip()

    def machine(self) -> float:
        """The seconds that the emulated machine has run, by the emulator.

        An emulator under load runs its machine slower than the clock of
        the host: a wait of the daemon that takes 30 s on the machine was
        seen to take 42 s of the host on the Windows 98 SE guest.
        """
        code, text = self.vmctl("status")
        if code != 0:
            raise Abort(f"vmctl status: {text}")
        return int(json.loads(text)["ms"]) / 1000.0

    def wake(self) -> bool:
        """Presses Shift when no key was sent for a minute; True when it did."""
        if not self.args.wake or time.monotonic() - self.last_key < WAKE_AFTER:
            return False
        self.vmctl("keys", "shift")
        self.last_key = time.monotonic()
        time.sleep(3.0)
        return True

    def guest(self, step: str, *words: str) -> bool:
        """Runs a step of the part that talks to the daemon."""
        return self.guest_status(step, *words) == 0

    def guest_command(self, step: str, *words: str) -> list[str]:
        return [
            str(VMNET), "exec", "uv", "run", "--quiet", "--project", str(ROOT / "bridge"),
            "python", str(Path(__file__).resolve()), self.vm, self.args.address,
            self.args.label, *words, "--guest-step", step, "--exe", self.args.exe,
            "--hold", self.args.hold, "--test-secret", self.args.test_secret,
        ]

    def guest_status(self, step: str, *words: str) -> int:
        """Runs such a step; returns its exit status, 1 after a failed check."""
        self.wake()
        return subprocess.run(self.guest_command(step, *words), check=False,
                              timeout=900).returncode

    def need(self, ok: bool, step: int) -> None:
        if not ok:
            raise Abort(f"step {step} had a failed check; steps {step + 1} to 11 did not run")

    def send(self, *words: str) -> None:
        """Keys or text for the guest."""
        code, text = self.vmctl(*words)
        if code != 0:
            raise Abort(f"vmctl {words[0]} failed: {text}")
        self.last_key = time.monotonic()

    def run_dialog(self) -> bool:
        """Whether the Run dialog is on the screen.

        It is when the lower left quarter of the screen, above the
        taskbar, differs from the picture before the command over a width
        of RUN_DIALOG_WIDTH pixels or more. On Windows 95 the Run dialog
        is 348 pixels wide and the Start menu 164 (docs/TESTING.md).
        """
        from PIL import ImageChops

        now = self.frame()
        if self.before is None or now.size != self.before.size:
            return False
        width, height = now.size
        area = (0, height // 2, width // 2, height - TASKBAR_ROWS)
        differs = ImageChops.difference(now.crop(area), self.before.crop(area)).getbbox()
        return differs is not None and differs[2] - differs[0] >= RUN_DIALOG_WIDTH

    def type_run(self, line: str) -> None:
        """Start > Run with the command line.

        The line is typed when the Run dialog is on the screen. In one
        run on Windows Me Win+R opened no dialog, and the typed text went
        to the icons of the desktop (docs/TESTING.md); after such a
        Win+R the tool presses Esc and Win+R once more. Delete before
        Enter removes what the dialog may have added to the typed text
        from the commands it remembers.
        """
        if "\\n" in line:
            raise Abort(f"vmctl type would read a line break in {line!r}")
        self.wake()
        self.before = self.steady_frame()
        say(f"  Start > Run: {line}")
        for last in (False, True):
            self.send("keys", WIN_KEY + "+r")
            time.sleep(2.0)
            if self.run_dialog():
                break
            self.shot("no-run-dialog")
            if last:
                raise Abort("Win+R opened no Run dialog, twice")
            say("  Win+R opened no Run dialog; Esc, and Win+R once more")
            self.send("keys", "esc")
            time.sleep(1.5)
        self.send("type", line)
        time.sleep(0.3)
        self.send("keys", "delete", "enter")
        self.typed = time.monotonic()
        self.typed_machine = self.machine()

    def frame(self) -> Image.Image:
        """The screen of the VM as an RGB image of Pillow."""
        from PIL import Image

        path = self.out / "screen.tmp.png"
        code, text = self.vmctl("shot", str(path))
        if code != 0:
            raise Abort(f"no screenshot: {text}")
        with Image.open(path) as image:
            picture = image.convert("RGB")
        path.unlink()
        return picture

    def steady_frame(self) -> Image.Image:
        """The screen, taken again until two pictures in a row have one size."""
        last = self.frame()
        for _ in range(10):
            time.sleep(0.3)
            now = self.frame()
            if now.size == last.size:
                return now
            say(f"  a screenshot had {last.size[0]}x{last.size[1]} pixels and the next one "
                f"{now.size[0]}x{now.size[1]}; taking another")
            last = now
        raise Abort("the size of the screen changed in each of ten screenshots")

    def changed(self) -> tuple[Image.Image, tuple[int, int, int, int] | None]:
        """The screen now, and the rectangle around its middle in which it
        differs from the screen before the typed command.

        The rectangle is None when the two pictures are equal in the
        middle of the screen. Its rows are those that differ in the
        columns of the middle and that reach the middle row without a gap
        of more than GAP rows; its columns are those that differ in these
        rows and reach the middle column likewise. A change elsewhere, as
        the focus mark of a desktop icon, is no part of it.
        """
        from PIL import ImageChops

        now = self.frame()
        width, height = now.size
        if self.before is None or self.before.size != now.size:
            if self.before is not None and not self.odd_size:
                self.odd_size = True
                self.before.save(self.out / "before.png")
                say(f"  the screen before the command had {self.before.size[0]}x"
                    f"{self.before.size[1]} pixels (saved as before.png), the screen now "
                    f"has {width}x{height}")
            return now, (0, 0, width, height)
        height -= TASKBAR_ROWS
        area = (0, 0, width, height)
        red, green, blue = ImageChops.difference(now.crop(area), self.before.crop(area)).split()
        differs = ImageChops.lighter(ImageChops.lighter(red, green), blue)
        middle = (width // 2 - MIDDLE_COLUMNS // 2, 0, width // 2 + MIDDLE_COLUMNS // 2, height)
        rows = run_around(differs.crop(middle).getprojection()[1], (height + TASKBAR_ROWS) // 2)
        if rows is None:
            return now, None
        columns = run_around(differs.crop((0, rows[0], width, rows[1])).getprojection()[0],
                             width // 2)
        if columns is None:
            return now, None
        return now, (columns[0], rows[0], columns[1], rows[1])

    def shot(self, name: str) -> None:
        code, text = self.vmctl("shot", str(self.out / f"{name}.png"))
        say(f"  screenshot {text}" if code == 0 else f"  no screenshot: {text}")

    def restart_dump(self) -> None:
        """Records the state of the machine after a failed step 9 (PLAN.md
        section 10, item 24).

        The state of the network card in the emulator and the packet
        counters of the network devices on the host's side come first:
        they need no answer of the emulator, and when no daemon has
        answered, the tool has sent nothing to the guest since the failed
        check. Then come the screen and the state that the emulator
        reports. Then three commands are typed at Start > Run, which
        works only when the Run dialog opens: they write the network
        settings and the connections of Windows to files in the directory
        of the test daemon. Last the screen is saved once more. Nothing
        here is a check. A part that ends with an exception is reported
        and does not end the run; a command that fails leaves its error
        text in the output or in the file of its part.
        """
        say("  step 9 failed: the state of the machine is recorded")
        for what, record in (
            ("the network card", self.dump_card),
            ("the packet counters", self.dump_counters),
            ("the screen", lambda: self.shot("step9")),
            ("the state of the emulator", self.dump_status),
            ("the commands at Start > Run", self.dump_typed),
            ("the screen after the commands", lambda: self.shot("step9-typed")),
        ):
            try:
                record()
            except Exception as exc:  # noqa: BLE001
                # After a failure here the tool must still report the
                # failed check of step 9 and run step 12.
                say(f"  {what}: not recorded ({type(exc).__name__}: {exc})")

    def dump_card(self) -> None:
        card = subprocess.run(
            [sys.executable, "-I", str(ROOT / "tools" / "picstate.py"), self.vm],
            capture_output=True, text=True, timeout=120, check=False,
        )  # fmt: skip
        (self.out / "step9-card.txt").write_text(card.stdout + card.stderr)
        say(f"  tools/picstate.py: {(card.stdout + card.stderr).strip().splitlines()[-1:]}")

    def dump_counters(self) -> None:
        counters = ""
        for _ in range(2):
            done = subprocess.run(
                [str(VMNET), "exec", "cat", "/proc/net/dev"],
                capture_output=True, text=True, timeout=60, check=False,
            )  # fmt: skip
            counters += f"{time.strftime('%T')}\n{done.stdout}{done.stderr}\n"
            time.sleep(5.0)
        (self.out / "step9-netdev.txt").write_text(counters)
        say("  the packet counters of the host's side are in step9-netdev.txt")

    def dump_status(self) -> None:
        for words in (("status",), ("screen",)):
            say(f"  vmctl {words[0]}: {self.vmctl(*words)[1]}")

    def dump_typed(self) -> None:
        for line in (
            f"command /c ipconfig /all > {KIT}\\S9IPCFG.TXT",
            f"winipcfg /all /batch {KIT}\\S9WIPCFG.TXT",
            f"command /c netstat -an > {KIT}\\S9NETST.TXT",
        ):
            self.type_run(line)
            time.sleep(8.0)
        say(f"  the files S9IPCFG.TXT, S9WIPCFG.TXT and S9NETST.TXT are in the directory {KIT} "
            "on the guest's disk if the commands wrote them")

    @staticmethod
    def window_at(rect: tuple[int, int, int, int] | None, width: int,
                  heights: tuple[int, int]) -> bool:
        """Whether the rectangle is that of a window of MCP9X.EXE in the
        middle of a screen `width` pixels wide: a box with BOX_HEIGHT, the
        status window with STATUS_HEIGHT."""
        if rect is None:
            return False
        left, top, right, bottom = rect
        return (
            BOX_WIDTH[0] <= right - left <= BOX_WIDTH[1]
            and heights[0] <= bottom - top <= heights[1]
            and abs((left + right) - width) <= 2 * BOX_OFF_CENTRE
        )

    @staticmethod
    def title_active(picture: Image.Image, rect: tuple[int, int, int, int]) -> bool:
        """Whether the title bar of the window in the rectangle has more of
        the blue of an active title bar than of the grey of an inactive
        one.

        The rows 5 to 17 of the rectangle are read, without 8 columns at
        each side: they lie in the title bar, so that the desktop around
        the window is not counted. The blue is (0, 0, 128) on Windows 95.
        On Windows Me the bar runs from (32, 74, 131) at its left to
        (156, 189, 230) at its right, on a screen of 16-bit colour.
        """
        left, top, right, _ = rect
        blue = grey = 0
        for y in range(top + 5, top + 18, 2):
            for x in range(left + 8, right - 8, 2):
                r, g, b = picture.getpixel((x, y))
                if b > 100 and b - r > 40 and b - g > 30:
                    blue += 1
                elif max(r, g, b) - min(r, g, b) <= 8 and 120 <= r <= 136:
                    grey += 1
        return blue > grey

    def no_window(self, seconds: float, what: str) -> None:
        """Checks that no window comes to the middle of the screen for so
        many seconds.

        A window is a difference from the picture before the command that
        is WINDOW_SIZE or larger. The mouse pointer of the bench guests is
        in the middle of the screen and has an hourglass next to it while
        a program starts: that difference is smaller.
        """
        started = time.monotonic()
        seen = None
        while seen is None and time.monotonic() - started < seconds:
            rect = self.changed()[1]
            if (rect is not None and rect[2] - rect[0] >= WINDOW_SIZE[0]
                    and rect[3] - rect[1] >= WINDOW_SIZE[1]):
                seen = rect
            time.sleep(0.5)
        if seen is not None:
            self.shot("window")
            say(f"  the screen differs from the one before the command in {seen}")
        self.checks.note(seen is None, f"{what}: no window in the middle of the screen "
                                       f"in {seconds:g} s")

    @staticmethod
    def text_differs(one: Image.Image, two: Image.Image,
                     rect: tuple[int, int, int, int]) -> bool:
        """Whether two pictures of the screen differ in the rectangle,
        without the square in which the mouse pointer of the bench guests
        is drawn: from 8 pixels left of and above the middle of the screen
        to 40 pixels right of and below it."""
        from PIL import ImageChops, ImageDraw

        if one.size != two.size:
            say(f"  two pictures of the screen have the sizes {one.size} and {two.size}")
            return False
        difference = ImageChops.difference(one.crop(rect), two.crop(rect))
        x, y = one.size[0] // 2 - rect[0], one.size[1] // 2 - rect[1]
        ImageDraw.Draw(difference).rectangle((x - 8, y - 8, x + 40, y + 40), fill=(0, 0, 0))
        return difference.getbbox() is not None

    def status_window(self, name: str, seconds: float, what: str) -> None:
        """Waits for the status window of the typed command and looks at
        it twice more: its text changes when the worker has tried a port
        in use for 3 s, and then with every second."""
        last = None
        while True:
            picture, rect = self.changed()
            if self.window_at(rect, picture.size[0], STATUS_HEIGHT) and rect == last:
                break
            last = rect
            if time.monotonic() - self.typed >= seconds:
                self.shot(name)
                say(f"  the screen differs from the one before the command in {rect}")
                self.checks.note(False, f"{what}: no status window on the screen "
                                        f"{seconds:g} s after the command")
                return
            time.sleep(0.3)
        self.checks.note(True, f"{what}: the status window is on the screen "
                               f"{time.monotonic() - self.typed:.1f} s after the command, "
                               f"at {rect}")
        self.shot(name)
        time.sleep(max(0.0, self.typed + 9.0 - time.monotonic()))
        second = self.frame()
        self.shot(name + "-count")
        self.checks.note(self.text_differs(picture, second, rect),
                         f"{what}: the status window shows another text 9 s after the command")
        time.sleep(2.5)
        self.checks.note(self.text_differs(second, self.frame(), rect),
                         f"{what}: the status window shows yet another text 2.5 s later "
                         "(it is expected to count the seconds)")

    def box(self, name: str, seconds: float, what: str, close: bool = True) -> float | None:
        """Waits for the box of the typed command, saves the screen, presses Enter.

        Returns the seconds from the Enter of the command to the box, None
        without a box; box_machine gets the same time by the clock of the
        emulated machine. The status window is no box: it is lower.
        Without `close` the box stays open, for a daemon to read its text
        later.
        """
        started = time.monotonic()
        time.sleep(1.5)         # the Run dialog closes
        last, since = None, 0.0
        while True:
            picture, rect = self.changed()
            if self.window_at(rect, picture.size[0], BOX_HEIGHT) and rect == last:
                break
            if rect != last:
                last, since = rect, time.monotonic() - self.typed
                self.box_machine = self.machine() - self.typed_machine
            if time.monotonic() - started >= seconds:
                self.shot(name)
                say(f"  the screen differs from the one before the command in {rect}")
                self.checks.note(False, f"{what}: no box on the screen after {seconds:g} s")
                return None
            time.sleep(0.5)
        say(f"  a box is on the screen {since:.1f} s after the command "
            f"({self.box_machine:.1f} s of the emulated machine), at {rect}")
        time.sleep(1.0)
        self.shot(name)
        active = self.title_active(picture, rect)
        say(f"  its title bar is that of an {'active' if active else 'inactive'} window")
        if not close:
            self.checks.note(active, f"{what}: the box has the title bar of an active window")
            return since
        if not active:
            raise Abort(f"{what}: the box appeared without the focus, and no key was sent to it")
        self.vmctl("keys", "enter")
        self.last_key = time.monotonic()
        time.sleep(1.5)
        picture, rect = self.changed()
        self.checks.note(
            not self.window_at(rect, picture.size[0], BOX_HEIGHT),
            f"{what}: a box appeared and Enter closed it",
        )
        if rect is not None:
            say(f"  the screen still differs from the one before the command in {rect}")
        return since

    def export(self, name: str) -> None:
        """Has regedit of the guest write the RunServices key to a file."""
        self.type_run(f"regedit /e {KIT}\\{name} HKEY_LOCAL_MACHINE\\{RUN_KEY}")
        self.exported.append(name)
        time.sleep(6.0)

    def emulator_alive(self) -> bool:
        run_dir = os.environ.get("XDG_RUNTIME_DIR", "/tmp")
        try:
            pid = int(Path(run_dir, f"86box-auto-{self.vm}.pid").read_text().split()[0])
            os.kill(pid, 0)
        except (OSError, ValueError, IndexError):
            return False
        return True

    def desktop(self, seconds: float) -> None:
        code, text = self.vmctl("wait", "desktop", str(int(seconds)), timeout=seconds + 60)
        if code != 0:
            self.shot("no-desktop")
            raise Abort(f"no desktop after {seconds:g} s (screen: {text})")
        # The shell takes input some seconds after the taskbar is drawn.
        time.sleep(20.0)
        self.last_key = time.monotonic()    # a guest that has just started is awake

    def cold_start(self) -> None:
        if self.wake():
            time.sleep(12.0)    # a shutdown 3 s after the wake key was ignored
        started = time.monotonic()
        code, text = self.vmctl("shutdown", timeout=260)
        took = time.monotonic() - started
        # A machine that powers itself off ends the emulator, and it can
        # show the "safe to turn off" screen before that. The tool
        # therefore waits up to SAFE_STAYS seconds before it resets a
        # machine at that screen. It starts the emulator when the emulator
        # has ended, before the reset or in the 3 s after it.
        limit = time.monotonic() + (SAFE_STAYS if code == 0 else 30.0)
        while self.emulator_alive() and time.monotonic() < limit:
            time.sleep(0.5)
        was_reset = False
        if self.emulator_alive():
            if code != 0:
                self.shot("shutdown-failed")
                say(f"  vmctl shutdown: {text}")
                say("  Windows did not reach the 'safe to turn off' screen; the VM is")
                say("  left as it is, without a daemon. Look at shutdown-failed.png.")
                self.checks.note(False, "step 3: Windows shut down")
                raise Stop
            say(f"  Windows shut down in {took:.0f} s; power cycle")
            self.vmctl("reset", "hard")
            started = time.monotonic()
            was_reset = True
            time.sleep(3.0)
        if not self.emulator_alive():
            if was_reset:
                say("  the emulator ended after the reset; starting the VM")
            else:
                say("  the machine powered itself off with the shutdown; starting the VM")
            done = subprocess.run(
                [str(START), self.vm], capture_output=True, text=True, check=False
            )
            if done.returncode != 0:
                say(f"  start-auto.sh failed: {done.stdout}{done.stderr}")
                self.checks.note(False, "step 3: the VM started again")
                raise Stop
            started = time.monotonic()
        self.desktop(300)
        say(f"  the desktop is there {time.monotonic() - started:.0f} s after the start")

    # -- the steps -------------------------------------------------------

    def run(self) -> int:
        say(f"=== installation check of {self.args.exe} on {self.vm} ({self.args.address})")
        if not self.guest("prepare"):
            say("  the preparation failed; nothing was installed")
            return 1
        try:
            self.steps()
        except Abort as exc:
            self.checks.note(False, f"the run stopped: {exc}")
        except subprocess.TimeoutExpired as exc:
            self.checks.note(False, f"the run stopped: a command did not end in {exc.timeout:g} s")
        except Stop:
            self.checks.summary()
            return 1
        self.restore()
        return self.checks.summary()

    def port_in_use(self) -> None:
        """Step 0. The test daemon is back when it ends, also after a
        failed check."""
        say("=== step 0: /install while another program has the port")
        say("  /install /quiet, from a batch file")
        self.wake()
        self.before = self.steady_frame()
        quiet = subprocess.Popen(self.guest_command("held"))
        try:
            # The batch file starts some seconds after the step; the
            # worker tries the port for 30 s.
            self.no_window(30, "step 0, /install /quiet")
            ok = quiet.wait(timeout=900) == 0
        finally:
            quiet.kill()
        self.need(ok, 0)
        say("  /install, typed")
        elapsed = None
        try:
            self.type_run(f"{HELD}\\MCP9X.EXE /install")
            self.status_window("status", 6, "step 0")
            elapsed = self.box("portinuse", 90, "step 0", close=False)
            if elapsed is not None:
                self.checks.note(
                    28 <= self.box_machine <= 40,
                    f"step 0: the box appeared {self.box_machine:.1f} s of the emulated machine "
                    f"after the command (28 to 40 s; {elapsed:.1f} s of the host)",
                )
        finally:
            # The box stays open: the test daemon reads its text.
            self.type_run(f"{TEST_DAEMON} /install /quiet")
            time.sleep(3.0)
        self.need(self.guest("freed", "box" if elapsed is not None else "nobox"), 0)

    def before_one(self) -> None:
        """What runs while a topmost window is on the screen, where the
        tool knows one: the box of step 4, and step 0."""
        say("=== before step 1: a topmost window on the screen")
        status = self.guest_status("cover")
        covered = status in (0, COVER_STARTED)
        try:
            if covered:
                say("=== before step 1: a box above the topmost window")
                self.type_run(f"{BARE}\\MCP9X.EXE /install")
                self.box("topmost", 15, "above the Welcome window")
            self.port_in_use()
        finally:
            if covered:
                self.guest("uncover", "close" if status == COVER_STARTED else "leave")

    def steps(self) -> None:
        self.before_one()

        say("=== step 1: /install /quiet while the test daemon runs")
        self.need(self.guest("replace"), 1)

        say("=== step 2: /uninstall")
        self.type_run(f'"{HOME}\\MCP9X.EXE" /uninstall')
        self.guest("gone")
        self.box("uninstall", 25, "step 2")
        self.export("ICRSU.REG")

        say("=== step 3: Windows shut down and started again, no daemon installed")
        self.cold_start()
        self.guest("refused", "15")

        say("=== step 4: /install in a directory without MCP9X.INI")
        self.type_run(f"{BARE}\\MCP9X.EXE /install")
        self.box("noini", 15, "step 4")
        self.guest("refused", "5")
        self.export("ICRSN.REG")

        say("=== step 5: /install")
        self.type_run(f'"{HOME}\\MCP9X.EXE" /install')
        self.need(self.guest("installed"), 5)

        say("=== step 6: /stop and a start while the box of /install is open")
        self.need(self.guest("cycle"), 6)

        say("=== step 7: /stop, then the program started again")
        self.type_run(f'"{HOME}\\MCP9X.EXE" /stop')
        self.guest("gone")
        self.type_run(f'"{HOME}\\MCP9X.EXE"')
        self.need(self.guest("started"), 7)

        say("=== step 8: the program file replaced after /stop")
        self.need(self.guest("swap"), 8)

        say("=== step 9: restart of Windows")
        restarted = self.guest("restart")
        if not restarted:
            self.restart_dump()
        self.need(restarted, 9)
        self.desktop(300)

        say("=== step 10: /install /quiet of a daemon that cannot listen, a box open")
        self.type_run(f'"{HOME}\\MCP9X.EXE" /install')
        self.need(self.guest("pinned"), 10)

        say("=== step 11: /install of a daemon that cannot listen")
        self.type_run(f"{BARE}\\MCP9X.EXE /install")
        elapsed = self.box("badbind", 40, "step 11", close=False)
        self.left_box = elapsed is not None
        if elapsed is not None:
            self.checks.note(
                self.box_machine < 10,
                f"step 11: the box appeared {self.box_machine:.1f} s of the emulated machine "
                f"after the command (less than 10 s; {elapsed:.1f} s of the host)",
            )
        self.guest("refused", "5")
        self.export("ICRSL.REG")

    def restore(self) -> None:
        say("=== step 12: /uninstall /quiet, the test daemon back, the files deleted")
        try:
            self.type_run(f"{BARE}\\MCP9X.EXE /uninstall /quiet")
            time.sleep(8.0)
            self.export("ICRSE.REG")
            self.type_run(f"{TEST_DAEMON} /install /quiet")
            time.sleep(3.0)
            self.guest("finish", *self.exported, *(["BOX"] if self.left_box else []))
        except (Abort, subprocess.TimeoutExpired) as exc:
            self.checks.note(False, f"step 12 stopped: {exc}")


# ---- the part in the namespace: the daemon ---------------------------------


def probe(address: str, port: int = PORT) -> str:
    """One TCP connection to the port: refused, accepted, or silent."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(2.0)
    try:
        sock.connect((address, port))
    except ConnectionRefusedError:
        return "refused"
    except OSError:
        return "silent"
    finally:
        sock.close()
    return "accepted"


class Guest:
    def __init__(self, args: argparse.Namespace) -> None:
        # The modules of the bridge exist only in its environment.
        from mcp9x_bridge import fsmsg, procmsg, proto, regmsg, uimsg
        from mcp9x_bridge.client import GuestClient
        from mcp9x_bridge.errors import BridgeError, GuestError

        self.fsmsg, self.procmsg, self.proto = fsmsg, procmsg, proto
        self.regmsg, self.uimsg = regmsg, uimsg
        self.GuestClient, self.BridgeError, self.GuestError = GuestClient, BridgeError, GuestError
        self.args = args
        self.address: str = args.address
        self.out = ROOT / "records" / "install" / args.label
        self.checks = Checks(self.out)
        self.program = Path(args.exe).read_bytes()
        self.holder = Path(args.hold).read_bytes()
        self.failed = False
        self.status = 0         # exit status of a step without a failed check

    def check(self, ok: bool, text: str) -> bool:
        if not ok:
            self.failed = True
        return self.checks.note(ok, text)

    # -- sessions --------------------------------------------------------

    async def session(self, secret: str, seconds: float, what: str):
        """A client with a session, or None after `seconds` without one."""
        started = time.monotonic()
        while True:
            client = self.GuestClient(
                self.address, PORT, secret.encode(), connect_timeout=3.0,
                backoff_initial=0.3, backoff_max=1.0,
            )
            try:
                await client.connect()
            except self.BridgeError as exc:
                await client.close()
                if time.monotonic() - started >= seconds:
                    self.check(False, f"{what}: no session in {seconds:g} s ({exc})")
                    return None
                await asyncio.sleep(0.5)
                continue
            say(f"  {what}: a session after {time.monotonic() - started:.1f} s")
            return client

    async def ended(self, client, seconds: float) -> float | None:
        started = time.monotonic()
        while client.connected:
            if time.monotonic() - started >= seconds:
                return None
            await asyncio.sleep(0.05)
        return time.monotonic() - started

    # -- commands of the daemon ------------------------------------------

    async def write(self, client, path: str, data: bytes) -> None:
        offset, flags = 0, self.proto.FS_WRITE_CREATE
        while True:
            part = data[offset : offset + 0x8000]
            payload = self.fsmsg.pack_fs_write(path, offset, flags, part, CODEC)
            self.fsmsg.parse_fs_write(await client.request(self.proto.FS_WRITE, payload))
            offset += len(part)
            flags = 0
            if offset >= len(data):
                return

    async def read(self, client, path: str) -> bytes:
        data = b""
        while True:
            payload = self.fsmsg.pack_fs_read(path, len(data), 0x8000, CODEC)
            size, part = self.fsmsg.parse_fs_read(await client.request(self.proto.FS_READ, payload))
            data += part
            if len(data) >= size or not part:
                return data

    async def quiet(self, client, cmd: int, path: str) -> str:
        """A command that takes a path, as FS_MKDIR; returns "" or the error."""
        try:
            await client.request(cmd, self.fsmsg.pack_path(path, CODEC))
        except self.GuestError as exc:
            return str(exc)
        return ""

    async def names(self, client, directory: str) -> list[str] | None:
        """The names in a directory, None when it cannot be listed."""
        try:
            answer = await client.request(
                self.proto.FS_LIST, self.fsmsg.pack_fs_list(directory, "*", 100, CODEC)
            )
        except self.GuestError:
            return None
        entries = self.fsmsg.parse_fs_list(answer, CODEC)["entries"]
        return sorted(str(e["name"]).upper() for e in entries if e["name"] not in (".", ".."))

    async def run_value(self, client) -> str | None:
        """The RunServices value MCP9X, None when there is none."""
        root = self.regmsg.root_value("HKLM")
        answer = await client.request(
            self.proto.REG_ENUM, self.regmsg.pack_reg_enum(root, RUN_KEY, 100, 600, CODEC)
        )
        for value in self.regmsg.parse_reg_enum(answer, CODEC)["values"]:
            if str(value["name"]).upper() == "MCP9X":
                return str(self.regmsg.decode_value(value["type"], value["data"], CODEC))
        return None

    async def daemons(self, client) -> list[str]:
        """The program files of the processes named MCP9X*.EXE."""
        answer = await client.request(self.proto.PROC_LIST)
        found = []
        for process in self.procmsg.parse_proc_list(answer, CODEC):
            exe = str(process["exe"]).upper()
            if exe.rsplit("\\", 1)[-1] in ("MCP9X.EXE", "MCP9XD.EXE"):
                found.append(exe)
        return sorted(found)

    async def holders(self, client) -> list[int]:
        """The process ids of PORTHOLD.EXE."""
        answer = await client.request(self.proto.PROC_LIST)
        return [
            int(str(process["pid"]))
            for process in self.procmsg.parse_proc_list(answer, CODEC)
            if str(process["exe"]).upper().endswith("\\PORTHOLD.EXE")
        ]

    async def end_holders(self, client) -> None:
        for pid in await self.holders(client):
            await client.request(self.proto.PROC_KILL, self.procmsg.pack_proc_kill(pid, 0))

    def no_daemon(self, found: list[int], what: str) -> None:
        """The exit statuses of the three PORTHOLD.EXE /names of a batch
        file: after the /install /quiet that failed, 5 s later, and after
        the /install /quiet of a daemon that listens."""
        self.check(found[1:3] == [NO_DAEMON, NO_DAEMON],
                   f"{what}: when the failed /install /quiet had returned, and 5 s later, "
                   f"PORTHOLD.EXE /names ended with {found[1:3]} ([{NO_DAEMON}, {NO_DAEMON}]: "
                   "no mutex of a supervisor and no stop event of a daemon)")
        self.check(found[4:5] == [A_DAEMON],
                   f"{what}: after the /install /quiet of a daemon that listens, it ended "
                   f"with {found[4:5]} ([{A_DAEMON}]: it finds both names of a daemon)")

    async def exits(self, client, count: int, seconds: float) -> list[int]:
        """The exit statuses in the file EXITS, read again until the batch
        file has written `count` of them or `seconds` have passed."""
        started = time.monotonic()
        found: list[int] = []
        while True:
            try:
                found = statuses((await self.read(client, EXITS)).decode("ascii", "replace"))
            except self.GuestError:
                found = []
            if len(found) >= count or time.monotonic() - started >= seconds:
                return found
            await asyncio.sleep(1.0)

    async def worker_log(self, client, directory: str, error: int, what: str) -> None:
        """The log of a daemon that /install started and that could not
        listen: one worker. With a port in use (10048) it gave up with the
        Winsock error. Without its Bind address (10049) it wrote the error
        once and went on trying, until /install stopped it."""
        try:
            log = (await self.read(client, f"{directory}\\MCP9X.LOG")).decode(CODEC, "replace")
        except self.GuestError as exc:
            self.check(False, f"{what}: {directory}\\MCP9X.LOG cannot be read ({exc})")
            return
        for line in log.splitlines():
            say(f"  MCP9X.LOG: {line}")
        starts = log.count("worker: start")
        if error == 10049:
            refused = log.count(f"net: cannot listen yet, Winsock error {error}")
            stopped = log.count("net: stop requested")
            self.check(starts == 1 and refused == 1 and stopped == 1,
                       f"{what}: MCP9X.LOG has {starts} start of a worker (1), {refused} "
                       f"line that the worker cannot listen yet with the Winsock error "
                       f"{error} (1) and {stopped} line of the stop (1)")
            return
        self.check(starts == 1 and f"net: cannot listen, Winsock error {error}" in log,
                   f"{what}: MCP9X.LOG has {starts} start of a worker (1) and the Winsock "
                   f"error {error}")

    async def start(self, client, command: str, hide: bool = False) -> None:
        """Starts a command that stops the daemon: its answer may not come."""
        flags = self.proto.EXEC_HIDE if hide else 0
        payload = self.procmsg.pack_proc_exec(flags, 0, 0, command, KIT, CODEC)
        try:
            answer = await client.request(self.proto.PROC_EXEC, payload)
        except self.BridgeError as exc:
            if client.connected:
                raise
            say(f"  the daemon got {command!r}; the session ended before its answer ({exc})")
            return
        result = self.procmsg.parse_proc_exec(answer)
        say(f"  the daemon started {command!r} (pid {result['pid']})")

    async def processes(self, client, program: str, count: int, what: str) -> None:
        """`count` processes of `program`, and no other daemon process."""
        wanted = [program.upper()] * count
        found: list[str] = []
        for _ in range(20):         # an /install /quiet process ends a moment later
            found = await self.daemons(client)
            if found == wanted:
                break
            await asyncio.sleep(0.5)
        self.check(found == wanted, f"{what}: the daemon processes are {found}")

    async def port_gap(self, seconds: float) -> float | None:
        """Watches the port of the daemon for a refusal and for the next
        accepted connection.

        Returns the seconds between the two, None when one of them did
        not come within `seconds`.
        """
        started = time.monotonic()
        down = None
        while time.monotonic() - started < seconds:
            answer = probe(self.address)
            now = time.monotonic()
            if down is None and answer == "refused":
                down = now
                say(f"  the port refuses connections {down - started:.1f} s after the batch file")
            elif down is not None and answer == "accepted":
                return now - down
            await asyncio.sleep(0.1)
        return None

    async def find_box(self, client) -> tuple[int, str, int, int] | None:
        """The box of MCP9X.EXE: window, text, id and window of its button."""
        proto, uimsg = self.proto, self.uimsg
        payload = uimsg.pack_window_tree(
            0, 1, proto.UI_TREE_VISIBLE_ONLY, 500, BOX_TEXT_MAX, 300, "#32770", "", CODEC
        )
        answer = await client.request(proto.UI_WINDOW_TREE, payload)
        box, text, button_id, button = 0, "", 0, 0
        for node in uimsg.parse_window_tree(answer, CODEC)[0]:
            if node["depth"] == 0:
                if box:
                    break
                box = int(str(node["hwnd"])) if node["text"] == "MCP9X" else 0
            elif box:
                kind = str(node["class"]).upper()
                if kind == "BUTTON":
                    button_id, button = int(str(node["id"])), int(str(node["hwnd"]))
                elif kind == "STATIC" and int(str(node["style"])) & SS_TYPEMASK != SS_ICON:
                    text = str(node["text"])
        return (box, text, button_id, button) if box else None

    async def close_box(self, client, box: tuple[int, str, int, int]) -> None:
        entry = self.uimsg.msg_post(box[0], WM_COMMAND, box[2], box[3])
        await client.request(self.proto.UI_MESSAGES, self.uimsg.pack_messages([entry], 1000))

    async def top_windows(self, client) -> list[dict[str, object]]:
        """The visible top-level windows, the front one first."""
        payload = self.uimsg.pack_window_tree(
            0, 0, self.proto.UI_TREE_VISIBLE_ONLY, 500, 400, 300, "", "", CODEC
        )
        answer = await client.request(self.proto.UI_WINDOW_TREE, payload)
        return self.uimsg.parse_window_tree(answer, CODEC)[0]

    async def welcome(self, client) -> tuple[int, int] | None:
        """The window of WELCOME.EXE and its extended style; None without one."""
        answer = await client.request(self.proto.PROC_LIST)
        pids = {
            int(str(process["pid"]))
            for process in self.procmsg.parse_proc_list(answer, CODEC)
            if str(process["exe"]).upper().endswith("\\WELCOME.EXE")
        }
        for node in await self.top_windows(client):
            if int(str(node["pid"])) in pids:
                return int(str(node["hwnd"])), int(str(node["exstyle"]))
        return None

    async def welcome_closed(self, client, seconds: float) -> bool:
        """Posts WM_CLOSE to the window of WELCOME.EXE; True when it is gone."""
        started = time.monotonic()
        found = await self.welcome(client)
        if found is not None:
            entry = self.uimsg.msg_post(found[0], WM_CLOSE, 0, 0)
            await client.request(self.proto.UI_MESSAGES, self.uimsg.pack_messages([entry], 1000))
        while found is not None and time.monotonic() - started < seconds:
            await asyncio.sleep(0.5)
            found = await self.welcome(client)
        return found is None

    async def release_checks(self, client, what: str, program: bytes, boxes: int = 0) -> None:
        """`boxes`: processes of the program that show a box, besides the daemon."""
        proto = self.proto
        hello = client.session
        say(f"  hello: {hello.os_name}, daemon {hello.daemon_version_text}, "
            f"caps {hello.cap_names}, write classes {hello.write_class_names}")
        unwanted = (proto.CAP_DEBUG | proto.CAP_VXD_DYNAMIC | proto.CAP_VXD_STATIC
                    | proto.CAP_SERIAL | proto.CAP_HW_PHYSMEM | proto.CAP_HW_DISK
                    | proto.CAP_HW_IO_SEQ | proto.CAP_HARD_RESET)
        self.check(not hello.caps & unwanted,
                   f"{what}: the hello has no debug, driver or serial capability")
        self.check(hello.write_classes == proto.W_GENERAL,
                   f"{what}: the only write class of the hello is W_GENERAL")
        self.check(hello.daemon_version == proto.DAEMON_VERSION,
                   f"{what}: the hello has the daemon version of the build")
        value = await self.run_value(client)
        say(f"  RunServices value MCP9X: {value}")
        self.check(value is not None and value.upper() == f'"{HOME}\\MCP9X.EXE"'.upper(),
                   f"{what}: the RunServices value names the installed program, in quotes")
        await self.processes(client, f"{HOME}\\MCP9X.EXE", 2 + boxes, what)
        self.check(await self.read(client, f"{HOME}\\MCP9X.EXE") == program,
                   f"{what}: the installed file is the file of the host")
        names = await self.names(client, HOME)
        self.check(names == ["MCP9X.EXE", "MCP9X.INI"],
                   f"{what}: the directory holds {names}")
        health = await client.health()
        say(f"  health: uptime {health['uptime_ms']} ms, tick {health['tick']}, "
            f"restarts {health['restarts']}")
        self.check(health["restarts"] == 0, f"{what}: the supervisor has restarted no worker")

    # -- the steps -------------------------------------------------------

    async def step_prepare(self) -> None:
        client = await self.session(self.args.test_secret, 60, "the test daemon")
        if client is None:
            return
        try:
            hello = client.session
            say(f"  guest: {hello.os_name} build {hello.os_build}, code page {hello.ansi_cp}, "
                f"test daemon caps {hello.cap_names}")
            say(f"  the release build: {len(self.program)} bytes, "
                f"sha256 {hashlib.sha256(self.program).hexdigest()}")
            say(f"  RunServices value MCP9X before: {await self.run_value(client)}")
            windows = [(str(node["class"]), str(node["text"]))
                       for node in await self.top_windows(client)]
            say(f"  visible top-level windows before: {windows}")
            self.check(await self.daemons(client) == [TEST_DAEMON] * 2,
                       "before: the daemon processes are those of the test daemon")
            await self.end_holders(client)
            for name in (*EXPORTS, *KIT_FILES):
                await self.quiet(client, self.proto.FS_DELETE, f"{KIT}\\{name}")
            for directory in (HOME, BARE, HELD):
                for name in ("MCP9X.EXE", "MCP9X.INI", "MCP9X.LOG"):
                    await self.quiet(client, self.proto.FS_DELETE, f"{directory}\\{name}")
                await self.quiet(client, self.proto.FS_MKDIR, directory)
            await self.write(client, f"{HOME}\\MCP9X.EXE", self.program)
            await self.write(client, f"{HOME}\\MCP9X.INI", user_ini())
            await self.write(client, f"{BARE}\\MCP9X.EXE", self.program)
            await self.write(client, f"{HELD}\\MCP9X.EXE", self.program)
            await self.write(client, f"{HELD}\\MCP9X.INI",
                             user_ini(f"Port={HELD_PORT}\nLog=1\n"))
            await self.write(client, f"{KIT}\\PORTHOLD.EXE", self.holder)
            self.check(await self.names(client, HOME) == ["MCP9X.EXE", "MCP9X.INI"]
                       and await self.names(client, HELD) == ["MCP9X.EXE", "MCP9X.INI"]
                       and await self.names(client, BARE) == ["MCP9X.EXE"],
                       f"before: {HOME} and {HELD} have the two files and {BARE} the "
                       "program alone")
        finally:
            await client.close()

    async def step_held(self) -> None:
        """Step 0, first part: /install /quiet of a daemon whose port
        PORTHOLD.EXE has, from a batch file that the test daemon starts.
        The batch file then asks PORTHOLD.EXE /names at once and 5 s later
        whether a daemon exists, and installs the test daemon again."""
        client = await self.session(self.args.test_secret, 60, "the test daemon")
        if client is None:
            return
        batch = (
            "@echo off\r\n"
            f"start /w {HELD}\\MCP9X.EXE /install /quiet\r\n"
            + status_lines()
            + names_lines(0)
            + names_lines(5)
            + f"start /w {TEST_DAEMON} /install /quiet\r\n"
            + status_lines()
            + names_lines(0)
        )
        try:
            await self.start(client, f"{KIT}\\PORTHOLD.EXE {HELD_PORT} {HOLD_SECONDS}")
            answer = ""
            for _ in range(20):
                answer = probe(self.address, HELD_PORT)
                if answer == "accepted":
                    break
                await asyncio.sleep(0.5)
            if not self.check(answer == "accepted",
                              f"step 0: PORTHOLD.EXE has port {HELD_PORT} ({answer})"):
                return
            await self.write(client, f"{KIT}\\ICPORT.BAT", batch.encode("ascii"))
            await self.start(client, f"{KIT}\\ICPORT.BAT", hide=True)
        finally:
            await client.close()
        gap = await self.port_gap(180)
        if gap is None:
            self.check(False, "step 0: the port of the test daemon refused and then "
                              "accepted within 180 s")
        else:
            self.check(gap >= 33, f"step 0: the port of the test daemon refused for {gap:.1f} s "
                                  "(33 s or more: the worker tries for 30 s, of which the "
                                  "check asks 28, and the batch file waits 5 s)")
        client = await self.session(self.args.test_secret, 90, "the test daemon")
        if client is None:
            return
        try:
            found = await self.exits(client, 5, 60)
            self.check(found[:1] + found[3:4] == [5, 0],
                       f"step 0: the exit statuses of the two /install /quiet, with the port "
                       f"in use and of the test daemon, are {found[:1] + found[3:4]} ([5, 0])")
            self.no_daemon(found, "step 0")
            await self.worker_log(client, HELD, 10048, "step 0")
            await self.quiet(client, self.proto.FS_DELETE, f"{HELD}\\MCP9X.LOG")
            self.check(probe(self.address, HELD_PORT) == "accepted",
                       f"step 0: PORTHOLD.EXE still has port {HELD_PORT}")
        finally:
            await client.close()

    async def step_freed(self) -> None:
        """Step 0, after the typed /install and the typed /install /quiet
        of the test daemon."""
        client = await self.session(self.args.test_secret, 90, "the test daemon")
        if client is None:
            return
        try:
            box = await self.find_box(client)
            if self.args.words == ["box"]:
                self.check(box is not None and box[1] == BOX_PORT_IN_USE,
                           f"step 0: the box says {box[1] if box else None!r}")
            while box:
                await self.close_box(client, box)
                await asyncio.sleep(2.0)
                box = await self.find_box(client)
            await self.worker_log(client, HELD, 10048, "step 0, typed")
            value = await self.run_value(client)
            self.check(value is not None and value.upper() == f'"{TEST_DAEMON}"',
                       f"step 0: the RunServices value is {value}")
            await self.processes(client, TEST_DAEMON, 2, "step 0")
            await self.end_holders(client)
            await asyncio.sleep(1.0)
            self.check(probe(self.address, HELD_PORT) == "refused",
                       f"step 0: port {HELD_PORT} refuses connections after the end of "
                       "PORTHOLD.EXE")
        finally:
            await client.close()

    async def step_cover(self) -> None:
        """Has a topmost window on the screen: the Welcome window of Windows 95."""
        client = await self.session(self.args.test_secret, 60, "the test daemon")
        if client is None:
            return
        try:
            hello = client.session
            self.status = COVER_LEFT_OUT
            if not (hello.caps & self.proto.CAP_WIN9X and hello.os_minor == 0):
                say(f"  left out on {hello.os_name}: the topmost window that the tool knows "
                    "is the Welcome window of Windows 95")
                return
            program = str((await client.sysinfo())["windows_dir"]) + "\\WELCOME.EXE"
            found = await self.welcome(client)
            started = found is None
            if started:
                error = await self.quiet(client, self.proto.FS_STAT, program)
                if error:
                    say(f"  left out: the guest has no {program} ({error})")
                    return
                await self.start(client, program)
                for _ in range(30):
                    found = await self.welcome(client)
                    if found is not None:
                        break
                    await asyncio.sleep(0.5)
            if not self.check(found is not None, "above the Welcome window: WELCOME.EXE "
                                                 "has a window on the screen"):
                return
            say(f"  the Welcome window has the extended style 0x{found[1]:08X}; "
                + ("the tool started it" if started else "it was on the screen already"))
            if not found[1] & WS_EX_TOPMOST:
                say("  left out: that window is not a topmost window")
                if started:
                    await self.welcome_closed(client, 10)
                return
            self.status = COVER_STARTED if started else 0
            await asyncio.sleep(2.0)    # the window is drawn
        finally:
            await client.close()

    async def step_uncover(self) -> None:
        client = await self.session(self.args.test_secret, 60, "the test daemon")
        if client is None:
            return
        try:
            while box := await self.find_box(client):
                say(f"  a box of MCP9X.EXE is open ({box[1]!r}); closing it")
                await self.close_box(client, box)
                await asyncio.sleep(2.0)
            if self.args.words == ["close"]:
                self.check(await self.welcome_closed(client, 10),
                           "above the Welcome window: the Welcome window that the tool "
                           "started is closed")
            await self.processes(client, TEST_DAEMON, 2, "above the Welcome window")
        finally:
            await client.close()

    async def step_replace(self) -> None:
        test = await self.session(self.args.test_secret, 60, "the test daemon")
        if test is None:
            return
        started = time.monotonic()
        await self.start(test, f'"{HOME}\\MCP9X.EXE" /install /quiet')
        gone = await self.ended(test, 30)
        await test.close()
        self.check(gone is not None, "step 1: the session of the test daemon ended")
        client = await self.session(RELEASE_SECRET, 40, "the release daemon")
        if client is None:
            return
        try:
            say(f"  {time.monotonic() - started:.1f} s from the start of /install")
            await self.release_checks(client, "step 1", self.program)
        finally:
            await client.close()

    async def step_gone(self) -> None:
        """After /stop or /uninstall: the port refuses, and goes on refusing."""
        started = time.monotonic()
        while probe(self.address) != "refused":
            if time.monotonic() - started >= 40:
                self.check(False, "the port refuses connections within 40 s")
                return
            await asyncio.sleep(0.25)
        say(f"  the port refuses connections after {time.monotonic() - started:.1f} s")
        await self.step_refused(5)

    async def step_refused(self, seconds: float = 0) -> None:
        seconds = seconds or float(self.args.words[0])
        seen: dict[str, int] = {}
        started = time.monotonic()
        while time.monotonic() - started < seconds:
            answer = probe(self.address)
            seen[answer] = seen.get(answer, 0) + 1
            await asyncio.sleep(0.5)
        self.check(set(seen) == {"refused"},
                   f"every connection in {seconds:g} s was refused ({seen})")

    async def step_installed(self) -> None:
        client = await self.session(RELEASE_SECRET, 60, "the release daemon")
        if client is None:
            return
        try:
            box = None
            for _ in range(30):
                box = await self.find_box(client)
                if box:
                    break
                await asyncio.sleep(0.5)
            shot = await asyncio.create_subprocess_exec(
                sys.executable, "-I", str(ROOT / "tools" / "vmctl.py"), self.args.vm, "shot",
                str(self.out / "install.png"),
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            )
            await shot.wait()
            self.check(box is not None and box[1] == BOX_INSTALLED,
                       f"step 5: the box says {box[1] if box else None!r}")
            await self.release_checks(client, "step 5", self.program, boxes=1 if box else 0)
        finally:
            await client.close()

    async def step_cycle(self) -> None:
        client = await self.session(RELEASE_SECRET, 60, "the release daemon")
        if client is None:
            return
        batch = (
            "@echo off\r\n"
            f'start /w "{HOME}\\MCP9X.EXE" /stop\r\n'
            f'start "{HOME}\\MCP9X.EXE"\r\n'
        )
        try:
            self.check(await self.find_box(client) is not None,
                       "step 6: the box of /install is open before the batch file")
            await self.write(client, f"{KIT}\\ICCYC.BAT", batch.encode("ascii"))
            await self.start(client, f"{KIT}\\ICCYC.BAT", hide=True)
        finally:
            await client.close()
        gap = await self.port_gap(60)
        if gap is None:
            self.check(False, "step 6: the port refused and then accepted within 60 s")
        else:
            self.check(gap < 10, f"step 6: the port refused for {gap:.1f} s (less than 10 s)")
        client = await self.session(RELEASE_SECRET, 60, "the release daemon")
        if client is None:
            return
        try:
            box = await self.find_box(client)
            self.check(box is not None, "step 6: the box of /install is still open afterwards")
            if box:
                await self.close_box(client, box)
                await asyncio.sleep(2.0)
                self.check(await self.find_box(client) is None, "step 6: the box closed")
            await self.release_checks(client, "step 6", self.program)
        finally:
            await client.close()

    async def step_started(self) -> None:
        client = await self.session(RELEASE_SECRET, 60, "the release daemon")
        if client is None:
            return
        try:
            await self.release_checks(client, "step 7", self.program)
        finally:
            await client.close()

    async def step_swap(self) -> None:
        client = await self.session(RELEASE_SECRET, 60, "the release daemon")
        if client is None:
            return
        second = second_build(self.program)
        say(f"  the second file: sha256 {hashlib.sha256(second).hexdigest()}")
        batch = (
            "@echo off\r\n"
            f'start /w "{HOME}\\MCP9X.EXE" /stop\r\n'
            f'copy /y {KIT}\\ICNEW.EXE "{HOME}\\MCP9X.EXE" > NUL\r\n'
            f'start "{HOME}\\MCP9X.EXE"\r\n'
        )
        try:
            await self.write(client, f"{KIT}\\ICNEW.EXE", second)
            await self.write(client, f"{KIT}\\ICSWAP.BAT", batch.encode("ascii"))
            await self.start(client, f"{KIT}\\ICSWAP.BAT", hide=True)
            gone = await self.ended(client, 30)
            self.check(gone is not None, "step 8: the session ended with /stop")
        finally:
            await client.close()
        client = await self.session(RELEASE_SECRET, 60, "the release daemon")
        if client is None:
            return
        try:
            await self.release_checks(client, "step 8", second)
        finally:
            await client.close()

    async def step_restart(self) -> None:
        client = await self.session(RELEASE_SECRET, 60, "the release daemon")
        if client is None:
            return
        second = second_build(self.program)
        try:
            before = await client.health()
            say(f"  before: tick {before['tick']}, uptime {before['uptime_ms']} ms")
            await client.request(self.proto.SYS_RESET, struct.pack("<IB", 0, 1))
            started = time.monotonic()
            while True:
                await asyncio.sleep(2.0)
                if time.monotonic() - started > 600:
                    self.check(False, "step 9: the daemon of the next run of Windows "
                                      "answers within 600 s of SYS_RESET")
                    return
                try:
                    if not client.connected:
                        await client.connect(force=True)
                    health = await client.health()
                except self.BridgeError:
                    continue
                # The tick count starts at zero with Windows.
                if int(str(health["tick"])) < int(str(before["tick"])):
                    break
            say(f"  the daemon of the next run of Windows answers "
                f"{time.monotonic() - started:.0f} s after SYS_RESET")
            await self.release_checks(client, "step 9", second)
        finally:
            await client.close()

    async def step_pinned(self) -> None:
        """Step 10: while the box of /install is open and PORTHOLD.EXE has
        a view of the memory of the daemon, a batch file runs /install
        /quiet of a daemon that cannot listen, asks PORTHOLD.EXE /names at
        once and 5 s later whether a daemon exists, and runs /install
        /quiet of the installed program."""
        client = await self.session(RELEASE_SECRET, 60, "the release daemon")
        if client is None:
            return
        second = second_build(self.program)
        batch = (
            "@echo off\r\n"
            f"start /w {BARE}\\MCP9X.EXE /install /quiet\r\n"
            + status_lines()
            + names_lines(0)
            + names_lines(5)
            + f'start /w "{HOME}\\MCP9X.EXE" /install /quiet\r\n'
            + status_lines()
            + names_lines(0)
        )
        try:
            box = None
            for _ in range(30):
                box = await self.find_box(client)
                if box:
                    break
                await asyncio.sleep(0.5)
            self.check(
                box is not None and box[1] == BOX_INSTALLED,
                f"step 10: the box says {box[1] if box else None!r}",
            )
            await self.write(
                client, f"{BARE}\\MCP9X.INI", user_ini(f"Bind={FOREIGN_BIND}\nLog=1\n")
            )
            say(f"  {BARE}\\MCP9X.INI written, with Bind={FOREIGN_BIND}")
            await self.quiet(client, self.proto.FS_DELETE, EXITS)
            # Without the memory of a daemon PORTHOLD.EXE ends at once.
            await self.start(client, f"{KIT}\\PORTHOLD.EXE 0 90 /view")
            await asyncio.sleep(3.0)
            self.check(len(await self.holders(client)) == 1,
                       "step 10: PORTHOLD.EXE runs 3 s after its start: it has a view of "
                       "the memory of the daemon")
            await self.write(client, f"{KIT}\\ICNOL.BAT", batch.encode("ascii"))
            await self.start(client, f"{KIT}\\ICNOL.BAT", hide=True)
        finally:
            await client.close()
        gap = await self.port_gap(120)
        if gap is None:
            self.check(False, "step 10: the port refused and then accepted within 120 s")
        else:
            self.check(gap < 30,
                       f"step 10: the port refused for {gap:.1f} s (less than 30 s for the "
                       "two /install, the two PORTHOLD.EXE /names and the wait of 5 s; a "
                       "/install that got no result would wait 35 s)")
        client = await self.session(RELEASE_SECRET, 60, "the release daemon")
        if client is None:
            return
        try:
            found = await self.exits(client, 5, 60)
            self.no_daemon(found, "step 10")
            found = found[:1] + found[3:4]
            self.check(found == [4, 0],
                       f"step 10: the exit statuses of the two /install /quiet are {found} "
                       "([4, 0])")
            await self.worker_log(client, BARE, 10049, "step 10")
            box = await self.find_box(client)
            self.check(
                box is not None, "step 10: the box of /install is still open afterwards"
            )
            if box:
                await self.close_box(client, box)
                await asyncio.sleep(2.0)
                self.check(
                    await self.find_box(client) is None, "step 10: the box closed"
                )
            await self.end_holders(client)
            await self.release_checks(client, "step 10", second)
        finally:
            await client.close()

    async def step_finish(self) -> None:
        client = await self.session(self.args.test_secret, 90, "the test daemon")
        if client is None:
            return
        try:
            box = await self.find_box(client)
            if "BOX" in self.args.words:
                self.check(box is not None and box[1] == BOX_BAD_BIND,
                           f"step 11: the box says {box[1] if box else None!r}")
            elif box:
                say(f"  a box of MCP9X.EXE was left open ({box[1]!r})")
            while box:
                await self.close_box(client, box)
                await asyncio.sleep(2.0)
                box = await self.find_box(client)
            for name in self.args.words:
                if name not in EXPORTS:
                    continue
                when = EXPORTS[name]
                try:
                    data = await self.read(client, f"{KIT}\\{name}")
                except self.GuestError as exc:
                    self.check(False, f"the export {when}: {name} cannot be read ({exc})")
                    continue
                (self.out / name).write_bytes(data)
                lines = [line for line in data.decode(CODEC, "replace").splitlines()
                         if line.upper().startswith('"MCP9X"=')]
                say(f"  {name}, {when}: {len(data)} bytes, MCP9X lines: {lines}")
                if name == "ICRSL.REG":
                    wanted = '"MCP9X"="\\"' + BARE.replace("\\", "\\\\") + '\\\\MCP9X.EXE\\""'
                    self.check([line.upper() for line in lines] == [wanted.upper()],
                               f"the export {when} has the value of that directory")
                else:
                    self.check(data.startswith(b"REGEDIT4") and not lines,
                               f"the export {when} has no MCP9X value")
            names = await self.names(client, HOME)
            self.check(names == ["MCP9X.EXE", "MCP9X.INI"],
                       f"step 12: {HOME} holds {names} before the files are deleted")
            await self.end_holders(client)
            for directory in (HOME, BARE, HELD):
                for name in await self.names(client, directory) or []:
                    error = await self.quiet(client, self.proto.FS_DELETE, f"{directory}\\{name}")
                    self.check(not error, f"step 12: {directory}\\{name} deleted {error}".rstrip())
                error = await self.quiet(client, self.proto.FS_RMDIR, directory)
                self.check(not error, f"step 12: {directory} removed {error}".rstrip())
            for name in (*EXPORTS, *KIT_FILES):
                await self.quiet(client, self.proto.FS_DELETE, f"{KIT}\\{name}")
            value = await self.run_value(client)
            self.check(value is not None and value.upper() == f'"{TEST_DAEMON}"',
                       f"step 12: the RunServices value is {value}")
            await self.processes(client, TEST_DAEMON, 2, "step 12")
            daemon = await self.read(client, TEST_DAEMON)
            say(f"  the test daemon: {len(daemon)} bytes, "
                f"sha256 {hashlib.sha256(daemon).hexdigest()}")
        finally:
            await client.close()


def guest_main(args: argparse.Namespace) -> int:
    import logging

    # The client reports every refused connection of the waits.
    logging.getLogger("mcp9x_bridge").setLevel(logging.ERROR)
    guest = Guest(args)
    try:
        asyncio.run(getattr(guest, f"step_{args.guest_step}")())
    except (guest.BridgeError, OSError, ValueError, LookupError) as exc:
        # A step that ends here made no check for what it did not reach.
        traceback.print_exc()
        guest.check(False, f"{args.guest_step}: the tool stopped with "
                           f"{type(exc).__name__}: {exc}")
    return 1 if guest.failed else guest.status


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("vm", help="name of the VM, as given to start-auto.sh")
    parser.add_argument("address", help="address of the guest")
    parser.add_argument("label", help="directory under records/install for this run")
    parser.add_argument("words", nargs="*", help=argparse.SUPPRESS)
    parser.add_argument("--exe", default=str(ROOT / "build" / "MCP9X.EXE"),
                        help="the release build to install")
    parser.add_argument("--hold", default=str(ROOT / "build" / "fixtures" / "PORTHOLD.EXE"),
                        help="the fixture that has a port and a view of the daemon's memory")
    parser.add_argument("--test-secret", default="test-secret",
                        help="secret of the test daemon of the guest")
    parser.add_argument("--wake", action="store_true",
                        help="press Shift before a step after a minute without a key "
                             "(a Windows 95 guest suspends)")
    parser.add_argument("--guest-step", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.guest_step:
        return guest_main(args)
    if not VMNET.exists():
        raise SystemExit(f"install_check: {VMNET} not found")
    return Host(args).run()


if __name__ == "__main__":
    sys.exit(main())
