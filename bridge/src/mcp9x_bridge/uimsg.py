"""Payloads of the UI commands (docs/PROTOCOL.md, section UI)."""

from __future__ import annotations

import struct
import zlib
from collections.abc import Sequence

from . import proto
from .text import Cursor, PayloadError, pack_blob, pack_text

WM_USER = 0x0400
# UI_MESSAGES: entries of one request and pointer fields of one buffer.
MESSAGES_MAX = 256
FIXUPS_MAX = 8
# UI_INPUT: events of one request; UI_TYPE_TEXT: bytes of one request.
INPUT_MAX = 256
TYPE_TEXT_MAX = 4096

_NODE_FLAGS = {
    proto.UI_NODE_VISIBLE: "visible",
    proto.UI_NODE_ENABLED: "enabled",
    proto.UI_NODE_HUNG: "hung",
    proto.UI_NODE_TEXT_CUT: "text_cut",
    proto.UI_NODE_MINIMIZED: "minimized",
    proto.UI_NODE_MAXIMIZED: "maximized",
    proto.UI_NODE_MORE: "more_children",
}
_MENU_FLAGS = {
    proto.UI_MENU_GRAYED: "grayed",
    proto.UI_MENU_DISABLED: "disabled",
    proto.UI_MENU_CHECKED: "checked",
    proto.UI_MENU_SEPARATOR: "separator",
    proto.UI_MENU_POPUP: "submenu",
    proto.UI_MENU_OWNERDRAW: "owner_drawn",
    proto.UI_MENU_DEFAULT: "default",
}
ACTIONS = {
    "foreground": proto.UI_ACT_FOREGROUND,
    "restore": proto.UI_ACT_RESTORE,
    "minimize": proto.UI_ACT_MINIMIZE,
    "maximize": proto.UI_ACT_MAXIMIZE,
    "close": proto.UI_ACT_CLOSE,
}

_TREE_REQUEST = struct.Struct("<IHHIHH")
_ENTRY_HEAD = struct.Struct("<IIIB")
_U32 = struct.Struct("<I")
_U32_2 = struct.Struct("<II")
_U32_3 = struct.Struct("<III")
_INPUT_EVENT = struct.Struct("<BBHII")


# -- UI_WINDOW_TREE ------------------------------------------------------


def pack_window_tree(
    root: int,
    max_depth: int,
    flags: int,
    max_nodes: int,
    max_text: int,
    timeout_ms: int,
    class_filter: str,
    text_filter: str,
    codec: str,
) -> bytes:
    return (
        _TREE_REQUEST.pack(root, max_depth, flags, max_nodes, max_text, timeout_ms)
        + pack_text(class_filter, codec)
        + pack_text(text_filter, codec)
    )


def parse_window_tree(
    payload: bytes, codec: str
) -> tuple[list[dict[str, object]], bool]:
    """Returns the nodes in pre-order and the `truncated` mark.

    Each node has the fields of the protocol plus one boolean per
    `UI_NODE_*` flag; `rect` is [left, top, right, bottom] in screen
    coordinates.
    """
    cursor = Cursor(payload)
    count = cursor.u32()
    truncated = bool(cursor.u8())
    nodes = []
    for _ in range(count):
        hwnd, parent = cursor.u32(), cursor.u32()
        depth, flags = cursor.u16(), cursor.u16()
        style, exstyle, ctrl_id, pid, tid = (cursor.u32() for _ in range(5))
        rect = [cursor.i32() for _ in range(4)]
        node: dict[str, object] = {
            "hwnd": hwnd,
            "parent": parent,
            "depth": depth,
            "class": cursor.text(codec),
            "text": cursor.text(codec),
            "id": ctrl_id,
            "pid": pid,
            "tid": tid,
            "rect": rect,
            "style": style,
            "exstyle": exstyle,
        }
        for bit, name in _NODE_FLAGS.items():
            node[name] = bool(flags & bit)
        nodes.append(node)
    cursor.expect_end()
    return nodes, truncated


# -- UI_GET_TEXT, UI_SET_TEXT --------------------------------------------


def pack_get_text(hwnd: int, timeout_ms: int, max_bytes: int) -> bytes:
    return _U32_3.pack(hwnd, timeout_ms, max_bytes)


