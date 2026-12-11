"""Toolbar tools: ui_toolbar_get and ui_toolbar_press.

TBBUTTON (20 bytes, the layout of comctl32 4.00) and the button texts go
through the memory arena that all processes of Windows 9x share, so the
tools need CAP_WIN9X.
"""

from __future__ import annotations

import struct
from typing import Any

from mcp.server.mcpserver import MCPServer

from . import proto, uimsg
from .runtime import (
    DESTRUCTIVE,
    MESSAGE_TIMEOUT_MS,
    READ_ONLY,
    Bridge,
    Guest,
    Refusal,
    message_timeout,
)
from .text import decode_text
from .tools_ui import find_window_node, hwnd_arg

TB_GETBUTTON = 0x0417
TB_BUTTONCOUNT = 0x0418
TB_GETBUTTONTEXTA = 0x042D
WM_COMMAND = 0x0111
TBSTATE_CHECKED = 0x01
TBSTATE_PRESSED = 0x02
TBSTATE_ENABLED = 0x04
TBSTATE_HIDDEN = 0x08
TBSTYLE_SEP = 0x01
TBSTYLE_DROPDOWN = 0x08
# iBitmap, idCommand, fsState, fsStyle, two reserved bytes, dwData, iString
TBBUTTON = struct.Struct("<iiBBHIi")
# Most buttons that one call reads.
BUTTONS_MAX = 256
# Bytes of a button text that are returned.
TEXT_MAX = 260
# The control copies the whole text: the buffer is larger than what is read.
_TEXT_BUFFER = 1024
_CAPS = proto.CAP_UI | proto.CAP_WIN9X


def button_entry(hwnd: int, index: int) -> bytes:
    """TB_GETBUTTON: the control fills a TBBUTTON."""
    return uimsg.msg_buffer(
        hwnd, TB_GETBUTTON, index, TBBUTTON.size, out=(0, TBBUTTON.size), shared=True
    )


def text_entry(hwnd: int, command: int) -> bytes:
    """TB_GETBUTTONTEXTA: the result is the length, 0xFFFFFFFF for no text."""
    return uimsg.msg_buffer(
        hwnd, TB_GETBUTTONTEXTA, command, _TEXT_BUFFER, out=(0, TEXT_MAX), shared=True
    )


def parse_button(index: int, out: bytes) -> dict[str, Any]:
    """The fields of an answered TBBUTTON."""
    _bitmap, command, state, style, _reserved, _data, _string = TBBUTTON.unpack(out)
    return {
        "index": index,
        "id": command,
        "kind": "separator" if style & TBSTYLE_SEP else "button",
        "text": "",
        "enabled": bool(state & TBSTATE_ENABLED),
        "checked": bool(state & TBSTATE_CHECKED),
        "pressed": bool(state & TBSTATE_PRESSED),
        "hidden": bool(state & TBSTATE_HIDDEN),
        "dropdown": bool(style & TBSTYLE_DROPDOWN),
    }


async def read_toolbar(guest: Guest, hwnd: int, timeout_ms: int) -> dict[str, Any]:
    ((total, _out),) = await guest.messages(
        [uimsg.msg_send(hwnd, TB_BUTTONCOUNT)], timeout_ms=timeout_ms
    )
    count = min(total, BUTTONS_MAX)
    buttons: list[dict[str, Any]] = []
    if count:
        answers = await guest.messages(
            [button_entry(hwnd, index) for index in range(count)],
            timeout_ms=timeout_ms,
        )
        buttons = [
            parse_button(index, out)
            for index, (result, out) in enumerate(answers)
            if result and len(out) == TBBUTTON.size
        ]
    named = [button for button in buttons if button["kind"] == "button"]
    if named:
        texts = await guest.messages(
            [text_entry(hwnd, button["id"] & 0xFFFFFFFF) for button in named],
            timeout_ms=timeout_ms,
        )
        for button, (length, out) in zip(named, texts, strict=True):
            if length != 0xFFFFFFFF:
                button["text"] = decode_text(out.split(b"\x00", 1)[0], guest.codec)
    return {"hwnd": hwnd, "button_count": total, "buttons": buttons}


