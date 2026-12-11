"""Frame codec: header, FrameReader, Reassembler, split_response."""

from __future__ import annotations

import struct

import pytest
from mcp9x_bridge import frame as fr
from mcp9x_bridge.proto import (
    E_TIMEOUT,
    FLAG_MORE,
    FLAG_UI_STALLED,
    HEADER_SIZE,
    KIND_EVENT,
    KIND_REQUEST,
    KIND_RESPONSE,
    MAGIC,
    MAX_PAYLOAD,
    SYS_PING,
)
from support import vector_lines


def _vector_frames() -> list[tuple[str, fr.Frame, bytes]]:
    frames = []
    for (
        name,
        kind,
        cmd_id,
        flags,
        status,
        req_id,
        timeout_ms,
        payload,
        wire,
    ) in vector_lines("frames.txt"):
        frames.append(
            (
                name,
                fr.Frame(
                    kind=int(kind),
                    cmd_id=int(cmd_id, 16),
                    flags=int(flags, 16),
                    status=int(status),
                    req_id=int(req_id),
                    timeout_ms=int(timeout_ms),
                    payload=b"" if payload == "-" else bytes.fromhex(payload),
                ),
                bytes.fromhex(wire),
            )
        )
    return frames


VECTOR_FRAMES = _vector_frames()
VECTOR_IDS = [name for name, _frame, _wire in VECTOR_FRAMES]


def test_vector_file_has_the_expected_frames() -> None:
    assert len(VECTOR_FRAMES) >= 8
    assert "more_first_frame" in VECTOR_IDS
    assert "more_last_frame" in VECTOR_IDS


@pytest.mark.parametrize(("name", "frame", "wire"), VECTOR_FRAMES, ids=VECTOR_IDS)
def test_vector_encodes_to_wire_bytes(name: str, frame: fr.Frame, wire: bytes) -> None:
    assert frame.encode() == wire


@pytest.mark.parametrize(("name", "frame", "wire"), VECTOR_FRAMES, ids=VECTOR_IDS)
def test_vector_decodes_to_fields(name: str, frame: fr.Frame, wire: bytes) -> None:
    assert fr.decode_frame(wire) == frame
    header = fr.decode_header(wire)
    assert header.payload_len == len(frame.payload)
    assert header.cmd_id == frame.cmd_id


def test_builders_set_kind_and_fields() -> None:
    req = fr.request(SYS_PING, 7, b"x", timeout_ms=250)
    assert (req.kind, req.req_id, req.timeout_ms, req.status) == (
        KIND_REQUEST,
        7,
        250,
        0,
    )
    resp = fr.response(SYS_PING, 7, b"x", status=E_TIMEOUT, flags=FLAG_UI_STALLED)
    assert (resp.kind, resp.status, resp.timeout_ms) == (KIND_RESPONSE, E_TIMEOUT, 0)
    assert resp.ui_stalled
    assert not resp.more
    evt = fr.event(0x0501, b"\x01")
    assert (evt.kind, evt.req_id) == (KIND_EVENT, 0)


def test_header_is_24_bytes() -> None:
    assert len(fr.request(SYS_PING, 1).encode()) == HEADER_SIZE == 24


def test_decode_header_rejects_wrong_magic() -> None:
    wire = bytearray(fr.request(SYS_PING, 1).encode())
    wire[0:4] = b"MC9Y"
    with pytest.raises(fr.FrameError, match="magic"):
        fr.decode_header(bytes(wire))


def test_decode_header_rejects_wrong_version() -> None:
    wire = bytearray(fr.request(SYS_PING, 1).encode())
    wire[4] = 2
    with pytest.raises(fr.FrameError, match="version"):
        fr.decode_header(bytes(wire))


@pytest.mark.parametrize("kind", [0, 4, 255])
def test_decode_header_rejects_unknown_kind(kind: int) -> None:
    wire = bytearray(fr.request(SYS_PING, 1).encode())
    wire[5] = kind
    with pytest.raises(fr.FrameError, match="kind"):
        fr.decode_header(bytes(wire))