def parse_get_text(payload: bytes) -> tuple[int, bytes]:
    """Returns the full length of the text and the bytes that were read."""
    cursor = Cursor(payload)
    full_length = cursor.u32()
    text = cursor.blob()
    cursor.expect_end()
    return full_length, text


def set_text_prefix(hwnd: int, timeout_ms: int) -> bytes:
    """The UI_SET_TEXT request up to the `blob` of the text."""
    return _U32_2.pack(hwnd, timeout_ms)


def pack_set_text(hwnd: int, timeout_ms: int, text: bytes) -> bytes:
    return set_text_prefix(hwnd, timeout_ms) + pack_blob(text)


def parse_u32(payload: bytes) -> int:
    """A response that is one `u32` (UI_SET_TEXT)."""
    cursor = Cursor(payload)
    value = cursor.u32()
    cursor.expect_end()
    return value


# -- UI_MESSAGES ---------------------------------------------------------


def msg_send(hwnd: int, msg: int, wparam: int = 0, lparam: int = 0) -> bytes:
    """An entry that sends a message with a number as lParam."""
    return _ENTRY_HEAD.pack(
        hwnd, msg, wparam & 0xFFFFFFFF, proto.UI_MSG_SEND
    ) + _U32.pack(lparam & 0xFFFFFFFF)


def msg_post(hwnd: int, msg: int, wparam: int = 0, lparam: int = 0) -> bytes:
    """An entry that posts a message with a number as lParam."""
    return _ENTRY_HEAD.pack(
        hwnd, msg, wparam & 0xFFFFFFFF, proto.UI_MSG_POST
    ) + _U32.pack(lparam & 0xFFFFFFFF)


def msg_buffer(
    hwnd: int,
    msg: int,
    wparam: int,
    size: int,
    data: bytes = b"",
    fixups: Sequence[tuple[int, int]] = (),
    out: tuple[int, int] = (0, 0),
    *,
    shared: bool = False,
) -> bytes:
    """An entry whose lParam is the address of a buffer.

    `size` is the size of the buffer and `data` its first bytes. Each pair
    (at, to) of `fixups` makes the 32-bit field at offset `at` hold the
    address of offset `to`. `out` is (offset, length) of the part that the
    response returns. `shared` selects the arena that has one address in
    every process of Windows 9x; without it the buffer is memory of the
    daemon, which fits only messages below WM_USER.
    """
    if not 0 <= size <= proto.UI_MSG_ARENA_SIZE:
        raise PayloadError(f"buffer of {size} bytes exceeds the arena")
    if len(data) > size:
        raise PayloadError(f"{len(data)} bytes of data exceed the buffer of {size}")
    if len(fixups) > FIXUPS_MAX:
        raise PayloadError(f"{len(fixups)} pointer fields exceed {FIXUPS_MAX}")
    for at, to in fixups:
        if at + 4 > size or to > size:
            raise PayloadError(f"pointer field {at} -> {to} is outside the buffer")
    out_off, out_len = out
    if out_off + out_len > size:
        raise PayloadError("the part to return is outside the buffer")
    mode = proto.UI_MSG_SEND_SHARED if shared else proto.UI_MSG_SEND_BUF
    entry = _ENTRY_HEAD.pack(hwnd, msg, wparam & 0xFFFFFFFF, mode)
    entry += struct.pack("<IH", size, len(fixups))
    for at, to in fixups:
        entry += _U32_2.pack(at, to)
    return entry + pack_blob(data) + _U32_2.pack(out_off, out_len)


def pack_messages(entries: Sequence[bytes], timeout_ms: int) -> bytes:
    if not 1 <= len(entries) <= MESSAGES_MAX:
        raise PayloadError(
            f"a list of {len(entries)} messages; 1 to {MESSAGES_MAX} fit"
        )
    return struct.pack("<IH", timeout_ms, len(entries)) + b"".join(entries)


def parse_messages(payload: bytes) -> tuple[list[tuple[int, bytes]], int]:
    """Returns the results of the entries that ran and the stop status.

    A result is (return value of the message, returned part of the
    buffer). The stop status is OK when every entry ran; otherwise the
    entry after the last result failed with it.
    """
    cursor = Cursor(payload)
    done, stop_status = cursor.u16(), cursor.u16()
    results = []
    for _ in range(done):
        value = cursor.u32()
        results.append((value, cursor.blob()))
    cursor.expect_end()
    return results, stop_status


