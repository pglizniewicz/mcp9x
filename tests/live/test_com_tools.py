"""Live tests of the COM tools of the bridge (com_create, com_attach,
com_release, com_call, com_get, com_set, com_members, com_result): the
tools, the bridge and the daemon of a guest, without a model of any of
them. test_com.py has the COM commands at the level of the protocol, and
test_scenarios.py the scenarios of a call that does not return.

The tests need the two test servers that the fixture `com_servers`
registers: MCP9X.ModalSrv (MODALSRV.EXE, a local server that ends with
its last object) and MCP9X.TestSrv (TESTSRV.DLL, an in-process server).
The members of their object are described at the top of
src/fixtures/testobj.c. One test uses COMPROBE.EXE as a second client of
the local server, and two use classes of Windows where it has them.

    uv run --project bridge pytest tests/live/test_com_tools.py --guest 10.0.9.98
"""

from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING, Any

import pytest
from conftest import seen_in_this_run
from mcp.types import TextContent
from mcp9x_bridge import proto
from test_com import BASE_IDS, STOCK_CLASSES, TEST_MEMBERS

if TYPE_CHECKING:
    from conftest import ComServers, Guest, GuestRun, Scenario

LOCAL = "MCP9X.ModalSrv"
INPROC = "MCP9X.TestSrv"
SERVER_EXE = "MODALSRV.EXE"
SERVERS = pytest.mark.parametrize(
    "server", [LOCAL, INPROC], ids=["local", "in-process"]
)
# The message box of ShowModal (src/fixtures/testobj.c).
BOX_CLASS = "#32770"
BOX_CAPTION = "MODALSRV"
# The request timeout of the bridge in a test of a call that outlasts its
# deadline: the tool returns `pending` when this time has passed.
SHORT_MS = 2000
# Seconds until a call that returned `pending` has returned.
LATE_S = 30.0
# Added to the request timeout for the creation of an object: the first
# one starts the process of the local server.
CREATE_MS = 15000

TKIND_DISPATCH = 4
_KINDS = {
    proto.COM_METHOD: "method",
    proto.COM_GET: "get",
    proto.COM_PUT: "put",
    proto.COM_PUTREF: "putref",
}
_TYPES = {3: "I4", 8: "BSTR", 9: "DISPATCH", 12: "VARIANT", 24: "VOID"}


# ---- helpers, also for test_scenarios.py -----------------------------------


async def server_pids(guest: Guest) -> list[int]:
    """The process ids of the local test server."""
    return [
        int(process["pid"])
        for process in await guest.processes()
        if str(process["name"]).upper() == SERVER_EXE
    ]


async def no_server(guest: Guest, seconds: float = 15.0) -> bool:
    """Waits until no local test server runs; False when one still does."""

    async def gone() -> bool:
        return not await server_pids(guest)

    return bool(await guest.wait_for(gone, seconds))


async def boxes(guest: Guest) -> list[dict[str, Any]]:
    """The message boxes of ShowModal that are open."""
    found = await guest.call("ui_find_window", class_name=BOX_CLASS, text=BOX_CAPTION)
    return [node for node in found["windows"] if node["text"] == BOX_CAPTION]


async def close_boxes(guest: Guest) -> None:
    """After a failure: no box may stay open, with a call that waits for it."""
    for box in await boxes(guest):
        await guest.mcp_client.call_tool(
            "ui_window_action", {"hwnd": box["hwnd"], "action": "close"}
        )


async def end_servers(guest: Guest) -> None:
    """After a failure: ends a local test server that still runs."""
    for pid in await server_pids(guest):
        await guest.mcp_client.call_tool("proc_kill", {"pid": pid})
    await no_server(guest, 10.0)


async def worker_free(guest: Guest, seconds: float = 20.0) -> None:
    """After a failure: waits while a call of the scenario still runs.

    Until such a call returns, the daemon answers the COM requests of
    the next test with E_BUSY.
    """

    async def free() -> bool:
        health = (await guest.call("sys_health"))["health"]
        return not health["flags"] & proto.HEALTH_COM_BUSY

    await guest.wait_for(free, seconds)


