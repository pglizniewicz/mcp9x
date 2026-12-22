"""GuestClient against the fake daemon."""

from __future__ import annotations

import asyncio
import logging
import struct
import time

import pytest
from fakeguest import FakeGuest
from mcp9x_bridge import client as client_module
from mcp9x_bridge import health, proto
from mcp9x_bridge.client import (
    AuthFailed,
    ConnectionLost,
    GuestClient,
    GuestError,
    GuestUnavailable,
    ProtocolError,
    RequestTimeout,
)
from mcp9x_bridge.frame import Frame
from mcp9x_bridge.sysmsg import pack_hello_request
from mcp9x_bridge.text import pack_u32
from support import ClientFactory, sent, wait_until


def echo_after(delay_ms: int, data: bytes = b"") -> bytes:
    """Payload of DBG_IO_ECHO: answer `data` after `delay_ms`."""
    return pack_u32(delay_ms) + data


# -- handshake ---------------------------------------------------------


async def test_connect_returns_the_session_data(
    client: GuestClient, guest: FakeGuest
) -> None:
    info = await client.connect()
    assert info.version == proto.PROTO_VERSION
    assert info.platform == 1
    assert (info.os_major, info.os_minor, info.os_build) == (4, 10, 2222)
    assert info.os_name == "Windows 98 SE"
    assert (info.ansi_cp, info.oem_cp) == (1250, 852)
    assert info.daemon_version == proto.DAEMON_VERSION
    assert info.max_payload == proto.MAX_PAYLOAD
    assert info.max_response == proto.MAX_RESPONSE
    assert info.caps == guest.caps
    assert info.cap_names == [
        "CAP_DEBUG",
        "CAP_WIN9X",
        "CAP_UI",
        "CAP_REG",
        "CAP_PROC",
        "CAP_FS",
        "CAP_COM",
        "CAP_HW_PORT",
        "CAP_HW_VOLUME",
    ]
    assert info.write_classes == proto.W_GENERAL
    assert info.write_class_names == ["W_GENERAL"]
    assert client.session is info
    assert client.connected
    assert (client.connects, client.reconnects) == (1, 0)
    assert guest.sessions == 1


async def test_connect_twice_keeps_one_session(
    client: GuestClient, guest: FakeGuest
) -> None:
    first = await client.connect()
    second = await client.connect()
    assert first is second
    assert (guest.connections, guest.sessions) == (1, 1)


async def test_first_request_opens_the_session(
    client: GuestClient, guest: FakeGuest
) -> None:
    assert not client.connected
    assert await client.ping(b"hello") == b"hello"
    assert client.connected
    assert guest.sessions == 1


async def test_frame_cap_is_the_smaller_of_both_sides(
    make_client: ClientFactory,
) -> None:
    client = make_client(max_payload=4096)
    info = await client.connect()
    assert info.max_payload == 4096
    assert await client.ping(bytes(4096)) == bytes(4096)


