"""The daemon with and without its driver MCP9X.VXD (PLAN.md 4.2.1).

The worker looks for the driver once, when it starts. A test therefore
puts files beside MCP9X.EXE, or removes them, and ends the worker with
DBG_EXIT; the supervisor starts the next one. The files are MCP9X.VXD,
MCP9X.INI with or without Driver=1 and Log=1, and MCP9XVXD.TRY, the marker
of a load that did not end. This needs a debug build of the daemon on
Windows 9x and the driver in build/ (make vxd); without them the tests are
skipped. After the tests the three files are as they were before them, and
one more worker has started.
"""

from __future__ import annotations

import asyncio
import hashlib
import re
import struct
import time
from collections.abc import Awaitable, Callable, Iterator
from pathlib import Path
from typing import TYPE_CHECKING, TypeVar

import pytest
from conftest import FIXTURES, seen_in_this_run
from mcp9x_bridge import fsmsg, hwmsg, procmsg, proto
from mcp9x_bridge.client import (
    ConnectionLost,
    GuestClient,
    GuestUnavailable,
    RequestTimeout,
)
from mcp9x_bridge.errors import GuestError

if TYPE_CHECKING:
    from conftest import Guest, GuestRun

ROOT = Path(__file__).resolve().parents[2]
VXD = ROOT / "build" / "MCP9X.VXD"
INTERFACE = ROOT / "obj" / "vxdid.h"
CHUNK = 0x4000
MARKER = "MCP9XVXD.TRY"
SUM_SIZE = 40
NO_SUM = (
    "not loaded, MCP9X.VXD has no checksum at its end: "
    "it is damaged or cut off, or its build wrote none"
)
WRONG_LENGTH = "not loaded, MCP9X.VXD does not have the length that its checksum names"
DAMAGED = "not loaded, MCP9X.VXD is damaged: its SHA-256 is not the one at its end"
# How long a test waits for the lines of a worker in MCP9X.LOG, and how long
# it waits with Log=0 before it concludes that the log has not changed.
LOG_WAIT_S = 20.0
NO_LOG_WAIT_S = 4.0
# On two systems the driver refused 29 and 47 calls in 20 s.
RACE_SECONDS = 20
# How many programs a test ends while they call the driver.
KILLS = 25
# How often a test loads the driver and closes its handle during a call.
UNLOADS = 60
DRIVER_CAPS = (
    proto.CAP_VXD_DYNAMIC
    | proto.CAP_VXD_STATIC
    | proto.CAP_HW_PHYSMEM
    | proto.CAP_HW_DISK
    | proto.CAP_HW_IO_SEQ
    | proto.CAP_HARD_RESET
)
# The capabilities of a worker that has loaded the driver of this build.
LOADED_CAPS = (
    proto.CAP_VXD_DYNAMIC
    | proto.CAP_HW_PHYSMEM
    | proto.CAP_HW_DISK
    | proto.CAP_HW_IO_SEQ
    | proto.CAP_HARD_RESET
)
# At most one of these flags is set.
DRIVER_HEALTH = (
    proto.HEALTH_DRIVER_SKIPPED
    | proto.HEALTH_DRIVER_DAMAGED
    | proto.HEALTH_DRIVER_FAILED
)

_T = TypeVar("_T")


