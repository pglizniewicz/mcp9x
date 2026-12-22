"""asyncio client of the MCP9X daemon.

GuestClient keeps one session with the daemon: connect, SYS_HELLO,
SYS_AUTH, then requests and responses matched by `req_id`. The session is
opened at the first request and opened again after it was lost.
"""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import logging
from collections.abc import Callable, Container
from dataclasses import dataclass, field

from . import auth, health
from .errors import (
    AuthFailed,
    BridgeError,
    ConnectionLost,
    GuestError,
    GuestUnavailable,
    ProtocolError,
    RequestTimeout,
)
from .frame import (
    Frame,
    FrameError,
    FrameReader,
    Reassembler,
    cmd_name,
    request,
    status_name,
)
from .proto import (
    DEFAULT_TIMEOUT_MS,
    E_AUTH,
    KIND_EVENT,
    KIND_RESPONSE,
    MAC_SIZE,
    MAX_PAYLOAD,
    MIN_PAYLOAD,
    OK,
    PROTO_VERSION,
    SYS_AUTH,
    SYS_CANCEL,
    SYS_HEALTH,
    SYS_HELLO,
    SYS_PING,
    SYS_SUBSCRIBE,
    SYS_SYSINFO,
    TCP_PORT,
)
from .sysmsg import (
    SessionInfo,
    pack_hello_request,
    parse_health,
    parse_hello_response,
    parse_sysinfo,
)
from .text import Cursor, PayloadError, pack_u32

__all__ = [
    "AuthFailed",
    "BridgeError",
    "ConnectionLost",
    "GuestClient",
    "GuestError",
    "GuestUnavailable",
    "PendingRequest",
    "ProtocolError",
    "RequestTimeout",
    "SessionInfo",
]

logger = logging.getLogger(__name__)

_READ_SIZE = 65536
_REQ_ID_MAX = 0xFFFFFFFF
# The tick count of the guest is a u32 of milliseconds.
_TICK_MASK = 0xFFFFFFFF
# The shortest time, in seconds, between two questions for that count.
_TICK_STEP = 0.25
# A count that is the same in two answers this many seconds of the host
# apart, or more, does not advance: the bridge cannot count the deadline
# of a request with it.
_TICK_STALL = 1.0
# The longest wait for a response on the clock of the host, in waits of
# the bridge. The response of a guest whose clock runs at a quarter of
# the speed of the host, or faster, arrives within it.
_WAIT_CAP = 4

EventCallback = Callable[[Frame], object]


@dataclass(eq=False)
class _Connection:
    """One TCP connection with its session state."""

    reader: asyncio.StreamReader
    writer: asyncio.StreamWriter
    frames: FrameReader
    reassembler: Reassembler
    session: SessionInfo
    pending: dict[int, PendingRequest] = field(default_factory=dict)
    task: asyncio.Task[None] | None = None
    closed: bool = False


