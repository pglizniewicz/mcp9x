"""The JSON form of the values of the COM commands.

The COM tools take their arguments as JSON and return JSON. `to_value`
turns an argument into a `commsg.Value`, `from_value` the value of a
response into JSON.

An argument:

    true, false              BOOL
    an integer of 32 bits    I4; another integer is refused
    a number with a fraction R8
    a text                   BSTR
    null                     NULL
    a list                   ARRAY of one dimension with the lower bound 0
    an object                the value that its `type` names:

    {"type": "empty"}  {"type": "null"}
    {"type": "missing"}                  an optional argument left out
    {"type": "i2", "value": 5}           also i4, ui1
    {"type": "r4", "value": 1.5}         also r8; "nan", "inf" and "-inf"
                                         as text
    {"type": "bstr", "value": "text"}    or "utf16": the hex of the
                                         UTF-16LE bytes
    {"type": "bool", "value": true}
    {"type": "cy", "value": "12.3456"}   decimal text or a number
    {"type": "date", "value": "1999-12-31T23:59:59"}
                                         or "days": the DATE as a number
    {"type": "error", "value": "0x80020004"}
    {"type": "object", "handle": 3073}   null for no object
    {"type": "array", "lower": 1, "items": [...]}
    {"type": "array", "lower": [1, 1], "rows": [[...], [...]]}

An array of two dimensions that has no element cannot show both of its
counts in `rows`. As an argument it is `rows` with a list for each row,
which is empty, or an empty `rows` with `columns`, the number of columns,
and `row_count`, the number of rows; a key that is absent stands for 0. A
result has the second form: {"type": "array", "lower": [0, 0], "rows": [],
"columns": 0, "row_count": 3}, without `row_count` when the array has no
row.

A result has the short form when the same JSON, passed back as an
argument, gives a value that is equal for a server that converts numbers:
an I2, I4 or UI1 is an integer, an R4 or R8 is a number, a BSTR is a
text, a BOOL is true or false, NULL is null, and an array of one
dimension with the lower bound 0 is a list. An R4 or R8 that is a NaN or
an infinity is the object of its type, with "nan", "inf" or "-inf" as its
value. Every other value is the object of its type, and two types exist
in results only:

    {"type": "coerced", "vt": 20, "vt_name": "I8", "text": "5"}
    {"type": "unsupported", "vt": 29, "vt_name": "USERDEFINED"}

What the short form does not keep: an I2 or UI1 that is passed back is
sent as I4 and an R4 as R8, and a client that writes the number 2.0 as 2
turns an R8 into an I4. The objects of the other types give the same value
when they are passed back as arguments.

Two values have a second key, because the first cannot represent every
case:

* A DATE has `value`, the moment as ISO 8601 text to the millisecond, and
  `days`, the number itself. An argument with both is read from `days`
  when the two name the same millisecond, and is refused otherwise.
  `value` is absent when the number is no moment that `datetime` has.
* A BSTR with half of a surrogate pair is no text that UTF-8 can carry.
  It is the object of the type bstr: `value` has U+FFFD in place of each
  half, and `utf16` has the hex of the UTF-16LE bytes.
"""

from __future__ import annotations

import decimal
import math
import struct
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta

from . import commsg, proto
from .commsg import Array, Value

_I4_MIN, _I4_MAX = -0x80000000, 0x7FFFFFFF
_I64_MIN, _I64_MAX = -0x8000000000000000, 0x7FFFFFFFFFFFFFFF
_U32_MAX = 0xFFFFFFFF
# Day 0 of a DATE.
_EPOCH = datetime(1899, 12, 30)
_DAY_MS = 86_400_000
_DAY_US = 86_400_000_000
# The decimal places of a CY.
_CY_PLACES = 4
_NON_FINITE = {"nan": math.nan, "inf": math.inf, "-inf": -math.inf}

