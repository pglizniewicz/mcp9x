"""Messages of the standard and common controls, as UI_MESSAGES entries.

The structures are the comctl32 4.00 layouts of Windows 95 retail: LVITEMA
is 36 bytes (no iIndent), LVCOLUMNA 24, TVITEMA 40. No message of a later
comctl32 is used.

A message of a common control (at or above WM_USER) that takes a pointer
needs the shared arena, which exists on Windows 9x only (CAP_WIN9X).

A control may answer a text request by storing a pointer to its own
string in pszText and leaving the buffer alone. The builders set a second
pointer field to the address of the text buffer in a field that the
control does not use; when pszText differs from it after the message, the
text is not in the buffer and the item reports `text_ok` False.
"""

from __future__ import annotations

import struct

from .text import decode_text
from .uimsg import msg_buffer, msg_post, msg_send

# Longest text of one item that is read, with its terminating zero byte.
TEXT_MAX = 260

BM_CLICK = 0x00F5
WM_GETTEXT = 0x000D
WM_USER = 0x0400
EM_GETLINE = 0x00C4

# Messages that the daemon refuses on Windows 9x, with the reason.
REFUSED_ON_WIN9X = {
    EM_GETLINE: (
        "EM_GETLINE sent to an edit control of another process ends the "
        "sending process on Windows 9x. Read the text with ui_get_text "
        "(split_lines true)"
    ),
}
# Messages below WM_USER whose buffer in the memory of the daemon was seen
# to work on Windows 95 and 98 SE: WM_GETTEXT, CB_GETLBTEXT, EM_GETRECT.
PRIVATE_BUFFER_VERIFIED = frozenset({WM_GETTEXT, 0x0148, 0x00B2})

# -- list view -----------------------------------------------------------

LVM_GETITEMCOUNT = 0x1004
LVM_GETNEXTITEM = 0x100C
LVM_ENSUREVISIBLE = 0x1013
LVM_GETCOLUMNA = 0x1019
LVM_SETITEMSTATE = 0x102B
LVM_GETITEMSTATE = 0x102C
LVM_GETITEMTEXTA = 0x102D
LVM_GETSELECTEDCOUNT = 0x1032
HDM_GETITEMCOUNT = 0x1200

LVIF_TEXT = 0x0001
LVIF_STATE = 0x0008
LVIS_FOCUSED = 0x0001
LVIS_SELECTED = 0x0002
LVCF_FMT = 0x0001
LVCF_WIDTH = 0x0002
LVCF_TEXT = 0x0004
LVCF_SUBITEM = 0x0008

# mask, iItem, iSubItem, state, stateMask, pszText, cchTextMax, iImage, lParam
LVITEMA = struct.Struct("<IiiIIIiiI")
_LVITEM_PSZTEXT = 20
# A second copy of the text pointer is kept behind the structure, and the
# text follows it: a control may store lParam (offset 32) also when the
# mask has no LVIF_PARAM, as the tree view of Windows 9x does with TVITEMA.
_LVITEM_SPARE = LVITEMA.size
_LVITEM_TEXT = LVITEMA.size + 4
# mask, fmt, cx, pszText, cchTextMax, iSubItem
LVCOLUMNA = struct.Struct("<IiiIii")
_LVCOLUMN_PSZTEXT = 12
ALL_ITEMS = 0xFFFFFFFF


def _zero_terminated(data: bytes) -> bytes:
    end = data.find(b"\x00")
    return data if end < 0 else data[:end]


def lv_item_count(hwnd: int) -> bytes:
    return msg_send(hwnd, LVM_GETITEMCOUNT)


def lv_selected_count(hwnd: int) -> bytes:
    return msg_send(hwnd, LVM_GETSELECTEDCOUNT)


def header_item_count(header_hwnd: int) -> bytes:
    """Number of columns, asked from the SysHeader32 child of a list view."""
    return msg_send(header_hwnd, HDM_GETITEMCOUNT)


def lv_item_state(hwnd: int, item: int) -> bytes:
    """The result of the message has LVIS_FOCUSED and LVIS_SELECTED."""
    return msg_send(hwnd, LVM_GETITEMSTATE, item, LVIS_FOCUSED | LVIS_SELECTED)


def lv_item_text(hwnd: int, item: int, subitem: int, max_text: int = TEXT_MAX) -> bytes:
    """LVM_GETITEMTEXTA: the result is the length; the text is in the buffer."""
    data = LVITEMA.pack(LVIF_TEXT, item, subitem, 0, 0, 0, max_text, 0, 0) + bytes(4)
    return msg_buffer(
        hwnd,
        LVM_GETITEMTEXTA,
        item,
        _LVITEM_TEXT + max_text,
        data,
        fixups=[(_LVITEM_PSZTEXT, _LVITEM_TEXT), (_LVITEM_SPARE, _LVITEM_TEXT)],
        out=(0, _LVITEM_TEXT + max_text),
        shared=True,
    )


def parse_lv_item_text(out: bytes, codec: str) -> tuple[str, bool]:
    """Returns the text and whether it was read from the buffer."""
    if len(out) < _LVITEM_TEXT:
        return "", False
    fields = LVITEMA.unpack_from(out)
    (spare,) = struct.unpack_from("<I", out, _LVITEM_SPARE)
    if fields[5] != spare:
        return "", False
    return decode_text(_zero_terminated(out[_LVITEM_TEXT:]), codec), True