class Daemon:
    """The daemon of the guest, whose worker can be started again."""

    def __init__(self, address: tuple[str, int], secret: bytes) -> None:
        self.address = address
        self.secret = secret
        self.directory = ""
        self.codec = "cp1252"
        self.ini = b""

    def run(self, step: Callable[[GuestClient], Awaitable[_T]]) -> _T:
        async def main() -> _T:
            client = GuestClient(*self.address, self.secret, connect_timeout=5.0)
            try:
                return await step(client)
            finally:
                await client.close()

        return asyncio.run(main())

    async def part(
        self, client: GuestClient, name: str, offset: int, length: int
    ) -> tuple[int, bytes] | None:
        """The size of a file in the directory of the daemon and the bytes from
        this offset on, None when the file is missing."""
        payload = fsmsg.pack_fs_read(
            f"{self.directory}\\{name}", offset, length, self.codec
        )
        try:
            return fsmsg.parse_fs_read(await client.request(proto.FS_READ, payload))
        except GuestError as error:
            assert error.status == proto.E_WIN32, error
            return None

    async def read(
        self, client: GuestClient, name: str, start: int = 0
    ) -> bytes | None:
        """The content of a file in the directory of the daemon from this offset
        on, None when the file is missing."""
        data = b""
        while True:
            answer = await self.part(client, name, start + len(data), CHUNK)
            if answer is None:
                return None
            size, part = answer
            data += part
            if not part or start + len(data) >= size:
                return data

    async def write(self, client: GuestClient, name: str, data: bytes) -> None:
        flags = proto.FS_WRITE_CREATE
        for offset in range(0, max(len(data), 1), CHUNK):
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

    async def put(self, client: GuestClient, name: str, data: bytes | None) -> None:
        """Writes a file in the directory of the daemon; None deletes it."""
        if data is not None:
            await self.write(client, name, data)
        elif await self.read(client, name) is not None:
            await self.delete(client, name)
        assert await self.read(client, name) == data

    def ini_with(self, line: bytes, log: bool = True) -> bytes:
        """Returns MCP9X.INI of the guest with this line for the driver, and
        with or without the log file."""
        text = re.sub(rb"(?im)^(Driver|Log)=.*\r?\n", b"", self.ini)
        text, count = re.subn(
            rb"(?im)^(\[mcp9x\][^\r\n]*\r?\n)",
            lambda match: match[1] + line + (b"Log=1\r\n" if log else b"Log=0\r\n"),
            text,
            count=1,
        )
        assert count == 1, "MCP9X.INI has no section [mcp9x]"
        return text

    def start_with(
        self,
        driver: bytes | None,
        line: bytes = b"Driver=1\r\n",
        marker: bytes | None = None,
        log: bool = True,
    ) -> tuple[int, list[str]]:
        """Starts a worker beside this driver file, with this line in
        MCP9X.INI, with or without a marker, and with or without the log.
        Returns the capabilities of its hello and what it wrote to the log
        about the driver."""

        async def step(client: GuestClient) -> tuple[int, list[str]]:
            await client.connect()
            await self.put(client, "MCP9X.VXD", driver)
            await self.put(client, "MCP9X.INI", self.ini_with(line, log))
            await self.put(client, MARKER, marker)
            return await self.start(client, log)

        return self.run(step)

    def start_again(self) -> tuple[int, list[str]]:
        """Starts a worker without changing the files."""

        async def step(client: GuestClient) -> tuple[int, list[str]]:
            await client.connect()
            return await self.start(client)

        return self.run(step)

    def look(self) -> tuple[bytes | None, int]:
        """Returns the marker and what SYS_HEALTH reports about the driver."""

        async def step(client: GuestClient) -> tuple[bytes | None, int]:
            await client.connect()
            flags = (await client.health())["flags"]
            assert isinstance(flags, int)
            marker = await self.read(client, MARKER)
            return marker, flags & DRIVER_HEALTH

        return self.run(step)

    async def start(
        self, client: GuestClient, log: bool = True
    ) -> tuple[int, list[str]]:
        # The log of a guest can have megabytes, so only its new part is read.
        before = await self.part(client, "MCP9X.LOG", 0, 1) or (0, b"")
        await self.next_worker(client)
        assert client.session is not None
        # The io worker writes the lines later; on Windows 98 SE that took more
        # than 1 s. They are complete when two reads return the same.
        text = ""
        deadline = time.monotonic() + (LOG_WAIT_S if log else NO_LOG_WAIT_S)
        while time.monotonic() < deadline:
            await asyncio.sleep(0.5)
            new = await self.read(client, "MCP9X.LOG", before[0]) or b""
            last, text = text, new.decode(self.codec, "replace")
            if log and text == last and re.search(r"(?s)worker: start.*driver: ", text):
                break
        assert await client.ping(b"back") == b"back"
        if not log:
            # The supervisor and the worker before this one can still write.
            assert "worker: start" not in text, "a worker wrote to MCP9X.LOG with Log=0"
            return client.session.caps, []
        assert "worker: start" in text, "the new worker wrote nothing to MCP9X.LOG"
        last = text[text.rindex("worker: start") :]
        return client.session.caps, re.findall(r"driver: (.*?)\r?\n", last)