# Names of the VARTYPE numbers (wtypes.h), without the prefix VT_.
_VT_NAMES = {
    0: "EMPTY",
    1: "NULL",
    2: "I2",
    3: "I4",
    4: "R4",
    5: "R8",
    6: "CY",
    7: "DATE",
    8: "BSTR",
    9: "DISPATCH",
    10: "ERROR",
    11: "BOOL",
    12: "VARIANT",
    13: "UNKNOWN",
    14: "DECIMAL",
    16: "I1",
    17: "UI1",
    18: "UI2",
    19: "UI4",
    20: "I8",
    21: "UI8",
    22: "INT",
    23: "UINT",
    24: "VOID",
    25: "HRESULT",
    26: "PTR",
    27: "SAFEARRAY",
    28: "CARRAY",
    29: "USERDEFINED",
    30: "LPSTR",
    31: "LPWSTR",
    36: "RECORD",
}
_VT_FLAGS = {0x1000: "VECTOR", 0x2000: "ARRAY", 0x4000: "BYREF"}
_VT_TYPE_MASK = 0x0FFF


class NotAValue(ValueError):
    """A JSON argument that is no value of a COM request; the text says why."""


def vt_name(vt: int) -> str:
    """The name of a VARTYPE, for example "BSTR" or "I4|BYREF"."""
    base = vt & _VT_TYPE_MASK
    parts = [_VT_NAMES.get(base, f"vt {base}")]
    parts += [name for bit, name in _VT_FLAGS.items() if vt & bit]
    rest = vt & ~_VT_TYPE_MASK & ~sum(_VT_FLAGS)
    if rest:
        parts.append(f"0x{rest:X}")
    return "|".join(parts)