def run_com(
    guest_run: GuestRun, scenario: Scenario, request_timeout_ms: int | None = None
) -> None:
    """Runs a scenario of the COM tools.

    After the scenario no MODALSRV.EXE may run: a server that a test left
    behind would serve the objects of the next test. A scenario that
    passes has released its objects, and the server has ended with the
    last of them. After a failure a box that is still open is closed,
    which lets its call return, a server that still runs is ended, and
    the next test starts when no call of this one runs.
    """

    async def body(guest: Guest) -> None:
        # The steps run in the reverse order, after those of the scenario.
        guest.later(lambda: worker_free(guest))
        guest.later(lambda: end_servers(guest))
        guest.later(lambda: close_boxes(guest))
        await scenario(guest)
        assert await no_server(guest), f"{SERVER_EXE} runs after the scenario"

    if request_timeout_ms is None:
        guest_run(body)
    else:
        guest_run(body, request_timeout_ms=request_timeout_ms)


def handle_of(value: object) -> int:
    """The handle of {type:'object', handle} in a result."""
    assert isinstance(value, dict), value
    assert value.get("type") == "object", value
    handle = value.get("handle")
    assert isinstance(handle, int), value
    assert handle != 0, value
    return handle


async def create(guest: Guest, class_name: str, **arguments: Any) -> int:
    made = await guest.call("com_create", class_name=class_name, **arguments)
    assert "pending" not in made, made
    return int(made["handle"])


async def value_of(
    guest: Guest, tool: str, handle: int, member: str, *args: Any
) -> Any:
    """The value of com_call or com_get of a member that returns in time."""
    result = await guest.call(tool, handle=handle, member=member, args=list(args))
    assert "pending" not in result, result
    assert result["handle"] == handle, result
    return result["value"]


async def late_result(
    guest: Guest, call: int, seconds: float = LATE_S
) -> dict[str, Any]:
    """com_result of a call that returned `pending`.

    Until the call has returned the tool fails with E_BUSY, as its
    description says, and is called again.
    """
    deadline = time.monotonic() + seconds
    while True:
        result = await guest.mcp_client.call_tool("com_result", {"call": call})
        if not result.is_error:
            assert result.structured_content is not None
            return result.structured_content
        (block,) = result.content
        assert isinstance(block, TextContent)
        assert "The daemon answered E_BUSY." in block.text, block.text
        assert time.monotonic() < deadline, f"call {call} runs after {seconds:g} s"
        await asyncio.sleep(0.25)


def as_pid(value: object) -> int:
    """The process id in the VT_I4 of ProcessId.

    A process id of Windows 9x has its highest bit set, and the member
    returns it as a negative number.
    """
    assert isinstance(value, int), value
    return value & 0xFFFFFFFF


# ---- values ---------------------------------------------------------------

# A JSON argument, and what Describe of the test object reads in it
# (src/fixtures/describe.h): the types that the description of com_call
# names for the forms of a value.
DESCRIBED = [
    (5, "I4:5"),
    (-2147483648, "I4:-2147483648"),
    (1.5, "R8:3FF8000000000000"),
    ("hi", "S:hi"),
    ("", "S:"),
    (True, "B:1"),
    (False, "B:0"),
    (None, "N"),
    ({"type": "empty"}, "E"),
    ({"type": "i2", "value": -5}, "I2:-5"),
    ({"type": "i4", "value": 7}, "I4:7"),
    ({"type": "ui1", "value": 200}, "U1:200"),
    ({"type": "r4", "value": 0.5}, "R4:3F000000"),
    ({"type": "r8", "value": 2}, "R8:4000000000000000"),
    ({"type": "r8", "value": "inf"}, "R8:7FF0000000000000"),
    ({"type": "bstr", "value": "12"}, "S:12"),
    ({"type": "bool", "value": True}, "B:1"),
    ({"type": "cy", "value": "0.5"}, "CY:0000000000001388"),
    ({"type": "date", "value": "1899-12-30T06:00:00"}, "D:3FD0000000000000"),
    ({"type": "error", "value": "0x800A000D"}, "X:800A000D"),
    ({"type": "object", "handle": None}, "O0"),
    ([1, "a", True, None], "A1[0:4](I4:1,S:a,B:1,N)"),
    ([], "A1[0:0]()"),
    ([[1], []], "A1[0:2](A1[0:1](I4:1),A1[0:0]())"),
    ({"type": "array", "lower": -3, "items": [1, 2]}, "A1[-3:2](I4:1,I4:2)"),
    (
        {"type": "array", "lower": [5, -1], "rows": [[1, 2, 3], [4, 5, 6]]},
        "A2[5:2][-1:3](I4:1,I4:2,I4:3,I4:4,I4:5,I4:6)",
    ),
    (
        {"type": "array", "lower": [0, 0], "rows": [], "columns": 0, "row_count": 2},
        "A2[0:2][0:0]()",
    ),
    ({"type": "array", "lower": [0, 0], "rows": [[], []]}, "A2[0:2][0:0]()"),
    ({"type": "array", "lower": [1, 1], "rows": [], "columns": 3}, "A2[1:0][1:3]()"),
]

