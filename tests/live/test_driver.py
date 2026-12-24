"""The daemon with and without its driver MCP9X.VXD (PLAN.md 4.2.1).

The worker looks for the driver once, when it starts. A test therefore
puts a file beside MCP9X.EXE, or removes it, and ends the worker with
DBG_EXIT; the supervisor starts the next one. This needs a debug build of
the daemon on Windows 9x and the driver in build/ (make vxd); without them
the tests are skipped. After the tests MCP9X.VXD in that directory is as
it was before them (the same file or no file), and one more worker has
started.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Awaitable, Callable, Iterator
from pathlib import Path
from typing import TypeVar

import pytest
from conftest import FIXTURES, seen_in_this_run
from mcp9x_bridge import fsmsg, procmsg, proto
from mcp9x_bridge.client import (
    ConnectionLost,
    GuestClient,
    GuestUnavailable,
    RequestTimeout,
)
from mcp9x_bridge.errors import GuestError

ROOT = Path(__file__).resolve().parents[2]
VXD = ROOT / "build" / "MCP9X.VXD"
INTERFACE = ROOT / "obj" / "vxdid.h"
CHUNK = 0x4000
# On two systems the driver refused 29 and 47 calls in 20 s.
RACE_SECONDS = 20
DRIVER_CAPS = (
    proto.CAP_VXD_DYNAMIC
    | proto.CAP_VXD_STATIC
    | proto.CAP_HW_PHYSMEM
    | proto.CAP_HW_DISK
    | proto.CAP_HW_IO_SEQ
    | proto.CAP_HARD_RESET
)

_T = TypeVar("_T")


class Daemon:
    """The daemon of the guest, whose worker can be started again."""

    def __init__(self, address: tuple[str, int], secret: bytes) -> None:
        self.address = address
        self.secret = secret
        self.directory = ""
        self.codec = "cp1252"

    def run(self, step: Callable[[GuestClient], Awaitable[_T]]) -> _T:
        async def main() -> _T:
            client = GuestClient(*self.address, self.secret, connect_timeout=5.0)
            try:
                return await step(client)
            finally:
                await client.close()

        return asyncio.run(main())

    async def read(self, client: GuestClient, name: str) -> bytes | None:
        """The content of a file in the directory of the daemon, None when it is missing."""
        data = b""
        while True:
            payload = fsmsg.pack_fs_read(
                f"{self.directory}\\{name}", len(data), CHUNK, self.codec
            )
            try:
                answer = await client.request(proto.FS_READ, payload)
            except GuestError as error:
                assert error.status == proto.E_WIN32, error
                return None
            size, part = fsmsg.parse_fs_read(answer)
            data += part
            if not part or len(data) >= size:
                return data

    async def write(self, client: GuestClient, name: str, data: bytes) -> None:
        flags = proto.FS_WRITE_CREATE
        for offset in range(0, len(data), CHUNK):
            part = data[offset : offset + CHUNK]
            payload = fsmsg.pack_fs_write(
                f"{self.directory}\\{name}", offset, flags, part, self.codec
            )
            assert fsmsg.parse_fs_write(
                await client.request(proto.FS_WRITE, payload)
            ) == len(part)
            flags = 0

    async def delete(self, client: GuestClient, name: str) -> None:
        await client.request(
            proto.FS_DELETE, fsmsg.pack_path(f"{self.directory}\\{name}", self.codec)
        )

    async def next_worker(self, client: GuestClient) -> None:
        """Ends the worker and connects to the next one."""
        before = await client.health()
        await client.request(proto.DBG_EXIT, (42).to_bytes(4, "little"))
        deadline = time.monotonic() + 60.0
        while True:
            try:
                await client.connect(force=True)
                after = await client.health()
                if after["restarts"] != before["restarts"]:
                    return
            except (GuestUnavailable, ConnectionLost, RequestTimeout) as exc:
                if time.monotonic() >= deadline:
                    pytest.fail(f"no session with the next worker in 60 s: {exc}")
            await asyncio.sleep(0.25)

    def start_with(self, driver: bytes | None) -> tuple[int, list[str]]:
        """Starts a worker beside this driver file. Returns the capabilities
        of its hello and what it wrote to the log about the driver."""

        async def step(client: GuestClient) -> tuple[int, list[str]]:
            await client.connect()
            if driver is not None:
                await self.write(client, "MCP9X.VXD", driver)
            elif await self.read(client, "MCP9X.VXD") is not None:
                await self.delete(client, "MCP9X.VXD")
            assert await self.read(client, "MCP9X.VXD") == driver
            await self.next_worker(client)
            assert client.session is not None
            # The io worker writes the lines to the file a moment later.
            await asyncio.sleep(1.0)
            log = await self.read(client, "MCP9X.LOG")
            assert log is not None, "the daemon has no MCP9X.LOG"
            text = log.decode(self.codec, "replace")
            last = text[text.rindex("worker: start") :]
            assert await client.ping(b"back") == b"back"
            return client.session.caps, re.findall(r"driver: (.*?)\r?\n", last)

        return self.run(step)


@pytest.fixture(scope="module")
def daemon(guest_address: tuple[str, int], secret: bytes) -> Iterator[Daemon]:
    if not VXD.is_file():
        pytest.skip("build/ has no MCP9X.VXD (make vxd)")
    daemon = Daemon(guest_address, secret)

    async def look(client: GuestClient) -> bytes | None | str:
        session = await client.connect()
        if not session.caps & proto.CAP_WIN9X:
            return "the guest is not Windows 9x (no CAP_WIN9X)"
        if not session.caps & proto.CAP_DEBUG:
            return "the daemon is not a debug build (no CAP_DEBUG)"
        daemon.codec = session.ansi_codec
        daemon.directory = str((await client.sysinfo())["exe_path"]).rpartition("\\")[0]
        return await daemon.read(client, "MCP9X.VXD")

    found = daemon.run(look)
    if isinstance(found, str):
        pytest.skip(found)
    try:
        yield daemon
    finally:
        daemon.start_with(found)


def interface() -> bytes:
    """MCP9X_VXD_INTERFACE of this build, as it is in the file of the driver."""
    match = re.search(r"MCP9X_VXD_INTERFACE 0x([0-9a-f]{8})UL", INTERFACE.read_text())
    assert match, INTERFACE
    return int(match[1], 16).to_bytes(4, "little")


def test_without_the_file_the_daemon_has_the_minimal_profile(daemon: Daemon) -> None:
    caps, log = daemon.start_with(None)
    assert not caps & DRIVER_CAPS
    assert log == ["none, the directory of the daemon has no MCP9X.VXD"]


def test_the_worker_loads_the_driver_beside_the_program(daemon: Daemon) -> None:
    """The driver has no command besides the version request, so the hello
    has only the capability of the load itself."""
    caps, log = daemon.start_with(VXD.read_bytes())
    assert caps & DRIVER_CAPS == proto.CAP_VXD_DYNAMIC
    assert log == [
        f"loaded by the daemon, interface 0x{interface()[::-1].hex().upper()}"
    ]


def test_a_driver_of_another_build_is_not_used(daemon: Daemon) -> None:
    """The daemon loads a driver with another interface, requests its version
    and closes it. The next worker loads the right one, so the wrong one did
    not stay in memory."""
    data = VXD.read_bytes()
    own = interface()
    other = bytes(b ^ 0xFF for b in own)
    assert data.count(own) >= 1
    caps, log = daemon.start_with(data.replace(own, other))
    assert not caps & DRIVER_CAPS
    number, right = (value[::-1].hex().upper() for value in (other, own))
    assert log == [
        f"not used, it is of another build, with the interface 0x{number}",
        f"the interface of this daemon is 0x{right}",
    ]
    caps, _ = daemon.start_with(data)
    assert caps & DRIVER_CAPS == proto.CAP_VXD_DYNAMIC


def test_a_file_that_is_no_driver_is_not_loaded(daemon: Daemon) -> None:
    caps, log = daemon.start_with(b"This is no driver.\r\n" * 20)
    assert not caps & DRIVER_CAPS
    assert len(log) == 1
    assert log[0].startswith("none, Windows did not load MCP9X.VXD, error ")
    seen_in_this_run(log[0])


async def vxdcall(daemon: Daemon, client: GuestClient, seconds: int = 0) -> list[str]:
    """Runs VXDCALL.EXE in the directory of the daemon; returns the lines of its report."""
    await client.connect()
    program = f"{daemon.directory}\\VXDCALL.EXE"
    await daemon.write(client, "VXDCALL.EXE", (FIXTURES / "VXDCALL.EXE").read_bytes())
    try:
        command = f'"{program}" {daemon.directory}\\VXDCALL.TXT {seconds or ""}'
        payload = procmsg.pack_proc_exec(
            0, 0, 0, command, daemon.directory, daemon.codec
        )
        await client.request(proto.PROC_EXEC, payload, timeout_ms=10000)
        deadline = time.monotonic() + 30.0 + seconds
        while True:
            text = (await daemon.read(client, "VXDCALL.TXT") or b"").decode("ascii")
            if re.search(
                r"^(done|no memory|the driver is not loaded)", text, re.MULTILINE
            ):
                break
            assert time.monotonic() < deadline, text
            await asyncio.sleep(0.25)
        await asyncio.sleep(0.5)
    finally:
        await daemon.delete(client, "VXDCALL.EXE")
    await daemon.delete(client, "VXDCALL.TXT")
    return text.splitlines()


@pytest.fixture
def loaded(daemon: Daemon) -> Daemon:
    """The daemon with the driver of this build."""
    if not (FIXTURES / "VXDCALL.EXE").is_file():
        pytest.skip("build/fixtures has no VXDCALL.EXE (make fixtures)")
    caps, _ = daemon.start_with(VXD.read_bytes())
    assert caps & proto.CAP_VXD_DYNAMIC
    return daemon


def test_the_driver_rejects_wrong_calls(loaded: Daemon) -> None:
    """VXDCALL.EXE makes calls with wrong lengths and addresses. With a
    control driver that accepted addresses of system memory the guest stopped
    responding during these calls."""
    lines = loaded.run(lambda client: vxdcall(loaded, client))
    assert [line for line in lines if ": ok," not in line] == [
        f"done, {len(lines) - 1} cases, 0 wrong"
    ]
    seen_in_this_run(lines[-1])


def test_a_buffer_that_is_decommitted_during_the_call(loaded: Daemon) -> None:
    """A thread of VXDCALL.EXE decommits the page of the output buffer and
    commits it again, in a loop, while another thread calls the driver. In
    some of the calls the page is decommitted after KERNEL32 has checked it.
    With a control driver that did not check the pages itself Windows showed
    a fatal exception. The number of the calls that the driver refused
    depends on chance; a run in which it is 0 has not tested the driver, and
    fails."""
    line = loaded.run(lambda client: vxdcall(loaded, client, RACE_SECONDS))[-1]
    match = re.fullmatch(
        r"done, race: (\d+) succeeded, (\d+) refused by KERNEL32, (\d+) by the driver, "
        r"(\d+) other \(last \w+\)",
        line,
    )
    assert match, line
    good, windows, driver, other = map(int, match.groups())
    seen_in_this_run(line)
    assert good and windows
    assert other == 0
    assert driver > 0, "no page was decommitted between KERNEL32 and the driver"
