"""List box and combo box tools: ui_listbox_get, ui_listbox_select,
ui_combo_get and ui_combo_select.

Their messages are below WM_USER, so the texts are read through a private
buffer of the daemon and the tools work on every guest.
"""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer

from . import proto, uimsg
from .runtime import (
    CHANGES,
    MESSAGE_TIMEOUT_MS,
    READ_ONLY,
    Bridge,
    Guest,
    Refusal,
    ToolFailure,
    in_range,
    message_timeout,
)
from .text import decode_text
from .tools_ui import find_window_node, hwnd_arg

# Messages of a list box and of a combo box, by what they do.
LISTBOX = {
    "name": "list box",
    "count": 0x018B,  # LB_GETCOUNT
    "current": 0x0188,  # LB_GETCURSEL
    "length": 0x018A,  # LB_GETTEXTLEN
    "text": 0x0189,  # LB_GETTEXT
    "select": 0x0186,  # LB_SETCURSEL
}
COMBO = {
    "name": "combo box",
    "count": 0x0146,  # CB_GETCOUNT
    "current": 0x0147,  # CB_GETCURSEL
    "length": 0x0149,  # CB_GETLBTEXTLEN
    "text": 0x0148,  # CB_GETLBTEXT
    "select": 0x014E,  # CB_SETCURSEL
}
WM_COMMAND = 0x0111
# LBN_SELCHANGE and CBN_SELCHANGE have the same value.
SELCHANGE = 1
# LB_ERR and CB_ERR as an unsigned result.
ERR = 0xFFFFFFFF
# Most items that one call of a get tool returns, and the number of items
# that a search for an item text reads in one step.
ITEMS_MAX = 1000
# Longest item text that is read, in bytes.
ITEM_TEXT_MAX = 4096
# Spare bytes of the buffer of an item text: the control copies the whole
# text, and an item can grow between the length and the text message.
_SLACK = 256
# How many item texts the error for a text that was not found lists.
_NAMES_SHOWN = 20


async def read_items(
    guest: Guest,
    hwnd: int,
    kind: dict[str, Any],
    first: int,
    count: int,
    timeout_ms: int,
) -> dict[str, Any]:
    """Reads the item count, the selection and the texts of `count` items."""
    head = await guest.messages(
        [uimsg.msg_send(hwnd, kind["count"]), uimsg.msg_send(hwnd, kind["current"])],
        timeout_ms=timeout_ms,
    )
    total = 0 if head[0][0] == ERR else head[0][0]
    current = head[1][0]
    indexes = list(range(first, min(total, first + count)))
    if not indexes:
        return {
            "hwnd": hwnd,
            "item_count": total,
            "selected_index": None if current == ERR or current >= total else current,
            "first": first,
            "items": [],
        }
    lengths = await guest.messages(
        [uimsg.msg_send(hwnd, kind["length"], index) for index in indexes],
        timeout_ms=timeout_ms,
    )
    entries = []
    for index, (length, _out) in zip(indexes, lengths, strict=True):
        size = 0 if length == ERR else min(length, ITEM_TEXT_MAX)
        entries.append(
            uimsg.msg_buffer(
                hwnd, kind["text"], index, size + _SLACK, out=(0, size + 1)
            )
        )
    texts = await guest.messages(entries, timeout_ms=timeout_ms)
    items = []
    for index, (result, out) in zip(indexes, texts, strict=True):
        raw = b"" if result == ERR else out.split(b"\x00", 1)[0]
        items.append({"index": index, "text": decode_text(raw, guest.codec)})
    return {
        "hwnd": hwnd,
        "item_count": total,
        "selected_index": None if current == ERR or current >= total else current,
        "first": first,
        "items": items,
    }


async def notify_parent(guest: Guest, hwnd: int, timeout_ms: int) -> bool:
    """Posts the selection notice of a control to its parent window.

    A program acts on a new selection when its dialog gets WM_COMMAND with
    the notice; the message that sets the selection does not send it.
    Returns False when the parent of the control was not found.
    """
    node, _parent = await find_window_node(guest, hwnd, timeout_ms)
    if node is None or not node["parent"]:
        return False
    parent, ctrl_id = node["parent"], node["id"]
    assert isinstance(parent, int)
    assert isinstance(ctrl_id, int)
    wparam = (SELCHANGE << 16) | (ctrl_id & 0xFFFF)
    await guest.messages(
        [uimsg.msg_post(parent, WM_COMMAND, wparam, hwnd)],
        timeout_ms=timeout_ms,
        changes=True,
    )
    return True


async def find_item(
    guest: Guest, hwnd: int, kind: dict[str, Any], text: str, timeout_ms: int
) -> dict[str, Any]:
    """The first item with this text, compared without case.

    Reads the items in steps of `ITEMS_MAX` until the item is found or the
    control has no more.
    """
    wanted = text.casefold()
    first = 0
    names: list[str] = []
    while True:
        listing = await read_items(guest, hwnd, kind, first, ITEMS_MAX, timeout_ms)
        for item in listing["items"]:
            if item["text"].casefold() == wanted:
                return item
        names += [repr(item["text"]) for item in listing["items"]]
        first += ITEMS_MAX
        if not listing["items"] or first >= listing["item_count"]:
            break
    more = len(names) - _NAMES_SHOWN
    shown = ", ".join(names[:_NAMES_SHOWN]) or "none"
    raise Refusal(
        f"The {kind['name']} has no item {text!r} among its {len(names)} items. "
        f"Its items: {shown}{f' and {more} more' if more > 0 else ''}."
    )


