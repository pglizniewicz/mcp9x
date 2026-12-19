"""Payloads of the COM commands (docs/PROTOCOL.md, section COM).

Text in the COM commands is UTF-16LE. A BSTR is a sequence of 16-bit units
and may hold half of a surrogate pair; such a unit is kept as a lone
surrogate in the Python string (the error handler `surrogatepass`).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import TYPE_CHECKING

from . import proto
from .text import Cursor, PayloadError, pack_blob, pack_str, pack_u32

if TYPE_CHECKING:
    from collections.abc import Sequence

_I16 = struct.Struct("<h")
_I32 = struct.Struct("<i")
_I64 = struct.Struct("<q")
_R4 = struct.Struct("<f")
_R8 = struct.Struct("<d")
_U16 = struct.Struct("<H")
# hresult, step, fault, arg, has_info
_FAILURE = struct.Struct("<IBIIB")

# `arg` of an E_HRESULT payload when Invoke named no argument.
NO_ARG = 0xFFFFFFFF

_NO_CONTENT = (proto.COM_V_EMPTY, proto.COM_V_NULL, proto.COM_V_MISSING)
_ONLY_REQUEST = (proto.COM_V_MISSING,)
_ONLY_RESPONSE = (proto.COM_V_COERCED, proto.COM_V_UNSUPPORTED)

TAG_NAMES = {
    proto.COM_V_EMPTY: "EMPTY",
    proto.COM_V_NULL: "NULL",
    proto.COM_V_I2: "I2",
    proto.COM_V_I4: "I4",
    proto.COM_V_R4: "R4",
    proto.COM_V_R8: "R8",
    proto.COM_V_CY: "CY",
    proto.COM_V_DATE: "DATE",
    proto.COM_V_BSTR: "BSTR",
    proto.COM_V_DISPATCH: "DISPATCH",
    proto.COM_V_ERROR: "ERROR",
    proto.COM_V_BOOL: "BOOL",
    proto.COM_V_UI1: "UI1",
    proto.COM_V_MISSING: "MISSING",
    proto.COM_V_COERCED: "COERCED",
    proto.COM_V_UNSUPPORTED: "UNSUPPORTED",
    proto.COM_V_ARRAY: "ARRAY",
}


@dataclass(frozen=True)
class Array:
    """The content of an ARRAY value.

    `bounds` has the lower bound and the count of each dimension, one or
    two of them. `items` are the elements in the order of the wire: for
    two dimensions row by row, the second index changes fastest.
    """

    bounds: tuple[tuple[int, int], ...]
    items: tuple[Value, ...]


@dataclass(frozen=True)
class Value:
    """One value: the tag (`proto.COM_V_*`) and its content.

    `value` by tag:
      EMPTY, NULL, MISSING, UNSUPPORTED   None
      I2, I4, UI1                         int
      R4, R8                              float
      CY                                  int: the amount times 10000
      DATE                                float: days since 1899-12-30
      BSTR, COERCED                       str
      DISPATCH                            int: the handle, 0 for no object
      ERROR                               int: the SCODE, unsigned
      BOOL                                bool
      ARRAY                               Array
    `vt` is the VARTYPE of a COERCED or UNSUPPORTED value, else 0.
    """

    tag: int
    value: object = None
    vt: int = 0


def empty() -> Value:
    return Value(proto.COM_V_EMPTY)


def null() -> Value:
    return Value(proto.COM_V_NULL)


def missing() -> Value:
    return Value(proto.COM_V_MISSING)


def i2(number: int) -> Value:
    return Value(proto.COM_V_I2, number)


def i4(number: int) -> Value:
    return Value(proto.COM_V_I4, number)


def r4(number: float) -> Value:
    return Value(proto.COM_V_R4, number)


def r8(number: float) -> Value:
    return Value(proto.COM_V_R8, number)


def cy(scaled: int) -> Value:
    return Value(proto.COM_V_CY, scaled)


def date(days: float) -> Value:
    return Value(proto.COM_V_DATE, days)


def bstr(text: str) -> Value:
    return Value(proto.COM_V_BSTR, text)


def dispatch(handle: int) -> Value:
    return Value(proto.COM_V_DISPATCH, handle)


def error(scode: int) -> Value:
    return Value(proto.COM_V_ERROR, scode)


def boolean(flag: bool) -> Value:
    return Value(proto.COM_V_BOOL, flag)


def ui1(number: int) -> Value:
    return Value(proto.COM_V_UI1, number)


def coerced(vt: int, text: str) -> Value:
    return Value(proto.COM_V_COERCED, text, vt)


def unsupported(vt: int) -> Value:
    return Value(proto.COM_V_UNSUPPORTED, None, vt)


def array(items: Sequence[Value], lower: int = 0) -> Value:
    """An array of one dimension."""
    return Value(proto.COM_V_ARRAY, Array(((lower, len(items)),), tuple(items)))


def array2(rows: Sequence[Sequence[Value]], lower: tuple[int, int] = (0, 0)) -> Value:
    """An array of two dimensions from rows of the same length."""
    width = len(rows[0]) if rows else 0
    if any(len(row) != width for row in rows):
        raise ValueError("the rows of an array differ in length")
    items = tuple(item for row in rows for item in row)
    bounds = ((lower[0], len(rows)), (lower[1], width))
    return Value(proto.COM_V_ARRAY, Array(bounds, items))


def encode16(text: str) -> bytes:
    """The UTF-16LE bytes of a text; a lone surrogate becomes its unit."""
    return text.encode("utf-16-le", "surrogatepass")


def decode16(data: bytes) -> str:
    """The text of UTF-16LE bytes. Raises PayloadError for an odd length."""
    if len(data) % 2:
        raise PayloadError(f"UTF-16 text of {len(data)} bytes: an odd length")
    return data.decode("utf-16-le", "surrogatepass")


def pack_name(name: str) -> bytes:
    """A `str` field with UTF-16LE text."""
    return pack_str(encode16(name))


# ---- values ---------------------------------------------------------------


def _tag_name(tag: int) -> str:
    return TAG_NAMES.get(tag, f"tag {tag:#04x}")


def _integer(value: Value, low: int, high: int) -> int:
    number = value.value
    if isinstance(number, bool) or not isinstance(number, int):
        raise TypeError(f"{_tag_name(value.tag)} needs an integer, not {number!r}")
    if not low <= number <= high:
        raise ValueError(f"{number} is outside the range of {_tag_name(value.tag)}")
    return number


def _real(value: Value) -> float:
    number = value.value
    if isinstance(number, bool) or not isinstance(number, (int, float)):
        raise TypeError(f"{_tag_name(value.tag)} needs a number, not {number!r}")
    return float(number)


def _text(value: Value) -> bytes:
    if not isinstance(value.value, str):
        raise TypeError(f"{_tag_name(value.tag)} needs text, not {value.value!r}")
    return encode16(value.value)


def _pack_array(content: object, request: bool, depth: int) -> bytes:
    if not isinstance(content, Array):
        raise TypeError(f"ARRAY needs an Array, not {content!r}")
    if depth > proto.COM_MAX_DEPTH:
        raise ValueError(
            f"arrays inside arrays: more than {proto.COM_MAX_DEPTH} levels"
        )
    if len(content.bounds) not in (1, 2):
        raise ValueError(f"an array of {len(content.bounds)} dimensions")
    out = [bytes([len(content.bounds)])]
    total = 1
    for lower, count in content.bounds:
        if not -0x80000000 <= lower <= 0x7FFFFFFF or not 0 <= count <= 0xFFFFFFFF:
            raise ValueError(f"array bounds {lower}, {count} do not fit 32 bits")
        if request and count > proto.COM_MAX_COUNT:
            raise ValueError(
                f"an array dimension of {count} elements: an argument has at "
                f"most {proto.COM_MAX_COUNT}"
            )
        if request and count and lower + count - 1 > 0x7FFFFFFF:
            raise ValueError(
                f"the last index of an array dimension, {lower + count - 1}, "
                "is above 2147483647"
            )
        out.append(_I32.pack(lower) + pack_u32(count))
        total *= count
    if total != len(content.items):
        raise ValueError(
            f"an array of {total} elements by its bounds has {len(content.items)}"
        )
    for item in content.items:
        if item.tag == proto.COM_V_MISSING:
            raise ValueError("MISSING is an argument, not an element of an array")
        out.append(_pack(item, request, depth + 1))
    return b"".join(out)


def _pack(value: Value, request: bool, depth: int) -> bytes:
    tag = value.tag
    if tag not in TAG_NAMES:
        raise ValueError(f"no value has the tag {tag:#04x}")
    if request and tag in _ONLY_RESPONSE:
        raise ValueError(f"{_tag_name(tag)} is a value of a response only")
    if not request and tag in _ONLY_REQUEST:
        raise ValueError(f"{_tag_name(tag)} is a value of a request only")
    head = bytes([tag])
    if tag in _NO_CONTENT:
        return head
    if tag == proto.COM_V_I2:
        return head + _I16.pack(_integer(value, -0x8000, 0x7FFF))
    if tag == proto.COM_V_I4:
        return head + _I32.pack(_integer(value, -0x80000000, 0x7FFFFFFF))
    if tag == proto.COM_V_R4:
        try:
            return head + _R4.pack(_real(value))
        except OverflowError:
            raise ValueError(f"{value.value!r} does not fit an R4") from None
    if tag in (proto.COM_V_R8, proto.COM_V_DATE):
        return head + _R8.pack(_real(value))
    if tag == proto.COM_V_CY:
        return head + _I64.pack(
            _integer(value, -0x8000000000000000, 0x7FFFFFFFFFFFFFFF)
        )
    if tag == proto.COM_V_BSTR:
        return head + pack_blob(_text(value))
    if tag in (proto.COM_V_DISPATCH, proto.COM_V_ERROR):
        return head + pack_u32(_integer(value, 0, 0xFFFFFFFF))
    if tag == proto.COM_V_BOOL:
        if not isinstance(value.value, bool):
            raise TypeError(f"BOOL needs true or false, not {value.value!r}")
        return head + bytes([1 if value.value else 0])
    if tag == proto.COM_V_UI1:
        return head + bytes([_integer(value, 0, 0xFF)])
    if tag == proto.COM_V_COERCED:
        return head + _U16.pack(value.vt) + pack_blob(_text(value))
    if tag == proto.COM_V_UNSUPPORTED:
        return head + _U16.pack(value.vt)
    return head + _pack_array(value.value, request, depth)


def pack_value(value: Value, *, request: bool = True) -> bytes:
    """The bytes of a value: of a request, or with `request=False` of a
    response (what a daemon sends).

    Raises ValueError when the value cannot be sent on that side or does
    not fit its type, and TypeError when its content is of another Python
    type than the tag takes.
    """
    return _pack(value, request, 1)


def _parse_array(cursor: Cursor, request: bool, depth: int) -> Array:
    if depth > proto.COM_MAX_DEPTH:
        raise PayloadError(
            f"arrays inside arrays: more than {proto.COM_MAX_DEPTH} levels"
        )
    dims = cursor.u8()
    if dims not in (1, 2):
        raise PayloadError(f"an array of {dims} dimensions")
    bounds = []
    total = 1
    for _ in range(dims):
        lower, count = cursor.i32(), cursor.u32()
        if request and count > proto.COM_MAX_COUNT:
            raise PayloadError(
                f"an array dimension of more than {proto.COM_MAX_COUNT} elements"
            )
        if request and count and lower + count - 1 > 0x7FFFFFFF:
            raise PayloadError(
                "the last index of an array dimension is above 2147483647"
            )
        bounds.append((lower, count))
        total *= count
    # Every element has at least its tag.
    if total > cursor.remaining:
        raise PayloadError(f"an array of {total} elements in {cursor.remaining} bytes")
    items = []
    for _ in range(total):
        item = _parse(cursor, request, depth + 1)
        if item.tag == proto.COM_V_MISSING:
            raise PayloadError("MISSING inside an array")
        items.append(item)
    return Array(tuple(bounds), tuple(items))


def _parse(cursor: Cursor, request: bool, depth: int) -> Value:
    tag = cursor.u8()
    if tag not in TAG_NAMES:
        raise PayloadError(f"no value has the tag {tag:#04x}")
    if request and tag in _ONLY_RESPONSE:
        raise PayloadError(f"{_tag_name(tag)} in a request")
    if not request and tag in _ONLY_REQUEST:
        raise PayloadError(f"{_tag_name(tag)} in a response")
    if tag in _NO_CONTENT:
        return Value(tag)
    if tag == proto.COM_V_I2:
        return Value(tag, _I16.unpack(cursor.take(2))[0])
    if tag == proto.COM_V_I4:
        return Value(tag, cursor.i32())
    if tag == proto.COM_V_R4:
        return Value(tag, _R4.unpack(cursor.take(4))[0])
    if tag in (proto.COM_V_R8, proto.COM_V_DATE):
        return Value(tag, _R8.unpack(cursor.take(8))[0])
    if tag == proto.COM_V_CY:
        return Value(tag, _I64.unpack(cursor.take(8))[0])
    if tag == proto.COM_V_BSTR:
        return Value(tag, decode16(cursor.blob()))
    if tag in (proto.COM_V_DISPATCH, proto.COM_V_ERROR):
        return Value(tag, cursor.u32())
    if tag == proto.COM_V_BOOL:
        flag = cursor.u8()
        if flag not in (0, 1):
            raise PayloadError(f"a BOOL of {flag}")
        return Value(tag, bool(flag))
    if tag == proto.COM_V_UI1:
        return Value(tag, cursor.u8())
    if tag == proto.COM_V_COERCED:
        vt = cursor.u16()
        return Value(tag, decode16(cursor.blob()), vt)
    if tag == proto.COM_V_UNSUPPORTED:
        return Value(tag, None, cursor.u16())
    return Value(tag, _parse_array(cursor, request, depth))


def parse_value(cursor: Cursor, *, request: bool = False) -> Value:
    """Reads one value of a response, or with `request=True` one argument
    of a request (what a daemon receives).

    Raises PayloadError when the bytes are no value of that side.
    """
    return _parse(cursor, request, 1)


# ---- commands -------------------------------------------------------------


def pack_create(name: str, context: int = 0) -> bytes:
    """COM_CREATE: a ProgID or a CLSID in braces; `proto.COM_CTX_*`."""
    return pack_name(name) + pack_u32(context)


def pack_get_active(name: str) -> bytes:
    return pack_name(name)


def pack_handle(handle: int) -> bytes:
    """The request of COM_RELEASE."""
    return pack_u32(handle)


def parse_handle(payload: bytes) -> int:
    """The response of COM_CREATE and COM_GET_ACTIVE."""
    cursor = Cursor(payload)
    handle = cursor.u32()
    cursor.expect_end()
    return handle


def pack_invoke(
    handle: int,
    flags: int,
    member: str | int,
    args: Sequence[Value] = (),
    lcid: int = 0,
) -> bytes:
    """COM_INVOKE. `member` is the name, or the DISPID as an integer.

    The arguments are in the order of the call; with COM_PUT or COM_PUTREF
    the last one is the new value of the property.
    """
    if isinstance(member, str):
        if not member:
            raise ValueError("the name of a member is empty")
        name, dispid = member, 0
    else:
        name, dispid = "", member
    if len(args) > proto.COM_MAX_ARGS:
        raise ValueError(
            f"{len(args)} arguments; a call has at most {proto.COM_MAX_ARGS}"
        )
    return b"".join(
        [
            struct.pack("<IHIi", handle, flags, lcid, dispid),
            pack_name(name),
            _U16.pack(len(args)),
            *(pack_value(arg) for arg in args),
        ]
    )


def parse_invoke(payload: bytes) -> tuple[int, Value]:
    """Returns the DISPID that was called and the result of the member."""
    cursor = Cursor(payload)
    dispid = cursor.i32()
    value = parse_value(cursor)
    cursor.expect_end()
    return dispid, value


@dataclass(frozen=True)
class ExcepInfo:
    """The EXCEPINFO of an Invoke that returned DISP_E_EXCEPTION."""

    code: int
    scode: int
    source: str
    description: str
    help_file: str
    help_context: int


@dataclass(frozen=True)
class Failure:
    """The payload of an E_HRESULT response.

    `arg` is the argument that Invoke named as wrong, counted from 0 in
    the order of the request, or None.
    """

    hresult: int
    step: int
    fault: int
    arg: int | None
    info: ExcepInfo | None


def parse_failure(payload: bytes) -> Failure:
    cursor = Cursor(payload)
    hresult, step, fault, arg, has_info = _FAILURE.unpack(cursor.take(_FAILURE.size))
    info = None
    if has_info:
        code, scode = cursor.u16(), cursor.u32()
        source = decode16(cursor.blob())
        description = decode16(cursor.blob())
        help_file = decode16(cursor.blob())
        info = ExcepInfo(code, scode, source, description, help_file, cursor.u32())
    cursor.expect_end()
    return Failure(hresult, step, fault, None if arg == NO_ARG else arg, info)


def pack_members(handle: int, max_items: int = 0) -> bytes:
    return struct.pack("<II", handle, max_items)


@dataclass(frozen=True)
class Member:
    """One function or variable of the type information.

    `names` has the name of the member, then the names of its parameters
    as far as the type information has them.
    """

    id: int
    kinds: int
    vt: int
    nparams: int
    nopt: int
    names: tuple[str, ...]


@dataclass(frozen=True)
class Members:
    truncated: bool
    type_kind: int
    type_name: str
    members: tuple[Member, ...]


def parse_members(payload: bytes) -> Members:
    cursor = Cursor(payload)
    truncated = bool(cursor.u8())
    type_kind = cursor.u16()
    type_name = decode16(cursor.str_bytes())
    members = []
    for _ in range(cursor.u32()):
        member_id = cursor.i32()
        kinds, vt, nparams = cursor.u16(), cursor.u16(), cursor.u16()
        nopt = _I16.unpack(cursor.take(2))[0]
        names = tuple(decode16(cursor.str_bytes()) for _ in range(cursor.u16()))
        members.append(Member(member_id, kinds, vt, nparams, nopt, names))
    cursor.expect_end()
    return Members(truncated, type_kind, type_name, tuple(members))


def pack_result(req_id: int = 0) -> bytes:
    """COM_RESULT; 0 asks for the late result of whichever request."""
    return pack_u32(req_id)


@dataclass(frozen=True)
class LateResult:
    """The response of COM_RESULT.

    `state` is `proto.COM_RES_*`. COM_RES_NONE: the other fields are 0 and
    empty. COM_RES_THIS: the request, its command, and the status and the
    payload of the response that it would have got. COM_RES_OTHER: the
    request and the command of the late result that the session has.
    """

    state: int
    req_id: int = 0
    cmd: int = 0
    status: int = 0
    payload: bytes = b""


def parse_result(payload: bytes) -> LateResult:
    cursor = Cursor(payload)
    state = cursor.u8()
    if state == proto.COM_RES_NONE:
        result = LateResult(state)
    elif state == proto.COM_RES_THIS:
        req_id, cmd, status = cursor.u32(), cursor.u16(), cursor.u16()
        return LateResult(state, req_id, cmd, status, cursor.rest())
    elif state == proto.COM_RES_OTHER:
        result = LateResult(state, cursor.u32(), cursor.u16())
    else:
        raise PayloadError(f"COM_RESULT with the state {state}")
    cursor.expect_end()
    return result
