"""What the tool modules share.

`Bridge` holds the configuration, the client of the daemon and the audit
log. `Bridge.run` runs the body of one tool call: it makes the checks that
need no request (write class, capability), opens the session, turns every
failure into a `ToolError` whose text the model reads, and writes the
audit record.

Rules of the requests of a tool:

* A request that changes nothing on the guest is sent once more when its
  connection was lost.
* A request that changes the guest is sent again only when the first one
  provably never left the bridge. After a lost connection the outcome is
  unknown, and the error says so.

A tool can add a sentence to a failure that it does not handle itself, with
`add_note` of the exception: `Bridge.run` puts the notes behind the text of
the tool error and into the `detail` of the audit record.

A tool whose result is not the end of its request (a COM call that still
runs on the guest) sets `audit_status` and `audit_detail` of its `Guest`:
the audit record of the call has them in place of OK.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import struct
from collections.abc import Awaitable, Callable, Iterator, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from . import health, proto, uimsg
from .audit import STATUS_OK, STATUS_PROFILE, AuditLog
from .client import GuestClient
from .config import Config
from .errors import (
    BridgeError,
    ConnectionLost,
    GuestError,
    GuestUnavailable,
    RequestTimeout,
)
from .sysmsg import CAP_NAMES, SessionInfo, names_of
from .text import PayloadError

# A tool that changes nothing on the guest.
READ_ONLY = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)
# A tool that adds or changes state without the loss of data.
CHANGES = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=False,
    open_world_hint=False,
)
# A tool that can overwrite or remove data, or start anything.
DESTRUCTIVE = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=True,
    idempotent_hint=False,
    open_world_hint=False,
)

# Audit status of a call that the MCP client gave up while it ran, or that
# still ran when a signal ended the bridge.
STATUS_CANCELLED = "cancelled"

# Limit of one window message when a tool gives none, in milliseconds.
MESSAGE_TIMEOUT_MS = 1000
MESSAGE_TIMEOUT_MAX = 30000
# Bytes that the results of one UI_MESSAGES request may return.
_MESSAGES_OUT_MAX = 0x80000

_WRITE_CLASS_KEYS = {
    proto.W_GENERAL: ("general", "General"),
    proto.W_PORT: ("port", "Port"),
    proto.W_PHYSMEM: ("physmem", "PhysMem"),
    proto.W_SECTOR: ("sector", "Sector"),
    proto.W_PROCMEM: ("procmem", "ProcMem"),
}

_CAPABILITY_TEXT = {
    proto.CAP_FS: "the daemon has no file commands (CAP_FS)",
    proto.CAP_REG: "the daemon has no registry commands (CAP_REG)",
    proto.CAP_PROC: "the daemon has no process commands (CAP_PROC)",
    proto.CAP_UI: "the daemon has no window commands (CAP_UI)",
    proto.CAP_COM: (
        "the daemon has no COM commands (CAP_COM): it is a build from before "
        "these commands, or COM did not start in it, and its log then has "
        "the reason"
    ),
    proto.CAP_WIN9X: (
        "the tool passes a structure to a control of another process through "
        "a memory arena that has one address in all processes; that arena "
        "exists on Windows 9x only, and this guest is not Windows 9x "
        "(CAP_WIN9X)"
    ),
}

# The capabilities that a daemon of the Minimal profile does not report:
# the driver of the Full profile gives them, and its serial add-on.
FULL_PROFILE_CAPS = (
    proto.CAP_VXD_DYNAMIC
    | proto.CAP_VXD_STATIC
    | proto.CAP_SERIAL
    | proto.CAP_HW_PHYSMEM
    | proto.CAP_HW_DISK
    | proto.CAP_HW_IO_SEQ
    | proto.CAP_HARD_RESET
)

# The error text of a call of the Full profile on a guest that reports the
# capability: the bridge has the tool with its name and its arguments, and
# the daemon command is added together with the driver (PLAN.md, Phase 4).
NO_COMMAND_YET = (
    "The hello of the guest has the capability that this call needs, but "
    "this version of the bridge has no command for the call. Nothing was "
    "sent to the guest."
)

_WIN32_TEXT = {
    2: "file or name not found",
    3: "path not found",
    5: "access denied",
    6: "invalid handle",
    15: "invalid drive",
    16: "the directory cannot be removed",
    17: "not the same volume",
    18: "no more files",
    19: "the medium is write-protected",
    21: "the drive is not ready",
    32: "the file is in use by another program",
    80: "the file exists",
    87: "invalid parameter",
    112: "the disk is full",
    123: "invalid name",
    145: "the directory is not empty",
    183: "the name exists already",
    206: "the name is too long",
    267: "the name is not a directory",
    299: "only a part of the memory could be read or written",
    1400: "invalid window handle",
}

_STATUS_TEXT = {
    proto.E_UNSUPPORTED: "This guest or this build of the daemon lacks the feature.",
    proto.E_DENIED: (
        "The write class of the command is off on the daemon (MCP9X.INI, "
        "section [write])."
    ),
    proto.E_TIMEOUT: (
        "The request did not finish by its deadline. Its worker may stay "
        "occupied and answer E_BUSY for some time; sys_health shows it."
    ),
    proto.E_UI_STALLED: (
        "The ui thread of the guest is blocked, usually by a 16-bit program "
        "that holds Win16Mutex. Call sys_health."
    ),
    proto.E_BUSY: (
        "The worker of the daemon is still occupied by an earlier request "
        "that ran past its deadline. Call sys_health, then repeat the call."
    ),
    proto.E_TOO_LARGE: "The data exceeds the largest response of the daemon.",
}

_T = TypeVar("_T")


class Refusal(Exception):
    """The bridge refused the call before it sent the request."""


class ProfileRefusal(Refusal):
    """The guest lacks a capability of the Full profile that the tool needs."""


class ToolFailure(Exception):
    """The call failed for a reason that the text names."""


class OutcomeUnknown(BridgeError):
    """A request that changes the guest was sent and got no answer."""


class MessageFailed(Exception):
    """An entry of a UI_MESSAGES list failed; the entries after it did not run."""

    def __init__(self, index: int, total: int, status: int, entry: bytes) -> None:
        self.index = index
        self.total = total
        self.status = status
        self.hwnd, self.msg = struct.unpack_from("<II", entry)
        super().__init__(
            f"window message 0x{self.msg:04X} to window {self.hwnd} "
            f"(number {index + 1} of {total}) failed with {self.status_name}"
        )

    @property
    def status_name(self) -> str:
        return proto.STATUS_NAMES.get(self.status, str(self.status))


def number(value: int | str, what: str) -> int:
    """A number given as an integer or as text such as "0x1004"."""
    if isinstance(value, bool):
        raise Refusal(f"{what} must be a number")
    if isinstance(value, int):
        return value
    try:
        return int(value.strip(), 0)
    except ValueError:
        raise Refusal(f"{what} is not a number: {value!r}") from None


def in_range(value: int, low: int, high: int, what: str) -> int:
    if not low <= value <= high:
        raise Refusal(f"{what} must be from {low} to {high}; it is {value}")
    return value


def message_timeout(timeout_ms: int) -> int:
    return in_range(timeout_ms, 1, MESSAGE_TIMEOUT_MAX, "timeout_ms")


def audit_arguments(arguments: dict[str, object]) -> dict[str, object]:
    """The arguments of a call as the audit log keeps them.

    A text longer than 256 characters is replaced by its length and the
    SHA-256 of its UTF-8 bytes.
    """
    kept: dict[str, object] = {}
    for name, value in arguments.items():
        if isinstance(value, str) and len(value) > 256:
            digest = hashlib.sha256(value.encode("utf-8", "replace")).hexdigest()
            kept[name] = {"length": len(value), "sha256": digest}
        else:
            kept[name] = value
    return kept


def explain(exc: GuestError, hints: dict[int, str] | None = None) -> str:
    """The text of a tool error for a status of the daemon."""
    text = f"The daemon answered {exc}"
    if exc.status == proto.E_WIN32 and exc.code in _WIN32_TEXT:
        text += f" ({_WIN32_TEXT[exc.code]})"
    text += "."
    hint = (hints or {}).get(exc.status) or _STATUS_TEXT.get(exc.status)
    return f"{text} {hint}" if hint else text


@dataclass(frozen=True)
class Answer:
    """The response to a request that `Guest.request_once` sent.

    `session` is the number of the session that got the request (`connects`
    of the client), `req_id` the id of the request on the wire.
    """

    session: int
    req_id: int
    status: int
    payload: bytes


class Guest:
    """The session of one tool call."""

    def __init__(self, bridge: Bridge, session: SessionInfo) -> None:
        self.bridge = bridge
        self._session = session
        # Requests of this call that were written to the connection, and
        # how many of them the daemon answered (with any status).
        self.requests_sent = 0
        self.requests_answered = 0
        # Status and detail of the audit record when the call returns a
        # result.
        self.audit_status = STATUS_OK
        self.audit_detail: str | None = None

    @property
    def session(self) -> SessionInfo:
        """The hello of the session in use; a reconnect replaces it."""
        return self.bridge.client.session or self._session

    @property
    def codec(self) -> str:
        return self.session.ansi_codec

    @property
    def oem_codec(self) -> str:
        return self.session.oem_codec

    @property
    def max_payload(self) -> int:
        return self.session.max_payload

    def require(self, caps: int) -> None:
        """Refuses the call when the hello of the daemon lacks a capability."""
        Bridge.check_session(self.session, 0, caps)

    def deadline(self, extra_ms: int) -> int:
        """A request deadline that leaves `extra_ms` for waits on the guest."""
        return self.bridge.config.request_timeout_ms + extra_ms

    async def request(
        self,
        cmd_id: int,
        payload: bytes = b"",
        *,
        timeout_ms: int | None = None,
        changes: bool = False,
    ) -> bytes:
        """Sends one request and returns the payload of its response."""
        client = self.bridge.client
        for attempt in (0, 1):
            try:
                pending = await client.submit(cmd_id, payload, timeout_ms)
            except ConnectionLost:
                # Nothing was sent: the request can go to a new session.
                if attempt:
                    raise
                continue
            except ValueError as exc:
                raise Refusal(f"The request is too large: {exc}.") from exc
            self.requests_sent += 1
            try:
                answer = await pending.result()
            except GuestError:
                self.requests_answered += 1
                raise
            except (ConnectionLost, RequestTimeout) as exc:
                if changes:
                    raise OutcomeUnknown(str(exc)) from exc
                if attempt or isinstance(exc, RequestTimeout):
                    raise
            else:
                self.requests_answered += 1
                return answer
        raise ConnectionLost("the connection ended twice before the request was sent")

    async def request_once(
        self,
        cmd_id: int,
        payload: bytes = b"",
        *,
        timeout_ms: int | None = None,
        changes: bool = False,
        check: Callable[[int], None] | None = None,
    ) -> Answer:
        """Sends one request once and returns its response with any status.

        Unlike `request`, the request is never sent a second time, also not
        after a lost connection, and a status other than OK is returned,
        not raised. That is for commands whose arguments are valid in one
        session of the daemon only, such as the handle of a COM object.

        `check` is called with the number of the open session (`connects`
        of the client) in the step of the event loop that writes the
        request: there is no await between the two, so the request goes to
        the session that `check` saw. When `check` raises, the request is
        not sent.

        A connection that ends before the response raises OutcomeUnknown
        for a request that changes the guest (`changes`), and
        ConnectionLost or RequestTimeout otherwise.
        """
        client = self.bridge.client
        for _attempt in (0, 1):
            await client.connect()
            if not client.connected:
                # The session ended while connect() restored the event mask.
                continue
            session = client.connects
            if check is not None:
                check(session)
            try:
                pending = client.submit_nowait(cmd_id, payload, timeout_ms)
            except ValueError as exc:
                raise Refusal(f"The request is too large: {exc}.") from exc
            self.requests_sent += 1
            try:
                frame = await pending.frame()
            except (ConnectionLost, RequestTimeout) as exc:
                if changes:
                    raise OutcomeUnknown(str(exc)) from exc
                raise
            self.requests_answered += 1
            return Answer(session, pending.req_id, frame.status, frame.payload)
        raise ConnectionLost("the connection ended twice before the request was sent")

    def _batches(self, entries: Sequence[bytes]) -> list[list[bytes]]:
        """Splits a message list into requests that fit the frame cap."""
        batches: list[list[bytes]] = [[]]
        size = out = 0
        room = self.max_payload - 6
        for entry in entries:
            buffered = entry[12] in (proto.UI_MSG_SEND_BUF, proto.UI_MSG_SEND_SHARED)
            returns = (
                struct.unpack_from("<I", entry, len(entry) - 4)[0] if buffered else 0
            )
            if len(entry) > room:
                raise Refusal(
                    "One window message exceeds the frame cap of the session."
                )
            current = batches[-1]
            full = (
                len(current) >= uimsg.MESSAGES_MAX
                or size + len(entry) > room
                or out + returns > _MESSAGES_OUT_MAX
            )
            if current and full:
                current = []
                batches.append(current)
                size = out = 0
            current.append(entry)
            size += len(entry)
            out += returns + 8
        return batches

    async def messages(
        self,
        entries: Sequence[bytes],
        *,
        timeout_ms: int = MESSAGE_TIMEOUT_MS,
        changes: bool = False,
    ) -> list[tuple[int, bytes]]:
        """Sends window messages in order; returns (result, buffer part) each.

        Raises MessageFailed when an entry failed: the response frame of
        UI_MESSAGES has the status OK in that case, and the failure is in
        its `stop_status` field.
        """
        results: list[tuple[int, bytes]] = []
        for batch in self._batches(entries):
            answer = await self.request(
                proto.UI_MESSAGES,
                uimsg.pack_messages(batch, timeout_ms),
                timeout_ms=self.deadline(timeout_ms),
                changes=changes,
            )
            got, stop = uimsg.parse_messages(answer)
            results += got[: len(batch)]
            if stop != proto.OK or len(got) < len(batch):
                index = min(len(results), len(entries) - 1)
                status = stop if stop != proto.OK else proto.E_BAD_FRAME
                raise MessageFailed(index, len(entries), status, entries[index])
        return results


@dataclass(eq=False)
class RunningCall:
    """A tool call that has no record in the audit log yet."""

    tool: str
    arguments: object
    changes: bool
    guest: Guest | None = None


class Bridge:
    """Configuration, client and audit log of one bridge process."""

    def __init__(
        self,
        config: Config,
        client: GuestClient | None = None,
        audit: AuditLog | None = None,
    ) -> None:
        self.config = config
        self.client = client if client is not None else make_client(config)
        self.audit = audit if audit is not None else AuditLog(config.audit_log)
        self._running: set[RunningCall] = set()
        # The unfinished files of the fs_download calls that run.
        self.part_files: set[Path] = set()

    async def close(self) -> None:
        await self.client.close()
        self.audit.close()

    @contextmanager
    def running(
        self, tool: str, arguments: object, changes: bool = False
    ) -> Iterator[RunningCall]:
        """Holds a tool call among the running calls for the time of the block.

        A call that is cancelled inside the block is recorded with the
        status "cancelled". The audit line records `arguments`.
        """
        call = RunningCall(tool, arguments, changes)
        self._running.add(call)
        try:
            yield call
        except asyncio.CancelledError:
            # The MCP client gave the call up. A request that was sent
            # still runs on the guest, so the call is recorded, unless
            # give_up has recorded it.
            if call in self._running:
                self._record_cancelled(call)
            raise
        finally:
            self._running.discard(call)

    def _record_cancelled(self, call: RunningCall) -> None:
        sent = 0 if call.guest is None else call.guest.requests_sent
        answered = 0 if call.guest is None else call.guest.requests_answered
        self.audit.record(
            call.tool,
            call.arguments,
            STATUS_CANCELLED,
            destructive=call.changes,
            detail=f"{sent} request(s) sent, {answered} answered",
        )

    def give_up(self) -> None:
        """Ends the audit log of a process that ends at once.

        The unfinished file of each fs_download call that runs is
        removed from the bridge host first, so that the file does not
        stay when the audit log cannot be written. Then each running call
        is recorded with the status "cancelled", as a call that the MCP
        client gave up, and the log gets its summary line. The session
        with the daemon is not closed: the caller ends the process.
        """
        for part in self.part_files:
            with suppress(OSError):
                os.unlink(part)
        self.part_files.clear()
        for call in self._running:
            self._record_cancelled(call)
        self._running.clear()
        self.audit.close()

    def _check_config(self, write_class: int) -> None:
        if write_class and not self.config.write_classes & write_class:
            key = _WRITE_CLASS_KEYS[write_class][0]
            raise Refusal(
                f"The write class {proto_class_name(write_class)} is off in the "
                f"configuration of the bridge (key {key} of the table [write]). "
                "Nothing was sent to the guest."
            )

    @staticmethod
    def check_profile(session: SessionInfo, caps: int) -> None:
        """Refuses a call that needs a capability of the Full profile that
        the guest lacks."""
        profile = caps & ~session.caps & FULL_PROFILE_CAPS
        if profile:
            names = ", ".join(names_of(profile, CAP_NAMES))
            raise ProfileRefusal(
                "This guest cannot run the call: the call needs the Full "
                "profile (the driver MCP9X.VXD on the guest), and the hello of "
                f"the daemon lacks {names}. Nothing was sent to the guest."
            )

    @staticmethod
    def check_session(session: SessionInfo, write_class: int, caps: int) -> None:
        Bridge.check_profile(session, caps)
        for bit, reason in _CAPABILITY_TEXT.items():
            if caps & bit and not session.caps & bit:
                raise Refusal(
                    f"This guest cannot run the tool: {reason}. "
                    "Nothing was sent to the guest."
                )
        missing = caps & ~session.caps
        if missing:
            raise Refusal(
                f"This guest cannot run the tool: its hello lacks the capability "
                f"bits 0x{missing:X}. Nothing was sent to the guest."
            )
        if write_class and not session.write_classes & write_class:
            key = _WRITE_CLASS_KEYS[write_class][1]
            raise Refusal(
                f"The write class {proto_class_name(write_class)} is off on the "
                f"daemon (MCP9X.INI of the guest, section [write], key {key}). "
                "Nothing was sent to the guest."
            )

    async def run(
        self,
        tool: str,
        arguments: dict[str, object],
        body: Callable[[Guest], Awaitable[_T]],
        *,
        changes: bool = False,
        write_class: int = 0,
        caps: int = 0,
        hints: dict[int, str] | None = None,
        first: Callable[[], None] | None = None,
    ) -> _T:
        """Runs the body of a tool call and records its status.

        `changes` marks a tool that changes the guest, or that writes a
        file of the bridge host (fs_download): its call goes to the audit
        log. `write_class` and `caps` are checked before the
        body runs: the class in the configuration of the bridge and in the
        hello of the daemon, the capabilities in the hello. The class in
        the configuration is checked first, without a session, unless
        `caps` has a capability of the Full profile: such a call opens the
        session first, and on a guest that lacks the capability it gets the
        status "profile" whatever the write classes are. `hints` gives
        a sentence for a status code of the daemon, in place of the
        general one. `first` is a check that needs neither a write class
        nor the guest, such as the check for a key of the configuration
        that the tool cannot work without. It runs before every other
        check and before a session is opened, and a `Refusal` that it
        raises is recorded like that of another check. The record of a
        call that returns a result has `audit_status` and `audit_detail`
        of its `Guest`.
        """
        with self.running(tool, audit_arguments(arguments), changes) as call:
            return await self._run(call, body, write_class, caps, hints, first)

    async def _run(
        self,
        call: RunningCall,
        body: Callable[[Guest], Awaitable[_T]],
        write_class: int,
        caps: int,
        hints: dict[int, str] | None,
        first: Callable[[], None] | None = None,
    ) -> _T:
        tool, logged, changes = call.tool, call.arguments, call.changes

        def fail(
            exc: Exception, status: str, text: str, detail: str | None = None
        ) -> ToolError:
            notes = " ".join(getattr(exc, "__notes__", ()))
            if notes:
                text = f"{text} {notes}"
                detail = detail or notes
            self.audit.record(tool, logged, status, destructive=changes, detail=detail)
            return ToolError(text)

        try:
            if first is not None:
                first()
            if caps & FULL_PROFILE_CAPS:
                session = await self.client.connect()
                self.check_profile(session, caps)
                self._check_config(write_class)
            else:
                self._check_config(write_class)
                session = await self.client.connect()
            self.check_session(session, write_class, caps)
            guest = call.guest = Guest(self, session)
            result = await body(guest)
            status, audit_detail = guest.audit_status, guest.audit_detail
        except ProfileRefusal as exc:
            raise fail(exc, STATUS_PROFILE, str(exc)) from exc
        except Refusal as exc:
            raise fail(exc, "refused", str(exc)) from exc
        except ToolFailure as exc:
            raise fail(exc, "failed", str(exc)) from exc
        except GuestError as exc:
            raise fail(exc, exc.status_name, explain(exc, hints)) from exc
        except MessageFailed as exc:
            hint = (hints or {}).get(exc.status) or {
                proto.E_TIMEOUT: "The window did not answer in time.",
                proto.E_BAD_ARGS: "The handle is not a window (it may be closed).",
                proto.E_UNSUPPORTED: "The daemon refuses this message on this guest.",
            }.get(exc.status, "")
            text = f"The {exc}. {hint}".rstrip()
            raise fail(exc, exc.status_name, text, detail="UI_MESSAGES") from exc
        except OutcomeUnknown as exc:
            raise fail(
                exc,
                "unknown",
                f"The connection to the daemon ended before the answer came "
                f"({exc}). It is unknown whether the guest made the change. The "
                "daemon restarts its worker in about a second: call sys_health, "
                "then read the state back before you repeat the call.",
            ) from exc
        except GuestUnavailable as exc:
            raise fail(
                exc,
                "unavailable",
                f"No session with the guest ({exc}). "
                f"State {exc.state}: {health.hint_for(exc.state)}",
                detail=exc.state,
            ) from exc
        except BridgeError as exc:
            raise fail(
                exc,
                "failed",
                f"{exc}. Call sys_health for the state of the guest.",
                detail=type(exc).__name__,
            ) from exc
        except UnicodeEncodeError as exc:
            hello = self.client.session
            page = "" if hello is None else f" {hello.ansi_cp}"
            raise fail(
                exc,
                "refused",
                f"The text has the character {exc.object[exc.start : exc.end]!r}, "
                f"which the code page{page} of the guest lacks. The request "
                "with this text was not sent.",
            ) from exc
        except PayloadError as exc:
            raise fail(
                exc,
                "failed",
                f"The bridge cannot use the data: {exc}.",
                detail="PayloadError",
            ) from exc
        self.audit.record(
            tool, logged, status, destructive=changes, detail=audit_detail
        )
        return result

    async def run_read(
        self,
        tool: str,
        arguments: dict[str, object],
        call: Callable[[], Awaitable[_T]],
    ) -> _T:
        """Runs a read-only call of the client for a tool.

        A call that lost its connection is made once more, on a new
        session.
        """

        async def body(_guest: Guest) -> _T:
            try:
                return await call()
            except ConnectionLost:
                return await call()

        return await self.run(tool, arguments, body)

    def status(self) -> dict[str, object]:
        """Counters of the bridge itself, for sys_health."""
        client = self.client
        return {
            "guest": f"{client.host}:{client.port}",
            "connected": client.connected,
            "sessions_opened": client.connects,
            "reconnects": client.reconnects,
            "connections_lost": client.drops,
            "requests_without_response": client.timeouts,
            # More than 0: a response came later than the deadline of its
            # request and the margin, by the clock of the host.
            "guest_clock_questions": client.clock_questions,
            "unsupported_calls": dict(self.audit.unsupported),
            # Calls that the bridge refused for a capability of the Full
            # profile that the guest lacks.
            "profile_refusals": dict(self.audit.profile),
        }


def proto_class_name(write_class: int) -> str:
    return _WRITE_CLASS_KEYS[write_class][0]


def make_client(config: Config) -> GuestClient:
    """Builds the client of the daemon from the configuration."""
    return GuestClient(
        config.host,
        config.port,
        config.secret,
        connect_timeout=config.connect_timeout,
        request_timeout_ms=config.request_timeout_ms,
    )
