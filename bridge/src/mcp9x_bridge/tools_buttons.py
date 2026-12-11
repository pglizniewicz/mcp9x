"""Button tools: ui_button_get and ui_button_set_check.

Their messages are below WM_USER and need no buffer of the shared arena,
so the tools work on every guest.

The kind of a button (push button, check box, radio button, group box) is
read from its window style in the window tree: the low four bits are the
BS_* type. WM_GETDLGCODE is not used for it: that answer has a code for a
push button and one for a radio button but none for a check box, so a
check box could be told only by the absence of the other codes.
"""

from __future__ import annotations

import asyncio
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

WM_GETTEXT = 0x000D
BM_GETCHECK = 0x00F0
BM_GETSTATE = 0x00F2
BM_CLICK = 0x00F5
BST_PUSHED = 0x0004
BST_FOCUS = 0x0008
CHECK_NAMES = {0: "unchecked", 1: "checked", 2: "indeterminate"}
BUTTON_CLASS = "Button"
# The BS_* type of a button: the low four bits of its window style.
BS_TYPEMASK = 0x000F
KINDS = {
    0x0: "push button",  # BS_PUSHBUTTON
    0x1: "default push button",  # BS_DEFPUSHBUTTON
    0x2: "check box",  # BS_CHECKBOX
    0x3: "check box",  # BS_AUTOCHECKBOX
    0x4: "radio button",  # BS_RADIOBUTTON
    0x5: "three-state check box",  # BS_3STATE
    0x6: "three-state check box",  # BS_AUTO3STATE
    0x7: "group box",  # BS_GROUPBOX
    0x8: "owner-drawn button",  # BS_USERBUTTON
    0x9: "radio button",  # BS_AUTORADIOBUTTON
    0xA: "push button",  # BS_PUSHBOX
    0xB: "owner-drawn button",  # BS_OWNERDRAW
}
UNKNOWN_KIND = "unknown"
RADIO = "radio button"
# The kinds that have a check.
CHECKABLE = ("check box", "three-state check box", RADIO)
_TEXT_ROOM = 260
# How often and how long the tool looks for the new state after a click.
_POLLS = 10
_POLL_S = 0.1


def button_kind(node: dict[str, object] | None) -> str:
    """The kind of a button, from its node of the window tree.

    `unknown` for a window that was not found, for a window of another
    class than Button and for a type that the table lacks.
    """
    if node is None or str(node["class"]).casefold() != BUTTON_CLASS.casefold():
        return UNKNOWN_KIND
    style = node["style"]
    assert isinstance(style, int)
    return KINDS.get(style & BS_TYPEMASK, UNKNOWN_KIND)


async def read_check(guest: Guest, hwnd: int, timeout_ms: int) -> int:
    ((check, _out),) = await guest.messages(
        [uimsg.msg_send(hwnd, BM_GETCHECK)], timeout_ms=timeout_ms
    )
    return check


