"""The JSON form of the values of the COM commands (comjson.py)."""

from __future__ import annotations

import json
import math
import struct

import pytest
from mcp9x_bridge import comjson, commsg, proto
from mcp9x_bridge.commsg import Array, Value
from mcp9x_bridge.text import Cursor
from support import vector_lines

LONE = "a\ud800b"
LONE_HEX = "610000d86200"


def refusal(data: object) -> str:
    with pytest.raises(comjson.NotAValue) as caught:
        comjson.to_value(data, "args[0]")
    return str(caught.value)


def as_json(value: Value) -> object:
    """The JSON form of a value, as an MCP client receives it."""
    data = comjson.from_value(value)
    # A result is sent as UTF-8 text of JSON without NaN or Infinity.
    text = json.dumps(data, allow_nan=False, ensure_ascii=False)
    text.encode("utf-8")
    return json.loads(text)


def widened(value: Value) -> Value:
    """The value that the short JSON form of a number gives back."""
    content = value.value
    if isinstance(content, Array):
        items = tuple(widened(item) for item in content.items)
        return Value(value.tag, Array(content.bounds, items))
    if value.tag in (proto.COM_V_I2, proto.COM_V_UI1):
        return commsg.i4(content)  # type: ignore[arg-type]
    if value.tag == proto.COM_V_R4:
        return commsg.r8(content)  # type: ignore[arg-type]
    return value


# ---- the short forms ---------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "value"),
    [
        (True, commsg.boolean(True)),
        (False, commsg.boolean(False)),
        (0, commsg.i4(0)),
        (-0x80000000, commsg.i4(-0x80000000)),
        (0x7FFFFFFF, commsg.i4(0x7FFFFFFF)),
        (1.5, commsg.r8(1.5)),
        (2.0, commsg.r8(2.0)),
        ("", commsg.bstr("")),
        (
            "za\u017c\u00f3\u0142\u0107 \U0001f600",
            commsg.bstr("za\u017c\u00f3\u0142\u0107 \U0001f600"),
        ),
        (None, commsg.null()),
        ([], commsg.array([])),
        (
            [1, "a", None, True, 2.5],
            commsg.array(
                [
                    commsg.i4(1),
                    commsg.bstr("a"),
                    commsg.null(),
                    commsg.boolean(True),
                    commsg.r8(2.5),
                ]
            ),
        ),
        ([[1], []], commsg.array([commsg.array([commsg.i4(1)]), commsg.array([])])),
    ],
)
def test_a_short_form_both_ways(data: object, value: Value) -> None:
    made = comjson.to_value(data)
    assert made == value
    # True is equal to 1 for Python, so the kinds are compared as well.
    assert type(made.value) is type(value.value)
    assert as_json(value) == data
    assert type(as_json(value)) is type(data)


def test_true_is_a_bool_and_not_the_integer_1() -> None:
    assert comjson.to_value(True).tag == proto.COM_V_BOOL
    assert comjson.to_value(1).tag == proto.COM_V_I4
    assert comjson.to_value([True, 1]).value == Array(
        ((0, 2),), (commsg.boolean(True), commsg.i4(1))
    )
    assert comjson.from_value(commsg.boolean(True)) is True
    assert comjson.from_value(commsg.i4(1)) == 1
    assert comjson.from_value(commsg.i4(1)) is not True
    for kind in ("i2", "i4", "ui1", "r4", "r8", "cy", "error"):
        assert "args[0]" in refusal({"type": kind, "value": True}), kind
    assert "BOOL needs true or false, not 1" in refusal({"type": "bool", "value": 1})


@pytest.mark.parametrize("number", [0x80000000, -0x80000001, 2**63, 10**30])
def test_an_integer_outside_32_bits_is_refused_with_the_types(number: int) -> None:
    text = refusal(number)
    assert f"args[0]: the integer {number} does not fit the 32 bits of I4" in text
    assert "{'type': 'r8', 'value': " + str(number) + "}" in text
    assert "cy or error" in text
    # Inside a list the text names the element.
    assert refusal([1, [number]]).startswith("args[0][1][0]: the integer")


def test_other_python_values_are_no_json() -> None:
    assert refusal(b"x") == "args[0]: bytes is no JSON value"
    assert refusal({1, 2}) == "args[0]: set is no JSON value"


