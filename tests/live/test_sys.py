"""Live tests of the session rules and the SYS commands (docs/PROTOCOL.md).

They need a running daemon; conftest.py names the options. Each test opens
its own connections. The fixture `link` is a new connection, `session` one
that passed SYS_HELLO and SYS_AUTH, `debug_session` a session with a debug
build of the daemon (the tests that use it are skipped with a release
build).
"""

from __future__ import annotations

import asyncio
import struct
import time
from typing import TYPE_CHECKING

import pytest
from conftest import seen_in_this_run
from mcp9x_bridge import auth, fsmsg, health, proto
from mcp9x_bridge.client import (
    ConnectionLost,
    GuestClient,
    GuestUnavailable,
    RequestTimeout,
)
from mcp9x_bridge.errors import GuestError
from mcp9x_bridge.frame import Frame, Reassembler, decode_frame, request
from mcp9x_bridge.text import Cursor, codec_for_codepage

if TYPE_CHECKING:
    from conftest import Link, OpenLink

U32 = struct.Struct("<I")
HEALTH = struct.Struct("<9I")
STALL_EVENT = struct.Struct("<II")

# Frame cap until SYS_AUTH has succeeded (docs/PROTOCOL.md, session rule 6).
PREAUTH_CAP = 64
# Connections that the daemon holds at once (session rule 7).
MAX_CONNECTIONS = 4
# A pulse stamp older than this is a ui stall.
STALL_AGE_MS = 1000
# Exit codes of the worker process that SYS_HEALTH reports as `last_exit`
# (src/daemon/mcp9x.h): ended by the supervisor for a stuck net thread, and
# ended by an unhandled exception.
EXIT_HUNG = 80
EXIT_FAULT = 81

# No namespace of PLAN.md section 5.3 has the high byte 0x7F.
UNKNOWN_OPCODE = 0x7F7F
# A SYS opcode below the DBG_* range that no command has.
UNKNOWN_SYS_OPCODE = 0x00EE


def ping_payload(size: int) -> bytes:
    return bytes(index * 7 % 251 for index in range(size))


