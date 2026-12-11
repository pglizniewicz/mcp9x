"""Frame codec of the MCP9X wire protocol.

PLAN.md section 5 defines the 24-byte header and docs/PROTOCOL.md the
frame rules. This module encodes and decodes frames, cuts a byte stream
into frames (FrameReader) and joins the frames of a multi-frame response
(Reassembler).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, replace

from .proto import (
    CMD_NAMES,
    FLAG_MORE,
    FLAG_UI_STALLED,
    HEADER,
    HEADER_SIZE,
    KIND_EVENT,
    KIND_NAMES,
    KIND_REQUEST,
    KIND_RESPONSE,
    MAGIC,
    MAX_PAYLOAD,
    MAX_RESPONSE,
    PROTO_VERSION,
    STATUS_NAMES,
)

_U32 = struct.Struct("<I")

# Size of the total-length prefix in the first frame of a multi-frame response.
TOTAL_PREFIX_SIZE = _U32.size

# Upper bound of multi-frame responses that a Reassembler holds unfinished.
MAX_PARTIAL_RESPONSES = 64


class FrameError(ValueError):
    """A frame, or a sequence of frames, violates the protocol.

    The byte stream cannot be trusted after this error; the connection has
    to be closed.
    """


def cmd_name(cmd_id: int) -> str:
    """Returns the name of an opcode, or its number in hex when it has none."""
    return CMD_NAMES.get(cmd_id, f"0x{cmd_id:04X}")


def status_name(status: int) -> str:
    """Returns the name of a status code, or its number when it has none."""
    return STATUS_NAMES.get(status, f"status {status}")


@dataclass(frozen=True)
class Header:
    """The decoded fields of a frame header."""

    kind: int
    cmd_id: int
    flags: int
    status: int
    req_id: int
    timeout_ms: int
    payload_len: int
    version: int = PROTO_VERSION


@dataclass(frozen=True)
class Frame:
    """One frame: the header fields and the payload."""

    kind: int
    cmd_id: int
    flags: int = 0
    status: int = 0
    req_id: int = 0
    timeout_ms: int = 0
    payload: bytes = b""
    version: int = PROTO_VERSION

    @property
    def more(self) -> bool:
        """True when FLAG_MORE is set: the response continues in another frame."""
        return bool(self.flags & FLAG_MORE)

    @property
    def ui_stalled(self) -> bool:
        """True when the daemon set FLAG_UI_STALLED on this frame."""
        return bool(self.flags & FLAG_UI_STALLED)

    def encode(self) -> bytes:
        """Returns the frame as it travels on the wire."""
        header = encode_header(
            Header(
                kind=self.kind,
                cmd_id=self.cmd_id,
                flags=self.flags,
                status=self.status,
                req_id=self.req_id,
                timeout_ms=self.timeout_ms,
                payload_len=len(self.payload),
                version=self.version,
            )
        )
        return header + self.payload

    def describe(self) -> str:
        """Returns a one-line description for logs; the payload is not included."""
        return (
            f"{KIND_NAMES.get(self.kind, self.kind)} {cmd_name(self.cmd_id)} "
            f"req_id={self.req_id} flags=0x{self.flags:04X} "
            f"{status_name(self.status)} payload={len(self.payload)}"
        )


def request(
    cmd_id: int, req_id: int, payload: bytes = b"", timeout_ms: int = 0
) -> Frame:
    """Builds a request frame."""
    return Frame(
        kind=KIND_REQUEST,
        cmd_id=cmd_id,
        req_id=req_id,
        timeout_ms=timeout_ms,
        payload=bytes(payload),
    )


def response(
    cmd_id: int, req_id: int, payload: bytes = b"", status: int = 0, flags: int = 0
) -> Frame:
    """Builds a response frame."""
    return Frame(
        kind=KIND_RESPONSE,
        cmd_id=cmd_id,
        flags=flags,
        status=status,
        req_id=req_id,
        payload=bytes(payload),
    )


def event(cmd_id: int, payload: bytes = b"", flags: int = 0) -> Frame:
    """Builds an event frame."""
    return Frame(kind=KIND_EVENT, cmd_id=cmd_id, flags=flags, payload=bytes(payload))


def encode_header(header: Header) -> bytes:
    """Packs a header into its 24 bytes."""
    try:
        return HEADER.pack(
            MAGIC,
            header.version,
            header.kind,
            header.cmd_id,
            header.flags,
            header.status,
            header.req_id,
            header.timeout_ms,
            header.payload_len,
        )
    except struct.error as exc:
        raise FrameError(f"header field out of range: {exc}") from None


def decode_header(data: bytes, version: int = PROTO_VERSION) -> Header:
    """Unpacks and validates the first 24 bytes of `data`.

    Raises FrameError for a short buffer, a wrong magic, a version other
    than `version` or an unknown kind. The payload length is not checked
    here; the caller compares it with the negotiated cap.
    """
    if len(data) < HEADER_SIZE:
        raise FrameError(f"header needs {HEADER_SIZE} bytes, got {len(data)}")
    (
        magic,
        got_version,
        kind,
        cmd_id,
        flags,
        status,
        req_id,
        timeout_ms,
        payload_len,
    ) = HEADER.unpack_from(data)
    if magic != MAGIC:
        raise FrameError(f"wrong magic {bytes(magic)!r}")
    if got_version != version:
        raise FrameError(f"wrong protocol version {got_version}, expected {version}")
    if kind not in KIND_NAMES:
        raise FrameError(f"unknown frame kind {kind}")
    return Header(
        kind=kind,
        cmd_id=cmd_id,
        flags=flags,
        status=status,
        req_id=req_id,
        timeout_ms=timeout_ms,
        payload_len=payload_len,
        version=got_version,
    )


def decode_frame(data: bytes, max_payload: int | None = None) -> Frame:
    """Decodes a buffer that holds exactly one frame."""
    header = decode_header(data)
    if max_payload is not None and header.payload_len > max_payload:
        raise FrameError(
            f"payload of {header.payload_len} bytes exceeds the cap {max_payload}"
        )
    if len(data) != HEADER_SIZE + header.payload_len:
        raise FrameError(
            f"frame of {len(data)} bytes, header announces "
            f"{HEADER_SIZE + header.payload_len}"
        )
    return _frame_of(header, bytes(data[HEADER_SIZE:]))


def _frame_of(header: Header, payload: bytes) -> Frame:
    return Frame(
        kind=header.kind,
        cmd_id=header.cmd_id,
        flags=header.flags,
        status=header.status,
        req_id=header.req_id,
        timeout_ms=header.timeout_ms,
        payload=payload,
        version=header.version,
    )


class FrameReader:
    """Cuts a byte stream into frames.

    `max_payload` is the cap of one frame's payload. A header that announces
    more raises FrameError before any payload byte is awaited. The cap may
    be changed between calls, for example when SYS_HELLO has negotiated it.
    """

    def __init__(self, max_payload: int = MAX_PAYLOAD) -> None:
        self.max_payload = max_payload
        self._buf = bytearray()
        self._header: Header | None = None
        self._error: FrameError | None = None

    @property
    def buffered(self) -> int:
        """Number of received bytes that do not form a whole frame yet."""
        return len(self._buf)

    def push(self, data: bytes) -> None:
        """Appends received bytes; next_frame() returns the frames."""
        self._buf += data

    def next_frame(self) -> Frame | None:
        """Returns the next whole frame, or None when more bytes are needed.

        Raises FrameError for an invalid header or a payload above the cap.
        After that error every call raises it again.
        """
        if self._error is not None:
            raise self._error
        if self._header is None:
            if len(self._buf) < HEADER_SIZE:
                return None
            try:
                header = decode_header(self._buf)
                if header.payload_len > self.max_payload:
                    raise FrameError(
                        f"payload of {header.payload_len} bytes exceeds "
                        f"the cap {self.max_payload}"
                    )
            except FrameError as exc:
                self._error = exc
                raise
            self._header = header
        header = self._header
        end = HEADER_SIZE + header.payload_len
        if len(self._buf) < end:
            return None
        payload = bytes(self._buf[HEADER_SIZE:end])
        del self._buf[:end]
        self._header = None
        return _frame_of(header, payload)

    def feed(self, data: bytes) -> list[Frame]:
        """Appends received bytes and returns every frame that is now whole.

        When a FrameError is raised, the frames that preceded the bad one in
        the same call are not returned. A caller that needs them uses push()
        and next_frame().
        """
        self.push(data)
        frames = []
        while (frame := self.next_frame()) is not None:
            frames.append(frame)
        return frames


@dataclass
class _Partial:
    first: Frame
    total: int
    data: bytearray


class Reassembler:
    """Joins the frames of multi-frame responses, keyed by `req_id`.

    add() takes the frames in the order of arrival. Frames of different
    responses may interleave. The joined frame has the kind, opcode and
    status of the first frame, the flags of the last frame and the whole
    payload without the length prefix.
    """

    def __init__(
        self,
        max_response: int = MAX_RESPONSE,
        max_partial: int = MAX_PARTIAL_RESPONSES,
    ) -> None:
        self.max_response = max_response
        self.max_partial = max_partial
        self._partial: dict[int, _Partial] = {}

    @property
    def pending(self) -> list[int]:
        """The `req_id` values of the responses that are not complete yet."""
        return list(self._partial)

    def clear(self) -> None:
        """Forgets every unfinished response."""
        self._partial.clear()

    def add(self, frame: Frame) -> Frame | None:
        """Takes one frame; returns the whole response when this frame ends one.

        A frame without FLAG_MORE that does not continue an unfinished
        response is returned as it is. Raises FrameError when the frames
        contradict the declared total length or the response ceiling.
        """
        partial = self._partial.get(frame.req_id)
        if partial is None:
            if not frame.more:
                return frame
            self._begin(frame)
            return None
        if frame.cmd_id != partial.first.cmd_id or frame.kind != partial.first.kind:
            raise FrameError(
                f"req_id {frame.req_id}: {frame.describe()} continues "
                f"{partial.first.describe()}"
            )
        partial.data += frame.payload
        if len(partial.data) > partial.total:
            raise FrameError(
                f"req_id {frame.req_id}: {len(partial.data)} bytes received, "
                f"{partial.total} declared"
            )
        if frame.more:
            return None
        del self._partial[frame.req_id]
        if len(partial.data) != partial.total:
            raise FrameError(
                f"req_id {frame.req_id}: response ended after {len(partial.data)} "
                f"of {partial.total} declared bytes"
            )
        return replace(
            partial.first,
            flags=frame.flags & ~FLAG_MORE,
            payload=bytes(partial.data),
        )

    def _begin(self, frame: Frame) -> None:
        if len(frame.payload) < TOTAL_PREFIX_SIZE:
            raise FrameError(
                f"req_id {frame.req_id}: first frame of a multi-frame response "
                f"has no length prefix"
            )
        (total,) = _U32.unpack_from(frame.payload)
        if total > self.max_response:
            raise FrameError(
                f"req_id {frame.req_id}: response of {total} bytes exceeds "
                f"the ceiling {self.max_response}"
            )
        data = bytearray(frame.payload[TOTAL_PREFIX_SIZE:])
        if len(data) > total:
            raise FrameError(
                f"req_id {frame.req_id}: {len(data)} bytes received, {total} declared"
            )
        if len(self._partial) >= self.max_partial:
            raise FrameError(f"more than {self.max_partial} unfinished responses")
        self._partial[frame.req_id] = _Partial(first=frame, total=total, data=data)


def split_response(frame: Frame, max_payload: int) -> list[Frame]:
    """Splits a response into frames whose payloads fit `max_payload`.

    The inverse of Reassembler: a payload that fits is returned as one
    frame without a prefix. A larger one becomes several frames; the first
    begins with the u32 total length, all but the last carry FLAG_MORE.
    """
    if len(frame.payload) <= max_payload:
        return [frame]
    if max_payload <= TOTAL_PREFIX_SIZE:
        raise FrameError(f"cap {max_payload} leaves no room after the length prefix")
    payload = frame.payload
    first_len = max_payload - TOTAL_PREFIX_SIZE
    chunks = [_U32.pack(len(payload)) + payload[:first_len]]
    chunks.extend(
        payload[pos : pos + max_payload]
        for pos in range(first_len, len(payload), max_payload)
    )
    last = len(chunks) - 1
    return [
        replace(
            frame,
            flags=(frame.flags | FLAG_MORE)
            if index < last
            else (frame.flags & ~FLAG_MORE),
            payload=chunk,
        )
        for index, chunk in enumerate(chunks)
    ]