# ---- the typed forms ---------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "value", "back"),
    [
        ({"type": "empty"}, commsg.empty(), {"type": "empty"}),
        ({"type": "null"}, commsg.null(), None),
        ({"type": "missing"}, commsg.missing(), {"type": "missing"}),
        ({"type": "i2", "value": -32768}, commsg.i2(-32768), -32768),
        ({"type": "i2", "value": 32767}, commsg.i2(32767), 32767),
        ({"type": "i4", "value": 5}, commsg.i4(5), 5),
        ({"type": "ui1", "value": 255}, commsg.ui1(255), 255),
        ({"type": "r4", "value": 1.5}, commsg.r4(1.5), 1.5),
        ({"type": "r8", "value": 1.5}, commsg.r8(1.5), 1.5),
        # An integer is a number for the types of numbers with a fraction.
        ({"type": "r8", "value": 3}, commsg.r8(3.0), 3.0),
        ({"type": "r8", "value": 2**40}, commsg.r8(float(2**40)), float(2**40)),
        ({"type": "bstr", "value": "text"}, commsg.bstr("text"), "text"),
        ({"type": "bool", "value": False}, commsg.boolean(False), False),
        (
            {"type": "cy", "value": "12.3456"},
            commsg.cy(123456),
            {"type": "cy", "value": "12.3456"},
        ),
        (
            {"type": "error", "value": "0x80020004"},
            commsg.error(0x80020004),
            {"type": "error", "value": "0x80020004"},
        ),
        (
            {"type": "object", "handle": 3073},
            commsg.dispatch(3073),
            {"type": "object", "handle": 3073},
        ),
        (
            {"type": "object", "handle": None},
            commsg.dispatch(0),
            {"type": "object", "handle": None},
        ),
        (
            {"type": "array", "lower": 1, "items": [1, "a"]},
            commsg.array([commsg.i4(1), commsg.bstr("a")], lower=1),
            {"type": "array", "lower": 1, "items": [1, "a"]},
        ),
        # The lower bound 0 is the list.
        ({"type": "array", "items": [1]}, commsg.array([commsg.i4(1)]), [1]),
        ({"type": "array", "lower": [0], "items": []}, commsg.array([]), []),
        (
            {"type": "array", "lower": [1, 1], "rows": [[1, 2, 3], [4, 5, 6]]},
            commsg.array2(
                [
                    [commsg.i4(1), commsg.i4(2), commsg.i4(3)],
                    [commsg.i4(4), commsg.i4(5), commsg.i4(6)],
                ],
                lower=(1, 1),
            ),
            {"type": "array", "lower": [1, 1], "rows": [[1, 2, 3], [4, 5, 6]]},
        ),
        (
            {"type": "array", "rows": [[None]]},
            commsg.array2([[commsg.null()]]),
            {"type": "array", "lower": [0, 0], "rows": [[None]]},
        ),
    ],
)
def test_a_typed_form_both_ways(data: object, value: Value, back: object) -> None:
    made = comjson.to_value(data)
    assert made == value
    assert type(made.value) is type(value.value)
    if value.tag == proto.COM_V_MISSING:
        # MISSING is no value of a response; the form exists for symmetry.
        assert comjson.from_value(value) == back
        return
    assert as_json(value) == back
    # What a result gives is an argument for the same value, with the
    # wider type for the numbers in the short form.
    assert comjson.to_value(as_json(value)) == widened(value)


def test_the_type_is_read_without_regard_to_case() -> None:
    assert comjson.to_value({"type": " I2 ", "value": 1}) == commsg.i2(1)


