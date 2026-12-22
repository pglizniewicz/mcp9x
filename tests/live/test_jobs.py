"""Live tests of a request on its way through a worker: which answer it
gets when its deadline, a SYS_CANCEL or a lack of memory meets the work
of the worker (docs/PROTOCOL.md, "Frames" and SYS_CANCEL;
src/daemon/jobs.c).

A request that a worker runs is answered once: with the response of the
worker, or by the net thread with E_TIMEOUT, E_UI_STALLED or E_CANCELLED.
Once the worker has returned, its response is the answer, also when the
net thread has not sent it yet.

Every test needs the DBG_* commands of a debug build and is skipped
without them. Two tests hold the net thread inside one pass of its loop
with DBG_NET_HOLD, so that a worker returns between the two places where
the net thread looks at its request. The fake daemon of the bridge tests
has no such loop, and bridge/tests/test_live_suite.py does not run this
module against it.
"""

from __future__ import annotations

import struct
import time
from typing import TYPE_CHECKING

import pytest
from conftest import seen_in_this_run
from mcp9x_bridge import proto
from mcp9x_bridge.frame import Frame, request

if TYPE_CHECKING:
    from conftest import Link

U32 = struct.Struct("<I")
# uptime_ms, ui_stall_ms, jobs_pending, jobs_abandoned, restarts, flags,
# sessions, tick, last_exit (docs/PROTOCOL.md, SYS_HEALTH)
HEALTH = struct.Struct("<9I")
PENDING, ABANDONED, FLAGS, TICK = 2, 3, 5, 7

# Frames of one connection that the net thread reads in one pass of its
# loop (FRAMES_PER_PASS of src/daemon/net.c). The frame after them is read
# in the next pass.
FRAMES_PER_PASS = 32

WORKERS = pytest.mark.parametrize(
    ("cmd_id", "busy_flag"),
    [
        (proto.DBG_UI_ECHO, proto.HEALTH_UI_BUSY),
        (proto.DBG_IO_ECHO, proto.HEALTH_IO_BUSY),
    ],
    ids=["ui", "io"],
)


def echo(delay_ms: int, data: bytes) -> bytes:
    """Request payload of DBG_UI_ECHO and DBG_IO_ECHO."""
    return U32.pack(delay_ms) + data


def health(link: Link) -> tuple[int, ...]:
    answer = link.call(proto.SYS_HEALTH)
    assert answer.status == proto.OK, answer.describe()
    return HEALTH.unpack(answer.payload)


def at_rest(link: Link, busy_flag: int) -> bool:
    """True when no request is pending or abandoned and the worker is free."""
    report = health(link)
    return (
        report[PENDING] == 0
        and report[ABANDONED] == 0
        and not report[FLAGS] & busy_flag
    )


def send_together(link: Link, requests: list[tuple[int, bytes, int]]) -> list[int]:
    """Sends the requests (cmd_id, payload, timeout_ms) with one write.

    Returns their ids in the order of the requests. One write of less
    than a TCP segment reaches the daemon as a whole, so the net thread
    finds every frame when it reads the first.
    """
    ids = []
    data = bytearray()
    for cmd_id, payload, timeout_ms in requests:
        req_id = link.next_req_id()
        ids.append(req_id)
        data += request(cmd_id, req_id, payload, timeout_ms).encode()
    assert len(data) < 1400, "the requests do not fit one TCP segment"
    link.send(bytes(data))
    return ids


def responses(link: Link, count: int) -> list[Frame]:
    """The next `count` responses in the order of their arrival."""
    frames: list[Frame] = []
    while len(frames) < count:
        frame = link.recv_frame()
        if frame.kind == proto.KIND_EVENT:
            continue
        assert frame.kind == proto.KIND_RESPONSE, frame.describe()
        assert not frame.more, frame.describe()
        frames.append(frame)
    return frames


def frames_within(link: Link, seconds: float) -> list[Frame]:
    """The frames that arrive within `seconds`."""
    frames = []
    saved = link.timeout
    end = time.monotonic() + seconds
    try:
        while True:
            link.timeout = max(end - time.monotonic(), 0.001)
            try:
                frames.append(link.recv_frame())
            except TimeoutError:
                return frames
    finally:
        link.timeout = saved


# -- the deadline and the end of the work at the same time ---------------

BOUNDARY_MS = 300
# Added to the delay of the echo; the deadline stays BOUNDARY_MS.
OFFSETS_MS = (0, 0, -20, 0, 20, 0, -50, 50)
ROUNDS = 3
# Between two pings. Every frame that the net thread reads makes it check
# the deadlines, so the pings make it look at the request every few
# milliseconds around its deadline; without them it looks every 200 ms.
PING_GAP_S = 0.005