SNOWMAN = "za\u017c\u00f3\u0142\u0107 \u2603 \u65e5\u672c \U0001f600"
NO_ELEMENTS = {
    "type": "array",
    "lower": [0, 0],
    "rows": [],
    "columns": 0,
    "row_count": 2,
}
# A JSON argument of Echo and the JSON of the result; None where the
# result is the argument.
ECHOED: list[tuple[Any, Any]] = [
    (5, None),
    (1.5, None),
    ("text", None),
    # No ANSI code page has all of these characters.
    (SNOWMAN, None),
    (True, None),
    ({"type": "empty"}, None),
    # The short forms of a result.
    ({"type": "null"}, None),
    ({"type": "i2", "value": -5}, -5),
    ({"type": "ui1", "value": 200}, 200),
    ({"type": "r4", "value": 0.5}, 0.5),
    ({"type": "r8", "value": "-inf"}, None),
    ({"type": "r4", "value": "nan"}, None),
    ({"type": "cy", "value": "12.3456"}, None),
    (
        {"type": "date", "value": "1999-12-31T23:59:59"},
        {"type": "date", "value": "1999-12-31T23:59:59", "days": 36525.99998842592},
    ),
    ({"type": "error", "value": "0x800A000D"}, None),
    ({"type": "object", "handle": None}, None),
    ([1, "a", True, None, 2.5], None),
    ([[1, 2], [3]], None),
    ({"type": "array", "lower": 3, "items": [1, 2]}, None),
    ({"type": "array", "lower": [1, 1], "rows": [[1, 2, 3], [4, 5, 6]]}, None),
    # An array of two dimensions without elements keeps both counts.
    (NO_ELEMENTS, None),
    ({"type": "array", "lower": [0, 0], "rows": [[], []]}, NO_ELEMENTS),
    ({"type": "array", "lower": [-1, 5], "rows": [], "columns": 3}, None),
]


@SERVERS
def test_a_json_argument_reaches_the_server_as_the_type_that_the_tool_names(
    guest_run: GuestRun, com_servers: ComServers, server: str
) -> None:
    async def scenario(guest: Guest) -> None:
        handle = await create(guest, server)
        for argument, text in DESCRIBED:
            got = await value_of(guest, "com_call", handle, "Describe", argument)
            assert got == text, f"{argument!r} was read as {got!r}"
        await guest.call("com_release", handle=handle)

    run_com(guest_run, scenario)


@SERVERS
def test_a_value_comes_back_in_the_json_form_of_its_type(
    guest_run: GuestRun, com_servers: ComServers, server: str
) -> None:
    async def scenario(guest: Guest) -> None:
        handle = await create(guest, server)
        for argument, wanted in ECHOED:
            got = await value_of(guest, "com_call", handle, "Echo", argument)
            if wanted is None:
                wanted = argument
            if wanted == {"type": "null"}:
                wanted = None
            assert got == wanted, f"{argument!r} was returned as {got!r}"
            # true is no 1 and 1.0 is no 1 for this comparison.
            assert type(got) is type(wanted), f"{argument!r} was returned as {got!r}"
        # An argument that is left out reaches the member as the VT_ERROR
        # that stands for it.
        missing = await value_of(guest, "com_call", handle, "Echo", {"type": "missing"})
        assert missing == {"type": "error", "value": "0x80020004"}
        # A method without a result gives EMPTY.
        assert await value_of(guest, "com_call", handle, "Sleep", 1) == {
            "type": "empty"
        }
        await guest.call("com_release", handle=handle)

    run_com(guest_run, scenario)


