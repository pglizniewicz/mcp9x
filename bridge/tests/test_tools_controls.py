"""The list box and combo box tools, through an MCP client in process and
the fake daemon."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fakewin import ComboBox, ListBox, Window
from mcp9x_bridge import proto
from support import sent, tool_commands, tools_for

if TYPE_CHECKING:
    from fakeguest import FakeGuest

LONG = "x" * 300
# The high word of wParam of the selection notice: LBN_SELCHANGE and
# CBN_SELCHANGE are both 1.
SELCHANGE = 1 << 16


def dialog(guest: FakeGuest) -> tuple[Window, ListBox, ComboBox]:
    """Puts a dialog with a list box and a combo box on the model desktop."""
    desk = guest.win.desk
    top = Window(
        desk, "#32770", "Options", pid=guest.win.daemon_pid, rect=(100, 100, 400, 300)
    )
    box = ListBox(desk, "ListBox", parent=top, ctrl_id=1001, rect=(110, 130, 250, 290))
    box.items = ("Żółw", "Alpha", "", LONG)
    combo = ComboBox(
        desk, "ComboBox", parent=top, ctrl_id=1002, rect=(260, 130, 390, 150)
    )
    combo.items = ("640 x 480", "800 x 600", "1024 x 768")
    combo.selected = 1
    return top, box, combo


async def test_listbox_get_reads_the_items(guest: FakeGuest) -> None:
    top, box, _combo = dialog(guest)
    async with tools_for(guest) as tools:
        whole = await tools.call("ui_listbox_get", hwnd=box.hwnd)
        part = await tools.call("ui_listbox_get", hwnd=box.hwnd, first=1, count=2)
        other = await tools.call("ui_listbox_get", hwnd=top.hwnd)
    assert whole == {
        "hwnd": box.hwnd,
        "item_count": 4,
        "selected_index": None,
        "first": 0,
        "items": [
            {"index": 0, "text": "Żółw"},
            {"index": 1, "text": "Alpha"},
            {"index": 2, "text": ""},
            {"index": 3, "text": LONG},
        ],
    }
    assert part["items"] == [{"index": 1, "text": "Alpha"}, {"index": 2, "text": ""}]
    assert (other["item_count"], other["items"]) == (0, [])
    # No text was written outside the buffer of its message.
    assert guest.win.faults == []
    assert set(tool_commands(guest)) == {proto.UI_MESSAGES}


async def test_combo_get_reads_the_items_and_the_selection(guest: FakeGuest) -> None:
    _top, _box, combo = dialog(guest)
    async with tools_for(guest) as tools:
        listing = await tools.call("ui_combo_get", hwnd=combo.hwnd)
    assert (listing["item_count"], listing["selected_index"]) == (3, 1)
    assert [item["text"] for item in listing["items"]] == list(combo.items)
    assert guest.win.faults == []


async def test_listbox_select_by_text_and_index_tells_the_parent(
    guest: FakeGuest,
) -> None:
    top, box, _combo = dialog(guest)
    async with tools_for(guest) as tools:
        by_text = await tools.call("ui_listbox_select", hwnd=box.hwnd, text="alpha")
        assert box.selected == 1
        by_index = await tools.call("ui_listbox_select", hwnd=box.hwnd, index=3)
        listing = await tools.call("ui_listbox_get", hwnd=box.hwnd, count=1)
        missing = await tools.error("ui_listbox_select", hwnd=box.hwnd, text="Beta")
        outside = await tools.error("ui_listbox_select", hwnd=box.hwnd, index=4)
        both = await tools.error("ui_listbox_select", hwnd=box.hwnd, index=1, text="x")
        none = await tools.error("ui_listbox_select", hwnd=box.hwnd)
    assert by_text == {
        "hwnd": box.hwnd,
        "index": 1,
        "text": "Alpha",
        "selected": True,
        "notified": True,
    }
    assert (by_index["index"], by_index["text"]) == (3, LONG)
    assert (box.selected, listing["selected_index"]) == (3, 3)
    # The dialog got WM_COMMAND twice: LBN_SELCHANGE of the control 1001
    # in wParam, the handle of the list box in lParam.
    assert guest.win.desk.commands == [
        (top.hwnd, SELCHANGE | 1001, box.hwnd),
        (top.hwnd, SELCHANGE | 1001, box.hwnd),
    ]
    assert "has no item 'Beta' among its 4 items" in missing
    assert "'Alpha'" in missing
    assert "index 4 is outside the 4 items" in outside
    assert "one of them" in both
    assert "one of them" in none
    assert guest.win.faults == []


async def test_combo_select_without_the_notice(guest: FakeGuest) -> None:
    _top, _box, combo = dialog(guest)
    async with tools_for(guest) as tools:
        done = await tools.call(
            "ui_combo_select", hwnd=combo.hwnd, index=2, notify=False
        )
        told = await tools.call("ui_combo_select", hwnd=combo.hwnd, text="640 X 480")
    assert (done["index"], done["text"], done["notified"]) == (2, "1024 x 768", False)
    assert (told["index"], told["notified"]) == (0, True)
    assert combo.selected == 0
    assert combo.parent is not None
    # CBN_SELCHANGE of the control 1002, and the handle of the combo box.
    assert guest.win.desk.commands == [
        (combo.parent.hwnd, SELCHANGE | 1002, combo.hwnd)
    ]


async def test_select_reports_a_control_whose_parent_is_unknown(
    guest: FakeGuest,
) -> None:
    # A list box that is a top-level window has no parent to tell.
    box = ListBox(guest.win.desk, "ListBox", pid=guest.win.daemon_pid)
    box.items = ("One", "Two")
    async with tools_for(guest) as tools:
        done = await tools.call("ui_listbox_select", hwnd=box.hwnd, text="two")
    assert (done["index"], done["selected"], done["notified"]) == (1, True, False)
    assert box.selected == 1
    assert guest.win.desk.commands == []


async def test_select_tools_need_the_write_class_general(guest: FakeGuest) -> None:
    _top, box, combo = dialog(guest)
    async with tools_for(guest, write_classes=0) as tools:
        list_off = await tools.error("ui_listbox_select", hwnd=box.hwnd, index=0)
        combo_off = await tools.error("ui_combo_select", hwnd=combo.hwnd, index=0)
        read = await tools.call("ui_combo_get", hwnd=combo.hwnd)
    assert "write class general is off" in list_off
    assert "write class general is off" in combo_off
    assert read["selected_index"] == 1
    assert (box.selected, combo.selected) == (-1, 1)


async def test_select_by_text_searches_all_items(guest: FakeGuest) -> None:
    _top, box, combo = dialog(guest)
    # More items than one step of the search reads.
    box.items = tuple(f"Item {number}" for number in range(2500))
    combo.items = tuple(f"{number} dpi" for number in range(1200))
    async with tools_for(guest) as tools:
        late = await tools.call("ui_listbox_select", hwnd=box.hwnd, text="item 2300")
        last = await tools.call("ui_combo_select", hwnd=combo.hwnd, text="1199 DPI")
        missing = await tools.error("ui_listbox_select", hwnd=box.hwnd, text="Item")
        before = sent(guest, proto.UI_MESSAGES)
        by_index = await tools.call("ui_listbox_select", hwnd=box.hwnd, index=7)
        requests = sent(guest, proto.UI_MESSAGES) - before
    assert (late["index"], late["text"]) == (2300, "Item 2300")
    assert (last["index"], last["text"]) == (1199, "1199 dpi")
    assert (box.selected, combo.selected) == (7, 1199)
    assert "has no item 'Item' among its 2500 items" in missing
    assert "'Item 19' and 2480 more." in missing
    assert (by_index["index"], by_index["text"]) == (7, "Item 7")
    # A selection by index reads one item, not the list: the count and the
    # selection, the length, the text, the selection message and the notice.
    assert requests == 5
    assert guest.win.faults == []


async def test_item_tools_on_a_closed_window(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        closed = await tools.error("ui_listbox_get", hwnd=0xFFF1)
    assert "E_BAD_ARGS" in closed
    assert "The handle is not a window" in closed


async def test_item_tools_name_a_wrong_hwnd(guest: FakeGuest) -> None:
    arguments: dict[str, dict[str, int]] = {
        "ui_listbox_get": {},
        "ui_listbox_select": {"index": 0},
        "ui_combo_get": {},
        "ui_combo_select": {"index": 0},
    }
    async with tools_for(guest) as tools:
        for tool, more in arguments.items():
            for hwnd in (-1, 0, 2**32):
                text = await tools.error(tool, hwnd=hwnd, **more)
                assert f"hwnd must be from 1 to 4294967295; it is {hwnd}" in text
    assert tool_commands(guest) == []