class PendingRequest:
    """A request that was sent and waits for its response.

    `req_id` is the id on the wire; SYS_CANCEL takes it. The caller awaits
    result() or frame(); the deadline of the bridge is checked there.

    The daemon answers every request by the deadline of the request,
    which it counts with the clock of the guest (GetTickCount). The
    bridge waits `window` seconds of its own clock, the deadline and a
    margin. An emulated guest can run its clock slower than the host
    does, so when that wait has passed the bridge asks the daemon for
    the tick count of the guest (`_guest_clock_allows`), and it gives
    the request up when the daemon does not answer that question, or
    when the clock of the guest has counted the wait as well.

    Two limits on the clock of the host end the wait for a guest whose
    clock does not advance or advances slowly: the request is given up
    when the tick count is the same in two answers `_TICK_STALL` seconds
    apart, and when `_WAIT_CAP` times the wait of the bridge have passed.
    """

    def __init__(
        self,
        client: GuestClient,
        conn: _Connection,
        frame: Frame,
        window: float,
    ) -> None:
        loop = asyncio.get_running_loop()
        self._client = client
        self._conn = conn
        self._future: asyncio.Future[Frame] = loop.create_future()
        self._window = window
        self._deadline = loop.time() + window
        # When the bridge gives the request up, whatever the tick count
        # of the guest is.
        self._cap = loop.time() + _WAIT_CAP * window
        # The tick count of the guest at which the daemon has answered,
        # not reduced to 32 bits; None until the wait of the bridge has
        # passed.
        self._tick_limit: int | None = None
        # The tick count of the last answer, and when the bridge first
        # read that count.
        self._tick_seen: tuple[int, float] | None = None
        # Which limit ended the wait, for the text of the error.
        self._gave_up = ""
        self.req_id = frame.req_id
        self.cmd_id = frame.cmd_id

    def _progress(self) -> None:
        """A frame of the response arrived and more follow: move the deadline.

        The deadline of the daemon covers the time until the response
        exists. The frames of a long response then take the time that the
        link needs, so each of them starts the wait of the bridge again.
        """
        loop = asyncio.get_running_loop()
        self._deadline = max(self._deadline, loop.time() + self._window)
        self._cap = max(self._cap, loop.time() + _WAIT_CAP * self._window)
        self._tick_limit = None
        self._tick_seen = None

    async def _guest_clock_allows(self) -> bool:
        """The wait of the bridge has passed: has that of the guest?

        Asks the daemon for the tick count of the guest. The request
        arrived before the daemon read the first such count, so the daemon
        has answered the request when the count has advanced by the wait
        of the bridge from there. Returns True, with a new deadline of the
        bridge, while the count has not advanced that far. Returns False
        when it has, when the daemon does not answer the question, when
        the count does not advance, and when the longest wait of the bridge
        has passed.
        """
        loop = asyncio.get_running_loop()
        if loop.time() >= self._cap:
            self._gave_up = f" in {_WAIT_CAP} times the wait of the bridge"
            return False
        tick = await self._client._guest_tick(self._conn)
        if tick is None:
            return False
        now = loop.time()
        if self._tick_seen is None or self._tick_seen[0] != tick:
            self._tick_seen = (tick, now)
        elif now - self._tick_seen[1] >= _TICK_STALL:
            self._gave_up = ", and the tick count of the guest does not advance"
            return False
        window_ms = int(self._window * 1000)
        if self._tick_limit is None:
            self._tick_limit = tick + window_ms
        # The count is a u32 that starts again at zero. A count past the
        # limit gives a difference near 2**32.
        left_ms = (self._tick_limit - tick) & _TICK_MASK
        if left_ms == 0 or left_ms > window_ms:
            return False
        # The clock of the guest takes this long or longer for the rest.
        self._deadline = min(now + max(left_ms / 1000, _TICK_STEP), self._cap)
        return True

    def _resolve(self, frame: Frame) -> bool:
        """Hands the whole response over; False when nothing waits for it."""
        if self._future.done():
            return False
        self._future.set_result(frame)
        return True

    def _fail(self, error: BridgeError) -> None:
        if self._future.done():
            return
        self._future.set_exception(error)
        # The error counts as seen, also when the caller never awaits it.
        self._future.exception()

    async def frame(self) -> Frame:
        """Waits for the whole response and returns it, whatever its status.

        Raises RequestTimeout when the deadline of the bridge passes, and
        ConnectionLost when the connection ends first.
        """
        client = self._client
        conn = self._conn
        future = self._future
        loop = asyncio.get_running_loop()
        try:
            try:
                async with asyncio.timeout_at(self._deadline):
                    await conn.writer.drain()
            except TimeoutError:
                # The loop below reports the deadline.
                pass
            while not future.done():
                remaining = self._deadline - loop.time()
                if remaining > 0:
                    await asyncio.wait({future}, timeout=remaining)
                elif not await self._guest_clock_allows():
                    break
            if future.done():
                return future.result()
        except OSError as exc:
            lost = ConnectionLost(f"connection lost: {exc}")
            client._drop(conn, lost)
            raise lost from None
        finally:
            conn.pending.pop(self.req_id, None)
        text = (
            f"{cmd_name(self.cmd_id)} req_id {self.req_id}: "
            f"no response from the daemon{self._gave_up}"
        )
        # The daemon answers every request by its deadline. No answer by
        # then, also by the clock of the guest, means that the connection
        # or the daemon is dead.
        client.timeouts += 1
        client._drop(conn, ConnectionLost(f"connection closed after: {text}"))
        raise RequestTimeout(text)

    async def result(self) -> bytes:
        """Waits for the response and returns its payload.

        Raises GuestError when the status is not OK.
        """
        frame = await self.frame()
        if frame.status != OK:
            raise GuestError(frame.status, frame.payload, frame.cmd_id)
        return frame.payload