@WORKERS
def test_a_request_that_ends_at_its_deadline_gets_one_answer(
    debug_session: Link, cmd_id: int, busy_flag: int
) -> None:
    session = debug_session
    tally: dict[int, list[int]] = {offset: [0, 0] for offset in OFFSETS_MS}
    number = 0
    for _ in range(ROUNDS):
        for offset in OFFSETS_MS:
            number += 1
            data = f"request {number}".encode()
            target = session.send_request(
                cmd_id, echo(BOUNDARY_MS + offset, data), timeout_ms=BOUNDARY_MS
            )
            sent = [target]
            frames: list[Frame] = []
            end = time.monotonic() + session.timeout
            while not any(frame.req_id == target for frame in frames):
                assert time.monotonic() < end, f"request {number} got no answer"
                sent.append(session.send_request(proto.SYS_PING))
                frames += frames_within(session, PING_GAP_S)
            # A second answer to the request would come before the answer
            # to this ping.
            last = session.send_request(proto.SYS_PING)
            sent.append(last)
            while not any(frame.req_id == last for frame in frames):
                frames.append(session.recv_frame())

            answers = [frame for frame in frames if frame.kind == proto.KIND_RESPONSE]
            assert sorted(frame.req_id for frame in answers) == sorted(sent), (
                f"request {number}: not one answer for each request"
            )
            (answer,) = [frame for frame in answers if frame.req_id == target]
            assert answer.cmd_id == cmd_id, answer.describe()
            assert not answer.ui_stalled, answer.describe()
            if answer.status == proto.OK:
                assert answer.payload == data
                tally[offset][0] += 1
                # The worker has returned: nothing is left of the request.
                assert at_rest(session, busy_flag), f"request {number}"
            else:
                assert answer.status == proto.E_TIMEOUT, answer.describe()
                assert answer.payload == b""
                tally[offset][1] += 1
                # The worker returns from the request and is free again.
                assert session.wait_until_idle(session.timeout), f"request {number}"
                assert at_rest(session, busy_flag), f"request {number}"
    # No answer that belongs to no request of the test.
    assert frames_within(session, 0.3) == []
    assert session.call(proto.SYS_PING, b"end").payload == b"end"
    # The summary of the run gets the number of requests that ended each
    # way.
    seen_in_this_run(
        "answers OK and E_TIMEOUT for each delay: "
        + ", ".join(
            f"{BOUNDARY_MS + offset} ms {done} and {timed_out}"
            for offset, (done, timed_out) in sorted(tally.items())
        )
    )


# -- a worker that returns while the net thread is held -------------------

LATE_TIMEOUT_MS = 300
LATE_HOLD_MS = 500
LATE_WORK_MS = 700


@WORKERS
def test_a_worker_that_returned_before_the_deadline_check_answers_the_request(
    debug_session: Link, cmd_id: int, busy_flag: int
) -> None:
    """The request of the test in the two passes of the net loop, in
    milliseconds after its start (the deadline is at 300, the worker
    returns at 700):

    pass n      0  reads the request, then sleeps (first hold) until 500
              500  reads the pings; has read 32 frames, which ends the pass
              500  checks the deadlines with the time 0 of its start
    pass n+1  500  finds no finished job
              500  sleeps (second hold) until 1000; the worker returns
             1000  answers SYS_HEALTH: one request pending
             1000  checks the deadlines with the time 500 of its start:
                   the deadline of the request has passed

    The daemon of commit a7c7538 answered E_TIMEOUT there, and the
    response of the worker was dropped (docs/TESTING.md).
    """
    session = debug_session
    hold = U32.pack(LATE_HOLD_MS)
    for attempt in range(3):
        data = f"late {attempt}".encode()
        batch = [
            (proto.SYS_HEALTH, b"", 0),
            (cmd_id, echo(LATE_WORK_MS, data), LATE_TIMEOUT_MS),
            (proto.DBG_NET_HOLD, hold, 0),
        ]
        batch += [(proto.SYS_PING, b"", 0)] * (FRAMES_PER_PASS - len(batch))
        batch += [(proto.DBG_NET_HOLD, hold, 0), (proto.SYS_HEALTH, b"", 0)]
        ids = send_together(session, batch)
        frames = responses(session, len(ids))
        answers = {frame.req_id: frame for frame in frames}
        assert len(answers) == len(ids), "one request answered twice"
        assert all(
            answers[req_id].status == proto.OK for req_id in ids if req_id != ids[1]
        )
        (first_pass,) = U32.unpack(answers[ids[2]].payload)
        (second_pass,) = U32.unpack(answers[ids[-2]].payload)
        if (second_pass - first_pass) & 0xFFFFFFFF == 1:
            break
        # The frames did not arrive together; the worker comes to rest
        # before the next attempt.
        assert session.wait_until_idle(session.timeout)
    else:
        pytest.fail(
            "the two holds did not run in two passes that follow each other "
            f"(passes {first_pass} and {second_pass} at the last attempt)"
        )

    before = HEALTH.unpack(answers[ids[0]].payload)
    after = HEALTH.unpack(answers[ids[-1]].payload)
    # After the second hold the request was still unanswered, although its
    # deadline had passed and its worker had returned.
    assert after[PENDING] == before[PENDING] + 1
    assert (after[TICK] - before[TICK]) & 0xFFFFFFFF >= LATE_WORK_MS + 100
    assert frames[-1].req_id == ids[1], "the request was answered before the hold ended"

    late = answers[ids[1]]
    assert late.cmd_id == cmd_id
    assert late.status == proto.OK, late.describe()
    assert late.payload == data
    # Nothing is left of the request: no abandoned job, no busy worker.
    assert at_rest(session, busy_flag)
    again = session.call(cmd_id, echo(0, b"again"))
    assert again.status == proto.OK
    assert again.payload == b"again"


