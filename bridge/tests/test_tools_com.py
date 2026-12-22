"""The COM tools (tools_com.py) in front of the fake daemon (fakecom.py)."""

from __future__ import annotations

import asyncio
import math
import struct
from pathlib import Path
from typing import Any

import fakecom
import pytest
from fakecom import FakeObject
from fakeguest import FakeGuest
from mcp9x_bridge import commsg, proto
from mcp9x_bridge.audit import AuditLog
from mcp9x_bridge.client import GuestClient, GuestError
from mcp9x_bridge.commsg import Value
from support import Tools, audit_lines, sent, tool_commands, tools_for, wait_until

# The request timeout of the bridge, in ms, of the tests in which a call
# does not return by its deadline.
SHORT = 150

NOTHING_SENT = "Nothing was sent to the guest."
NOT_STARTED = "The request was not started and nothing was run"


async def create(
    tools: Tools, guest: FakeGuest, name: str = fakecom.INPROC
) -> tuple[int, FakeObject]:
    """Creates an object; returns its handle and the object of the fake."""
    made = await tools.call("com_create", class_name=name)
    return made["handle"], guest.com.created[-1]


async def pending_wait(
    tools: Tools, handle: int, what: str = "value", tool: str = "com_call"
) -> int:
    """Calls Wait, which does not return by the deadline; returns the call id."""
    result = await tools.call(tool, handle=handle, member="Wait", args=[what])
    assert result["pending"] is True
    return result["call"]


async def returned(guest: FakeGuest, obj: FakeObject) -> None:
    """Lets the waiting call of `obj` return, and waits until it has."""
    obj.gate.set()
    await wait_until(lambda: not guest.com.busy)
    obj.gate.clear()


# ---- com_create, com_attach, com_release -----------------------------------------


async def test_com_create_returns_a_handle_that_com_release_takes(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest) as tools:
        made = await tools.call("com_create", class_name=fakecom.INPROC)
        handle = made["handle"]
        assert made == {
            "class_name": fakecom.INPROC,
            "context": "any",
            "handle": handle,
        }
        (obj,) = guest.com.created
        assert guest.com.held == {handle: obj}
        assert obj.refs == 1
        # The class by its CLSID, and the context of each kind of server.
        by_clsid = await tools.call(
            "com_create", class_name=fakecom.INPROC_CLSID, context="inproc"
        )
        local = await tools.call(
            "com_create", class_name=fakecom.LOCAL, context="local"
        )
        assert len({handle, by_clsid["handle"], local["handle"]}) == 3
        assert [obj.name for obj in guest.com.created] == [
            fakecom.INPROC,
            fakecom.INPROC,
            fakecom.LOCAL,
        ]

        released = await tools.call("com_release", handle=handle)
        assert released == {"handle": handle, "released": True}
        assert guest.com.released == [obj]
        assert obj.released
        assert handle not in guest.com.held
        # The bridge refuses the handle from here on.
        before = tool_commands(guest)
        for tool, arguments in (
            ("com_release", {}),
            ("com_get", {"member": "Name"}),
            ("com_call", {"member": "Quit"}),
            ("com_set", {"member": "Value", "args": [1]}),
            ("com_members", {}),
        ):
            text = await tools.error(tool, handle=handle, **arguments)
            assert f"The handle {handle} was given to com_release" in text, tool
            assert text.endswith(NOTHING_SENT), tool
        assert tool_commands(guest) == before
    assert tool_commands(guest) == [
        proto.COM_CREATE,
        proto.COM_CREATE,
        proto.COM_CREATE,
        proto.COM_RELEASE,
    ]