@pytest.fixture(scope="module")
def daemon(guest_address: tuple[str, int], secret: bytes) -> Iterator[Daemon]:
    if not VXD.is_file():
        pytest.skip("build/ has no MCP9X.VXD (make vxd)")
    daemon = Daemon(guest_address, secret)

    async def look(client: GuestClient) -> list[bytes | None] | str:
        session = await client.connect()
        if not session.caps & proto.CAP_WIN9X:
            return "the guest is not Windows 9x (no CAP_WIN9X)"
        if not session.caps & proto.CAP_DEBUG:
            return "the daemon is not a debug build (no CAP_DEBUG)"
        daemon.codec = session.ansi_codec
        daemon.directory = str((await client.sysinfo())["exe_path"]).rpartition("\\")[0]
        return [await daemon.read(client, name) for name in names]

    names = ("MCP9X.VXD", "MCP9X.INI", MARKER)
    found = daemon.run(look)
    if isinstance(found, str):
        pytest.skip(found)
    assert found[1] is not None, "the daemon has no MCP9X.INI"
    daemon.ini = found[1]

    async def restore(client: GuestClient) -> None:
        await client.connect()
        for name, data in zip(names, found, strict=True):
            await daemon.put(client, name, data)
        await daemon.next_worker(client)

    try:
        yield daemon
    finally:
        daemon.run(restore)


def signed(body: bytes) -> bytes:
    """A file with the checksum that tools/vxdfix.py appends to a driver."""
    return body + b"M9XS" + struct.pack("<I", len(body)) + hashlib.sha256(body).digest()


def interface() -> bytes:
    """MCP9X_VXD_INTERFACE of this build, as it is in the file of the driver."""
    match = re.search(r"MCP9X_VXD_INTERFACE 0x([0-9a-f]{8})UL", INTERFACE.read_text())
    assert match, INTERFACE
    return int(match[1], 16).to_bytes(4, "little")


def explained(guest_run: GuestRun, *words: str) -> None:
    """sys_health of the bridge has these words, and the state is ok."""

    async def scenario(guest: Guest) -> None:
        health = await guest.call("sys_health")
        assert health["state"] == "ok"
        assert [word for word in words if word not in health["detail"]] == []

    guest_run(scenario)


@pytest.mark.parametrize("line", [b"", b"Driver=0\r\n"])
def test_without_the_setting_the_driver_is_not_loaded(
    daemon: Daemon, line: bytes
) -> None:
    """The daemon does not load a driver only because its file is there."""
    caps, log = daemon.start_with(VXD.read_bytes(), line)
    assert not caps & DRIVER_CAPS
    assert log == ["none, MCP9X.INI does not have Driver=1"]
    assert daemon.look() == (None, 0)


def test_without_the_file_the_daemon_has_the_minimal_profile(
    daemon: Daemon, guest_run: GuestRun
) -> None:
    caps, log = daemon.start_with(None)
    assert not caps & DRIVER_CAPS
    assert log == ["none, the directory of the daemon has no MCP9X.VXD"]
    assert daemon.look() == (None, proto.HEALTH_DRIVER_FAILED)
    caps, _ = daemon.start_with(None, log=False)
    assert not caps & DRIVER_CAPS
    assert daemon.look() == (None, proto.HEALTH_DRIVER_FAILED)
    explained(guest_run, "MCP9X.INI has Driver=1", "of the same build", "Log=1")


def test_the_worker_loads_the_driver_beside_the_program(daemon: Daemon) -> None:
    """The hello has the capability of the load and those of the memory,
    port and disk commands and of the reset by the driver."""
    caps, log = daemon.start_with(VXD.read_bytes())
    assert caps & DRIVER_CAPS == LOADED_CAPS
    assert log == [
        f"loaded by the daemon, interface 0x{interface()[::-1].hex().upper()}"
    ]
    assert daemon.look() == (None, 0), "the marker of the load is still there"