@WORKERS
def test_a_cancel_of_a_request_whose_worker_has_returned_sends_its_response(
    debug_session: Link, cmd_id: int, busy_flag: int
) -> None:
    session = debug_session
    for attempt in range(3):
        data = f"done {attempt}".encode()
        target = session.next_req_id()
        hold = session.next_req_id()
        cancel = session.next_req_id()
        # One pass of the net loop reads all three: it hands the request
        # to the worker, sleeps while the worker runs it and returns, and
        # then finds the request, which it has not answered yet, for the
        # SYS_CANCEL.
        session.send(
            request(cmd_id, target, echo(0, data)).encode()
            + request(proto.DBG_NET_HOLD, hold, U32.pack(300)).encode()
            + request(proto.SYS_CANCEL, cancel, U32.pack(target)).encode()
        )
        frames = responses(session, 3)
        answers = {frame.req_id: frame for frame in frames}
        assert set(answers) == {target, hold, cancel}
        assert answers[hold].status == proto.OK
        assert answers[cancel].status == proto.OK
        (found,) = U32.unpack(answers[cancel].payload)
        if found == 1:
            break
        # The SYS_CANCEL was read in a later pass than the request, and
        # the request was answered before it: nothing was left to cancel.
        assert answers[target].status == proto.OK
        assert answers[target].payload == data
    else:
        pytest.fail("the request and its SYS_CANCEL were never read in one pass")

    # The response of the worker, not E_CANCELLED, and before the response
    # of SYS_CANCEL.
    assert [frame.req_id for frame in frames] == [hold, target, cancel]
    assert answers[target].cmd_id == cmd_id
    assert answers[target].status == proto.OK, answers[target].describe()
    assert answers[target].payload == data
    assert at_rest(session, busy_flag)
    # The request is not pending any more.
    assert session.call(proto.SYS_CANCEL, U32.pack(target)).payload == U32.pack(0)


# -- no memory for the job of a request -----------------------------------


@WORKERS
def test_a_request_without_memory_for_its_job_is_refused_and_not_run(
    debug_session: Link, cmd_id: int, busy_flag: int
) -> None:
    session = debug_session
    armed = session.call(proto.DBG_JOB_NOMEM)
    assert armed.status == proto.OK
    assert armed.payload == b""
    started = time.monotonic()
    refused = session.call(cmd_id, echo(1500, b"never"))
    assert refused.status == proto.E_TOO_LARGE, refused.describe()
    assert refused.payload == b""
    # The request was not run: its worker is free, and the next request
    # does not wait behind 1500 ms of work. DBG_JOB_NOMEM counts for one
    # request only.
    assert at_rest(session, busy_flag)
    served = session.call(cmd_id, echo(0, b"next"))
    assert served.status == proto.OK, served.describe()
    assert served.payload == b"next"
    assert time.monotonic() - started < 1.0


@pytest.mark.parametrize("payload", [b"", U32.pack(1001), U32.pack(100) + b"\x00"])
def test_net_hold_requests_that_are_not_valid(
    debug_session: Link, payload: bytes
) -> None:
    answer = debug_session.call(proto.DBG_NET_HOLD, payload)
    assert answer.status == proto.E_BAD_ARGS
    assert answer.payload == b""
