"""Tab control and header control tools: ui_tab_get, ui_tab_select and
ui_header_get.

The item structures (TCITEMA, HDITEMA in the layout of comctl32 4.00) go
through the memory arena that all processes of Windows 9x share, so the
tools need CAP_WIN9X.
"""

from __future__ import annotations

import struct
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
    message_timeout,
)
from .text import decode_text
from .tools_ui import NODE_SEARCH_DEPTH, find_window_node, hwnd_arg

TCM_GETITEMCOUNT = 0x1304
TCM_GETITEMA = 0x1305
TCM_GETCURSEL = 0x130B
TCM_SETCURSEL = 0x130C
TCIF_TEXT = 0x0001
# Sent to a property sheet: shows the page with the index in wParam.
PSM_SETCURSEL = 0x0465
# The bridge takes a tab control for that of a property sheet when its
# parent is a dialog (window class #32770) and its control id is the one
# below. The tab control of Display Properties has this id on Windows 95
# and on Windows 98 SE (docs/TESTING.md); other property sheets were not
# looked at. The constant is used in this place only.
# PSM_SETCURSEL is WM_USER + 101: a window that is no property sheet can
# take the number for a message of its own, so it is sent to a sheet only.
DIALOG_CLASS = "#32770"
PROPSHEET_TAB_ID = 0x3020
WM_NOTIFY = 0x004E
# TCN_SELCHANGE (-551) and TCN_SELCHANGING (-552) as unsigned values.
TCN_SELCHANGE = 0xFFFFFDD9
TCN_SELCHANGING = 0xFFFFFDD8
HDM_GETITEMCOUNT = 0x1200
HDM_GETITEMA = 0x1203
HDI_WIDTH = 0x0001
HDI_TEXT = 0x0002

# mask, dwState, dwStateMask, pszText, cchTextMax, iImage, lParam
TCITEMA = struct.Struct("<IIIIiiI")
_TCITEM_PSZTEXT = 12
# mask, cxy, pszText, hbm, cchTextMax, fmt, lParam
HDITEMA = struct.Struct("<IiIIiiI")
_HDITEM_PSZTEXT = 8
# hwndFrom, idFrom, code
NMHDR = struct.Struct("<III")
TEXT_MAX = 260
# Most items that one call reads.
ITEMS_MAX = 256
# The first show of a property page can take seconds.
SELECT_TIMEOUT_MS = 5000
_CAPS = proto.CAP_UI | proto.CAP_WIN9X


def text_item(hwnd: int, msg: int, index: int, head: bytes, pointer_at: int) -> bytes:
    """A message whose lParam is an item structure with a text pointer.

    The text buffer follows the structure. A second copy of its address is
    kept between the two, outside the structure: a control may store the
    fields of the structure that the mask does not name.
    """
    size = len(head)
    return uimsg.msg_buffer(
        hwnd,
        msg,
        index,
        size + 4 + TEXT_MAX,
        head + bytes(4),
        fixups=[(pointer_at, size + 4), (size, size + 4)],
        out=(0, size + 4 + TEXT_MAX),
        shared=True,
    )


def item_text(out: bytes, size: int, pointer_at: int, codec: str) -> tuple[str, bool]:
    """The text of an answered item structure, and whether it was read.

    False when the control replaced the text pointer with one of its own,
    which the bridge cannot read.
    """
    if len(out) < size + 4:
        return "", False
    (pointer,) = struct.unpack_from("<I", out, pointer_at)
    (kept,) = struct.unpack_from("<I", out, size)
    if pointer != kept:
        return "", False
    return decode_text(out[size + 4 :].split(b"\x00", 1)[0], codec), True


def tab_item(hwnd: int, index: int) -> bytes:
    """TCM_GETITEMA for the text of one tab."""
    head = TCITEMA.pack(TCIF_TEXT, 0, 0, 0, TEXT_MAX, 0, 0)
    return text_item(hwnd, TCM_GETITEMA, index, head, _TCITEM_PSZTEXT)


def header_item(hwnd: int, index: int) -> bytes:
    """HDM_GETITEMA for the text and the width of one header item."""
    head = HDITEMA.pack(HDI_WIDTH | HDI_TEXT, 0, 0, 0, TEXT_MAX, 0, 0)
    return text_item(hwnd, HDM_GETITEMA, index, head, _HDITEM_PSZTEXT)