def register(server: MCPServer, bridge: Bridge) -> None:
    """Adds the button tools to the server."""

    @server.tool(
        description=(
            "Read the state of a button, check box or radio button (window "
            "class Button). `hwnd` is the handle of the control from "
            "ui_get_window_tree or ui_find_window. The result has `class`, "
            "`kind` (push button, default push button, check box, three-state "
            "check box, radio button, group box, owner-drawn button; unknown "
            "for a window of another class), `text`, `check` (unchecked, "
            "checked or indeterminate; a push button is always unchecked), "
            "`pushed` and `focused`. `timeout_ms` limits each message."
        ),
        annotations=READ_ONLY,
    )
    async def ui_button_get(
        hwnd: int, timeout_ms: int = MESSAGE_TIMEOUT_MS
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            hwnd_arg(hwnd)
            limit = message_timeout(timeout_ms)
            answers = await guest.messages(
                [
                    uimsg.msg_send(hwnd, BM_GETCHECK),
                    uimsg.msg_send(hwnd, BM_GETSTATE),
                    uimsg.msg_buffer(
                        hwnd, WM_GETTEXT, _TEXT_ROOM, _TEXT_ROOM, out=(0, _TEXT_ROOM)
                    ),
                ],
                timeout_ms=limit,
            )
            node, _parent = await find_window_node(guest, hwnd, limit)
            check, state = answers[0][0], answers[1][0]
            text = answers[2][1].split(b"\x00", 1)[0]
            return {
                "hwnd": hwnd,
                "class": None if node is None else node["class"],
                "kind": button_kind(node),
                "text": decode_text(text, guest.codec),
                "check": CHECK_NAMES.get(check, str(check)),
                "pushed": bool(state & BST_PUSHED),
                "focused": bool(state & BST_FOCUS),
            }

        return await bridge.run(
            "ui_button_get",
            {"hwnd": hwnd, "timeout_ms": timeout_ms},
            body,
            caps=proto.CAP_UI,
        )

    @server.tool(
        description=(
            "Check or uncheck a check box, or select a radio button (window "
            "class Button). `hwnd` is the handle of the control; `checked` is "
            "the wanted state. The bridge first reads the kind of the control "
            "from the window tree and clicks nothing unless it is a check box "
            "or a radio button that is enabled: a push button, a group box, an "
            "owner-drawn button and a window of another class are refused "
            "(ui_click presses a button). When the control has another state "
            "than the wanted one, the bridge clicks it (BM_CLICK, as ui_click "
            "does), so that its program is told as by a click of the user, and "
            "reads the state again; a check box with three states is clicked a "
            "second time when needed. `changed` false means that the control "
            "had the state already. `checked` false is refused for a radio "
            "button: a radio button is unchecked by checking another one of "
            "its group. `timeout_ms` limits each message. Needs the write "
            "class general."
        ),
        annotations=CHANGES,
    )
    async def ui_button_set_check(
        hwnd: int, checked: bool = True, timeout_ms: int = MESSAGE_TIMEOUT_MS
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            hwnd_arg(hwnd)
            limit = message_timeout(timeout_ms)
            wanted = 1 if checked else 0
            # The kind is found before any click: a click on a push button
            # would run its command.
            node, _parent = await find_window_node(guest, hwnd, limit)
            if node is None:
                raise Refusal(
                    f"The window {hwnd} was not found among the windows of the "
                    "guest: it is closed, or it lies more than "
                    f"{NODE_SEARCH_DEPTH} levels below a top-level window. Its "
                    "kind is unknown, so nothing was clicked."
                )
            kind = button_kind(node)
            if kind not in CHECKABLE:
                if str(node["class"]).casefold() != BUTTON_CLASS.casefold():
                    what = f"a window of the class {node['class']!r}"
                elif kind == UNKNOWN_KIND:
                    what = f"a button of an unknown type (style {node['style']:#x})"
                else:
                    what = f"{'an' if kind[0] in 'aeiou' else 'a'} {kind}"
                raise Refusal(
                    f"The control is {what}, not a check box or radio button "
                    "of the class Button: the bridge sets no check there. "
                    "Nothing was clicked. ui_click clicks a button."
                )
            if kind == RADIO and not checked:
                raise Refusal(
                    "A radio button is unchecked by checking another radio "
                    "button of its group: call ui_button_set_check for that "
                    "one. Nothing was clicked."
                )
            if not node["enabled"]:
                raise Refusal(
                    f"The {kind} is disabled: a user cannot click it now. "
                    "Nothing was clicked."
                )
            check = await read_check(guest, hwnd, limit)
            clicks = 0
            while check != wanted and clicks < 2:
                await guest.messages(
                    [uimsg.msg_post(hwnd, BM_CLICK)], timeout_ms=limit, changes=True
                )
                clicks += 1
                before = check
                for _ in range(_POLLS):
                    check = await read_check(guest, hwnd, limit)
                    if check != before:
                        break
                    await asyncio.sleep(_POLL_S)
                if check == before:
                    break
            if check != wanted:
                raise ToolFailure(
                    f"The {kind} got {clicks} click(s) and is "
                    f"{CHECK_NAMES.get(check, check)}, not "
                    f"{'checked' if checked else 'unchecked'}: its program did "
                    "not make the change. A check box that is not automatic "
                    "changes only when its program sets the check."
                )
            return {
                "hwnd": hwnd,
                "kind": kind,
                "check": CHECK_NAMES[check],
                "changed": clicks > 0,
                "clicks": clicks,
            }

        return await bridge.run(
            "ui_button_set_check",
            {"hwnd": hwnd, "checked": checked, "timeout_ms": timeout_ms},
            body,
            changes=True,
            write_class=proto.W_GENERAL,
            caps=proto.CAP_UI,
        )
