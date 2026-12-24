"""Network-only health model of the guest (PLAN.md section 3.3).

The bridge derives the state of the guest from TCP behavior alone. A probe
opens a connection of its own, sends SYS_HELLO and classifies what
follows. The probe does not send SYS_AUTH: a second connection that passes
SYS_AUTH would replace the session of the bridge (docs/PROTOCOL.md,
session rule 5).

Probe outcomes:

* answered    - a SYS_HELLO response arrived
* silent      - the connection was accepted, no answer within the timeout
* refused     - the connection was refused
* unreachable - the connection attempt timed out, or there is no route
* closed      - the connection was accepted and then closed without an
  answer; the daemon closes with a TCP reset, which counts like an end of
  stream
* foreign     - the peer answered with bytes that are not an MCP9X frame

PLAN.md names the first four. The last two cover peers that accept the
connection and do not behave like a daemon that is ready for this bridge.

States, as the agent reads them:

* ok, ui_stalled - the daemon answers; SYS_HEALTH data and FLAG_UI_STALLED
  tell the two apart. A worker that is busy with a request that timed out
  (HEALTH_UI_BUSY, HEALTH_IO_BUSY, HEALTH_EXEC_FULL, HEALTH_COM_BUSY) is not
  a stall: the state stays ok and the detail of the report names the worker.
  The detail also says what to do about an occupied com worker, about a
  late result of a COM call that no com_result has returned
  (HEALTH_COM_RESULT), and about a daemon that works without its driver
  (HEALTH_DRIVER_SKIPPED, HEALTH_DRIVER_DAMAGED, HEALTH_DRIVER_FAILED)
* worker_down    - refused: the guest system is alive, the daemon does not listen
* worker_hung    - silent: the net thread of the daemon is stuck
* unreachable    - no TCP answer at all
* rejected       - the port answers, but no session can be made (wrong
  secret, address not admitted, no common protocol version, four
  connections held already, other program)
"""

from __future__ import annotations

import asyncio
import contextlib
import socket
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .auth import new_nonce
from .errors import (
    ConnectionLost,
    GuestError,
    GuestUnavailable,
    ProtocolError,
    RequestTimeout,
)
from .frame import FrameError, decode_header, request, status_name
from .proto import (
    HEADER_SIZE,
    HEALTH_COM_BUSY,
    HEALTH_COM_RESULT,
    HEALTH_DRIVER_DAMAGED,
    HEALTH_DRIVER_FAILED,
    HEALTH_DRIVER_SKIPPED,
    HEALTH_EXEC_FULL,
    HEALTH_IO_BUSY,
    HEALTH_UI_BUSY,
    HEALTH_UI_STALLED,
    KIND_RESPONSE,
    MIN_PAYLOAD,
    SYS_HELLO,
)
from .sysmsg import pack_hello_request

if TYPE_CHECKING:
    from .client import GuestClient

PROBE_ANSWERED = "answered"
PROBE_SILENT = "silent"
PROBE_REFUSED = "refused"
PROBE_UNREACHABLE = "unreachable"
PROBE_CLOSED = "closed"
PROBE_FOREIGN = "foreign"

STATE_OK = "ok"
STATE_UI_STALLED = "ui_stalled"
STATE_WORKER_DOWN = "worker_down"
STATE_WORKER_HUNG = "worker_hung"
STATE_UNREACHABLE = "unreachable"
STATE_REJECTED = "rejected"