def register(server: MCPServer, bridge: Bridge) -> None:
    """Adds the toolbar tools to the server."""

    @server.tool(
        description=(
            "Read the buttons of a toolbar (window class ToolbarWindow32). "
            "`hwnd` is the handle of the toolbar from ui_get_window_tree or "
            "ui_find_window. The result has `button_count` and `buttons` with "
            "`index`, `id` (the command that the button sends), `kind` (button "
            "or separator), `text` (empty for a button that shows only a "
            "picture), `enabled`, `checked`, `pressed`, `hidden` and "
            "`dropdown`. `timeout_ms` limits each message. Windows 9x only."
        ),
        annotations=READ_ONLY,
    )
    async def ui_toolbar_get(
        hwnd: int, timeout_ms: int = MESSAGE_TIMEOUT_MS
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            hwnd_arg(hwnd)
            return await read_toolbar(guest, hwnd, message_timeout(timeout_ms))

        return await bridge.run(
            "ui_toolbar_get", {"hwnd": hwnd, "timeout_ms": timeout_ms}, body, caps=_CAPS
        )

    @server.tool(
        description=(
            "Press a button of a toolbar (window class ToolbarWindow32): the "
            "bridge posts the command of the button (WM_COMMAND) to the parent "
            "window of the toolbar, as a click does. Name the button by `id` "
            "(from ui_toolbar_get) or by `text` (compared without case and "
            "without the & of the mnemonic); a button that shows only a "
            "picture has no text and is named by `id`. A disabled or hidden "
            "button and a separator are refused. A button with `dropdown` "
            "true opens a menu on a click, which this tool does not do. The "
            "effect depends on "
            "the program: it can delete or change data. `timeout_ms` limits "
            "each message. Windows 9x only. Needs the write class general."
        ),
        annotations=DESTRUCTIVE,
    )
    async def ui_toolbar_press(
        hwnd: int,
        id: int | None = None,
        text: str | None = None,
        timeout_ms: int = MESSAGE_TIMEOUT_MS,
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            hwnd_arg(hwnd)
            if (id is None) == (text is None):
                raise Refusal("Give `id` or `text`, one of them.")
            limit = message_timeout(timeout_ms)
            wanted = ""
            if text is not None:
                wanted = uimsg.split_menu_text(text)[0].casefold()
                if not wanted.strip():
                    # An empty label would match the first button that
                    # shows only a picture.
                    raise Refusal(
                        f"text {text!r} has no label to look for. A button "
                        "without text is named by `id` (ui_toolbar_get lists "
                        "the ids)."
                    )
            listing = await read_toolbar(guest, hwnd, limit)
            buttons = [b for b in listing["buttons"] if b["kind"] == "button"]
            if text is not None:
                found = [
                    button
                    for button in buttons
                    if uimsg.split_menu_text(button["text"])[0].casefold() == wanted
                ]
            else:
                found = [button for button in buttons if button["id"] == id]
            if not found:
                names = ", ".join(
                    f"{button['id']} {button['text']!r}" for button in buttons[:40]
                )
                raise Refusal(
                    f"The toolbar has no such button. Its buttons: {names or 'none'}."
                )
            button = found[0]
            if button["hidden"] or not button["enabled"]:
                raise Refusal(
                    f"The button {button['id']} {button['text']!r} is disabled "
                    "or hidden: the program does not take its command now."
                )
            node, _parent = await find_window_node(guest, hwnd, limit)
            parent = node["parent"] if node is not None else 0
            if not parent:
                raise Refusal(
                    "The parent window of the toolbar was not found, so the "
                    "command has no receiver."
                )
            assert isinstance(parent, int)
            await guest.messages(
                [uimsg.msg_post(parent, WM_COMMAND, button["id"] & 0xFFFF, hwnd)],
                timeout_ms=limit,
                changes=True,
            )
            return {
                "hwnd": hwnd,
                "id": button["id"],
                "text": button["text"],
                "posted": True,
                "parent": parent,
            }

        arguments = {"hwnd": hwnd, "id": id, "text": text, "timeout_ms": timeout_ms}
        return await bridge.run(
            "ui_toolbar_press",
            arguments,
            body,
            changes=True,
            write_class=proto.W_GENERAL,
            caps=_CAPS,
        )
