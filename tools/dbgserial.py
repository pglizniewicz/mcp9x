#!/usr/bin/env python3
"""The host end of the serial line of the kernel debugger.

    python3 -I tools/dbgserial.py serve PATH LOG
    python3 -I tools/dbgserial.py cmd PATH LOG TEXT [--until REGEX] [--wait SECONDS]

COM2 of a VM that tools/dbgvm.sh has made is a pair of FIFOs: the
emulator writes to PATH.out and reads from PATH.in.

serve   makes the FIFOs when they do not exist, opens both and appends
        every byte of PATH.out to LOG. After SIGINT or SIGTERM it ends
        as soon as PATH.out is empty. Start the VM after serve has
        printed "ready", and keep serve running until the VM has ended.
cmd     sends one command to the debugger and prints the text that is
        added to LOG. TEXT can contain Python escape sequences: \\r is
        the Enter key, \\x03 is Ctrl+C. Enter and Ctrl+C can each be used
        only as the last character of TEXT. The line has no handshake, and WDEB386 loses
        characters that arrive while it writes. cmd therefore sends one
        character at a time and waits up to 0.5 s for its echo before it
        sends the next one.

        cmd searches for REGEX in the text that arrives after it has sent
        the last character. By default REGEX matches a prompt at the end
        of that text: ## (protected mode) or -- (virtual-8086 mode).
        WDEB386 prints this prompt when it runs with the option /n and
        paging is on. The WDEB386 of the Windows 98 DDK sends the
        character 1Fh after it.

        Exit status: 0 when REGEX matches, 1 when SECONDS have passed
        since the last character was sent and REGEX has not matched, 2
        after an error.
"""

from __future__ import annotations

import argparse
import codecs
import fcntl
import os
import re
import select
import signal
import stat
import sys
import time
from pathlib import Path
from typing import NoReturn

PIPE_SIZE = 1 << 20
ECHO_WAIT = 0.5  # seconds
PROMPT = r"^(##|--)\x1f?\Z"


def fail(text: str) -> NoReturn:
    print(f"dbgserial: {text}", file=sys.stderr)
    raise SystemExit(2)


def fifo(name: str) -> int:
    """Opens a FIFO for reading and writing, so that neither end gets an end of file."""
    if not os.path.exists(name):
        os.mkfifo(name, 0o600)
    if not stat.S_ISFIFO(os.stat(name).st_mode):
        fail(f"{name} is not a FIFO")
    fd = os.open(name, os.O_RDWR | os.O_NONBLOCK)
    fcntl.fcntl(fd, fcntl.F_SETPIPE_SZ, PIPE_SIZE)
    return fd


def serve(path: str, log: str) -> int:
    stopping = False

    def stop(_number: int, _frame: object) -> None:
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    from_guest = fifo(path + ".out")
    to_guest = fifo(path + ".in")
    total = 0
    with open(log, "ab", buffering=0) as out:
        print("ready", flush=True)
        while True:
            ready = select.select([from_guest], [], [], 0.2)[0]
            if ready:
                data = os.read(from_guest, 65536)
                out.write(data)
                total += len(data)
            elif stopping:
                break
    print(f"stopped after {total} bytes from the guest", flush=True)
    os.close(from_guest)
    os.close(to_guest)
    return 0


def cmd(path: str, log: str, text: str, until: str, wait: float) -> int:
    try:
        keys = codecs.decode(text.encode("ascii"), "unicode_escape").encode("latin-1")
    except UnicodeError as error:
        fail(f"TEXT: {error}")
    if not keys or any(key < 0x20 for key in keys[:-1]):
        fail("TEXT is one command: Enter or Ctrl+C can only be its last character")
    try:
        pattern = re.compile(until.encode("latin-1"), re.MULTILINE)
    except (UnicodeError, re.error) as error:
        fail(f"REGEX: {error}")
    file = Path(log)
    if not file.exists():
        fail(f"no log {log}; is 'serve' running?")

    def since(offset: int) -> bytes:
        with file.open("rb") as f:
            f.seek(offset)
            return f.read()

    try:
        fd = os.open(path + ".in", os.O_WRONLY | os.O_NONBLOCK)
    except OSError as error:
        fail(f"{path}.in: {error.strerror}; is 'serve' running?")
    start = sent_at = file.stat().st_size
    try:
        for number, key in enumerate(keys):
            sent_at = file.stat().st_size
            os.write(fd, bytes([key]))
            if number == len(keys) - 1:
                break
            echo = time.monotonic() + ECHO_WAIT
            while bytes([key]) not in since(sent_at) and time.monotonic() < echo:
                time.sleep(0.005)
    except BlockingIOError:
        fail(f"{path}.in is full: the VM does not read it")
    except BrokenPipeError:
        fail(f"{path}.in: 'serve' and the VM have ended")
    finally:
        os.close(fd)
    end = time.monotonic() + wait
    while not (found := pattern.search(since(sent_at)) is not None) and time.monotonic() < end:
        time.sleep(0.05)
    new = since(start)
    sys.stdout.write(new.decode("cp437").replace("\r\n", "\n").replace("\r", "\n"))
    if new and not new.endswith(b"\n"):
        print()
    return 0 if found else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="the host end of the debugger's serial line")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("serve")
    p.add_argument("path")
    p.add_argument("log")
    p = sub.add_parser("cmd")
    p.add_argument("path")
    p.add_argument("log")
    p.add_argument("text")
    p.add_argument("--until", default=PROMPT, help="regular expression that ends the wait")
    p.add_argument("--wait", type=float, default=5.0, help="seconds (default 5)")
    args = parser.parse_args()
    if args.command == "serve":
        return serve(args.path, args.log)
    return cmd(args.path, args.log, args.text, args.until, args.wait)


if __name__ == "__main__":
    sys.exit(main())