@pytest.mark.parametrize(
    ("data", "text"),
    [
        ({"type": "i2", "value": 32768}, "32768 is outside the range of I2"),
        ({"type": "i2", "value": -32769}, "-32769 is outside the range of I2"),
        ({"type": "i4", "value": 2**31}, "2147483648 is outside the range of I4"),
        ({"type": "ui1", "value": 256}, "256 is outside the range of UI1"),
        ({"type": "ui1", "value": -1}, "-1 is outside the range of UI1"),
        ({"type": "i2", "value": 1.5}, "I2 needs an integer, not 1.5"),
        ({"type": "i4", "value": "5"}, "I4 needs an integer, not '5'"),
        ({"type": "i4"}, "a value of the type i4 needs `value`"),
        (
            {"type": "r8", "value": "1.5"},
            "R8 needs a number, or 'nan', 'inf' or '-inf'",
        ),
        ({"type": "r8", "value": 10**400}, "is outside the range of R8"),
        ({"type": "r4", "value": 1e39}, "1e+39 is outside the range of R4"),
        ({"type": "bstr", "value": 5}, "a value of the type bstr needs a text"),
        ({"type": "bstr"}, "a value of the type bstr needs a text"),
        ({"type": "object"}, "a value of the type object needs `handle`"),
        ({"type": "object", "handle": 0}, "0 is outside the range of a handle"),
        ({"type": "object", "handle": 2**32}, "is outside the range of a handle"),
        ({"type": "object", "handle": "7"}, "a handle needs an integer, not '7'"),
        ({"type": "error", "value": "x"}, "'x' is no number"),
        ({"type": "error", "value": 2**32}, "is outside the range of an SCODE"),
        ({"value": 5}, "an object needs `type`, one of empty, null, missing, i2"),
        ({"type": 5}, "an object needs `type`, one of empty"),
        ({"type": "i8", "value": 5}, "no type 'i8'; the types are empty, null"),
        (
            {"type": "empty", "value": 1},
            "the type empty has no key but `type`, not 'value'",
        ),
        ({"type": "i4", "value": 1, "vt": 3}, "the type i4 has `value`, not 'vt'"),
        (
            {"type": "object", "handle": 1, "value": 1},
            "the type object has `handle`, not 'value'",
        ),
        (
            {"type": "array", "items": [], "bounds": 1},
            "the type array has `lower`, `items`, not 'bounds'",
        ),
    ],
)
def test_a_typed_form_that_is_refused(data: object, text: str) -> None:
    assert text in refusal(data)
    assert refusal(data).startswith("args[0]: ")


def test_an_integral_number_is_an_integer_for_the_integer_types() -> None:
    # A JSON writer may give 5 as 5.0.
    assert comjson.to_value({"type": "i2", "value": 5.0}) == commsg.i2(5)
    assert type(comjson.to_value({"type": "i2", "value": 5.0}).value) is int
    assert comjson.to_value({"type": "object", "handle": 7.0}) == commsg.dispatch(7)


def test_the_types_of_results_are_refused_as_arguments() -> None:
    for data in (
        {"type": "coerced", "vt": 20, "vt_name": "I8", "text": "5"},
        {"type": "unsupported", "vt": 29, "vt_name": "USERDEFINED"},
    ):
        text = refusal(data)
        assert f"a value of the type {data['type']} comes in results only" in text
        assert "Give the value in one of the types empty, null" in text


def test_the_results_of_the_types_that_the_protocol_does_not_carry() -> None:
    assert as_json(commsg.coerced(20, "-5")) == {
        "type": "coerced",
        "vt": 20,
        "vt_name": "I8",
        "text": "-5",
    }
    assert as_json(commsg.coerced(14, LONE)) == {
        "type": "coerced",
        "vt": 14,
        "vt_name": "DECIMAL",
        "text": "a\ufffdb",
        "utf16": LONE_HEX,
    }
    assert as_json(commsg.unsupported(29)) == {
        "type": "unsupported",
        "vt": 29,
        "vt_name": "USERDEFINED",
    }
    assert as_json(commsg.array([commsg.unsupported(0x4003), commsg.i2(1)])) == [
        {"type": "unsupported", "vt": 0x4003, "vt_name": "I4|BYREF"},
        1,
    ]


@pytest.mark.parametrize(
    ("vt", "name"),
    [
        (0, "EMPTY"),
        (8, "BSTR"),
        (12, "VARIANT"),
        (20, "I8"),
        (24, "VOID"),
        (0x4003, "I4|BYREF"),
        (0x2008, "BSTR|ARRAY"),
        (0x600C, "VARIANT|ARRAY|BYREF"),
        (15, "vt 15"),
        (0x8011, "UI1|0x8000"),
    ],
)
def test_vt_name(vt: int, name: str) -> None:
    assert comjson.vt_name(vt) == name


# ---- numbers with a fraction ---------------------------------------------------


