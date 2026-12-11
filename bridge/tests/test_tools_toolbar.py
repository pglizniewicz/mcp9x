"""The toolbar tools, through an MCP client in process and the fake daemon."""

from __future__ import annotations

import struct
from typing import TYPE_CHECKING

from fakewin import Toolbar, Window
from mcp9x_bridge import proto, tools_toolbar
from support import tool_commands, tools_for

if TYPE_CHECKING:
    from fakeguest import FakeGuest

ENABLED = 0x04
BUTTONS = (
    (0xA021, "&Back", ENABLED, 0x08),
    (0, "", 0, 0x01),
    (0xA023, "Up", ENABLED, 0),
    (0x7011, "Cut", 0, 0),
    (0x7031, "", ENABLED | 0x01, 0x02),
    (0x7040, "Usuń", ENABLED | 0x08, 0),
)


def window(guest: FakeGuest) -> tuple[Window, Toolbar]:
    """Puts a window with a toolbar on the model desktop."""
    desk = guest.win.desk
    top = Window(
        desk,
        "ExploreWClass",
        "Exploring",
        pid=guest.win.daemon_pid,
        rect=(0, 0, 640, 440),
    )
    bar = Toolbar(
        desk, "ToolbarWindow32", parent=top, ctrl_id=0xA005, rect=(0, 20, 640, 46)
    )
    bar.buttons = BUTTONS
    return top, bar


def test_tbbutton_has_the_layout_of_comctl32_4_00() -> None:
    assert tools_toolbar.TBBUTTON.size == 20
    out = struct.pack("<iiBBHIi", 3, 0x7011, 0x05, 0x08, 0, 0x1234, 7)
    assert tools_toolbar.parse_button(2, out) == {
        "index": 2,
        "id": 0x7011,
        "kind": "button",
        "text": "",
        "enabled": True,
        "checked": True,
        "pressed": False,
        "hidden": False,
        "dropdown": True,
    }
    separator = struct.pack("<iiBBHIi", 8, 0, 0, 0x01, 0, 0, 0)
    assert tools_toolbar.parse_button(0, separator)["kind"] == "separator"


async def test_toolbar_get_lists_the_buttons(guest: FakeGuest) -> None:
    _top, bar = window(guest)
    async with tools_for(guest) as tools:
        listing = await tools.call("ui_toolbar_get", hwnd=bar.hwnd)
    assert listing["button_count"] == 6
    summary = [
        (
            b["id"],
            b["kind"],
            b["text"],
            b["enabled"],
            b["checked"],
            b["hidden"],
            b["dropdown"],
        )
        for b in listing["buttons"]
    ]
    assert summary == [
        (0xA021, "button", "&Back", True, False, False, True),
        (0, "separator", "", False, False, False, False),
        (0xA023, "button", "Up", True, False, False, False),
        (0x7011, "button", "Cut", False, False, False, False),
        (0x7031, "button", "", True, True, False, False),
        (0x7040, "button", "Usuń", True, False, True, False),
    ]
    assert guest.win.faults == []
    assert set(tool_commands(guest)) == {proto.UI_MESSAGES}


async def test_toolbar_press_posts_the_command_to_the_parent(guest: FakeGuest) -> None:
    top, bar = window(guest)
    async with tools_for(guest) as tools:
        by_text = await tools.call("ui_toolbar_press", hwnd=bar.hwnd, text="back")
        by_id = await tools.call("ui_toolbar_press", hwnd=bar.hwnd, id=0xA023)
        disabled = await tools.error("ui_toolbar_press", hwnd=bar.hwnd, text="Cut")
        hidden = await tools.error("ui_toolbar_press", hwnd=bar.hwnd, id=0x7040)
        missing = await tools.error("ui_toolbar_press", hwnd=bar.hwnd, text="Paste")
        separator = await tools.error("ui_toolbar_press", hwnd=bar.hwnd, id=0)
        both = await tools.error("ui_toolbar_press", hwnd=bar.hwnd)
        # A text without a label names no button: the button 0x7031, which
        # shows only a picture, is not pressed.
        empty = [
            await tools.error("ui_toolbar_press", hwnd=bar.hwnd, text=text)
            for text in ("", "&", "\tCtrl+B", "  ")
        ]
        picture = await tools.call("ui_toolbar_press", hwnd=bar.hwnd, id=0x7031)
    assert by_text == {
        "hwnd": bar.hwnd,
        "id": 0xA021,
        "text": "&Back",
        "posted": True,
        "parent": top.hwnd,
    }
    assert by_id["text"] == "Up"
    assert (picture["id"], picture["text"]) == (0x7031, "")
    # WM_COMMAND of a toolbar button: the command id with the notification
    # code 0 in wParam, the handle of the toolbar in lParam.
    assert guest.win.desk.commands == [
        (top.hwnd, 0xA021, bar.hwnd),
        (top.hwnd, 0xA023, bar.hwnd),
        (top.hwnd, 0x7031, bar.hwnd),
    ]
    for text in empty:
        assert "has no label to look for" in text
        assert "is named by `id`" in text
    assert "is disabled or hidden" in disabled
    assert "is disabled or hidden" in hidden
    assert "has no such button" in missing
    assert "'Up'" in missing
    assert "has no such button" in separator
    assert "one of them" in both
    assert guest.win.faults == []


async def test_toolbar_tools_need_windows_9x_and_the_write_class(
    guest: FakeGuest,
) -> None:
    _top, bar = window(guest)
    async with tools_for(guest, write_classes=0) as tools:
        off = await tools.error("ui_toolbar_press", hwnd=bar.hwnd, id=0xA023)
        read = await tools.call("ui_toolbar_get", hwnd=bar.hwnd)
    assert "write class general is off" in off
    assert read["button_count"] == 6
    guest.caps &= ~proto.CAP_WIN9X
    guest.drop_session()
    async with tools_for(guest) as tools:
        refused = await tools.error("ui_toolbar_get", hwnd=bar.hwnd)
    assert "Windows 9x only" in refused
    assert guest.win.desk.commands == []


async def test_toolbar_press_needs_the_parent_of_the_toolbar(guest: FakeGuest) -> None:
    # A toolbar that is a top-level window has no window for its command.
    bar = Toolbar(guest.win.desk, "ToolbarWindow32", pid=guest.win.daemon_pid)
    bar.buttons = BUTTONS
    async with tools_for(guest) as tools:
        alone = await tools.error("ui_toolbar_press", hwnd=bar.hwnd, id=0xA023)
    assert "The parent window of the toolbar was not found" in alone
    assert guest.win.desk.commands == []


async def test_toolbar_tools_name_a_wrong_hwnd(guest: FakeGuest) -> None:
    arguments: dict[str, dict[str, int]] = {
        "ui_toolbar_get": {},
        "ui_toolbar_press": {"id": 0xA023},
    }
    async with tools_for(guest) as tools:
        for tool, more in arguments.items():
            for hwnd in (-1, 0, 2**32):
                text = await tools.error(tool, hwnd=hwnd, **more)
                assert f"hwnd must be from 1 to 4294967295; it is {hwnd}" in text
    assert tool_commands(guest) == []
