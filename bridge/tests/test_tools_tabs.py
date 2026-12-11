"""The tab and header tools, through an MCP client in process and the fake
daemon."""

from __future__ import annotations

import struct
from typing import TYPE_CHECKING

from fakewin import ListView, TabControl, TabParent, Window
from mcp9x_bridge import proto, tools_tabs
from support import tool_commands, tools_for

if TYPE_CHECKING:
    from fakeguest import FakeGuest

TABS = ("&General", "Device Manager", "Hardware &Profiles", "Żółw", "")
# The control id of the tab control of a property sheet.
SHEET_TAB_ID = 0x3020
PSM_SETCURSEL = 0x0465
SELCHANGING = 0xFFFFFDD8
SELCHANGE = 0xFFFFFDD9


def sheet(
    guest: FakeGuest,
    *,
    property_sheet: bool,
    cls: str = "#32770",
    ctrl_id: int = SHEET_TAB_ID,
) -> tuple[TabParent, TabControl]:
    """Puts a window with a tab control on the model desktop."""
    desk = guest.win.desk
    top = TabParent(
        desk,
        cls,
        "System Properties",
        pid=guest.win.daemon_pid,
        rect=(100, 100, 500, 500),
    )
    top.property_sheet = property_sheet
    tab = TabControl(
        desk, "SysTabControl32", parent=top, ctrl_id=ctrl_id, rect=(106, 130, 494, 460)
    )
    tab.tabs = TABS
    return top, tab


def test_item_structures_have_the_layout_of_comctl32_4_00() -> None:
    assert (tools_tabs.TCITEMA.size, tools_tabs.HDITEMA.size) == (28, 28)
    entry = tools_tabs.tab_item(0x0C44, 2)
    # The text pointer of TCITEMA is at offset 12, cchTextMax at 16; the
    # kept copy of the pointer is behind the structure, the text behind it.
    assert struct.pack("<IIIIi", 1, 0, 0, 0, 260) in entry
    assert struct.pack("<IIII", 12, 32, 28, 32) in entry
    entry = tools_tabs.header_item(0x0C44, 0)
    # HDITEMA: mask 3 (width and text), the text pointer at 8, cchTextMax at 16.
    assert struct.pack("<IiIIi", 3, 0, 0, 0, 260) in entry
    assert struct.pack("<IIII", 8, 32, 28, 32) in entry
    base = 0x81F30000
    answer = (
        struct.pack("<IIIIiiI", 1, 0, 0, base + 32, 260, 0, 0)
        + struct.pack("<I", base + 32)
        + b"&General\x00".ljust(260, b"\x00")
    )
    assert tools_tabs.item_text(answer, 28, 12, "cp1250") == ("&General", True)
    own = struct.pack("<IIIIiiI", 1, 0, 0, 0x00440010, 260, 0, 0) + answer[28:]
    assert tools_tabs.item_text(own, 28, 12, "cp1250") == ("", False)


async def test_tab_get_lists_the_tabs(guest: FakeGuest) -> None:
    _top, tab = sheet(guest, property_sheet=True)
    tab.selected = 2
    async with tools_for(guest) as tools:
        listing = await tools.call("ui_tab_get", hwnd=tab.hwnd)
    assert (listing["tab_count"], listing["selected_index"]) == (5, 2)
    assert listing["tabs"] == [
        {"index": 0, "text": "&General", "selected": False},
        {"index": 1, "text": "Device Manager", "selected": False},
        {"index": 2, "text": "Hardware &Profiles", "selected": True},
        {"index": 3, "text": "Żółw", "selected": False},
        {"index": 4, "text": "", "selected": False},
    ]
    assert guest.win.faults == []


async def test_tab_select_asks_a_property_sheet_for_the_page(guest: FakeGuest) -> None:
    top, tab = sheet(guest, property_sheet=True)
    async with tools_for(guest) as tools:
        done = await tools.call(
            "ui_tab_select", hwnd=tab.hwnd, text="hardware profiles"
        )
        again = await tools.call("ui_tab_select", hwnd=tab.hwnd, index=2)
        missing = await tools.error("ui_tab_select", hwnd=tab.hwnd, text="Performance")
        outside = await tools.error("ui_tab_select", hwnd=tab.hwnd, index=5)
        both = await tools.error("ui_tab_select", hwnd=tab.hwnd)
        # A text without a label does not name the tab without text.
        empty = [
            await tools.error("ui_tab_select", hwnd=tab.hwnd, text=text)
            for text in ("", "&", "\tX")
        ]
    assert done == {
        "hwnd": tab.hwnd,
        "index": 2,
        "text": "Hardware &Profiles",
        "selected": True,
        "changed": True,
        "way": "property sheet",
    }
    # The tab that is shown already gets no message.
    assert (again["selected"], again["changed"], again["way"]) == (True, False, "none")
    # The sheet showed the page once; the tab control and the sheet got no
    # other message of the selection.
    assert (tab.selected, top.pages_shown) == (2, (2,))
    assert (tab.set_calls, top.notices, top.unknown) == ((), (), ())
    assert "has no tab 'Performance'" in missing
    assert "'Device Manager'" in missing
    assert "index 5 is outside the 5 tabs" in outside
    assert "one of them" in both
    for text in empty:
        assert "has no label to look for" in text
        assert "is named by `index`" in text
    assert guest.win.faults == []


async def test_tab_select_reports_a_property_sheet_that_keeps_its_page(
    guest: FakeGuest,
) -> None:
    top, tab = sheet(guest, property_sheet=True)
    top.keeps_page = True
    async with tools_for(guest) as tools:
        kept = await tools.error("ui_tab_select", hwnd=tab.hwnd, index=1)
    assert "The property sheet did not show the page 1" in kept
    assert "PSM_SETCURSEL returned 0" in kept
    # The tab was not set behind the back of the sheet.
    assert (tab.selected, tab.set_calls, top.notices) == (0, (), ())