def test_an_r4_is_returned_as_the_number_that_it_holds() -> None:
    held = struct.unpack("<f", struct.pack("<f", 0.1))[0]
    value = comjson.to_value({"type": "r4", "value": 0.1})
    assert value == commsg.r4(0.1)
    # The wire has the 32 bits; the result is that number, not 0.1.
    wire = commsg.pack_value(value, request=True)
    parsed = commsg.parse_value(Cursor(wire), request=False)
    assert comjson.from_value(parsed) == held != 0.1
    assert comjson.to_value({"type": "r4", "value": held}) == commsg.r4(held)


@pytest.mark.parametrize("kind", ["r4", "r8"])
@pytest.mark.parametrize(
    ("text", "number"), [("nan", math.nan), ("inf", math.inf), ("-inf", -math.inf)]
)
def test_a_number_that_json_lacks_is_text_in_the_typed_form(
    kind: str, text: str, number: float
) -> None:
    make = commsg.r4 if kind == "r4" else commsg.r8
    assert as_json(make(number)) == {"type": kind, "value": text}
    back = comjson.to_value({"type": kind, "value": text})
    assert back.tag == make(number).tag
    assert isinstance(back.value, float)
    assert struct.pack("<d", back.value) == struct.pack("<d", number)
    assert comjson.to_value({"type": kind, "value": text.upper()}).tag == back.tag
    # In an array the element has the typed form, and the rest the short one.
    assert as_json(commsg.array([make(number), make(1.0)])) == [
        {"type": kind, "value": text},
        1.0,
    ]


def test_python_floats_that_json_lacks_are_r8() -> None:
    # json.loads gives these for NaN and Infinity, which some clients write.
    assert comjson.to_value(math.inf) == commsg.r8(math.inf)
    value = comjson.to_value(math.nan)
    assert value.tag == proto.COM_V_R8
    assert isinstance(value.value, float)
    assert math.isnan(value.value)


# ---- DATE ----------------------------------------------------------------------

DATES = [
    ("1899-12-30T00:00:00", 0.0),
    ("1899-12-30T06:00:00", 0.25),
    ("1899-12-31T00:00:00", 1.0),
    ("1900-01-01T12:00:00", 2.5),
    ("1999-12-31T23:59:59", 36525.999988425923),
    ("2000-01-01T12:00:00", 36526.5),
    ("2026-12-18T18:00:00", 46374.75),
    # Before day 0 the whole part counts back and the fraction forward.
    ("1899-12-29T00:00:00", -1.0),
    ("1899-12-29T06:00:00", -1.25),
    ("1899-12-29T18:00:00", -1.75),
    ("1899-12-28T12:00:00", -2.5),
    ("1601-01-01T00:00:00", -109205.0),
    ("0100-01-01T00:00:00", -657434.0),
    ("0001-01-01T00:00:00", -693593.0),
    ("9999-12-31T00:00:00", 2958465.0),
]


@pytest.mark.parametrize(("text", "days"), DATES)
def test_a_date_both_ways(text: str, days: float) -> None:
    assert comjson.date_days(text) == pytest.approx(days, abs=1e-9)
    assert comjson.date_text(days) == text
    value = comjson.to_value({"type": "date", "value": text})
    assert value.tag == proto.COM_V_DATE
    result = as_json(commsg.date(days))
    assert result == {"type": "date", "value": text, "days": days}
    # The result as an argument is the same number, bit for bit.
    assert comjson.to_value(result) == commsg.date(days)


def test_the_two_numbers_of_one_moment_before_day_0() -> None:
    # -0.25 and 0.25 are both 06:00 of day 0: the sign belongs to the day.
    assert comjson.date_text(-0.25) == "1899-12-30T06:00:00"
    assert comjson.date_text(0.25) == "1899-12-30T06:00:00"
    assert comjson.date_days("1899-12-30T06:00:00") == 0.25
    # A result keeps the number that the server gave.
    result = as_json(commsg.date(-0.25))
    assert result == {"type": "date", "value": "1899-12-30T06:00:00", "days": -0.25}
    assert comjson.to_value(result) == commsg.date(-0.25)