# Recovery text per state, after the table in PLAN.md section 3.3.
HINTS = {
    STATE_OK: (
        "The daemon answers and reports no ui stall. A single request that fails "
        "with E_TIMEOUT means that its target does not answer (a hung window, a "
        "modal dialog): dismiss or terminate that target. Until the worker "
        "returns from that request, further commands for the same worker fail "
        "with E_BUSY and the health flags name the worker (UI_BUSY, IO_BUSY, "
        "EXEC_FULL, COM_BUSY); every other command works."
    ),
    STATE_UI_STALLED: (
        "USER calls on the guest do not return, typically because a hung 16-bit "
        "task holds Win16Mutex. SYS, REG, FS, process listing, process memory and "
        "non-blocking HW commands work. Process launch and termination, UI and COM "
        "commands fail with E_UI_STALLED. To recover, call sys_reset with the mode "
        "'hard' (a driver reset after a volume flush), or ask the operator for a "
        "manual reset. A soft reset does not work in this state, because it needs "
        "USER. The mode 'hard' needs the Full profile (the driver MCP9X.VXD on the "
        "guest)."
    ),
    STATE_WORKER_DOWN: (
        "The guest refuses the connection: its TCP stack answers, but the daemon "
        "does not listen. The worker process has crashed or MCP9X.EXE is not "
        "running. The supervisor restarts a crashed worker within seconds when "
        "Win16Mutex is free, and the bridge reconnects at the next request. If "
        "the state persists, ask the operator to check that MCP9X.EXE is "
        "installed and running on the guest."
    ),
    STATE_WORKER_HUNG: (
        "The guest accepts the connection but the daemon does not answer: its net "
        "thread is stuck. The supervisor kills and restarts the worker; during a "
        "Win16Mutex stall the kill completes only when the stall ends. Retry "
        "later. If the state persists, the guest needs a manual reset by the "
        "operator."
    ),
    STATE_UNREACHABLE: (
        "The connection attempt got no answer: Ring 0 fault, hard hang or power "
        "loss of the guest, or no network path to it. The guest needs a manual "
        "reset by the operator: ask the user to reset the machine. The bridge "
        "reconnects when the guest answers again."
    ),
    STATE_REJECTED: (
        "The port answers, but the daemon does not admit this bridge. Possible "
        "causes: the secret of the bridge differs from the Secret value of "
        "MCP9X.INI, the daemon accepts another bridge address, the two sides "
        "have no common protocol version, the daemon already holds four "
        "connections, or another program owns the port. Except for the "
        "connection limit, which ends when the other connections close, this "
        "is a configuration fault; a reset of the guest does not repair it."
    ),
}

_PROBE_STATES = {
    PROBE_SILENT: STATE_WORKER_HUNG,
    PROBE_REFUSED: STATE_WORKER_DOWN,
    PROBE_UNREACHABLE: STATE_UNREACHABLE,
    PROBE_CLOSED: STATE_REJECTED,
    PROBE_FOREIGN: STATE_REJECTED,
}


class ConnectFailed(Exception):
    """A TCP connection could not be opened; `outcome` is refused or unreachable."""

    def __init__(self, outcome: str, detail: str) -> None:
        self.outcome = outcome
        self.detail = detail
        super().__init__(f"{outcome}: {detail}")


@dataclass(frozen=True)
class ProbeResult:
    """Outcome of one probe; `seconds` is the time the probe took."""

    outcome: str
    seconds: float
    detail: str = ""


@dataclass(frozen=True)
class HealthReport:
    """The health state of the guest with the data it was derived from."""

    state: str
    detail: str = ""
    probe: ProbeResult | None = None
    health: dict[str, object] | None = None
    ui_stalled_flag: bool = False

    @property
    def hint(self) -> str:
        return HINTS[self.state]

    def as_dict(self) -> dict[str, object]:
        """Returns the report as a JSON-ready dict."""
        return {
            "state": self.state,
            "hint": self.hint,
            "detail": self.detail,
            "probe": None if self.probe is None else self.probe.outcome,
            "ui_stalled_flag": self.ui_stalled_flag,
            "health": self.health,
        }


def hint_for(state: str) -> str:
    """Returns the recovery text of a state."""
    return HINTS[state]


def derive_state(
    probe_outcome: str,
    health: dict[str, object] | None = None,
    ui_stalled_flag: bool = False,
) -> str:
    """Combines a probe outcome with SYS_HEALTH data and FLAG_UI_STALLED.

    `probe_outcome` is PROBE_ANSWERED when the daemon answered, on a probe
    connection or on the session. `health` is the parsed SYS_HEALTH
    response when there is one, `ui_stalled_flag` the FLAG_UI_STALLED bit of
    the most recent frame of the session.
    """
    if probe_outcome != PROBE_ANSWERED:
        return _PROBE_STATES[probe_outcome]
    stalled = ui_stalled_flag
    if health is not None:
        stall_ms = health.get("ui_stall_ms", 0)
        flags = health.get("flags", 0)
        stalled = (
            stalled
            or (isinstance(stall_ms, int) and stall_ms > 0)
            or (isinstance(flags, int) and bool(flags & HEALTH_UI_STALLED))
        )
    return STATE_UI_STALLED if stalled else STATE_OK