def lv_column(hwnd: int, column: int, max_text: int = TEXT_MAX) -> bytes:
    """LVM_GETCOLUMNA: the result is 0 when the list view has no such column."""
    data = LVCOLUMNA.pack(LVCF_FMT | LVCF_WIDTH | LVCF_TEXT, 0, 0, 0, max_text, 0)
    return msg_buffer(
        hwnd,
        LVM_GETCOLUMNA,
        column,
        LVCOLUMNA.size + max_text,
        data,
        fixups=[(_LVCOLUMN_PSZTEXT, LVCOLUMNA.size)],
        out=(0, LVCOLUMNA.size + max_text),
        shared=True,
    )


def parse_lv_column(out: bytes, codec: str) -> dict[str, object]:
    """Returns text, width and format (the LVCFMT_* value) of a column."""
    _mask, fmt, width, _text, _max, _subitem = LVCOLUMNA.unpack_from(out)
    text = decode_text(_zero_terminated(out[LVCOLUMNA.size :]), codec)
    return {"text": text, "width": width, "format": fmt}


def lv_set_item_state(hwnd: int, item: int, state: int, mask: int) -> bytes:
    """LVM_SETITEMSTATE; `item` ALL_ITEMS changes every item."""
    data = LVITEMA.pack(LVIF_STATE, 0, 0, state, mask, 0, 0, 0, 0)
    return msg_buffer(hwnd, LVM_SETITEMSTATE, item, LVITEMA.size, data, shared=True)


def lv_ensure_visible(hwnd: int, item: int) -> bytes:
    return msg_send(hwnd, LVM_ENSUREVISIBLE, item, 0)


# -- tree view -----------------------------------------------------------

TVM_EXPAND = 0x1102
TVM_GETCOUNT = 0x1105
TVM_GETNEXTITEM = 0x110A
TVM_SELECTITEM = 0x110B
TVM_GETITEMA = 0x110C
TVM_ENSUREVISIBLE = 0x1114

TVGN_ROOT = 0
TVGN_NEXT = 1
TVGN_CHILD = 4
TVGN_CARET = 9
TVE_COLLAPSE = 1
TVE_EXPAND = 2
TVIF_TEXT = 0x0001
TVIF_STATE = 0x0008
TVIF_HANDLE = 0x0010
TVIF_CHILDREN = 0x0040
TVIS_SELECTED = 0x0002
TVIS_EXPANDED = 0x0020

# mask, hItem, state, stateMask, pszText, cchTextMax, iImage, iSelectedImage,
# cChildren, lParam
TVITEMA = struct.Struct("<IIIIIiiiiI")
_TVITEM_PSZTEXT = 16
# The second pointer is behind the structure: the tree view of Windows 95
# and 98 SE stores lParam also when the mask does not ask for it (measured
# with the Registry Editor), so no field of TVITEMA is spare.
_TVITEM_SPARE = TVITEMA.size
_TVITEM_TEXT = TVITEMA.size + 4


def tv_count(hwnd: int) -> bytes:
    return msg_send(hwnd, TVM_GETCOUNT)


def tv_next_item(hwnd: int, relation: int, item: int = 0) -> bytes:
    """TVM_GETNEXTITEM: the result is the handle of the item, 0 for none."""
    return msg_send(hwnd, TVM_GETNEXTITEM, relation, item)


def tv_item(hwnd: int, item: int, max_text: int = TEXT_MAX) -> bytes:
    """TVM_GETITEMA for text, state and the children mark of one item."""
    mask = TVIF_TEXT | TVIF_STATE | TVIF_HANDLE | TVIF_CHILDREN
    state_mask = TVIS_SELECTED | TVIS_EXPANDED
    data = TVITEMA.pack(mask, item, 0, state_mask, 0, max_text, 0, 0, 0, 0) + bytes(4)
    return msg_buffer(
        hwnd,
        TVM_GETITEMA,
        0,
        _TVITEM_TEXT + max_text,
        data,
        fixups=[(_TVITEM_PSZTEXT, _TVITEM_TEXT), (_TVITEM_SPARE, _TVITEM_TEXT)],
        out=(0, _TVITEM_TEXT + max_text),
        shared=True,
    )


def parse_tv_item(result: int, out: bytes, codec: str) -> dict[str, object] | None:
    """Returns text, text_ok, selected, expanded and has_children of an item.

    Returns None when the control did not know the item (the message
    returned 0).
    """
    if result == 0 or len(out) < _TVITEM_TEXT:
        return None
    fields = TVITEMA.unpack_from(out)
    (spare,) = struct.unpack_from("<I", out, _TVITEM_SPARE)
    text_ok = fields[4] == spare
    text = decode_text(_zero_terminated(out[_TVITEM_TEXT:]), codec) if text_ok else ""
    return {
        "text": text,
        "text_ok": text_ok,
        "selected": bool(fields[2] & TVIS_SELECTED),
        "expanded": bool(fields[2] & TVIS_EXPANDED),
        "has_children": fields[8] != 0,
    }


def tv_expand(hwnd: int, item: int, *, collapse: bool = False) -> bytes:
    return msg_send(hwnd, TVM_EXPAND, TVE_COLLAPSE if collapse else TVE_EXPAND, item)


def tv_select(hwnd: int, item: int) -> bytes:
    return msg_send(hwnd, TVM_SELECTITEM, TVGN_CARET, item)


def tv_ensure_visible(hwnd: int, item: int) -> bytes:
    return msg_send(hwnd, TVM_ENSUREVISIBLE, 0, item)


# -- button --------------------------------------------------------------


def button_click(hwnd: int) -> bytes:
    """BM_CLICK, posted: the click runs after the request has returned."""
    return msg_post(hwnd, BM_CLICK)