# -- UI_GET_MENU, UI_INVOKE_MENU -----------------------------------------


def pack_get_menu(
    hwnd: int, which: int, init: bool, max_depth: int, timeout_ms: int
) -> bytes:
    return struct.pack("<IBBHI", hwnd, which, 1 if init else 0, max_depth, timeout_ms)


def split_menu_text(text: str) -> tuple[str, str]:
    """Splits the text of a menu item into label and accelerator.

    The label loses the `&` that marks the mnemonic (`&&` is one `&`); the
    accelerator is the text after the tab.
    """
    label, _, accelerator = text.partition("\t")
    return label.replace("&&", "\x00").replace("&", "").replace(
        "\x00", "&"
    ), accelerator


def parse_get_menu(payload: bytes, codec: str) -> tuple[int, list[dict[str, object]]]:
    """Returns the menu handle and the items in pre-order.

    Each item has depth, position, id, text, label, accelerator, `path`
    (the labels from the first level down to the item) and one boolean per
    `UI_MENU_*` flag.
    """
    cursor = Cursor(payload)
    hmenu = cursor.u32()
    items = []
    trail: list[str] = []
    for _ in range(cursor.u32()):
        depth, position = cursor.u16(), cursor.u16()
        item_id, state = cursor.u32(), cursor.u32()
        text = cursor.text(codec)
        label, accelerator = split_menu_text(text)
        del trail[depth:]
        trail.append(label)
        item: dict[str, object] = {
            "depth": depth,
            "position": position,
            "id": item_id,
            "text": text,
            "label": label,
            "accelerator": accelerator,
            "path": list(trail),
        }
        for bit, name in _MENU_FLAGS.items():
            item[name] = bool(state & bit)
        items.append(item)
    cursor.expect_end()
    return hmenu, items


def menu_state_names(state: int) -> list[str]:
    return [name for bit, name in _MENU_FLAGS.items() if state & bit]


def same_label(label: object, wanted: str) -> bool:
    """Compares two labels without case and without the dots at the end."""
    if not isinstance(label, str):
        return False
    return label.strip().rstrip(".").casefold() == wanted.strip().rstrip(".").casefold()


def match_menu_path(
    items: Sequence[dict[str, object]], path: Sequence[str]
) -> tuple[dict[str, object] | None, int, list[str]]:
    """Follows the labels of `path` through the items of a menu.

    Returns (item, matched, labels). `item` is the item at the end of the
    path, or None. When it is None, `matched` labels of the path were
    found and `labels` are the labels at the level where the next one is
    missing. Labels are compared without case, without `&`, without the
    accelerator and without the dots at the end, so `Save As` finds
    `Save &As...`.
    """

    def under(depth: int) -> list[dict[str, object]]:
        found = []
        for item in items:
            trail = item["path"]
            assert isinstance(trail, list)
            if len(trail) == depth + 1 and all(
                same_label(have, want)
                for have, want in zip(trail[:depth], path[:depth], strict=True)
            ):
                found.append(item)
        return found

    for depth, wanted in enumerate(path):
        level = under(depth)
        hits = [item for item in level if same_label(item["label"], wanted)]
        if not hits:
            return None, depth, [str(item["label"]) for item in level if item["label"]]
        if depth == len(path) - 1:
            return hits[0], len(path), []
    return None, 0, []


def find_menu_item(
    items: Sequence[dict[str, object]], path: Sequence[str]
) -> dict[str, object] | None:
    """Finds a menu item by the labels on the way to it."""
    return match_menu_path(items, path)[0]


def pack_invoke_menu(hwnd: int, item_id: int, which: int, force: bool) -> bytes:
    return struct.pack("<IIBB", hwnd, item_id, which, 1 if force else 0)


def parse_invoke_menu(payload: bytes) -> tuple[bool, int]:
    """Returns whether the message was posted and the state of the item."""
    cursor = Cursor(payload)
    posted, state = cursor.u32(), cursor.u32()
    cursor.expect_end()
    return bool(posted), state


# -- UI_WINDOW_ACTION, UI_CAPTURE ----------------------------------------


