"""A fake MCP9X daemon for the tests of the bridge.

FakeGuest is an asyncio TCP server that follows the session rules of
docs/PROTOCOL.md and implements SYS_HELLO, SYS_AUTH, SYS_PING,
SYS_HEALTH, SYS_SYSINFO, SYS_CANCEL, SYS_SUBSCRIBE, SYS_RESET and the
debug commands. The tool commands are answered by three models: fakewin.py
(FS, REG, PROC, UI), fakehw.py (HW) and fakecom.py (COM). Attributes switch
misbehaviours on (see the class).

DBG_EXIT, DBG_CRASH and DBG_HANG_NET end the "worker": the fake resets its
connections, does not listen for `restart_delay` seconds and then serves
again on the same port with `restarts` and `last_exit` updated, as the
supervisor of the daemon does. After DBG_HANG_NET it first answers nothing
for `hang_seconds`.

Like the daemon it closes a connection with a TCP reset, holds at most
four connections and accepts 64 payload bytes per frame until SYS_AUTH has
succeeded. Its model of the workers is simpler than the daemon: echo jobs
run side by side, and a worker counts as busy only while a job that timed
out or was cancelled would still run on it.

It builds and parses frames with its own code, from the constants of
proto.py only, so that it also checks the codec of the bridge.

Run as a program it serves until it gets SIGINT or SIGTERM:

    python fakeguest.py --port 29800 --secret test-secret
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import hashlib
import hmac
import math
import os
import signal
import socket
import struct
import time
from dataclasses import dataclass, field
from typing import Self

from fakecom import FakeCom
from fakehw import FakeHardware, HwRefused
from fakewin import FakeWindows, Refused
from mcp9x_bridge import proto

_HELLO_REQUEST = struct.Struct("<BBHI16s")
_HELLO_RESPONSE = struct.Struct("<BBBBHHHHIIIII16s")
_U32 = struct.Struct("<I")
# l_onoff = 1, l_linger = 0: close() sends a reset.
_LINGER_RESET = struct.pack("ii", 1, 0)
_RESET_REQUEST = struct.Struct("<IB")
# Frame cap until SYS_AUTH has succeeded (session rule 6).
PREAUTH_CAP = 64
# Exit codes of a worker that the supervisor ended for a stuck net thread
# and of one that ended with an unhandled exception (src/daemon/mcp9x.h).
EXIT_HUNG = 80
EXIT_FAULT = 81
# A pulse stamp older than this many seconds is a ui stall.
_STALL_AGE = 1.0
_PATTERN = bytes(range(251))

DEFAULT_CAPS = (
    proto.CAP_DEBUG
    | proto.CAP_WIN9X
    | proto.CAP_UI
    | proto.CAP_REG
    | proto.CAP_PROC
    | proto.CAP_FS
    | proto.CAP_COM
    | proto.CAP_HW_PORT
    | proto.CAP_HW_VOLUME
)


def _str_field(text: str, codec: str) -> bytes:
    data = text.encode(codec)
    return struct.pack("<H", len(data)) + data


@dataclass(eq=False)
class _Conn:
    """State of one accepted connection."""

    reader: asyncio.StreamReader
    writer: asyncio.StreamWriter
    cap: int = PREAUTH_CAP
    negotiated: int = 0
    hello_done: bool = False
    authed: bool = False
    closing: bool = False
    client_nonce: bytes = b""
    server_nonce: bytes = b""
    mask: int = 0
    frames_sent: int = 0
    closed: bool = False
    jobs: dict[int, _Job] = field(default_factory=dict)
    held: list[list[bytes]] = field(default_factory=list)
    senders: set[asyncio.Task[None]] = field(default_factory=set)


@dataclass(frozen=True)
class _Request:
    cmd_id: int
    req_id: int
    timeout_ms: int
    payload: bytes


@dataclass(eq=False)
class _Job:
    """An echo request that a worker holds."""

    req: _Request
    worker: str
    # When the worker returns from the job, on the clock of time.monotonic().
    ends_at: float
    task: asyncio.Task[None] | None = None


class FakeGuest:
    """A daemon stand-in. Use as `async with FakeGuest() as guest:`.

    Misbehaviours, each an attribute that a test may change at any time:

    * silent            - accept connections and read, never answer
    * close_on_accept   - close every connection right after the accept
    * drop_after_frames - close the connection in place of sending the
                          frame after this many; applies once, then clears
    * delay             - seconds to wait before each response is sent
    * split_at          - send every response whose payload is longer than
                          this many bytes as a multi-frame response with
                          frames of at most this many payload bytes
    * reorder           - hold responses until this many wait, then send
                          them in reverse order
    * interleave        - with `reorder`: send the frames of the held
                          responses in turns, one frame of each
    * bad_server_proof  - answer SYS_AUTH with a proof that does not verify
    * ignore_deadlines  - an echo job answers late, without E_TIMEOUT
    * frame_gap         - seconds to wait between the frames of a
                          multi-frame response
    * stop_after_frames - with `frame_gap`: send only this many frames of
                          a multi-frame response, then no more of it
    * fin_close         - close connections normally, not with a reset
    * half_close        - end a connection by closing only the sending
                          side, then wait until the client closes; such a
                          connection counts in `half_open` meanwhile

    Settings: `close_grace` is the time from a last response (a failed
    SYS_HELLO or SYS_AUTH) to the reset, `max_connections` the number of
    connections held at once, `hang_seconds` the time until a worker that
    DBG_HANG_NET stopped is ended, `restart_delay` the time from the end of
    a worker until the next one listens.
    """

    def __init__(
        self,
        secret: bytes = b"test-secret",
        host: str = "127.0.0.1",
        port: int = 0,
        *,
        max_payload: int = proto.MAX_PAYLOAD,
        max_response: int = proto.MAX_RESPONSE,
        caps: int = DEFAULT_CAPS,
        write_classes: int = proto.W_GENERAL,
        ansi_cp: int = 1250,
        oem_cp: int = 852,
        os_version: tuple[int, int, int] = (4, 10, 2222),
        computer: str = "\u017b\u00d3\u0141W-98",
        auth_deadline: float = 10.0,
    ) -> None:
        self.secret = secret
        self.host = host
        self.port = port
        self.max_payload = max_payload
        self.max_response = max_response
        self.caps = caps
        self.write_classes = write_classes
        self.ansi_cp = ansi_cp
        self.oem_cp = oem_cp
        self.os_version = os_version
        self.computer = computer
        self.auth_deadline = auth_deadline

        self.silent = False
        self.close_on_accept = False
        self.drop_after_frames: int | None = None
        self.delay = 0.0
        self.split_at: int | None = None
        self.reorder = 0
        self.interleave = False
        self.bad_server_proof = False
        self.ignore_deadlines = False
        self.frame_gap = 0.0
        self.stop_after_frames = 0
        self.fin_close = False
        self.half_close = False
        self.close_grace = 0.5
        self.max_connections = 4
        self.hang_seconds = 5.0
        self.restart_delay = 1.0

        # Counters and records that tests read.
        self.connections = 0
        self.sessions = 0
        self.requests: list[tuple[int, int]] = []
        # (mode, force) of every SYS_RESET.
        self.resets: list[tuple[int, int]] = []
        # True: an accepted SYS_RESET with the mode restart ends the worker,
        # and the next one starts with an uptime of zero.
        self.reset_restarts = False
        # True: ExitWindowsEx does not return (a program asks about unsaved
        # data), so the next SYS_RESET is answered with E_BUSY.
        self.reset_holds = False
        self._reset_running = False
        # True: the driver does not reset the machine after an accepted
        # SYS_RESET with the mode hard (it still writes the data of a
        # volume), so the next one is answered with E_BUSY.
        self.hard_holds = False
        self._hard_running = False
        # Added to the uptime of SYS_HEALTH until the worker restarts.
        self.uptime_offset_ms = 0
        # Speed of the clock of the guest against the clock of the host: the
        # uptime and the tick count of SYS_HEALTH advance at this rate, and
        # the deadline of a request is counted with it, as the daemon counts
        # it with GetTickCount. An emulated guest can run slower than the
        # host. At 0 the clock does not advance: the tick count stays the
        # same and no deadline of a request passes.
        self.clock_rate = 1.0
        # The tick count of SYS_HEALTH is the time since Windows started.
        # Windows of the model had run for `tick_base_ms`, an hour, when the
        # fake was made. A restart of Windows (an accepted SYS_RESET with
        # `reset_restarts`) starts the count at zero and brings a new
        # supervisor, whose counters start at zero; a restart of the worker
        # alone does neither.
        self.tick_base_ms = 3600000
        self._booted = time.monotonic()
        self._windows_restarts = False
        # Counters of the supervisor, as SYS_HEALTH reports them.
        self.restarts = 0
        self.last_exit = 0

        self._ui_stalled_since: float | None = None
        self._started = time.monotonic()
        self._server: asyncio.Server | None = None
        self._conns: set[_Conn] = set()
        self._session: _Conn | None = None
        self._busy_until: dict[str, float] = {}
        self._pulse_timers: list[asyncio.TimerHandle] = []
        self._half_open: set[_Conn] = set()
        self._hung = False
        self._restart_task: asyncio.Task[None] | None = None
        # Files, registry, processes and windows of the guest.
        self.win = FakeWindows(self)
        self.hw = FakeHardware(self)
        # COM classes and objects, and the com worker.
        self.com = FakeCom(self, self._respond)

    # -- life cycle ----------------------------------------------------

    async def start(self) -> None:
        """Starts to listen. With port 0 the system picks the port."""
        self._server = await asyncio.start_server(self._serve, self.host, self.port)
        self.port = self._server.sockets[0].getsockname()[1]

    async def stop(self) -> None:
        """Stops to listen and closes every connection."""
        task, self._restart_task = self._restart_task, None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        server = self._server
        self._server = None
        if server is not None:
            server.close()
        for timer in self._pulse_timers:
            timer.cancel()
        self._pulse_timers = []
        for conn in list(self._conns):
            self._close(conn)
        await self.com.close()
        for conn in list(self._half_open):
            conn.writer.transport.abort()
        if server is not None:
            await server.wait_closed()

    async def __aenter__(self) -> Self:
        await self.start()
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.stop()

    # -- controls for tests --------------------------------------------

    @property
    def ui_stalled(self) -> bool:
        return self._ui_stalled_since is not None

    @property
    def open_connections(self) -> int:
        """Connections that the fake holds, the session included."""
        return len(self._conns)

    @property
    def half_open(self) -> int:
        """Connections ended with `half_close` that the client still holds."""
        return len(self._half_open)

    @property
    def listening(self) -> bool:
        """True while the fake accepts connections."""
        return self._server is not None

    @property
    def session_open(self) -> bool:
        """True while an authenticated connection is open."""
        return self._session is not None and not self._session.closed

    def set_ui_stalled(self, stalled: bool) -> None:
        """Starts or ends the ui stall; a subscribed session gets EVT_UI_STALL.

        A stall that starts is just over one second old, the age at which
        the daemon reports it.
        """
        self._ui_stalled_since = (
            time.monotonic() - _STALL_AGE - 0.001 if stalled else None
        )
        payload = struct.pack("<II", int(stalled), self._stall_ms())
        self.send_event(proto.EVT_UI_STALL, payload, proto.EVMASK_UI_STALL)

    def send_raw(self, data: bytes) -> None:
        """Writes bytes to the connection of the session as they are."""
        if self._session is not None and not self._session.closed:
            self._session.writer.write(data)

    def send_event(self, cmd_id: int, payload: bytes, mask: int) -> bool:
        """Sends an event to the session when it subscribed to `mask`."""
        conn = self._session
        if conn is None or conn.closed or not conn.mask & mask:
            return False
        frame = self._frame(proto.KIND_EVENT, cmd_id, self._flags(), 0, 0, payload)
        self._write(conn, [frame])
        return True

    def drop_session(self) -> None:
        """Closes the connection of the session, as a crash of the worker does."""
        if self._session is not None:
            self._close(self._session)

    def flush_held(self) -> None:
        """Sends the responses that `reorder` holds back, in reverse order."""
        for conn in list(self._conns):
            self._release(conn)

    # -- frames --------------------------------------------------------

    @staticmethod
    def _frame(
        kind: int, cmd_id: int, flags: int, status: int, req_id: int, payload: bytes
    ) -> bytes:
        header = proto.HEADER.pack(
            proto.MAGIC,
            proto.PROTO_VERSION,
            kind,
            cmd_id,
            flags,
            status,
            req_id,
            0,
            len(payload),
        )
        return header + payload

    def _flags(self) -> int:
        return proto.FLAG_UI_STALLED if self.ui_stalled else 0

    def _stall_ms(self) -> int:
        if self._ui_stalled_since is None:
            return 0
        return int((time.monotonic() - self._ui_stalled_since) * 1000)

    def _response_frames(
        self, conn: _Conn, req: _Request, status: int, payload: bytes
    ) -> list[bytes]:
        if len(payload) > self.max_response:
            status, payload = proto.E_TOO_LARGE, b""
        flags = self._flags()
        limit = conn.cap
        if self.split_at is not None and conn.authed:
            limit = min(limit, self.split_at)
        if len(payload) <= limit:
            return [
                self._frame(
                    proto.KIND_RESPONSE, req.cmd_id, flags, status, req.req_id, payload
                )
            ]
        # Multi-frame: the first payload begins with the u32 total length.
        data = _U32.pack(len(payload)) + payload
        chunks = [data[pos : pos + limit] for pos in range(0, len(data), limit)]
        return [
            self._frame(
                proto.KIND_RESPONSE,
                req.cmd_id,
                flags | (proto.FLAG_MORE if index < len(chunks) - 1 else 0),
                status,
                req.req_id,
                chunk,
            )
            for index, chunk in enumerate(chunks)
        ]

    def _write(self, conn: _Conn, frames: list[bytes]) -> None:
        for frame in frames:
            if conn.closed:
                return
            limit = self.drop_after_frames
            if limit is not None and conn.frames_sent >= limit:
                self.drop_after_frames = None
                self._close(conn)
                return
            conn.writer.write(frame)
            conn.frames_sent += 1

    def _release(self, conn: _Conn) -> None:
        held, conn.held = conn.held, []
        held.reverse()
        if not self.interleave:
            for frames in held:
                self._write(conn, frames)
            return
        for turn in range(max((len(frames) for frames in held), default=0)):
            self._write(conn, [frames[turn] for frames in held if turn < len(frames)])

    def _respond(
        self, conn: _Conn, req: _Request, payload: bytes = b"", status: int = proto.OK
    ) -> None:
        """Sends a response, through the misbehaviours that are switched on."""
        frames = self._response_frames(conn, req, status, payload)
        if not conn.authed:
            self._write(conn, frames)
            return
        if self.delay > 0 or (self.frame_gap > 0 and len(frames) > 1):
            task = asyncio.create_task(self._send_later(conn, frames, self.delay))
            conn.senders.add(task)
            task.add_done_callback(conn.senders.discard)
            return
        self._queue(conn, frames)

    def _queue(self, conn: _Conn, frames: list[bytes]) -> None:
        if self.reorder > 0:
            conn.held.append(frames)
            if len(conn.held) >= self.reorder:
                self._release(conn)
            return
        self._write(conn, frames)

    async def _send_later(self, conn: _Conn, frames: list[bytes], delay: float) -> None:
        await asyncio.sleep(delay)
        if self.frame_gap <= 0 or len(frames) == 1:
            self._queue(conn, frames)
            return
        for index, frame in enumerate(frames):
            if index >= self.stop_after_frames > 0:
                return
            if index:
                await asyncio.sleep(self.frame_gap)
            self._write(conn, [frame])

    def _close(self, conn: _Conn) -> None:
        if conn.closed:
            return
        conn.closed = True
        # The daemon releases the volume locks of a session that ends, and
        # its COM objects.
        self.hw.release(id(conn))
        self.com.session_ended(conn)
        for job in conn.jobs.values():
            # The daemon abandons the requests of a connection that ends;
            # a worker goes on with the one it runs.
            self._abandon(job)
        for task in conn.senders:
            task.cancel()
        conn.jobs.clear()
        if self.half_close:
            # Only the FIN goes out; _serve holds the socket until the
            # client has closed its side.
            self._half_open.add(conn)
            with contextlib.suppress(OSError):
                conn.writer.write_eof()
        elif self.fin_close:
            conn.writer.close()
        else:
            # Session rule 8: SO_LINGER with a zero timeout makes the close
            # send a reset; abort() closes without waiting for unsent data.
            transport = conn.writer.transport
            sock = transport.get_extra_info("socket")
            if sock is not None:
                with contextlib.suppress(OSError):
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, _LINGER_RESET)
            transport.abort()
        self._conns.discard(conn)

    # -- connection ----------------------------------------------------

    async def _serve(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        conn = _Conn(reader=reader, writer=writer)
        self._conns.add(conn)
        self.connections += 1
        # Session rule 7: a connection above the limit is closed at once.
        if self.close_on_accept or len(self._conns) > self.max_connections:
            await self._end(conn)
            return
        loop = asyncio.get_running_loop()
        # Session rule 4: no SYS_AUTH within the deadline closes the connection.
        timer = loop.call_later(self.auth_deadline, self._auth_expired, conn)
        try:
            while not conn.closed:
                if conn.closing:
                    # A last response was sent. Nothing more is accepted;
                    # the close of the client ends the wait for the reset.
                    if not await reader.read(256):
                        break
                    continue
                header = await reader.readexactly(proto.HEADER_SIZE)
                if conn.closed:
                    break
                if self.silent or self._hung:
                    continue
                req = await self._read_request(conn, header)
                if req is None:
                    break
                self.requests.append((req.cmd_id, req.req_id))
                self._handle(conn, req)
                await writer.drain()
        except (asyncio.IncompleteReadError, OSError):
            pass
        finally:
            timer.cancel()
            await self._end(conn)

    async def _end(self, conn: _Conn) -> None:
        """Closes a connection; with `half_close` waits for the close of the client."""
        self._close(conn)
        if conn in self._half_open:
            with contextlib.suppress(OSError):
                while await conn.reader.read(4096):
                    pass
            self._half_open.discard(conn)
            conn.writer.transport.abort()

    def _auth_expired(self, conn: _Conn) -> None:
        if not conn.authed:
            self._close(conn)

    def _close_after_response(self, conn: _Conn) -> None:
        """Session rule 8: the reset follows a last response after a pause."""
        conn.closing = True
        asyncio.get_running_loop().call_later(self.close_grace, self._close, conn)

    async def _read_request(self, conn: _Conn, header: bytes) -> _Request | None:
        """Checks a header by session rule 6 and reads the payload.

        Returns None when the frame is bad; the caller closes the
        connection without an answer.
        """
        (
            magic,
            version,
            kind,
            cmd_id,
            _flags,
            _status,
            req_id,
            timeout_ms,
            payload_len,
        ) = proto.HEADER.unpack(header)
        if (
            magic != proto.MAGIC
            or version != proto.PROTO_VERSION
            or kind != proto.KIND_REQUEST
            or req_id == 0
            or payload_len > conn.cap
        ):
            return None
        payload = await conn.reader.readexactly(payload_len)
        return _Request(cmd_id, req_id, timeout_ms, payload)

    # -- commands ------------------------------------------------------

    def _handle(self, conn: _Conn, req: _Request) -> None:
        if not conn.hello_done:
            if req.cmd_id != proto.SYS_HELLO:
                self._close(conn)
                return
            self._hello(conn, req)
            return
        if not conn.authed:
            # Session rule 3: every command but SYS_AUTH is answered E_AUTH.
            if req.cmd_id == proto.SYS_AUTH:
                self._auth(conn, req)
            else:
                self._respond(conn, req, status=proto.E_AUTH)
            return
        if req.cmd_id in (proto.SYS_HELLO, proto.SYS_AUTH):
            # The protocol names no answer; this is the one of the daemon.
            self._respond(conn, req, status=proto.E_BAD_ARGS)
            return
        handler = {
            proto.SYS_PING: self._ping,
            proto.SYS_HEALTH: self._health,
            proto.SYS_SYSINFO: self._sysinfo,
            proto.SYS_CANCEL: self._cancel,
            proto.SYS_SUBSCRIBE: self._subscribe,
            proto.SYS_RESET: self._reset,
        }.get(req.cmd_id)
        if handler is None and self.caps & proto.CAP_DEBUG:
            handler = {
                proto.DBG_UI_ECHO: self._echo,
                proto.DBG_IO_ECHO: self._echo,
                proto.DBG_PULSE_HOLD: self._pulse_hold,
                proto.DBG_BIG: self._big,
                proto.DBG_EXIT: self._exit,
                proto.DBG_CRASH: self._crash,
                proto.DBG_HANG_NET: self._hang,
                proto.DBG_NET_DOWN: self._net_down,
            }.get(req.cmd_id)
        if handler is None:
            if not self._tool_command(conn, req):
                self._respond(conn, req, status=proto.E_UNSUPPORTED)
            return
        handler(conn, req)

    def _tool_command(self, conn: _Conn, req: _Request) -> bool:
        """Answers an FS, REG, PROC or UI command from the model.

        Returns False when the model has no such command.
        """
        if proto.COM_CREATE <= req.cmd_id <= proto.COM_RESULT:
            # The model answers at once, or later from its worker.
            self.com.handle(conn, req)
            return True
        # The HW commands are answered also during a ui stall.
        try:
            answer = self.hw.handle(id(conn), req.cmd_id, req.payload)
        except HwRefused as refused:
            self._respond(conn, req, refused.payload, refused.status)
            return True
        if answer is not None:
            self._respond(conn, req, answer)
            return True
        on_ui = proto.UI_WINDOW_TREE <= req.cmd_id <= proto.UI_TYPE_TEXT
        # FS_DRIVES asks the ui thread too: a drive without a medium would
        # show a dialog of Windows otherwise.
        if self.ui_stalled and (
            on_ui or req.cmd_id in (proto.PROC_KILL, proto.PROC_EXEC, proto.FS_DRIVES)
        ):
            self._respond(conn, req, status=proto.E_UI_STALLED)
            return True
        try:
            payload = self.win.handle(req.cmd_id, req.payload, req.timeout_ms)
        except Refused as refused:
            self._respond(conn, req, refused.payload, refused.status)
            return True
        if payload is None:
            return False
        self._respond(conn, req, payload)
        return True

    def _hello(self, conn: _Conn, req: _Request) -> None:
        status = proto.OK
        if len(req.payload) != _HELLO_REQUEST.size:
            status = proto.E_BAD_ARGS
        else:
            ver_min, ver_max, _reserved, max_payload, nonce = _HELLO_REQUEST.unpack(
                req.payload
            )
            if ver_min > ver_max or max_payload < proto.MIN_PAYLOAD:
                status = proto.E_BAD_ARGS
            elif not ver_min <= proto.PROTO_VERSION <= ver_max:
                status = proto.E_UNSUPPORTED
        if status != proto.OK:
            self._respond(conn, req, status=status)
            self._close_after_response(conn)
            return
        # The cap of the frames stays at PREAUTH_CAP until SYS_AUTH succeeds.
        conn.negotiated = min(max_payload, self.max_payload)
        conn.client_nonce = nonce
        conn.server_nonce = os.urandom(proto.NONCE_SIZE)
        conn.hello_done = True
        major, minor, build = self.os_version
        payload = _HELLO_RESPONSE.pack(
            proto.PROTO_VERSION,
            1,
            major,
            minor,
            build,
            self.ansi_cp,
            self.oem_cp,
            proto.DAEMON_VERSION,
            conn.negotiated,
            self.max_response,
            self.caps,
            self.write_classes,
            0,
            conn.server_nonce,
        )
        self._respond(conn, req, payload)

    def _auth(self, conn: _Conn, req: _Request) -> None:
        expected = hmac.new(
            self.secret,
            b"MCP9X-C1" + conn.client_nonce + conn.server_nonce,
            hashlib.sha256,
        ).digest()
        if not hmac.compare_digest(expected, req.payload):
            self._respond(conn, req, status=proto.E_AUTH)
            self._close_after_response(conn)
            return
        proof = hmac.new(
            self.secret,
            b"MCP9X-S1" + conn.server_nonce + conn.client_nonce,
            hashlib.sha256,
        ).digest()
        if self.bad_server_proof:
            proof = bytes(byte ^ 0xFF for byte in proof)
        # Session rule 5: the new session replaces the open one.
        old = self._session
        if old is not None and old is not conn:
            self._close(old)
        self._session = conn
        self.sessions += 1
        # The response goes out before `authed` is set, so that the
        # misbehaviours for later responses do not apply to it.
        self._respond(conn, req, proof)
        conn.authed = True
        conn.cap = conn.negotiated

    def _ping(self, conn: _Conn, req: _Request) -> None:
        self._respond(conn, req, req.payload)

    def _busy(self, worker: str) -> bool:
        """True while a job that timed out or was cancelled runs on the worker."""
        return time.monotonic() < self._busy_until.get(worker, 0.0)

    def _abandon(self, job: _Job) -> None:
        """Ends the wait for a job; its worker is busy until the job returns."""
        if job.task is not None and job.task is not asyncio.current_task():
            job.task.cancel()
        self._busy_until[job.worker] = max(
            self._busy_until.get(job.worker, 0.0), job.ends_at
        )

    def guest_s(self, ms: float) -> float:
        """The seconds of the host that `ms` milliseconds of the guest take."""
        if self.clock_rate == 0:
            return math.inf
        return ms / 1000 / self.clock_rate

    def set_tick(self, tick: int) -> None:
        """Makes `tick` the tick count that SYS_HEALTH reports now."""
        run_ms = int((time.monotonic() - self._booted) * self.clock_rate * 1000)
        self.tick_base_ms = tick - run_ms

    def _health(self, conn: _Conn, req: _Request) -> None:
        now = time.monotonic()
        busy = [self._busy("ui"), self._busy("io")]
        flags = (
            (proto.HEALTH_UI_STALLED if self.ui_stalled else 0)
            | (proto.HEALTH_UI_BUSY if busy[0] else 0)
            | (proto.HEALTH_IO_BUSY if busy[1] else 0)
            | (proto.HEALTH_COM_BUSY if self.com.busy else 0)
            | (proto.HEALTH_COM_RESULT if self.com.late_unread else 0)
        )
        rate = self.clock_rate * 1000
        tick = self.tick_base_ms + int((now - self._booted) * rate)
        # As in the daemon, the uptime is the tick count less the tick at
        # which the worker started: `tick - uptime_ms` is the same in every
        # answer of one worker. The start counts one tick early, so that
        # the uptime is never zero.
        started_tick = (
            self.tick_base_ms + int((self._started - self._booted) * rate) - 1
        )
        payload = struct.pack(
            "<9I",
            tick - started_tick + self.uptime_offset_ms,
            self._stall_ms(),
            len(conn.jobs) + self.com.waiting(conn),
            sum(busy) + self.com.refuses,
            self.restarts,
            flags,
            self.sessions,
            tick & 0xFFFFFFFF,
            self.last_exit,
        )
        self._respond(conn, req, payload)

    def _sysinfo(self, conn: _Conn, req: _Request) -> None:
        major, minor, build = self.os_version
        codec = f"cp{self.ansi_cp}"
        payload = struct.pack(
            "<10I",
            1,
            major,
            minor,
            build,
            self.ansi_cp,
            self.oem_cp,
            586,
            1,
            65024,
            4096,
        )
        payload += _str_field(" A", codec)
        payload += _str_field(self.computer, codec)
        payload += _str_field("C:\\WINDOWS", codec)
        payload += _str_field("C:\\WINDOWS\\SYSTEM", codec)
        payload += _str_field("C:\\MCP9X\\MCP9X.EXE", codec)
        self._respond(conn, req, payload)

    def _cancel(self, conn: _Conn, req: _Request) -> None:
        if len(req.payload) != _U32.size:
            self._respond(conn, req, status=proto.E_BAD_ARGS)
            return
        (target,) = _U32.unpack(req.payload)
        job = conn.jobs.pop(target, None)
        if job is not None:
            self._abandon(job)
            self._respond(conn, job.req, status=proto.E_CANCELLED)
        found = job is not None or self.com.cancel(conn, target)
        self._respond(conn, req, _U32.pack(1 if found else 0))

    def _subscribe(self, conn: _Conn, req: _Request) -> None:
        if len(req.payload) != _U32.size:
            self._respond(conn, req, status=proto.E_BAD_ARGS)
            return
        (mask,) = _U32.unpack(req.payload)
        conn.mask = mask & proto.EVMASK_UI_STALL
        self._respond(conn, req, _U32.pack(conn.mask))

    def _reset(self, conn: _Conn, req: _Request) -> None:
        # u32 mode (0 = restart, 1 = shut down, 2 = log off, 3 = reset by
        # the driver), u8 force.
        if len(req.payload) != _RESET_REQUEST.size:
            self._respond(conn, req, status=proto.E_BAD_ARGS)
            return
        mode, force = _RESET_REQUEST.unpack(req.payload)
        if mode == proto.RESET_HARD:
            self._hard_reset(conn, req, force)
            return
        if mode > 2:
            self._respond(conn, req, status=proto.E_BAD_ARGS)
            return
        if self.ui_stalled:
            self._respond(conn, req, status=proto.E_UI_STALLED)
            return
        if self._reset_running:
            self._respond(conn, req, status=proto.E_BUSY)
            return
        self.resets.append((mode, force))
        self._respond(conn, req)
        if self.reset_holds:
            self._reset_running = True
        elif self.reset_restarts and mode == 0:
            self._windows_restarts = True
            self._end_worker(0, 0.0)

    def _hard_reset(self, conn: _Conn, req: _Request, force: int) -> None:
        # The net thread of the daemon accepts the mode hard: a ui stall and
        # a reset of another mode that has not returned do not refuse it.
        if not self.caps & proto.CAP_HARD_RESET:
            self._respond(conn, req, status=proto.E_UNSUPPORTED)
            return
        if self._hard_running:
            self._respond(conn, req, status=proto.E_BUSY)
            return
        self.resets.append((proto.RESET_HARD, force))
        self._respond(conn, req)
        if self.hard_holds:
            self._hard_running = True
        elif self.reset_restarts:
            self._windows_restarts = True
            self._end_worker(0, 0.0)

    # -- the end of the worker and its restart ---------------------------

    def _exit(self, conn: _Conn, req: _Request) -> None:
        """DBG_EXIT: an empty response, then the worker ends with the code."""
        if len(req.payload) != _U32.size:
            self._respond(conn, req, status=proto.E_BAD_ARGS)
            return
        self._respond(conn, req)
        self._end_worker(_U32.unpack(req.payload)[0], 0.0)

    def _crash(self, conn: _Conn, req: _Request) -> None:
        """DBG_CRASH: no response; the worker ends with the code of a fault."""
        self._end_worker(EXIT_FAULT, 0.0)

    def _hang(self, conn: _Conn, req: _Request) -> None:
        """DBG_HANG_NET: no response and no answer to anything, then the end."""
        self._end_worker(EXIT_HUNG, self.hang_seconds)

    def _net_down(self, conn: _Conn, req: _Request) -> None:
        """DBG_NET_DOWN: an empty response, then every connection is closed.

        The worker stays and goes on listening: the counters of SYS_HEALTH
        are not reset.
        """
        if req.payload:
            self._respond(conn, req, status=proto.E_BAD_ARGS)
            return
        self._respond(conn, req)
        # Time for the response to reach the client.
        asyncio.get_running_loop().call_later(0.05, self._close_all)

    def _close_all(self) -> None:
        for conn in list(self._conns):
            self._close(conn)

    def end_worker(self, exit_code: int = EXIT_FAULT) -> None:
        """Ends the worker as a fault of its own would; Windows goes on.

        The supervisor starts the next worker after `restart_delay`.
        """
        self._end_worker(exit_code, 0.0)

    def _end_worker(self, exit_code: int, hang: float) -> None:
        if self._restart_task is None:
            self._restart_task = asyncio.create_task(self._restart(exit_code, hang))

    async def _restart(self, exit_code: int, hang: float) -> None:
        """Ends the worker and starts the next one, as the supervisor does."""
        if hang > 0:
            # The net thread is stuck: connections are accepted by the
            # system, nothing is read or answered.
            self._hung = True
            await asyncio.sleep(hang)
        else:
            # Time for the response of DBG_EXIT to reach the client.
            await asyncio.sleep(0.05)
        server, self._server = self._server, None
        if server is not None:
            server.close()
        for conn in list(self._conns):
            self._close(conn)
        if server is not None:
            await server.wait_closed()
        await asyncio.sleep(self.restart_delay)
        for timer in self._pulse_timers:
            timer.cancel()
        self._pulse_timers = []
        self._hung = False
        self._ui_stalled_since = None
        self._busy_until.clear()
        self.com.restart()
        self._session = None
        self.sessions = 0
        self.restarts += 1
        self.last_exit = exit_code
        self._started = time.monotonic()
        self.uptime_offset_ms = 0
        self._reset_running = False
        self._hard_running = False
        if self._windows_restarts:
            self._windows_restarts = False
            self.tick_base_ms = 0
            self._booted = self._started
            self.restarts = 0
            self.last_exit = 0
        await self.start()
        self._restart_task = None

    def _pulse_hold(self, conn: _Conn, req: _Request) -> None:
        """DBG_PULSE_HOLD: a ui stall from one second from now until the hold ends."""
        if len(req.payload) != _U32.size:
            self._respond(conn, req, status=proto.E_BAD_ARGS)
            return
        hold = _U32.unpack(req.payload)[0] / 1000
        self._respond(conn, req)
        for timer in self._pulse_timers:
            timer.cancel()
        self._pulse_timers = []
        if hold > _STALL_AGE:
            loop = asyncio.get_running_loop()
            self._pulse_timers = [
                loop.call_later(_STALL_AGE, self.set_ui_stalled, True),
                loop.call_later(hold, self.set_ui_stalled, False),
            ]

    def _big(self, conn: _Conn, req: _Request) -> None:
        """DBG_BIG: a response of the asked length, byte i being i mod 251."""
        if len(req.payload) != _U32.size:
            self._respond(conn, req, status=proto.E_BAD_ARGS)
            return
        (size,) = _U32.unpack(req.payload)
        # One byte above the ceiling is allowed; it gives E_TOO_LARGE.
        if size > self.max_response + 1:
            self._respond(conn, req, status=proto.E_BAD_ARGS)
            return
        self._respond(conn, req, (_PATTERN * (size // len(_PATTERN) + 1))[:size])

    def _echo(self, conn: _Conn, req: _Request) -> None:
        worker = "ui" if req.cmd_id == proto.DBG_UI_ECHO else "io"
        if worker == "ui" and self.ui_stalled:
            self._respond(conn, req, status=proto.E_UI_STALLED)
            return
        if self._busy(worker):
            self._respond(conn, req, status=proto.E_BUSY)
            return
        if len(req.payload) < _U32.size:
            self._respond(conn, req, status=proto.E_BAD_ARGS)
            return
        (delay_ms,) = _U32.unpack_from(req.payload)
        job = _Job(req, worker, time.monotonic() + delay_ms / 1000)
        job.task = asyncio.create_task(self._echo_job(conn, job, delay_ms))
        conn.jobs[req.req_id] = job

    async def _echo_job(self, conn: _Conn, job: _Job, delay_ms: int) -> None:
        """Answers after the delay, or by the deadline of the request."""
        req = job.req
        deadline_ms = req.timeout_ms or proto.DEFAULT_TIMEOUT_MS
        if delay_ms > deadline_ms and not self.ignore_deadlines:
            await asyncio.sleep(self.guest_s(deadline_ms))
            stalled = job.worker == "ui" and self.ui_stalled
            status = proto.E_UI_STALLED if stalled else proto.E_TIMEOUT
            payload = b""
            self._abandon(job)
        else:
            await asyncio.sleep(self.guest_s(delay_ms))
            status, payload = proto.OK, req.payload[_U32.size :]
        # A job that SYS_CANCEL or the end of the connection cancelled does
        # not get here; SYS_CANCEL answers for it.
        del conn.jobs[req.req_id]
        self._respond(conn, req, payload, status)


async def _main() -> None:
    parser = argparse.ArgumentParser(description="Fake MCP9X daemon for tests.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--secret", default="test-secret")
    args = parser.parse_args()
    guest = FakeGuest(args.secret.encode(), args.host, args.port)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(signum, stop.set)
    async with guest:
        print(f"fake guest listens on {guest.host} port {guest.port}", flush=True)
        await stop.wait()


if __name__ == "__main__":
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(_main())
