"""The codecs of the COM commands (commsg.py).

The values are compared with tests/vectors/comvalues.txt, the file that
the host tests of the daemon read as well (tests/host/test_core.c).
"""

from __future__ import annotations

import struct

import pytest
from mcp9x_bridge import commsg, proto
from mcp9x_bridge.commsg import Array, Value
from mcp9x_bridge.text import Cursor, PayloadError
from support import vector_lines


def raw(tag: int, value: Value) -> str:
    """The content of an R4, R8, CY or DATE as the hex of its wire bytes."""
    return commsg.pack_value(value, request=False)[1:].hex()


def notation(value: Value) -> str:
    """The value in the notation of tests/vectors/comvalues.txt."""
    tag = value.tag
    name = commsg.TAG_NAMES[tag]
    if tag in (proto.COM_V_EMPTY, proto.COM_V_NULL, proto.COM_V_MISSING):
        return name
    if tag in (proto.COM_V_I2, proto.COM_V_I4, proto.COM_V_UI1, proto.COM_V_DISPATCH):
        return f"{name}:{value.value}"
    if tag == proto.COM_V_BOOL:
        return f"{name}:{1 if value.value else 0}"
    if tag in (proto.COM_V_R4, proto.COM_V_R8, proto.COM_V_CY, proto.COM_V_DATE):
        return f"{name}:{raw(tag, value)}"
    if tag == proto.COM_V_BSTR:
        assert isinstance(value.value, str)
        return f"{name}:{commsg.encode16(value.value).hex() or '-'}"
    if tag == proto.COM_V_ERROR:
        return f"{name}:{value.value:08x}"
    if tag == proto.COM_V_COERCED:
        assert isinstance(value.value, str)
        return f"{name}:{value.vt}:{commsg.encode16(value.value).hex() or '-'}"
    if tag == proto.COM_V_UNSUPPORTED:
        return f"{name}:{value.vt}"
    content = value.value
    assert isinstance(content, Array)
    bounds = ";".join(f"{lower},{count}" for lower, count in content.bounds)
    return f"{name}[{bounds}]({','.join(notation(item) for item in content.items)})"


def vectors() -> list[tuple[str, bool, bool, bytes, str]]:
    return [
        (
            name,
            req == "ok",
            resp == "ok",
            bytes.fromhex("" if hexa == "-" else hexa),
            text,
        )
        for name, req, resp, hexa, text in vector_lines("comvalues.txt")
    ]


def one_value(data: bytes, *, request: bool) -> Value:
    cursor = Cursor(data)
    value = commsg.parse_value(cursor, request=request)
    cursor.expect_end()
    return value


def test_the_vector_file_has_every_tag() -> None:
    seen = {data[0] for _, _, _, data, text in vectors() if text != "-"}
    assert seen == set(commsg.TAG_NAMES)


@pytest.mark.parametrize(("name", "req_ok", "resp_ok", "data", "text"), vectors())
def test_value_vectors(
    name: str, req_ok: bool, resp_ok: bool, data: bytes, text: str
) -> None:
    for request, valid in ((True, req_ok), (False, resp_ok)):
        if not valid:
            with pytest.raises(PayloadError):
                one_value(data, request=request)
            continue
        value = one_value(data, request=request)
        assert notation(value) == text, name
        assert commsg.pack_value(value, request=request) == data
        # No shorter input is a value.
        for cut in range(len(data)):
            with pytest.raises(PayloadError):
                one_value(data[:cut], request=request)
    # A value that only one side sends is refused by the encoder of the
    # other side.
    if req_ok != resp_ok:
        value = one_value(data, request=req_ok)
        with pytest.raises(ValueError):
            commsg.pack_value(value, request=not req_ok)


@pytest.mark.parametrize(
    "value",
    [
        commsg.i2(0x8000),
        commsg.i2(-0x8001),
        commsg.i4(0x80000000),
        commsg.ui1(256),
        commsg.ui1(-1),
        commsg.dispatch(-1),
        commsg.error(0x100000000),
        commsg.cy(1 << 63),
        commsg.r4(1e300),
        Value(0x0C),
        Value(proto.COM_V_ARRAY, Array(((0, 2),), (commsg.i4(1),))),
        Value(proto.COM_V_ARRAY, Array((), ())),
        Value(proto.COM_V_ARRAY, Array(((0, 0), (0, 0), (0, 0)), ())),
        commsg.array([commsg.missing()]),
        commsg.array([commsg.i4(1)], lower=0x7FFFFFFF + 1),
        commsg.array([commsg.i4(1), commsg.i4(2)], lower=0x7FFFFFFF),
    ],
)
def test_values_that_the_encoder_refuses(value: Value) -> None:
    with pytest.raises(ValueError):
        commsg.pack_value(value)