def test_date_text_forms() -> None:
    assert comjson.date_days("2000-01-01") == 36526.0
    assert comjson.date_days("2000-01-01 12:00") == 36526.5
    assert comjson.date_days(" 2000-01-01T12:00:00 ") == 36526.5
    assert comjson.to_value({"type": "date", "value": "2000-01-01"}) == commsg.date(
        36526.0
    )
    # A fraction of a second is given to the millisecond.
    assert comjson.date_text(36526.5 + 0.25 / 86400) == "2000-01-01T12:00:00.250"
    assert comjson.date_days("2000-01-01T12:00:00.250") == pytest.approx(
        36526.5 + 0.25 / 86400, abs=1e-12
    )
    # The last half millisecond of a day rounds to the next day.
    assert comjson.date_text(1.9999999999) == "1900-01-01T00:00:00"
    assert comjson.date_text(-1.9999999999) == "1899-12-30T00:00:00"


def test_a_date_below_the_millisecond_keeps_its_number() -> None:
    days = 36526.123456789012
    result = as_json(commsg.date(days))
    assert result == {"type": "date", "value": "2000-01-01T02:57:46.667", "days": days}
    # `days` is taken, so the result as an argument is the same 64 bits.
    back = comjson.to_value(result)
    assert isinstance(back.value, float)
    assert struct.pack("<d", back.value) == struct.pack("<d", days)
    # The text alone is the moment to the millisecond.
    alone = comjson.to_value({"type": "date", "value": result["value"]})  # type: ignore[index]
    assert alone.value == pytest.approx(days, abs=1e-8)
    assert alone.value != days


@pytest.mark.parametrize(
    ("days", "text"),
    [
        (math.nan, "nan"),
        (math.inf, "inf"),
        (-math.inf, "-inf"),
    ],
)
def test_a_date_that_is_no_number(days: float, text: str) -> None:
    assert comjson.date_text(days) is None
    result = as_json(commsg.date(days))
    assert result == {"type": "date", "days": text}
    back = comjson.to_value(result)
    assert back.tag == proto.COM_V_DATE
    assert isinstance(back.value, float)
    assert struct.pack("<d", back.value) == struct.pack("<d", days)


@pytest.mark.parametrize("days", [2958466.0, -693594.0, 1e10, -1e300])
def test_a_date_outside_the_years_1_to_9999_has_only_days(days: float) -> None:
    assert comjson.date_text(days) is None
    result = as_json(commsg.date(days))
    assert result == {"type": "date", "days": days}
    assert comjson.to_value(result) == commsg.date(days)


@pytest.mark.parametrize(
    ("data", "text"),
    [
        ({"type": "date"}, "a value of the type date needs `value`, ISO 8601 text"),
        ({"type": "date", "value": "yesterday"}, "'yesterday' is no ISO 8601 date"),
        ({"type": "date", "value": "31.12.1999"}, "'31.12.1999' is no ISO 8601 date"),
        ({"type": "date", "value": 36526.5}, "36526.5 is no ISO 8601 date"),
        (
            {"type": "date", "value": "2000-01-01T12:00:00Z"},
            "without a time zone, such as '1999-12-31T23:59:59' (a DATE has no time zone)",
        ),
        (
            {"type": "date", "value": "2000-01-01T12:00:00+01:00"},
            "(a DATE has no time zone)",
        ),
        (
            {"type": "date", "value": "2000-01-01T12:00:00", "days": 36527.5},
            "`value` and `days` are different moments; give one of them",
        ),
        ({"type": "date", "days": "soon"}, "`days` needs a number"),
        (
            {"type": "date", "value": "2000-01-01", "day": 1},
            "the type date has `value`, `days`, not 'day'",
        ),
    ],
)
def test_a_date_that_is_refused(data: object, text: str) -> None:
    assert text in refusal(data)


# ---- CY ------------------------------------------------------------------------

CY_MAX = 2**63 - 1