def test_decode_header_rejects_short_buffer() -> None:
    with pytest.raises(fr.FrameError, match="24 bytes"):
        fr.decode_header(MAGIC + b"\x01")


def test_decode_frame_rejects_length_mismatch() -> None:
    wire = fr.request(SYS_PING, 1, b"abc").encode()
    with pytest.raises(fr.FrameError, match="announces"):
        fr.decode_frame(wire[:-1])
    with pytest.raises(fr.FrameError, match="announces"):
        fr.decode_frame(wire + b"\x00")


def test_encode_rejects_field_out_of_range() -> None:
    with pytest.raises(fr.FrameError, match="out of range"):
        fr.request(0x10000, 1).encode()
    with pytest.raises(fr.FrameError, match="out of range"):
        fr.request(SYS_PING, 1 << 32).encode()


def test_describe_names_the_command_and_omits_the_payload() -> None:
    text = fr.response(SYS_PING, 5, b"secret-bytes", status=E_TIMEOUT).describe()
    assert "SYS_PING" in text
    assert "E_TIMEOUT" in text
    assert "secret-bytes" not in text
    assert fr.cmd_name(0x7777) == "0x7777"


# -- FrameReader -------------------------------------------------------


def test_reader_returns_all_vector_frames_from_one_chunk() -> None:
    stream = b"".join(wire for _name, _frame, wire in VECTOR_FRAMES)
    reader = fr.FrameReader()
    assert reader.feed(stream) == [frame for _name, frame, _wire in VECTOR_FRAMES]
    assert reader.buffered == 0


def test_reader_fed_byte_by_byte_returns_all_vector_frames() -> None:
    stream = b"".join(wire for _name, _frame, wire in VECTOR_FRAMES)
    reader = fr.FrameReader()
    frames = []
    for index in range(len(stream)):
        frames.extend(reader.feed(stream[index : index + 1]))
    assert frames == [frame for _name, frame, _wire in VECTOR_FRAMES]
    assert reader.buffered == 0


@pytest.mark.parametrize("chunk", [2, 3, 7, 23, 24, 25, 31])
def test_reader_fed_in_odd_chunks(chunk: int) -> None:
    expected = [fr.response(SYS_PING, n + 1, bytes(range(n))) for n in range(40)]
    stream = b"".join(frame.encode() for frame in expected)
    reader = fr.FrameReader()
    frames = []
    for pos in range(0, len(stream), chunk):
        frames.extend(reader.feed(stream[pos : pos + chunk]))
    assert frames == expected


def test_reader_keeps_a_partial_frame_until_it_is_whole() -> None:
    wire = fr.response(SYS_PING, 1, b"hello").encode()
    reader = fr.FrameReader()
    assert reader.feed(wire[:10]) == []
    assert reader.buffered == 10
    assert reader.feed(wire[10:-1]) == []
    assert [frame.payload for frame in reader.feed(wire[-1:])] == [b"hello"]


def test_reader_accepts_a_payload_of_exactly_the_cap() -> None:
    reader = fr.FrameReader(max_payload=1024)
    frames = reader.feed(fr.response(SYS_PING, 1, bytes(1024)).encode())
    assert len(frames[0].payload) == 1024


def test_reader_rejects_a_payload_above_the_cap_from_the_header_alone() -> None:
    reader = fr.FrameReader(max_payload=1024)
    header = fr.response(SYS_PING, 1, bytes(1025)).encode()[:HEADER_SIZE]
    with pytest.raises(fr.FrameError, match="exceeds the cap 1024"):
        reader.feed(header)


def test_reader_default_cap_is_max_payload() -> None:
    assert fr.FrameReader().max_payload == MAX_PAYLOAD


def test_reader_cap_can_be_lowered_between_frames() -> None:
    reader = fr.FrameReader(max_payload=4096)
    assert len(reader.feed(fr.response(SYS_PING, 1, bytes(2048)).encode())) == 1
    reader.max_payload = 1024
    with pytest.raises(fr.FrameError, match="exceeds the cap"):
        reader.feed(fr.response(SYS_PING, 2, bytes(2048)).encode())


