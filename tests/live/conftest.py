"""Fixtures of the live tests: they talk to a real MCP9X daemon.

Run from the repository root, against Wine on this machine or a VM:

    uv run --project bridge pytest tests/live
    uv run --project bridge pytest tests/live --guest 10.0.9.98 --secret SECRET

Options: --guest HOST (default 127.0.0.1), --guest-port PORT (default
9800), --secret SECRET (default "test-secret"), --guest-timeout SECONDS
(default 5, the longest wait for one answer), --handshake-limit SECONDS
(default 10, the time the daemon allows from the accept to SYS_AUTH).

The tests of the DBG_* commands need a debug build of the daemon and are
skipped without one. Three of them end the worker process (DBG_EXIT,
DBG_CRASH, DBG_HANG_NET) and wait for the supervisor to start the next
one; the test of DBG_HANG_NET takes as long as HangSeconds of MCP9X.INI.

The daemon admits one bridge address, serves one session and holds at
most four connections, so the tests must run on the configured bridge
address, one test process at a time, and no bridge may be connected
meanwhile. Every test opens its own connections with plain blocking
sockets; `mcp9x_bridge.frame` encodes and decodes the frames.

The daemon closes a connection with a TCP reset. A Link takes a reset and
an end of stream alike as "closed", and closes its own socket as soon as it
sees either: a connection that the client keeps open after the daemon has
ended it stays in the TCP stack of Windows 9x.

Test modules get Link objects from the fixtures `link`, `session`,
`debug_session` and `open_link`. They import from this file only what is
no fixture, such as `seen_in_this_run()`.

The tests of the tool commands (test_fs.py, test_reg.py, test_proc.py,
test_ui.py, test_hw.py) use the fixture `guest_run`. It runs a coroutine with a
`Guest`: one `GuestClient` of the bridge and, on the same session, the MCP
tools of a server built in this process. Their rules:

* A test removes what it made on the guest: files, registry keys,
  processes and windows, also when it fails.
* The list view, tree view and menu tests need Windows 9x (CAP_WIN9X in
  the hello) and are skipped elsewhere: Wine has no arena shared by all
  processes and cannot read the menu of another process.
* A test that needs a window is skipped when the program shows none
  (Wine without a display).

The tests of the COM commands (test_com.py), of the COM tools
(test_com_tools.py) and the COM scenarios of test_scenarios.py use the
fixture `com_servers`. It copies MODALSRV.EXE and TESTSRV.DLL from
build/fixtures to the guest and registers them, and copies HANG16.EXE and
COMPROBE.EXE, which some tests run; after the last test of the run it
removes the registration and the files. Without CAP_COM in the hello, or
without these files on the host (`make fixtures`), these tests are
skipped.

The summary of a run has a line with the counters of the `GuestClient`
objects of the run, added up: how many there were, how often one asked
the daemon for the tick count of the guest (it asks when a response has
not come within its own wait, as with a guest whose clock runs slower
than that of the host), and how many requests a client gave up because
no response came.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import socket
import struct
import time
import weakref
from collections import Counter
from collections.abc import Awaitable, Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, TypeVar

import pytest
from mcp import Client
from mcp.types import TextContent
from mcp9x_bridge import auth, fsmsg, procmsg, proto
from mcp9x_bridge.audit import AuditLog
from mcp9x_bridge.client import GuestClient, PendingRequest
from mcp9x_bridge.config import Config
from mcp9x_bridge.errors import BridgeError, GuestError
from mcp9x_bridge.frame import Frame, FrameReader, request
from mcp9x_bridge.server import build_server
from mcp9x_bridge.sysmsg import SessionInfo

_T = TypeVar("_T")


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("mcp9x", "MCP9X daemon under test")
    group.addoption(
        "--guest", default="127.0.0.1", metavar="HOST", help="address of the daemon"
    )
    group.addoption(
        "--guest-port",
        type=int,
        default=proto.TCP_PORT,
        metavar="PORT",
        help="TCP port of the daemon",
    )
    group.addoption(
        "--secret", default="test-secret", help="shared secret of the daemon"
    )
    group.addoption(
        "--guest-timeout",
        type=float,
        default=5.0,
        metavar="SECONDS",
        help="longest wait for one answer of the daemon",
    )
    group.addoption(
        "--handshake-limit",
        type=float,
        default=10.0,
        metavar="SECONDS",
        help="time the daemon allows from the accept to SYS_AUTH",
    )
    group.addoption(
        "--long-tests",
        action="store_true",
        help="also run the tests that take more than ten minutes each",
    )


# The counters of the clients of the bridge in this run, for the summary.
_BRIDGE_COUNTS = {"clients": 0, "clock_questions": 0, "timeouts": 0}


@pytest.fixture(autouse=True, scope="session")
def _bridge_counts() -> Iterator[None]:
    """Adds the counters of each GuestClient to those of the run when the
    client is closed, and names in the summary the test and the request
    for which a client asked the clock of the guest."""
    close = GuestClient.close
    allows = PendingRequest._guest_clock_allows
    counted: weakref.WeakKeyDictionary[GuestClient, tuple[int, int]] = (
        weakref.WeakKeyDictionary()
    )

    async def counting_close(self: GuestClient) -> None:
        questions, timeouts = counted.get(self, (0, 0))
        if self not in counted:
            _BRIDGE_COUNTS["clients"] += 1
        counted[self] = (self.clock_questions, self.timeouts)
        _BRIDGE_COUNTS["clock_questions"] += self.clock_questions - questions
        _BRIDGE_COUNTS["timeouts"] += self.timeouts - timeouts
        await close(self)

    async def naming_allows(self: PendingRequest) -> bool:
        before = self._client.clock_questions
        try:
            return await allows(self)
        finally:
            if self._client.clock_questions != before:
                command = proto.CMD_NAMES.get(self.cmd_id, f"0x{self.cmd_id:04X}")
                seen_in_this_run(
                    f"a bridge client asked the guest clock while it waited for {command}"
                )

    GuestClient.close = counting_close  # type: ignore[method-assign]
    PendingRequest._guest_clock_allows = naming_allows  # type: ignore[method-assign]
    try:
        yield
    finally:
        GuestClient.close = close  # type: ignore[method-assign]
        PendingRequest._guest_clock_allows = allows  # type: ignore[method-assign]


# These are the audit counters of the bridges of this run, which the
# summary prints. They count the tool calls by status, and by tool the
# calls with the status "profile" and the calls that the daemon answered
# with E_UNSUPPORTED (docs/AUDIT.md, workload 1).
_AUDIT_COUNTS: dict[str, Counter[str]] = {
    "by_status": Counter(),
    "profile": Counter(),
    "unsupported": Counter(),
}


def _count_audit(audit: AuditLog) -> None:
    counters = audit.counters()
    for key, total in _AUDIT_COUNTS.items():
        total.update(counters[key])


def _counted(counter: Counter[str]) -> str:
    """Returns the total of a counter and, when it has entries, each of them."""
    total = sum(counter.values())
    if not counter:
        return str(total)
    entries = ", ".join(f"{name} {count}" for name, count in counter.most_common())
    return f"{total} ({entries})"


# What tests of this run saw: which of the outcomes that a test accepts
# occurred, and values that a test measured. A key is a line of the
# summary, and its value is the number of times a test added the line.
_SEEN: dict[str, int] = {}


def seen_in_this_run(text: str) -> None:
    """Adds a line to the summary of the run, after the name of the test
    that runs. pytest -q does not show what a passed test printed; the
    summary is printed with -q too. For that reason `make lint` reports
    a print() in this directory."""
    # pytest sets the variable to "FILE::TEST[PARAMETERS] (PHASE)".
    now = os.environ.get("PYTEST_CURRENT_TEST", "")
    name = now.rsplit(" (", 1)[0].split("::", 1)[-1]
    line = f"{name}: {text}" if name else text
    _SEEN[line] = _SEEN.get(line, 0) + 1


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    terminalreporter.write_line(
        "bridge clients: {clients}, questions for the guest clock: "
        "{clock_questions}, requests without a response: {timeouts}".format(
            **_BRIDGE_COUNTS
        )
    )
    terminalreporter.write_line(
        "tool calls through the bridge: {}; with the status profile: {}; "
        "answered with E_UNSUPPORTED: {}".format(
            *(
                _counted(_AUDIT_COUNTS[key])
                for key in ("by_status", "profile", "unsupported")
            )
        )
    )
    for line, times in _SEEN.items():
        again = "" if times == 1 else f" ({times} times)"
        terminalreporter.write_line(f"seen: {line}{again}")


class LinkClosed(ConnectionError):
    """The daemon closed the connection, by a reset or an end of stream.

    A subclass of OSError, so that a test catches it together with the
    errors of the socket.
    """

    def __init__(self, data: bytes = b"") -> None:
        self.data = data
        super().__init__(f"connection closed by the daemon ({len(data)} unused bytes)")


@dataclass(frozen=True)
class Hello:
    """The fields of a SYS_HELLO response."""

    version: int
    platform: int
    os_major: int
    os_minor: int
    os_build: int
    ansi_cp: int
    oem_cp: int
    daemon_version: int
    max_payload: int
    max_response: int
    caps: int
    write_classes: int
    reserved: int
    nonce: bytes


class Link:
    """One TCP connection to the daemon, with blocking calls and a timeout."""

    # ver_min, ver_max, reserved, max_payload, nonce (docs/PROTOCOL.md, SYS_HELLO)
    HELLO_REQUEST = struct.Struct("<BBHI16s")
    # version, platform, os_major, os_minor, os_build, ansi_cp, oem_cp,
    # daemon_version, max_payload, max_response, caps, write_classes, reserved, nonce
    HELLO_RESPONSE = struct.Struct("<BBBBHHHHIIIII16s")

    def __init__(self, host: str, port: int, timeout: float) -> None:
        self.timeout = timeout
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.frames = FrameReader(proto.MAX_PAYLOAD)
        self.client_nonce = b""
        self.hello: Hello | None = None
        # Events that arrived while a response was awaited, oldest first.
        self.events: list[Frame] = []
        self.closed = False
        self._req_id = 0

    def close(self) -> None:
        self.closed = True
        self.sock.close()

    def next_req_id(self) -> int:
        self._req_id += 1
        return self._req_id

    def send(self, data: bytes) -> None:
        """Sends raw bytes; a connection that fails is closed first."""
        try:
            self.sock.sendall(data)
        except OSError:
            self.close()
            raise

    def send_request(
        self,
        cmd_id: int,
        payload: bytes = b"",
        timeout_ms: int = 0,
        req_id: int | None = None,
    ) -> int:
        """Sends one request frame; returns its `req_id`."""
        if req_id is None:
            req_id = self.next_req_id()
        self.send(request(cmd_id, req_id, payload, timeout_ms).encode())
        return req_id

    def recv_frame(self) -> Frame:
        """Returns the next frame from the daemon.

        Raises LinkClosed when the daemon closes the connection first, and
        TimeoutError when neither happens within the timeout.
        """
        deadline = time.monotonic() + self.timeout
        while True:
            frame = self.frames.next_frame()
            if frame is not None:
                return frame
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("no frame from the daemon within the timeout")
            self.sock.settimeout(remaining)
            try:
                data = self.sock.recv(65536)
            except (ConnectionResetError, BrokenPipeError):
                data = b""
            if not data:
                self.close()
                raise LinkClosed
            self.frames.push(data)

    def recv_response(self, req_id: int) -> Frame:
        """Returns the next response frame, which must answer `req_id`.

        Events that arrive before it are kept in `events`.
        """
        while True:
            frame = self.recv_frame()
            if frame.kind == proto.KIND_EVENT:
                self.events.append(frame)
                continue
            assert frame.kind == proto.KIND_RESPONSE, frame.describe()
            assert frame.req_id == req_id, frame.describe()
            assert frame.timeout_ms == 0, frame.describe()
            return frame

    def recv_event(self, cmd_id: int) -> Frame:
        """Returns the oldest event not yet returned; it must be a `cmd_id` event."""
        if not self.events:
            frame = self.recv_frame()
            assert frame.kind == proto.KIND_EVENT, frame.describe()
            self.events.append(frame)
        frame = self.events.pop(0)
        assert frame.cmd_id == cmd_id, frame.describe()
        assert frame.req_id == 0, frame.describe()
        return frame

    def recv_whole_response(self, req_id: int) -> list[Frame]:
        """Returns the frames of one response, up to the one without FLAG_MORE."""
        frames = [self.recv_response(req_id)]
        while frames[-1].more:
            frames.append(self.recv_response(req_id))
        return frames

    def call(self, cmd_id: int, payload: bytes = b"", timeout_ms: int = 0) -> Frame:
        """Sends a request and returns its response frame."""
        req_id = self.send_request(cmd_id, payload, timeout_ms)
        frame = self.recv_response(req_id)
        assert frame.cmd_id == cmd_id, frame.describe()
        return frame

    def read_until_closed(self, seconds: float | None = None) -> bytes:
        """Waits until the daemon closes the connection, `seconds` at most.

        Returns every byte that arrived before the close. A close by reset
        counts like a close by FIN. The socket of this side is closed
        before the method returns. Fails the test when the connection is
        still open after `seconds`, by default the timeout of the link.
        """
        if seconds is None:
            seconds = self.timeout
        received = bytearray()
        deadline = time.monotonic() + seconds
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                pytest.fail(
                    "the daemon did not close the connection within "
                    f"{seconds:g} s ({len(received)} bytes received)"
                )
            self.sock.settimeout(remaining)
            try:
                data = self.sock.recv(65536)
            except TimeoutError:
                continue
            except (ConnectionResetError, BrokenPipeError):
                data = b""
            if not data:
                self.close()
                return bytes(received)
            received += data

    def reset_was_lost(self) -> bool:
        """True when the daemon has closed a connection that looks open.

        The daemon closes with a reset, which TCP does not repeat. When
        the guest has to ask for the address of the host first (ARP),
        only the last of several resets is sent (docs/TESTING.md). A
        guest that has closed the connection answers one more byte with
        a reset; an open connection gives no answer to the first byte of
        a frame.
        """
        self.sock.settimeout(3.0)
        try:
            self.sock.sendall(b"M")
            self.sock.recv(1)
        except (ConnectionResetError, BrokenPipeError):
            return True
        except TimeoutError:
            pass
        return False

    def wait_until_idle(self, seconds: float) -> bool:
        """Asks SYS_HEALTH until it reports no ui stall and no busy worker.

        Returns False when the daemon still reports one after `seconds`.
        """
        not_idle = (
            proto.HEALTH_UI_STALLED
            | proto.HEALTH_UI_BUSY
            | proto.HEALTH_IO_BUSY
            | proto.HEALTH_COM_BUSY
        )
        deadline = time.monotonic() + seconds
        while True:
            answer = self.call(proto.SYS_HEALTH)
            flags = struct.unpack_from("<I", answer.payload, 20)[0]
            if not flags & not_idle:
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.1)

    def say_hello(
        self,
        max_payload: int = proto.MAX_PAYLOAD,
        ver_min: int = proto.PROTO_VERSION,
        ver_max: int = proto.PROTO_VERSION,
    ) -> Frame:
        """Sends SYS_HELLO with a new nonce; returns the response frame."""
        self.client_nonce = auth.new_nonce()
        payload = self.HELLO_REQUEST.pack(
            ver_min, ver_max, 0, max_payload, self.client_nonce
        )
        frame = self.call(proto.SYS_HELLO, payload)
        if frame.status == proto.OK and len(frame.payload) == self.HELLO_RESPONSE.size:
            self.hello = Hello(*self.HELLO_RESPONSE.unpack(frame.payload))
            self.frames.max_payload = self.hello.max_payload
        return frame

    def send_auth(self, secret: bytes) -> Frame:
        """Sends SYS_AUTH with the proof for `secret`; returns the response frame."""
        assert self.hello is not None, "SYS_HELLO comes first"
        proof = auth.client_proof(secret, self.client_nonce, self.hello.nonce)
        return self.call(proto.SYS_AUTH, proof)

    def login(self, secret: bytes, max_payload: int = proto.MAX_PAYLOAD) -> Hello:
        """Runs SYS_HELLO and SYS_AUTH and checks both answers."""
        frame = self.say_hello(max_payload)
        assert frame.status == proto.OK, frame.describe()
        assert self.hello is not None, (
            f"SYS_HELLO response of {len(frame.payload)} bytes"
        )
        answer = self.send_auth(secret)
        assert answer.status == proto.OK, answer.describe()
        expected = auth.server_proof(secret, self.client_nonce, self.hello.nonce)
        assert answer.payload == expected, "the proof of the daemon does not verify"
        return self.hello


@pytest.fixture(scope="session")
def guest_address(pytestconfig: pytest.Config) -> tuple[str, int]:
    """Host and port of the daemon under test."""
    return pytestconfig.getoption("--guest"), pytestconfig.getoption("--guest-port")


@pytest.fixture(scope="session")
def secret(pytestconfig: pytest.Config) -> bytes:
    """The shared secret, as bytes."""
    return pytestconfig.getoption("--secret").encode("utf-8")


@pytest.fixture(scope="session")
def answer_timeout(pytestconfig: pytest.Config) -> float:
    return pytestconfig.getoption("--guest-timeout")


@pytest.fixture(scope="session")
def handshake_limit(pytestconfig: pytest.Config) -> float:
    """Seconds from the accept to SYS_AUTH that the daemon allows."""
    return pytestconfig.getoption("--handshake-limit")


OpenLink = Callable[[], Link]


@pytest.fixture
def open_link(
    guest_address: tuple[str, int], answer_timeout: float
) -> Iterator[OpenLink]:
    """Opens connections to the daemon; closes them after the test."""
    links: list[Link] = []

    def factory() -> Link:
        host, port = guest_address
        try:
            link = Link(host, port, answer_timeout)
        except OSError as exc:
            pytest.fail(f"cannot connect to the daemon at {host} port {port}: {exc}")
        links.append(link)
        return link

    yield factory
    for link in links:
        link.close()


NextWorker = Callable[[float], Link]


@pytest.fixture
def next_worker(
    guest_address: tuple[str, int], secret: bytes, answer_timeout: float
) -> Iterator[NextWorker]:
    """Opens a session with the worker that the supervisor starts next.

    `next_worker(seconds)` tries for at most `seconds` until a connection
    passes SYS_HELLO and SYS_AUTH. A test that has ended the worker uses
    it to reach the next one.
    """
    links: list[Link] = []

    def factory(seconds: float) -> Link:
        host, port = guest_address
        deadline = time.monotonic() + seconds
        while True:
            link = None
            try:
                link = Link(host, port, answer_timeout)
                link.login(secret)
            except (OSError, AssertionError):
                if link is not None:
                    link.close()
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.5)
            else:
                links.append(link)
                return link

    yield factory
    for link in links:
        link.close()


@pytest.fixture
def link(open_link: OpenLink) -> Link:
    """A connection on which nothing was sent yet."""
    return open_link()


@pytest.fixture
def session(open_link: OpenLink, secret: bytes) -> Link:
    """A connection that passed SYS_HELLO and SYS_AUTH."""
    link = open_link()
    link.login(secret)
    return link


@pytest.fixture
def debug_session(open_link: OpenLink, secret: bytes) -> Iterator[Link]:
    """A session with a daemon that has the DBG_* commands; skips without them.

    The tests that use it stall the daemon or occupy a worker for a while.
    After the test the fixture waits until the daemon reports neither, so
    that the next test starts with an idle daemon.
    """
    link = open_link()
    hello = link.login(secret)
    if not hello.caps & proto.CAP_DEBUG:
        pytest.skip("the daemon is not a debug build (no CAP_DEBUG)")
    yield link
    idle = False
    with contextlib.suppress(OSError, AssertionError):
        if link.closed:
            link = open_link()
            link.login(secret)
        idle = link.wait_until_idle(15.0)
    if not idle:
        pytest.fail("the daemon did not become idle after the test")


class Guest:
    """The guest as a tool test sees it: the client and the MCP tools.

    Both use one session, because the daemon serves one session only.
    """

    def __init__(
        self,
        client: GuestClient,
        mcp_client: Client,
        session: SessionInfo,
        system: dict[str, Any],
    ) -> None:
        self.client = client
        self.mcp_client = mcp_client
        self.session = session
        # The answer to SYS_SYSINFO.
        self.system = system
        self._cleanups: list[Callable[[], Awaitable[object]]] = []

    @property
    def win9x(self) -> bool:
        return bool(self.session.caps & proto.CAP_WIN9X)

    @property
    def codec(self) -> str:
        return self.session.ansi_codec

    def need_win9x(self, what: str) -> None:
        """Skips the test on a guest that is not Windows 9x."""
        if not self.win9x:
            pytest.skip(f"{what} needs Windows 9x (the hello has no CAP_WIN9X)")

    async def call(self, tool: str, /, **arguments: Any) -> dict[str, Any]:
        """Calls a tool that must succeed; returns its structured content."""
        result = await self.mcp_client.call_tool(tool, arguments)
        assert not result.is_error, result.content
        assert result.structured_content is not None
        return result.structured_content

    async def error(self, tool: str, /, **arguments: Any) -> str:
        """Calls a tool that must fail; returns the text of the error."""
        result = await self.mcp_client.call_tool(tool, arguments)
        assert result.is_error, result.structured_content
        (block,) = result.content
        assert isinstance(block, TextContent)
        return block.text

    def later(self, cleanup: Callable[[], Awaitable[object]]) -> None:
        """Registers a step that runs after the test, also when it failed."""
        self._cleanups.append(cleanup)

    async def clean_up(self) -> None:
        while self._cleanups:
            with contextlib.suppress(BridgeError, AssertionError, OSError):
                await self._cleanups.pop()()

    async def wait_for(
        self,
        probe: Callable[[], Awaitable[_T]],
        seconds: float = 8.0,
        step: float = 0.25,
    ) -> _T | None:
        """Calls `probe` until it returns a true value; None after `seconds`."""
        deadline = time.monotonic() + seconds
        while True:
            found = await probe()
            if found or time.monotonic() >= deadline:
                return found or None
            await asyncio.sleep(step)

    async def scratch_dir(self) -> str:
        """Makes an empty directory for the files of a test.

        It is removed with its files after the test. A directory that an
        earlier run left behind is emptied first.
        """
        base = str(self.system["windows_dir"]) + "\\TEMP"
        result = await self.mcp_client.call_tool("fs_stat", {"path": base})
        if result.is_error:
            base = str(self.system["windows_dir"])[:2]
        path = base + "\\MCP9XT"
        await self.remove_tree(path)
        await self.call("fs_mkdir", path=path)
        self.later(lambda: self.remove_tree(path))
        return path

    async def remove_tree(self, path: str) -> None:
        """Removes a directory with its content; a missing one is no error."""
        listing = await self.mcp_client.call_tool("fs_list", {"directory": path})
        if listing.is_error or listing.structured_content is None:
            return
        for entry in listing.structured_content["entries"]:
            child = path + "\\" + entry["name"]
            if entry["is_directory"]:
                await self.remove_tree(child)
            else:
                await self.mcp_client.call_tool("fs_delete", {"path": child})
        await self.mcp_client.call_tool("fs_rmdir", {"path": path})

    async def exists(self, path: str) -> bool:
        """True when the guest has a file or directory with this path."""
        try:
            await self.client.request(proto.FS_STAT, fsmsg.pack_path(path, self.codec))
        except BridgeError:
            return False
        return True

    async def processes(self) -> list[dict[str, Any]]:
        return (await self.call("proc_list"))["processes"]

    async def alive(self, pid: int) -> bool:
        return any(process["pid"] == pid for process in await self.processes())

    async def end_process(self, pid: int) -> None:
        """Ends a process that a test started; one that is gone is no error."""
        if await self.alive(pid):
            await self.mcp_client.call_tool("proc_kill", {"pid": pid})
            await self.wait_for(lambda: self._gone(pid), 5.0)

    async def _gone(self, pid: int) -> bool:
        return not await self.alive(pid)

    async def start_program(self, command: str, window_class: str) -> tuple[int, int]:
        """Starts a program and waits for its top-level window.

        Returns the process id and the window handle. The process is ended
        after the test. Skips the test when no window appears: Wine
        without a display.
        """
        started = await self.call("proc_exec", command=command)
        pid = started["pid"]
        self.later(lambda: self.end_process(pid))

        async def window() -> int:
            found = await self.call("ui_find_window", class_name=window_class)
            for node in found["windows"]:
                if node["pid"] == pid:
                    return int(node["hwnd"])
            # A program that has ended shows no window later: -1 ends the wait.
            return 0 if await self.alive(pid) else -1

        hwnd = await self.wait_for(window, 15.0)
        if not hwnd or hwnd < 0:
            pytest.skip(
                f"{command} showed no window of the class {window_class} "
                "(Wine without a display)"
            )
        return pid, hwnd

    async def child(self, root: int, window_class: str) -> int:
        """The first window of a class below `root`, any level; 0 for none."""
        found = await self.call(
            "ui_find_window", class_name=window_class, root=root, max_depth=4
        )
        return int(found["windows"][0]["hwnd"]) if found["windows"] else 0


Scenario = Callable[[Guest], Awaitable[None]]

# The request timeout of the bridge in a tool test: room for a file read
# of 1 MiB over the network of a VM.
REQUEST_TIMEOUT_MS = 20000


class GuestRun(Protocol):
    def __call__(
        self,
        scenario: Scenario,
        *,
        request_timeout_ms: int = REQUEST_TIMEOUT_MS,
        host_dir: Path | None = None,
    ) -> None: ...


@pytest.fixture
def guest_run(
    guest_address: tuple[str, int], secret: bytes, answer_timeout: float
) -> GuestRun:
    """Runs a coroutine with a `Guest`: `guest_run(scenario)`.

    The bridge of the run has the write classes general, port, sector,
    procmem and physmem on; the classes of the daemon are those of its
    MCP9X.INI. `request_timeout_ms` is the request timeout of that
    bridge: a test of a COM call that outlasts its deadline gives a
    shorter one, because the tool returns `pending` only when that time
    has passed. `host_dir` is the directory of the bridge host that
    fs_upload and fs_download of that bridge work in; without it the
    bridge refuses both.
    """
    host, port = guest_address

    def run(
        scenario: Scenario,
        *,
        request_timeout_ms: int = REQUEST_TIMEOUT_MS,
        host_dir: Path | None = None,
    ) -> None:
        async def main() -> None:
            client = GuestClient(host, port, secret, connect_timeout=answer_timeout)
            config = Config(
                host=host,
                port=port,
                secret=secret,
                connect_timeout=answer_timeout,
                request_timeout_ms=request_timeout_ms,
                write_classes=proto.W_GENERAL
                | proto.W_PROCMEM
                | proto.W_PORT
                | proto.W_SECTOR
                | proto.W_PHYSMEM,
                host_dir=host_dir,
            )
            # This log writes no file and keeps the counters of this bridge.
            audit = AuditLog()
            try:
                session = await client.connect()
                system = await client.sysinfo()
                server = build_server(config, client=client, audit=audit)
                async with Client(server) as mcp_client:
                    guest = Guest(client, mcp_client, session, system)
                    try:
                        await scenario(guest)
                    finally:
                        await guest.clean_up()
            finally:
                await client.close()
                _count_audit(audit)

        try:
            asyncio.run(main())
        except BaseExceptionGroup as group:
            # An exception that leaves the block of the MCP client arrives
            # inside exception groups. Raise the one exception itself, so
            # that a skip stays a skip and a failure shows its own text.
            inner: BaseException = group
            while isinstance(inner, BaseExceptionGroup) and len(inner.exceptions) == 1:
                inner = inner.exceptions[0]
            if isinstance(inner, BaseExceptionGroup):
                raise
            raise inner from None

    return run


# ---- the COM test servers ------------------------------------------------

FIXTURES = Path(__file__).resolve().parents[2] / "build" / "fixtures"
# HANG16.EXE is for the test of a COM call during a stall. COMPROBE.EXE
# is a second client of the local server: its `sleepcall` keeps the
# server in a call.
COM_FILES = ("MODALSRV.EXE", "TESTSRV.DLL", "HANG16.EXE", "COMPROBE.EXE")
# What MODALSRV.EXE /regserver writes next to itself.
COM_WRITTEN = ("MODALSRV.TLB",)
COM_CHUNK = 0x4000


@dataclass(frozen=True)
class ComServers:
    """Where the registered COM test servers are on the guest."""

    directory: str
    codec: str

    def path(self, name: str) -> str:
        return f"{self.directory}\\{name}"


async def _copy_fixture(client: GuestClient, name: str, path: str, codec: str) -> None:
    """Writes a file of build/fixtures to `path` on the guest."""
    data = (FIXTURES / name).read_bytes()
    flags = proto.FS_WRITE_CREATE
    for offset in range(0, len(data), COM_CHUNK):
        part = data[offset : offset + COM_CHUNK]
        payload = fsmsg.pack_fs_write(path, offset, flags, part, codec)
        answer = await client.request(proto.FS_WRITE, payload)
        assert fsmsg.parse_fs_write(answer) == len(part), name
        flags = 0


async def _server_pids(client: GuestClient, codec: str) -> list[int]:
    answer = await client.request(proto.PROC_LIST)
    return [
        int(str(process["pid"]))
        for process in procmsg.parse_proc_list(answer, codec)
        if ("\\" + str(process["exe"]).upper()).endswith("\\MODALSRV.EXE")
    ]


async def _end_servers(client: GuestClient, codec: str) -> None:
    """Ends every MODALSRV.EXE: a failed test can leave one running."""
    for pid in await _server_pids(client, codec):
        with contextlib.suppress(GuestError):
            await client.request(proto.PROC_KILL, procmsg.pack_proc_kill(pid, 99))
    deadline = time.monotonic() + 10.0
    while await _server_pids(client, codec) and time.monotonic() < deadline:
        await asyncio.sleep(0.25)


async def _run_server(client: GuestClient, servers: ComServers, switch: str) -> int:
    """Runs MODALSRV.EXE with a switch and returns its exit code."""
    payload = procmsg.pack_proc_exec(
        proto.EXEC_WAIT,
        30000,
        0,
        f"{servers.path('MODALSRV.EXE')} {switch}",
        servers.directory,
        servers.codec,
    )
    answer = await client.request(proto.PROC_EXEC, payload, timeout_ms=40000)
    result = procmsg.parse_proc_exec(answer)
    assert result["exited"], f"MODALSRV.EXE {switch} still runs after 30 s"
    return int(str(result["exit_code"]))


@pytest.fixture(scope="session")
def com_servers(
    guest_address: tuple[str, int], secret: bytes, answer_timeout: float
) -> Iterator[ComServers]:
    """Registers MODALSRV.EXE and TESTSRV.DLL on the guest for the run.

    HANG16.EXE and COMPROBE.EXE are copied to the same directory. The
    fixture has a session of its own while it sets up and while it cleans
    up, and none in between: the tests open theirs. Three modules use
    it, and the servers stay registered from the first test that asks
    for them to the end of the run.
    """
    missing = [name for name in COM_FILES if not (FIXTURES / name).is_file()]
    if missing:
        pytest.skip(f"build/fixtures has no {', '.join(missing)} (make fixtures)")
    host, port = guest_address

    async def set_up(client: GuestClient) -> ComServers | None:
        session = await client.connect()
        if not session.caps & proto.CAP_COM:
            return None
        codec = session.ansi_codec
        system = await client.sysinfo()
        base = str(system["windows_dir"]) + "\\TEMP"
        try:
            await client.request(proto.FS_STAT, fsmsg.pack_path(base, codec))
        except GuestError:
            base = str(system["windows_dir"])[:2]
        servers = ComServers(base + "\\MCP9XCOM", codec)
        await _end_servers(client, codec)
        with contextlib.suppress(GuestError):
            await client.request(
                proto.FS_MKDIR, fsmsg.pack_path(servers.directory, codec)
            )
        for name in COM_FILES:
            await _copy_fixture(client, name, servers.path(name), codec)
        code = await _run_server(client, servers, "/regserver")
        assert code == 0, f"MODALSRV.EXE /regserver ended with exit code {code}"
        return servers

    async def clean_up(client: GuestClient, servers: ComServers) -> None:
        await client.connect()
        await _end_servers(client, servers.codec)
        with contextlib.suppress(GuestError, AssertionError):
            await _run_server(client, servers, "/unregserver")
        for name in COM_FILES + COM_WRITTEN:
            with contextlib.suppress(GuestError):
                await client.request(
                    proto.FS_DELETE, fsmsg.pack_path(servers.path(name), servers.codec)
                )
        with contextlib.suppress(GuestError):
            await client.request(
                proto.FS_RMDIR, fsmsg.pack_path(servers.directory, servers.codec)
            )

    async def with_client(step: Callable[[GuestClient], Awaitable[_T]]) -> _T:
        client = GuestClient(host, port, secret, connect_timeout=answer_timeout)
        try:
            return await step(client)
        finally:
            await client.close()

    servers = asyncio.run(with_client(set_up))
    if servers is None:
        pytest.skip("the daemon has no COM commands (no CAP_COM in the hello)")
    try:
        yield servers
    finally:
        asyncio.run(with_client(lambda client: clean_up(client, servers)))


# ---- the directory of the scenarios ----------------------------------------

# The scenarios of phase 2 (test_scenarios.py) work in this directory of
# a Windows 9x guest and start HANG32.EXE from it. A test VM has both
# from the guest kit (docs/TESTING.md).
SCENARIO_DIR = "C:\\MCP9X"
SCENARIO_FILES = ("HANG32.EXE",)


@pytest.fixture(scope="session")
def scenario_kit(
    guest_address: tuple[str, int], secret: bytes, answer_timeout: float
) -> Iterator[str]:
    """SCENARIO_DIR of a Windows 9x guest, with HANG32.EXE in it.

    On a guest that lacks the directory or the program, the fixture
    makes the directory and copies the program from build/fixtures, and
    at the end of the run it removes what it made. It has a session of
    its own for both. With a daemon that is not on Windows 9x it does
    nothing: the scenarios of phase 2 are skipped there.
    """
    host, port = guest_address

    async def set_up(client: GuestClient) -> list[tuple[int, str]] | None:
        """The commands that undo what was made; None when a file to copy is missing."""
        session = await client.connect()
        undo: list[tuple[int, str]] = []
        if not session.caps & proto.CAP_WIN9X:
            return undo
        codec = session.ansi_codec
        try:
            await client.request(proto.FS_STAT, fsmsg.pack_path(SCENARIO_DIR, codec))
        except GuestError:
            await client.request(proto.FS_MKDIR, fsmsg.pack_path(SCENARIO_DIR, codec))
            undo.append((proto.FS_RMDIR, SCENARIO_DIR))
        for name in SCENARIO_FILES:
            path = f"{SCENARIO_DIR}\\{name}"
            try:
                await client.request(proto.FS_STAT, fsmsg.pack_path(path, codec))
            except GuestError:
                if not (FIXTURES / name).is_file():
                    await clean_up(client, undo)
                    return None
                await _copy_fixture(client, name, path, codec)
                undo.append((proto.FS_DELETE, path))
        return undo

    async def clean_up(client: GuestClient, undo: list[tuple[int, str]]) -> None:
        session = await client.connect()
        for cmd, path in reversed(undo):
            with contextlib.suppress(GuestError):
                await client.request(cmd, fsmsg.pack_path(path, session.ansi_codec))

    async def with_client(step: Callable[[GuestClient], Awaitable[_T]]) -> _T:
        client = GuestClient(host, port, secret, connect_timeout=answer_timeout)
        try:
            return await step(client)
        finally:
            await client.close()

    undo = asyncio.run(with_client(set_up))
    if undo is None:
        pytest.skip(
            f"the guest has no {SCENARIO_DIR}\\{SCENARIO_FILES[0]} and build/fixtures "
            "has none to copy (make fixtures)"
        )
    try:
        yield SCENARIO_DIR
    finally:
        if undo:
            asyncio.run(with_client(lambda client: clean_up(client, undo)))