@SERVERS
def test_a_property_is_read_and_set(
    guest_run: GuestRun, com_servers: ComServers, server: str
) -> None:
    async def scenario(guest: Guest) -> None:
        handle = await create(guest, server)
        assert await value_of(guest, "com_get", handle, "Value") == {"type": "empty"}
        assert await value_of(guest, "com_get", handle, "LastPut") == 0
        done = await guest.call(
            "com_set", handle=handle, member="Value", args=[SNOWMAN]
        )
        assert done["ok"] is True, done
        assert "value" not in done, done
        assert await value_of(guest, "com_get", handle, "Value") == SNOWMAN
        # A value is set with PUT.
        assert await value_of(guest, "com_get", handle, "LastPut") == 1
        # By the id that the first call returned, and with the flag named.
        dispid = done["dispid"]
        await guest.call(
            "com_set", handle=handle, dispid=dispid, args=[[1, 2]], flags="put"
        )
        got = await guest.call("com_get", handle=handle, dispid=dispid)
        assert (got["dispid"], got["value"]) == (dispid, [1, 2])
        # Counter is a method that can be read as a property as well.
        assert await value_of(guest, "com_call", handle, "Counter") == 1
        assert await value_of(guest, "com_get", handle, "Counter") == 2
        assert await value_of(guest, "com_get", handle, "counter") == 3
        both = await guest.call(
            "com_call", handle=handle, member="Counter", flags=["method", "get"]
        )
        assert both["value"] == 4
        # A property is not set with a tool that reads, nor read with one
        # that calls a method.
        text = await guest.error("com_call", handle=handle, member="LastPut")
        assert "HRESULT 0x80020003 (DISP_E_MEMBERNOTFOUND)" in text, text
        assert "The flags of the call were method." in text, text
        await guest.call("com_release", handle=handle)

    run_com(guest_run, scenario)


# ---- objects --------------------------------------------------------------


@SERVERS
def test_an_object_in_a_result_is_a_handle_until_its_release(
    guest_run: GuestRun, com_servers: ComServers, server: str
) -> None:
    async def scenario(guest: Guest) -> None:
        parent = await create(guest, server)
        child = handle_of(await value_of(guest, "com_call", parent, "Child"))
        assert child != parent
        assert await value_of(guest, "com_call", child, "Counter") == 1
        # An object is set with PUTREF, and every read of the property
        # gives a handle of its own for the one object.
        done = await guest.call(
            "com_set",
            handle=parent,
            member="Value",
            args=[{"type": "object", "handle": child}],
        )
        assert done["ok"] is True, done
        assert await value_of(guest, "com_get", parent, "LastPut") == 2
        again = handle_of(await value_of(guest, "com_get", parent, "Value"))
        assert again not in (parent, child)
        assert await value_of(guest, "com_call", again, "Counter") == 2
        # What Describe reads for the handle of an argument.
        described = await value_of(
            guest, "com_call", parent, "Describe", {"type": "object", "handle": child}
        )
        assert described == "O"
        # The objects of an array are handles too.
        made = await value_of(guest, "com_call", parent, "MakeObjects", 3)
        assert isinstance(made, list), made
        handles = [handle_of(item) for item in made]
        assert len({parent, child, again, *handles}) == 6
        for handle in handles:
            assert await value_of(guest, "com_call", handle, "Counter") == 1
        # A handle that com_release took is refused by the bridge.
        released = await guest.call("com_release", handle=child)
        assert released == {"handle": child, "released": True}
        text = await guest.error("com_get", handle=child, member="Counter")
        assert f"The handle {child} was given to com_release" in text, text
        text = await guest.error("com_release", handle=child)
        assert "Nothing was sent to the guest." in text, text
        # The object lives on through the other handle.
        assert await value_of(guest, "com_call", again, "Counter") == 3
        # A number that no tool returned is no handle.
        text = await guest.error("com_get", handle=parent + 4096, member="Counter")
        assert "is no handle of the session" in text, text
        if server == LOCAL:
            (pid,) = await server_pids(guest)
            assert as_pid(await value_of(guest, "com_get", parent, "ProcessId")) == pid
        for handle in (*handles, again, parent):
            await guest.call("com_release", handle=handle)

    run_com(guest_run, scenario)