@pytest.mark.parametrize(
    "value",
    [
        commsg.i4(True),
        commsg.boolean(1),  # type: ignore[arg-type]
        commsg.bstr(5),  # type: ignore[arg-type]
        commsg.r8("1"),  # type: ignore[arg-type]
        Value(proto.COM_V_ARRAY, [commsg.i4(1)]),
    ],
)
def test_content_of_another_python_type(value: Value) -> None:
    with pytest.raises(TypeError):
        commsg.pack_value(value)


def test_array_levels() -> None:
    value = commsg.i4(1)
    for _ in range(proto.COM_MAX_DEPTH):
        value = commsg.array([value])
    assert one_value(commsg.pack_value(value), request=True) == value
    with pytest.raises(ValueError):
        commsg.pack_value(commsg.array([value]))


def test_array_of_two_dimensions_goes_row_by_row() -> None:
    value = commsg.array2(
        [
            [commsg.i4(11), commsg.i4(12), commsg.i4(13)],
            [commsg.i4(21), commsg.i4(22), commsg.i4(23)],
        ],
        lower=(1, 1),
    )
    content = value.value
    assert isinstance(content, Array)
    assert content.bounds == ((1, 2), (1, 3))
    assert [item.value for item in content.items] == [11, 12, 13, 21, 22, 23]
    assert one_value(commsg.pack_value(value), request=True) == value
    with pytest.raises(ValueError):
        commsg.array2([[commsg.i4(1)], []])


def test_numbers_keep_their_value() -> None:
    for value in (
        commsg.r4(1.5),
        commsg.r8(-1e300),
        commsg.date(36526.75),
        commsg.cy(-123456789012345),
        commsg.bstr("za\u017c\u00f3\u0142\u0107 \U0001f600 \x00 end"),
        commsg.bstr("\ud800"),
    ):
        assert one_value(commsg.pack_value(value), request=True) == value


def test_create_and_release_requests() -> None:
    assert commsg.pack_create("A.B", proto.COM_CTX_LOCAL) == (
        b"\x06\x00A\x00.\x00B\x00" + b"\x04\x00\x00\x00"
    )
    assert commsg.pack_get_active("A.B") == b"\x06\x00A\x00.\x00B\x00"
    assert commsg.pack_handle(0x1234) == b"\x34\x12\x00\x00"
    assert commsg.parse_handle(b"\x34\x12\x00\x00") == 0x1234
    with pytest.raises(PayloadError):
        commsg.parse_handle(b"\x34\x12\x00\x00\x00")


def test_invoke_request_by_name() -> None:
    payload = commsg.pack_invoke(
        0x0C01, proto.COM_METHOD, "Echo", [commsg.i4(7), commsg.missing()], lcid=0x0409
    )
    assert payload == bytes.fromhex(
        "010c0000"  # handle
        "0100"  # flags
        "09040000"  # lcid
        "00000000"  # dispid, not read with a name
        "0800"
        "4500630068006f00"  # name
        "0200"  # nargs
        "0307000000"
        "80"
    )


def test_invoke_request_by_dispid() -> None:
    payload = commsg.pack_invoke(5, proto.COM_GET | proto.COM_METHOD, -4)
    assert payload == bytes.fromhex("05000000030000000000fcffffff00000000")


def test_invoke_request_limits() -> None:
    args = [commsg.empty()] * proto.COM_MAX_ARGS
    assert len(commsg.pack_invoke(1, proto.COM_METHOD, "M", args)) > 0
    with pytest.raises(ValueError):
        commsg.pack_invoke(1, proto.COM_METHOD, "M", [*args, commsg.empty()])
    with pytest.raises(ValueError):
        commsg.pack_invoke(1, proto.COM_METHOD, "")
    with pytest.raises(ValueError):
        commsg.pack_invoke(1, proto.COM_METHOD, "M", [commsg.unsupported(29)])