async def test_request_payload_above_the_session_cap_is_refused_locally(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    client = make_client(max_payload=4096)
    with pytest.raises(ValueError, match="exceeds the frame cap 4096"):
        await client.ping(bytes(4097))
    assert client.connected
    assert (proto.SYS_PING, 3) not in guest.requests


def test_max_payload_below_the_protocol_minimum_is_refused() -> None:
    with pytest.raises(ValueError, match="at least 1024"):
        GuestClient("127.0.0.1", 1, b"s", max_payload=proto.MIN_PAYLOAD - 1)


async def test_wrong_secret_is_reported_as_auth_failure(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    client = make_client(secret=b"wrong-secret")
    with pytest.raises(AuthFailed) as caught:
        await client.connect()
    assert caught.value.status == proto.E_AUTH
    assert caught.value.state == health.STATE_REJECTED
    assert "E_AUTH" in caught.value.detail
    assert not client.connected
    assert client.session is None
    assert guest.sessions == 0


async def test_wrong_secret_is_not_tried_again_at_once(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    client = make_client(secret=b"wrong-secret", backoff_initial=0.05, backoff_max=30.0)
    with pytest.raises(AuthFailed):
        await client.ping()
    assert guest.connections == 1
    # An auth failure waits the longest delay at once, not the initial one.
    await asyncio.sleep(0.1)
    with pytest.raises(AuthFailed, match="next attempt in") as caught:
        await client.ping()
    assert caught.value.status == proto.E_AUTH
    assert guest.connections == 1


async def test_wrong_server_proof_is_detected(
    client: GuestClient, guest: FakeGuest
) -> None:
    guest.bad_server_proof = True
    with pytest.raises(AuthFailed, match="proof in the SYS_AUTH response") as caught:
        await client.connect()
    assert caught.value.status is None
    assert caught.value.state == health.STATE_REJECTED
    assert not client.connected
    assert client.session is None


async def test_no_common_protocol_version_is_reported_as_rejected(
    client: GuestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def hello_of_version_9(nonce: bytes, max_payload: int) -> bytes:
        return pack_hello_request(nonce, max_payload, ver_min=9, ver_max=9)

    monkeypatch.setattr(client_module, "pack_hello_request", hello_of_version_9)
    with pytest.raises(GuestUnavailable) as caught:
        await client.connect()
    assert not isinstance(caught.value, AuthFailed)
    assert caught.value.state == health.STATE_REJECTED
    assert caught.value.status == proto.E_UNSUPPORTED


async def test_silent_daemon_is_reported_as_worker_hung(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    guest.silent = True
    client = make_client(connect_timeout=0.3)
    start = time.monotonic()
    with pytest.raises(GuestUnavailable) as caught:
        await client.connect()
    assert caught.value.state == health.STATE_WORKER_HUNG
    assert 0.25 < time.monotonic() - start < 1.5
    assert guest.connections == 1


async def test_connection_closed_at_accept_is_reported_as_rejected(
    client: GuestClient, guest: FakeGuest
) -> None:
    guest.close_on_accept = True
    with pytest.raises(GuestUnavailable) as caught:
        await client.connect()
    assert caught.value.state == health.STATE_REJECTED


async def test_closed_port_is_reported_as_worker_down(
    client: GuestClient, guest: FakeGuest
) -> None:
    await guest.stop()
    with pytest.raises(GuestUnavailable) as caught:
        await client.connect()
    assert caught.value.state == health.STATE_WORKER_DOWN
    assert "refused" in caught.value.detail


# -- commands ----------------------------------------------------------


@pytest.mark.parametrize("data", [b"", b"\x00", b"hello", bytes(range(256)) * 16])
async def test_ping_returns_the_payload(client: GuestClient, data: bytes) -> None:
    assert await client.ping(data) == data


async def test_ping_of_the_largest_payload(client: GuestClient) -> None:
    data = bytes(index % 253 for index in range(proto.MAX_PAYLOAD))
    assert await client.ping(data) == data


async def test_health_returns_named_counters(client: GuestClient) -> None:
    report = await client.health()
    assert report["sessions"] == 1
    assert report["ui_stall_ms"] == 0
    assert report["flags"] == 0
    assert report["flag_names"] == []
    assert set(report) >= {
        "uptime_ms",
        "jobs_pending",
        "jobs_abandoned",
        "restarts",
        "tick",
    }


async def test_sysinfo_strings_are_decoded_with_the_ansi_code_page(
    client: GuestClient, guest: FakeGuest
) -> None:
    info = await client.sysinfo()
    assert info["computer"] == "ŻÓŁW-98" == guest.computer
    assert info["windows_dir"] == "C:\\WINDOWS"
    assert info["csd"] == " A"
    assert (info["ansi_cp"], info["oem_cp"]) == (1250, 852)
    assert info["os_build"] == 2222


async def test_sysinfo_follows_the_code_page_of_the_session() -> None:
    async with FakeGuest(ansi_cp=1251, computer="КОМПЬЮТЕР") as guest:
        client = GuestClient("127.0.0.1", guest.port, guest.secret)
        try:
            assert (await client.sysinfo())["computer"] == "КОМПЬЮТЕР"
        finally:
            await client.close()


async def test_cancel_of_an_unknown_request_returns_false(client: GuestClient) -> None:
    assert await client.cancel(0x12345678) is False


async def test_cancel_ends_a_pending_request_with_e_cancelled(
    client: GuestClient,
) -> None:
    pending = await client.submit(proto.DBG_IO_ECHO, echo_after(3000, b"late"))
    assert await client.cancel(pending.req_id) is True
    with pytest.raises(GuestError) as caught:
        await pending.result()
    assert caught.value.status == proto.E_CANCELLED
    assert client.connected


async def test_submit_nowait_sends_on_the_open_session_and_opens_none(
    client: GuestClient, guest: FakeGuest
) -> None:
    with pytest.raises(ConnectionLost, match="no session is open"):
        client.submit_nowait(proto.SYS_PING, b"early")
    assert guest.connections == 0
    await client.connect()
    session = client.connects
    # No await lies between the read of `connects` and the write.
    pending = client.submit_nowait(proto.SYS_PING, b"abc")
    assert (await pending.frame()).payload == b"abc"
    assert (proto.SYS_PING, pending.req_id) in guest.requests
    with pytest.raises(ValueError, match="exceeds the frame cap"):
        client.submit_nowait(proto.SYS_PING, bytes(proto.MAX_PAYLOAD + 1))
    # After the session ended the method raises; `submit` opens the next one.
    guest.drop_session()
    await wait_until(lambda: not client.connected)
    with pytest.raises(ConnectionLost, match="no session is open"):
        client.submit_nowait(proto.SYS_PING, b"late")
    assert (client.connects, session) == (1, 1)
    assert guest.connections == 1


async def test_subscribe_returns_the_mask_of_the_daemon(client: GuestClient) -> None:
    assert await client.subscribe(proto.EVMASK_UI_STALL) == proto.EVMASK_UI_STALL
    assert await client.subscribe(0xFFFF0000) == 0
    assert await client.subscribe(0) == 0


async def test_unknown_opcode_raises_guest_error(client: GuestClient) -> None:
    with pytest.raises(GuestError) as caught:
        await client.request(0x7F7F, b"abc")
    assert caught.value.status == proto.E_UNSUPPORTED
    assert caught.value.payload == b""
    assert caught.value.cmd_id == 0x7F7F
    assert client.connected
    assert await client.ping(b"still here") == b"still here"


async def test_deadline_of_the_daemon_raises_guest_error_and_keeps_the_session(
    client: GuestClient,
) -> None:
    with pytest.raises(GuestError) as caught:
        await client.request(proto.DBG_IO_ECHO, echo_after(2000), timeout_ms=100)
    assert caught.value.status == proto.E_TIMEOUT
    assert client.connected
    assert (client.drops, client.timeouts) == (0, 0)


async def test_default_deadline_is_sent_with_the_request(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    client = make_client(request_timeout_ms=100)
    with pytest.raises(GuestError) as caught:
        await client.request(proto.DBG_IO_ECHO, echo_after(2000))
    assert caught.value.status == proto.E_TIMEOUT


# -- pipelining and multi-frame responses ------------------------------


async def test_pipelined_pings_answered_out_of_order(
    client: GuestClient, guest: FakeGuest
) -> None:
    await client.connect()
    guest.reorder = 8
    payloads = [f"ping-{index}".encode() * (index + 1) for index in range(8)]
    answers = await asyncio.gather(*(client.ping(data) for data in payloads))
    assert answers == payloads
    # The daemon got the requests in order and answered the last one first.
    sent = [req_id for cmd_id, req_id in guest.requests if cmd_id == proto.SYS_PING]
    assert sent == sorted(sent)
    assert len(sent) == 8


async def test_many_pipelined_requests(client: GuestClient) -> None:
    payloads = [struct.pack("<I", index) for index in range(200)]
    answers = await asyncio.gather(*(client.ping(data) for data in payloads))
    assert answers == payloads


async def test_multi_frame_response_is_reassembled(
    client: GuestClient, guest: FakeGuest
) -> None:
    await client.connect()
    guest.split_at = 16
    data = bytes(index % 251 for index in range(1000))
    assert await client.ping(data) == data
    assert await client.ping(b"fits in one frame") == b"fits in one frame"


async def test_interleaved_multi_frame_responses_are_reassembled(
    client: GuestClient, guest: FakeGuest
) -> None:
    await client.connect()
    guest.split_at = 16
    guest.reorder = 4
    guest.interleave = True
    payloads = [bytes([65 + index]) * (40 + 37 * index) for index in range(4)]
    answers = await asyncio.gather(*(client.ping(data) for data in payloads))
    assert answers == payloads


async def test_slow_multi_frame_response_outlasts_the_deadline_of_one_wait(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    # The response takes about 0.9 s on the wire. The bridge waits 0.3 s for
    # the first frame and again 0.3 s after each frame that announces more.
    client = make_client(request_timeout_ms=200, deadline_margin=0.1)
    await client.connect()
    guest.split_at = 100
    guest.frame_gap = 0.1
    data = bytes(index % 251 for index in range(900))
    start = time.monotonic()
    assert await client.ping(data) == data
    assert time.monotonic() - start > 0.6
    assert (client.timeouts, client.drops) == (0, 0)


async def test_multi_frame_response_that_stops_midway_times_out(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    client = make_client(request_timeout_ms=200, deadline_margin=0.1)
    await client.connect()
    guest.split_at = 100
    guest.frame_gap = 0.05
    guest.stop_after_frames = 3
    start = time.monotonic()
    with pytest.raises(RequestTimeout):
        await client.ping(bytes(900))
    # Two gaps of 0.05 s, then 0.3 s without a frame.
    assert 0.35 < time.monotonic() - start < 1.5
    assert not client.connected


async def test_response_above_the_ceiling_ends_the_connection() -> None:
    async with FakeGuest(max_response=100) as guest:
        client = GuestClient("127.0.0.1", guest.port, guest.secret)
        try:
            await client.connect()
            # The fake daemon is made to announce more than the ceiling it named.
            guest.max_response = 1 << 20
            guest.split_at = 64
            with pytest.raises(ProtocolError, match="exceeds the ceiling 100"):
                await client.ping(bytes(500))
            assert not client.connected
        finally:
            await client.close()


# -- timeouts, drops and reconnects ------------------------------------


async def test_request_without_response_times_out_and_the_next_one_reconnects(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    client = make_client(deadline_margin=0.2)
    await client.connect()
    guest.ignore_deadlines = True
    start = time.monotonic()
    # The limit is for a bridge that does not give the request up.
    async with asyncio.timeout(5):
        with pytest.raises(RequestTimeout, match="DBG_IO_ECHO"):
            await client.request(proto.DBG_IO_ECHO, echo_after(3000), timeout_ms=100)
    elapsed = time.monotonic() - start
    # The deadline of the daemon (0.1 s) and the margin of the bridge
    # (0.2 s). Then the daemon tells the tick count of the guest, and the
    # bridge waits until that count has advanced by the same 0.3 s.
    assert 0.58 < elapsed < 1.5
    assert sent(guest, proto.SYS_HEALTH) == 2
    assert client.timeouts == 1
    assert not client.connected
    assert await client.ping(b"again") == b"again"
    assert client.reconnects == 1
    assert guest.sessions == 2


async def test_request_to_a_daemon_that_answers_nothing_times_out(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    client = make_client(deadline_margin=0.2)
    await client.connect()
    guest.silent = True
    start = time.monotonic()
    async with asyncio.timeout(5):
        with pytest.raises(RequestTimeout, match="SYS_PING"):
            await client.request(proto.SYS_PING, b"", timeout_ms=100)
    elapsed = time.monotonic() - start
    # The wait for the response (0.3 s), then the margin (0.2 s) for the
    # tick count of the guest, which does not come either.
    assert 0.48 < elapsed < 1.2
    assert client.timeouts == 1
    assert not client.connected


async def test_a_deadline_that_a_slow_guest_clock_counts_is_answered_with_e_timeout(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    # The daemon counts the deadline of a request with the clock of the
    # guest. At half the speed of the host its E_TIMEOUT comes 0.4 s after
    # the request, and the bridge has waited its 0.3 s by then.
    client = make_client(deadline_margin=0.1)
    await client.connect()
    guest.clock_rate = 0.5
    start = time.monotonic()
    with pytest.raises(GuestError) as caught:
        await client.request(proto.DBG_IO_ECHO, echo_after(3000), timeout_ms=200)
    assert caught.value.status == proto.E_TIMEOUT
    assert 0.38 < time.monotonic() - start < 1.0
    assert (client.timeouts, client.drops) == (0, 0)
    assert client.connected
    assert guest.sessions == 1
    assert client.clock_questions == sent(guest, proto.SYS_HEALTH) == 1
    # A request that is answered within the wait asks nothing.
    guest.clock_rate = 1.0
    await client.ping(b"x")
    with pytest.raises(GuestError):
        await client.request(proto.DBG_IO_ECHO, echo_after(3000), timeout_ms=200)
    assert client.clock_questions == sent(guest, proto.SYS_HEALTH) == 1


async def test_a_response_that_a_slow_guest_clock_delays_is_waited_for(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    # 180 ms of a guest at a quarter of the speed of the host are 0.72 s;
    # the deadline of the request is 200 ms of the guest.
    client = make_client(deadline_margin=0.1)
    await client.connect()
    guest.clock_rate = 0.25
    start = time.monotonic()
    answer = await client.request(
        proto.DBG_IO_ECHO, echo_after(180, b"late"), timeout_ms=200
    )
    assert answer == b"late"
    assert time.monotonic() - start > 0.7
    assert (client.timeouts, client.drops) == (0, 0)
    assert guest.sessions == 1


async def test_a_slow_guest_clock_that_passes_zero_is_waited_for(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    # The tick count of the guest is a u32 and starts again at zero after
    # 49.7 days. At a quarter of the speed of the host the E_TIMEOUT comes
    # after 0.8 s. The bridge asks for the count after 0.3 s, when it is
    # 35 below 2**32, and after 0.6 s, when it is 40. It would ask a
    # third time after 0.825 s, which a slow host can reach first.
    client = make_client(deadline_margin=0.1)
    await client.connect()
    guest.clock_rate = 0.25
    guest.set_tick(0x100000000 - 110)
    with pytest.raises(GuestError) as caught:
        await client.request(proto.DBG_IO_ECHO, echo_after(3000), timeout_ms=200)
    assert caught.value.status == proto.E_TIMEOUT
    assert sent(guest, proto.SYS_HEALTH) >= 2
    assert (client.timeouts, client.drops) == (0, 0)


async def test_a_guest_clock_that_stands_ends_the_wait(
    make_client: ClientFactory, guest: FakeGuest, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The daemon answers SYS_HEALTH with the same tick count each time, so
    # the clock of the guest never counts the wait of the bridge (0.3 s).
    # The bridge asks after 0.3 s and after 0.6 s; the second answer has
    # the count of the first, 0.3 s later, and the request is given up.
    # The longest wait of the bridge would end it after 1.2 s.
    monkeypatch.setattr(client_module, "_TICK_STALL", 0.25)
    client = make_client(deadline_margin=0.1)
    await client.connect()
    guest.clock_rate = 0
    start = time.monotonic()
    async with asyncio.timeout(5):
        with pytest.raises(
            RequestTimeout, match="the tick count of the guest does not advance"
        ):
            await client.request(proto.DBG_IO_ECHO, echo_after(3000), timeout_ms=200)
    assert 0.58 < time.monotonic() - start < 1.0
    assert client.clock_questions == sent(guest, proto.SYS_HEALTH) == 2
    assert client.timeouts == 1
    assert not client.connected


async def test_a_guest_clock_that_stands_for_a_short_time_is_waited_for(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    # As in the test above, two answers 0.3 s apart have the same count.
    # This test does not change the time after which the bridge takes it
    # that a count does not advance (1 s). The bridge therefore waits on
    # and asks a third time. The clock of the model runs again at that
    # question, its count is past the limit, and the request ends as one
    # whose wait the clock of the guest has counted.
    client = make_client(deadline_margin=0.1)
    await client.connect()
    guest.clock_rate = 0
    task = asyncio.create_task(
        client.request(proto.DBG_IO_ECHO, echo_after(3000), timeout_ms=200)
    )
    await wait_until(lambda: sent(guest, proto.SYS_HEALTH) == 2)
    assert not task.done()
    guest.clock_rate = 1.0
    with pytest.raises(RequestTimeout) as caught:
        await task
    assert sent(guest, proto.SYS_HEALTH) == 3
    assert "does not advance" not in str(caught.value)
    assert "times the wait" not in str(caught.value)


async def test_the_wait_for_a_response_ends_after_four_waits_of_the_bridge(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    # At a tenth of the speed of the host the E_TIMEOUT of the daemon
    # comes 2 s after the request, and the tick count advances at each
    # question. The wait of the bridge is 0.3 s, and it gives the request
    # up after 1.2 s.
    client = make_client(deadline_margin=0.1)
    await client.connect()
    guest.clock_rate = 0.1
    start = time.monotonic()
    async with asyncio.timeout(5):
        with pytest.raises(RequestTimeout, match="4 times the wait of the bridge"):
            await client.request(proto.DBG_IO_ECHO, echo_after(3000), timeout_ms=200)
    assert 1.18 < time.monotonic() - start < 1.8
    assert sent(guest, proto.SYS_HEALTH) >= 3
    assert client.timeouts == 1
    assert not client.connected


async def test_each_frame_of_a_response_starts_the_wait_by_the_guest_clock_again(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    # Four frames, 0.4 s apart, and a wait of the bridge of 0.3 s: before
    # each frame the bridge asks for the tick count of the guest, and
    # from each count on it waits 0.3 s of that clock.
    client = make_client(request_timeout_ms=200, deadline_margin=0.1)
    await client.connect()
    guest.split_at = 100
    guest.frame_gap = 0.4
    data = bytes(index % 251 for index in range(350))
    assert await client.ping(data) == data
    assert (client.timeouts, client.drops) == (0, 0)
    assert sent(guest, proto.SYS_HEALTH) >= 3


async def test_timeout_fails_the_other_pending_requests(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    client = make_client(deadline_margin=0.1)
    await client.connect()
    guest.ignore_deadlines = True
    slow = asyncio.create_task(
        client.request(proto.DBG_IO_ECHO, echo_after(3000), 3000)
    )
    await asyncio.sleep(0.02)
    with pytest.raises(RequestTimeout):
        await client.request(proto.DBG_IO_ECHO, echo_after(3000), timeout_ms=100)
    with pytest.raises(ConnectionLost):
        await slow


async def test_connection_drop_fails_pending_requests_then_the_next_request_reconnects(
    client: GuestClient, guest: FakeGuest
) -> None:
    await client.connect()
    pending = [
        await client.submit(proto.DBG_IO_ECHO, echo_after(5000, b"never"))
        for _ in range(3)
    ]
    waiters = [asyncio.create_task(item.result()) for item in pending]
    await wait_until(lambda: len(guest.requests) == 5)
    guest.drop_session()
    results = await asyncio.gather(*waiters, return_exceptions=True)
    assert [type(result) for result in results] == [ConnectionLost] * 3
    assert not client.connected
    assert client.drops == 1

    assert await client.ping(b"back") == b"back"
    assert client.connected
    assert (client.connects, client.reconnects) == (2, 1)
    assert guest.sessions == 2


async def test_drop_after_n_frames_fails_the_request_in_flight(
    client: GuestClient, guest: FakeGuest
) -> None:
    # The two handshake responses pass; the ping response is not sent.
    guest.drop_after_frames = 2
    with pytest.raises(ConnectionLost):
        await client.ping(b"lost")
    assert await client.ping(b"found") == b"found"
    assert client.reconnects == 1


async def test_drop_in_the_middle_of_a_multi_frame_response(
    client: GuestClient, guest: FakeGuest
) -> None:
    await client.connect()
    guest.split_at = 16
    guest.drop_after_frames = 4
    with pytest.raises(ConnectionLost):
        await client.ping(bytes(500))
    guest.split_at = None
    assert await client.ping(b"ok") == b"ok"


async def test_idle_drop_is_noticed_and_the_next_request_reconnects(
    client: GuestClient, guest: FakeGuest
) -> None:
    await client.connect()
    guest.drop_session()
    await wait_until(lambda: not client.connected)
    assert await client.ping(b"x") == b"x"
    assert client.reconnects == 1


async def test_concurrent_requests_after_a_drop_share_one_reconnect(
    client: GuestClient, guest: FakeGuest
) -> None:
    await client.connect()
    guest.drop_session()
    await wait_until(lambda: not client.connected)
    payloads = [bytes([index]) for index in range(10)]
    answers = await asyncio.gather(*(client.ping(data) for data in payloads))
    assert answers == payloads
    assert (guest.connections, guest.sessions) == (2, 2)
    assert client.reconnects == 1


async def test_daemon_restart_on_the_same_port(
    client: GuestClient, guest: FakeGuest
) -> None:
    await client.connect()
    await guest.stop()
    await wait_until(lambda: not client.connected)
    with pytest.raises(GuestUnavailable) as caught:
        await client.ping()
    assert caught.value.state == health.STATE_WORKER_DOWN
    await guest.start()
    await asyncio.sleep(client.backoff_initial + 0.02)
    assert await client.ping(b"up") == b"up"
    assert client.reconnects == 1


async def test_backoff_fails_fast_and_doubles(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    client = make_client(backoff_initial=0.2, backoff_max=0.4)
    await guest.stop()
    with pytest.raises(GuestUnavailable, match="refused"):
        await client.ping()
    await guest.start()
    # Inside the delay no attempt is made, though the daemon listens again.
    with pytest.raises(GuestUnavailable, match="next attempt in") as caught:
        await client.ping()
    assert caught.value.state == health.STATE_WORKER_DOWN
    assert guest.connections == 0
    assert client._backoff == pytest.approx(0.2)
    # `force` makes the attempt at once.
    await client.connect(force=True)
    assert client.connected
    assert client._backoff == 0.0


async def test_backoff_delay_is_capped(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    client = make_client(backoff_initial=0.01, backoff_max=0.03)
    await guest.stop()
    delays = []
    for _ in range(4):
        with pytest.raises(GuestUnavailable):
            await client.connect(force=True)
        delays.append(client._backoff)
    assert delays == pytest.approx([0.01, 0.02, 0.03, 0.03])


async def test_session_is_replaced_by_a_second_client(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    first, second = make_client(), make_client()
    await first.connect()
    await second.connect()
    await wait_until(lambda: not first.connected)
    assert second.connected
    assert first.drops == 1
    assert await second.ping(b"second") == b"second"
    assert guest.sessions == 2


async def test_frame_with_wrong_magic_from_the_daemon_ends_the_connection(
    client: GuestClient, guest: FakeGuest
) -> None:
    pending = await client.submit(proto.DBG_IO_ECHO, echo_after(5000))
    waiter = asyncio.create_task(pending.result())
    await wait_until(lambda: len(guest.requests) == 3)
    guest.send_raw(b"X" * proto.HEADER_SIZE)
    with pytest.raises(ProtocolError, match="magic"):
        await waiter
    assert not client.connected


async def test_request_frame_from_the_daemon_ends_the_connection(
    client: GuestClient, guest: FakeGuest
) -> None:
    await client.connect()
    guest.send_raw(Frame(proto.KIND_REQUEST, proto.SYS_PING, req_id=1).encode())
    await wait_until(lambda: not client.connected)


async def test_response_after_the_caller_gave_up_is_counted_and_dropped(
    client: GuestClient,
) -> None:
    task = asyncio.create_task(
        client.request(proto.DBG_IO_ECHO, echo_after(100, b"late"))
    )
    await asyncio.sleep(0.03)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await wait_until(lambda: client.stray_responses == 1)
    assert client.connected
    assert await client.ping(b"ok") == b"ok"


async def test_close_fails_pending_requests_and_allows_a_new_session(
    client: GuestClient, guest: FakeGuest
) -> None:
    pending = await client.submit(proto.DBG_IO_ECHO, echo_after(5000))
    waiter = asyncio.create_task(pending.result())
    await asyncio.sleep(0.02)
    await client.close()
    with pytest.raises(ConnectionLost, match="client was closed"):
        await waiter
    assert not client.connected
    assert await client.ping(b"new") == b"new"
    assert guest.sessions == 2


async def test_connection_without_auth_is_closed_after_the_deadline_of_the_daemon() -> (
    None
):
    async with FakeGuest(auth_deadline=0.1) as guest:
        reader, writer = await asyncio.open_connection("127.0.0.1", guest.port)
        try:
            async with asyncio.timeout(2.0):
                with pytest.raises(ConnectionResetError):
                    await reader.read()
        finally:
            writer.close()


# -- the client closes its sockets -------------------------------------
#
# A dead connection that the client keeps open makes the TCP stack of
# Windows 9x refuse connections to the next worker of the daemon. These
# tests watch the sockets from the side of the fake daemon.


async def test_client_closes_its_socket_when_the_daemon_closes_first(
    client: GuestClient, guest: FakeGuest
) -> None:
    await client.connect()
    # The fake daemon sends only its FIN and counts the connection as half
    # open until the client has closed its side.
    guest.half_close = True
    guest.drop_session()
    assert guest.half_open == 1
    await wait_until(lambda: guest.half_open == 0)
    assert not client.connected
    assert client.drops == 1


@pytest.mark.parametrize("fin_close", [False, True], ids=["reset", "fin"])
async def test_reset_and_normal_close_both_end_the_session(
    client: GuestClient, guest: FakeGuest, fin_close: bool
) -> None:
    guest.fin_close = fin_close
    waiting = asyncio.ensure_future(client.request(proto.DBG_IO_ECHO, echo_after(900)))
    await wait_until(lambda: guest.session_open and len(guest.requests) >= 3)
    guest.drop_session()
    with pytest.raises(ConnectionLost):
        await waiting
    await wait_until(lambda: guest.open_connections == 0)
    assert await client.ping(b"again") == b"again"
    assert client.reconnects == 1


async def test_failed_handshakes_leave_no_connection_open(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    guest.silent = True
    client = make_client(connect_timeout=0.1, backoff_initial=0.0, backoff_max=0.0)
    for _ in range(6):
        with pytest.raises(GuestUnavailable) as caught:
            await client.connect()
        assert caught.value.state == health.STATE_WORKER_HUNG
    # More attempts than the daemon holds connections: each one was closed
    # by the client, or the later ones would have been turned away.
    assert guest.connections == 6
    await wait_until(lambda: guest.open_connections == 0)


async def test_handshake_closed_by_the_daemon_leaves_no_connection_open(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    guest.close_on_accept = True
    guest.half_close = True
    client = make_client(backoff_initial=0.0, backoff_max=0.0)
    for _ in range(3):
        with pytest.raises(GuestUnavailable) as caught:
            await client.connect()
        assert caught.value.state == health.STATE_REJECTED
    await wait_until(lambda: guest.half_open == 0)


async def test_refused_secret_leaves_no_connection_open(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    # The fake daemon would wait this long before its reset; the client
    # closes first, so the connection ends at once.
    guest.close_grace = 30.0
    client = make_client(secret=b"another secret")
    with pytest.raises(AuthFailed):
        await client.connect()
    await wait_until(lambda: guest.open_connections == 0)


async def test_probes_leave_no_connection_open(guest: FakeGuest) -> None:
    for _ in range(6):
        result = await health.probe("127.0.0.1", guest.port, 1.0, 1.0)
        assert result.outcome == health.PROBE_ANSWERED
    guest.silent = True
    for _ in range(6):
        result = await health.probe("127.0.0.1", guest.port, 1.0, 0.05)
        assert result.outcome == health.PROBE_SILENT
    await wait_until(lambda: guest.open_connections == 0)


async def test_request_that_times_out_closes_the_socket(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    client = make_client(deadline_margin=0.05)
    await client.connect()
    guest.ignore_deadlines = True
    with pytest.raises(RequestTimeout):
        await client.request(proto.DBG_IO_ECHO, echo_after(2000), timeout_ms=50)
    await wait_until(lambda: guest.open_connections == 0)
    assert not client.connected


async def test_fifth_connection_is_turned_away_and_reported_as_rejected(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    held = [await asyncio.open_connection("127.0.0.1", guest.port) for _ in range(4)]
    try:
        await wait_until(lambda: guest.open_connections == 4)
        result = await health.probe("127.0.0.1", guest.port, 1.0, 1.0)
        assert result.outcome == health.PROBE_CLOSED
        with pytest.raises(GuestUnavailable) as caught:
            await make_client().connect()
        assert caught.value.state == health.STATE_REJECTED
    finally:
        for _reader, writer in held:
            writer.close()
    await wait_until(lambda: guest.open_connections == 0)


# -- the cap before SYS_AUTH, the ui stall and busy workers --------------


async def test_frame_above_64_bytes_before_auth_closes_the_connection(
    guest: FakeGuest,
) -> None:
    reader, writer = await asyncio.open_connection("127.0.0.1", guest.port)
    try:
        hello = pack_hello_request(bytes(16), proto.MAX_PAYLOAD)
        writer.write(
            proto.HEADER.pack(
                proto.MAGIC, 1, proto.KIND_REQUEST, proto.SYS_HELLO, 0, 0, 1, 0, 24
            )
            + hello
        )
        answer = await reader.readexactly(proto.HEADER_SIZE + 48)
        assert answer[:4] == proto.MAGIC
        # The SYS_HELLO response names a cap of 64 KiB, which does not apply
        # yet: a header that announces 65 bytes ends the connection.
        writer.write(
            proto.HEADER.pack(
                proto.MAGIC, 1, proto.KIND_REQUEST, proto.SYS_PING, 0, 0, 2, 0, 65
            )
        )
        with pytest.raises(ConnectionResetError):
            await reader.read()
    finally:
        writer.close()


async def test_pulse_hold_of_the_fake_daemon_makes_a_ui_stall(
    client: GuestClient, guest: FakeGuest
) -> None:
    events: list[Frame] = []
    client.on_event = events.append
    await client.subscribe(proto.EVMASK_UI_STALL)
    assert await client.request(proto.DBG_PULSE_HOLD, pack_u32(2000)) == b""
    assert not client.ui_stalled
    await wait_until(lambda: len(events) == 1, timeout=3.0)
    assert client.ui_stalled
    with pytest.raises(GuestError) as caught:
        await client.request(proto.DBG_UI_ECHO, echo_after(0))
    assert caught.value.status == proto.E_UI_STALLED
    report = await health.check(client)
    assert report.state == health.STATE_UI_STALLED
    await wait_until(lambda: len(events) == 2, timeout=3.0)
    assert not client.ui_stalled
    assert [struct.unpack("<II", event.payload)[0] for event in events] == [1, 0]


async def test_worker_busy_after_a_timeout_is_not_a_stall(
    client: GuestClient, guest: FakeGuest
) -> None:
    with pytest.raises(GuestError) as caught:
        await client.request(proto.DBG_UI_ECHO, echo_after(600), timeout_ms=50)
    assert caught.value.status == proto.E_TIMEOUT
    with pytest.raises(GuestError) as caught:
        await client.request(proto.DBG_UI_ECHO, echo_after(0))
    assert caught.value.status == proto.E_BUSY
    assert not client.ui_stalled
    report = await health.check(client)
    assert report.state == health.STATE_OK
    assert "ui worker" in report.detail
    assert report.health is not None
    assert report.health["flags"] == proto.HEALTH_UI_BUSY
    # The io worker is not affected.
    assert await client.request(proto.DBG_IO_ECHO, echo_after(0, b"io")) == b"io"


async def test_big_response_of_the_fake_daemon_is_reassembled(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    client = make_client(max_payload=proto.MIN_PAYLOAD)
    size = 10 * proto.MIN_PAYLOAD + 7
    data = await client.request(proto.DBG_BIG, pack_u32(size))
    assert data == bytes(index % 251 for index in range(size))
    with pytest.raises(GuestError) as caught:
        await client.request(proto.DBG_BIG, pack_u32(guest.max_response + 1))
    assert caught.value.status == proto.E_TOO_LARGE


async def test_client_reconnects_to_the_next_worker_after_dbg_exit(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    guest.restart_delay = 1.0
    client = make_client(backoff_initial=0.0, backoff_max=0.0)
    assert await client.request(proto.DBG_EXIT, pack_u32(7)) == b""
    await wait_until(lambda: not client.connected)
    # While no worker listens the connection is refused.
    with pytest.raises(GuestUnavailable) as caught:
        await client.connect()
    assert caught.value.state == health.STATE_WORKER_DOWN
    await wait_until(lambda: guest.restarts == 1, timeout=5.0)
    report = await client.health()
    assert (report["restarts"], report["last_exit"], report["sessions"]) == (1, 7, 1)
    assert client.reconnects == 1


# -- request ids -------------------------------------------------------


async def test_req_id_is_never_zero_and_wraps(client: GuestClient) -> None:
    client._req_id = 0xFFFFFFFE
    assert client._next_req_id({}) == 0xFFFFFFFF
    assert client._next_req_id({}) == 1


async def test_req_id_skips_ids_that_still_wait(client: GuestClient) -> None:
    waiting: asyncio.Future[Frame] = asyncio.get_running_loop().create_future()
    client._req_id = 4
    assert client._next_req_id({5: waiting, 6: waiting}) == 7
    waiting.cancel()


async def test_req_ids_on_the_wire_are_distinct_and_not_zero(
    client: GuestClient, guest: FakeGuest
) -> None:
    await asyncio.gather(*(client.ping() for _ in range(20)))
    req_ids = [req_id for _cmd_id, req_id in guest.requests]
    assert len(set(req_ids)) == len(req_ids) == 22
    assert 0 not in req_ids


# -- events and FLAG_UI_STALLED ----------------------------------------


async def test_events_are_delivered_to_the_callback(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    events: list[Frame] = []
    client = make_client(on_event=events.append)
    assert await client.subscribe(proto.EVMASK_UI_STALL) == proto.EVMASK_UI_STALL
    guest.set_ui_stalled(True)
    guest.set_ui_stalled(False)
    await wait_until(lambda: len(events) == 2)
    begin, end = events
    assert (begin.kind, begin.cmd_id, begin.req_id) == (
        proto.KIND_EVENT,
        proto.EVT_UI_STALL,
        0,
    )
    stalled, stall_ms = struct.unpack("<II", begin.payload)
    assert stalled == 1
    assert stall_ms >= 1000
    assert begin.ui_stalled
    assert struct.unpack("<II", end.payload) == (0, 0)
    assert not end.ui_stalled


async def test_event_callback_may_be_a_coroutine_function(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    seen: list[int] = []

    async def on_event(frame: Frame) -> None:
        await asyncio.sleep(0)
        seen.append(frame.cmd_id)

    client = make_client(on_event=on_event)
    await client.subscribe(proto.EVMASK_UI_STALL)
    guest.set_ui_stalled(True)
    await wait_until(lambda: seen == [proto.EVT_UI_STALL])


async def test_event_mask_is_sent_again_after_a_reconnect(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    events: list[Frame] = []
    client = make_client(on_event=events.append)
    await client.subscribe(proto.EVMASK_UI_STALL)
    guest.drop_session()
    await wait_until(lambda: not client.connected)
    assert await client.ping(b"reconnect") == b"reconnect"
    assert client.reconnects == 1
    guest.set_ui_stalled(True)
    await wait_until(lambda: len(events) == 1)
    assert events[0].cmd_id == proto.EVT_UI_STALL
    subscribes = [cmd_id for cmd_id, _req_id in guest.requests].count(
        proto.SYS_SUBSCRIBE
    )
    assert subscribes == 2


async def test_no_event_without_a_subscription(
    make_client: ClientFactory, guest: FakeGuest
) -> None:
    events: list[Frame] = []
    client = make_client(on_event=events.append)
    await client.connect()
    guest.set_ui_stalled(True)
    assert await client.ping(b"x") == b"x"
    assert events == []


async def test_failing_event_callback_does_not_end_the_session(
    make_client: ClientFactory, guest: FakeGuest, caplog: pytest.LogCaptureFixture
) -> None:
    def on_event(frame: Frame) -> None:
        raise RuntimeError("callback failed on purpose")

    client = make_client(on_event=on_event)
    await client.subscribe(proto.EVMASK_UI_STALL)
    guest.set_ui_stalled(True)
    assert await client.ping(b"alive") == b"alive"
    assert client.connected
    assert "event callback failed" in caplog.text


async def test_ui_stalled_flag_follows_every_response(
    client: GuestClient, guest: FakeGuest
) -> None:
    await client.ping()
    assert client.ui_stalled is False
    guest.set_ui_stalled(True)
    await client.ping()
    assert client.ui_stalled is True
    report = await client.health()
    assert isinstance(report["ui_stall_ms"], int)
    assert report["ui_stall_ms"] >= 1000
    assert report["flag_names"] == ["HEALTH_UI_STALLED"]
    guest.set_ui_stalled(False)
    await client.ping()
    assert client.ui_stalled is False


async def test_ui_stalled_flag_follows_error_responses(
    client: GuestClient, guest: FakeGuest
) -> None:
    await client.connect()
    guest.set_ui_stalled(True)
    with pytest.raises(GuestError) as caught:
        await client.request(proto.DBG_UI_ECHO, echo_after(0, b"x"))
    assert caught.value.status == proto.E_UI_STALLED
    assert client.ui_stalled is True


async def test_ui_stalled_flag_follows_events(
    client: GuestClient, guest: FakeGuest
) -> None:
    await client.subscribe(proto.EVMASK_UI_STALL)
    guest.set_ui_stalled(True)
    await wait_until(lambda: client.ui_stalled)
    guest.set_ui_stalled(False)
    await wait_until(lambda: not client.ui_stalled)


async def test_ui_stalled_flag_is_read_from_the_handshake(
    client: GuestClient, guest: FakeGuest
) -> None:
    guest.set_ui_stalled(True)
    await client.connect()
    assert client.ui_stalled is True


# -- the secret --------------------------------------------------------


async def test_secret_is_not_in_repr_or_logs(
    make_client: ClientFactory, guest: FakeGuest, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    client = make_client()
    await client.ping(b"x")
    guest.drop_session()
    await wait_until(lambda: not client.connected)
    wrong = make_client(secret=b"another-secret-value")
    with pytest.raises(AuthFailed) as caught:
        await wrong.connect()
    text = (
        caplog.text
        + repr(client)
        + repr(wrong)
        + str(caught.value)
        + repr(vars(caught.value))
    )
    assert "session with" in text
    assert guest.secret.decode() not in text
    assert "another-secret-value" not in text