async def test_tab_select_outside_a_property_sheet_asks_sets_and_tells(
    guest: FakeGuest,
) -> None:
    # A dialog whose tab control has another id than that of a property
    # sheet, and a window of another class with that id: neither is one.
    for cls, ctrl_id in (("#32770", 0x00C8), ("ThunderForm", SHEET_TAB_ID)):
        top, tab = sheet(guest, property_sheet=False, cls=cls, ctrl_id=ctrl_id)
        async with tools_for(guest) as tools:
            done = await tools.call("ui_tab_select", hwnd=tab.hwnd, index=1)
            again = await tools.call(
                "ui_tab_select", hwnd=tab.hwnd, text="DEVICE MANAGER"
            )
        assert (done["index"], done["changed"], done["way"]) == (
            1,
            True,
            "tab control and notices",
        )
        assert (again["changed"], again["way"]) == (False, "none")
        assert (tab.selected, tab.set_calls) == (1, (1,))
        # NMHDR: the tab control, its id and the code. TCN_SELCHANGING came
        # while the tab 0 was shown, TCN_SELCHANGE after the tab 1 was set.
        assert top.notices == (
            (tab.hwnd, ctrl_id, SELCHANGING, 0),
            (tab.hwnd, ctrl_id, SELCHANGE, 1),
        )
        # PSM_SETCURSEL, a number that the window can use for a message of
        # its own, was not sent.
        assert top.unknown == ()
        assert top.pages_shown == ()
    assert guest.win.faults == []


async def test_tab_select_changes_nothing_when_the_program_keeps_the_tab(
    guest: FakeGuest,
) -> None:
    top, tab = sheet(guest, property_sheet=False, ctrl_id=0x00C8)
    top.keeps_page = True
    async with tools_for(guest) as tools:
        kept = await tools.error("ui_tab_select", hwnd=tab.hwnd, index=3)
    assert "answered TRUE to TCN_SELCHANGING" in kept
    assert "Nothing was changed" in kept
    assert (tab.selected, tab.set_calls) == (0, ())
    assert top.notices == ((tab.hwnd, 0x00C8, SELCHANGING, 0),)
    assert top.unknown == ()


async def test_tab_select_changes_nothing_when_the_parent_is_unknown(
    guest: FakeGuest,
) -> None:
    desk = guest.win.desk
    # A tab control without a parent, and one that lies ten levels deep.
    alone = TabControl(desk, "SysTabControl32", pid=guest.win.daemon_pid)
    alone.tabs = TABS
    window: Window = Window(desk, "Deep", pid=guest.win.daemon_pid)
    for _ in range(9):
        window = Window(desk, "Deep", parent=window)
    deep = TabControl(desk, "SysTabControl32", parent=window, ctrl_id=SHEET_TAB_ID)
    deep.tabs = TABS
    async with tools_for(guest) as tools:
        for tab in (alone, deep):
            text = await tools.error("ui_tab_select", hwnd=tab.hwnd, index=1)
            assert f"The parent window of the tab control {tab.hwnd} was not" in text
            assert "nothing was changed" in text
            # The tab control answers the read of its tabs.
            listing = await tools.call("ui_tab_get", hwnd=tab.hwnd)
            assert listing["selected_index"] == 0
    assert (alone.set_calls, deep.set_calls) == ((), ())


async def test_tab_tools_name_a_wrong_hwnd(guest: FakeGuest) -> None:
    arguments: dict[str, dict[str, int]] = {
        "ui_tab_get": {},
        "ui_tab_select": {"index": 0},
        "ui_header_get": {},
    }
    async with tools_for(guest) as tools:
        for tool, more in arguments.items():
            for hwnd in (-1, 0, 2**32):
                text = await tools.error(tool, hwnd=hwnd, **more)
                assert f"hwnd must be from 1 to 4294967295; it is {hwnd}" in text
    assert tool_commands(guest) == []


async def test_header_get_reads_titles_and_widths(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        await tools.call("proc_exec", command="regedit.exe")
        found = await tools.call(
            "ui_find_window", class_name="SysHeader32", max_depth=4
        )
        header = found["windows"][0]["hwnd"]
        listing = await tools.call("ui_header_get", hwnd=header)
    values = next(
        window
        for window in guest.win.desk.windows.values()
        if isinstance(window, ListView)
    )
    assert listing["item_count"] == len(values.columns) == 2
    assert listing["items"] == [
        {"index": index, "text": text, "width": width}
        for index, (text, width, _fmt) in enumerate(values.columns)
    ]
    assert guest.win.faults == []


async def test_tab_and_header_tools_need_windows_9x_and_the_write_class(
    guest: FakeGuest,
) -> None:
    _top, tab = sheet(guest, property_sheet=True)
    async with tools_for(guest, write_classes=0) as tools:
        off = await tools.error("ui_tab_select", hwnd=tab.hwnd, index=1)
        read = await tools.call("ui_tab_get", hwnd=tab.hwnd)
    assert "write class general is off" in off
    assert read["tab_count"] == 5
    guest.caps &= ~proto.CAP_WIN9X
    guest.drop_session()
    async with tools_for(guest) as tools:
        tabs = await tools.error("ui_tab_get", hwnd=tab.hwnd)
        header = await tools.error("ui_header_get", hwnd=tab.hwnd)
    assert "Windows 9x only" in tabs
    assert "Windows 9x only" in header
    assert tab.selected == 0