@pytest.mark.parametrize(
    ("amount", "scaled", "text"),
    [
        ("12.3456", 123456, "12.3456"),
        ("0", 0, "0"),
        ("-0.0001", -1, "-0.0001"),
        ("12.50", 125000, "12.5"),
        ("-12.5", -125000, "-12.5"),
        (" 7 ", 70000, "7"),
        ("1e3", 10000000, "1000"),
        ("1.5E-3", 15, "0.0015"),
        (5, 50000, "5"),
        (-3, -30000, "-3"),
        # A number with a fraction is taken by its shortest decimal form.
        (0.1, 1000, "0.1"),
        (1.1, 11000, "1.1"),
        (2.675, 26750, "2.675"),
        (1e15, 10**19, "1000000000000000"),
        ("922337203685477.5807", CY_MAX, "922337203685477.5807"),
        ("-922337203685477.5808", -CY_MAX - 1, "-922337203685477.5808"),
    ],
)
def test_a_cy_is_exact_both_ways(amount: object, scaled: int, text: str) -> None:
    if scaled > CY_MAX:
        # 1e15 has 16 digits before the point: more than 64 bits hold.
        assert "is outside the range of a CY" in refusal(
            {"type": "cy", "value": amount}
        )
        return
    assert comjson.cy_scaled(amount) == scaled
    assert comjson.to_value({"type": "cy", "value": amount}) == commsg.cy(scaled)
    assert comjson.cy_text(scaled) == text
    assert as_json(commsg.cy(scaled)) == {"type": "cy", "value": text}
    assert comjson.to_value(as_json(commsg.cy(scaled))) == commsg.cy(scaled)


@pytest.mark.parametrize(
    ("amount", "text"),
    [
        ("0.00001", "0.00001 has more than 4 decimal places; a CY has no more"),
        (1.23456, "1.23456 has more than 4 decimal places"),
        (0.1 + 0.2, "0.30000000000000004 has more than 4 decimal places"),
        ("922337203685477.5808", "is outside the range of a CY"),
        ("-922337203685477.5809", "is outside the range of a CY"),
        ("1e400", "1e400 is outside the range of a CY"),
        (10**30, "is outside the range of a CY"),
        ("twelve", "'twelve' is no decimal number"),
        ("", "'' is no decimal number"),
        ("nan", "'nan' is no amount"),
        ("inf", "'inf' is no amount"),
        (None, "the amount is decimal text or a number"),
        ([1], "the amount is decimal text or a number"),
    ],
)
def test_a_cy_that_is_refused(amount: object, text: str) -> None:
    assert text in refusal({"type": "cy", "value": amount})


# ---- ERROR -----------------------------------------------------------------------


@pytest.mark.parametrize(
    "scode", ["0x80020004", "0X80020004", "2147614724", 0x80020004, -2147352572]
)
def test_an_scode_as_hex_text_or_number(scode: object) -> None:
    assert comjson.to_value({"type": "error", "value": scode}) == commsg.error(
        0x80020004
    )


def test_the_scode_of_a_result_has_eight_hex_digits() -> None:
    assert as_json(commsg.error(5)) == {"type": "error", "value": "0x00000005"}


# ---- BSTR with half of a surrogate pair -----------------------------------------


def test_a_text_with_half_of_a_pair_has_the_typed_form() -> None:
    value = commsg.bstr(LONE)
    with pytest.raises(UnicodeEncodeError):
        LONE.encode("utf-8")
    assert comjson.has_half_pair(LONE)
    assert comjson.clean(LONE) == "a\ufffdb"
    result = as_json(value)
    assert result == {"type": "bstr", "value": "a\ufffdb", "utf16": LONE_HEX}
    # The result as an argument is the same sequence of 16-bit units.
    assert comjson.to_value(result) == value
    assert comjson.to_value({"type": "bstr", "utf16": LONE_HEX}) == value
    # In an array the element has the typed form.
    assert as_json(commsg.array([value, commsg.bstr("b")])) == [result, "b"]


def test_a_whole_pair_is_a_text() -> None:
    pair = "\U0001f600"
    assert not comjson.has_half_pair(pair)
    assert comjson.clean(pair) == pair
    assert as_json(commsg.bstr(pair)) == pair
    assert comjson.to_value({"type": "bstr", "utf16": "3dd800de"}) == commsg.bstr(pair)
    # U+FFFD itself is a character like another.
    assert as_json(commsg.bstr("\ufffd")) == "\ufffd"


def test_a_half_pair_in_a_json_argument_is_kept() -> None:
    # json.loads gives a lone surrogate for the escape \ud800.
    text = json.loads('"\\ud800"')
    assert comjson.to_value(text) == commsg.bstr("\ud800")
    assert commsg.pack_value(comjson.to_value(text), request=True).hex() == (
        "080200000000d8"
    )