def test_com_attach_returns_the_object_of_a_running_server(
    guest_run: GuestRun, com_servers: ComServers
) -> None:
    async def scenario(guest: Guest) -> None:
        # Under Wine the class of a server that proc_kill has ended cannot
        # be created for a time (tests/live/test_com.py,
        # test_get_active_attaches_to_a_running_server), and the steps
        # after a failure of this test end the server that way.
        guest.need_win9x("a test that can end the server with proc_kill")
        text = await guest.error("com_attach", class_name=LOCAL)
        assert "HRESULT 0x800401E3 (MK_E_UNAVAILABLE) at the step COM_STEP_CREATE" in (
            text
        ), text
        assert "No running program has registered an object of the class." in text
        # MODALSRV.EXE /active makes one object, registers it as the
        # active object of its class and runs until a client calls Quit.
        started = await guest.call(
            "proc_exec",
            command=f"{com_servers.path(SERVER_EXE)} /active",
            directory=com_servers.directory,
        )
        pid = started["pid"]

        async def attached() -> dict[str, Any] | None:
            result = await guest.mcp_client.call_tool(
                "com_attach", {"class_name": LOCAL}
            )
            return None if result.is_error else result.structured_content

        first = await guest.wait_for(attached, 20.0)
        assert first is not None, "no active object after 20 s"
        handle = first["handle"]
        again = (await guest.call("com_attach", class_name=LOCAL))["handle"]
        assert again != handle
        # Both handles are the one object of the server, in its process.
        assert await value_of(guest, "com_call", handle, "Counter") == 1
        assert await value_of(guest, "com_call", again, "Counter") == 2
        assert as_pid(await value_of(guest, "com_get", handle, "ProcessId")) == pid
        await guest.call("com_release", handle=handle)
        # The server holds its object itself and still runs.
        assert await server_pids(guest) == [pid]
        # After Quit the server ends with the last object of a client.
        assert await value_of(guest, "com_call", again, "Quit") == {"type": "empty"}
        await guest.call("com_release", handle=again)

    run_com(guest_run, scenario)


# ---- failures -------------------------------------------------------------


@SERVERS
def test_a_failed_call_names_the_hresult_the_step_and_the_excepinfo(
    guest_run: GuestRun, com_servers: ComServers, server: str
) -> None:
    async def scenario(guest: Guest) -> None:
        handle = await create(guest, server)
        # 0x800A03EC as the VT_I4 that Raise takes.
        text = await guest.error(
            "com_call",
            handle=handle,
            member="Raise",
            args=[0x800A03EC - 0x100000000, "what failed"],
        )
        assert "The daemon answered E_HRESULT 0x80020009." in text, text
        assert (
            "HRESULT 0x80020009 (DISP_E_EXCEPTION) at the step COM_STEP_INVOKE "
            '(Invoke); EXCEPINFO: code 0, scode 0x800A03EC, source "MCP9X.TestObj", '
            'description "what failed", help file "mcp9x.hlp", help context 42.'
        ) in text, text
        assert "The flags of the call were method." in text, text
        # The argument that Invoke names as the wrong one.
        text = await guest.error(
            "com_call", handle=handle, member="Raise", args=["abc", "text"]
        )
        assert (
            "HRESULT 0x80020005 (DISP_E_TYPEMISMATCH) at the step COM_STEP_INVOKE "
            "(Invoke); Invoke reported argument 0 (counted from 0) as the wrong one."
        ) in text, text
        # A name that the object does not have.
        text = await guest.error("com_call", handle=handle, member="NoSuchMember")
        assert (
            "HRESULT 0x80020006 (DISP_E_UNKNOWNNAME) at the step COM_STEP_NAME "
            "(GetIDsOfNames)."
        ) in text, text
        # A function of IUnknown is not called, and the handle stays.
        text = await guest.error("com_call", handle=handle, member="Release")
        assert "The daemon answered E_BAD_ARGS." in text, text
        assert "com_release is the tool that releases an object" in text, text
        # None of the failed calls was a call of Counter.
        assert await value_of(guest, "com_call", handle, "Counter") == 1
        await guest.call("com_release", handle=handle)
        # A class that is not registered.
        text = await guest.error("com_create", class_name="MCP9X.NoSuchClass")
        assert "at the step COM_STEP_CLASS (CLSIDFromProgID, CLSIDFromString)" in text
        # The in-process server is no local server.
        if server == INPROC:
            text = await guest.error("com_create", class_name=INPROC, context="local")
            assert (
                "at the step COM_STEP_CREATE (CoCreateInstance, GetActiveObject)"
            ) in text, text

    run_com(guest_run, scenario)