async def read_tabs(guest: Guest, hwnd: int, timeout_ms: int) -> dict[str, Any]:
    head = await guest.messages(
        [uimsg.msg_send(hwnd, TCM_GETITEMCOUNT), uimsg.msg_send(hwnd, TCM_GETCURSEL)],
        timeout_ms=timeout_ms,
    )
    count = min(head[0][0], ITEMS_MAX)
    current = head[1][0]
    tabs: list[dict[str, Any]] = []
    if count:
        answers = await guest.messages(
            [tab_item(hwnd, index) for index in range(count)], timeout_ms=timeout_ms
        )
        for index, (result, out) in enumerate(answers):
            text, text_ok = item_text(out, TCITEMA.size, _TCITEM_PSZTEXT, guest.codec)
            tab: dict[str, Any] = {
                "index": index,
                "text": text,
                "selected": index == current,
            }
            if not result or not text_ok:
                tab["text_ok"] = False
            tabs.append(tab)
    return {
        "hwnd": hwnd,
        "tab_count": head[0][0],
        "selected_index": current if current < head[0][0] else None,
        "tabs": tabs,
    }


def is_property_sheet(
    node: dict[str, object], parent: dict[str, object] | None
) -> bool:
    """Whether a tab control, by its node and that of its parent, is the
    tab control of a property sheet."""
    return (
        parent is not None
        and parent["class"] == DIALOG_CLASS
        and node["id"] == PROPSHEET_TAB_ID
    )


def tab_notice(parent: int, hwnd: int, ctrl_id: int, code: int) -> bytes:
    """WM_NOTIFY from the tab control to its parent, with an NMHDR."""
    return uimsg.msg_buffer(
        parent,
        WM_NOTIFY,
        ctrl_id,
        NMHDR.size,
        NMHDR.pack(hwnd, ctrl_id, code),
        shared=True,
    )


async def select_tab(
    guest: Guest, hwnd: int, index: int | None, text: str | None, timeout_ms: int
) -> dict[str, Any]:
    if (index is None) == (text is None):
        raise Refusal("Give `index` or `text`, one of them.")
    wanted = ""
    if text is not None:
        wanted = uimsg.split_menu_text(text)[0].casefold()
        if not wanted.strip():
            raise Refusal(
                f"text {text!r} has no label to look for. A tab without text "
                "is named by `index`."
            )
    listing = await read_tabs(guest, hwnd, min(timeout_ms, MESSAGE_TIMEOUT_MS))
    if text is not None:
        found = [
            tab
            for tab in listing["tabs"]
            if uimsg.split_menu_text(tab["text"])[0].casefold() == wanted
        ]
        if not found:
            names = ", ".join(repr(tab["text"]) for tab in listing["tabs"])
            raise Refusal(
                f"The tab control has no tab {text!r}. Its tabs: {names or 'none'}."
            )
        index = found[0]["index"]
    assert index is not None
    if not 0 <= index < listing["tab_count"]:
        raise Refusal(
            f"index {index} is outside the {listing['tab_count']} tabs of the control."
        )
    result = {
        "hwnd": hwnd,
        "index": index,
        "text": listing["tabs"][index]["text"] if index < len(listing["tabs"]) else "",
        "selected": True,
    }
    shown = listing["selected_index"]
    if shown == index:
        return {**result, "changed": False, "way": "none"}
    node, parent_node = await find_window_node(
        guest, hwnd, min(timeout_ms, MESSAGE_TIMEOUT_MS)
    )
    if node is None or not node["parent"]:
        raise Refusal(
            f"The parent window of the tab control {hwnd} was not found: the "
            f"control lies more than {NODE_SEARCH_DEPTH} levels below a "
            "top-level window, or it has no parent. The window that shows "
            "its pages is unknown, so nothing was changed."
        )
    parent, ctrl_id = node["parent"], node["id"]
    assert isinstance(parent, int)
    assert isinstance(ctrl_id, int)
    if is_property_sheet(node, parent_node):
        # The sheet shows the page itself, and builds a page that was not
        # shown yet. It returns 0 when the page stays as it is.
        ((accepted, _out),) = await guest.messages(
            [uimsg.msg_send(parent, PSM_SETCURSEL, index)],
            timeout_ms=timeout_ms,
            changes=True,
        )
        if not accepted:
            raise ToolFailure(
                f"The property sheet did not show the page {index} "
                "(PSM_SETCURSEL returned 0): the page that is shown does not "
                "let the user leave it, usually because a field of it has a "
                "wrong value. The bridge sent nothing else."
            )
        way = "property sheet"
    else:
        # As the tab control does on a click: the parent may refuse to
        # leave the tab that is shown, then the tab is set and the parent
        # is told, so that it shows the content of the new tab.
        ((refused, _out),) = await guest.messages(
            [tab_notice(parent, hwnd, ctrl_id, TCN_SELCHANGING)],
            timeout_ms=timeout_ms,
            changes=True,
        )
        if refused:
            raise ToolFailure(
                "The program does not let the tab that is shown be left: the "
                "parent window answered TRUE to TCN_SELCHANGING, usually "
                "because a field of the tab has a wrong value. Nothing was "
                "changed."
            )
        await guest.messages(
            [
                uimsg.msg_send(hwnd, TCM_SETCURSEL, index),
                tab_notice(parent, hwnd, ctrl_id, TCN_SELCHANGE),
            ],
            timeout_ms=timeout_ms,
            changes=True,
        )
        way = "tab control and notices"
    ((current, _out),) = await guest.messages(
        [uimsg.msg_send(hwnd, TCM_GETCURSEL)], timeout_ms=timeout_ms
    )
    if current != index:
        raise ToolFailure(
            f"The tab control shows the tab {current} after the call, not "
            f"{index}: its program refused the change."
        )
    return {**result, "changed": True, "way": way}