@pytest.mark.parametrize(
    ("data", "text"),
    [
        ({"type": "bstr", "utf16": "610"}, "`utf16` is the hex of UTF-16LE bytes"),
        ({"type": "bstr", "utf16": "61"}, "an even number of them"),
        ({"type": "bstr", "utf16": "xyzw"}, "`utf16` is the hex of UTF-16LE bytes"),
        ({"type": "bstr", "utf16": 5}, "`utf16` is the hex of UTF-16LE bytes"),
        (
            {"type": "bstr", "value": "other", "utf16": LONE_HEX},
            "`value` and `utf16` are different texts; give one of them",
        ),
    ],
)
def test_a_utf16_key_that_is_refused(data: object, text: str) -> None:
    assert text in refusal(data)


# ---- arrays ----------------------------------------------------------------------


def test_an_array_of_two_dimensions_is_given_by_rows() -> None:
    data = {
        "type": "array",
        "lower": [1, 0],
        "rows": [["a", "b"], ["c", "d"], ["e", "f"]],
    }
    value = comjson.to_value(data)
    content = value.value
    assert isinstance(content, Array)
    assert content.bounds == ((1, 3), (0, 2))
    # The order of the wire: row by row.
    assert [item.value for item in content.items] == ["a", "b", "c", "d", "e", "f"]
    assert as_json(value) == data


def test_an_array_without_rows_names_its_columns() -> None:
    value = Value(proto.COM_V_ARRAY, Array(((0, 0), (0, 3)), ()))
    result = as_json(value)
    assert result == {"type": "array", "lower": [0, 0], "rows": [], "columns": 3}
    assert comjson.to_value(result) == value
    assert comjson.to_value({"type": "array", "rows": []}) == Value(
        proto.COM_V_ARRAY, Array(((0, 0), (0, 0)), ())
    )


def test_an_array_without_columns_names_its_rows() -> None:
    rows = Value(proto.COM_V_ARRAY, Array(((2, 2), (5, 0)), ()))
    result = as_json(rows)
    assert result == {
        "type": "array",
        "lower": [2, 5],
        "rows": [],
        "columns": 0,
        "row_count": 2,
    }
    assert comjson.to_value(result) == rows
    # As an argument the rows may be listed, each without elements.
    listed = {"type": "array", "lower": [2, 5], "rows": [[], []]}
    assert comjson.to_value(listed) == rows
    assert comjson.to_value({**listed, "row_count": 2, "columns": 0}) == rows


def test_an_array_of_many_rows_without_columns_is_no_list_of_its_rows() -> None:
    """A server sets the number of rows; the JSON form of the array does
    not grow with it."""
    value = Value(proto.COM_V_ARRAY, Array(((0, 0xFFFFFFFF), (0, 0)), ()))
    assert as_json(value) == {
        "type": "array",
        "lower": [0, 0],
        "rows": [],
        "columns": 0,
        "row_count": 0xFFFFFFFF,
    }
    most = Value(proto.COM_V_ARRAY, Array(((0, proto.COM_MAX_COUNT), (0, 0)), ()))
    assert comjson.to_value(as_json(most)) == most


@pytest.mark.parametrize(
    ("data", "text"),
    [
        ({"type": "array"}, "an array has `items` for one dimension or `rows` for two"),
        (
            {"type": "array", "items": [], "rows": []},
            "an array has `items` for one dimension or `rows` for two",
        ),
        ({"type": "array", "items": 5}, "args[0].items: `items` is a list"),
        ({"type": "array", "rows": [1, 2]}, "`rows` is a list of lists"),
        ({"type": "array", "rows": [[1, 2], [3]]}, "the rows differ in length"),
        (
            {"type": "array", "rows": [[1, 2]], "columns": 3},
            "`columns` is 3 and the rows have 2 elements",
        ),
        (
            {"type": "array", "rows": [[1, 2]], "row_count": 2},
            "`row_count` is 2 and `rows` has 1 rows",
        ),
        (
            {"type": "array", "rows": [], "row_count": 2, "columns": 3},
            "2 rows of 3 elements, and `rows` has none",
        ),
        (
            {"type": "array", "rows": [], "row_count": 0x10000000},
            "a dimension of 268435456 elements; an argument has at most 268435455",
        ),
        (
            {"type": "array", "rows": [], "columns": 0x10000000},
            "a dimension of 268435456 elements; an argument has at most 268435455",
        ),
        (
            {"type": "array", "rows": [[1]], "lower": 1},
            "`lower` of an array with `rows` is a list of two lower bounds",
        ),
        (
            {"type": "array", "items": [1], "lower": [1, 1]},
            "`items` has one dimension and one lower bound",
        ),
        (
            {"type": "array", "items": [1], "lower": "1"},
            "a lower bound needs an integer",
        ),
        (
            {"type": "array", "items": [1, 2], "lower": 0x7FFFFFFF},
            "the last index, 2147483648, is above 2147483647",
        ),
        (
            {"type": "array", "items": [{"type": "missing"}]},
            "args[0].items[0]: missing is an argument, not an element of an array",
        ),
        ([{"type": "missing"}], "args[0][0]: missing is an argument, not an element"),
        (
            {"type": "array", "rows": [[1, {"type": "missing"}]]},
            "args[0].rows[0][1]: missing is an argument",
        ),
        ([1, {"type": "i2", "value": 70000}], "args[0][1]: 70000 is outside the range"),
    ],
)
def test_an_array_that_is_refused(data: object, text: str) -> None:
    assert text in refusal(data)