def big_payload(size: int) -> bytes:
    """The response payload of DBG_BIG for `size`: byte i is i mod 251."""
    period = bytes(range(251))
    return (period * (size // len(period) + 1))[:size]


def echo(delay_ms: int, data: bytes) -> bytes:
    """Request payload of DBG_UI_ECHO and DBG_IO_ECHO."""
    return U32.pack(delay_ms) + data


def wait_until_served(open_link: OpenLink, seconds: float) -> bool:
    """Opens connections until the daemon answers SYS_HELLO on one of them."""
    deadline = time.monotonic() + seconds
    while True:
        link = open_link()
        try:
            if link.say_hello().status == proto.OK:
                return True
        except OSError:
            # Closed by the daemon: it still holds four connections.
            pass
        finally:
            link.close()
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.05)


def frames_of(data: bytes) -> list[Frame]:
    """Decodes the whole frames at the start of `data`."""
    frames = []
    while len(data) >= proto.HEADER_SIZE:
        (length,) = U32.unpack_from(data, proto.HEADER_SIZE - U32.size)
        end = proto.HEADER_SIZE + length
        frames.append(decode_frame(data[:end]))
        data = data[end:]
    return frames


# -- SYS_HELLO and SYS_AUTH --------------------------------------------


def test_hello_response_has_sane_fields(link: Link) -> None:
    frame = link.say_hello()
    assert frame.status == proto.OK
    assert not frame.more
    assert len(frame.payload) == link.HELLO_RESPONSE.size == 48
    hello = link.hello
    assert hello is not None
    assert hello.version == proto.PROTO_VERSION
    assert hello.platform in (1, 2)
    if hello.platform == 1:
        assert hello.os_major == 4
        assert hello.os_minor in (0, 10, 90)
        assert hello.caps & proto.CAP_WIN9X
    else:
        assert not hello.caps & proto.CAP_WIN9X
    assert hello.os_build > 0
    assert codec_for_codepage(hello.ansi_cp)
    assert codec_for_codepage(hello.oem_cp)
    assert hello.daemon_version > 0
    assert proto.MIN_PAYLOAD <= hello.max_payload <= proto.MAX_PAYLOAD
    assert hello.max_response >= hello.max_payload
    known_classes = (
        proto.W_PORT
        | proto.W_PHYSMEM
        | proto.W_SECTOR
        | proto.W_PROCMEM
        | proto.W_GENERAL
    )
    assert hello.write_classes & ~known_classes == 0
    assert hello.reserved == 0
    assert len(hello.nonce) == proto.NONCE_SIZE


def test_hello_frame_cap_is_the_smaller_of_both_sides(link: Link) -> None:
    frame = link.say_hello(max_payload=proto.MIN_PAYLOAD)
    assert frame.status == proto.OK
    assert link.hello is not None
    assert link.hello.max_payload == proto.MIN_PAYLOAD


def test_hello_nonce_differs_between_connections(open_link: OpenLink) -> None:
    first = open_link()
    first.say_hello()
    second = open_link()
    second.say_hello()
    assert first.hello is not None
    assert second.hello is not None
    assert first.hello.nonce != second.hello.nonce


def test_hello_without_common_version_is_unsupported_and_closes(link: Link) -> None:
    version = proto.PROTO_VERSION + 1
    frame = link.say_hello(ver_min=version, ver_max=version)
    assert frame.status == proto.E_UNSUPPORTED
    assert frame.payload == b""
    assert link.read_until_closed() == b""


def test_malformed_hello_is_bad_args_and_closes(link: Link) -> None:
    payload = link.HELLO_REQUEST.pack(1, 1, 0, proto.MAX_PAYLOAD, auth.new_nonce())
    frame = link.call(proto.SYS_HELLO, payload[:-1])
    assert frame.status == proto.E_BAD_ARGS
    assert frame.payload == b""
    assert link.read_until_closed() == b""


def test_auth_proof_of_the_daemon_verifies(link: Link, secret: bytes) -> None:
    assert link.say_hello().status == proto.OK
    assert link.hello is not None
    answer = link.send_auth(secret)
    assert answer.status == proto.OK
    assert len(answer.payload) == proto.MAC_SIZE == 32
    assert answer.payload == auth.server_proof(
        secret, link.client_nonce, link.hello.nonce
    )


def test_wrong_secret_is_answered_e_auth_and_the_connection_is_closed(
    link: Link, secret: bytes
) -> None:
    assert link.say_hello().status == proto.OK
    answer = link.send_auth(secret + b"-wrong")
    assert answer.status == proto.E_AUTH
    assert answer.payload == b""
    assert link.read_until_closed() == b""


def test_command_before_auth_is_answered_e_auth(link: Link, secret: bytes) -> None:
    assert link.say_hello().status == proto.OK
    for cmd_id, payload in (
        (proto.SYS_PING, b"early"),
        (proto.SYS_HEALTH, b""),
        (proto.SYS_SYSINFO, b""),
    ):
        answer = link.call(cmd_id, payload)
        assert answer.status == proto.E_AUTH, answer.describe()
        assert answer.payload == b""
    # The connection stays open: SYS_AUTH still succeeds on it.
    assert link.send_auth(secret).status == proto.OK
    assert link.call(proto.SYS_PING, b"now").payload == b"now"


def test_payload_of_64_bytes_before_auth_is_accepted(link: Link, secret: bytes) -> None:
    assert link.say_hello().status == proto.OK
    answer = link.call(proto.SYS_PING, ping_payload(PREAUTH_CAP))
    assert answer.status == proto.E_AUTH
    assert answer.payload == b""
    assert link.send_auth(secret).status == proto.OK


def test_payload_len_above_64_before_auth_closes_the_connection(link: Link) -> None:
    assert link.say_hello().status == proto.OK
    assert link.hello is not None
    # The cap of the SYS_HELLO response applies only after SYS_AUTH.
    assert link.hello.max_payload > PREAUTH_CAP
    link.send(mutated_header(link, payload_len=PREAUTH_CAP + 1))
    assert link.read_until_closed() == b""


def test_first_frame_above_64_bytes_closes_without_an_answer(link: Link) -> None:
    link.send(mutated_header(link, cmd_id=proto.SYS_HELLO, payload_len=PREAUTH_CAP + 1))
    assert link.read_until_closed() == b""


def guest_tick(session: Link) -> int:
    """The tick count of the guest in milliseconds, from SYS_HEALTH."""
    return HEALTH.unpack(session.call(proto.SYS_HEALTH).payload)[7]


def test_connection_without_auth_is_closed_at_the_handshake_limit(
    open_link: OpenLink, session: Link, handshake_limit: float
) -> None:
    # The daemon counts the limit with the clock of the guest, and an
    # emulated guest can run slower than the host: the tick count of the
    # Windows 98 SE test VM advances at 0.7 to 0.8 of the host's time
    # (docs/TESTING.md). The wait is therefore measured with the tick count
    # of the guest; the host time only bounds it.
    for last_attempt in (False, True):
        tick_before = guest_tick(session)
        silent = open_link()
        greeted = open_link()
        assert greeted.say_hello().status == proto.OK
        # One connection sent nothing, the other stopped after SYS_HELLO.
        try:
            assert silent.read_until_closed(handshake_limit * 3.0) == b""
        except pytest.fail.Exception:
            # The time of the close is not known when its reset was lost.
            # In the second attempt the guest has the address of the host.
            if last_attempt or not silent.reset_was_lost():
                raise
            seen_in_this_run("the reset of the first connection was lost")
            continue
        break
    waited = ((guest_tick(session) - tick_before) & 0xFFFFFFFF) / 1000.0
    assert greeted.read_until_closed(3.0) == b""
    assert handshake_limit - 0.5 <= waited <= handshake_limit + 3.0
    # The limit does not apply to the session, which is older than both.
    assert session.call(proto.SYS_PING, b"still open").payload == b"still open"


def test_every_connection_of_a_long_series_is_answered(open_link: OpenLink) -> None:
    """Each of 3000 connections gets its answer to SYS_HELLO.

    The net thread reads the tick count once in a pass, before its
    accepts, and again at each accept. When the count changes between the
    two, the age of the connection is below zero in that pass. A daemon
    that compares this age with the handshake limit as an unsigned value
    closes the connection before it reads the SYS_HELLO: 2 of 4000
    connections on Windows 95 retail (docs/TESTING.md).
    """
    closed = []
    for number in range(3000):
        link = open_link()
        try:
            assert link.say_hello().status == proto.OK
        except OSError:
            closed.append(number)
        link.close()
    assert closed == []


# -- frames that close the connection ----------------------------------


def test_first_frame_other_than_hello_closes_the_connection(link: Link) -> None:
    link.send_request(proto.SYS_PING, b"too early")
    received = link.read_until_closed()
    # The protocol does not say whether an answer precedes the close; an
    # answer, if there is one, must not be a success.
    for frame in frames_of(received):
        assert frame.status != proto.OK, frame.describe()


def test_bad_magic_as_first_frame_closes_without_an_answer(link: Link) -> None:
    link.send(b"XC9X" + request(proto.SYS_HELLO, 1, bytes(24)).encode()[4:])
    assert link.read_until_closed() == b""


def mutated_header(session: Link, **fields: int) -> bytes:
    """A SYS_PING request header of `session` with some fields replaced."""
    values = {
        "version": proto.PROTO_VERSION,
        "kind": proto.KIND_REQUEST,
        "cmd_id": proto.SYS_PING,
        "flags": 0,
        "status": 0,
        "req_id": session.next_req_id(),
        "timeout_ms": 0,
        "payload_len": 0,
    }
    values.update(fields)
    return proto.HEADER.pack(proto.MAGIC, *values.values())


def test_bad_magic_closes_without_an_answer(session: Link) -> None:
    header = mutated_header(session)
    session.send(b"MC9Y" + header[4:])
    assert session.read_until_closed() == b""


def test_wrong_version_closes_without_an_answer(session: Link) -> None:
    session.send(mutated_header(session, version=proto.PROTO_VERSION + 1))
    assert session.read_until_closed() == b""


@pytest.mark.parametrize("kind", [proto.KIND_RESPONSE, proto.KIND_EVENT, 0, 0x7F])
def test_kind_other_than_request_closes_without_an_answer(
    session: Link, kind: int
) -> None:
    session.send(mutated_header(session, kind=kind))
    assert session.read_until_closed() == b""


def test_req_id_zero_closes_without_an_answer(session: Link) -> None:
    session.send(mutated_header(session, req_id=0))
    assert session.read_until_closed() == b""


def test_payload_len_above_the_cap_closes_the_connection(session: Link) -> None:
    assert session.hello is not None
    # Only the header is sent: the daemon checks the length before it reads
    # or allocates the payload (PLAN.md section 5.2).
    session.send(mutated_header(session, payload_len=session.hello.max_payload + 1))
    assert session.read_until_closed() == b""


def test_payload_len_above_a_negotiated_smaller_cap_closes_the_connection(
    link: Link, secret: bytes
) -> None:
    hello = link.login(secret, max_payload=proto.MIN_PAYLOAD)
    assert hello.max_payload == proto.MIN_PAYLOAD
    data = ping_payload(proto.MIN_PAYLOAD)
    assert link.call(proto.SYS_PING, data).payload == data
    link.send(mutated_header(link, payload_len=proto.MIN_PAYLOAD + 1))
    assert link.read_until_closed() == b""


# -- SYS_PING ----------------------------------------------------------


@pytest.mark.parametrize(
    "data", [b"", b"\x00", b"\xa5"], ids=["empty", "zero-byte", "one-byte"]
)
def test_ping_returns_a_small_payload(session: Link, data: bytes) -> None:
    answer = session.call(proto.SYS_PING, data)
    assert answer.status == proto.OK
    assert answer.payload == data
    assert not answer.more


def test_ping_returns_a_payload_of_the_frame_cap(session: Link) -> None:
    assert session.hello is not None
    data = ping_payload(session.hello.max_payload)
    answer = session.call(proto.SYS_PING, data)
    assert answer.status == proto.OK
    # A response that fits one frame has no FLAG_MORE and no length prefix.
    assert not answer.more
    assert answer.payload == data
    # The session works after the largest frame.
    assert session.call(proto.SYS_PING, b"after").payload == b"after"


def test_fifty_pipelined_pings_are_all_answered(session: Link) -> None:
    payloads = {}
    batch = bytearray()
    for index in range(50):
        req_id = session.next_req_id()
        payloads[req_id] = f"ping {index:02d} ".encode() * (index + 1)
        batch += request(proto.SYS_PING, req_id, payloads[req_id]).encode()
    session.send(bytes(batch))

    joiner = Reassembler()
    answers = {}
    while len(answers) < len(payloads):
        whole = joiner.add(session.recv_frame())
        if whole is None or whole.kind == proto.KIND_EVENT:
            continue
        assert whole.kind == proto.KIND_RESPONSE
        assert whole.cmd_id == proto.SYS_PING
        assert whole.status == proto.OK
        assert whole.req_id not in answers, "one request answered twice"
        answers[whole.req_id] = whole.payload
    assert answers == payloads


# -- SYS_HEALTH and SYS_SYSINFO ----------------------------------------


def test_health_response_has_sane_fields(session: Link) -> None:
    answer = session.call(proto.SYS_HEALTH)
    assert answer.status == proto.OK
    assert len(answer.payload) == HEALTH.size == 36
    (
        uptime_ms,
        ui_stall_ms,
        jobs_pending,
        jobs_abandoned,
        _restarts,
        flags,
        sessions,
        _tick,
        _last_exit,
    ) = HEALTH.unpack(answer.payload)
    assert uptime_ms > 0
    assert sessions >= 1
    assert jobs_pending < 1000
    assert jobs_abandoned < 1000
    known_flags = (
        proto.HEALTH_UI_STALLED
        | proto.HEALTH_UI_BUSY
        | proto.HEALTH_IO_BUSY
        | proto.HEALTH_EXEC_FULL
        | proto.HEALTH_DRIVER_SKIPPED
        | proto.HEALTH_DRIVER_DAMAGED
        | proto.HEALTH_DRIVER_FAILED
    )
    assert flags & ~known_flags == 0
    # The three reports of a ui stall agree with each other.
    stalled = bool(flags & proto.HEALTH_UI_STALLED)
    assert (ui_stall_ms > 0) == stalled
    assert answer.ui_stalled == stalled
    if stalled:
        assert ui_stall_ms >= 1000


def test_health_uptime_does_not_go_back(session: Link) -> None:
    first = HEALTH.unpack(session.call(proto.SYS_HEALTH).payload)
    second = HEALTH.unpack(session.call(proto.SYS_HEALTH).payload)
    assert second[0] >= first[0]
    # The same session: the count of sessions has not changed.
    assert second[6] == first[6]


def test_health_counts_the_authenticated_sessions(
    open_link: OpenLink, secret: bytes
) -> None:
    first = open_link()
    first.login(secret)
    before = HEALTH.unpack(first.call(proto.SYS_HEALTH).payload)[6]
    second = open_link()
    second.login(secret)
    after = HEALTH.unpack(second.call(proto.SYS_HEALTH).payload)[6]
    assert after == before + 1


def test_sysinfo_response_has_sane_fields(session: Link) -> None:
    hello = session.hello
    assert hello is not None
    answer = session.call(proto.SYS_SYSINFO)
    assert answer.status == proto.OK
    cursor = Cursor(answer.payload)
    platform, os_major, os_minor, os_build, ansi_cp, oem_cp = (
        cursor.u32() for _ in range(6)
    )
    processor_type, processors, mem_total_kb, page_size = (
        cursor.u32() for _ in range(4)
    )
    codec = codec_for_codepage(ansi_cp)
    csd = cursor.str_bytes().decode(codec)
    computer = cursor.str_bytes().decode(codec)
    windows_dir = cursor.str_bytes().decode(codec)
    system_dir = cursor.str_bytes().decode(codec)
    exe_path = cursor.str_bytes().decode(codec)
    cursor.expect_end()

    # The same values as in the SYS_HELLO response.
    assert (platform, os_major, os_minor, os_build) == (
        hello.platform,
        hello.os_major,
        hello.os_minor,
        hello.os_build,
    )
    assert (ansi_cp, oem_cp) == (hello.ansi_cp, hello.oem_cp)
    assert processor_type > 0
    assert 1 <= processors <= 64
    assert mem_total_kb >= 1024
    assert page_size == 4096
    assert "\x00" not in csd + computer + windows_dir + system_dir + exe_path
    assert computer
    assert len(windows_dir) >= 3
    assert windows_dir[1:3] == ":\\"
    assert system_dir.upper().startswith(windows_dir.upper())
    assert exe_path.upper().endswith(".EXE")


# -- SYS_CANCEL, SYS_SUBSCRIBE, unknown opcodes ------------------------


def test_cancel_of_an_unknown_id_reports_not_found(session: Link) -> None:
    answer = session.call(proto.SYS_CANCEL, U32.pack(0x7FFFFFF0))
    assert answer.status == proto.OK
    assert answer.payload == U32.pack(0)


def test_subscribe_returns_the_mask(session: Link) -> None:
    answer = session.call(proto.SYS_SUBSCRIBE, U32.pack(proto.EVMASK_UI_STALL))
    assert answer.status == proto.OK
    assert answer.payload == U32.pack(proto.EVMASK_UI_STALL)
    answer = session.call(proto.SYS_SUBSCRIBE, U32.pack(0))
    assert answer.payload == U32.pack(0)


@pytest.mark.parametrize("cmd_id", [UNKNOWN_OPCODE, UNKNOWN_SYS_OPCODE])
def test_unknown_opcode_is_answered_e_unsupported(session: Link, cmd_id: int) -> None:
    answer = session.call(cmd_id, b"payload of an unknown command")
    assert answer.status == proto.E_UNSUPPORTED
    assert answer.payload == b""
    # The session goes on.
    assert session.call(proto.SYS_PING, b"next").payload == b"next"


# -- the mode hard of SYS_RESET ------------------------------------------
#
# No test sends a request that the daemon can accept: it would reset the
# guest. tools/hardreset_run.py makes the resets.


@pytest.mark.parametrize(
    "payload",
    [
        U32.pack(proto.RESET_HARD),
        struct.pack("<IBB", proto.RESET_HARD, 0, 0),
        struct.pack("<IB8x", proto.RESET_HARD, 1),
    ],
    ids=["no force byte", "one byte more", "eight bytes more"],
)
def test_a_hard_reset_request_of_a_wrong_length_is_refused(
    session: Link, payload: bytes
) -> None:
    answer = session.call(proto.SYS_RESET, payload)
    assert answer.status == proto.E_BAD_ARGS
    assert answer.payload == b""
    # The guest runs on, and the same daemon answers.
    time.sleep(1.5)
    assert session.call(proto.SYS_PING, b"still here").payload == b"still here"


def test_a_hard_reset_without_the_driver_is_refused(session: Link) -> None:
    assert session.hello is not None
    if session.hello.caps & proto.CAP_HARD_RESET:
        pytest.skip("the daemon has the driver: the request would reset the guest")
    answer = session.call(proto.SYS_RESET, struct.pack("<IB", proto.RESET_HARD, 0))
    if session.hello.write_classes & proto.W_GENERAL:
        assert answer.status == proto.E_UNSUPPORTED
    else:
        assert answer.status == proto.E_DENIED
    time.sleep(1.5)
    assert session.call(proto.SYS_PING, b"still here").payload == b"still here"


# -- one session -------------------------------------------------------


def test_second_authenticated_connection_replaces_the_first(
    open_link: OpenLink, secret: bytes
) -> None:
    first = open_link()
    first.login(secret)
    assert first.call(proto.SYS_PING, b"first").payload == b"first"
    second = open_link()
    second.login(secret)
    # The daemon closes the old connection without a frame.
    assert first.read_until_closed() == b""
    assert second.call(proto.SYS_PING, b"second").payload == b"second"


def test_connection_without_auth_does_not_replace_the_session(
    open_link: OpenLink, session: Link
) -> None:
    # The health probe of the bridge depends on this: a second connection
    # gets its SYS_HELLO answered while a session is open, and the session
    # stays.
    probe = open_link()
    assert probe.say_hello().status == proto.OK
    assert probe.call(proto.SYS_PING, b"x").status == proto.E_AUTH
    probe.close()
    assert session.call(proto.SYS_PING, b"still open").payload == b"still open"


def test_connection_with_wrong_secret_does_not_replace_the_session(
    open_link: OpenLink, session: Link, secret: bytes
) -> None:
    intruder = open_link()
    assert intruder.say_hello().status == proto.OK
    assert intruder.send_auth(secret + b"-wrong").status == proto.E_AUTH
    intruder.close()
    assert session.call(proto.SYS_PING, b"still open").payload == b"still open"


def test_fifth_connection_is_closed_at_once(open_link: OpenLink, secret: bytes) -> None:
    held: list[Link] = []
    try:
        for _ in range(MAX_CONNECTIONS):
            link = open_link()
            # The answer shows that the daemon holds this connection.
            assert link.say_hello().status == proto.OK
            held.append(link)
        extra = open_link()
        assert extra.read_until_closed() == b""
        # The four connections are still served.
        assert held[0].send_auth(secret).status == proto.OK
        assert held[0].call(proto.SYS_PING, b"held").payload == b"held"
    finally:
        for link in held:
            link.close()
        # The next test needs a daemon that has seen these closes, also
        # when this test has failed: wait until a new connection is served.
        served = wait_until_served(open_link, 5.0)
    assert served, "no connection served after the four were closed"


# -- debug commands: large responses, the ui stall, busy workers --------


def test_response_above_the_cap_arrives_in_several_frames(
    open_link: OpenLink, secret: bytes
) -> None:
    link = open_link()
    hello = link.login(secret, max_payload=proto.MIN_PAYLOAD)
    if not hello.caps & proto.CAP_DEBUG:
        pytest.skip("the daemon is not a debug build (no CAP_DEBUG)")
    cap = hello.max_payload
    for size in (0, cap, cap + 1, 5 * cap + 123):
        req_id = link.send_request(proto.DBG_BIG, U32.pack(size))
        frames = link.recv_whole_response(req_id)
        for frame in frames:
            assert frame.cmd_id == proto.DBG_BIG, frame.describe()
            assert frame.status == proto.OK, frame.describe()
            assert len(frame.payload) <= cap, frame.describe()
        body = b"".join(frame.payload for frame in frames)
        if size <= cap:
            # A response that fits one frame has no length prefix.
            assert len(frames) == 1
            assert body == big_payload(size)
        else:
            assert len(frames) >= 2
            assert U32.unpack_from(body)[0] == size
            assert body[U32.size :] == big_payload(size)
    assert link.call(proto.SYS_PING, b"after").payload == b"after"


def test_large_responses_arrive_whole(debug_session: Link) -> None:
    hello = debug_session.hello
    assert hello is not None
    cap = hello.max_payload
    # One byte above the cap, a few frames, and the largest response.
    for size in (cap + 1, 200_000, hello.max_response):
        req_id = debug_session.send_request(proto.DBG_BIG, U32.pack(size))
        frames = debug_session.recv_whole_response(req_id)
        assert len(frames) >= 2
        for frame in frames:
            assert frame.status == proto.OK, frame.describe()
            assert len(frame.payload) <= cap, frame.describe()
        body = b"".join(frame.payload for frame in frames)
        assert U32.unpack_from(body)[0] == size
        assert body[U32.size :] == big_payload(size)
    assert debug_session.call(proto.SYS_PING, b"after").payload == b"after"


def test_response_above_max_response_is_answered_e_too_large(
    debug_session: Link,
) -> None:
    assert debug_session.hello is not None
    size = debug_session.hello.max_response + 1
    answer = debug_session.call(proto.DBG_BIG, U32.pack(size))
    assert answer.status == proto.E_TOO_LARGE
    assert answer.payload == b""
    assert not answer.more
    assert debug_session.call(proto.SYS_PING, b"after").payload == b"after"


def test_pulse_hold_gives_a_ui_stall(debug_session: Link) -> None:
    session = debug_session
    mask = U32.pack(proto.EVMASK_UI_STALL)
    assert session.call(proto.SYS_SUBSCRIBE, mask).payload == mask
    answer = session.call(proto.DBG_PULSE_HOLD, U32.pack(3000))
    assert answer.status == proto.OK
    assert answer.payload == b""

    # The stall begins when the stamp of the pulse thread is a second old.
    begin = session.recv_event(proto.EVT_UI_STALL)
    stalled, stall_ms = STALL_EVENT.unpack(begin.payload)
    assert stalled == 1
    assert stall_ms >= STALL_AGE_MS
    assert begin.ui_stalled

    # During the stall every response has the flag, a ui command is refused
    # at once and an io command runs.
    ping = session.call(proto.SYS_PING, b"stalled")
    assert ping.payload == b"stalled"
    assert ping.ui_stalled
    answer = session.call(proto.SYS_HEALTH)
    report = HEALTH.unpack(answer.payload)
    assert answer.ui_stalled
    assert report[5] & proto.HEALTH_UI_STALLED
    assert report[1] >= STALL_AGE_MS
    refused = session.call(proto.DBG_UI_ECHO, echo(0, b"ui"))
    assert refused.status == proto.E_UI_STALLED
    assert refused.payload == b""
    assert refused.ui_stalled
    served = session.call(proto.DBG_IO_ECHO, echo(0, b"io"))
    assert served.status == proto.OK
    assert served.payload == b"io"
    assert served.ui_stalled

    end = session.recv_event(proto.EVT_UI_STALL)
    stalled, stall_ms = STALL_EVENT.unpack(end.payload)
    assert stalled == 0
    assert stall_ms <= STALL_AGE_MS
    assert not end.ui_stalled
    ping = session.call(proto.SYS_PING, b"running")
    assert not ping.ui_stalled
    report = HEALTH.unpack(session.call(proto.SYS_HEALTH).payload)
    assert not report[5] & proto.HEALTH_UI_STALLED
    assert report[1] == 0
    served = session.call(proto.DBG_UI_ECHO, echo(0, b"ui"))
    assert served.status == proto.OK
    assert served.payload == b"ui"


@pytest.mark.parametrize(
    ("cmd_id", "busy_flag", "other_cmd_id"),
    [
        (proto.DBG_UI_ECHO, proto.HEALTH_UI_BUSY, proto.DBG_IO_ECHO),
        (proto.DBG_IO_ECHO, proto.HEALTH_IO_BUSY, proto.DBG_UI_ECHO),
    ],
    ids=["ui", "io"],
)
def test_request_past_its_deadline_times_out_and_occupies_the_worker(
    debug_session: Link, cmd_id: int, busy_flag: int, other_cmd_id: int
) -> None:
    session = debug_session
    started = time.monotonic()
    late = session.call(cmd_id, echo(2000, b"late"), timeout_ms=300)
    waited = time.monotonic() - started
    assert late.status == proto.E_TIMEOUT
    assert late.payload == b""
    # A slow request is not a ui stall.
    assert not late.ui_stalled
    # The answer comes at the deadline of the request, before the worker
    # returns from it.
    assert 0.2 <= waited < 1.5

    # Until the worker returns, its commands are refused and SYS_HEALTH
    # names the worker; nothing reports a stall.
    busy = session.call(cmd_id, echo(0, b"next"))
    assert busy.status == proto.E_BUSY
    assert busy.payload == b""
    assert not busy.ui_stalled
    report = HEALTH.unpack(session.call(proto.SYS_HEALTH).payload)
    assert report[5] & busy_flag
    assert not report[5] & proto.HEALTH_UI_STALLED
    assert report[1] == 0
    assert report[3] >= 1
    # The other worker is free.
    served = session.call(other_cmd_id, echo(0, b"other"))
    assert served.status == proto.OK
    assert served.payload == b"other"

    # The worker returns from the slow request and is free again.
    assert session.wait_until_idle(session.timeout)
    again = session.call(cmd_id, echo(0, b"again"))
    assert again.status == proto.OK
    assert again.payload == b"again"


def test_cancel_answers_the_pending_request_with_e_cancelled(
    debug_session: Link,
) -> None:
    session = debug_session
    target = session.send_request(proto.DBG_IO_ECHO, echo(1000, b"never"))
    cancel = session.send_request(proto.SYS_CANCEL, U32.pack(target))
    answers: dict[int, Frame] = {}
    while len(answers) < 2:
        frame = session.recv_frame()
        if frame.kind == proto.KIND_EVENT:
            continue
        assert frame.req_id in (target, cancel), frame.describe()
        assert frame.req_id not in answers, "one request answered twice"
        answers[frame.req_id] = frame
    assert answers[target].cmd_id == proto.DBG_IO_ECHO
    assert answers[target].status == proto.E_CANCELLED
    assert answers[target].payload == b""
    assert answers[cancel].status == proto.OK
    assert answers[cancel].payload == U32.pack(1)
    # The request is not pending any more.
    assert session.call(proto.SYS_CANCEL, U32.pack(target)).payload == U32.pack(0)


# -- the end of the worker process and its restart ----------------------


def number(report: dict[str, object], field: str) -> int:
    """An integer field of a parsed SYS_HEALTH response."""
    value = report[field]
    assert isinstance(value, int), field
    return value


async def health_of_the_next_worker(
    client: GuestClient, seconds: float
) -> dict[str, object]:
    """Connects again, with new attempts for `seconds`; returns SYS_HEALTH."""
    deadline = time.monotonic() + seconds
    while True:
        try:
            await client.connect(force=True)
            return await client.health()
        except (GuestUnavailable, ConnectionLost, RequestTimeout) as exc:
            if time.monotonic() >= deadline:
                pytest.fail(f"no session with the next worker in {seconds:g} s: {exc}")
            await asyncio.sleep(0.25)


async def file_from(client: GuestClient, path: str, offset: int, codec: str) -> str:
    """The text of a file of the guest from `offset` to its end."""
    data = b""
    while True:
        payload = fsmsg.pack_fs_read(path, offset + len(data), 16384, codec)
        size, part = fsmsg.parse_fs_read(await client.request(proto.FS_READ, payload))
        data += part
        if not part or offset + len(data) >= size:
            return data.decode(codec, "replace")


@pytest.mark.parametrize(
    ("cmd_id", "payload", "last_exit"),
    [
        # Not 0 and not 78: after those codes the supervisor starts no worker.
        (proto.DBG_EXIT, U32.pack(42), 42),
        (proto.DBG_CRASH, b"", EXIT_FAULT),
        (proto.DBG_HANG_NET, b"", EXIT_HUNG),
    ],
    ids=["exit", "crash", "hang"],
)
def test_worker_restarts_and_the_bridge_client_reconnects(
    guest_address: tuple[str, int],
    secret: bytes,
    cmd_id: int,
    payload: bytes,
    last_exit: int,
) -> None:
    async def scenario() -> bool:
        host, port = guest_address
        client = GuestClient(
            host,
            port,
            secret,
            connect_timeout=2.0,
            backoff_initial=0.2,
            backoff_max=1.0,
        )
        try:
            info = await client.connect()
            if not info.caps & proto.CAP_DEBUG:
                return False
            before = await client.health()
            codec = info.ansi_codec
            exe = str((await client.sysinfo())["exe_path"])
            log = exe.rpartition("\\")[0] + "\\MCP9X.LOG"
            # A daemon that writes no log (Log=0, and the fake daemon of
            # the bridge tests) has no file there.
            log_start = None
            try:
                stat = await client.request(proto.FS_STAT, fsmsg.pack_path(log, codec))
            except GuestError as error:
                assert error.status == proto.E_WIN32, error
            else:
                log_start = int(str(fsmsg.parse_fs_stat(stat)["size"]))
            sent = time.monotonic()
            if cmd_id == proto.DBG_EXIT:
                assert await client.request(cmd_id, payload) == b""
            else:
                # No response: the connection ends with the worker, or the
                # deadline of the client passes first.
                with pytest.raises((ConnectionLost, RequestTimeout)):
                    await client.request(cmd_id, payload, timeout_ms=1000)
            # The connection to the old worker ends; the supervisor starts
            # the next worker, with which the client makes a new session.
            deadline = time.monotonic() + 30.0
            while client.connected:
                assert time.monotonic() < deadline, "the old connection stays open"
                await asyncio.sleep(0.05)
            after = await health_of_the_next_worker(client, 60.0)
            elapsed_ms = (time.monotonic() - sent) * 1000
            assert number(after, "restarts") == number(before, "restarts") + 1
            assert number(after, "last_exit") == last_exit
            # The uptime is the one of a worker that started after the command.
            assert number(after, "uptime_ms") <= elapsed_ms + 500
            assert number(after, "sessions") >= 1
            assert client.reconnects >= 1
            assert await client.ping(b"back") == b"back"
            if cmd_id == proto.DBG_CRASH and log_start is not None:
                # The worker wrote the exception and its module to the
                # log before it ended; DBG_CRASH raises its exception in
                # code of the daemon.
                text = await file_from(client, log, log_start, codec)
                assert "worker: unhandled exception 0xC0000005" in text
                assert f"the module there is {exe}".upper() in text.upper()
        finally:
            await client.close()
        return True

    if not asyncio.run(scenario()):
        pytest.skip("the daemon is not a debug build (no CAP_DEBUG)")


def test_sockets_that_failed_are_opened_again_by_the_same_worker(
    guest_address: tuple[str, int],
    secret: bytes,
) -> None:
    """DBG_NET_DOWN stands for what Windows 95 does to the sockets of a
    program when the machine was suspended (docs/TESTING.md)."""

    async def scenario() -> bool:
        host, port = guest_address
        client = GuestClient(
            host,
            port,
            secret,
            connect_timeout=2.0,
            backoff_initial=0.2,
            backoff_max=1.0,
        )
        try:
            info = await client.connect()
            if not info.caps & proto.CAP_DEBUG:
                return False
            before = await client.health()
            # The response is sent before the connection is reset; a
            # client that reads late may see only the reset.
            try:
                await client.request(proto.DBG_NET_DOWN, b"", timeout_ms=1000)
            except (ConnectionLost, RequestTimeout):
                pass
            deadline = time.monotonic() + 10.0
            while client.connected:
                assert time.monotonic() < deadline, "the old connection stays open"
                await asyncio.sleep(0.05)
            after = await health_of_the_next_worker(client, 30.0)
            assert number(after, "restarts") == number(before, "restarts")
            assert number(after, "uptime_ms") > number(before, "uptime_ms")
            assert client.reconnects >= 1
            assert await client.ping(b"back") == b"back"
        finally:
            await client.close()
        return True

    if not asyncio.run(scenario()):
        pytest.skip("the daemon is not a debug build (no CAP_DEBUG)")


# -- the client of the bridge ------------------------------------------


def test_bridge_client_runs_a_session(
    guest_address: tuple[str, int], secret: bytes
) -> None:
    async def scenario() -> None:
        host, port = guest_address
        client = GuestClient(host, port, secret)
        try:
            info = await client.connect()
            assert info.version == proto.PROTO_VERSION
            payloads = [ping_payload(size) for size in (0, 1, 100, 5000)]
            assert (
                await asyncio.gather(*(client.ping(data) for data in payloads))
                == payloads
            )
            counters = await client.health()
            assert isinstance(counters["sessions"], int)
            assert counters["sessions"] >= 1
            sysinfo = await client.sysinfo()
            assert sysinfo["os_build"] == info.os_build
            assert sysinfo["computer"]
            assert await client.cancel(0x7FFFFFF0) is False
            assert await client.subscribe(0) == 0
            if info.caps & proto.CAP_DEBUG:
                # More than three frames of the default cap.
                size = 200_000
                data = await client.request(proto.DBG_BIG, U32.pack(size))
                assert data == big_payload(size)
            # The probe of the health check uses a connection of its own;
            # the session stays open beside it.
            result = await health.probe(host, port)
            assert result.outcome == health.PROBE_ANSWERED, result.detail
            report = await health.check(client)
            assert report.state == health.STATE_OK, report.detail
            assert await client.ping(b"after the probe") == b"after the probe"
            assert client.connects == 1
        finally:
            await client.close()

    asyncio.run(scenario())
