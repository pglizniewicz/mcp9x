"""The window tools, through an MCP client in process and the fake daemon.

The fake daemon decodes the control structures with its own code
(fakewin.py). A message that reads or writes outside its buffer, or that
names an unknown tree view item, is recorded in `guest.win.faults`.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from fakeguest import FakeGuest
from fakewin import HKCU, REG_DWORD, REG_SZ, ListView, TreeView, Window
from mcp9x_bridge import proto, uimsg
from mcp9x_bridge.client import GuestClient
from support import Tools, sent, tool_commands, tools_for

POLISH = "Zażółć gęślą\r\njaźń"
TEST_KEY = "Software\\MCP9X-Test"
KEY_PATH = "My Computer > HKEY_CURRENT_USER > Software > MCP9X-Test"


ToolTest = Callable[[Tools, FakeGuest], Awaitable[None]]


def with_tools(test: ToolTest) -> Callable[[FakeGuest], Awaitable[None]]:
    """Runs a test with the tools of a bridge in front of the fake daemon.

    After the test no message may have reached memory outside its buffer.
    """

    async def wrapper(guest: FakeGuest) -> None:
        async with tools_for(guest) as tools:
            await test(tools, guest)
        assert guest.win.faults == []

    wrapper.__name__ = test.__name__
    wrapper.__doc__ = test.__doc__
    return wrapper


def top(guest: FakeGuest, cls: str) -> Window:
    return next(window for window in guest.win.desk.top if window.cls == cls)


async def notepad(tools: Tools, guest: FakeGuest) -> tuple[int, int]:
    """Starts the Notepad of the fake; returns its window and its edit control."""
    await tools.call("proc_exec", command="notepad.exe")
    window = top(guest, "Notepad")
    return window.hwnd, window.children[0].hwnd


async def regedit(tools: Tools, guest: FakeGuest) -> tuple[int, int, int]:
    """Starts the Registry Editor of the fake; returns window, tree and list."""
    key = guest.win.registry.create(HKCU, TEST_KEY)[0]
    key.set("Text", REG_SZ, b"hello\x00")
    key.set("Number", REG_DWORD, b"\x07\x00\x00\x00")
    guest.win.registry.create(HKCU, TEST_KEY + "\\Inner")
    await tools.call("proc_exec", command="regedit.exe")
    window = top(guest, "RegEdit_RegEdit")
    return window.hwnd, window.children[0].hwnd, window.children[1].hwnd


# -- window tree, text ---------------------------------------------------


@with_tools
async def test_window_tree_of_the_top_level(tools: Tools, guest: FakeGuest) -> None:
    shown = await tools.call("ui_get_window_tree")
    everything = await tools.call("ui_get_window_tree", visible_only=False)
    deep = await tools.call("ui_get_window_tree", max_depth=1, details=True)
    cut = await tools.call("ui_get_window_tree", max_nodes=2, max_text=4)
    tray = top(guest, "Shell_TrayWnd")
    classes = [window["class"] for window in shown["windows"]]
    assert classes == ["CabinetWClass", "Shell_TrayWnd", "Progman"]
    assert shown["truncated"] is False
    assert shown["windows"][1] == {
        "hwnd": tray.hwnd,
        "parent": 0,
        "depth": 0,
        "class": "Shell_TrayWnd",
        "text": "",
        "id": 0,
        "pid": tray.pid,
        "rect": [0, 452, 640, 480],
        "visible": True,
        "enabled": True,
        "more_children": True,
    }
    hidden = [w for w in everything["windows"] if w["class"] == "DDEMLMom"]
    assert hidden[0]["visible"] is False
    start = next(w for w in deep["windows"] if w["class"] == "Button")
    assert (start["text"], start["id"], start["parent"], start["depth"]) == (
        "Start",
        0x130,
        tray.hwnd,
        1,
    )
    assert start["style"] & 0x40000000
    assert (cut["count"], cut["truncated"]) == (2, True)
    assert cut["windows"][0]["text"] == "My C"
    assert cut["windows"][0]["text_cut"] is True


@with_tools
async def test_find_window_on_the_first_level_and_below(
    tools: Tools, guest: FakeGuest
) -> None:
    hwnd, edit = await notepad(tools, guest)
    by_class = await tools.call("ui_find_window", class_name="notepad")
    by_text = await tools.call("ui_find_window", text="UNTITLED")
    both = await tools.call("ui_find_window", class_name="Progman", text="untitled")
    child = await tools.call("ui_find_window", class_name="edit", root=hwnd)
    anywhere = await tools.call("ui_find_window", class_name="Edit", max_depth=2)
    start = await tools.call("ui_find_window", text="star", max_depth=1)
    nothing = await tools.error("ui_find_window")
    closed = await tools.error("ui_find_window", class_name="Edit", root=0x7777)
    assert [window["hwnd"] for window in by_class["windows"]] == [hwnd]
    assert by_text["windows"][0]["text"] == "Untitled - Notepad"
    assert both == {"count": 0, "windows": []}
    assert [window["hwnd"] for window in child["windows"]] == [edit]
    assert child["windows"][0]["id"] == 15
    assert [window["hwnd"] for window in anywhere["windows"]] == [edit]
    assert anywhere["windows"][0]["parent"] == hwnd
    assert [window["class"] for window in start["windows"]] == ["Button"]
    assert "Give class_name, text or both" in nothing
    assert "E_BAD_ARGS" in closed
    assert "hwnd is not a window" in closed


@with_tools
async def test_get_text_and_set_text(tools: Tools, guest: FakeGuest) -> None:
    hwnd, edit = await notepad(tools, guest)
    done = await tools.call("ui_set_text", hwnd=edit, text=POLISH)
    assert guest.win.desk.windows[edit].text == POLISH
    whole = await tools.call("ui_get_text", hwnd=edit, split_lines=True)
    part = await tools.call("ui_get_text", hwnd=edit, max_bytes=6)
    title = await tools.call("ui_get_text", hwnd=hwnd)
    foreign = await tools.error("ui_set_text", hwnd=edit, text="中")
    zero = await tools.error("ui_set_text", hwnd=edit, text="a\x00b")
    long = await tools.error("ui_set_text", hwnd=edit, text="x" * 70000)
    closed = await tools.error("ui_get_text", hwnd=0x7777)
    assert done == {"hwnd": edit, "bytes": 18, "result": 1}
    assert whole == {
        "hwnd": edit,
        "length": 18,
        "truncated": False,
        "text": POLISH,
        "lines": ["Zażółć gęślą", "jaźń"],
    }
    assert (part["text"], part["length"], part["truncated"]) == (
        "Zażółć",
        18,
        True,
    )
    assert title["text"] == "Untitled - Notepad"
    assert "code page 1250" in foreign
    assert "zero byte" in zero
    assert "does not fit one request" in long
    assert "hwnd is not a window" in closed
    assert sent(guest, proto.UI_SET_TEXT) == 1


@with_tools
async def test_hung_window(tools: Tools, guest: FakeGuest) -> None:
    hwnd, edit = await notepad(tools, guest)
    guest.win.desk.windows[hwnd].hung = True
    guest.win.desk.windows[edit].hung = True
    tree = await tools.call("ui_get_window_tree", max_depth=1)
    text = await tools.error("ui_get_text", hwnd=edit)
    click = await tools.error("ui_send_message", hwnd=edit, msg="0x000E")
    nodes = {window["hwnd"]: window for window in tree["windows"]}
    assert nodes[hwnd]["hung"] is True
    assert nodes[edit]["hung"] is True
    assert nodes[hwnd]["text"] == ""
    assert "E_TIMEOUT" in text
    assert "did not answer in time" in text
    assert "window message 0x000E" in click
    assert "E_TIMEOUT" in click


@with_tools
async def test_ui_stall_gives_a_clear_error(tools: Tools, guest: FakeGuest) -> None:
    guest.set_ui_stalled(True)
    text = await tools.error("ui_get_window_tree")
    assert "E_UI_STALLED" in text
    assert "Win16Mutex" in text


# -- menus ----------------------------------------------------------------


@with_tools
async def test_get_menu(tools: Tools, guest: FakeGuest) -> None:
    hwnd, edit = await notepad(tools, guest)
    menu = await tools.call("ui_get_menu", hwnd=hwnd)
    flat = await tools.call("ui_get_menu", hwnd=hwnd, max_depth=0)
    system = await tools.call("ui_get_menu", hwnd=hwnd, system_menu=True)
    explorer = await tools.call("ui_get_menu", hwnd=top(guest, "CabinetWClass").hwnd)
    child = await tools.error("ui_get_menu", hwnd=edit)
    items = {item.get("path"): item for item in menu["items"]}
    assert menu["count"] == len(menu["items"]) == 29
    assert items["File"] == {
        "depth": 0,
        "position": 0,
        "kind": "submenu",
        "path": "File",
        "text": "&File",
    }
    assert items["File > Save As..."] == {
        "depth": 1,
        "position": 3,
        "kind": "command",
        "path": "File > Save As...",
        "text": "Save &As...",
        "id": 2,
    }
    assert items["Edit > Undo"]["state"] == ["grayed"]
    assert items["Edit > Undo"]["accelerator"] == "Ctrl+Z"
    assert menu["items"][5] == {"depth": 1, "position": 4, "kind": "separator"}
    assert [item["path"] for item in flat["items"]] == [
        "File",
        "Edit",
        "Search",
        "Help",
    ]
    assert system["items"][-1]["path"] == "Close"
    assert system["items"][-1]["state"] == ["default"]
    assert (explorer["count"], explorer["items"]) == (0, [])
    assert "toolbar" in explorer["note"]
    assert "has no such menu" in child


@with_tools
async def test_invoke_menu_by_path_and_by_id(tools: Tools, guest: FakeGuest) -> None:
    hwnd, edit = await notepad(tools, guest)
    desk = guest.win.desk
    stamped = await tools.call("ui_invoke_menu", hwnd=hwnd, path="Edit > Time/Date")
    assert desk.windows[edit].text == "20:01 11/05/98"
    loose = await tools.call("ui_invoke_menu", hwnd=hwnd, path="file > save as")
    listed = await tools.call("ui_invoke_menu", hwnd=hwnd, path=["Edit", "Word Wrap"])
    by_id = await tools.call("ui_invoke_menu", hwnd=hwnd, id=7)
    assert stamped == {
        "hwnd": hwnd,
        "path": "Edit > Time/Date",
        "id": 12,
        "posted": True,
        "state": [],
    }
    assert (loose["path"], loose["id"]) == ("File > Save As...", 2)
    assert (listed["id"], by_id["posted"]) == (27, True)
    # A menu command: the notification code 0 and no control.
    assert desk.commands == [(hwnd, 12, 0), (hwnd, 2, 0), (hwnd, 27, 0), (hwnd, 7, 0)]
    menu = await tools.call("ui_get_menu", hwnd=hwnd)
    wrap = next(item for item in menu["items"] if item.get("id") == 27)
    assert wrap["state"] == ["checked"]


@with_tools
async def test_invoke_menu_refusals(tools: Tools, guest: FakeGuest) -> None:
    hwnd, _edit = await notepad(tools, guest)
    desk = guest.win.desk
    grayed = await tools.call("ui_invoke_menu", hwnd=hwnd, path="Edit > Cut")
    forced = await tools.call(
        "ui_invoke_menu", hwnd=hwnd, path="Edit > Cut", force=True
    )
    missing = await tools.error("ui_invoke_menu", hwnd=hwnd, path="File > Send")
    top_level = await tools.error("ui_invoke_menu", hwnd=hwnd, path="Tools > Options")
    submenu = await tools.error("ui_invoke_menu", hwnd=hwnd, path="File")
    neither = await tools.error("ui_invoke_menu", hwnd=hwnd)
    both = await tools.error("ui_invoke_menu", hwnd=hwnd, path="File > New", id=9)
    bad_id = await tools.error("ui_invoke_menu", hwnd=hwnd, id=4242)
    empty = await tools.error(
        "ui_invoke_menu", hwnd=top(guest, "CabinetWClass").hwnd, path="File > New"
    )
    assert (grayed["posted"], grayed["state"]) == (False, ["grayed"])
    assert "force true sends it anyway" in grayed["note"]
    assert forced["posted"] is True
    assert desk.commands == [(hwnd, 768, 0)]
    assert "has no item 'Send' under File" in missing
    assert "Items there: New, Open..., Save, Save As..." in missing
    assert "can depend on the keyboard focus" in missing
    assert "no item 'Tools' under the menu bar" in top_level
    assert "Items there: File, Edit, Search, Help" in top_level
    assert "'File' is a submenu, not a command" in submenu
    assert "Give either path or id" in neither
    assert "Give either path or id" in both
    assert "no command with this id" in bad_id
    assert "has no items" in empty
    assert "toolbar" in empty
    # A path that was not found sends no UI_INVOKE_MENU.
    assert sent(guest, proto.UI_INVOKE_MENU) == 3


# -- actions, click, raw messages ----------------------------------------


@with_tools
async def test_window_actions(tools: Tools, guest: FakeGuest) -> None:
    hwnd, edit = await notepad(tools, guest)
    desk = guest.win.desk
    pid = desk.windows[hwnd].pid
    await tools.call("ui_window_action", hwnd=hwnd, action="minimize")
    listed = await tools.call("ui_find_window", class_name="Notepad")
    assert listed["windows"][0]["minimized"] is True
    await tools.call("ui_window_action", hwnd=hwnd, action="foreground")
    assert (desk.foreground, desk.windows[hwnd].minimized) == (hwnd, False)
    await tools.call("ui_window_action", hwnd=hwnd, action="maximize")
    assert desk.windows[hwnd].maximized is True
    await tools.call("ui_window_action", hwnd=hwnd, action="restore")
    assert desk.windows[hwnd].maximized is False
    focused = await tools.call("ui_window_action", hwnd=edit, action="focus")
    assert desk.focus == edit
    desk.windows[edit].enabled = False
    refused = await tools.error("ui_window_action", hwnd=edit, action="focus")
    unknown = await tools.error("ui_window_action", hwnd=hwnd, action="hide")
    closed = await tools.call("ui_window_action", hwnd=hwnd, action="close")
    assert hwnd not in desk.windows
    assert pid not in guest.win.processes
    again = await tools.error("ui_window_action", hwnd=hwnd, action="close")
    assert focused == {"hwnd": edit, "action": "focus", "ok": True}
    assert "did not take the focus" in refused
    assert (
        "action must be one of foreground, restore, minimize, maximize, close, focus"
        in (unknown)
    )
    assert closed["ok"] is True
    assert "E_BAD_ARGS" in again


@with_tools
async def test_click_closes_a_dialog(tools: Tools, guest: FakeGuest) -> None:
    hwnd, _edit = await notepad(tools, guest)
    await tools.call("ui_invoke_menu", hwnd=hwnd, path="Help > About Notepad")
    found = await tools.call("ui_find_window", class_name="#32770", text="About")
    dialog = found["windows"][0]["hwnd"]
    button = await tools.call("ui_find_window", class_name="Button", root=dialog)
    ok = button["windows"][0]
    clicked = await tools.call("ui_click", hwnd=ok["hwnd"])
    gone = await tools.call("ui_find_window", class_name="#32770")
    late = await tools.error("ui_click", hwnd=ok["hwnd"])
    assert (ok["text"], ok["id"]) == ("OK", 1)
    assert clicked == {"hwnd": ok["hwnd"], "posted": True}
    assert gone["count"] == 0
    assert "window message 0x00F5" in late
    assert "failed with E_BAD_ARGS" in late
    assert "it may be closed" in late


@with_tools
async def test_send_message(tools: Tools, guest: FakeGuest) -> None:
    hwnd, edit = await notepad(tools, guest)
    guest.win.desk.windows[edit].text = "abc"
    length = await tools.call("ui_send_message", hwnd=edit, msg="0x000E")
    text = await tools.call(
        "ui_send_message",
        hwnd=edit,
        msg=0x000D,
        wparam=64,
        buffer_size=64,
        out_length=8,
    )
    posted = await tools.call(
        "ui_send_message", hwnd=hwnd, msg="0x0111", wparam=12, mode="post"
    )
    unverified = await tools.call(
        "ui_send_message", hwnd=edit, msg=0x00B2, buffer_size=16, out_length=16
    )
    odd = await tools.call(
        "ui_send_message", hwnd=edit, msg=0x00C5, buffer_size=4, out_length=4
    )
    assert length == {"hwnd": edit, "msg": 0x0E, "result": 3}
    assert text == {
        "hwnd": edit,
        "msg": 0x0D,
        "result": 3,
        "out_hex": "6162630000000000",
    }
    assert (posted["posted"], posted["result"]) == (True, 1)
    assert guest.win.desk.commands == [(hwnd, 12, 0)]
    assert "note" not in unverified
    assert "was not checked with a private buffer" in odd["note"]


@with_tools
async def test_send_message_refusals_send_nothing(
    tools: Tools, guest: FakeGuest
) -> None:
    _hwnd, edit = await notepad(tools, guest)
    before = sent(guest, proto.UI_MESSAGES)
    private = await tools.error(
        "ui_send_message", hwnd=edit, msg=0x1004, buffer_size=36, out_length=36
    )
    line = await tools.error(
        "ui_send_message", hwnd=edit, msg=0x00C4, buffer_size=64, out_length=64
    )
    mode = await tools.error("ui_send_message", hwnd=edit, msg=1, mode="call")
    stray = await tools.error("ui_send_message", hwnd=edit, msg=1, out_length=4)
    name = await tools.error("ui_send_message", hwnd=edit, msg="WM_CLOSE")
    pair = await tools.error(
        "ui_send_message", hwnd=edit, msg=13, buffer_size=8, pointers=[[0]]
    )
    outside = await tools.error(
        "ui_send_message", hwnd=edit, msg=13, buffer_size=8, pointers=[[6, 0]]
    )
    assert "only messages below WM_USER" in private
    assert "EM_GETLINE" in line
    assert "ui_get_text" in line
    assert "mode must be send or post" in mode
    assert "buffer_size is 0" in stray
    assert "msg is not a number" in name
    assert "pair [at, to]" in pair
    assert "outside the buffer" in outside
    assert sent(guest, proto.UI_MESSAGES) == before


async def test_the_fake_refuses_what_the_daemon_refuses(guest: FakeGuest) -> None:
    """The refusals of the daemon, asked through the client without the tools."""
    client = GuestClient("127.0.0.1", guest.port, guest.secret)
    try:
        hwnd = guest.win.desk.top[0].hwnd

        async def stop_status(entry: bytes) -> int:
            answer = await client.request(
                proto.UI_MESSAGES, uimsg.pack_messages([entry], 500)
            )
            return uimsg.parse_messages(answer)[1]

        private = uimsg.msg_buffer(hwnd, 0x1004, 0, 16)
        line = uimsg.msg_buffer(hwnd, 0x00C4, 0, 16)
        shared = uimsg.msg_buffer(hwnd, 0x1004, 0, 16, shared=True)
        assert await stop_status(private) == proto.E_BAD_ARGS
        assert await stop_status(line) == proto.E_UNSUPPORTED
        assert await stop_status(shared) == proto.OK
        guest.caps &= ~proto.CAP_WIN9X
        assert await stop_status(shared) == proto.E_UNSUPPORTED
        assert await stop_status(line) == proto.OK
    finally:
        await client.close()


async def test_window_changes_need_the_write_class(guest: FakeGuest) -> None:
    hwnd = guest.win.desk.top[0].hwnd
    async with tools_for(guest, write_classes=0) as tools:
        calls: list[tuple[str, dict[str, Any]]] = [
            ("ui_set_text", {"text": "x"}),
            ("ui_invoke_menu", {"id": 1}),
            ("ui_window_action", {"action": "close"}),
            ("ui_click", {}),
            ("ui_send_message", {"msg": 16}),
            ("ui_listview_select", {"index": 0}),
            ("ui_treeview_expand", {"path": "A"}),
            ("ui_treeview_select", {"path": "A"}),
        ]
        for name, arguments in calls:
            text = await tools.error(name, hwnd=hwnd, **arguments)
            assert "write class general is off in the configuration" in text, name
        assert guest.connections == 0
        tree = await tools.call("ui_get_window_tree")
    assert tree["count"] == 3
    assert tool_commands(guest) == [proto.UI_WINDOW_TREE]


# -- list view and tree view ---------------------------------------------


@with_tools
async def test_treeview_get_lists_what_the_control_holds(
    tools: Tools, guest: FakeGuest
) -> None:
    _hwnd, tree, _values = await regedit(tools, guest)
    roots = await tools.call("ui_treeview_get", hwnd=tree)
    only_root = await tools.call("ui_treeview_get", hwnd=tree, max_depth=0)
    below = await tools.call("ui_treeview_get", hwnd=tree, path="my computer")
    cut = await tools.call("ui_treeview_get", hwnd=tree, max_items=3)
    unfilled = await tools.error(
        "ui_treeview_get", hwnd=tree, path="My Computer > HKEY_CURRENT_USER > Software"
    )
    missing = await tools.error(
        "ui_treeview_get", hwnd=tree, path="My Computer > HKEY_X"
    )
    assert roots["count"] == 7
    assert roots["items"][0] == {
        "path": "My Computer",
        "depth": 0,
        "text": "My Computer",
        "selected": False,
        "expanded": True,
        "has_children": True,
    }
    assert [item["text"] for item in roots["items"][1:]] == [
        "HKEY_CLASSES_ROOT",
        "HKEY_CURRENT_USER",
        "HKEY_LOCAL_MACHINE",
        "HKEY_USERS",
        "HKEY_CURRENT_CONFIG",
        "HKEY_DYN_DATA",
    ]
    assert roots["items"][2]["path"] == "My Computer > HKEY_CURRENT_USER"
    assert (roots["items"][2]["depth"], roots["items"][2]["has_children"]) == (1, True)
    assert roots["items"][2]["expanded"] is False
    assert [item["path"] for item in only_root["items"]] == ["My Computer"]
    assert below["start"] == "My Computer"
    assert [item["depth"] for item in below["items"]] == [0] * 6
    assert below["items"][0]["path"] == "My Computer > HKEY_CLASSES_ROOT"
    assert (len(cut["items"]), cut["truncated"]) == (3, True)
    assert "has no children in the control" in unfilled
    assert "call ui_treeview_expand first" in unfilled
    assert "no item 'HKEY_X' under My Computer" in missing
    assert "Items there: HKEY_CLASSES_ROOT, HKEY_CURRENT_USER" in missing
    # Reading expands nothing.
    control = guest.win.desk.windows[tree]
    assert isinstance(control, TreeView)
    assert len(control.items) == 7


@with_tools
async def test_treeview_expand_fills_the_tree_on_the_way(
    tools: Tools, guest: FakeGuest
) -> None:
    _hwnd, tree, _values = await regedit(tools, guest)
    opened = await tools.call(
        "ui_treeview_expand",
        hwnd=tree,
        path="My Computer > hkey_current_user > software",
    )
    again = await tools.call(
        "ui_treeview_expand", hwnd=tree, path=["My Computer", "HKEY_CURRENT_USER"]
    )
    leaf = await tools.call("ui_treeview_expand", hwnd=tree, path=KEY_PATH + " > Inner")
    shut = await tools.call(
        "ui_treeview_expand",
        hwnd=tree,
        path="My Computer > HKEY_CURRENT_USER",
        collapse=True,
    )
    listing = await tools.call("ui_treeview_get", hwnd=tree, max_depth=3)
    assert opened == {
        "hwnd": tree,
        "path": "My Computer > hkey_current_user > Software",
        "changed": True,
        "expanded": True,
        "children": ["Microsoft", "MCP9X-Test"],
    }
    assert (again["changed"], again["expanded"]) == (False, True)
    assert again["children"] == ["Control Panel", "Software"]
    assert (leaf["changed"], leaf["expanded"], leaf["children"]) == (False, False, [])
    assert (shut["changed"], shut["expanded"]) == (True, False)
    # A collapsed item keeps its children; the listing does not go below it.
    paths = [item["path"] for item in listing["items"]]
    assert "My Computer > HKEY_CURRENT_USER" in paths
    assert "My Computer > HKEY_CURRENT_USER > Software" not in paths


@with_tools
async def test_regedit_scenario_changes_a_value_through_the_dialog(
    tools: Tools, guest: FakeGuest
) -> None:
    hwnd, tree, values = await regedit(tools, guest)
    selected = await tools.call("ui_treeview_select", hwnd=tree, path=KEY_PATH)
    assert selected == {
        "hwnd": tree,
        "path": KEY_PATH,
        "selected": True,
        "focused": True,
    }
    shown = await tools.call(
        "ui_treeview_get", hwnd=tree, path=KEY_PATH.rpartition(" > ")[0]
    )
    assert [item["text"] for item in shown["items"] if item["selected"]] == [
        "MCP9X-Test"
    ]

    rows = await tools.call("ui_listview_get", hwnd=values)
    assert rows["item_count"] == 3
    assert rows["selected_count"] == 0
    assert rows["columns"] == [
        {"text": "Name", "width": 150, "format": 0},
        {"text": "Data", "width": 300, "format": 0},
    ]
    assert rows["rows"] == [
        {
            "index": 0,
            "cells": ["(Default)", "(value not set)"],
            "selected": False,
            "focused": False,
        },
        {
            "index": 1,
            "cells": ["Number", "0x00000007 (7)"],
            "selected": False,
            "focused": False,
        },
        {"index": 2, "cells": ["Text", '"hello"'], "selected": False, "focused": False},
    ]
    assert rows["more"] is False

    # The tree has the focus: the Edit menu has no Modify yet.
    row = await tools.call("ui_listview_select", hwnd=values, text="text", focus=False)
    assert row == {"hwnd": values, "index": 2, "selected_count": 1}
    early = await tools.error("ui_invoke_menu", hwnd=hwnd, path="Edit > Modify")
    assert "no item 'Modify' under Edit" in early
    assert "keyboard focus" in early

    row = await tools.call("ui_listview_select", hwnd=values, index=2)
    assert row["focused"] is True
    await tools.call("ui_invoke_menu", hwnd=hwnd, path="Edit > Modify")
    dialogs = await tools.call(
        "ui_find_window", class_name="#32770", text="Edit String"
    )
    dialog = dialogs["windows"][0]["hwnd"]
    controls = await tools.call("ui_get_window_tree", root=dialog)
    by_id = {(node["class"], node["id"]): node for node in controls["windows"]}
    assert by_id[("Edit", 1000)]["text"] == "Text"
    assert by_id[("Edit", 1001)]["text"] == "hello"
    await tools.call(
        "ui_set_text", hwnd=by_id[("Edit", 1001)]["hwnd"], text="zmiana żółw"
    )
    await tools.call("ui_click", hwnd=by_id[("Button", 1)]["hwnd"])

    value = await tools.call("reg_get_value", root="HKCU", path=TEST_KEY, name="Text")
    assert value["value"] == "zmiana żółw"
    after = await tools.call("ui_listview_get", hwnd=values, first=2)
    assert after["rows"][0]["cells"] == ["Text", '"zmiana żółw"']
    assert (await tools.call("ui_find_window", class_name="#32770"))["count"] == 0


@with_tools
async def test_menu_handle_equal_to_a_command_id(
    tools: Tools, guest: FakeGuest
) -> None:
    """In the Edit menu of the fake the submenu New has the handle 664 and
    the command Find the id 664."""
    hwnd, _tree, _values = await regedit(tools, guest)
    menu = await tools.call("ui_get_menu", hwnd=hwnd)
    items = {item.get("path"): item for item in menu["items"]}
    found = await tools.call("ui_invoke_menu", hwnd=hwnd, path="Edit > Find")
    submenu = await tools.error("ui_invoke_menu", hwnd=hwnd, path="Edit > New")
    inside = await tools.call("ui_invoke_menu", hwnd=hwnd, path="Edit > New > Key")
    assert items["Edit > New"]["kind"] == "submenu"
    assert "id" not in items["Edit > New"]
    assert items["Edit > Find..."]["id"] == 664
    # A separator with the id 65535 is a separator.
    assert [item["kind"] for item in menu["items"]].count("separator") == 5
    assert (found["id"], found["posted"]) == (664, True)
    assert "is a submenu, not a command" in submenu
    assert inside["id"] == 0x102
    assert guest.win.desk.commands == [(hwnd, 664, 0), (hwnd, 0x102, 0)]


@with_tools
async def test_listview_selection(tools: Tools, guest: FakeGuest) -> None:
    _hwnd, tree, values = await regedit(tools, guest)
    await tools.call("ui_treeview_select", hwnd=tree, path=KEY_PATH)
    control = guest.win.desk.windows[values]
    assert isinstance(control, ListView)
    first = await tools.call("ui_listview_select", hwnd=values, index=0)
    added = await tools.call("ui_listview_select", hwnd=values, text="Number", add=True)
    assert control.selected() == [0, 1]
    assert control.ensured == 1
    rows = await tools.call("ui_listview_get", hwnd=values, count=2)
    replaced = await tools.call("ui_listview_select", hwnd=values, text="TEXT")
    assert control.selected() == [2]
    assert control.states == [0, 0, 3]
    no_row = await tools.error("ui_listview_select", hwnd=values, text="Other")
    no_index = await tools.error("ui_listview_select", hwnd=values, index=3)
    neither = await tools.error("ui_listview_select", hwnd=values)
    assert (first["selected_count"], added["selected_count"]) == (1, 2)
    assert [(row["selected"], row["focused"]) for row in rows["rows"]] == [
        (True, False),
        (True, True),
    ]
    assert (rows["selected_count"], rows["more"]) == (2, True)
    assert (replaced["index"], replaced["selected_count"]) == (2, 1)
    assert "has no row 'Other'. Rows: (Default), Number, Text." in no_row
    assert "has 3 rows; no row 3" in no_index
    assert "Give either index or text" in neither
    assert guest.win.desk.focus == values


@with_tools
async def test_listview_with_many_rows_takes_several_requests(
    tools: Tools, guest: FakeGuest
) -> None:
    _hwnd, _tree, values = await regedit(tools, guest)
    control = guest.win.desk.windows[values]
    assert isinstance(control, ListView)
    control.fill([[f"name {index}", f"data {index} ł"] for index in range(400)])
    before = sent(guest, proto.UI_MESSAGES)
    rows = await tools.call("ui_listview_get", hwnd=values, first=50, count=300)
    picked = await tools.call("ui_listview_select", hwnd=values, text="name 399")
    assert [row["index"] for row in rows["rows"]] == list(range(50, 350))
    assert rows["rows"][-1]["cells"] == ["name 349", "data 349 ł"]
    assert (rows["item_count"], rows["more"]) == (400, True)
    assert picked["index"] == 399
    # 2 columns + 300 rows x 3 messages = 902 messages: 4 requests of at
    # most 256, after the one that counts; the search by text takes 2 more
    # and the selection 2.
    assert sent(guest, proto.UI_MESSAGES) - before == 1 + 4 + 1 + 2 + 1


@with_tools
async def test_listview_without_a_header_has_one_column(
    tools: Tools, guest: FakeGuest
) -> None:
    _hwnd, _tree, values = await regedit(tools, guest)
    control = guest.win.desk.windows[values]
    assert isinstance(control, ListView)
    guest.win.desk.destroy(control.children[0])
    control.columns = [("", 100, 0)]
    control.fill([["first"], ["second"]])
    rows = await tools.call("ui_listview_get", hwnd=values)
    assert rows["columns"] == []
    assert [row["cells"] for row in rows["rows"]] == [["first"], ["second"]]


async def test_text_that_the_control_keeps_is_marked(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        _hwnd, tree, values = await regedit(tools, guest)
        await tools.call("ui_treeview_select", hwnd=tree, path=KEY_PATH)
        control = guest.win.desk.windows[values]
        assert isinstance(control, ListView)
        control.own_text_pointer = True
        rows = await tools.call("ui_listview_get", hwnd=values, count=1)
    assert rows["rows"][0]["cells"] == ["", ""]
    assert rows["rows"][0]["text_ok"] is False


async def test_control_tools_need_windows_9x(guest: FakeGuest) -> None:
    guest.caps &= ~proto.CAP_WIN9X
    hwnd = guest.win.desk.top[0].hwnd
    async with tools_for(guest) as tools:
        calls: list[tuple[str, dict[str, Any]]] = [
            ("ui_listview_get", {}),
            ("ui_listview_select", {"index": 0}),
            ("ui_treeview_get", {}),
            ("ui_treeview_expand", {"path": "A"}),
            ("ui_treeview_select", {"path": "A"}),
            ("ui_send_message", {"msg": 0x1004, "buffer_size": 4, "shared": True}),
        ]
        for name, arguments in calls:
            text = await tools.error(name, hwnd=hwnd, **arguments)
            assert "exists on Windows 9x only" in text, name
            assert "CAP_WIN9X" in text
            assert "Nothing was sent" in text
        length = await tools.call("ui_send_message", hwnd=hwnd, msg=0x000E)
    assert length["result"] == len("My Computer")
    assert tool_commands(guest) == [proto.UI_MESSAGES]


@with_tools
async def test_closed_control_gives_a_clear_error(
    tools: Tools, guest: FakeGuest
) -> None:
    hwnd, tree, values = await regedit(tools, guest)
    await tools.call("ui_window_action", hwnd=hwnd, action="close")
    listing = await tools.error("ui_listview_get", hwnd=values)
    walk = await tools.error("ui_treeview_get", hwnd=tree)
    assert "hwnd is not a window" in listing
    assert "window message 0x1105" in walk
    assert "E_BAD_ARGS" in walk