def pack_window_action(hwnd: int, action: int) -> bytes:
    return struct.pack("<IB", hwnd, action)


def pack_capture(hwnd: int, client: bool) -> bytes:
    return struct.pack("<IB", hwnd, 1 if client else 0)


def parse_capture(payload: bytes) -> tuple[int, int, bytes]:
    """Returns width, height and the pixels (3 bytes each: blue, green, red).

    Undoes the run-length coding. Raises PayloadError when the data does
    not give exactly width x height pixels.
    """
    cursor = Cursor(payload)
    width, height = cursor.u32(), cursor.u32()
    encoding = cursor.u8()
    if encoding != 1:
        raise PayloadError(f"unknown pixel encoding {encoding}")
    if width == 0 or height == 0:
        # The daemon answers E_BAD_ARGS for an empty area.
        raise PayloadError(f"a picture of {width} x {height} pixels")
    data = cursor.rest()
    pixels = bytearray()
    pos = 0
    while pos < len(data):
        control = data[pos]
        pos += 1
        if control < 128:
            length = 3 * (control + 1)
            pixels += data[pos : pos + length]
        else:
            length = 3
            pixels += data[pos : pos + 3] * (control - 126)
        if pos + length > len(data):
            raise PayloadError("the pixel data ends inside a run")
        pos += length
    if len(pixels) != width * height * 3:
        raise PayloadError(
            f"{len(pixels)} bytes of pixels for {width} x {height} pixels"
        )
    return width, height, bytes(pixels)


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    body = tag + data
    return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))


def bgr_to_png(width: int, height: int, pixels: bytes) -> bytes:
    """Builds a PNG file (8-bit RGB) from rows of blue, green, red bytes."""
    if len(pixels) != width * height * 3:
        raise ValueError("the pixel data does not match the size")
    rgb = bytearray(pixels)
    rgb[0::3], rgb[2::3] = pixels[2::3], pixels[0::3]
    row = width * 3
    raw = b"".join(
        b"\x00" + rgb[start : start + row] for start in range(0, len(rgb), row)
    )
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", header)
        + _png_chunk(b"IDAT", zlib.compress(raw, 6))
        + _png_chunk(b"IEND", b"")
    )


# -- UI_INPUT, UI_TYPE_TEXT ----------------------------------------------


def input_key(
    virtual_key: int, *, up: bool = False, extended: bool = False, scan_code: int = 0
) -> bytes:
    flags = (proto.UI_IN_KEY_UP if up else 0) | (
        proto.UI_IN_KEY_EXTENDED if extended else 0
    )
    return _INPUT_EVENT.pack(proto.UI_IN_KEY, flags, virtual_key, scan_code, 0)


def input_mouse_move(x: int, y: int) -> bytes:
    return _INPUT_EVENT.pack(
        proto.UI_IN_MOUSE_MOVE, 0, 0, x & 0xFFFFFFFF, y & 0xFFFFFFFF
    )


def input_mouse_button(button: int, *, release: bool = False) -> bytes:
    """`button` is 0 for the left, 1 for the right, 2 for the middle button."""
    return _INPUT_EVENT.pack(
        proto.UI_IN_MOUSE_BUTTON, 1 if release else 0, button, 0, 0
    )


def input_delay(milliseconds: int) -> bytes:
    return _INPUT_EVENT.pack(proto.UI_IN_DELAY, 0, 0, milliseconds, 0)


def pack_input(events: Sequence[bytes]) -> bytes:
    if len(events) > INPUT_MAX:
        raise PayloadError(f"{len(events)} input events exceed {INPUT_MAX}")
    return struct.pack("<H", len(events)) + b"".join(events)


def pack_type_text(key_delay_ms: int, text: bytes) -> bytes:
    if len(text) > TYPE_TEXT_MAX:
        raise PayloadError(f"{len(text)} bytes of text exceed {TYPE_TEXT_MAX}")
    return _U32.pack(key_delay_ms) + pack_blob(text)


def parse_type_text(payload: bytes) -> tuple[int, int]:
    """Returns the characters typed as keys and those posted as WM_CHAR."""
    cursor = Cursor(payload)
    typed, posted = cursor.u32(), cursor.u32()
    cursor.expect_end()
    return typed, posted