async def open_tcp(
    host: str, port: int, timeout: float
) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    """Opens a TCP connection and classifies a failure.

    Raises ConnectFailed with the outcome `refused` when an address of the
    host refused the connection, and `unreachable` when the attempt timed
    out, the host has no route or its name does not resolve. `timeout`
    covers the name lookup and every address together.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    try:
        async with asyncio.timeout_at(deadline):
            infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except TimeoutError:
        raise ConnectFailed(
            PROBE_UNREACHABLE, f"name lookup of {host} timed out"
        ) from None
    except OSError as exc:
        raise ConnectFailed(
            PROBE_UNREACHABLE, f"cannot resolve {host}: {exc}"
        ) from None

    refused = False
    details = []
    for family, _type, _proto, _canonname, sockaddr in infos:
        address = str(sockaddr[0])
        try:
            async with asyncio.timeout_at(deadline):
                return await asyncio.open_connection(address, port, family=family)
        except ConnectionRefusedError:
            refused = True
            details.append(f"{address} port {port}: connection refused")
        except TimeoutError:
            details.append(f"{address} port {port}: no answer within {timeout:g} s")
            break
        except OSError as exc:
            details.append(f"{address} port {port}: {exc}")
    outcome = PROBE_REFUSED if refused else PROBE_UNREACHABLE
    raise ConnectFailed(outcome, "; ".join(details) or f"{host} has no address")


async def close_writer(writer: asyncio.StreamWriter) -> None:
    """Closes a stream at once and waits until the socket is released.

    Unsent data is discarded: the callers close a connection that failed
    or that has done its work, and a close that waited for a peer that no
    longer reads would keep the socket open.
    """
    writer.transport.abort()
    with contextlib.suppress(OSError):
        await writer.wait_closed()


async def probe(
    host: str,
    port: int,
    connect_timeout: float = 5.0,
    answer_timeout: float = 5.0,
) -> ProbeResult:
    """Probes the daemon on a connection of its own, without SYS_AUTH.

    Sends one SYS_HELLO request and waits for the header of its response.
    """
    loop = asyncio.get_running_loop()
    start = loop.time()

    def result(outcome: str, detail: str) -> ProbeResult:
        return ProbeResult(outcome=outcome, seconds=loop.time() - start, detail=detail)

    try:
        reader, writer = await open_tcp(host, port, connect_timeout)
    except ConnectFailed as exc:
        return result(exc.outcome, exc.detail)
    try:
        hello = request(SYS_HELLO, 1, pack_hello_request(new_nonce(), MIN_PAYLOAD))
        try:
            async with asyncio.timeout(answer_timeout):
                writer.write(hello.encode())
                await writer.drain()
                data = await reader.readexactly(HEADER_SIZE)
        except TimeoutError:
            return result(
                PROBE_SILENT,
                "connection accepted, no answer to SYS_HELLO within "
                f"{answer_timeout:g} s",
            )
        except (asyncio.IncompleteReadError, OSError):
            return result(
                PROBE_CLOSED, "connection accepted, then closed without an answer"
            )
        try:
            header = decode_header(data)
        except FrameError as exc:
            return result(PROBE_FOREIGN, f"the answer is not an MCP9X frame: {exc}")
        if header.kind != KIND_RESPONSE or header.cmd_id != SYS_HELLO:
            return result(PROBE_FOREIGN, "the answer is not a SYS_HELLO response")
        return result(
            PROBE_ANSWERED, f"SYS_HELLO answered {status_name(header.status)}"
        )
    finally:
        await close_writer(writer)


# Health flags that name an occupied worker; none of them is a ui stall.
_BUSY_TEXT = {
    HEALTH_UI_BUSY: "the ui worker still runs a request that timed out",
    HEALTH_IO_BUSY: "the io worker still runs a request that timed out",
    HEALTH_EXEC_FULL: "every exec thread is occupied",
}
# HEALTH_COM_BUSY has two causes, and only the first refuses a command
# (docs/PROTOCOL.md, COM, "Deadlines and the late result").
_COM_BUSY_TEXT = (
    "the com worker still runs a COM call whose tool returned `pending` or "
    "whose session has ended, and com_* tools answer E_BUSY until it returns; "
    "or the worker releases the objects of an ended session, and a com_* tool "
    "waits for that"
)
# What to do about the two COM flags (docs/PROTOCOL.md, COM, "Deadlines and
# the late result" and "What a call can wait for").
_COM_BUSY_ADVICE = (
    "To free the com worker, look at the windows of the guest "
    "(ui_get_window_tree) and close the dialog of the server that the call "
    "waits for; end a local server that does not return with proc_kill; an "
    "in-process server that does not return needs sys_reset"
)
_COM_RESULT_ADVICE = (
    "The daemon keeps a late result of a COM call that no com_result has "
    "returned: call com_result before the next com_* tool, because the next "
    "late result replaces it"
)


# The daemon has Driver=1 and works without the driver (PLAN.md 4.2.1). It
# sets one of the three flags.
_DRIVER_ADVICE = {
    HEALTH_DRIVER_SKIPPED: (
        "The daemon has not loaded the driver MCP9X.VXD, because an earlier load "
        "did not end; probably the driver stopped Windows. The file MCP9XVXD.TRY "
        "beside MCP9X.EXE is from that load. The guest works without the driver "
        "(Minimal profile). When the driver has been replaced, delete that file "
        "with fs_delete; the daemon then loads the driver at its next start"
    ),
    HEALTH_DRIVER_DAMAGED: (
        "The daemon has not loaded the driver MCP9X.VXD, because the file does "
        "not match the checksum at its end or has none: it is damaged, cut off, "
        "or from a build that wrote no checksum. The guest works without the "
        "driver (Minimal profile). A reset without ScanDisk can damage the file "
        "system, so check the disk of the guest with ScanDisk first, then copy "
        "MCP9X.VXD beside MCP9X.EXE again; the daemon loads it at its next start. "
        "With Log=1 in MCP9X.INI the daemon writes to MCP9X.LOG at that start "
        "what is wrong with the file"
    ),
    HEALTH_DRIVER_FAILED: (
        "MCP9X.INI has Driver=1, but the daemon works without the driver "
        "(Minimal profile). Possible reasons: MCP9X.VXD is not beside MCP9X.EXE "
        "or cannot be read, Windows did not load it, it did not return its "
        "version, it is of another build than MCP9X.EXE, or the daemon could not "
        "write MCP9XVXD.TRY to its directory (disk full or write-protected). "
        "Copy the MCP9X.VXD of the same build beside MCP9X.EXE; the daemon tries "
        "again at its next start. To get the exact reason, with the Win32 error "
        "code when a call of Windows failed, set Log=1 in MCP9X.INI; at its next "
        "start the daemon then writes the reason to MCP9X.LOG"
    ),
}


def _busy_detail(health: dict[str, object]) -> str:
    """Names the occupied workers of a SYS_HEALTH response.

    For the two COM flags and for the three flags of a driver that the
    daemon does not have, the text also says what to do.
    """
    flags = health.get("flags", 0)
    if not isinstance(flags, int):
        return ""
    parts = []
    busy = [text for flag, text in _BUSY_TEXT.items() if flags & flag]
    if busy:
        parts.append(
            "; ".join(busy) + ": commands for these workers answer E_BUSY meanwhile"
        )
    if flags & HEALTH_COM_BUSY:
        # A sentence of its own after the workers before it.
        text = _COM_BUSY_TEXT
        parts.append(text[0].upper() + text[1:] if parts else text)
        parts.append(_COM_BUSY_ADVICE)
    if flags & HEALTH_COM_RESULT:
        parts.append(_COM_RESULT_ADVICE)
    parts += [text for flag, text in _DRIVER_ADVICE.items() if flags & flag]
    return ". ".join(parts)


def _report_answered(
    health: dict[str, object] | None, ui_stalled_flag: bool, detail: str = ""
) -> HealthReport:
    state = derive_state(PROBE_ANSWERED, health, ui_stalled_flag)
    if health is not None and not detail:
        detail = _busy_detail(health)
    return HealthReport(
        state=state, detail=detail, health=health, ui_stalled_flag=ui_stalled_flag
    )


async def _session_health(client: GuestClient) -> HealthReport:
    """Asks SYS_HEALTH on the session; a daemon error status counts as an answer."""
    try:
        health = await client.health()
    except GuestError as exc:
        return _report_answered(None, client.ui_stalled, f"SYS_HEALTH answered {exc}")
    return _report_answered(health, client.ui_stalled)


async def check(
    client: GuestClient, probe_timeout: float | None = None
) -> HealthReport:
    """Derives the health state of the guest. Does not raise for a guest fault.

    Asks SYS_HEALTH on the session first. When that fails, a probe
    classifies the TCP behavior. When the probe is answered, the session is
    opened once more, because the daemon may have returned in the meantime.
    """
    timeout = client.connect_timeout if probe_timeout is None else probe_timeout
    try:
        return await _session_health(client)
    except (GuestUnavailable, ConnectionLost, RequestTimeout, ProtocolError) as exc:
        first_failure = exc

    result = await probe(client.host, client.port, timeout, timeout)
    if result.outcome != PROBE_ANSWERED:
        return HealthReport(
            state=derive_state(result.outcome), detail=result.detail, probe=result
        )

    try:
        await client.connect(force=True)
        report = await _session_health(client)
    except GuestUnavailable as exc:
        return HealthReport(state=exc.state, detail=exc.detail, probe=result)
    except RequestTimeout as exc:
        return HealthReport(state=STATE_WORKER_HUNG, detail=str(exc), probe=result)
    except (ConnectionLost, ProtocolError) as exc:
        detail = (
            f"the daemon answers SYS_HELLO, but the session failed twice: "
            f"{first_failure}; then: {exc}"
        )
        return HealthReport(state=STATE_REJECTED, detail=detail, probe=result)
    return HealthReport(
        state=report.state,
        detail=report.detail,
        probe=result,
        health=report.health,
        ui_stalled_flag=report.ui_stalled_flag,
    )
