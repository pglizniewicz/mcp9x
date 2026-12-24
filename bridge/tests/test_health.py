"""Health model: probe classification and the derived state."""

from __future__ import annotations

import asyncio
import errno
import socket
import time

import pytest
from fakeguest import FakeGuest
from mcp9x_bridge import health, proto
from mcp9x_bridge.client import GuestClient
from mcp9x_bridge.frame import response
from support import ClientFactory

ALL_STATES = {
    health.STATE_OK,
    health.STATE_UI_STALLED,
    health.STATE_WORKER_DOWN,
    health.STATE_WORKER_HUNG,
    health.STATE_UNREACHABLE,
    health.STATE_REJECTED,
}


def closed_port() -> int:
    """Returns a port of 127.0.0.1 on which nothing listens."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


# -- probe -------------------------------------------------------------


async def test_probe_of_a_closed_port_is_refused() -> None:
    result = await health.probe("127.0.0.1", closed_port(), 2.0, 2.0)
    assert result.outcome == health.PROBE_REFUSED
    assert "refused" in result.detail
    assert result.seconds < 1.0


async def test_probe_of_a_daemon_that_accepts_and_never_answers_is_silent(
    guest: FakeGuest,
) -> None:
    guest.silent = True
    start = time.monotonic()
    result = await health.probe("127.0.0.1", guest.port, 2.0, 0.3)
    assert result.outcome == health.PROBE_SILENT
    assert 0.25 < time.monotonic() - start < 1.5
    assert result.seconds == pytest.approx(0.3, abs=0.2)
    assert guest.connections == 1


async def test_probe_of_a_daemon_is_answered(guest: FakeGuest) -> None:
    result = await health.probe("127.0.0.1", guest.port, 2.0, 2.0)
    assert result.outcome == health.PROBE_ANSWERED
    assert result.detail == "SYS_HELLO answered OK"
    # The probe sends SYS_HELLO only.
    assert guest.requests == [(proto.SYS_HELLO, 1)]
    assert guest.sessions == 0


async def test_probe_is_answered_when_the_daemon_answers_with_an_error_status() -> None:
    async def serve(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readexactly(proto.HEADER_SIZE)
        writer.write(response(proto.SYS_HELLO, 1, status=proto.E_UNSUPPORTED).encode())
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(serve, "127.0.0.1", 0)
    async with server:
        port = server.sockets[0].getsockname()[1]
        result = await health.probe("127.0.0.1", port, 2.0, 2.0)
    assert result.outcome == health.PROBE_ANSWERED
    assert "E_UNSUPPORTED" in result.detail


async def test_probe_of_a_connection_closed_at_accept_is_closed(
    guest: FakeGuest,
) -> None:
    guest.close_on_accept = True
    result = await health.probe("127.0.0.1", guest.port, 2.0, 2.0)
    assert result.outcome == health.PROBE_CLOSED


async def test_probe_of_another_program_is_foreign() -> None:
    async def serve(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        writer.write(b"220 ftp.example.test FTP server ready\r\n")
        await writer.drain()
        await reader.read()
        writer.close()

    server = await asyncio.start_server(serve, "127.0.0.1", 0)
    async with server:
        port = server.sockets[0].getsockname()[1]
        result = await health.probe("127.0.0.1", port, 2.0, 2.0)
    assert result.outcome == health.PROBE_FOREIGN
    assert "magic" in result.detail


async def test_probe_does_not_replace_the_session(
    client: GuestClient, guest: FakeGuest
) -> None:
    await client.connect()
    result = await health.probe("127.0.0.1", guest.port, 2.0, 2.0)
    assert result.outcome == health.PROBE_ANSWERED
    assert guest.sessions == 1
    assert guest.session_open
    assert await client.ping(b"still mine") == b"still mine"
    assert client.drops == 0


@pytest.mark.parametrize(
    ("error", "outcome"),
    [
        (TimeoutError(), health.PROBE_UNREACHABLE),
        (OSError(errno.EHOSTUNREACH, "No route to host"), health.PROBE_UNREACHABLE),
        (
            OSError(errno.ENETUNREACH, "Network is unreachable"),
            health.PROBE_UNREACHABLE,
        ),
        (ConnectionRefusedError(errno.ECONNREFUSED, "refused"), health.PROBE_REFUSED),
    ],
)
async def test_connect_failures_are_classified(
    monkeypatch: pytest.MonkeyPatch, error: Exception, outcome: str
) -> None:
    async def failing_open_connection(*args: object, **kwargs: object) -> None:
        raise error

    monkeypatch.setattr(asyncio, "open_connection", failing_open_connection)
    result = await health.probe("127.0.0.1", 9800, 1.0, 1.0)
    assert result.outcome == outcome


async def test_connect_that_gets_no_answer_is_unreachable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def hanging_open_connection(*args: object, **kwargs: object) -> None:
        await asyncio.sleep(30)

    monkeypatch.setattr(asyncio, "open_connection", hanging_open_connection)
    start = time.monotonic()
    result = await health.probe("127.0.0.1", 9800, 0.2, 1.0)
    assert result.outcome == health.PROBE_UNREACHABLE
    assert "no answer within 0.2 s" in result.detail
    assert time.monotonic() - start < 1.0


async def test_name_that_does_not_resolve_is_unreachable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def failing_getaddrinfo(*args: object, **kwargs: object) -> None:
        raise socket.gaierror(socket.EAI_NONAME, "Name or service not known")

    loop = asyncio.get_running_loop()
    monkeypatch.setattr(loop, "getaddrinfo", failing_getaddrinfo)
    with pytest.raises(health.ConnectFailed, match="cannot resolve") as caught:
        await health.open_tcp("guest.invalid", 9800, 1.0)
    assert caught.value.outcome == health.PROBE_UNREACHABLE


async def test_refusal_by_one_address_wins_over_other_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def two_addresses(
        *args: object, **kwargs: object
    ) -> list[tuple[object, ...]]:
        return [
            (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("::1", 9800, 0, 0)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 9800)),
        ]

    async def open_connection(host: str, port: int, **kwargs: object) -> None:
        if host == "::1":
            raise OSError(errno.ENETUNREACH, "Network is unreachable")
        raise ConnectionRefusedError(errno.ECONNREFUSED, "Connection refused")

    loop = asyncio.get_running_loop()
    monkeypatch.setattr(loop, "getaddrinfo", two_addresses)
    monkeypatch.setattr(asyncio, "open_connection", open_connection)
    with pytest.raises(health.ConnectFailed) as caught:
        await health.open_tcp("localhost", 9800, 1.0)
    assert caught.value.outcome == health.PROBE_REFUSED
    assert "::1" in caught.value.detail
    assert "127.0.0.1" in caught.value.detail


# -- derived state -----------------------------------------------------


def test_every_state_has_a_hint() -> None:
    assert set(health.HINTS) == ALL_STATES
    for state in ALL_STATES:
        assert len(health.hint_for(state)) > 40


def test_hints_name_the_recovery_of_plan_section_3_3() -> None:
    assert "manual reset" in health.HINTS[health.STATE_UI_STALLED]
    assert "driver reset" in health.HINTS[health.STATE_UI_STALLED]
    # The hint names the call, so that a client on a guest without the
    # driver makes it and the bridge counts the refusal (docs/AUDIT.md).
    assert "sys_reset with the mode 'hard'" in health.HINTS[health.STATE_UI_STALLED]
    assert "supervisor restarts" in health.HINTS[health.STATE_WORKER_DOWN]
    assert "supervisor kills and restarts" in health.HINTS[health.STATE_WORKER_HUNG]
    assert "manual reset" in health.HINTS[health.STATE_UNREACHABLE]
    assert "E_TIMEOUT" in health.HINTS[health.STATE_OK]


@pytest.mark.parametrize(
    ("outcome", "state"),
    [
        (health.PROBE_REFUSED, health.STATE_WORKER_DOWN),
        (health.PROBE_SILENT, health.STATE_WORKER_HUNG),
        (health.PROBE_UNREACHABLE, health.STATE_UNREACHABLE),
        (health.PROBE_CLOSED, health.STATE_REJECTED),
        (health.PROBE_FOREIGN, health.STATE_REJECTED),
        (health.PROBE_ANSWERED, health.STATE_OK),
    ],
)
def test_state_of_a_probe_outcome(outcome: str, state: str) -> None:
    assert health.derive_state(outcome) == state


@pytest.mark.parametrize(
    ("data", "flag", "state"),
    [
        (None, False, health.STATE_OK),
        (None, True, health.STATE_UI_STALLED),
        ({"ui_stall_ms": 0, "flags": 0}, False, health.STATE_OK),
        ({"ui_stall_ms": 0, "flags": 0}, True, health.STATE_UI_STALLED),
        ({"ui_stall_ms": 1500, "flags": 0}, False, health.STATE_UI_STALLED),
        (
            {"ui_stall_ms": 0, "flags": proto.HEALTH_UI_STALLED},
            False,
            health.STATE_UI_STALLED,
        ),
        ({"ui_stall_ms": 0, "flags": proto.HEALTH_IO_BUSY}, False, health.STATE_OK),
    ],
)
def test_state_of_an_answering_daemon(
    data: dict[str, object] | None, flag: bool, state: str
) -> None:
    assert health.derive_state(health.PROBE_ANSWERED, data, flag) == state


def test_health_data_does_not_change_the_state_of_a_failed_probe() -> None:
    data: dict[str, object] = {"ui_stall_ms": 5000, "flags": proto.HEALTH_UI_STALLED}
    assert (
        health.derive_state(health.PROBE_REFUSED, data, True)
        == health.STATE_WORKER_DOWN
    )


def test_report_as_dict_has_state_hint_and_probe_outcome() -> None:
    report = health.HealthReport(
        state=health.STATE_WORKER_DOWN,
        detail="refused",
        probe=health.ProbeResult(health.PROBE_REFUSED, 0.01, "refused"),
    )
    assert report.as_dict() == {
        "state": "worker_down",
        "hint": health.HINTS[health.STATE_WORKER_DOWN],
        "detail": "refused",
        "probe": "refused",
        "ui_stalled_flag": False,
        "health": None,
    }


# -- check -------------------------------------------------------------


async def test_check_of_a_healthy_daemon_is_ok(
    client: GuestClient, guest: FakeGuest
) -> None:
    report = await health.check(client)
    assert report.state == health.STATE_OK
    assert report.probe is None
    assert report.health is not None
    assert report.health["sessions"] == 1
    assert report.hint == health.HINTS[health.STATE_OK]


@pytest.mark.parametrize(
    ("flag", "words"),
    [
        (proto.HEALTH_DRIVER_SKIPPED, ["MCP9XVXD.TRY", "fs_delete"]),
        (proto.HEALTH_DRIVER_DAMAGED, ["checksum", "ScanDisk", "copy MCP9X.VXD"]),
        (proto.HEALTH_DRIVER_FAILED, ["Driver=1", "of the same build", "Log=1"]),
    ],
)
def test_a_missing_driver_is_explained(flag: int, words: list[str]) -> None:
    """The state stays ok, and the detail says why the driver is missing."""
    data: dict[str, object] = {"ui_stall_ms": 0, "flags": flag}
    assert (
        health.derive_state(health.PROBE_ANSWERED, data, False) == health.STATE_OK
    )
    detail = health._busy_detail(data)
    assert [word for word in words if word not in detail] == []
    data["flags"] = 0
    assert health._busy_detail(data) == ""


async def test_check_during_a_ui_stall_is_ui_stalled(
    client: GuestClient, guest: FakeGuest
) -> None:
    await client.connect()
    guest.set_ui_stalled(True)
    report = await health.check(client)
    assert report.state == health.STATE_UI_STALLED
    assert report.ui_stalled_flag is True
    assert report.health is not None
    assert report.health["flag_names"] == ["HEALTH_UI_STALLED"]
    guest.set_ui_stalled(False)
    assert (await health.check(client)).state == health.STATE_OK


async def test_check_of_a_closed_port_is_worker_down(
    client: GuestClient, guest: FakeGuest
) -> None:
    await client.connect()
    await guest.stop()
    report = await health.check(client)
    assert report.state == health.STATE_WORKER_DOWN
    assert report.probe is not None
    assert report.probe.outcome == health.PROBE_REFUSED
    assert report.health is None


async def test_check_of_a_daemon_that_stopped_answering_is_worker_hung(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    client = make_client(
        request_timeout_ms=100, deadline_margin=0.1, connect_timeout=0.3
    )
    await client.connect()
    guest.silent = True
    report = await health.check(client)
    assert report.state == health.STATE_WORKER_HUNG
    assert report.probe is not None
    assert report.probe.outcome == health.PROBE_SILENT
    assert client.timeouts == 1


async def test_check_with_a_wrong_secret_is_rejected(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    client = make_client(secret=b"wrong-secret")
    report = await health.check(client)
    assert report.state == health.STATE_REJECTED
    assert "E_AUTH" in report.detail
    assert report.probe is not None
    assert report.probe.outcome == health.PROBE_ANSWERED
    assert guest.sessions == 0


async def test_check_of_a_daemon_that_closes_at_accept_is_rejected(
    client: GuestClient, guest: FakeGuest
) -> None:
    guest.close_on_accept = True
    report = await health.check(client)
    assert report.state == health.STATE_REJECTED
    assert report.probe is not None
    assert report.probe.outcome == health.PROBE_CLOSED


async def test_check_reconnects_at_once_when_the_daemon_is_back(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    client = make_client(backoff_initial=30.0, backoff_max=30.0)
    await guest.stop()
    assert (await health.check(client)).state == health.STATE_WORKER_DOWN
    await guest.start()
    # The delay after the failed attempt has not passed; check() ignores it.
    report = await health.check(client)
    assert report.state == health.STATE_OK
    assert report.probe is not None
    assert report.probe.outcome == health.PROBE_ANSWERED
    assert client.connected


async def test_check_counts_an_error_status_of_sys_health_as_an_answer(
    client: GuestClient, guest: FakeGuest, monkeypatch: pytest.MonkeyPatch
) -> None:
    await client.connect()

    async def unsupported() -> dict[str, object]:
        return await client.request(0x7F7F)  # type: ignore[return-value]

    monkeypatch.setattr(client, "health", unsupported)
    report = await health.check(client)
    assert report.state == health.STATE_OK
    assert report.health is None
    assert "E_UNSUPPORTED" in report.detail