# ---- com_members ------------------------------------------------------------


def listed(members: tuple[Any, ...]) -> list[dict[str, Any]]:
    """What com_members returns for the members of a COM_MEMBERS response."""
    return [
        {
            "id": member.id,
            "name": member.names[0],
            "kinds": [name for bit, name in _KINDS.items() if member.kinds & bit],
            "vt": member.vt,
            "type": _TYPES[member.vt],
            "nparams": member.nparams,
            "params": list(member.names[1:]),
            "optional": member.nopt,
        }
        for member in members
    ]


@SERVERS
def test_com_members_lists_the_members_of_the_test_object(
    guest_run: GuestRun, com_servers: ComServers, server: str
) -> None:
    async def scenario(guest: Guest) -> None:
        handle = await create(guest, server)
        wanted = listed(TEST_MEMBERS)
        found = await guest.call("com_members", handle=handle)
        assert found == {
            "handle": handle,
            "type_name": "ITestObj",
            "type_kind": TKIND_DISPATCH,
            "truncated": False,
            "count": len(wanted),
            "members": wanted,
        }
        # `name` keeps the members whose name contains the text; `count`
        # is the number that the daemon sent.
        made = await guest.call("com_members", handle=handle, name="MAKE")
        assert [member["name"] for member in made["members"]] == [
            "MakeArray",
            "MakeObjects",
            "MakeTyped",
            "MakeNested",
            "MakeGrid",
            "MakeMixed",
        ]
        assert (made["count"], made["truncated"]) == (len(wanted), False)
        cut = await guest.call("com_members", handle=handle, max_items=5)
        assert (cut["count"], cut["truncated"]) == (5, True)
        assert cut["members"] == wanted[:5]
        # A member is called as its entry says: the property Value has
        # the kinds get, put and putref under one id.
        value = [member for member in wanted if member["name"] == "Value"]
        assert [member["kinds"] for member in value] == [["get"], ["put"], ["putref"]]
        got = await guest.call("com_get", handle=handle, dispid=value[0]["id"])
        assert got["value"] == {"type": "empty"}
        # The list was read from the type information: no member was called.
        assert await value_of(guest, "com_call", handle, "Counter") == 1
        await guest.call("com_release", handle=handle)

    run_com(guest_run, scenario)


async def create_stock(guest: Guest, progid: str) -> int:
    """An object of a class of Windows; skips where the class is not registered."""
    result = await guest.mcp_client.call_tool("com_create", {"class_name": progid})
    if result.is_error:
        (block,) = result.content
        assert isinstance(block, TextContent)
        if "at the step COM_STEP_CLASS" in block.text:
            pytest.skip(f"{progid} is not registered")
        pytest.fail(block.text)
    assert result.structured_content is not None
    return int(result.structured_content["handle"])