def test_invoke_response() -> None:
    dispid, value = commsg.parse_invoke(bytes.fromhex("fdffffff0b01"))
    assert (dispid, value) == (-3, commsg.boolean(True))
    with pytest.raises(PayloadError):
        commsg.parse_invoke(bytes.fromhex("fdffffff0b0100"))
    with pytest.raises(PayloadError):
        commsg.parse_invoke(bytes.fromhex("fdffffff80"))


def blob16(text: str) -> bytes:
    data = text.encode("utf-16-le")
    return struct.pack("<I", len(data)) + data


def test_failure_without_excepinfo() -> None:
    payload = struct.pack("<IBIIB", 0x80020005, proto.COM_STEP_INVOKE, 0, 1, 0)
    assert commsg.parse_failure(payload) == commsg.Failure(
        0x80020005, proto.COM_STEP_INVOKE, 0, 1, None
    )
    payload = struct.pack(
        "<IBIIB", 0x80010105, proto.COM_STEP_INVOKE, 0xC0000005, commsg.NO_ARG, 0
    )
    failure = commsg.parse_failure(payload)
    assert (failure.fault, failure.arg, failure.info) == (0xC0000005, None, None)
    with pytest.raises(PayloadError):
        commsg.parse_failure(payload + b"\x00")
    with pytest.raises(PayloadError):
        commsg.parse_failure(payload[:-1])


def test_failure_with_excepinfo() -> None:
    payload = (
        struct.pack("<IBIIB", 0x80020009, proto.COM_STEP_INVOKE, 0, commsg.NO_ARG, 1)
        + struct.pack("<HI", 0, 0x800A01B6)
        + blob16("Source")
        + blob16("")
        + blob16("help.hlp")
        + struct.pack("<I", 42)
    )
    failure = commsg.parse_failure(payload)
    assert failure.info == commsg.ExcepInfo(0, 0x800A01B6, "Source", "", "help.hlp", 42)
    with pytest.raises(PayloadError):
        commsg.parse_failure(payload[:-1])


def name16(text: str) -> bytes:
    data = text.encode("utf-16-le")
    return struct.pack("<H", len(data)) + data


def test_members() -> None:
    assert commsg.pack_members(9, 100) == struct.pack("<II", 9, 100)
    payload = (
        b"\x01"
        + struct.pack("<H", 4)
        + name16("ITest")
        + struct.pack("<I", 2)
        + struct.pack("<iHHHhH", 3, proto.COM_METHOD, 12, 2, -1, 3)
        + name16("Opt")
        + name16("a")
        + name16("b")
        + struct.pack("<iHHHhH", -5, proto.COM_GET | proto.COM_PUT, 3, 0, 0, 1)
        + name16("Tag")
    )
    assert commsg.parse_members(payload) == commsg.Members(
        True,
        4,
        "ITest",
        (
            commsg.Member(3, proto.COM_METHOD, 12, 2, -1, ("Opt", "a", "b")),
            commsg.Member(-5, proto.COM_GET | proto.COM_PUT, 3, 0, 0, ("Tag",)),
        ),
    )
    with pytest.raises(PayloadError):
        commsg.parse_members(payload + b"\x00")


def test_late_result() -> None:
    assert commsg.pack_result() == b"\x00\x00\x00\x00"
    assert commsg.pack_result(77) == b"\x4d\x00\x00\x00"
    assert commsg.parse_result(b"\x00") == commsg.LateResult(proto.COM_RES_NONE)
    this = b"\x01" + struct.pack("<IHH", 77, proto.COM_INVOKE, proto.OK) + b"\x01\x02"
    assert commsg.parse_result(this) == commsg.LateResult(
        proto.COM_RES_THIS, 77, proto.COM_INVOKE, proto.OK, b"\x01\x02"
    )
    other = b"\x02" + struct.pack("<IH", 78, proto.COM_RELEASE)
    assert commsg.parse_result(other) == commsg.LateResult(
        proto.COM_RES_OTHER, 78, proto.COM_RELEASE
    )
    for bad in (b"", b"\x00\x00", b"\x03", other + b"\x00", this[:8]):
        with pytest.raises(PayloadError):
            commsg.parse_result(bad)