async def select_item(
    guest: Guest,
    hwnd: int,
    kind: dict[str, Any],
    index: int | None,
    text: str | None,
    notify: bool,
    timeout_ms: int,
) -> dict[str, Any]:
    """Selects one item by index or by text and tells the parent."""
    if (index is None) == (text is None):
        raise Refusal("Give `index` or `text`, one of them.")
    if text is not None:
        item = await find_item(guest, hwnd, kind, text, timeout_ms)
    else:
        assert index is not None
        in_range(index, 0, 0x7FFFFFFF, "index")
        # The count of the control and the text of this one item.
        listing = await read_items(guest, hwnd, kind, index, 1, timeout_ms)
        if not listing["items"]:
            raise Refusal(
                f"index {index} is outside the {listing['item_count']} items of "
                f"the {kind['name']}."
            )
        item = listing["items"][0]
    ((result, _out),) = await guest.messages(
        [uimsg.msg_send(hwnd, kind["select"], item["index"])],
        timeout_ms=timeout_ms,
        changes=True,
    )
    if result == ERR:
        raise ToolFailure(
            f"The {kind['name']} refused the selection: a list box with "
            "multiple selection takes no single selection."
        )
    notified = await notify_parent(guest, hwnd, timeout_ms) if notify else False
    return {
        "hwnd": hwnd,
        "index": item["index"],
        "text": item["text"],
        "selected": True,
        "notified": notified,
    }


def register(server: MCPServer, bridge: Bridge) -> None:
    """Adds the list box and combo box tools to the server."""

    def reader(tool: str, kind: dict[str, Any], what: str) -> None:
        @server.tool(
            name=tool,
            description=(
                f"Read the items of a {what}. `hwnd` is the handle of the "
                "control from ui_get_window_tree or ui_find_window. The result "
                "has `item_count`, `selected_index` (null for no selection) and "
                "`items` with `index` and `text`, from `first` on, at most "
                "`count` (up to 1000). `timeout_ms` limits each message. A "
                "window of another class returns no items."
            ),
            annotations=READ_ONLY,
        )
        async def get(
            hwnd: int,
            first: int = 0,
            count: int = 200,
            timeout_ms: int = MESSAGE_TIMEOUT_MS,
        ) -> dict[str, Any]:
            async def body(guest: Guest) -> dict[str, Any]:
                hwnd_arg(hwnd)
                in_range(first, 0, 0x7FFFFFFF, "first")
                in_range(count, 1, ITEMS_MAX, "count")
                limit = message_timeout(timeout_ms)
                return await read_items(guest, hwnd, kind, first, count, limit)

            arguments = {
                "hwnd": hwnd,
                "first": first,
                "count": count,
                "timeout_ms": timeout_ms,
            }
            return await bridge.run(tool, arguments, body, caps=proto.CAP_UI)

    def selector(tool: str, kind: dict[str, Any], what: str) -> None:
        @server.tool(
            name=tool,
            description=(
                f"Select one item of a {what}, by `index` or by `text` (the "
                "whole item text, compared without case; the first item with "
                "that text, searched in all items of the control). `hwnd` is "
                "the handle of the control. With `notify` true (default) the "
                "bridge then posts the selection notice (WM_COMMAND) to the "
                "parent window "
                "of the control, as a click of the user does: without it most "
                "programs do not act on the new selection. `notified` false "
                "means that the parent was not found. `timeout_ms` limits each "
                "message. Needs the write class general."
            ),
            annotations=CHANGES,
        )
        async def select(
            hwnd: int,
            index: int | None = None,
            text: str | None = None,
            notify: bool = True,
            timeout_ms: int = MESSAGE_TIMEOUT_MS,
        ) -> dict[str, Any]:
            async def body(guest: Guest) -> dict[str, Any]:
                hwnd_arg(hwnd)
                limit = message_timeout(timeout_ms)
                return await select_item(guest, hwnd, kind, index, text, notify, limit)

            arguments = {
                "hwnd": hwnd,
                "index": index,
                "text": text,
                "notify": notify,
                "timeout_ms": timeout_ms,
            }
            return await bridge.run(
                tool,
                arguments,
                body,
                changes=True,
                write_class=proto.W_GENERAL,
                caps=proto.CAP_UI,
            )

    reader("ui_listbox_get", LISTBOX, "list box (window class ListBox)")
    selector("ui_listbox_select", LISTBOX, "list box (window class ListBox)")
    reader("ui_combo_get", COMBO, "combo box (window class ComboBox)")
    selector("ui_combo_select", COMBO, "combo box (window class ComboBox)")