def test_arrays_inside_arrays_have_four_levels() -> None:
    assert proto.COM_MAX_DEPTH == 4
    four: object = [[[[1]]]]
    value = comjson.to_value(four)
    assert as_json(value) == four
    commsg.pack_value(value, request=True)
    assert "arrays inside arrays have at most 4 levels" in refusal([[[[[1]]]]])
    assert "arrays inside arrays have at most 4 levels" in refusal([[[[[]]]]])
    typed = {"type": "array", "rows": [[[[[{"type": "array", "items": []}]]]]]}
    assert "arrays inside arrays have at most 4 levels" in refusal(typed)
    # The highest index of an array is the highest I4.
    top = comjson.to_value({"type": "array", "lower": 0x7FFFFFFF, "items": [None]})
    assert top == commsg.array([commsg.null()], lower=0x7FFFFFFF)


def test_the_handles_of_a_value() -> None:
    assert comjson.handles(commsg.i4(5)) == []
    assert comjson.handles(commsg.dispatch(0)) == []
    assert comjson.handles(commsg.dispatch(3073)) == [3073]
    nested = commsg.array(
        [
            commsg.dispatch(1),
            commsg.array([commsg.dispatch(0), commsg.dispatch(2)]),
            commsg.i4(3),
            commsg.array2([[commsg.dispatch(4), commsg.dispatch(5)]]),
        ]
    )
    assert comjson.handles(nested) == [1, 2, 4, 5]
    # A number that looks like a handle in another type is none.
    assert comjson.handles(commsg.array([commsg.i4(3073), commsg.error(3073)])) == []


# ---- the vectors of the protocol -------------------------------------------------


def vectors() -> list[tuple[str, bool, bytes]]:
    return [
        (name, req == "ok", bytes.fromhex(hexa))
        for name, req, resp, hexa, _text in vector_lines("comvalues.txt")
        if resp == "ok"
    ]


@pytest.mark.parametrize(("name", "request_ok", "data"), vectors())
def test_every_value_of_the_vectors_has_a_json_form(
    name: str, request_ok: bool, data: bytes
) -> None:
    value = commsg.parse_value(Cursor(data), request=False)
    result = as_json(value)
    if request_ok:
        # The result as an argument is the same value, and the same bytes
        # for every type but the numbers in the short form.
        back = comjson.to_value(result)
        assert back == widened(value), name
        if widened(value) == value:
            assert commsg.pack_value(back, request=True) == data, name
    else:
        # A value that no request can carry is refused as an argument.
        with pytest.raises(comjson.NotAValue):
            comjson.to_value(result)


def test_the_vectors_cover_the_values_that_only_a_response_has() -> None:
    names = {name for name, request_ok, _data in vectors() if not request_ok}
    assert names == {
        "coerced",
        "coerced_empty",
        "unsupported",
        "unsupported_byref",
        "array_index_past_i32",
        "array_no_rows_columns_past_i32",
        "array_no_rows_too_many_columns",
        "array_rows_past_i32_no_columns",
        "array_too_many_rows_no_columns",
        "array_with_unsupported",
    }