def test_reader_raises_again_after_an_error() -> None:
    reader = fr.FrameReader()
    with pytest.raises(fr.FrameError, match="magic"):
        reader.feed(b"X" * HEADER_SIZE)
    with pytest.raises(fr.FrameError, match="magic"):
        reader.feed(fr.response(SYS_PING, 1).encode())


def test_reader_next_frame_returns_good_frames_before_the_bad_one() -> None:
    reader = fr.FrameReader()
    good = fr.response(SYS_PING, 1, b"ok")
    reader.push(good.encode() + b"garbage-garbage-garbage-garbage")
    assert reader.next_frame() == good
    with pytest.raises(fr.FrameError, match="magic"):
        reader.next_frame()


# -- Reassembler -------------------------------------------------------


def _by_name(name: str) -> fr.Frame:
    return next(frame for vector, frame, _wire in VECTOR_FRAMES if vector == name)


def test_reassembler_joins_the_vector_frames() -> None:
    joiner = fr.Reassembler()
    assert joiner.add(_by_name("more_first_frame")) is None
    assert joiner.pending == [9]
    whole = joiner.add(_by_name("more_last_frame"))
    assert whole is not None
    assert whole.payload == b"abcdef"
    assert (whole.cmd_id, whole.req_id, whole.status, whole.flags) == (0x0105, 9, 0, 0)
    assert joiner.pending == []


def test_reassembler_passes_a_single_frame_through() -> None:
    single = fr.response(SYS_PING, 3, b"\x06\x00\x00\x00abc")
    assert fr.Reassembler().add(single) is single


def test_reassembler_joins_interleaved_responses() -> None:
    payload_a = bytes(range(256)) * 3
    payload_b = b"B" * 100
    frames_a = fr.split_response(fr.response(0x0105, 1, payload_a), 64)
    frames_b = fr.split_response(fr.response(0x0106, 2, payload_b), 32)
    single = fr.response(SYS_PING, 3, b"single")
    assert len(frames_a) > len(frames_b) > 2

    mixed: list[fr.Frame] = []
    for index, frame_a in enumerate(frames_a):
        mixed.append(frame_a)
        if index < len(frames_b):
            mixed.append(frames_b[index])
        if index == 1:
            mixed.append(single)

    joiner = fr.Reassembler()
    done = [whole for frame in mixed if (whole := joiner.add(frame)) is not None]
    assert [whole.req_id for whole in done] == [3, 2, 1]
    assert done[0] is single
    assert done[1].payload == payload_b
    assert done[2].payload == payload_a
    assert not any(whole.more for whole in done)
    assert joiner.pending == []


def test_reassembled_response_takes_status_of_first_and_flags_of_last_frame() -> None:
    first = fr.response(
        0x0105, 4, struct.pack("<I", 2) + b"a", status=E_TIMEOUT, flags=FLAG_MORE
    )
    last = fr.response(0x0105, 4, b"b", status=0, flags=FLAG_UI_STALLED)
    joiner = fr.Reassembler()
    assert joiner.add(first) is None
    whole = joiner.add(last)
    assert whole is not None
    assert whole.status == E_TIMEOUT
    assert whole.flags == FLAG_UI_STALLED
    assert whole.payload == b"ab"


def test_reassembler_rejects_a_total_above_the_ceiling() -> None:
    joiner = fr.Reassembler(max_response=1000)
    first = fr.response(0x0105, 1, struct.pack("<I", 1001), flags=FLAG_MORE)
    with pytest.raises(fr.FrameError, match="exceeds the ceiling 1000"):
        joiner.add(first)


def test_reassembler_accepts_a_total_of_exactly_the_ceiling() -> None:
    joiner = fr.Reassembler(max_response=1000)
    frames = fr.split_response(fr.response(0x0105, 1, bytes(1000)), 300)
    done = [whole for frame in frames if (whole := joiner.add(frame)) is not None]
    assert len(done[0].payload) == 1000


