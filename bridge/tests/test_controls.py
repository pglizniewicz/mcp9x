"""The builders of the control messages, against the comctl32 4.00 layouts.

The offsets are those of LVITEMA (36 bytes), LVCOLUMNA (24) and TVITEMA
(40) in commctrl.h, without the fields that later versions added.
"""

from __future__ import annotations

import struct

from mcp9x_bridge import controls, proto

HWND = 0x0C54


def entry_fields(entry: bytes) -> dict[str, object]:
    """Decodes one UI_MESSAGES entry by the layout of docs/PROTOCOL.md."""
    hwnd, msg, wparam, mode = struct.unpack_from("<IIIB", entry)
    fields: dict[str, object] = {
        "hwnd": hwnd,
        "msg": msg,
        "wparam": wparam,
        "mode": mode,
    }
    if mode in (proto.UI_MSG_SEND, proto.UI_MSG_POST):
        (fields["lparam"],) = struct.unpack_from("<I", entry, 13)
        assert len(entry) == 17
        return fields
    size, nfix = struct.unpack_from("<IH", entry, 13)
    at = 19
    fields["size"] = size
    fields["fix"] = [struct.unpack_from("<II", entry, at + 8 * k) for k in range(nfix)]
    at += 8 * nfix
    (length,) = struct.unpack_from("<I", entry, at)
    fields["data"] = entry[at + 4 : at + 4 + length]
    fields["out"] = struct.unpack_from("<II", entry, at + 4 + length)
    assert len(entry) == at + 4 + length + 8
    return fields


def test_structure_sizes_are_those_of_comctl32_4_00() -> None:
    assert controls.LVITEMA.size == 36
    assert controls.LVCOLUMNA.size == 24
    assert controls.TVITEMA.size == 40


def test_plain_messages() -> None:
    assert entry_fields(controls.lv_item_count(HWND)) == {
        "hwnd": HWND,
        "msg": 0x1004,
        "wparam": 0,
        "mode": proto.UI_MSG_SEND,
        "lparam": 0,
    }
    cases = [
        (controls.lv_selected_count(HWND), 0x1032, 0, 0),
        (controls.header_item_count(HWND), 0x1200, 0, 0),
        (controls.lv_item_state(HWND, 7), 0x102C, 7, 3),
        (controls.lv_ensure_visible(HWND, 7), 0x1013, 7, 0),
        (controls.tv_count(HWND), 0x1105, 0, 0),
        (controls.tv_next_item(HWND, controls.TVGN_ROOT), 0x110A, 0, 0),
        (
            controls.tv_next_item(HWND, controls.TVGN_NEXT, 0xC41F5C),
            0x110A,
            1,
            0xC41F5C,
        ),
        (
            controls.tv_next_item(HWND, controls.TVGN_CHILD, 0xC41F5C),
            0x110A,
            4,
            0xC41F5C,
        ),
        (controls.tv_expand(HWND, 0xC41F5C), 0x1102, 2, 0xC41F5C),
        (controls.tv_expand(HWND, 0xC41F5C, collapse=True), 0x1102, 1, 0xC41F5C),
        (controls.tv_select(HWND, 0xC41F5C), 0x110B, 9, 0xC41F5C),
        (controls.tv_ensure_visible(HWND, 0xC41F5C), 0x1114, 0, 0xC41F5C),
    ]
    for entry, msg, wparam, lparam in cases:
        fields = entry_fields(entry)
        assert (fields["msg"], fields["wparam"], fields["lparam"]) == (
            msg,
            wparam,
            lparam,
        )
        assert fields["mode"] == proto.UI_MSG_SEND
    click = entry_fields(controls.button_click(HWND))
    assert (click["msg"], click["mode"]) == (0x00F5, proto.UI_MSG_POST)


def test_list_view_item_text_request() -> None:
    fields = entry_fields(controls.lv_item_text(HWND, 5, 2))
    assert (fields["msg"], fields["wparam"], fields["mode"]) == (
        0x102D,
        5,
        proto.UI_MSG_SEND_SHARED,
    )
    assert fields["size"] == 40 + 260
    # pszText at offset 20. The same address is kept behind the structure,
    # at offset 36, and the text starts at offset 40: lParam (offset 32) is
    # not used, because a control may store it.
    assert fields["fix"] == [(20, 40), (36, 40)]
    assert fields["out"] == (0, 40 + 260)
    data = fields["data"]
    assert isinstance(data, bytes)
    assert len(data) == 40
    assert data[36:] == bytes(4)
    mask, item, sub, state, state_mask, text, room, image, param = struct.unpack(
        "<IiiIIIiiI", data[:36]
    )
    assert (mask, item, sub, room) == (controls.LVIF_TEXT, 5, 2, 260)
    assert (state, state_mask, text, image, param) == (0, 0, 0, 0, 0)