@pytest.mark.parametrize("progid", STOCK_CLASSES)
def test_com_members_names_the_types_of_a_stock_class(
    guest_run: GuestRun, com_servers: ComServers, progid: str
) -> None:
    """The types and the numbers of parameters that the type library of a
    class of Windows has, where the test object has five types and at
    most four parameters.
    """

    async def scenario(guest: Guest) -> None:
        handle = await create_stock(guest, progid)
        found = await guest.call("com_members", handle=handle)
        assert found["type_kind"] == TKIND_DISPATCH
        assert found["truncated"] is False
        assert found["count"] == len(found["members"]) > 0
        types = sorted({(member["vt"], member["type"]) for member in found["members"]})
        most = max(member["nparams"] for member in found["members"])
        seen_in_this_run(
            f"{found['type_name']}, {found['count']} members, types of the "
            f"members {types}, at most {most} parameters in one member"
        )
        for member in found["members"]:
            assert member["name"], member
            # The bridge has a name for the type, and every kind is one
            # of the four that the tools send.
            assert not member["type"].startswith("vt "), member
            assert member["kinds"], member
            assert set(member["kinds"]) <= set(_KINDS.values()), member
            assert len(member["params"]) <= member["nparams"], member
            assert ("optional" in member) != ("vararg" in member), member
            assert member["id"] not in BASE_IDS, member
        await guest.call("com_release", handle=handle)

    run_com(guest_run, scenario)


def test_a_dictionary_of_windows_through_the_tools(
    guest_run: GuestRun, com_servers: ComServers
) -> None:
    """Scripting.Dictionary, where Windows has it: a server that the
    project did not write, used as com_members lists it. Item is a
    property with an argument, which com_get reads with GET and METHOD
    and com_set writes with the argument before the value.
    """

    async def scenario(guest: Guest) -> None:
        handle = await create_stock(guest, "Scripting.Dictionary")
        found = await guest.call("com_members", handle=handle, name="item")
        item = {
            tuple(member["kinds"]): member
            for member in found["members"]
            if member["name"] == "Item"
        }
        seen_in_this_run(f"kinds of the member Item: {sorted(item)}")
        assert ("get",) in item, found
        assert item["get",]["nparams"] == 1
        added = await guest.call(
            "com_call", handle=handle, member="Add", args=["first", 5]
        )
        assert added["value"] == {"type": "empty"}
        assert await value_of(guest, "com_get", handle, "Count") == 1
        assert await value_of(guest, "com_get", handle, "Item", "first") == 5
        done = await guest.call(
            "com_set", handle=handle, member="Item", args=["first", SNOWMAN]
        )
        assert done["ok"] is True, done
        assert await value_of(guest, "com_get", handle, "Item", "first") == SNOWMAN
        await guest.call("com_set", handle=handle, member="Item", args=["second", 2.5])
        assert await value_of(guest, "com_call", handle, "Exists", "second") is True
        assert await value_of(guest, "com_call", handle, "Exists", "third") is False
        # Arrays that a server of Windows made.
        assert await value_of(guest, "com_call", handle, "Keys") == ["first", "second"]
        assert await value_of(guest, "com_call", handle, "Items") == [SNOWMAN, 2.5]
        await guest.call("com_release", handle=handle)

    run_com(guest_run, scenario)


# ---- a call that outlasts its deadline --------------------------------------