def test_reassembler_rejects_more_bytes_than_declared() -> None:
    joiner = fr.Reassembler()
    joiner.add(fr.response(0x0105, 1, struct.pack("<I", 4) + b"ab", flags=FLAG_MORE))
    with pytest.raises(fr.FrameError, match="5 bytes received, 4 declared"):
        joiner.add(fr.response(0x0105, 1, b"cde"))


def test_reassembler_rejects_more_bytes_than_declared_in_the_first_frame() -> None:
    first = fr.response(0x0105, 1, struct.pack("<I", 1) + b"ab", flags=FLAG_MORE)
    with pytest.raises(fr.FrameError, match="2 bytes received, 1 declared"):
        fr.Reassembler().add(first)


def test_reassembler_rejects_a_response_that_ends_short() -> None:
    joiner = fr.Reassembler()
    joiner.add(fr.response(0x0105, 1, struct.pack("<I", 10) + b"ab", flags=FLAG_MORE))
    with pytest.raises(fr.FrameError, match="ended after 3 of 10"):
        joiner.add(fr.response(0x0105, 1, b"c"))


def test_reassembler_rejects_a_first_frame_without_length_prefix() -> None:
    with pytest.raises(fr.FrameError, match="no length prefix"):
        fr.Reassembler().add(fr.response(0x0105, 1, b"abc", flags=FLAG_MORE))


def test_reassembler_rejects_a_continuation_with_another_opcode() -> None:
    joiner = fr.Reassembler()
    joiner.add(fr.response(0x0105, 1, struct.pack("<I", 4) + b"ab", flags=FLAG_MORE))
    with pytest.raises(fr.FrameError, match="continues"):
        joiner.add(fr.response(0x0106, 1, b"cd"))


def test_reassembler_bounds_the_number_of_unfinished_responses() -> None:
    joiner = fr.Reassembler(max_partial=2)
    for req_id in (1, 2):
        joiner.add(fr.response(0x0105, req_id, struct.pack("<I", 9), flags=FLAG_MORE))
    with pytest.raises(fr.FrameError, match="unfinished"):
        joiner.add(fr.response(0x0105, 3, struct.pack("<I", 9), flags=FLAG_MORE))


def test_reassembler_clear_forgets_unfinished_responses() -> None:
    joiner = fr.Reassembler()
    joiner.add(fr.response(0x0105, 1, struct.pack("<I", 9), flags=FLAG_MORE))
    joiner.clear()
    assert joiner.pending == []


# -- split_response ----------------------------------------------------


@pytest.mark.parametrize("size", [0, 1, 63, 64])
def test_split_keeps_a_payload_that_fits_in_one_frame(size: int) -> None:
    whole = fr.response(SYS_PING, 1, bytes(size))
    assert fr.split_response(whole, 64) == [whole]


@pytest.mark.parametrize("size", [65, 124, 125, 128, 1000, 4096])
def test_split_and_reassemble_round_trip(size: int) -> None:
    cap = 64
    payload = bytes(index % 251 for index in range(size))
    whole = fr.response(0x0105, 77, payload, flags=FLAG_UI_STALLED)
    frames = fr.split_response(whole, cap)
    assert len(frames) > 1
    assert all(len(frame.payload) <= cap for frame in frames)
    assert all(frame.more for frame in frames[:-1])
    assert not frames[-1].more
    assert all(frame.ui_stalled for frame in frames)
    # The first frame carries the total length and cap - 4 bytes of data.
    assert frames[0].payload[:4] == struct.pack("<I", size)
    assert len(frames[0].payload) == cap
    joiner = fr.Reassembler()
    done = [joined for frame in frames if (joined := joiner.add(frame)) is not None]
    assert done == [whole]


def test_split_rejects_a_cap_without_room_for_data() -> None:
    with pytest.raises(fr.FrameError, match="no room"):
        fr.split_response(fr.response(SYS_PING, 1, bytes(10)), 4)