async def test_com_create_failures_name_the_step(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        unknown = await tools.error("com_create", class_name="No.Such.Class")
        assert "The daemon answered E_HRESULT 0x800401F3." in unknown
        assert (
            "HRESULT 0x800401F3 (CO_E_CLASSSTRING) at the step COM_STEP_CLASS"
            in unknown
        )
        # The class has a local server only.
        context = await tools.error(
            "com_create", class_name=fakecom.LOCAL, context="inproc"
        )
        assert "HRESULT 0x80040154 (REGDB_E_CLASSNOTREG)" in context
        assert (
            "at the step COM_STEP_CREATE (CoCreateInstance, GetActiveObject)" in context
        )
        no_dispatch = await tools.error("com_create", class_name=fakecom.NO_DISPATCH)
        assert "HRESULT 0x80004002 (E_NOINTERFACE)" in no_dispatch
        assert (
            "at the step COM_STEP_QUERY (QueryInterface for IDispatch)" in no_dispatch
        )
        assert guest.com.held == {}

        before = tool_commands(guest)
        assert "context must be 'any', 'inproc' or 'local'" in await tools.error(
            "com_create", class_name=fakecom.INPROC, context="remote"
        )
        for name in ("", "x" * 128, "a\x00b"):
            text = await tools.error("com_create", class_name=name)
            assert "class_name is a ProgID such as 'Excel.Application'" in text
            assert "of 1 to 127 characters" in text
            assert "class_name is a ProgID" in await tools.error(
                "com_attach", class_name=name
            )
        assert tool_commands(guest) == before
        # 127 characters are the longest name that is sent.
        assert "CO_E_CLASSSTRING" in await tools.error(
            "com_create", class_name="x" * 127
        )


async def test_com_attach_returns_a_handle_of_a_registered_object(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest) as tools:
        none = await tools.error("com_attach", class_name=fakecom.LOCAL)
        assert (
            "HRESULT 0x800401E3 (MK_E_UNAVAILABLE) at the step COM_STEP_CREATE" in none
        )
        assert "No running program has registered an object of the class." in none

        running = FakeObject("the running one")
        guest.com.active[fakecom.LOCAL] = running
        first = await tools.call("com_attach", class_name=fakecom.LOCAL)
        assert first == {"class_name": fakecom.LOCAL, "handle": first["handle"]}
        # Every answer has a handle of its own, also for the same object.
        second = await tools.call("com_attach", class_name=fakecom.LOCAL)
        assert first["handle"] != second["handle"]
        assert running.refs == 2
        name = await tools.call("com_get", handle=second["handle"], member="Name")
        assert name["value"] == "the running one"
        await tools.call("com_release", handle=first["handle"])
        assert running.refs == 1
        name = await tools.call("com_get", handle=second["handle"], member="Name")
        assert name["value"] == "the running one"
    assert sent(guest, proto.COM_GET_ACTIVE) == 3


# ---- values ------------------------------------------------------------------------

DAYS = 36526.5

VALUES: list[tuple[Any, Value, Any]] = [
    (5, commsg.i4(5), 5),
    (-0x80000000, commsg.i4(-0x80000000), -0x80000000),
    (1.5, commsg.r8(1.5), 1.5),
    (
        "za\u017c\u00f3\u0142\u0107 \U0001f600",
        commsg.bstr("za\u017c\u00f3\u0142\u0107 \U0001f600"),
        "za\u017c\u00f3\u0142\u0107 \U0001f600",
    ),
    ("", commsg.bstr(""), ""),
    # A text may contain the character 0.
    ("a\x00b", commsg.bstr("a\x00b"), "a\x00b"),
    (True, commsg.boolean(True), True),
    (False, commsg.boolean(False), False),
    (None, commsg.null(), None),
    ({"type": "empty"}, commsg.empty(), {"type": "empty"}),
    ({"type": "null"}, commsg.null(), None),
    # A result has an I2 or UI1 as an integer and an R4 as a number.
    ({"type": "i2", "value": -5}, commsg.i2(-5), -5),
    ({"type": "i4", "value": 7}, commsg.i4(7), 7),
    ({"type": "ui1", "value": 200}, commsg.ui1(200), 200),
    ({"type": "r4", "value": 0.5}, commsg.r4(0.5), 0.5),
    ({"type": "r8", "value": 3}, commsg.r8(3.0), 3.0),
    (
        {"type": "r8", "value": "-inf"},
        commsg.r8(-math.inf),
        {"type": "r8", "value": "-inf"},
    ),
    ({"type": "bstr", "value": "x"}, commsg.bstr("x"), "x"),
    (
        {"type": "bstr", "utf16": "00d8"},
        commsg.bstr("\ud800"),
        {"type": "bstr", "value": "\ufffd", "utf16": "00d8"},
    ),
    ({"type": "bool", "value": True}, commsg.boolean(True), True),
    (
        {"type": "cy", "value": "-12.5"},
        commsg.cy(-125000),
        {"type": "cy", "value": "-12.5"},
    ),
    ({"type": "cy", "value": 0.1}, commsg.cy(1000), {"type": "cy", "value": "0.1"}),
    (
        {"type": "date", "value": "2000-01-01T12:00:00"},
        commsg.date(DAYS),
        {"type": "date", "value": "2000-01-01T12:00:00", "days": DAYS},
    ),
    (
        {"type": "date", "value": "1899-12-29T06:00:00"},
        commsg.date(-1.25),
        {"type": "date", "value": "1899-12-29T06:00:00", "days": -1.25},
    ),
    (
        {"type": "date", "days": -0.25},
        commsg.date(-0.25),
        {"type": "date", "value": "1899-12-30T06:00:00", "days": -0.25},
    ),
    (
        {"type": "error", "value": "0x80020004"},
        commsg.error(0x80020004),
        {"type": "error", "value": "0x80020004"},
    ),
    ([], commsg.array([]), []),
    (
        [1, "a", [True, None], {"type": "i2", "value": 2}],
        commsg.array(
            [
                commsg.i4(1),
                commsg.bstr("a"),
                commsg.array([commsg.boolean(True), commsg.null()]),
                commsg.i2(2),
            ]
        ),
        [1, "a", [True, None], 2],
    ),
    (
        {"type": "array", "lower": 1, "items": ["a", "b"]},
        commsg.array([commsg.bstr("a"), commsg.bstr("b")], lower=1),
        {"type": "array", "lower": 1, "items": ["a", "b"]},
    ),
    (
        {"type": "array", "lower": [1, 1], "rows": [[1, 2], [3, 4]]},
        commsg.array2(
            [[commsg.i4(1), commsg.i4(2)], [commsg.i4(3), commsg.i4(4)]], lower=(1, 1)
        ),
        {"type": "array", "lower": [1, 1], "rows": [[1, 2], [3, 4]]},
    ),
]


@pytest.mark.parametrize(("data", "value", "back"), VALUES)
async def test_a_value_goes_to_the_object_and_is_returned(
    guest: FakeGuest, data: Any, value: Value, back: Any
) -> None:
    async with tools_for(guest) as tools:
        handle, obj = await create(tools, guest)
        # As an argument of a method, and as its result.
        echo = await tools.call("com_call", handle=handle, member="Echo", args=[data])
        call = guest.com.invoked[-1]
        assert (call.obj, call.member, call.flags) == (obj, "Echo", proto.COM_METHOD)
        assert call.args == (value,)
        assert type(call.args[0].value) is type(value.value)
        assert echo == {
            "handle": handle,
            "flags": ["method"],
            "member": "Echo",
            "dispid": 1,
            "value": back,
        }
        assert type(echo["value"]) is type(back)
        # As the new value of a property, and as the property read back.
        put = await tools.call("com_set", handle=handle, member="Value", args=[data])
        assert put == {
            "handle": handle,
            "flags": ["put"],
            "member": "Value",
            "dispid": 0,
            "ok": True,
        }
        assert obj.value == value
        got = await tools.call("com_get", handle=handle, member="Value")
        assert got == {
            "handle": handle,
            "flags": ["get"],
            "member": "Value",
            "dispid": 0,
            "value": back,
        }


async def test_results_of_the_types_that_no_request_carries(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        handle, obj = await create(tools, guest)
        obj.value = commsg.array(
            [
                commsg.coerced(20, "-9223372036854775808"),
                commsg.unsupported(0x4003),
                commsg.date(math.nan),
                commsg.r4(math.inf),
            ]
        )
        got = await tools.call("com_get", handle=handle, member="Value")
        assert got["value"] == [
            {
                "type": "coerced",
                "vt": 20,
                "vt_name": "I8",
                "text": "-9223372036854775808",
            },
            {"type": "unsupported", "vt": 0x4003, "vt_name": "I4|BYREF"},
            {"type": "date", "days": "nan"},
            {"type": "r4", "value": "inf"},
        ]
        # Neither of the first two is an argument.
        before = tool_commands(guest)
        for index in (0, 1):
            text = await tools.error(
                "com_call", handle=handle, member="Echo", args=[got["value"][index]]
            )
            assert "args[0]: a value of the type" in text
            assert "comes in results only" in text
        assert tool_commands(guest) == before


async def test_a_type_that_the_protocol_does_not_carry_has_three_outcomes(
    guest: FakeGuest,
) -> None:
    # What a guest makes of a VT_UI2 depends on its OLE (docs/PROTOCOL.md,
    # COM, "Values"): text, no value, or a failure of Invoke.
    async with tools_for(guest) as tools:
        handle, obj = await create(tools, guest)
        coerced = await tools.call("com_get", handle=handle, member="Unsigned")
        assert coerced["value"] == {
            "type": "coerced",
            "vt": 18,
            "vt_name": "UI2",
            "text": "65535",
        }
        obj.unsigned = "unsupported"
        unsupported = await tools.call("com_get", handle=handle, member="Unsigned")
        assert unsupported["value"] == {
            "type": "unsupported",
            "vt": 18,
            "vt_name": "UI2",
        }
        obj.unsigned = "badvartype"
        text = await tools.error("com_get", handle=handle, member="Unsigned")
        assert (
            "HRESULT 0x80020008 (DISP_E_BADVARTYPE) at the step COM_STEP_INVOKE" in text
        )
        assert "which of the three happens depends on the OLE of the guest" in text
        assert "depends on the OLE of the guest" in text
        # The daemon reads the argument that Invoke named for two other
        # failures only.
        assert "argument" not in text


async def test_a_text_that_looks_like_json_stays_a_text(guest: FakeGuest) -> None:
    texts = ["null", "[1, 2]", '{"type": "i2", "value": 1}', "true", "5", "1.5", '"x"']
    async with tools_for(guest) as tools:
        handle, obj = await create(tools, guest)
        described = await tools.call(
            "com_call", handle=handle, member="Describe", args=texts
        )
        assert described["value"] == ",".join(["BSTR"] * len(texts))
        assert guest.com.invoked[-1].args == tuple(commsg.bstr(text) for text in texts)
        for text in texts:
            await tools.call("com_set", handle=handle, member="Value", args=[text])
            assert obj.value == commsg.bstr(text)
            got = await tools.call("com_get", handle=handle, member="Value")
            assert got["value"] == text


async def test_arguments_keep_their_order_and_a_missing_one(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        handle, _obj = await create(tools, guest)
        described = await tools.call(
            "com_call",
            handle=handle,
            member="Describe",
            args=[1, {"type": "missing"}, "x", None, 2.5, True, {"type": "empty"}],
            lcid=0x415,
        )
        assert described["value"] == "I4,MISSING,BSTR,NULL,R8,BOOL,EMPTY"
        assert guest.com.invoked[-1].lcid == 0x415
        assert guest.com.invoked[-1].args[1] == commsg.missing()
        cells = await tools.call("com_call", handle=handle, member="Cells", args=[2, 3])
        assert cells["value"] == "R2C3"
        # 32 arguments are the most of a call.
        most = await tools.call(
            "com_call", handle=handle, member="Describe", args=[1] * 32
        )
        assert most["value"].count("I4") == 32
        before = tool_commands(guest)
        many = await tools.error(
            "com_call", handle=handle, member="Describe", args=[1] * 33
        )
        assert "args has 33 values; a call has at most 32." in many
        assert tool_commands(guest) == before


async def test_an_argument_that_is_no_value_is_refused_by_the_bridge(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest) as tools:
        handle, obj = await create(tools, guest)
        before = tool_commands(guest)
        for tool in ("com_call", "com_get", "com_set"):
            big = await tools.error(tool, handle=handle, member="Echo", args=[1, 2**31])
            assert (
                "args[1]: the integer 2147483648 does not fit the 32 bits of I4" in big
            )
            kind = await tools.error(
                tool, handle=handle, member="Echo", args=[{"type": "i8", "value": 1}]
            )
            assert "args[0]: no type 'i8'; the types are empty, null, missing" in kind
            nested = await tools.error(
                tool, handle=handle, member="Echo", args=[[{"type": "missing"}]]
            )
            assert "args[0][0]: missing is an argument, not an element" in nested
            lcid = await tools.error(
                tool, handle=handle, member="Echo", args=[1], lcid=-1
            )
            assert "lcid" in lcid
        assert tool_commands(guest) == before
        assert guest.com.invoked == []
        assert obj.value == commsg.empty()


# ---- the flags of a call -------------------------------------------------------------

METHOD, GET, PUT, PUTREF = (
    proto.COM_METHOD,
    proto.COM_GET,
    proto.COM_PUT,
    proto.COM_PUTREF,
)


async def test_com_call_sends_the_flag_method(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        handle, _obj = await create(tools, guest)
        added = await tools.call("com_call", handle=handle, member="Add", args=[2, 3])
        assert (added["value"], added["flags"]) == (5, ["method"])
        assert guest.com.invoked[-1].flags == METHOD
        # A method without a result gives EMPTY.
        quit_ = await tools.call("com_call", handle=handle, member="Quit")
        assert quit_["value"] == {"type": "empty"}
        assert guest.com.invoked[-1].args == ()
        # Name is a property: it does not take the flag METHOD alone.
        text = await tools.error("com_call", handle=handle, member="Name")
        assert (
            "HRESULT 0x80020003 (DISP_E_MEMBERNOTFOUND) at the step COM_STEP_INVOKE"
            in text
        )
        assert "a property is read with com_get and set with com_set" in text
        assert text.endswith("The flags of the call were method.")
        both = await tools.call(
            "com_call", handle=handle, member="Name", flags=["method", "get"]
        )
        assert (both["value"], both["flags"]) == (fakecom.INPROC, ["method", "get"])
        assert guest.com.invoked[-1].flags == METHOD | GET
        # The flags as one text.
        text_form = await tools.call(
            "com_call", handle=handle, member="Name", flags="method, get"
        )
        assert text_form["flags"] == ["method", "get"]


async def test_com_get_adds_the_flag_method_when_it_has_arguments(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest) as tools:
        handle, obj = await create(tools, guest)
        name = await tools.call("com_get", handle=handle, member="Name")
        assert (name["value"], name["flags"]) == (fakecom.INPROC, ["get"])
        assert guest.com.invoked[-1].flags == GET
        # Item is a property with an argument, Cells a method: com_get
        # reads both with its default flags.
        obj.items[3] = commsg.bstr("third")
        item = await tools.call("com_get", handle=handle, member="Item", args=[3])
        assert (item["value"], item["flags"]) == ("third", ["method", "get"])
        assert guest.com.invoked[-1].flags == GET | METHOD
        cells = await tools.call("com_get", handle=handle, member="Cells", args=[1, 2])
        assert cells["value"] == "R1C2"
        # With `flags` the mask is the given one.
        only_get = await tools.error(
            "com_get", handle=handle, member="Cells", args=[1, 2], flags=["get"]
        )
        assert "DISP_E_MEMBERNOTFOUND" in only_get
        assert only_get.endswith("The flags of the call were get.")
        assert guest.com.invoked[-1].flags == GET
        both = await tools.call(
            "com_get", handle=handle, member="Name", flags=["get", "method"]
        )
        assert both["value"] == fakecom.INPROC
        assert guest.com.invoked[-1].flags == GET | METHOD


async def test_com_set_puts_a_value_and_putrefs_an_object(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        handle, obj = await create(tools, guest)
        other, other_obj = await create(tools, guest)
        put = await tools.call("com_set", handle=handle, member="Value", args=[5])
        assert put["flags"] == ["put"]
        assert guest.com.invoked[-1].flags == PUT
        ref = {"type": "object", "handle": other}
        putref = await tools.call("com_set", handle=handle, member="Value", args=[ref])
        assert putref["flags"] == ["putref"]
        assert guest.com.invoked[-1].flags == PUTREF
        # The daemon passed the object of the handle.
        assert obj.value == fakecom.objref(other_obj)
        # No object is an object as well.
        nothing = {"type": "object", "handle": None}
        await tools.call("com_set", handle=handle, member="Value", args=[nothing])
        assert guest.com.invoked[-1].flags == PUTREF
        assert obj.value == fakecom.objref(None)
        got = await tools.call("com_get", handle=handle, member="Value")
        assert got["value"] == nothing
        assert set(guest.com.held) == {handle, other}
        # With `flags` the mask is the given one.
        await tools.call(
            "com_set", handle=handle, member="Value", args=[ref], flags=["put"]
        )
        assert guest.com.invoked[-1].flags == PUT
        await tools.call(
            "com_set", handle=handle, member="Value", args=[5], flags=["putref"]
        )
        assert guest.com.invoked[-1].flags == PUTREF
        await tools.call(
            "com_set", handle=handle, member="Value", args=[5], flags=["put", "putref"]
        )
        assert guest.com.invoked[-1].flags == PUT | PUTREF
        assert obj.puts == ["put", "putref", "putref", "put", "putref", "putref"]

        # A put alone asks the member for no result: the daemon sends EMPTY,
        # also for a member that returns something.
        await tools.call("com_set", handle=handle, member="Tag", args=["one"])
        tag = await tools.call("com_set", handle=handle, member="Tag", args=["two"])
        assert tag == {
            "handle": handle,
            "flags": ["put"],
            "member": "Tag",
            "dispid": 20,
            "ok": True,
        }
        assert obj.tag == commsg.bstr("two")

        # The values before the last one are the arguments of the property.
        await tools.call("com_set", handle=handle, member="Item", args=[3, "third"])
        assert guest.com.invoked[-1].args == (commsg.i4(3), commsg.bstr("third"))
        assert obj.items == {3: commsg.bstr("third")}
        item = await tools.call("com_get", handle=handle, member="Item", args=[3])
        assert item["value"] == "third"

        before = tool_commands(guest)
        empty = await tools.error("com_set", handle=handle, member="Value", args=[])
        assert "args needs the new value of the property as its last value" in empty
        missing = await tools.error(
            "com_set", handle=handle, member="Value", args=[1, {"type": "missing"}]
        )
        assert "The new value of a property cannot be {type:'missing'}" in missing
        assert tool_commands(guest) == before


async def test_flags_that_a_tool_does_not_take_are_refused(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        handle, _obj = await create(tools, guest)
        before = tool_commands(guest)
        call = await tools.error(
            "com_call", handle=handle, member="Echo", flags=["put"]
        )
        assert "com_call takes the flags [method] or [method, get]" in call
        assert call.endswith(NOTHING_SENT)
        get = await tools.error("com_get", handle=handle, member="Name", flags="method")
        assert "com_get takes the flags [get] or [method, get]" in get
        put = await tools.error(
            "com_set", handle=handle, member="Value", args=[1], flags=["get", "put"]
        )
        assert "com_set takes the flags [put] or [putref] or [put, putref]" in put
        name = await tools.error(
            "com_call", handle=handle, member="Echo", flags=["call"]
        )
        assert "flags has 'call'; the names are method, get, put, putref" in name
        assert tool_commands(guest) == before


async def test_a_member_is_named_by_its_name_or_its_dispid(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        handle, obj = await create(tools, guest)
        by_id = await tools.call("com_get", handle=handle, dispid=3)
        assert by_id == {
            "handle": handle,
            "flags": ["get"],
            "dispid": 3,
            "value": fakecom.INPROC,
        }
        # The name is found without regard to case, and the result has the id.
        by_name = await tools.call("com_get", handle=handle, member="name")
        assert (by_name["member"], by_name["dispid"]) == ("name", 3)
        # DISPID 0 is the default member.
        await tools.call("com_set", handle=handle, dispid=0, args=["default"])
        assert obj.value == commsg.bstr("default")
        default = await tools.call("com_get", handle=handle, dispid=0)
        assert default["value"] == "default"
        added = await tools.call("com_call", handle=handle, dispid=2, args=[1, 2])
        assert added["value"] == 3

        unknown = await tools.error("com_get", handle=handle, member="Nope")
        assert "HRESULT 0x80020006 (DISP_E_UNKNOWNNAME)" in unknown
        assert "at the step COM_STEP_NAME (GetIDsOfNames)" in unknown
        no_id = await tools.error("com_get", handle=handle, dispid=999)
        assert "DISP_E_MEMBERNOTFOUND" in no_id

        before = tool_commands(guest)
        for tool in ("com_call", "com_get"):
            neither = await tools.error(tool, handle=handle)
            assert "Give the member: its name in `member` or its DISPID" in neither
            both = await tools.error(tool, handle=handle, member="Name", dispid=3)
            assert "Give `member`, the name, or `dispid`, not both." in both
        neither = await tools.error("com_set", handle=handle, args=[1])
        assert "Give the member" in neither
        assert tool_commands(guest) == before


async def test_a_function_of_iunknown_or_idispatch_is_not_called(
    guest: FakeGuest,
) -> None:
    # The object of the model has a member Release with the DISPID of
    # IUnknown::Release, as the object of a dual interface can have.
    async with tools_for(guest) as tools:
        handle, obj = await create(tools, guest)
        refused = (
            ("com_call", {"member": "Release"}),
            ("com_call", {"member": "release"}),
            ("com_call", {"dispid": fakecom.BASE_RELEASE}),
            ("com_get", {"dispid": 0x60000000}),
            ("com_get", {"dispid": 0x60010003}),
            ("com_set", {"dispid": 0x60000001, "args": [1]}),
        )
        for tool, arguments in refused:
            text = await tools.error(tool, handle=handle, **arguments)
            assert "E_BAD_ARGS" in text, (tool, arguments)
            assert "function of IUnknown or IDispatch" in text
            assert "com_release is the tool that releases an object" in text
        assert guest.com.invoked == []
        # The ids next to the seven go to the object.
        for dispid in (0x5FFFFFFF, 0x60000003, 0x6000FFFF, 0x60010004, 0x60020000):
            text = await tools.error("com_call", handle=handle, dispid=dispid)
            assert "DISP_E_MEMBERNOTFOUND" in text, hex(dispid)
        assert len(guest.com.invoked) == 5
        # The handle is as before, and the list of the members has no
        # such function.
        assert not obj.released
        name = await tools.call("com_get", handle=handle, member="Name")
        assert name["value"] == fakecom.INPROC
        listing = await tools.call("com_members", handle=handle)
        assert "Release" not in [member["name"] for member in listing["members"]]
        assert all(member["id"] < 0x60000000 for member in listing["members"])
        assert (await tools.call("com_release", handle=handle))["released"] is True
        assert obj.released


# ---- objects in results, and the handles of the session ----------------------------


async def test_every_object_in_a_result_is_a_handle_of_the_session(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest) as tools:
        handle, obj = await create(tools, guest)
        first = await tools.call("com_get", handle=handle, member="Child")
        second = await tools.call("com_get", handle=handle, member="Child")
        one, two = first["value"]["handle"], second["value"]["handle"]
        assert first["value"] == {"type": "object", "handle": one}
        assert len({handle, one, two}) == 3
        name = await tools.call("com_get", handle=two, member="Name")
        assert name["value"] == f"{fakecom.INPROC}.child1"
        # Objects inside an array.
        many = await tools.call("com_call", handle=handle, member="Many", args=[3])
        inside = [item["handle"] for item in many["value"]]
        assert many["value"] == [{"type": "object", "handle": h} for h in inside]
        assert set(guest.com.held) == {handle, one, two, *inside}
        for index, child in enumerate(inside):
            name = await tools.call("com_get", handle=child, member="Name")
            assert name["value"] == f"{fakecom.INPROC}.child{index + 2}"

        # The same object twice gives two handles; each needs its release.
        await tools.call(
            "com_set", handle=handle, member="Value", args=[first["value"]]
        )
        again = await tools.call("com_get", handle=handle, member="Value")
        copy = again["value"]["handle"]
        assert copy != one
        assert obj.children[0].refs == 2
        await tools.call("com_release", handle=one)
        assert obj.children[0].refs == 1
        name = await tools.call("com_get", handle=copy, member="Name")
        assert name["value"] == f"{fakecom.INPROC}.child0"
        # An object as an argument of a method.
        echo = await tools.call(
            "com_call", handle=handle, member="Echo", args=[[again["value"], 1]]
        )
        assert echo["value"][0]["handle"] not in (one, copy)
        assert obj.children[0].refs == 2


async def test_a_number_that_is_no_handle_of_the_session_is_refused(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest) as tools:
        handle, _obj = await create(tools, guest)
        before = tool_commands(guest)
        for tool, arguments in (
            ("com_release", {"handle": 12345}),
            ("com_get", {"handle": 12345, "member": "Name"}),
            ("com_members", {"handle": 12345}),
            # A handle inside the arguments is checked as well.
            (
                "com_call",
                {
                    "handle": handle,
                    "member": "Echo",
                    "args": [[1, {"type": "object", "handle": 12345}]],
                },
            ),
            (
                "com_set",
                {
                    "handle": handle,
                    "member": "Value",
                    "args": [{"type": "object", "handle": 12345}],
                },
            ),
        ):
            text = await tools.error(tool, **arguments)
            assert "12345 is no handle of the session with the daemon" in text, tool
            assert "the objects of the session before" not in text, tool
            assert text.endswith(NOTHING_SENT), tool
        zero = await tools.error("com_release", handle=0)
        assert "0 is no handle of the session with the daemon" in zero
        assert "handle" in await tools.error("com_release", handle=-1)
        assert tool_commands(guest) == before
        assert guest.com.invoked == []


async def test_the_session_holds_at_most_1024_objects(guest: FakeGuest) -> None:
    assert proto.COM_MAX_HANDLES == 1024
    async with tools_for(guest) as tools:
        handle, obj = await create(tools, guest)
        many = await tools.call("com_call", handle=handle, member="Many", args=[1021])
        assert len(guest.com.held) == guest.com.entries == 1022
        # A response with three objects: the call is made, the response is
        # not sent, and the daemon releases the two that had their handles.
        text = await tools.error("com_call", handle=handle, member="Many", args=[3])
        assert "The daemon answered E_TOO_LARGE." in text
        assert "The call was made, but its response was not sent" in text
        assert "more than 1024 objects" in text
        assert "The daemon released the objects of that response." in text
        assert "com_release" in text
        assert guest.com.invoked[-1].member == "Many"
        assert guest.com.released == obj.children[-3:-1]
        assert all(child.released for child in obj.children[-3:])
        assert len(guest.com.held) == guest.com.entries == 1022
        await tools.call("com_call", handle=handle, member="Many", args=[2])
        assert len(guest.com.held) == guest.com.entries == 1024
        for tool, arguments in (
            ("com_get", {"handle": handle, "member": "Child"}),
            ("com_create", {"class_name": fakecom.INPROC}),
        ):
            text = await tools.error(tool, **arguments)
            assert "The daemon answered E_TOO_LARGE." in text, tool
        assert guest.com.entries == 1024

        await tools.call("com_release", handle=many["value"][0]["handle"])
        child = await tools.call("com_get", handle=handle, member="Child")
        assert child["value"]["handle"] in guest.com.held
        assert guest.com.entries == 1024


async def test_a_response_above_the_largest_one_is_not_sent() -> None:
    async with FakeGuest(max_response=4096) as small, tools_for(small) as tools:
        handle, obj = await create(tools, small)
        # The value and the DISPID fit up to max_response minus 16 bytes.
        fits = "x" * ((4096 - proto.COM_RESULT_OVERHEAD - 4 - 5) // 2)
        echo = await tools.call("com_call", handle=handle, member="Echo", args=[fits])
        assert echo["value"] == fits
        text = await tools.error(
            "com_call", handle=handle, member="Echo", args=[fits + "x"]
        )
        assert "The daemon answered E_TOO_LARGE." in text
        assert "the response is larger than a COM response may be" in text
        # The objects of a response that is not sent are released.
        obj.value = commsg.array([fakecom.objref(obj.child()), commsg.bstr(fits)])
        text = await tools.error("com_get", handle=handle, member="Value")
        assert "The daemon answered E_TOO_LARGE." in text
        assert small.com.entries == 1
        assert small.com.released == [obj.children[0]]


async def test_com_result_returns_a_late_result_of_the_largest_size() -> None:
    config = {"request_timeout_ms": SHORT}
    async with (
        FakeGuest(max_response=4096) as small,
        tools_for(small, **config) as tools,
    ):
        handle, obj = await create(tools, small)
        fits = "x" * ((4096 - proto.COM_RESULT_OVERHEAD - 4 - 5) // 2)
        obj.value = commsg.bstr(fits)
        result = await tools.call("com_get", handle=handle, member="LateValue")
        await returned(small, obj)
        # The response of COM_RESULT is longer than the one that it carries.
        late = await tools.call("com_result", call=result["call"])
        assert (late["status"], late["value"]) == ("OK", fits)
        # A longer result is kept as E_TOO_LARGE.
        obj.value = commsg.bstr(fits + "x")
        result = await tools.call("com_get", handle=handle, member="LateValue")
        await returned(small, obj)
        late = await tools.call("com_result", call=result["call"])
        assert (late["status"], late["ok"]) == ("E_TOO_LARGE", False)
        assert "value" not in late
        assert late["note"].startswith(
            "The daemon answered E_TOO_LARGE. The call was made, but its "
            "response was not sent"
        )


# ---- E_HRESULT -----------------------------------------------------------------------


async def test_e_hresult_names_the_step_the_argument_and_the_excepinfo(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest) as tools:
        handle, _obj = await create(tools, guest)
        failed = await tools.error("com_call", handle=handle, member="Fail")
        assert failed == (
            "Error executing tool com_call: The daemon answered E_HRESULT "
            "0x80020009. HRESULT 0x80020009 (DISP_E_EXCEPTION) at the step "
            "COM_STEP_INVOKE (Invoke); EXCEPINFO: code 1004, scode 0x800A03EC, "
            'source "Test Server", description "The method failed: '
            'za\u017c\u00f3\u0142\u0107", help file "C:\\TEST\\TEST.HLP", help context 77. '
            "The flags of the call were method."
        )
        mismatch = await tools.error(
            "com_call", handle=handle, member="Add", args=[1, "x"]
        )
        assert (
            "HRESULT 0x80020005 (DISP_E_TYPEMISMATCH) at the step COM_STEP_INVOKE"
            in mismatch
        )
        assert (
            "Invoke reported argument 1 (counted from 0) as the wrong one" in mismatch
        )
        assert "EXCEPINFO" not in mismatch
        assert "exception" not in mismatch
        first = await tools.error(
            "com_call", handle=handle, member="Add", args=["x", 1]
        )
        assert "Invoke reported argument 0 (counted from 0) as the wrong one" in first
        missing = await tools.error(
            "com_call", handle=handle, member="Add", args=[1, {"type": "missing"}]
        )
        assert (
            "HRESULT 0x80020004 (DISP_E_PARAMNOTFOUND) at the step COM_STEP_INVOKE"
            in missing
        )
        assert "Invoke reported argument 1 (counted from 0) as the wrong one" in missing
        count = await tools.error("com_call", handle=handle, member="Add", args=[1])
        assert "HRESULT 0x8002000E (DISP_E_BADPARAMCOUNT)" in count
        assert "argument" not in count
        # An exception in the call, caught by the daemon.
        fault = await tools.error("com_call", handle=handle, member="Fault")
        assert (
            "HRESULT 0x80010105 (RPC_E_SERVERFAULT) at the step COM_STEP_INVOKE"
            in fault
        )
        assert "the daemon caught the exception 0xC0000005 in the call" in fault
        # An error whose EXCEPINFO the daemon could not have filled.
        broken = await tools.error("com_call", handle=handle, member="Broken")
        assert (
            "HRESULT 0x80020009 (DISP_E_EXCEPTION) at the step COM_STEP_INVOKE"
            in broken
        )
        assert (
            "the function of the server that fills the EXCEPINFO raised the "
            "exception 0xC0000005, which the daemon caught, so the error comes "
            "without its description"
        ) in broken
        assert "EXCEPINFO:" not in broken
        # The object is still usable after each of them.
        name = await tools.call("com_get", handle=handle, member="Name")
        assert name["value"] == fakecom.INPROC


async def test_an_object_in_a_result_that_fails_when_asked_for_idispatch(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest, request_timeout_ms=SHORT) as tools:
        handle, obj = await create(tools, guest)
        good, bad = obj.child(), obj.child()
        bad.query_fault = fakecom.ACCESS_VIOLATION
        obj.value = commsg.array([fakecom.objref(good), fakecom.objref(bad)])
        text = await tools.error("com_get", handle=handle, member="Value")
        assert (
            "HRESULT 0x80010105 (RPC_E_SERVERFAULT) at the step COM_STEP_QUERY" in text
        )
        assert "the daemon caught the exception 0xC0000005 in the call" in text
        assert (
            "The member was called: the failure came when the daemon asked an "
            "object in its result for IDispatch. The flags of the call were get."
        ) in text
        # The object that had its handle already was released.
        assert guest.com.released == [good]
        assert set(guest.com.held) == {handle}
        # The same failure as a late result.
        obj.value = fakecom.objref(bad)
        result = await tools.call("com_get", handle=handle, member="LateValue")
        await returned(guest, obj)
        late = await tools.call("com_result", call=result["call"])
        assert late["error"] == {
            "hresult": "0x80010105",
            "name": "RPC_E_SERVERFAULT",
            "step": "COM_STEP_QUERY",
            "fault": "0xC0000005",
        }
        assert late["note"].endswith(
            "The member was called: the failure came when the daemon asked an "
            "object in its result for IDispatch."
        )


async def test_a_daemon_without_memory_for_the_arguments_calls_no_member(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest) as tools:
        handle, obj = await create(tools, guest)
        guest.com.no_memory = True
        for tool, arguments in (
            ("com_call", {"member": "Quit"}),
            ("com_get", {"member": "Name"}),
            ("com_set", {"member": "Value", "args": ["x"]}),
        ):
            text = await tools.error(tool, handle=handle, **arguments)
            assert text.endswith(
                "The daemon answered E_WIN32 8. The daemon had no memory for "
                "the arguments or for the name of the member, or OLE made no "
                "array for an array argument: the member was not called."
            ), tool
        assert guest.com.invoked == []
        assert not obj.quit
        guest.com.no_memory = False
        await tools.call("com_call", handle=handle, member="Quit")
        assert obj.quit


async def test_a_request_above_the_frame_cap_is_not_sent(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        handle, _obj = await create(tools, guest)
        before = tool_commands(guest)
        text = await tools.error(
            "com_call", handle=handle, member="Echo", args=["x" * proto.MAX_PAYLOAD]
        )
        assert "The request is too large" in text
        assert "exceeds the frame cap" in text
        assert tool_commands(guest) == before
        # The handle was checked for a request that was not sent; it stays.
        name = await tools.call("com_get", handle=handle, member="Name")
        assert name["value"] == fakecom.INPROC


async def test_an_hresult_without_a_name_is_given_as_its_number(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest) as tools:
        handle, obj = await create(tools, guest)

        async def odd(_flags: int, _args: list[Value]) -> Value:
            raise fakecom.ComFailure(
                0x80040200,
                info=fakecom.Info(0, 0x80040200, "half \ud800", "", "", 0),
            )

        obj.members.append(fakecom.Member(40, "Odd", proto.COM_METHOD, odd))
        text = await tools.error("com_call", handle=handle, member="Odd")
        assert (
            "HRESULT 0x80040200 at the step COM_STEP_INVOKE (Invoke); EXCEPINFO:"
            in text
        )
        # Half of a surrogate pair in a text of the server is U+FFFD.
        assert 'source "half \ufffd", description "", help file ""' in text
        text.encode("utf-8")


# ---- a call that does not return by its deadline -------------------------------------


async def test_a_call_that_has_not_returned_is_pending_and_com_result_has_its_value(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest, request_timeout_ms=SHORT) as tools:
        handle, obj = await create(tools, guest)
        result = await tools.call("com_call", handle=handle, member="Wait")
        call = result["call"]
        assert result == {
            "handle": handle,
            "flags": ["method"],
            "member": "Wait",
            "pending": True,
            "call": call,
            "hint": result["hint"],
        }
        # The id is that of the request on the wire.
        assert (proto.COM_INVOKE, call) in guest.requests
        hint = result["hint"]
        assert "The call has started and has not returned by its deadline" in hint
        assert "every com_* tool, com_result too, fails with E_BUSY" in hint
        assert f"com_result (call {call})" in hint
        # The order of the ways out: the windows, the result, the process
        # of a local server, the restart of Windows.
        places = [
            hint.index(word)
            for word in (
                "ui_get_window_tree",
                "close the dialog",
                "com_result has its result",
                "proc_kill",
                "sys_reset",
            )
        ]
        assert places == sorted(places)
        assert "If a local server" in hint
        assert "If an in-process server" in hint

        # The worker is occupied: nothing else of COM is started.
        assert guest.com.busy
        invoked = len(guest.com.invoked)
        for tool, arguments in (
            ("com_get", {"handle": handle, "member": "Name"}),
            ("com_create", {"class_name": fakecom.INPROC}),
            ("com_members", {"handle": handle}),
        ):
            text = await tools.error(tool, **arguments)
            assert "The daemon answered E_BUSY." in text, tool
            assert NOT_STARTED in text, tool
            assert "HEALTH_COM_BUSY" in text, tool
            assert text.index("ui_get_window_tree") < text.index("proc_kill"), tool
            assert text.index("proc_kill") < text.index("sys_reset"), tool
            assert text.endswith("Then repeat this call."), tool
        early = await tools.error("com_result", call=call)
        assert "The daemon answered E_BUSY." in early
        assert "has not returned yet" in early
        assert early.endswith("Then call com_result again.")
        assert len(guest.com.invoked) == invoked
        assert len(guest.com.created) == 1

        await returned(guest, obj)
        late = await tools.call("com_result", call=call)
        assert late == {
            "state": "this",
            "call": call,
            "command": "COM_INVOKE",
            "tool": "com_call",
            "status": "OK",
            "ok": True,
            "dispid": 9,
            "value": "late",
        }
        # COM_RESULT does not remove the result, and 0 asks for whichever.
        assert await tools.call("com_result", call=call) == late
        assert await tools.call("com_result") == late
        name = await tools.call("com_get", handle=handle, member="Name")
        assert name["value"] == fakecom.INPROC


async def test_a_call_is_pending_also_when_the_clock_of_the_guest_runs_slow(
    guest: FakeGuest,
) -> None:
    # The daemon counts the deadline with the clock of the guest. At a
    # tenth of the speed of the host its E_TIMEOUT comes 1.5 s after the
    # request; the bridge waits 1.15 s and then asks the daemon for the
    # clock of the guest before it gives the request up.
    guest.clock_rate = 0.1
    async with tools_for(guest, request_timeout_ms=SHORT) as tools:
        handle, obj = await create(tools, guest)
        result = await tools.call("com_call", handle=handle, member="Wait")
        assert result["pending"] is True
        call = result["call"]
        # The session is the one that made the object: the handle is
        # still one, and the late result is kept.
        assert guest.sessions == 1
        await returned(guest, obj)
        late = await tools.call("com_result", call=call)
        assert (late["state"], late["ok"], late["value"]) == ("this", True, "late")
        name = await tools.call("com_get", handle=handle, member="Name")
        assert name["value"] == fakecom.INPROC
        # sys_health tells that the bridge asked for the clock of the guest.
        bridge = (await tools.call("sys_health"))["bridge"]
        assert bridge["guest_clock_questions"] >= 1
        assert bridge["requests_without_response"] == 0
        assert bridge["connections_lost"] == 0


async def test_a_call_that_returns_within_timeout_ms_is_not_pending(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest, request_timeout_ms=SHORT) as tools:
        handle, obj = await create(tools, guest)
        loop = asyncio.get_running_loop()
        loop.call_later(2 * SHORT / 1000, obj.gate.set)
        result = await tools.call(
            "com_call", handle=handle, member="Wait", timeout_ms=5000
        )
        assert result["value"] == "late"
        assert "pending" not in result
        # The deadline of the request is the request timeout of the bridge
        # and `timeout_ms` together.
        assert guest.com.requests[-1].timeout_ms == SHORT + 5000
        await tools.call("com_get", handle=handle, member="Name")
        assert guest.com.requests[-1].timeout_ms == SHORT
        for tool, arguments in (
            ("com_create", {"class_name": fakecom.INPROC}),
            ("com_attach", {"class_name": fakecom.INPROC}),
            ("com_members", {"handle": handle}),
            ("com_set", {"handle": handle, "member": "Value", "args": [1]}),
            ("com_release", {"handle": handle}),
        ):
            await tools.result(tool, timeout_ms=1000, **arguments)
            assert guest.com.requests[-1].timeout_ms == SHORT + 1000, tool


async def test_timeout_ms_is_bounded_by_the_longest_deadline_of_the_daemon(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest, request_timeout_ms=5000) as tools:
        handle, obj = await create(tools, guest)
        before = tool_commands(guest)
        for tool, arguments in (
            ("com_create", {"class_name": fakecom.INPROC}),
            ("com_attach", {"class_name": fakecom.INPROC}),
            ("com_release", {"handle": handle}),
            ("com_call", {"handle": handle, "member": "Quit"}),
            ("com_get", {"handle": handle, "member": "Name"}),
            ("com_set", {"handle": handle, "member": "Value", "args": [1]}),
            ("com_members", {"handle": handle}),
        ):
            long = await tools.error(tool, timeout_ms=595001, **arguments)
            assert "timeout_ms must be from 0 to 595000" in long, tool
            assert "a deadline of at most 600000 ms; timeout_ms is 595001" in long, tool
            negative = await tools.error(tool, timeout_ms=-1, **arguments)
            assert "timeout_ms must be from 0 to 595000" in negative, tool
        assert tool_commands(guest) == before
        assert handle in guest.com.held
        assert not obj.quit
        await tools.call("com_get", handle=handle, member="Name", timeout_ms=595000)
        assert guest.com.requests[-1].timeout_ms == 600000


async def test_com_result_makes_the_objects_of_a_late_result_handles(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest, request_timeout_ms=SHORT) as tools:
        handle, obj = await create(tools, guest)
        call = await pending_wait(tools, handle, "object")
        await returned(guest, obj)
        # The object has its handle on the daemon; it is none of the
        # session before a COM_RESULT returns the result.
        assert guest.com.entries == 2
        assert set(guest.com.held) == {handle}
        late = await tools.call("com_result", call=call)
        child = late["value"]["handle"]
        assert late["value"] == {"type": "object", "handle": child}
        assert (late["ok"], late["tool"], late["dispid"]) == (True, "com_call", 9)
        assert set(guest.com.held) == {handle, child}
        name = await tools.call("com_get", handle=child, member="Name")
        assert name["value"] == f"{fakecom.INPROC}.child0"

        # The same result once more names the same handle.
        assert await tools.call("com_result", call=call) == late
        await tools.call("com_release", handle=child)
        assert obj.children[0].released
        # After the release the result is still there; its handle is not.
        assert await tools.call("com_result") == late
        before = tool_commands(guest)
        text = await tools.error("com_get", handle=child, member="Name")
        assert f"The handle {child} was given to com_release" in text
        assert tool_commands(guest) == before


async def test_com_result_has_the_handle_of_a_late_com_create(guest: FakeGuest) -> None:
    async with tools_for(guest, request_timeout_ms=SHORT) as tools:
        # CoCreateInstance waits, as for a server that is occupied.
        known = guest.com.find_class(fakecom.INPROC)
        known.gate = asyncio.Event()
        result = await tools.call("com_create", class_name=fakecom.INPROC)
        call = result["call"]
        assert result == {
            "class_name": fakecom.INPROC,
            "context": "any",
            "pending": True,
            "call": call,
            "hint": result["hint"],
        }
        assert guest.com.busy
        known.gate.set()
        await wait_until(lambda: not guest.com.busy)
        # The daemon holds the object; its handle is none of the session
        # before a COM_RESULT returns it.
        (obj,) = guest.com.created
        assert (guest.com.entries, guest.com.held) == (1, {})
        late = await tools.call("com_result", call=call)
        handle = late["handle"]
        assert late == {
            "state": "this",
            "call": call,
            "command": "COM_CREATE",
            "tool": "com_create",
            "status": "OK",
            "ok": True,
            "handle": handle,
        }
        assert guest.com.held == {handle: obj}
        name = await tools.call("com_get", handle=handle, member="Name")
        assert name["value"] == fakecom.INPROC
        await tools.call("com_release", handle=handle)
        # The result is still there after the release; its handle is invalid.
        assert await tools.call("com_result", call=call) == late
        text = await tools.error("com_get", handle=handle, member="Name")
        assert f"The handle {handle} was given to com_release" in text
        assert obj.released


async def test_com_result_has_the_members_of_a_late_com_members(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest, request_timeout_ms=SHORT) as tools:
        handle, obj = await create(tools, guest)
        whole = await tools.call("com_members", handle=handle)
        # The call for the type information waits like a call of a member.
        obj.typeinfo_gate = asyncio.Event()
        result = await tools.call("com_members", handle=handle, max_items=4)
        call = result["call"]
        assert result == {
            "handle": handle,
            "pending": True,
            "call": call,
            "hint": result["hint"],
        }
        obj.typeinfo_gate.set()
        await wait_until(lambda: not guest.com.busy)
        late = await tools.call("com_result", call=call)
        assert late == {
            "state": "this",
            "call": call,
            "command": "COM_MEMBERS",
            "tool": "com_members",
            "status": "OK",
            "ok": True,
            "type_name": "ITestObject",
            "type_kind": 4,
            "truncated": True,
            "count": 4,
            "members": whole["members"][:4],
        }


async def test_objects_inside_an_array_of_a_late_result(guest: FakeGuest) -> None:
    async with tools_for(guest, request_timeout_ms=SHORT) as tools:
        handle, obj = await create(tools, guest)
        call = await pending_wait(tools, handle, "objects")
        await returned(guest, obj)
        late = await tools.call("com_result", call=call)
        children = [item["handle"] for item in late["value"]]
        assert len(children) == 2
        for child in children:
            await tools.call("com_release", handle=child)
        assert [child.released for child in obj.children] == [True, True]


async def test_com_result_has_the_e_hresult_of_a_late_failure(guest: FakeGuest) -> None:
    async with tools_for(guest, request_timeout_ms=SHORT) as tools:
        handle, obj = await create(tools, guest)
        call = await pending_wait(tools, handle, "fail")
        await returned(guest, obj)
        late = await tools.call("com_result", call=call)
        assert late == {
            "state": "this",
            "call": call,
            "command": "COM_INVOKE",
            "tool": "com_call",
            "status": "E_HRESULT",
            "ok": False,
            "error": {
                "hresult": "0x80020009",
                "name": "DISP_E_EXCEPTION",
                "step": "COM_STEP_INVOKE",
                "excepinfo": {
                    "code": 1004,
                    "scode": "0x800A03EC",
                    "source": "Test Server",
                    "description": "The method failed: za\u017c\u00f3\u0142\u0107",
                    "help_file": "C:\\TEST\\TEST.HLP",
                    "help_context": 77,
                },
            },
            "note": late["note"],
        }
        assert late["note"].startswith(
            "The call failed: HRESULT 0x80020009 (DISP_E_EXCEPTION) at the step "
            "COM_STEP_INVOKE (Invoke); EXCEPINFO: code 1004"
        )


async def test_com_result_shows_which_of_the_three_states_the_daemon_has(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest, request_timeout_ms=SHORT) as tools:
        handle, obj = await create(tools, guest)
        # COM_RES_NONE: the session has no late result.
        none = await tools.call("com_result")
        assert none == {"state": "none", "note": "The session has no late result."}
        asked = await tools.call("com_result", call=77)
        assert asked["state"] == "none"
        assert asked["note"] == (
            "The session has no late result. Call 77 did not return `pending` "
            "in this session, or the daemon no longer has its result."
        )

        call = await pending_wait(tools, handle, tool="com_get")
        await returned(guest, obj)
        # COM_RES_OTHER: the session has the late result of another call.
        other = await tools.call("com_result", call=call + 1000)
        assert other == {
            "state": "other",
            "call": call,
            "command": "COM_INVOKE",
            "tool": "com_get",
            "note": other["note"],
        }
        assert (
            f"The session has the late result of call {call} (COM_INVOKE)"
            in other["note"]
        )
        assert f"not of call {call + 1000}" in other["note"]
        assert f"com_result (call {call})" in other["note"]
        # COM_RES_THIS.
        this = await tools.call("com_result", call=call)
        assert (this["state"], this["tool"], this["value"]) == (
            "this",
            "com_get",
            "late",
        )
        assert "call" in await tools.error("com_result", call=-1)
    assert sent(guest, proto.COM_RESULT) == 4


async def test_a_late_result_that_is_replaced_unread_loses_its_objects(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest, request_timeout_ms=SHORT) as tools:
        handle, obj = await create(tools, guest)
        first = await pending_wait(tools, handle, "object")
        await returned(guest, obj)
        (child,) = obj.children
        assert not child.released
        # The next call is pending too; no com_result came between.
        result = await tools.call("com_call", handle=handle, member="Wait")
        second = result["call"]
        assert result["pending"] is True
        assert (
            f"No com_result has returned the late result of call {first}: the "
            "late result of this call replaces it, and the daemon releases the "
            "objects of the replaced result."
        ) in result["hint"]
        await returned(guest, obj)
        # The daemon released the object of the first result.
        assert child.released
        assert guest.com.entries == 1

        gone = await tools.call("com_result", call=first)
        assert gone["state"] == "other"
        assert (gone["call"], gone["tool"]) == (second, "com_call")
        assert f"that of call {first} was replaced" in gone["note"]
        assert "unless a com_result had returned it before" in gone["note"]
        late = await tools.call("com_result", call=second)
        assert (late["state"], late["value"]) == ("this", "late")
        # A third pending call has nothing unread before it.
        third = await tools.call("com_call", handle=handle, member="Wait")
        assert "No com_result has returned" not in third["hint"]
        await returned(guest, obj)


async def test_a_request_that_waits_behind_a_call_is_never_run(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest, request_timeout_ms=500) as tools:
        handle, obj = await create(tools, guest)
        waiting = asyncio.create_task(
            tools.result("com_call", handle=handle, member="Wait")
        )
        await wait_until(lambda: len(guest.com.invoked) == 1)
        # The second request reaches the daemon before the deadline of the
        # first has passed, and waits for the worker until its own.
        queued = asyncio.create_task(
            tools.result("com_set", handle=handle, member="Value", args=["set"])
        )
        await wait_until(lambda: guest.com.queued == 1)
        assert not guest.com.busy
        first, second = await waiting, await queued
        assert first.structured_content is not None
        assert first.structured_content["pending"] is True
        # Not started: an error whose text states that nothing was run.
        assert second.is_error
        text = second.content[0].text  # type: ignore[union-attr]
        assert "The daemon answered E_BUSY." in text
        assert NOT_STARTED in text
        await returned(guest, obj)
        assert [call.member for call in guest.com.invoked] == ["Wait"]
        assert obj.value == commsg.empty()
        late = await tools.call("com_result")
        assert late["call"] == first.structured_content["call"]


async def test_a_ui_stall_starts_no_com_request(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        handle, obj = await create(tools, guest)
        guest.set_ui_stalled(True)
        for tool, arguments in (
            ("com_call", {"handle": handle, "member": "Quit"}),
            ("com_create", {"class_name": fakecom.INPROC}),
        ):
            text = await tools.error(tool, **arguments)
            assert "The daemon answered E_UI_STALLED." in text, tool
            assert NOT_STARTED in text, tool
            assert "during a ui stall. Call sys_health." in text, tool
        # com_release has not started either: its handle stays.
        text = await tools.error("com_release", handle=handle)
        assert "The daemon answered E_UI_STALLED." in text
        assert text.endswith("The handle is still valid.")
        late = await tools.error("com_result")
        assert "The daemon answers no COM command during a ui stall" in late
        guest.set_ui_stalled(False)
        assert not obj.quit
        assert len(guest.com.created) == 1
        assert guest.com.released == []
        name = await tools.call("com_get", handle=handle, member="Name")
        assert name["value"] == fakecom.INPROC
        await tools.call("com_release", handle=handle)


async def test_a_cancelled_request_was_not_started(guest: FakeGuest) -> None:
    async with tools_for(guest, request_timeout_ms=2000) as tools:
        handle, obj = await create(tools, guest)
        other, _other_obj = await create(tools, guest)
        waiting = asyncio.create_task(
            tools.result("com_call", handle=handle, member="Wait")
        )
        await wait_until(lambda: len(guest.com.invoked) == 1)
        queued = asyncio.create_task(tools.result("com_release", handle=other))
        await wait_until(lambda: guest.com.queued == 1)
        assert guest.com.cancel_queued() == 1
        result = await queued
        assert result.is_error
        text = result.content[0].text  # type: ignore[union-attr]
        assert "The daemon answered E_CANCELLED." in text
        assert "The request was cancelled before it started: nothing was run." in text
        assert text.endswith("The handle is still valid.")
        obj.gate.set()
        done = await waiting
        assert done.structured_content is not None
        assert done.structured_content["value"] == "late"
        # The handle of the cancelled release is a handle of the session.
        assert guest.com.released == []
        await tools.call("com_release", handle=other)


# ---- the handle of com_release -------------------------------------------------------


async def test_a_release_that_has_not_returned_has_invalidated_its_handle(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest, request_timeout_ms=SHORT) as tools:
        handle, obj = await create(tools, guest)
        other, _other_obj = await create(tools, guest)
        # The release waits for the server of the object.
        obj.release_gate = asyncio.Event()
        result = await tools.call("com_release", handle=handle)
        call = result["call"]
        assert result == {
            "handle": handle,
            "pending": True,
            "call": call,
            "hint": result["hint"],
        }
        assert result["hint"].startswith(
            "The handle is invalid: the release still runs on the guest. The call "
            "has started"
        )
        assert handle not in guest.com.held
        # The bridge sends the handle no more, also while the call runs.
        before = tool_commands(guest)
        for tool, arguments in (
            ("com_release", {}),
            ("com_get", {"member": "Name"}),
        ):
            text = await tools.error(tool, handle=handle, **arguments)
            assert f"The handle {handle} was given to com_release" in text, tool
            assert text.endswith(NOTHING_SENT), tool
        assert tool_commands(guest) == before
        # Another handle is not refused by the bridge: the daemon answers.
        assert "E_BUSY" in await tools.error("com_get", handle=other, member="Name")

        obj.release_gate.set()
        await wait_until(lambda: not guest.com.busy)
        late = await tools.call("com_result", call=call)
        assert late == {
            "state": "this",
            "call": call,
            "command": "COM_RELEASE",
            "tool": "com_release",
            "status": "OK",
            "ok": True,
            "released": True,
        }
        assert obj.released
        text = await tools.error("com_get", handle=handle, member="Name")
        assert f"The handle {handle} was given to com_release" in text
        name = await tools.call("com_get", handle=other, member="Name")
        assert name["value"] == fakecom.INPROC


async def test_a_release_that_fails_has_used_its_handle_up(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        handle, obj = await create(tools, guest)
        obj.release_fault = fakecom.ACCESS_VIOLATION
        text = await tools.error("com_release", handle=handle)
        assert "The daemon answered E_HRESULT 0x80010105." in text
        assert (
            "HRESULT 0x80010105 (RPC_E_SERVERFAULT) at the step COM_STEP_RELEASE (Release)"
            in text
        )
        assert "the daemon caught the exception 0xC0000005 in the call" in text
        assert guest.com.held == {}
        before = tool_commands(guest)
        again = await tools.error("com_release", handle=handle)
        assert f"The handle {handle} was given to com_release" in again
        assert tool_commands(guest) == before


async def test_a_release_that_was_not_started_keeps_its_handle(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest, request_timeout_ms=SHORT) as tools:
        handle, obj = await create(tools, guest)
        other, _other_obj = await create(tools, guest)
        await pending_wait(tools, handle)
        # The worker is occupied: the release is answered with E_BUSY.
        text = await tools.error("com_release", handle=other)
        assert "The daemon answered E_BUSY." in text
        assert NOT_STARTED in text
        assert text.endswith("Then repeat this call. The handle is still valid.")
        assert other in guest.com.held
        await returned(guest, obj)
        assert await tools.call("com_release", handle=other) == {
            "handle": other,
            "released": True,
        }


# ---- the end of a session ------------------------------------------------------------


async def test_the_handles_of_a_session_end_with_it(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        handle, obj = await create(tools, guest)
        child = (await tools.call("com_get", handle=handle, member="Child"))["value"]
        released = (await tools.call("com_get", handle=handle, member="Child"))["value"]
        await tools.call("com_release", handle=released["handle"])
        # The connection ends, as when the worker of the daemon crashes;
        # the daemon releases the objects of the session.
        guest.drop_session()
        await wait_until(lambda: obj.released)
        assert guest.com.held == {}
        before = tool_commands(guest)
        for tool, arguments in (
            ("com_get", {"handle": handle, "member": "Name"}),
            ("com_call", {"handle": child["handle"], "member": "Quit"}),
            ("com_release", {"handle": handle}),
            ("com_members", {"handle": handle}),
            ("com_set", {"handle": handle, "member": "Value", "args": [1]}),
        ):
            text = await tools.error(tool, **arguments)
            assert "was returned in a session with the daemon that has ended" in text, (
                tool
            )
            assert "the objects of a session end with it" in text, tool
            assert "com_create or com_attach" in text, tool
            assert "proc_list" in text, tool
            assert "proc_kill" in text, tool
            assert text.endswith(NOTHING_SENT), tool
        # A handle that was never one, after a session has ended.
        unknown = await tools.error("com_get", handle=12345, member="Name")
        assert "12345 is no handle of the session with the daemon" in unknown
        assert "the objects of the session before ended with it" in unknown
        # A handle that the ended session had released is one of that session.
        old = await tools.error("com_get", handle=released["handle"], member="Name")
        assert "is no handle of the session with the daemon" in old
        assert tool_commands(guest) == before
        assert guest.sessions == 2

        # An object of the open session inside the arguments, an old one
        # as the target, and the other way round.
        fresh, fresh_obj = await create(tools, guest)
        before = tool_commands(guest)
        mixed = await tools.error(
            "com_set",
            handle=fresh,
            member="Value",
            args=[{"type": "object", "handle": handle}],
        )
        assert f"The handle {handle} was returned in a session" in mixed
        assert tool_commands(guest) == before
        assert fresh_obj.value == commsg.empty()
        name = await tools.call("com_get", handle=fresh, member="Name")
        assert name["value"] == fakecom.INPROC


async def test_the_handles_end_when_the_daemon_restarts(guest: FakeGuest) -> None:
    guest.restart_delay = 0.1
    async with tools_for(guest) as tools:
        handle, _obj = await create(tools, guest)
        child = (await tools.call("com_get", handle=handle, member="Child"))["value"]
        guest.end_worker()
        await wait_until(lambda: guest.restarts == 1 and guest.listening)
        assert guest.com.held == {}
        before = tool_commands(guest)
        for old in (handle, child["handle"]):
            text = await tools.error("com_get", handle=old, member="Name")
            assert f"The handle {old} was returned in a session" in text
            assert text.endswith(NOTHING_SENT)
        assert tool_commands(guest) == before
        fresh, _fresh_obj = await create(tools, guest)
        name = await tools.call("com_get", handle=fresh, member="Name")
        assert name["value"] == fakecom.INPROC
        health = await tools.call("sys_health")
        assert health["health"]["restarts"] == 1


async def test_a_number_of_an_ended_session_can_be_a_handle_again(
    guest: FakeGuest,
) -> None:
    # A worker starts the counters inside its handles at random values, so
    # it can give a number that an ended session had.
    async with tools_for(guest) as tools:
        handle, _obj = await create(tools, guest)
        guest.drop_session()
        await wait_until(lambda: guest.com.held == {})
        guest.com.reuse_next = handle
        fresh, fresh_obj = await create(tools, guest)
        assert fresh == handle
        name = await tools.call("com_get", handle=fresh, member="Name")
        assert name["value"] == fakecom.INPROC
        await tools.call("com_release", handle=fresh)
        assert fresh_obj.released
        text = await tools.error("com_get", handle=fresh, member="Name")
        assert f"The handle {fresh} was given to com_release" in text


async def test_a_session_that_ends_during_a_call_has_an_unknown_outcome(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest, request_timeout_ms=2000) as tools:
        handle, obj = await create(tools, guest)
        waiting = asyncio.create_task(
            tools.result("com_call", handle=handle, member="Wait")
        )
        await wait_until(lambda: len(guest.com.invoked) == 1)
        guest.drop_session()
        result = await waiting
        assert result.is_error
        text = result.content[0].text  # type: ignore[union-attr]
        assert "The connection to the daemon ended before the answer came" in text
        assert "It is unknown whether the guest made the change." in text
        assert "The COM objects of the session ended with its connection" in text
        assert (
            "every handle from before is invalid, and a late result is not kept" in text
        )
        assert "com_create or com_attach" in text

        # The call of the ended session still runs: the worker is occupied
        # for the next session, and nothing of it is started.
        text = await tools.error("com_create", class_name=fakecom.INPROC)
        assert "The daemon answered E_BUSY." in text
        assert "or a call of a session that has ended still runs" in text
        assert len(guest.com.created) == 1
        # The call returns; the daemon keeps no late result of the ended
        # session and releases its objects.
        obj.gate.set()
        await wait_until(lambda: not guest.com.busy)
        assert obj.released
        assert guest.com.entries == 0
        assert (await tools.call("com_result"))["state"] == "none"
        old = await tools.error("com_get", handle=handle, member="Name")
        assert f"The handle {handle} was returned in a session" in old
        await create(tools, guest)


async def next_session(tools: Tools, guest: FakeGuest) -> None:
    """Has the bridge open its next session with the daemon.

    A tool that the bridge sends before it has seen the end of its
    connection fails; the tool after it opens the session.
    """
    sessions = guest.sessions
    while guest.sessions == sessions:
        await tools.result("sys_health")


async def test_a_tool_waits_while_the_daemon_releases_the_objects_of_an_ended_session(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest, request_timeout_ms=2000) as tools:
        _, obj = await create(tools, guest)
        # The release of the object waits for its server.
        obj.release_gate = asyncio.Event()
        guest.drop_session()
        await next_session(tools, guest)
        assert guest.com.busy
        assert not guest.com.refuses
        waiting = asyncio.create_task(
            tools.call("com_create", class_name=fakecom.INPROC)
        )
        # The daemon has the request and has started nothing of it.
        await wait_until(lambda: tool_commands(guest) == [proto.COM_CREATE] * 2)
        assert len(guest.com.created) == 1
        assert not waiting.done()
        health = await tools.call("sys_health")
        assert health["health"]["flag_names"] == ["HEALTH_COM_BUSY"]
        assert health["health"]["jobs_abandoned"] == 0
        assert not waiting.done()

        obj.release_gate.set()
        made = await waiting
        # The object of the ended session was released before the request
        # started.
        assert obj.released
        assert guest.com.held == {made["handle"]: guest.com.created[-1]}
        assert not guest.com.busy
        assert guest.sessions == 2


async def test_a_tool_whose_deadline_passes_during_that_release_was_not_run(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest, request_timeout_ms=SHORT) as tools:
        _, obj = await create(tools, guest)
        obj.release_gate = asyncio.Event()
        guest.drop_session()
        await next_session(tools, guest)
        loop = asyncio.get_running_loop()
        sent_at = loop.time()
        text = await tools.error("com_create", class_name=fakecom.INPROC)
        # The answer of the deadline, not a refusal at once.
        assert loop.time() - sent_at >= SHORT / 1000
        assert "The daemon answered E_BUSY." in text
        assert NOT_STARTED in text
        assert "while the daemon released the objects of an ended session" in text
        assert text.endswith("Then repeat this call.")
        assert len(guest.com.created) == 1
        assert guest.com.busy
        assert not guest.com.refuses

        obj.release_gate.set()
        await wait_until(lambda: not guest.com.busy)
        assert obj.released
        assert (await tools.call("com_result"))["state"] == "none"
        await create(tools, guest)
        assert len(guest.com.created) == 2


async def test_a_pending_call_of_an_ended_session_has_no_late_result(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest, request_timeout_ms=SHORT) as tools:
        handle, obj = await create(tools, guest)
        call = await pending_wait(tools, handle, "object")
        await returned(guest, obj)
        guest.drop_session()
        await wait_until(lambda: obj.released)
        # The object of the late result was released with the session.
        assert obj.children[0].released
        assert guest.com.entries == 0
        before = tool_commands(guest)
        gone = await tools.call("com_result", call=call)
        assert gone["state"] == "none"
        assert gone["note"].startswith(
            f"Call {call} was made in a session with the daemon that has ended"
        )
        assert gone["note"].endswith(NOTHING_SENT)
        assert tool_commands(guest) == before
        # Without a number the daemon is asked.
        none = await tools.call("com_result")
        assert none["state"] == "none"
        assert (
            f"The pending calls {call} were made in a session that has ended"
            in none["note"]
        )
        assert sent(guest, proto.COM_RESULT) == 1


async def test_a_server_process_that_is_ended_ends_the_waiting_call(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest, request_timeout_ms=SHORT) as tools:
        handle, obj = await create(tools, guest, fakecom.LOCAL)
        call = await pending_wait(tools, handle)
        # What proc_kill of the server process does to the object.
        obj.kill()
        await wait_until(lambda: not guest.com.busy)
        late = await tools.call("com_result", call=call)
        assert (late["status"], late["ok"]) == ("E_HRESULT", False)
        assert late["error"] == {
            "hresult": "0x800706BE",
            "name": "RPC_S_CALL_FAILED",
            "step": "COM_STEP_INVOKE",
        }
        assert "The server process ended while the call waited." in late["note"]
        text = await tools.error("com_get", handle=handle, member="Name")
        assert "HRESULT 0x800706BA (RPC_S_SERVER_UNAVAILABLE)" in text
        assert "still needs com_release, which does not wait." in text
        assert await tools.call("com_release", handle=handle) == {
            "handle": handle,
            "released": True,
        }


# ---- com_members -------------------------------------------------------------------


async def test_com_members_lists_the_functions_then_the_variables(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest) as tools:
        handle, _obj = await create(tools, guest)
        listing = await tools.call("com_members", handle=handle)
        members = listing.pop("members")
        assert listing == {
            "handle": handle,
            "type_name": "ITestObject",
            "type_kind": 4,
            "truncated": False,
            "count": 21,
        }
        assert guest.com.invoked == []
        names = [(member["id"], member["name"], member["kinds"]) for member in members]
        assert names == [
            (0, "Value", ["get"]),
            (0, "Value", ["put"]),
            (0, "Value", ["putref"]),
            (1, "Echo", ["method"]),
            (2, "Add", ["method"]),
            (3, "Name", ["get"]),
            (4, "Item", ["get"]),
            (4, "Item", ["put"]),
            (5, "Cells", ["method"]),
            (6, "Child", ["get"]),
            (7, "Fail", ["method"]),
            (8, "Fault", ["method"]),
            (9, "Wait", ["method"]),
            (10, "Describe", ["method"]),
            (11, "Many", ["method"]),
            (12, "Quit", ["method"]),
            (13, "Broken", ["method"]),
            (14, "Unsigned", ["get"]),
            (15, "LateValue", ["get"]),
            # The variables: one that is read and written, one that is read.
            (20, "Tag", ["get", "put"]),
            (21, "Version", ["get"]),
        ]
        by_key = {(member["name"], member["kinds"][0]): member for member in members}
        assert by_key["Add", "method"] == {
            "id": 2,
            "name": "Add",
            "kinds": ["method"],
            "vt": 3,
            "type": "I4",
            "nparams": 2,
            "params": ["a", "b"],
            "optional": 0,
        }
        # The put function has one parameter more than names: the new value.
        assert by_key["Item", "put"]["nparams"] == 2
        assert by_key["Item", "put"]["params"] == ["index"]
        assert by_key["Item", "get"]["nparams"] == 1
        assert by_key["Quit", "method"]["type"] == "VOID"
        assert by_key["Child", "get"]["type"] == "DISPATCH"
        assert by_key["Echo", "method"]["type"] == "VARIANT"
        # The last parameter of Describe takes all further arguments.
        assert by_key["Describe", "method"]["vararg"] is True
        assert "optional" not in by_key["Describe", "method"]
        assert by_key["Tag", "get"] == {
            "id": 20,
            "name": "Tag",
            "kinds": ["get", "put"],
            "vt": 8,
            "type": "BSTR",
            "nparams": 0,
            "params": [],
            "optional": 0,
        }


async def test_com_members_reports_when_the_list_is_cut(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        handle, _obj = await create(tools, guest)
        cut = await tools.call("com_members", handle=handle, max_items=5)
        assert (cut["truncated"], cut["count"]) == (True, 5)
        assert [member["name"] for member in cut["members"]] == [
            "Value",
            "Value",
            "Value",
            "Echo",
            "Add",
        ]
        whole = await tools.call("com_members", handle=handle, max_items=21)
        assert (whole["truncated"], whole["count"]) == (False, 21)
        almost = await tools.call("com_members", handle=handle, max_items=20)
        assert (almost["truncated"], almost["count"]) == (True, 20)
        # `name` keeps the members whose name has the text; `count` is the
        # number that the daemon sent.
        some = await tools.call("com_members", handle=handle, name="it")
        assert [member["name"] for member in some["members"]] == [
            "Item",
            "Item",
            "Wait",
            "Quit",
        ]
        assert (some["truncated"], some["count"]) == (False, 21)
        none = await tools.call("com_members", handle=handle, name="nothing")
        assert none["members"] == []
        before = tool_commands(guest)
        for value in (0, 100001):
            text = await tools.error("com_members", handle=handle, max_items=value)
            assert "max_items" in text
        assert tool_commands(guest) == before


async def test_com_members_of_an_object_without_type_information(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest) as tools:
        handle, _obj = await create(tools, guest, fakecom.NO_TYPEINFO)
        text = await tools.error("com_members", handle=handle)
        assert "HRESULT 0x80004001 (E_NOTIMPL) at the step COM_STEP_TYPEINFO" in text
        # The members are still called by name.
        name = await tools.call("com_get", handle=handle, member="Name")
        assert name["value"] == fakecom.NO_TYPEINFO


# ---- requests that the daemon refuses ------------------------------------------------


async def status_of(client: GuestClient, cmd_id: int, payload: bytes) -> int:
    """The status of the response to a request, OK included."""
    try:
        await client.request(cmd_id, payload)
    except GuestError as exc:
        return exc.status
    return proto.OK


def invoke_request(
    handle: int, flags: int, name: bytes, values: bytes, nargs: int, dispid: int = 0
) -> bytes:
    """A COM_INVOKE request from its fields, valid or not."""
    return (
        struct.pack("<IHIiH", handle, flags, 0, dispid, len(name))
        + name
        + struct.pack("<H", nargs)
        + values
    )


async def test_the_fake_refuses_the_requests_that_the_protocol_refuses(
    guest: FakeGuest, client: GuestClient
) -> None:
    # The tools build none of these requests. The test holds the model of
    # the daemon to the refusals of docs/PROTOCOL.md, so that a tool which
    # sent one would fail its test.
    handle = commsg.parse_handle(
        await client.request(proto.COM_CREATE, commsg.pack_create(fakecom.INPROC))
    )
    obj = guest.com.created[0]
    name = commsg.encode16("Echo")
    one = commsg.pack_value(commsg.i4(1))
    bad = proto.E_BAD_ARGS
    method, put = proto.COM_METHOD, proto.COM_PUT
    only_response = commsg.pack_value(commsg.unsupported(29), request=False)
    no_handle = commsg.pack_value(commsg.dispatch(7))
    past_i32 = bytes.fromhex("8301ffffff7f020000000000")
    requests = {
        "valid": (invoke_request(handle, method, name, one, 1), proto.OK),
        "no flag": (invoke_request(handle, 0, name, one, 1), bad),
        "a flag that does not exist": (invoke_request(handle, 0x10, name, one, 1), bad),
        "a name of an odd length": (
            invoke_request(handle, method, name[:-1], one, 1),
            bad,
        ),
        "a name with the character 0": (
            invoke_request(handle, method, commsg.encode16("Ec\x00ho"), one, 1),
            bad,
        ),
        "33 arguments": (invoke_request(handle, method, name, one * 33, 33), bad),
        "a put without a value": (invoke_request(handle, put, b"", b"", 0), bad),
        "fewer values than nargs": (invoke_request(handle, method, name, one, 2), bad),
        "bytes after the values": (
            invoke_request(handle, method, name, one * 2, 1),
            bad,
        ),
        "a value that only a response has": (
            invoke_request(handle, method, name, only_response, 1),
            bad,
        ),
        "no handle of the session": (
            invoke_request(handle + 1, method, name, one, 1),
            bad,
        ),
        "an argument that is no handle of the session": (
            invoke_request(handle, method, name, no_handle, 1),
            bad,
        ),
        "an array past the highest index": (
            invoke_request(handle, method, name, past_i32, 1),
            bad,
        ),
    }
    for what, (payload, status) in requests.items():
        assert await status_of(client, proto.COM_INVOKE, payload) == status, what
    # Only the valid request reached the object.
    assert [call.member for call in guest.com.invoked] == ["Echo"]

    create = {
        "another context bit": commsg.pack_create(fakecom.INPROC, 2),
        "no class name": commsg.pack_create(""),
        "128 characters": commsg.pack_create("x" * 128),
        "a class name with the character 0": commsg.pack_create("a\x00b"),
        "bytes after the context": commsg.pack_create(fakecom.INPROC) + b"\x00",
    }
    for what, payload in create.items():
        assert await status_of(client, proto.COM_CREATE, payload) == bad, what
    assert len(guest.com.created) == 1
    assert await status_of(client, proto.COM_MEMBERS, struct.pack("<I", handle)) == bad
    assert await status_of(client, proto.COM_RESULT, b"") == bad
    assert await status_of(client, proto.COM_RELEASE, struct.pack("<I", 0)) == bad
    release = struct.pack("<I", handle)
    assert await status_of(client, proto.COM_RELEASE, release) == proto.OK
    assert await status_of(client, proto.COM_RELEASE, release) == bad
    assert obj.released

    # Without the write class: E_DENIED for the three commands that have
    # one, after the form of the request was checked.
    guest.write_classes = 0
    denied = {
        proto.COM_CREATE: commsg.pack_create(fakecom.INPROC),
        proto.COM_GET_ACTIVE: commsg.pack_get_active("x"),
        proto.COM_INVOKE: invoke_request(1, method, name, one, 1),
    }
    for cmd_id, payload in denied.items():
        assert await status_of(client, cmd_id, payload) == proto.E_DENIED, cmd_id
    no_flag = invoke_request(1, 0, name, one, 1)
    assert await status_of(client, proto.COM_INVOKE, no_flag) == bad
    assert await status_of(client, proto.COM_RESULT, struct.pack("<I", 0)) == proto.OK
    assert await status_of(client, proto.COM_MEMBERS, struct.pack("<II", 1, 0)) == bad


async def test_sys_cancel_of_a_started_request_does_not_stop_the_call(
    guest: FakeGuest, client: GuestClient
) -> None:
    handle = commsg.parse_handle(
        await client.request(proto.COM_CREATE, commsg.pack_create(fakecom.INPROC))
    )
    obj = guest.com.created[0]
    wait = commsg.pack_invoke(handle, proto.COM_METHOD, "Wait")
    started = await client.submit(proto.COM_INVOKE, wait)
    await wait_until(lambda: len(guest.com.invoked) == 1)
    queued = await client.submit(proto.COM_RELEASE, commsg.pack_handle(handle))
    await wait_until(lambda: guest.com.queued == 1)
    # The request that waits for the worker is cancelled and never run.
    assert await client.cancel(queued.req_id) is True
    with pytest.raises(GuestError) as caught:
        await queued.result()
    assert caught.value.status == proto.E_CANCELLED
    # The request that has started is answered with E_TIMEOUT: its call
    # goes on, and the worker is occupied.
    assert await client.cancel(started.req_id) is True
    with pytest.raises(GuestError) as caught:
        await started.result()
    assert caught.value.status == proto.E_TIMEOUT
    assert guest.com.busy
    assert await client.cancel(started.req_id) is False
    obj.gate.set()
    await wait_until(lambda: not guest.com.busy)
    late = commsg.parse_result(
        await client.request(proto.COM_RESULT, commsg.pack_result(started.req_id))
    )
    assert (late.state, late.req_id, late.cmd, late.status) == (
        proto.COM_RES_THIS,
        started.req_id,
        proto.COM_INVOKE,
        proto.OK,
    )
    assert commsg.parse_invoke(late.payload) == (9, commsg.bstr("late"))
    assert guest.com.held == {handle: obj}


# ---- sys_health, the capability, the audit log ---------------------------------------


async def test_sys_health_names_the_occupied_worker_and_the_unread_result(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest, request_timeout_ms=SHORT) as tools:
        handle, obj = await create(tools, guest)
        idle = await tools.call("sys_health")
        assert idle["health"]["flag_names"] == []
        assert idle["detail"] == ""

        call = await pending_wait(tools, handle)
        busy = await tools.call("sys_health")
        assert busy["state"] == "ok"
        assert busy["health"]["flags"] == proto.HEALTH_COM_BUSY
        assert busy["health"]["flag_names"] == ["HEALTH_COM_BUSY"]
        assert busy["detail"] == (
            "the com worker still runs a COM call whose tool returned `pending` "
            "or whose session has ended, and com_* tools answer E_BUSY until it "
            "returns; or the worker releases the objects of an ended session, "
            "and a com_* tool waits for that. To free the com worker, look at "
            "the windows of the guest (ui_get_window_tree) and close the dialog "
            "of the server that the call waits for; end a local server that "
            "does not return with proc_kill; an in-process server that does not "
            "return needs sys_reset"
        )
        assert "COM_BUSY" in busy["hint"]

        await returned(guest, obj)
        unread = await tools.call("sys_health")
        assert unread["health"]["flag_names"] == ["HEALTH_COM_RESULT"]
        assert unread["detail"] == (
            "The daemon keeps a late result of a COM call that no com_result has "
            "returned: call com_result before the next com_* tool, because the "
            "next late result replaces it"
        )
        # A COM_RESULT that does not return the result leaves the bit.
        await tools.call("com_result", call=call + 1000)
        assert (await tools.call("sys_health"))["health"]["flag_names"] == [
            "HEALTH_COM_RESULT"
        ]
        await tools.call("com_result", call=call)
        read = await tools.call("sys_health")
        assert read["health"]["flag_names"] == []
        assert read["detail"] == ""

        # Both bits: a call runs while a late result is unread.
        await pending_wait(tools, handle)
        await returned(guest, obj)
        await pending_wait(tools, handle)
        both = await tools.call("sys_health")
        assert both["health"]["flag_names"] == ["HEALTH_COM_BUSY", "HEALTH_COM_RESULT"]
        assert "To free the com worker" in both["detail"]
        assert "call com_result before the next com_* tool" in both["detail"]
        await returned(guest, obj)


async def test_a_daemon_without_cap_com_gets_no_com_request() -> None:
    caps = (
        proto.CAP_WIN9X | proto.CAP_UI | proto.CAP_REG | proto.CAP_PROC | proto.CAP_FS
    )
    async with FakeGuest(caps=caps) as guest, tools_for(guest) as tools:
        for tool, arguments in (
            ("com_create", {"class_name": fakecom.INPROC}),
            ("com_attach", {"class_name": fakecom.INPROC}),
            ("com_release", {"handle": 1}),
            ("com_call", {"handle": 1, "member": "Quit"}),
            ("com_get", {"handle": 1, "member": "Name"}),
            ("com_set", {"handle": 1, "member": "Value", "args": [1]}),
            ("com_members", {"handle": 1}),
            ("com_result", {}),
        ):
            text = await tools.error(tool, **arguments)
            assert (
                "This guest cannot run the tool: the daemon has no COM commands" in text
            ), tool
            assert (
                "(CAP_COM): it is a build from before these commands, or COM did "
                "not start in it, and its log then has the reason" in text
            ), tool
            assert text.endswith(NOTHING_SENT), tool
        assert tool_commands(guest) == []
        assert guest.com.requests == []


async def test_the_audit_log_has_the_com_tools_that_change_the_guest(
    guest: FakeGuest, tmp_path: Path
) -> None:
    log = tmp_path / "audit.jsonl"
    running = FakeObject("running")
    guest.com.active[fakecom.LOCAL] = running
    async with tools_for(guest, AuditLog(log), request_timeout_ms=SHORT) as tools:
        handle, obj = await create(tools, guest)
        attached = await tools.call("com_attach", class_name=fakecom.LOCAL)
        await tools.call("com_get", handle=handle, member="Name")
        await tools.call("com_set", handle=handle, member="Value", args=[5])
        await tools.call("com_call", handle=handle, member="Add", args=[1, 2])
        # Read-only tools are not written.
        await tools.call("com_members", handle=handle)
        await tools.call("com_result")
        await tools.error("com_call", handle=handle, member="Fail")
        await tools.error("com_get", handle=12345, member="Name")
        call = await pending_wait(tools, handle)
        await tools.error("com_get", handle=handle, member="Name")
        await returned(guest, obj)
        await tools.call("com_result", call=call)
        await tools.call("com_release", handle=attached["handle"])
    lines = audit_lines(log)
    assert [(line["tool"], line["status"]) for line in lines] == [
        ("com_create", "OK"),
        ("com_attach", "OK"),
        ("com_get", "OK"),
        ("com_set", "OK"),
        ("com_call", "OK"),
        ("com_call", "E_HRESULT"),
        ("com_get", "refused"),
        ("com_call", "E_TIMEOUT"),
        ("com_get", "E_BUSY"),
        ("com_release", "OK"),
    ]
    assert all(line["destructive"] is True for line in lines)
    by_tool = {(line["tool"], line["status"]): line for line in lines}
    assert by_tool["com_create", "OK"]["arguments"] == {
        "class_name": fakecom.INPROC,
        "context": "any",
        "timeout_ms": 0,
    }
    assert "detail" not in by_tool["com_create", "OK"]
    assert by_tool["com_set", "OK"]["arguments"] == {
        "handle": handle,
        "args": [5],
        "member": "Value",
        "dispid": None,
        "flags": None,
        "lcid": 0,
        "timeout_ms": 0,
    }
    assert by_tool["com_call", "OK"]["arguments"]["args"] == [1, 2]
    assert by_tool["com_release", "OK"]["arguments"] == {
        "handle": attached["handle"],
        "timeout_ms": 0,
    }
    # The failure of a call is in the line of the call.
    failed = by_tool["com_call", "E_HRESULT"]["detail"]
    assert failed.startswith("HRESULT 0x80020009 (DISP_E_EXCEPTION) at the step")
    assert "The flags of the call were method." in failed
    # A call that goes on after its tool returned has the status of its
    # response and the id that com_result takes.
    pending = by_tool["com_call", "E_TIMEOUT"]
    assert pending["detail"] == f"pending, call {call}"
    assert pending["arguments"]["member"] == "Wait"


# ---- Windows 98 (4.10.1998): a server process that was ended by force ---------

OLE_NOTE = "This guest is Windows 98 (4.10.1998)."
OLE_ADVICE = (
    "restart Windows with sys_reset before the next com_create or com_attach "
    "of a local server."
)
SYSTEMS = pytest.mark.parametrize(
    ("os_version", "noted"),
    [((4, 10, 1998), True), ((4, 10, 2222), False), ((4, 90, 3000), False)],
    ids=["98", "98 SE", "Me"],
)


@SYSTEMS
async def test_windows_98_of_1998_has_a_note_where_a_text_names_proc_kill(
    os_version: tuple[int, int, int], noted: bool
) -> None:
    """docs/TESTING.md, "Windows 98 (4.10.1998): after a server process was
    ended by force"."""

    def check(text: str, where: str) -> None:
        assert (OLE_NOTE in text) == noted, where
        assert text.endswith(OLE_ADVICE) == noted, where

    async with (
        FakeGuest(os_version=os_version) as guest,
        tools_for(guest, request_timeout_ms=SHORT) as tools,
    ):
        # A creation that OLE fails with RPC_S_SERVER_UNAVAILABLE.
        local = guest.com.find_class(fakecom.LOCAL)
        local.unavailable = True
        text = await tools.error("com_create", class_name=fakecom.LOCAL)
        assert (
            "HRESULT 0x800706BA (RPC_S_SERVER_UNAVAILABLE) at the step COM_STEP_CREATE"
            in text
        )
        check(text, "com_create")
        local.unavailable = False
        # A creation that fails for another reason has no such note.
        text = await tools.error(
            "com_create", class_name=fakecom.INPROC, context="local"
        )
        assert "REGDB_E_CLASSNOTREG" in text
        assert OLE_NOTE not in text

        # A call that does not return, and the requests behind it.
        handle, _obj = await create(tools, guest)
        result = await tools.call("com_call", handle=handle, member="Wait")
        assert "proc_kill" in result["hint"]
        check(result["hint"], "pending")
        text = await tools.error("com_get", handle=handle, member="Name")
        assert "The daemon answered E_BUSY." in text
        check(text, "E_BUSY")
        text = await tools.error("com_result", call=result["call"])
        assert "The daemon answered E_BUSY." in text
        check(text, "com_result")


@SYSTEMS
async def test_windows_98_of_1998_has_a_note_after_a_session_that_ended(
    os_version: tuple[int, int, int], noted: bool
) -> None:
    async with (
        FakeGuest(os_version=os_version) as guest,
        tools_for(guest, request_timeout_ms=2000) as tools,
    ):
        handle, _obj = await create(tools, guest)
        waiting = asyncio.create_task(
            tools.result("com_call", handle=handle, member="Wait")
        )
        await wait_until(lambda: len(guest.com.invoked) == 1)
        guest.drop_session()
        result = await waiting
        assert result.is_error
        text = result.content[0].text  # type: ignore[union-attr]
        # The text names proc_kill for a server process without a client.
        assert "proc_kill ends it." in text
        assert (OLE_NOTE in text) == noted
        assert text.endswith(OLE_ADVICE) == noted
        # So does the refusal of a handle of that session.
        text = await tools.error("com_get", handle=handle, member="Name")
        assert "was returned in a session with the daemon that has ended" in text
        assert "proc_kill ends it." in text
        assert (OLE_NOTE in text) == noted
        assert text.endswith(OLE_ADVICE) == noted
        assert text.endswith(NOTHING_SENT) != noted


@SYSTEMS
async def test_windows_98_of_1998_has_a_note_when_com_result_gets_no_response(
    os_version: tuple[int, int, int], noted: bool
) -> None:
    async with (
        FakeGuest(os_version=os_version) as guest,
        tools_for(guest, request_timeout_ms=SHORT) as tools,
    ):
        await create(tools, guest)
        guest.silent = True
        text = await tools.error("com_result")
        assert "proc_kill ends it." in text
        assert (OLE_NOTE in text) == noted
        assert text.endswith(OLE_ADVICE) == noted