@SERVERS
def test_a_call_that_outlasts_its_deadline_returns_pending_and_its_result_later(
    guest_run: GuestRun, com_servers: ComServers, server: str
) -> None:
    async def scenario(guest: Guest) -> None:
        handle = await create(guest, server, timeout_ms=CREATE_MS)
        assert await value_of(guest, "com_call", handle, "Counter") == 1
        # Child(ms) sleeps for ms milliseconds and returns a new object.
        tick = (await guest.client.health())["tick"]
        began = time.monotonic()
        answer = await guest.call(
            "com_call", handle=handle, member="Child", args=[3 * SHORT_MS]
        )
        took = time.monotonic() - began
        health = await guest.client.health()
        assert answer["pending"] is True, answer
        # The daemon counts the deadline with the tick count of the
        # guest, and the bridge waits by the clock of the host.
        seen_in_this_run(
            f"com_call returned pending after {took:.2f} s of the host, "
            f"{(int(str(health['tick'])) - int(str(tick))) & 0xFFFFFFFF} ms of the guest"
        )
        assert set(answer) == {
            "handle",
            "flags",
            "member",
            "pending",
            "call",
            "hint",
        }, answer
        call = answer["call"]
        assert f"com_result (call {call})" in answer["hint"]
        # The call goes on, and until it returns every com_* tool fails
        # with E_BUSY and runs nothing.
        health = await guest.call("sys_health")
        assert health["state"] == "ok", health
        assert health["health"]["flags"] & proto.HEALTH_COM_BUSY, health
        assert "whose tool returned `pending`" in health["detail"], health
        text = await guest.error("com_call", handle=handle, member="Counter")
        assert "The daemon answered E_BUSY." in text, text
        assert "The request was not started and nothing was run." in text, text
        text = await guest.error("com_result", call=call)
        assert "The daemon answered E_BUSY." in text, text
        late = await late_result(guest, call)
        assert late["state"] == "this", late
        assert (late["call"], late["command"], late["tool"]) == (
            call,
            "COM_INVOKE",
            "com_call",
        ), late
        assert (late["status"], late["ok"]) == ("OK", True), late
        child = handle_of(late["value"])
        # The object of the late result is a handle from this com_result
        # on, and the refused call was not run.
        assert await value_of(guest, "com_call", child, "Counter") == 1
        assert await value_of(guest, "com_call", handle, "Counter") == 2
        # com_result does not remove the result: the same result again,
        # without a number too, and the handle is the same one.
        assert await guest.call("com_result", call=call) == late
        assert await guest.call("com_result") == late
        other = await guest.call("com_result", call=call + 1000)
        assert (other["state"], other["call"]) == ("other", call), other
        await guest.call("com_release", handle=child)
        await guest.call("com_release", handle=handle)

    run_com(guest_run, scenario, SHORT_MS)


def test_com_members_of_a_busy_server_returns_pending_and_the_list_later(
    guest_run: GuestRun, com_servers: ComServers
) -> None:
    """COMPROBE.EXE sleepcall 6000 creates an object of the running local
    server and calls its Sleep(6000). The server takes no other call
    meanwhile, so the calls that com_members makes for the type
    information wait.
    """

    async def scenario(guest: Guest) -> None:
        handle = await create(guest, LOCAL, timeout_ms=CREATE_MS)
        direct = await guest.call("com_members", handle=handle)
        report = com_servers.path("PROBE.TXT")
        started = await guest.call(
            "proc_exec",
            command=f"{com_servers.path('COMPROBE.EXE')} {report} sleepcall 6000",
            directory=com_servers.directory,
        )
        pid = started["pid"]
        guest.later(lambda: guest.mcp_client.call_tool("fs_delete", {"path": report}))
        guest.later(lambda: guest.end_process(pid))
        # Until the probe is inside its call, the list comes at once.
        end = time.monotonic() + 15.0
        while True:
            assert time.monotonic() < end, "no com_members waited for the server"
            result = await guest.mcp_client.call_tool(
                "com_members", {"handle": handle, "name": "Counter"}
            )
            if result.is_error:
                # The com worker had not taken the request within its
                # deadline: such a request was not run, and is sent again.
                (block,) = result.content
                assert isinstance(block, TextContent)
                assert "The daemon answered E_BUSY." in block.text, block.text
                continue
            answer = result.structured_content
            assert answer is not None
            if "pending" in answer:
                break
            assert [member["name"] for member in answer["members"]] == ["Counter"]
            await asyncio.sleep(0.1)
        assert set(answer) == {"handle", "pending", "call", "hint"}, answer
        late = await late_result(guest, answer["call"])
        assert (late["state"], late["command"], late["tool"]) == (
            "this",
            "COM_MEMBERS",
            "com_members",
        ), late
        assert (late["status"], late["ok"]) == ("OK", True), late
        # The late result is the whole list, without the `name` of the call.
        for key in ("type_name", "type_kind", "truncated", "count", "members"):
            assert late[key] == direct[key], key

        # The files of the fixture are removed after the run: the probe
        # must have ended by then.
        async def ended() -> bool:
            return not await guest.alive(pid)

        assert await guest.wait_for(ended, 20.0), "COMPROBE.EXE still runs"
        await guest.call("com_release", handle=handle)

    run_com(guest_run, scenario, SHORT_MS)