def register(server: MCPServer, bridge: Bridge) -> None:
    """Adds the tab and header tools to the server."""

    @server.tool(
        description=(
            "Read the tabs of a tab control (window class SysTabControl32), as "
            "in a property sheet. `hwnd` is the handle of the control from "
            "ui_get_window_tree or ui_find_window. The result has `tab_count`, "
            "`selected_index` and `tabs` with `index`, `text` (as stored: an & "
            "marks the mnemonic) and `selected`. `timeout_ms` limits each "
            "message. Windows 9x only."
        ),
        annotations=READ_ONLY,
    )
    async def ui_tab_get(
        hwnd: int, timeout_ms: int = MESSAGE_TIMEOUT_MS
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            hwnd_arg(hwnd)
            return await read_tabs(guest, hwnd, message_timeout(timeout_ms))

        return await bridge.run(
            "ui_tab_get", {"hwnd": hwnd, "timeout_ms": timeout_ms}, body, caps=_CAPS
        )

    @server.tool(
        description=(
            "Show another tab of a tab control (window class SysTabControl32), "
            "by `index` or by `text` (compared without case and without the & "
            "of the mnemonic). `hwnd` is the handle of the tab control. In a "
            "property sheet (a dialog whose tab control has the control id "
            "0x3020) the bridge asks the sheet for the page (PSM_SETCURSEL), "
            "which also builds a page that was not shown yet. Elsewhere it "
            "does what the control does on a click: it asks the parent window "
            "whether the tab that is shown may be left (TCN_SELCHANGING), sets "
            "the tab and tells the parent (TCN_SELCHANGE). When the program "
            "does not let the tab be left, the tool fails and changes nothing. "
            "The result has `changed` (false when the tab was shown already) "
            "and `way` (property sheet, tab control and notices, or none). "
            "The controls of the new page are in the window tree afterwards. "
            "`timeout_ms` limits each message; the first show of a page can "
            "take seconds. Windows 9x only. Needs the write class general."
        ),
        annotations=CHANGES,
    )
    async def ui_tab_select(
        hwnd: int,
        index: int | None = None,
        text: str | None = None,
        timeout_ms: int = SELECT_TIMEOUT_MS,
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            hwnd_arg(hwnd)
            return await select_tab(
                guest, hwnd, index, text, message_timeout(timeout_ms)
            )

        arguments = {
            "hwnd": hwnd,
            "index": index,
            "text": text,
            "timeout_ms": timeout_ms,
        }
        return await bridge.run(
            "ui_tab_select",
            arguments,
            body,
            changes=True,
            write_class=proto.W_GENERAL,
            caps=_CAPS,
        )

    @server.tool(
        description=(
            "Read the items of a header control (window class SysHeader32): the "
            "column titles above a list. `hwnd` is the handle of the header "
            "control; the header of a list view is a child window of the list "
            "view (ui_listview_get returns the columns of a list view "
            "directly). The result has `item_count` and `items` with `index`, "
            "`text` and `width` in pixels. `timeout_ms` limits each message. "
            "Windows 9x only."
        ),
        annotations=READ_ONLY,
    )
    async def ui_header_get(
        hwnd: int, timeout_ms: int = MESSAGE_TIMEOUT_MS
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            hwnd_arg(hwnd)
            limit = message_timeout(timeout_ms)
            ((total, _out),) = await guest.messages(
                [uimsg.msg_send(hwnd, HDM_GETITEMCOUNT)], timeout_ms=limit
            )
            count = 0 if total == 0xFFFFFFFF else min(total, ITEMS_MAX)
            items: list[dict[str, Any]] = []
            if count:
                answers = await guest.messages(
                    [header_item(hwnd, index) for index in range(count)],
                    timeout_ms=limit,
                )
                for index, (result, out) in enumerate(answers):
                    text, text_ok = item_text(
                        out, HDITEMA.size, _HDITEM_PSZTEXT, guest.codec
                    )
                    width = struct.unpack_from("<i", out, 4)[0] if len(out) >= 8 else 0
                    item: dict[str, Any] = {
                        "index": index,
                        "text": text,
                        "width": width,
                    }
                    if not result or not text_ok:
                        item["text_ok"] = False
                    items.append(item)
            return {"hwnd": hwnd, "item_count": count, "items": items}

        return await bridge.run(
            "ui_header_get", {"hwnd": hwnd, "timeout_ms": timeout_ms}, body, caps=_CAPS
        )