def test_after_a_load_that_did_not_end_the_driver_is_not_loaded(
    daemon: Daemon,
) -> None:
    """A marker beside MCP9X.EXE means that an earlier load did not end.
    The driver of the test is a good one, so only the marker keeps the
    daemon from loading it. The daemon does not load the driver at this
    start and at the next one, until the marker is deleted."""
    marker = b"MCP9X.VXD is being loaded.\r\n"
    for again in (False, True):
        if again:
            caps, log = daemon.start_again()
        else:
            caps, log = daemon.start_with(VXD.read_bytes(), marker=marker)
        assert not caps & DRIVER_CAPS
        assert log == [
            "not loaded, MCP9XVXD.TRY exists: an earlier load of MCP9X.VXD did not end",
            "to load it at the next start, delete MCP9XVXD.TRY",
        ]
        assert daemon.look() == (marker, proto.HEALTH_DRIVER_SKIPPED)
    caps, _ = daemon.start_with(VXD.read_bytes())
    assert caps & DRIVER_CAPS == LOADED_CAPS
    assert daemon.look() == (None, 0)


def test_an_empty_marker_does_not_stop_a_load(daemon: Daemon) -> None:
    """The daemon empties the marker before it deletes it. When the power
    fails between the two, the disk has an empty marker of a load that ended."""
    caps, log = daemon.start_with(VXD.read_bytes(), marker=b"")
    assert caps & DRIVER_CAPS == LOADED_CAPS
    assert len(log) == 1
    assert daemon.look() == (None, 0)


def test_a_driver_of_another_build_is_not_used(daemon: Daemon) -> None:
    """The daemon loads a driver with another interface, requests its version
    and closes it. The next worker loads the right one, so the wrong one did
    not stay in memory. No marker stays: Windows did not stop."""
    data = VXD.read_bytes()
    own = interface()
    other = bytes(b ^ 0xFF for b in own)
    body = data[:-SUM_SIZE]
    assert signed(body) == data
    assert body.count(own) >= 1
    caps, log = daemon.start_with(signed(body.replace(own, other)))
    assert not caps & DRIVER_CAPS
    number, right = (value[::-1].hex().upper() for value in (other, own))
    assert log == [
        f"not used, it is of another build, with the interface 0x{number}",
        f"the interface of this daemon is 0x{right}",
    ]
    assert daemon.look() == (None, proto.HEALTH_DRIVER_FAILED)
    caps, _ = daemon.start_with(data)
    assert caps & DRIVER_CAPS == LOADED_CAPS
    assert daemon.look() == (None, 0)


