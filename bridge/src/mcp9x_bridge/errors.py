"""Exceptions of the bridge."""

from __future__ import annotations

import struct

from .proto import E_HRESULT, E_VXD, E_WIN32, STATUS_NAMES


class BridgeError(Exception):
    """Base class of the errors that the bridge raises on purpose."""


class GuestError(BridgeError):
    """The daemon answered a request with a status other than OK.

    The session is intact. `status` is the status code and `payload` the
    payload of the response: empty, except for E_WIN32, E_HRESULT and E_VXD,
    where it begins with the 32-bit error value.
    """

    def __init__(
        self, status: int, payload: bytes = b"", cmd_id: int | None = None
    ) -> None:
        self.status = status
        self.payload = payload
        self.cmd_id = cmd_id
        text = self.status_name
        code = self.code
        if code is not None:
            text += f" 0x{code:08X}" if status == E_HRESULT else f" {code}"
        super().__init__(text)

    @property
    def status_name(self) -> str:
        return STATUS_NAMES.get(self.status, f"status {self.status}")

    @property
    def code(self) -> int | None:
        """The error value: a Win32 error for E_WIN32 and E_VXD, or an HRESULT."""
        if self.status in (E_WIN32, E_HRESULT, E_VXD) and len(self.payload) >= 4:
            return struct.unpack_from("<I", self.payload)[0]
        return None


class GuestUnavailable(BridgeError):
    """No session with the daemon can be made.

    `state` is one of the health states of mcp9x_bridge.health
    (worker_down, worker_hung, unreachable, rejected), `detail` says what
    was observed. `status` is the status code when the daemon refused the
    handshake with one, else None.
    """

    def __init__(self, state: str, detail: str = "", status: int | None = None) -> None:
        self.state = state
        self.detail = detail
        self.status = status
        super().__init__(f"{state}: {detail}" if detail else state)


class AuthFailed(GuestUnavailable):
    """SYS_AUTH failed: the two sides do not hold the same secret.

    `status` is E_AUTH when the daemon refused the proof of the bridge, and
    None when the proof of the daemon did not verify.
    """


class ConnectionLost(BridgeError):
    """The connection ended while a request waited for its response."""


class RequestTimeout(BridgeError):
    """No response arrived within the deadline of the bridge.

    The deadline of the bridge is longer than the deadline that the daemon
    applies, so the daemon did not answer at all. The connection is closed.
    """


class ProtocolError(BridgeError):
    """The daemon sent data that violates the protocol."""
