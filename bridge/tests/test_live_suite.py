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
from pathlib import Path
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
    # The line with the audit counters can contain "failed" as the name of
    # a status, so only the result line of pytest is checked.
    result = text.strip().splitlines()[-1]
    assert " passed" in result, text
    assert "failed" not in result, text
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
    text = await run_live(
        guest, "test_fs.py", "test_reg.py", "test_proc.py", "test_ui.py", "test_hw.py"
    )
    # The tests were written for the Minimal profile: no call needs the
    # driver.
    assert "; with the status profile: 0; " in text, text
    assert guest.win.snapshot() == before
    assert guest.win.faults == []
    after = guest.hw.snapshot()
    assert after["sectors"] == sectors
    assert after["locks"] == {}
    assert ("out", 0x80, 1, 0x5A) in guest.hw.port_log


CLOCK_TEST = """
import asyncio

import pytest
from mcp9x_bridge import proto
from mcp9x_bridge.client import GuestClient
from mcp9x_bridge.errors import GuestError
from mcp9x_bridge.text import pack_u32


def test_request_at_its_deadline(pytestconfig):
    async def ask():
        client = GuestClient(
            "127.0.0.1",
            pytestconfig.getoption("--guest-port"),
            pytestconfig.getoption("--secret").encode(),
            deadline_margin=0.1,
        )
        await client.connect()
        try:
            await client.ping(b"x")
            with pytest.raises(GuestError):
                # The daemon answers 3 s later or at the deadline of 200 ms.
                await client.request(
                    proto.DBG_IO_ECHO, pack_u32(3000), timeout_ms=200
                )
        finally:
            await client.close()

    asyncio.run(ask())
"""


COUNTERS_TEST = """
import pytest


def test_two_calls(guest_run):
    async def scenario(guest):
        await guest.call("sys_ping")
        assert "Full profile" in await guest.error("hw_physmem_read", address=0)

    guest_run(scenario)
"""


async def test_run_summary_has_the_audit_counters_of_the_bridges(
    guest: FakeGuest, tmp_path: Path
) -> None:
    """The fake daemon has no capability of the Full profile, so the call
    of hw_physmem_read gets the status "profile"."""
    test_file = tmp_path / "test_counters.py"
    test_file.write_text(COUNTERS_TEST, encoding="utf-8")
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "pytest",
        str(test_file),
        "-q",
        "-p",
        "no:cacheprovider",
        "-p",
        "tests.live.conftest",
        "--guest",
        "127.0.0.1",
        "--guest-port",
        str(guest.port),
        "--secret",
        guest.secret.decode(),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        cwd=REPO_ROOT,
    )
    async with asyncio.timeout(60):
        output, _ = await process.communicate()
    text = output.decode("utf-8", "replace")
    assert process.returncode == 0, text
    assert (
        "tool calls through the bridge: 2 (OK 1, profile 1); with the status "
        "profile: 1 (hw_physmem_read 1); answered with E_UNSUPPORTED: 0\n"
    ) in text, text


async def test_run_summary_names_the_request_behind_a_clock_question(
    guest: FakeGuest, tmp_path: Path
) -> None:
    """The clock of the fake daemon runs at half the speed of the host, so
    the bridge client has waited its time when E_TIMEOUT comes, and asks.
    The conftest.py of the live suite is loaded as a plugin: the test file
    is not in its directory."""
    guest.clock_rate = 0.5
    test_file = tmp_path / "test_clock.py"
    test_file.write_text(CLOCK_TEST, encoding="utf-8")
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "pytest",
        str(test_file),
        "-q",
        "-p",
        "no:cacheprovider",
        "-p",
        "tests.live.conftest",
        "--guest",
        "127.0.0.1",
        "--guest-port",
        str(guest.port),
        "--secret",
        guest.secret.decode(),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        cwd=REPO_ROOT,
    )
    async with asyncio.timeout(60):
        output, _ = await process.communicate()
    text = output.decode("utf-8", "replace")
    assert process.returncode == 0, text
    assert "questions for the guest clock: 1," in text, text
    assert (
        "seen: test_request_at_its_deadline: a bridge client asked the guest "
        "clock while it waited for DBG_IO_ECHO\n"
    ) in text, text