def has_half_pair(text: str) -> bool:
    """True when the text has half of a surrogate pair."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return True
    return False


def clean(text: str) -> str:
    """The text with U+FFFD in place of every half of a surrogate pair.

    A name or a text of the guest is a sequence of 16-bit units, and
    `commsg.decode16` keeps half of a pair as a lone surrogate. A result
    of a tool is sent as UTF-8, which has no form for one.
    """
    if not has_half_pair(text):
        return text
    return commsg.encode16(text).decode("utf-16-le", "replace")


# ---- DATE and CY ------------------------------------------------------------


def date_days(text: str) -> float:
    """The DATE of a moment given as ISO 8601 text without a time zone.

    The whole part of a DATE is the day, counted from 1899-12-30, and the
    fraction is the time of day. The fraction counts forward within the
    day for a negative value too: -1.25 is 1899-12-29 06:00.

    Raises ValueError when the text is no such moment.
    """
    moment = datetime.fromisoformat(text.strip())
    if moment.tzinfo is not None:
        raise ValueError("a DATE has no time zone")
    delta = moment - _EPOCH
    fraction = (delta.seconds * 1_000_000 + delta.microseconds) / _DAY_US
    return delta.days + fraction if delta.days >= 0 else delta.days - fraction


def date_text(days: float) -> str | None:
    """The moment of a DATE as ISO 8601 text, rounded to the millisecond.

    None for a number that is no moment of `datetime`: a NaN, an infinity
    or a day outside the years 1 to 9999.
    """
    if not math.isfinite(days):
        return None
    whole = math.trunc(days)
    milliseconds = round(abs(days - whole) * _DAY_MS)
    try:
        moment = _EPOCH + timedelta(days=whole, milliseconds=milliseconds)
    except OverflowError:
        return None
    return moment.isoformat(
        timespec="milliseconds" if moment.microsecond else "seconds"
    )


def cy_scaled(amount: object) -> int:
    """The content of a CY, the amount times 10000, converted exactly.

    `amount` is decimal text or a number; a float is taken by its shortest
    decimal form (0.1 is one tenth). Raises ValueError for an amount with
    more than four decimal places or outside the 64 bits of a CY, and
    TypeError for another kind of JSON value.
    """
    if isinstance(amount, bool) or not isinstance(amount, (int, float, str)):
        raise TypeError("the amount is decimal text or a number")
    text = amount.strip() if isinstance(amount, str) else str(amount)
    try:
        number = decimal.Decimal(text)
    except decimal.InvalidOperation:
        raise ValueError(f"{text!r} is no decimal number") from None
    if not number.is_finite():
        raise ValueError(f"{text!r} is no amount")
    # 15 digits before the point are the most that 64 bits hold.
    if number and number.adjusted() > 15:
        raise ValueError(f"{text} is outside the range of a CY")
    with decimal.localcontext() as context:
        context.prec = 60
        scaled = number.scaleb(_CY_PLACES)
        if scaled != scaled.to_integral_value():
            raise ValueError(
                f"{text} has more than {_CY_PLACES} decimal places; a CY has no more"
            )
        result = int(scaled)
    if not _I64_MIN <= result <= _I64_MAX:
        raise ValueError(f"{text} is outside the range of a CY")
    return result


def cy_text(scaled: int) -> str:
    """The amount of a CY as decimal text, for example "-12.5"."""
    whole, part = divmod(abs(scaled), 10**_CY_PLACES)
    text = f"{whole}.{part:0{_CY_PLACES}d}".rstrip("0").rstrip(".")
    return f"-{text}" if scaled < 0 else text


# ---- an argument --------------------------------------------------------------


def _integer(value: object, what: str, low: int, high: int, name: str) -> int:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, bool) or not isinstance(value, int):
        raise NotAValue(f"{what}: {name} needs an integer, not {value!r}")
    if not low <= value <= high:
        raise NotAValue(f"{what}: {value} is outside the range of {name}")
    return value


def _real(value: object, what: str, name: str) -> float:
    if isinstance(value, str) and value.strip().lower() in _NON_FINITE:
        return _NON_FINITE[value.strip().lower()]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise NotAValue(
            f"{what}: {name} needs a number, or 'nan', 'inf' or '-inf', not {value!r}"
        )
    try:
        return float(value)
    except OverflowError:
        raise NotAValue(f"{what}: {value} is outside the range of {name}") from None


def _keys(data: Mapping[str, object], what: str, kind: str, *allowed: str) -> None:
    """Refuses a key that the type does not have."""
    for key in data:
        if key != "type" and key not in allowed:
            names = ", ".join(f"`{name}`" for name in allowed) or "no key but `type`"
            raise NotAValue(
                f"{what}: a value of the type {kind} has {names}, not {key!r}"
            )


def _content(data: Mapping[str, object], what: str, kind: str) -> object:
    """The `value` of a type that has this key and no other."""
    _keys(data, what, kind, "value")
    if "value" not in data:
        raise NotAValue(f"{what}: a value of the type {kind} needs `value`")
    return data["value"]


def _bound(lower: object, count: int, what: str) -> int:
    start = _integer(lower, what, _I4_MIN, _I4_MAX, "a lower bound")
    if count > proto.COM_MAX_COUNT:
        raise NotAValue(
            f"{what}: a dimension of {count} elements; an argument has at most "
            f"{proto.COM_MAX_COUNT}"
        )
    if count and start + count - 1 > _I4_MAX:
        raise NotAValue(
            f"{what}: the last index, {start + count - 1}, is above {_I4_MAX}"
        )
    return start


def _elements(items: Sequence[object], what: str, depth: int) -> tuple[Value, ...]:
    return tuple(
        _convert(item, f"{what}[{index}]", depth + 1, element=True)
        for index, item in enumerate(items)
    )


def _array(items: object, lower: object, what: str, depth: int) -> Value:
    """An array of one dimension at the level `depth` of arrays."""
    if not isinstance(items, (list, tuple)):
        raise NotAValue(f"{what}: `items` is a list")
    if depth > proto.COM_MAX_DEPTH:
        raise NotAValue(
            f"{what}: arrays inside arrays have at most {proto.COM_MAX_DEPTH} levels"
        )
    if isinstance(lower, (list, tuple)):
        if len(lower) != 1:
            raise NotAValue(f"{what}: `items` has one dimension and one lower bound")
        lower = lower[0]
    start = _bound(lower, len(items), what)
    content = Array(((start, len(items)),), _elements(items, what, depth))
    return Value(proto.COM_V_ARRAY, content)


def _table(data: Mapping[str, object], what: str, depth: int) -> Value:
    """An array of two dimensions from `rows`."""
    _keys(data, what, "array", "lower", "rows", "columns", "row_count")
    rows = data["rows"]
    if not isinstance(rows, (list, tuple)) or not all(
        isinstance(row, (list, tuple)) for row in rows
    ):
        raise NotAValue(f"{what}: `rows` is a list of lists")
    if depth > proto.COM_MAX_DEPTH:
        raise NotAValue(
            f"{what}: arrays inside arrays have at most {proto.COM_MAX_DEPTH} levels"
        )
    width = len(rows[0]) if rows else 0
    if any(len(row) != width for row in rows):
        raise NotAValue(f"{what}: the rows differ in length")
    if "columns" in data:
        columns = _integer(data["columns"], what, 0, _U32_MAX, "`columns`")
        if rows and columns != width:
            raise NotAValue(
                f"{what}: `columns` is {columns} and the rows have {width} elements"
            )
        width = columns
    height = len(rows)
    if "row_count" in data:
        height = _integer(data["row_count"], what, 0, _U32_MAX, "`row_count`")
        if rows and height != len(rows):
            raise NotAValue(
                f"{what}: `row_count` is {height} and `rows` has {len(rows)} rows"
            )
        if not rows and height and width:
            raise NotAValue(
                f"{what}: {height} rows of {width} elements, and `rows` has none"
            )
    lower = data.get("lower", (0, 0))
    if not isinstance(lower, (list, tuple)) or len(lower) != 2:
        raise NotAValue(
            f"{what}: `lower` of an array with `rows` is a list of two lower bounds"
        )
    bounds = (
        (_bound(lower[0], height, what), height),
        (_bound(lower[1], width, what), width),
    )
    items: list[Value] = []
    for index, row in enumerate(rows):
        items += _elements(row, f"{what}.rows[{index}]", depth)
    return Value(proto.COM_V_ARRAY, Array(bounds, tuple(items)))


def _typed_array(data: Mapping[str, object], what: str, depth: int) -> Value:
    if ("items" in data) == ("rows" in data):
        raise NotAValue(
            f"{what}: an array has `items` for one dimension or `rows` for two"
        )
    if "rows" in data:
        return _table(data, what, depth)
    _keys(data, what, "array", "lower", "items")
    return _array(data["items"], data.get("lower", 0), f"{what}.items", depth)


def _typed_r4(data: Mapping[str, object], what: str) -> Value:
    number = _real(_content(data, what, "r4"), what, "R4")
    try:
        struct.pack("<f", number)
    except OverflowError:
        raise NotAValue(f"{what}: {number} is outside the range of R4") from None
    return commsg.r4(number)


def _typed_bstr(data: Mapping[str, object], what: str) -> Value:
    _keys(data, what, "bstr", "value", "utf16")
    text = data.get("value")
    if "utf16" not in data:
        if not isinstance(text, str):
            raise NotAValue(f"{what}: a value of the type bstr needs a text in `value`")
        return commsg.bstr(text)
    units = data["utf16"]
    try:
        if not isinstance(units, str):
            raise TypeError
        exact = commsg.decode16(bytes.fromhex(units))
    except (TypeError, ValueError):
        raise NotAValue(
            f"{what}: `utf16` is the hex of UTF-16LE bytes, an even number of them"
        ) from None
    if "value" in data and (not isinstance(text, str) or clean(text) != clean(exact)):
        raise NotAValue(
            f"{what}: `value` and `utf16` are different texts; give one of them"
        )
    return commsg.bstr(exact)


def _typed_cy(data: Mapping[str, object], what: str) -> Value:
    try:
        return commsg.cy(cy_scaled(_content(data, what, "cy")))
    except NotAValue:
        raise
    except (TypeError, ValueError) as exc:
        raise NotAValue(f"{what}: {exc}") from None


def _typed_date(data: Mapping[str, object], what: str) -> Value:
    _keys(data, what, "date", "value", "days")
    days = _real(data["days"], what, "`days`") if "days" in data else None
    if "value" not in data:
        if days is None:
            raise NotAValue(
                f"{what}: a value of the type date needs `value`, ISO 8601 text "
                "such as '1999-12-31T23:59:59', or `days`"
            )
        return commsg.date(days)
    text = data["value"]
    try:
        if not isinstance(text, str):
            raise TypeError
        moment = date_days(text)
    except (TypeError, ValueError) as exc:
        reason = f" ({exc})" if str(exc) else ""
        raise NotAValue(
            f"{what}: {text!r} is no ISO 8601 date or date and time without a "
            f"time zone, such as '1999-12-31T23:59:59'{reason}"
        ) from None
    if days is None:
        return commsg.date(moment)
    if date_text(days) != date_text(moment):
        raise NotAValue(
            f"{what}: `value` and `days` are different moments; give one of them"
        )
    return commsg.date(days)


def _typed_error(data: Mapping[str, object], what: str) -> Value:
    scode = _content(data, what, "error")
    if isinstance(scode, str):
        try:
            scode = int(scode.strip(), 0)
        except ValueError:
            raise NotAValue(f"{what}: {scode!r} is no number") from None
    number = _integer(scode, what, _I4_MIN, _U32_MAX, "an SCODE")
    return commsg.error(number & _U32_MAX)


def _typed_object(data: Mapping[str, object], what: str) -> Value:
    _keys(data, what, "object", "handle")
    if "handle" not in data:
        raise NotAValue(
            f"{what}: a value of the type object needs `handle`; null is no object"
        )
    handle = data["handle"]
    if handle is None:
        return commsg.dispatch(0)
    return commsg.dispatch(_integer(handle, what, 1, _U32_MAX, "a handle"))


def _typed(data: Mapping[str, object], what: str, depth: int, element: bool) -> Value:
    kind = data.get("type")
    if not isinstance(kind, str):
        raise NotAValue(
            f"{what}: an object needs `type`, one of {', '.join(ARGUMENT_TYPES)}"
        )
    kind = kind.strip().lower()
    if kind in ("empty", "null", "missing"):
        _keys(data, what, kind)
        if kind == "missing":
            if element:
                raise NotAValue(
                    f"{what}: missing is an argument, not an element of an array"
                )
            return commsg.missing()
        return commsg.empty() if kind == "empty" else commsg.null()
    if kind == "i2":
        number = _content(data, what, kind)
        return commsg.i2(_integer(number, what, -0x8000, 0x7FFF, "I2"))
    if kind == "i4":
        number = _content(data, what, kind)
        return commsg.i4(_integer(number, what, _I4_MIN, _I4_MAX, "I4"))
    if kind == "ui1":
        return commsg.ui1(_integer(_content(data, what, kind), what, 0, 0xFF, "UI1"))
    if kind == "r4":
        return _typed_r4(data, what)
    if kind == "r8":
        return commsg.r8(_real(_content(data, what, kind), what, "R8"))
    if kind == "bstr":
        return _typed_bstr(data, what)
    if kind == "bool":
        flag = _content(data, what, kind)
        if not isinstance(flag, bool):
            raise NotAValue(f"{what}: BOOL needs true or false, not {flag!r}")
        return commsg.boolean(flag)
    if kind == "cy":
        return _typed_cy(data, what)
    if kind == "date":
        return _typed_date(data, what)
    if kind == "error":
        return _typed_error(data, what)
    if kind == "object":
        return _typed_object(data, what)
    if kind == "array":
        return _typed_array(data, what, depth)
    if kind in ("coerced", "unsupported"):
        raise NotAValue(
            f"{what}: a value of the type {kind} comes in results only: the "
            "protocol does not carry its type. Give the value in one of the "
            f"types {', '.join(ARGUMENT_TYPES)}"
        )
    raise NotAValue(
        f"{what}: no type {kind!r}; the types are {', '.join(ARGUMENT_TYPES)}"
    )


def _convert(data: object, what: str, depth: int, element: bool) -> Value:
    if data is None:
        return commsg.null()
    if isinstance(data, bool):
        return commsg.boolean(data)
    if isinstance(data, int):
        if not _I4_MIN <= data <= _I4_MAX:
            raise NotAValue(
                f"{what}: the integer {data} does not fit the 32 bits of I4. Give "
                "its type, for example {'type': 'r8', 'value': " + str(data) + "}, "
                "or the types cy or error"
            )
        return commsg.i4(data)
    if isinstance(data, float):
        return commsg.r8(data)
    if isinstance(data, str):
        return commsg.bstr(data)
    if isinstance(data, (list, tuple)):
        return _array(data, 0, what, depth)
    if isinstance(data, Mapping):
        return _typed(data, what, depth, element)
    raise NotAValue(f"{what}: {type(data).__name__} is no JSON value")


# The values of `type` in an argument.
ARGUMENT_TYPES = (
    "empty",
    "null",
    "missing",
    "i2",
    "i4",
    "r4",
    "r8",
    "ui1",
    "bstr",
    "bool",
    "cy",
    "date",
    "error",
    "object",
    "array",
)


def to_value(data: object, what: str = "value") -> Value:
    """The value of a JSON argument.

    `what` names the argument in the text of a refusal. Raises NotAValue
    when the JSON is no value of a request.
    """
    return _convert(data, what, 1, element=False)


# ---- a result -------------------------------------------------------------------


def _number(number: float) -> float | str:
    """A number as JSON has it: a NaN and the infinities as text."""
    if math.isnan(number):
        return "nan"
    if math.isinf(number):
        return "inf" if number > 0 else "-inf"
    return number


def _text(text: str, key: str) -> dict[str, object]:
    """The keys of a text: `utf16` too when the text has half of a pair."""
    if not has_half_pair(text):
        return {key: text}
    return {key: clean(text), "utf16": commsg.encode16(text).hex()}


def _from_array(content: Array) -> object:
    items = [from_value(item) for item in content.items]
    if len(content.bounds) == 1:
        lower = content.bounds[0][0]
        if lower == 0:
            return items
        return {"type": "array", "lower": lower, "items": items}
    (first, rows), (second, columns) = content.bounds
    table: dict[str, object] = {"type": "array", "lower": [first, second]}
    if items:
        table["rows"] = [
            items[row * columns : (row + 1) * columns] for row in range(rows)
        ]
        return table
    # No element: `rows` is empty, and the two counts are named. A list
    # with one empty list for each row would have as many entries as the
    # server gave the array rows, which is up to 4294967295.
    table["rows"] = []
    table["columns"] = columns
    if rows:
        table["row_count"] = rows
    return table


def from_value(value: Value) -> object:
    """The JSON form of a value of a response."""
    tag, content = value.tag, value.value
    if tag == proto.COM_V_NULL:
        return None
    if tag == proto.COM_V_EMPTY:
        return {"type": "empty"}
    if tag == proto.COM_V_MISSING:
        return {"type": "missing"}
    if tag == proto.COM_V_UNSUPPORTED:
        return {"type": "unsupported", "vt": value.vt, "vt_name": vt_name(value.vt)}
    if isinstance(content, Array):
        return _from_array(content)
    if isinstance(content, bool):
        return content
    if isinstance(content, str):
        if tag == proto.COM_V_COERCED:
            coerced = {"type": "coerced", "vt": value.vt, "vt_name": vt_name(value.vt)}
            return coerced | _text(content, "text")
        if not has_half_pair(content):
            return content
        return {"type": "bstr"} | _text(content, "value")
    if isinstance(content, float):
        if tag == proto.COM_V_DATE:
            date: dict[str, object] = {"type": "date"}
            moment = date_text(content)
            if moment is not None:
                date["value"] = moment
            date["days"] = _number(content)
            return date
        if math.isfinite(content):
            return content
        kind = "r4" if tag == proto.COM_V_R4 else "r8"
        return {"type": kind, "value": _number(content)}
    if not isinstance(content, int):
        raise TypeError(f"a value with the tag {tag:#04x} has the content {content!r}")
    if tag == proto.COM_V_CY:
        return {"type": "cy", "value": cy_text(content)}
    if tag == proto.COM_V_DISPATCH:
        return {"type": "object", "handle": content or None}
    if tag == proto.COM_V_ERROR:
        return {"type": "error", "value": f"0x{content:08X}"}
    return content


def handles(value: Value) -> list[int]:
    """The handles of the objects in a value, those inside arrays included."""
    content = value.value
    if isinstance(content, Array):
        return [handle for item in content.items for handle in handles(item)]
    if value.tag == proto.COM_V_DISPATCH and isinstance(content, int) and content:
        return [content]
    return []