class GuestClient:
    """Client of one MCP9X daemon.

    `secret` is the shared secret as bytes. `request_timeout_ms` is the
    deadline sent with a request that names none. The bridge waits
    `deadline_margin` seconds longer than that deadline. Then it asks the
    daemon for the tick count of the guest, with `deadline_margin` seconds
    for the answer, and gives the request up when no answer comes or when
    the clock of the guest has counted the same wait. It also gives the
    request up when that count does not advance, and after four times its
    wait (`PendingRequest`).
    `on_event` is called with every event frame.

    After a failed attempt to open a session, the next attempt is not made
    before a delay that starts at `backoff_initial` seconds and doubles up
    to `backoff_max`; requests in between fail at once with the state of
    the failed attempt.
    """

    def __init__(
        self,
        host: str,
        port: int = TCP_PORT,
        secret: bytes = b"",
        *,
        connect_timeout: float = 5.0,
        request_timeout_ms: int = DEFAULT_TIMEOUT_MS,
        deadline_margin: float = 1.0,
        max_payload: int = MAX_PAYLOAD,
        on_event: EventCallback | None = None,
        backoff_initial: float = 0.5,
        backoff_max: float = 30.0,
    ) -> None:
        if max_payload < MIN_PAYLOAD:
            raise ValueError(f"max_payload must be at least {MIN_PAYLOAD}")
        self.host = host
        self.port = port
        self._secret = bytes(secret)
        self.connect_timeout = connect_timeout
        self.request_timeout_ms = request_timeout_ms
        self.deadline_margin = deadline_margin
        self.max_payload = max_payload
        self.on_event = on_event
        self.backoff_initial = backoff_initial
        self.backoff_max = backoff_max

        # Data of the current session, or of the most recent one.
        self.session: SessionInfo | None = None
        # FLAG_UI_STALLED of the most recent response or event.
        self.ui_stalled = False
        # Sessions opened, sessions opened after the first, connections that
        # ended, requests without a response, responses without a request.
        self.connects = 0
        self.reconnects = 0
        self.drops = 0
        self.timeouts = 0
        self.stray_responses = 0
        # Questions for the tick count of the guest: one for each time a
        # request had no response when the wait of the bridge had passed.
        self.clock_questions = 0

        self._conn: _Connection | None = None
        self._connect_lock = asyncio.Lock()
        self._req_id = 0
        self._backoff = 0.0
        self._retry_at = 0.0
        self._last_failure: GuestUnavailable | None = None
        # Mask of the last SYS_SUBSCRIBE that succeeded.
        self._event_mask = 0
        self._tasks: set[asyncio.Future[object]] = set()

    def __repr__(self) -> str:
        return f"GuestClient({self.host!r}, {self.port}, connected={self.connected})"

    @property
    def connected(self) -> bool:
        """True while a session is open."""
        return self._conn is not None

    # -- session -------------------------------------------------------

    async def connect(self, *, force: bool = False) -> SessionInfo:
        """Opens the session when none is open and returns its data.

        Raises GuestUnavailable when no session can be made. `force` makes
        an attempt even inside the delay that follows a failed attempt.
        """
        async with self._connect_lock:
            conn = self._conn
            if conn is not None:
                return conn.session
            loop = asyncio.get_running_loop()
            failure = self._last_failure
            if not force and failure is not None and loop.time() < self._retry_at:
                wait = self._retry_at - loop.time()
                raise type(failure)(
                    failure.state,
                    f"{failure.detail} (next attempt in {wait:.1f} s)",
                    failure.status,
                )
            try:
                conn = await self._open_session()
            except GuestUnavailable as exc:
                # A wrong secret stays wrong until an operator changes it:
                # the longest delay applies at once.
                self._backoff = (
                    self.backoff_max
                    if isinstance(exc, AuthFailed)
                    else min(
                        max(self._backoff * 2, self.backoff_initial), self.backoff_max
                    )
                )
                self._retry_at = loop.time() + self._backoff
                self._last_failure = exc
                logger.warning(
                    "no session with %s port %d: %s", self.host, self.port, exc
                )
                raise
            self._backoff = 0.0
            self._last_failure = None
            self._conn = conn
            self.session = conn.session
            self.connects += 1
            if self.connects > 1:
                self.reconnects += 1
            task = asyncio.create_task(self._read_loop(conn))
            conn.task = task
            self._keep(task)
            logger.info(
                "session with %s port %d: %s, daemon %s, caps %s",
                self.host,
                self.port,
                conn.session.os_name,
                conn.session.daemon_version_text,
                ",".join(conn.session.cap_names) or "none",
            )
            if self._event_mask:
                await self._restore_event_mask(conn)
            return conn.session

    async def _restore_event_mask(self, conn: _Connection) -> None:
        """Subscribes a new session to the events of the session before it.

        The event mask belongs to a session of the daemon, so a new session
        starts without one.
        """
        mask = self._event_mask
        try:
            await self._send(conn, SYS_SUBSCRIBE, pack_u32(mask), None).result()
        except BridgeError as exc:
            logger.warning("event mask 0x%X not set on the new session: %s", mask, exc)

    async def close(self) -> None:
        """Closes the session; requests that wait fail with ConnectionLost."""
        conn = self._conn
        if conn is not None:
            self._drop(conn, ConnectionLost("the client was closed"))
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if conn is not None:
            with contextlib.suppress(OSError):
                await conn.writer.wait_closed()

    async def _open_session(self) -> _Connection:
        """Connects and runs SYS_HELLO and SYS_AUTH; classifies a failure."""
        try:
            reader, writer = await health.open_tcp(
                self.host, self.port, self.connect_timeout
            )
        except health.ConnectFailed as exc:
            raise GuestUnavailable(
                health.derive_state(exc.outcome), exc.detail
            ) from None
        frames = FrameReader(self.max_payload)
        try:
            async with asyncio.timeout(self.connect_timeout):
                session = await self._handshake(reader, writer, frames)
        except TimeoutError:
            await health.close_writer(writer)
            raise GuestUnavailable(
                health.STATE_WORKER_HUNG,
                "connection accepted, handshake not answered within "
                f"{self.connect_timeout:g} s",
            ) from None
        except (ConnectionLost, OSError) as exc:
            await health.close_writer(writer)
            raise GuestUnavailable(
                health.STATE_REJECTED, f"connection closed during the handshake: {exc}"
            ) from None
        except (FrameError, ProtocolError) as exc:
            await health.close_writer(writer)
            raise GuestUnavailable(
                health.STATE_REJECTED, f"handshake violates the protocol: {exc}"
            ) from None
        except BaseException:
            # Every other end of the handshake (a refusal of the daemon, a
            # cancellation) also releases the socket before the caller goes on.
            writer.transport.abort()
            raise
        frames.max_payload = session.max_payload
        return _Connection(
            reader=reader,
            writer=writer,
            frames=frames,
            reassembler=Reassembler(session.max_response),
            session=session,
        )

    async def _handshake(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        frames: FrameReader,
    ) -> SessionInfo:
        """Runs SYS_HELLO and SYS_AUTH; returns the data of the session."""

        async def step(cmd_id: int, payload: bytes) -> Frame:
            req_id = self._next_req_id({})
            writer.write(request(cmd_id, req_id, payload).encode())
            await writer.drain()
            while (frame := frames.next_frame()) is None:
                data = await reader.read(_READ_SIZE)
                if not data:
                    raise ConnectionLost("the daemon closed the connection")
                frames.push(data)
            if (frame.kind, frame.cmd_id, frame.req_id) != (
                KIND_RESPONSE,
                cmd_id,
                req_id,
            ):
                raise ProtocolError(
                    f"expected the {cmd_name(cmd_id)} response, got {frame.describe()}"
                )
            if frame.more:
                raise ProtocolError(f"{cmd_name(cmd_id)} response in several frames")
            self.ui_stalled = frame.ui_stalled
            return frame

        client_nonce = auth.new_nonce()
        hello = await step(
            SYS_HELLO, pack_hello_request(client_nonce, self.max_payload)
        )
        if hello.status != OK:
            raise GuestUnavailable(
                health.STATE_REJECTED,
                f"SYS_HELLO answered {status_name(hello.status)}",
                hello.status,
            )
        info, server_nonce = parse_hello_response(hello.payload)
        if info.version != PROTO_VERSION:
            raise ProtocolError(f"daemon chose protocol version {info.version}")
        if not MIN_PAYLOAD <= info.max_payload <= self.max_payload:
            raise ProtocolError(f"daemon chose the frame cap {info.max_payload}")

        proof = auth.client_proof(self._secret, client_nonce, server_nonce)
        answer = await step(SYS_AUTH, proof)
        if answer.status != OK:
            detail = f"SYS_AUTH answered {status_name(answer.status)}"
            if answer.status == E_AUTH:
                detail += ": the daemon holds another secret"
            raise AuthFailed(health.STATE_REJECTED, detail, answer.status)
        expected = auth.server_proof(self._secret, client_nonce, server_nonce)
        if not auth.proofs_equal(expected, answer.payload[:MAC_SIZE]):
            raise AuthFailed(
                health.STATE_REJECTED,
                "the proof in the SYS_AUTH response does not verify: "
                "the peer does not hold the secret",
            )
        return info

    # -- receive path --------------------------------------------------

    async def _read_loop(self, conn: _Connection) -> None:
        """Reads frames until the connection ends, then closes the socket.

        The daemon ends a connection with a TCP reset (docs/PROTOCOL.md,
        session rule 8), which arrives here as an OSError; an end of stream
        counts the same. The socket is closed on every way out, also on an
        error that this method does not expect: a dead connection that the
        client keeps open blocks new connections on Windows 9x.
        """
        error: BridgeError = ConnectionLost("the reader of the connection stopped")
        try:
            while True:
                data = await conn.reader.read(_READ_SIZE)
                if not data:
                    error = ConnectionLost("the daemon closed the connection")
                    break
                conn.frames.push(data)
                while (frame := conn.frames.next_frame()) is not None:
                    self._dispatch(conn, frame)
        except FrameError as exc:
            error = ProtocolError(str(exc))
        except OSError as exc:
            error = ConnectionLost(f"connection lost: {exc}")
        finally:
            self._drop(conn, error)

    def _dispatch(self, conn: _Connection, frame: Frame) -> None:
        if frame.kind == KIND_EVENT:
            self.ui_stalled = frame.ui_stalled
            self._deliver_event(frame)
            return
        if frame.kind != KIND_RESPONSE:
            raise FrameError(f"the daemon sent {frame.describe()}")
        self.ui_stalled = frame.ui_stalled
        whole = conn.reassembler.add(frame)
        if whole is None:
            waiting = conn.pending.get(frame.req_id)
            if waiting is not None:
                waiting._progress()
            return
        pending = conn.pending.pop(whole.req_id, None)
        if pending is None or not pending._resolve(whole):
            # The request was given up, or the daemon answered twice.
            self.stray_responses += 1
            logger.debug("response without a waiting request: %s", whole.describe())

    def _deliver_event(self, frame: Frame) -> None:
        callback = self.on_event
        if callback is None:
            return
        try:
            outcome = callback(frame)
            if inspect.isawaitable(outcome):
                self._keep(asyncio.ensure_future(outcome))
        except Exception:
            logger.exception("event callback failed for %s", frame.describe())

    def _keep(self, task: asyncio.Future[object]) -> None:
        """Holds a reference to a background task until it ends."""
        self._tasks.add(task)
        task.add_done_callback(self._task_done)

    def _task_done(self, task: asyncio.Future[object]) -> None:
        self._tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            logger.error("background task failed", exc_info=task.exception())

    def _drop(self, conn: _Connection, error: BridgeError) -> None:
        """Ends a connection: closes it and fails the requests that wait on it."""
        if conn.closed:
            return
        conn.closed = True
        if self._conn is conn:
            self._conn = None
        self.drops += 1
        # abort() closes the socket now; close() would first wait until the
        # peer has taken the unsent data, which a dead peer never does.
        conn.writer.transport.abort()
        if conn.task is not None and conn.task is not asyncio.current_task():
            conn.task.cancel()
        waiting = list(conn.pending.values())
        conn.pending.clear()
        conn.reassembler.clear()
        for pending in waiting:
            pending._fail(type(error)(str(error)))
        logger.warning(
            "connection to %s port %d ended: %s (%d requests waited)",
            self.host,
            self.port,
            error,
            len(waiting),
        )

    # -- requests ------------------------------------------------------

    def _next_req_id(self, in_use: Container[int]) -> int:
        """Returns the next request id: never 0, never one that still waits."""
        while True:
            self._req_id = self._req_id % _REQ_ID_MAX + 1
            if self._req_id not in in_use:
                return self._req_id

    def _send(
        self, conn: _Connection, cmd_id: int, payload: bytes, timeout_ms: int | None
    ) -> PendingRequest:
        """Writes one request to a connection and registers it as waiting."""
        if len(payload) > conn.session.max_payload:
            raise ValueError(
                f"payload of {len(payload)} bytes exceeds the frame cap "
                f"{conn.session.max_payload} of the session"
            )
        if timeout_ms is None:
            timeout_ms = self.request_timeout_ms
        guest_ms = timeout_ms or DEFAULT_TIMEOUT_MS
        frame = request(cmd_id, self._next_req_id(conn.pending), payload, timeout_ms)
        pending = PendingRequest(
            self, conn, frame, guest_ms / 1000 + self.deadline_margin
        )
        conn.pending[frame.req_id] = pending
        conn.writer.write(frame.encode())
        return pending

    async def _guest_tick(self, conn: _Connection) -> int | None:
        """The tick count of the guest: `tick` of SYS_HEALTH, asked on `conn`.

        The daemon answers SYS_HEALTH itself and at once. None when no
        answer comes within `deadline_margin` seconds, when the answer is
        not a report, or when the connection has ended.
        """
        if conn.closed:
            return None
        self.clock_questions += 1
        frame = request(SYS_HEALTH, self._next_req_id(conn.pending), b"", 0)
        question = PendingRequest(self, conn, frame, self.deadline_margin)
        conn.pending[frame.req_id] = question
        try:
            conn.writer.write(frame.encode())
            async with asyncio.timeout(self.deadline_margin):
                answer = await asyncio.shield(question._future)
        except (TimeoutError, OSError, BridgeError):
            return None
        finally:
            conn.pending.pop(frame.req_id, None)
        if answer.status != OK:
            return None
        try:
            tick = parse_health(answer.payload).get("tick")
        except ProtocolError:
            return None
        return tick if isinstance(tick, int) else None

    async def submit(
        self, cmd_id: int, payload: bytes = b"", timeout_ms: int | None = None
    ) -> PendingRequest:
        """Sends a request and returns without waiting for the response.

        Opens the session first when none is open. `timeout_ms` is the
        deadline that the daemon applies; None means `request_timeout_ms`
        of the client, 0 the default of the daemon.
        """
        await self.connect()
        conn = self._conn
        if conn is None:
            raise ConnectionLost("the connection ended before the request was sent")
        return self._send(conn, cmd_id, payload, timeout_ms)

    def submit_nowait(
        self, cmd_id: int, payload: bytes = b"", timeout_ms: int | None = None
    ) -> PendingRequest:
        """Sends a request on the open session, without an await.

        Opens no session: raises ConnectionLost when none is open. A caller
        that reads `connects`, the number of the open session, and calls
        this method without an await in between knows which session got
        the request. `timeout_ms` is as in `submit`.
        """
        conn = self._conn
        if conn is None:
            raise ConnectionLost("no session is open")
        return self._send(conn, cmd_id, payload, timeout_ms)

    async def request(
        self, cmd_id: int, payload: bytes = b"", timeout_ms: int | None = None
    ) -> bytes:
        """Sends a request and returns the payload of its response.

        Requests may run concurrently; the responses are matched by
        `req_id`. Raises GuestError for a status other than OK,
        GuestUnavailable when no session can be made, RequestTimeout when
        the daemon does not answer and ConnectionLost when the connection
        ends first.
        """
        pending = await self.submit(cmd_id, payload, timeout_ms)
        return await pending.result()

    async def ping(self, data: bytes = b"") -> bytes:
        """SYS_PING: returns the payload that the daemon sent back."""
        return await self.request(SYS_PING, data)

    async def health(self) -> dict[str, object]:
        """SYS_HEALTH: returns the counters of the daemon as a dict."""
        return parse_health(await self.request(SYS_HEALTH))

    async def sysinfo(self) -> dict[str, object]:
        """SYS_SYSINFO: returns the system data; strings are decoded as ANSI."""
        payload = await self.request(SYS_SYSINFO)
        session = self.session
        codec = session.ansi_codec if session is not None else "latin-1"
        return parse_sysinfo(payload, codec)

    async def cancel(self, req_id: int) -> bool:
        """SYS_CANCEL: returns True when the daemon had that request pending."""
        return bool(await self._request_u32(SYS_CANCEL, req_id))

    async def subscribe(self, mask: int) -> int:
        """SYS_SUBSCRIBE: sets the event mask; returns the mask the daemon applies.

        The client sends the same mask again on every later session.
        """
        applied = await self._request_u32(SYS_SUBSCRIBE, mask)
        self._event_mask = mask
        return applied

    async def _request_u32(self, cmd_id: int, value: int) -> int:
        payload = await self.request(cmd_id, pack_u32(value))
        try:
            return Cursor(payload).u32()
        except PayloadError as exc:
            raise ProtocolError(f"{cmd_name(cmd_id)} response: {exc}") from None