def test_list_view_item_text_answer() -> None:
    base = 0x81F30000

    def answer(text_pointer: int, text: bytes) -> bytes:
        item = struct.pack("<IiiIIIiiI", 1, 5, 2, 0, 0, text_pointer, 260, 0, 0)
        kept_pointer = struct.pack("<I", base + 40)
        return item + kept_pointer + text.ljust(260, b"\x00")

    assert controls.parse_lv_item_text(
        answer(base + 40, b"\xbf\xf3\xb3w"), "cp1250"
    ) == (
        "żółw",
        True,
    )
    # The control stored a pointer to its own string.
    assert controls.parse_lv_item_text(answer(0x00440010, b""), "cp1250") == ("", False)
    assert controls.parse_lv_item_text(b"", "cp1250") == ("", False)


def test_list_view_column_and_state() -> None:
    fields = entry_fields(controls.lv_column(HWND, 1))
    assert (fields["msg"], fields["wparam"], fields["size"]) == (0x1019, 1, 24 + 260)
    assert fields["fix"] == [(12, 24)]
    data = fields["data"]
    assert isinstance(data, bytes)
    assert struct.unpack("<IiiIii", data) == (
        controls.LVCF_FMT | controls.LVCF_WIDTH | controls.LVCF_TEXT,
        0,
        0,
        0,
        260,
        0,
    )
    out = struct.pack("<IiiIii", 7, 1, 120, 0x81F30018, 260, 0) + b"Data\x00".ljust(260)
    assert controls.parse_lv_column(out, "cp1250") == {
        "text": "Data",
        "width": 120,
        "format": 1,
    }

    fields = entry_fields(controls.lv_set_item_state(HWND, controls.ALL_ITEMS, 0, 3))
    assert (fields["msg"], fields["wparam"], fields["size"]) == (0x102B, 0xFFFFFFFF, 36)
    assert (fields["fix"], fields["out"]) == ([], (0, 0))
    data = fields["data"]
    assert isinstance(data, bytes)
    # state at offset 12, stateMask at offset 16.
    assert struct.unpack_from("<II", data, 12) == (0, 3)
    picked = entry_fields(controls.lv_set_item_state(HWND, 4, 3, 3))["data"]
    assert isinstance(picked, bytes)
    assert struct.unpack_from("<II", picked, 12) == (3, 3)


def test_tree_view_item_request_and_answer() -> None:
    fields = entry_fields(controls.tv_item(HWND, 0x00C41F5C))
    assert (fields["msg"], fields["wparam"], fields["mode"]) == (
        0x110C,
        0,
        proto.UI_MSG_SEND_SHARED,
    )
    assert fields["size"] == 44 + 260
    # pszText at offset 16. The same address is kept behind the structure,
    # at offset 40, and the text starts at offset 44: the tree view of
    # Windows 9x stores lParam (offset 36) also without TVIF_PARAM.
    assert fields["fix"] == [(16, 44), (40, 44)]
    data = fields["data"]
    assert isinstance(data, bytes)
    assert len(data) == 44
    assert data[40:] == bytes(4)
    mask, item, state, state_mask, text, room, _i, _s, children, param = struct.unpack(
        "<IIIIIiiiiI", data[:40]
    )
    assert mask == 0x0001 | 0x0008 | 0x0010 | 0x0040
    assert (item, state, text, room, children, param) == (0x00C41F5C, 0, 0, 260, 0, 0)
    # Without the mask the control returns no state bits.
    assert state_mask == controls.TVIS_SELECTED | controls.TVIS_EXPANDED

    base = 0x81F30000

    def answer(state: int, children: int, pointer: int = base + 44) -> bytes:
        head = struct.pack(
            "<IIIIIiiiiI",
            mask,
            item,
            state,
            state_mask,
            pointer,
            260,
            0,
            0,
            children,
            0,  # lParam, as the control stores it
        )
        kept_pointer = struct.pack("<I", base + 44)
        return head + kept_pointer + b"HKEY_USERS\x00".ljust(260, b"\x00")

    assert controls.parse_tv_item(1, answer(0x22, 1), "cp1250") == {
        "text": "HKEY_USERS",
        "text_ok": True,
        "selected": True,
        "expanded": True,
        "has_children": True,
    }
    plain = controls.parse_tv_item(1, answer(0, 0), "cp1250")
    assert plain is not None
    assert (plain["selected"], plain["expanded"], plain["has_children"]) == (
        False,
        False,
        False,
    )
    kept = controls.parse_tv_item(1, answer(0, 0, 0x00440010), "cp1250")
    assert kept is not None
    assert (kept["text"], kept["text_ok"]) == ("", False)
    assert controls.parse_tv_item(0, answer(0, 0), "cp1250") is None