@pytest.mark.parametrize("change", ["no checksum", "cut off", "shorter", "one bit"])
def test_a_damaged_driver_file_is_not_loaded(
    daemon: Daemon, guest_run: GuestRun, change: str
) -> None:
    """The daemon compares the file with the checksum at its end before it
    writes the marker and before Windows opens the file. Three of the changes
    do not keep Windows from loading the driver: a control build without the
    comparison loaded these files. "cut off" takes away a part of the driver
    and was not tried with that build.
    With Log=0 the flag of SYS_HEALTH is the only sign, and sys_health of the
    bridge explains it."""
    data = VXD.read_bytes()
    body, end = data[:-SUM_SIZE], data[-SUM_SIZE:]
    if change == "no checksum":
        file, reason = body, NO_SUM
    elif change == "cut off":
        file, reason = data[: len(data) // 2], NO_SUM
    elif change == "shorter":
        file, reason = body[:-8] + end, WRONG_LENGTH
    else:
        at = body.index(bytes(64)) + 32  # in the zeros that fill a page
        file, reason = body[:at] + b"\x01" + body[at + 1 :] + end, DAMAGED
    caps, log = daemon.start_with(file)
    assert not caps & DRIVER_CAPS
    assert log == [reason]
    assert daemon.look() == (None, proto.HEALTH_DRIVER_DAMAGED)
    caps, _ = daemon.start_with(file, log=False)
    assert not caps & DRIVER_CAPS
    assert daemon.look() == (None, proto.HEALTH_DRIVER_DAMAGED)
    explained(guest_run, "does not match the checksum", "copy MCP9X.VXD")


def test_a_file_that_is_no_driver_is_not_loaded(daemon: Daemon) -> None:
    """The file has a correct checksum, so Windows is asked to load it."""
    caps, log = daemon.start_with(signed(b"This is no driver.\r\n" * 20))
    assert not caps & DRIVER_CAPS
    assert len(log) == 1
    assert log[0].startswith("none, Windows did not load MCP9X.VXD, error ")
    assert daemon.look() == (None, proto.HEALTH_DRIVER_FAILED)
    # The next worker tries again.
    assert daemon.start_again() == (caps, log)
    assert daemon.look() == (None, proto.HEALTH_DRIVER_FAILED)
    seen_in_this_run(log[0])


async def vxdcall(
    daemon: Daemon, client: GuestClient, seconds: int = 0, mode: str = ""
) -> list[str]:
    """Runs VXDCALL.EXE in the directory of the daemon; returns the lines of its report."""
    await client.connect()
    program = f"{daemon.directory}\\VXDCALL.EXE"
    await daemon.write(client, "VXDCALL.EXE", (FIXTURES / "VXDCALL.EXE").read_bytes())
    try:
        what = f"{mode}{seconds}" if seconds else ""
        command = f'"{program}" {daemon.directory}\\VXDCALL.TXT {what}'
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


@pytest.mark.parametrize("what", ["memory", "disk"])
def test_a_program_that_is_ended_during_a_call(loaded: Daemon, what: str) -> None:
    """VXDCALL.EXE reads memory or a disk through the driver in a loop, and
    the daemon ends it. An ended thread that had left the driver busy would
    make every later read of the daemon fail with ERROR_BUSY (170)."""
    mode, command, read = {
        "memory": (
            "r60",
            proto.HW_PHYS_READ,
            hwmsg.pack_phys_read(0xF0000, 16, device=False),
        ),
        "disk": (
            "d60",
            proto.HW_DISK_READ,
            hwmsg.pack_disk_read(0, 0, 1, flush=False),
        ),
    }[what]

    async def step(client: GuestClient) -> int:
        await client.connect()
        program = f"{loaded.directory}\\VXDCALL.EXE"
        await loaded.write(
            client, "VXDCALL.EXE", (FIXTURES / "VXDCALL.EXE").read_bytes()
        )
        first = await client.request(command, read)
        busy = 0
        for number in range(KILLS):
            # A program that ends has its file open for a moment longer, and
            # the next one would not start its loop with the same name.
            payload = procmsg.pack_proc_exec(
                0,
                0,
                0,
                f'"{program}" {loaded.directory}\\ENDED{number}.TXT {mode}',
                loaded.directory,
                loaded.codec,
            )
            started = await client.request(proto.PROC_EXEC, payload, timeout_ms=10000)
            pid = procmsg.parse_proc_exec(started)["pid"]
            assert isinstance(pid, int)
            await asyncio.sleep(0.5 + 0.037 * number)
            # The program is in the driver for most of its time.
            for _ in range(5):
                try:
                    assert await client.request(command, read) == first
                except GuestError as error:
                    assert (error.status, error.code) == (proto.E_VXD, 170)
                    busy += 1
            report = await loaded.read(client, f"ENDED{number}.TXT")
            assert report == b"reading\r\n", f"program {number} is not in its loop"
            await client.request(proto.PROC_KILL, procmsg.pack_proc_kill(pid, 99))
            # Windows ends the thread when its call has returned.
            deadline = time.monotonic() + 5.0
            while True:
                try:
                    assert await client.request(command, read) == first
                    break
                except GuestError as error:
                    assert (error.status, error.code) == (proto.E_VXD, 170)
                    assert time.monotonic() < deadline, f"busy after program {number}"
                await asyncio.sleep(0.1)
        await asyncio.sleep(0.5)
        await loaded.delete(client, "VXDCALL.EXE")
        for number in range(KILLS):
            await loaded.delete(client, f"ENDED{number}.TXT")
        return busy

    busy = loaded.run(step)
    seen_in_this_run(f"{KILLS} programs ended, {busy} reads refused before")
    # A read of a disk takes long enough that some of the reads of the daemon
    # come during one of the program.
    assert what == "memory" or busy > 0
    # The ended threads do not keep the driver in memory: Windows unloads it
    # when the worker that had loaded it ends.
    loaded.start_with(VXD.read_bytes(), line=b"Driver=0\r\n")
    lines = loaded.run(lambda client: vxdcall(loaded, client))
    assert lines[-1].startswith("the driver is not loaded"), lines[-1]


def test_other_programs_use_ms_dos_during_the_reads_of_a_disk(loaded: Daemon) -> None:
    """The driver passes the sectors through the translation buffer of
    Windows. DOS16.EXE calls MS-DOS, and Windows copies the returned data
    through the same buffer. The test runs it once without disk reads and once
    while VXDCALL.EXE and the daemon read a disk. No answer of a run may
    differ from the first one of the same call."""
    pattern = (
        r"done, dos: (\d+) loops, country (\d+) errors (\d+) wrong, "
        r"device (\d+) errors (\d+) wrong, first answers (\w{8})"
    )

    async def step(client: GuestClient) -> tuple[str, str, str, int, int]:
        await client.connect()

        async def start(program: str, report: str, what: str) -> None:
            folder = loaded.directory
            command = f'"{folder}\\{program}" {folder}\\{report} {what}'
            payload = procmsg.pack_proc_exec(0, 0, 0, command, folder, loaded.codec)
            await client.request(proto.PROC_EXEC, payload, timeout_ms=10000)

        async def report(name: str, seconds: float) -> str:
            deadline = time.monotonic() + seconds
            while True:
                text = (await loaded.read(client, name) or b"").decode("ascii")
                lines = text.splitlines(keepends=True)
                if lines and re.match(r"done.*\n", lines[-1]):
                    return lines[-1].strip()
                assert time.monotonic() < deadline, (name, text)
                await asyncio.sleep(0.25)

        for name in ("DOS16.EXE", "VXDCALL.EXE"):
            await loaded.write(client, name, (FIXTURES / name).read_bytes())
        await start("DOS16.EXE", "DOS16A.TXT", "5")
        alone = await report("DOS16A.TXT", 40.0)
        read = hwmsg.pack_disk_read(0, 0, 1, flush=False)
        first = await client.request(proto.HW_DISK_READ, read)
        await start("VXDCALL.EXE", "VXDCALL.TXT", f"d{RACE_SECONDS}")
        await start("DOS16.EXE", "DOS16B.TXT", str(RACE_SECONDS))
        good = busy = 0
        end = time.monotonic() + RACE_SECONDS
        while time.monotonic() < end:
            try:
                assert await client.request(proto.HW_DISK_READ, read) == first
                good += 1
            except GuestError as error:
                assert (error.status, error.code) == (proto.E_VXD, 170)
                busy += 1
        beside = await report("DOS16B.TXT", 60.0)
        reads = await report("VXDCALL.TXT", 60.0)
        await asyncio.sleep(0.5)
        for name in (
            "DOS16.EXE",
            "VXDCALL.EXE",
            "DOS16A.TXT",
            "DOS16B.TXT",
            "VXDCALL.TXT",
        ):
            await loaded.delete(client, name)
        return alone, beside, reads, good, busy

    if not (FIXTURES / "DOS16.EXE").is_file():
        pytest.skip("build/fixtures has no DOS16.EXE (make fixtures)")
    alone, beside, reads, good, busy = loaded.run(step)
    seen_in_this_run(f"without disk reads: {alone}")
    seen_in_this_run(f"during the reads: {beside}")
    seen_in_this_run(f"{reads}; of the daemon: {good} good, {busy} refused")
    before, after = re.fullmatch(pattern, alone), re.fullmatch(pattern, beside)
    assert before and after
    for found in (before, after):
        loops, *counts = map(int, found.groups()[:5])
        assert loops and counts == [0] * 4
    assert before[6] == after[6], "the first answers of the two runs differ"
    match = re.fullmatch(
        r"done, reads: (\d+), refused: (\d+), errors: (\d+), wrong: (\d+)", reads
    )
    assert match, reads
    done, _, errors, wrong = map(int, match.groups())
    # VXDCALL.EXE compares each read with its first one.
    assert done > 100
    assert errors == wrong == 0


def test_the_last_handle_is_closed_during_a_call(daemon: Daemon) -> None:
    """One thread of VXDCALL.EXE closes the only handle of the driver while
    another one is in a call. The driver refuses the unload then, because the
    call returns to its code."""
    if not (FIXTURES / "VXDCALL.EXE").is_file():
        pytest.skip("build/fixtures has no VXDCALL.EXE (make fixtures)")
    caps, _ = daemon.start_with(VXD.read_bytes(), line=b"Driver=0\r\n")
    assert not caps & DRIVER_CAPS
    line = daemon.run(lambda client: vxdcall(daemon, client, UNLOADS, "u"))[-1]
    match = re.fullmatch(
        r"done, unloads: (\d+) of (\d+) loads, (\d+) reads, (\d+) kept, "
        r"(\d+) stuck, error (\d+)",
        line,
    )
    assert match, line
    done, loads, reads, _, stuck, _ = map(int, match.groups())
    seen_in_this_run(line)
    assert done == loads
    assert reads
    assert stuck == 0


def test_a_driver_that_was_left_in_memory_is_unloaded(daemon: Daemon) -> None:
    """Windows counts only the handle of the open that has loaded the driver.
    When it is closed while a program has another handle, the driver refuses
    the unload, and nothing unloads it later. The next worker unloads it. It
    has no driver afterwards, because the file is not there."""
    if not (FIXTURES / "VXDCALL.EXE").is_file():
        pytest.skip("build/fixtures has no VXDCALL.EXE (make fixtures)")
    daemon.start_with(VXD.read_bytes(), line=b"Driver=0\r\n")
    line = daemon.run(lambda client: vxdcall(daemon, client, 1, "k"))[-1]
    assert line == "done, second handle: error 0, driver in memory: 1"
    caps, log = daemon.start_with(None)
    assert not caps & DRIVER_CAPS
    assert log == ["none, the directory of the daemon has no MCP9X.VXD"]


def test_no_interrupt_is_served_between_the_steps_of_a_list(loaded: Daemon) -> None:
    """The driver reads the waiting requests of the interrupt controller
    64 times in each list. A request of the timer that comes during a list stays
    there until the end of the list when the processor accepts no interrupt."""
    line = loaded.run(lambda client: vxdcall(loaded, client, RACE_SECONDS, "i"))[-1]
    match = re.fullmatch(
        r"done, timer: (\d+) lists, (\d+) errors, (\d+) requests, (\d+) served", line
    )
    assert match, line
    lists, errors, came, served = map(int, match.groups())
    seen_in_this_run(line)
    assert lists and errors == 0
    assert came > 0, "no request of the timer was seen during a list"
    assert served == 0


def test_no_thread_runs_between_the_steps_of_a_list(loaded: Daemon) -> None:
    """One thread of VXDCALL.EXE selects a register of the CMOS memory in a
    loop, while the driver selects and reads another one 32 times in each
    list. A thread that ran between two steps of a list would leave its own
    register selected, and the list would return a wrong value."""
    line = loaded.run(lambda client: vxdcall(loaded, client, RACE_SECONDS, "c"))[-1]
    match = re.fullmatch(
        r"done, ports: (\d+) lists, (\d+) errors, (\d+) wrong values, "
        r"register \w\w, (\d+) loops",
        line,
    )
    assert match, line
    lists, errors, wrong, loops = map(int, match.groups())
    seen_in_this_run(line)
    assert lists and loops
    assert (errors, wrong) == (0, 0)
