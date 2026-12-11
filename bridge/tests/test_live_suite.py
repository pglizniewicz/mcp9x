"""Runs the tests of tests/live against the fake daemon.

The live suite is written for a real daemon. These tests keep the suite
and the fake daemon in step: both follow docs/PROTOCOL.md, so the suite
passes against the fake daemon too. The fake daemon reports Windows 9x and
has model programs (Notepad, the Registry Editor), so the tests that are
skipped under Wine run here.
"""

from __future__ import annotations

import asyncio
import sys
from typing import TYPE_CHECKING

from mcp9x_bridge import proto
from support import REPO_ROOT

if TYPE_CHECKING:
    from fakeguest import FakeGuest

LIVE = REPO_ROOT / "tests" / "live"


async def run_live(guest: FakeGuest, *modules: str) -> str:
    """Runs modules of the live suite against `guest`; returns the output."""
    # Shorter waits than those of the daemon, so that the suite ends sooner.
    # The handshake limit stays above the answer timeout of the suite: a
    # connection that must be closed at once is then not closed by the limit.
    guest.auth_deadline = 4.0
    guest.hang_seconds = 0.5
    guest.restart_delay = 0.2
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "pytest",
        *(str(LIVE / module) for module in modules),
        "-q",
        "-p",
        "no:cacheprovider",
        "--guest",
        "127.0.0.1",
        "--guest-port",
        str(guest.port),
        "--secret",
        guest.secret.decode(),
        "--guest-timeout",
        "3",
        "--handshake-limit",
        "4",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        cwd=REPO_ROOT,
    )
    try:
        async with asyncio.timeout(180):
            output, _ = await process.communicate()
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    text = output.decode("utf-8", "replace")
    assert process.returncode == 0, text
    assert " passed" in text
    assert "failed" not in text
    assert "skipped" not in text, text
    return text


async def test_live_suite_passes_against_the_fake_daemon(guest: FakeGuest) -> None:
    await run_live(guest, "test_sys.py")


async def test_live_tool_tests_pass_and_leave_the_guest_as_it_was(
    guest: FakeGuest,
) -> None:
    # The hardware tests write a port and two sectors of drive D:.
    guest.write_classes |= proto.W_PORT | proto.W_SECTOR
    before = guest.win.snapshot()
    sectors = guest.hw.snapshot()["sectors"]
    await run_live(
        guest, "test_fs.py", "test_reg.py", "test_proc.py", "test_ui.py", "test_hw.py"
    )
    assert guest.win.snapshot() == before
    assert guest.win.faults == []
    after = guest.hw.snapshot()
    assert after["sectors"] == sectors
    assert after["locks"] == {}
    assert ("out", 0x80, 1, 0x5A) in guest.hw.port_log
