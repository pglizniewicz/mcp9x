"""Screen and input tools: ui_capture, ui_send_input and ui_type_text."""

from __future__ import annotations

import json
from typing import Any

from mcp.server.mcpserver import Image, MCPServer
from mcp.types import ImageContent, TextContent

from . import proto, uimsg
from .runtime import DESTRUCTIVE, READ_ONLY, Bridge, Guest, Refusal, in_range, number
from .text import encode_text

# Extra time for the answer of UI_CAPTURE, which can have megabytes.
CAPTURE_EXTRA_MS = 15000
# Longest delay of one event of ui_send_input, as the daemon allows.
DELAY_MAX_MS = 2000
# Longest pause between the keys of ui_type_text, as the daemon allows.
KEY_DELAY_MAX_MS = 500
# Longest time that the pauses of one ui_type_text call may add up to.
TYPE_TIME_MAX_MS = 120000

# Virtual key codes by name. Letters and digits have their ASCII code.
KEYS = {
    "BACKSPACE": 0x08,
    "TAB": 0x09,
    "ENTER": 0x0D,
    "SHIFT": 0x10,
    "CTRL": 0x11,
    "ALT": 0x12,
    "PAUSE": 0x13,
    "CAPSLOCK": 0x14,
    "ESC": 0x1B,
    "SPACE": 0x20,
    "PAGEUP": 0x21,
    "PAGEDOWN": 0x22,
    "END": 0x23,
    "HOME": 0x24,
    "LEFT": 0x25,
    "UP": 0x26,
    "RIGHT": 0x27,
    "DOWN": 0x28,
    "PRINTSCREEN": 0x2C,
    "INSERT": 0x2D,
    "DELETE": 0x2E,
    "WIN": 0x5B,
    "APPS": 0x5D,
    "NUMLOCK": 0x90,
    "SCROLLLOCK": 0x91,
}
KEYS.update({f"F{index}": 0x6F + index for index in range(1, 13)})
KEYS.update({chr(code): code for code in range(ord("0"), ord("9") + 1)})
KEYS.update({chr(code): code for code in range(ord("A"), ord("Z") + 1)})
# Keys of the extended part of the keyboard: their events carry a flag.
EXTENDED_KEYS = frozenset(
    KEYS[name]
    for name in (
        "PAGEUP",
        "PAGEDOWN",
        "END",
        "HOME",
        "LEFT",
        "UP",
        "RIGHT",
        "DOWN",
        "INSERT",
        "DELETE",
        "WIN",
        "APPS",
        "NUMLOCK",
    )
)
BUTTONS = {"left": 0, "right": 1, "middle": 2}
# The fields that an event of each type has, besides `type`.
EVENT_FIELDS = {
    "key": ("key", "action", "extended"),
    "move": ("x", "y"),
    "button": ("button", "action"),
    "delay": ("ms",),
}
# Largest pointer coordinate that the bridge sends. The daemon refuses a
# point outside the screen, whose size the bridge does not know.
COORDINATE_MAX = 32767


def key_code(key: object) -> int:
    """The virtual key code of a key name or number."""
    if isinstance(key, bool) or not isinstance(key, int | str):
        raise Refusal(f"key must be a key name or a virtual key code; it is {key!r}.")
    if isinstance(key, str) and key.strip().upper() in KEYS:
        return KEYS[key.strip().upper()]
    try:
        code = number(key, "key")
    except Refusal:
        raise Refusal(
            f"{key!r} is no key name. Names: letters, digits, F1 to F12, "
            + ", ".join(name for name in KEYS if len(name) > 2 and name[0] != "F")
            + "; or a virtual key code such as '0x0D'."
        ) from None
    return in_range(code, 1, 255, "key")


def _field(event: dict[str, Any], name: str) -> Any:
    value = event.get(name)
    if value is None:
        raise Refusal(f"an event of the type {event['type']!r} needs `{name}`.")
    return value


def _number(event: dict[str, Any], name: str, low: int, high: int) -> int:
    """A field of an event that must be a whole number in a range."""
    value = _field(event, name)
    what = f"`{name}` of a {event['type']} event"
    if isinstance(value, bool) or not isinstance(value, int | str):
        raise Refusal(f"{what} must be a whole number; it is {value!r}.")
    return in_range(number(value, what), low, high, what)


def _action(event: dict[str, Any], default: str, other: tuple[str, str]) -> str:
    """The `action` of a key or button event: the default or one of two."""
    action = event.get("action")
    if action is None:
        return default
    if not isinstance(action, str) or action not in (default, *other):
        raise Refusal(
            f"the action of a {event['type']} event is {default}, {other[0]} "
            f"or {other[1]}; it is {action!r}."
        )
    return action


def build_events(events: list[dict[str, Any]]) -> tuple[list[bytes], int]:
    """Turns the events of ui_send_input into UI_INPUT events.

    Returns the events and the sum of their delays in milliseconds.
    """
    out: list[bytes] = []
    delay_ms = 0
    for event in events:
        kind = event.get("type")
        if not isinstance(kind, str) or kind not in EVENT_FIELDS:
            raise Refusal(
                f"unknown event type {kind!r}: use key, move, button or delay."
            )
        fields = EVENT_FIELDS[kind]
        unknown = [name for name in event if name != "type" and name not in fields]
        if unknown:
            raise Refusal(
                f"an event of the type {kind!r} has no field "
                f"{', '.join(f'`{name}`' for name in unknown)}; its fields are "
                f"{', '.join(fields)}."
                + (
                    " A button event acts at the place of the pointer: put a "
                    "move event before it."
                    if kind == "button"
                    else ""
                )
            )
        if kind == "key":
            code = key_code(_field(event, "key"))
            extended = event.get("extended")
            if extended is None:
                extended = code in EXTENDED_KEYS
            elif not isinstance(extended, bool):
                raise Refusal(
                    f"`extended` of a key event must be true or false; it is "
                    f"{extended!r}."
                )
            action = _action(event, "press", ("down", "up"))
            if action != "up":
                out.append(uimsg.input_key(code, extended=extended))
            if action != "down":
                out.append(uimsg.input_key(code, up=True, extended=extended))
        elif kind == "move":
            x = _number(event, "x", 0, COORDINATE_MAX)
            y = _number(event, "y", 0, COORDINATE_MAX)
            out.append(uimsg.input_mouse_move(x, y))
        elif kind == "button":
            name = event.get("button", "left")
            if not isinstance(name, str) or name not in BUTTONS:
                raise Refusal(f"button must be left, right or middle; it is {name!r}.")
            action = _action(event, "click", ("down", "up"))
            if action != "up":
                out.append(uimsg.input_mouse_button(BUTTONS[name]))
            if action != "down":
                out.append(uimsg.input_mouse_button(BUTTONS[name], release=True))
        else:
            wait = _number(event, "ms", 0, DELAY_MAX_MS)
            delay_ms += wait
            out.append(uimsg.input_delay(wait))
    if not out:
        raise Refusal("events is empty.")
    if len(out) > uimsg.INPUT_MAX:
        raise Refusal(
            f"the events make {len(out)} input events; one call takes at most "
            f"{uimsg.INPUT_MAX} (a key press and a click count as two)."
        )
    return out, delay_ms


def register(server: MCPServer, bridge: Bridge) -> None:
    """Adds the screen and input tools to the server."""

    @server.tool(
        description=(
            "Take a picture of a window of the guest or of its whole screen. "
            "`hwnd` is a window handle from ui_get_window_tree or "
            "ui_find_window; 0 (default) takes the whole screen. `client_area` "
            "true takes the window without its frame, title and menu. The "
            "result is a PNG image, and a text with its width and height in "
            "pixels. The picture shows what is on the screen: a window that is "
            "covered or minimized is not shown as it would look, so bring it "
            "to the foreground first (ui_window_action). To read the text of a "
            "window or of a control, ui_get_text and the control tools are "
            "exact and much cheaper than a picture."
        ),
        annotations=READ_ONLY,
    )
    async def ui_capture(
        hwnd: int = 0, client_area: bool = False
    ) -> list[TextContent | ImageContent]:
        async def body(guest: Guest) -> list[TextContent | ImageContent]:
            in_range(hwnd, 0, 0xFFFFFFFF, "hwnd")
            answer = await guest.request(
                proto.UI_CAPTURE,
                uimsg.pack_capture(hwnd, client_area),
                timeout_ms=guest.deadline(CAPTURE_EXTRA_MS),
            )
            width, height, pixels = uimsg.parse_capture(answer)
            png = uimsg.bgr_to_png(width, height, pixels)
            info = {
                "hwnd": hwnd,
                "client_area": client_area,
                "width": width,
                "height": height,
                "png_bytes": len(png),
            }
            return [
                TextContent(type="text", text=json.dumps(info)),
                Image(data=png, format="png").to_image_content(),
            ]

        return await bridge.run(
            "ui_capture",
            {"hwnd": hwnd, "client_area": client_area},
            body,
            caps=proto.CAP_UI,
            hints={
                proto.E_BAD_ARGS: (
                    "One of three causes: hwnd is not a window (it may be "
                    "closed); the area is empty (the window, or its client "
                    "area, has no width or no height); or the area has more "
                    "than 4096 pixels in a direction."
                ),
                proto.E_TOO_LARGE: (
                    "The picture exceeds the largest response of the daemon. "
                    "Take one window, or its client area, in place of the "
                    "whole screen."
                ),
            },
        )

    @server.tool(
        description=(
            "Play keyboard and mouse events on the guest, as if the user made "
            "them (keybd_event and mouse_event). They go to the window that has "
            "the keyboard focus or lies under the pointer: bring the target to "
            "the foreground first (ui_window_action). `events` is a list of "
            "objects: {type: 'key', key: name or virtual key code, action: "
            "'press' (default, down and up), 'down' or 'up', extended: true or "
            "false (default: as the key needs)}; {type: 'move', x, y} in "
            "screen pixels from 0, 0 at the top left, inside the screen; "
            "{type: 'button', button: 'left' (default), 'right' or 'middle', "
            "action: 'click' (default), 'down' or 'up'}, which acts at the "
            "place of the pointer; {type: 'delay', ms} up to 2000. A field "
            "that the type of the event does not have is refused. Key names: "
            "letters, digits, F1 to F12, ENTER, ESC, TAB, SPACE, BACKSPACE, "
            "DELETE, INSERT, HOME, END, PAGEUP, PAGEDOWN, LEFT, UP, RIGHT, "
            "DOWN, SHIFT, CTRL, ALT, WIN, APPS. A number as `key` is a virtual "
            "key code (13, or the text '0x0D', is ENTER), while the text of one "
            "character names that key: '5' is the digit key 5, not the virtual "
            "key code 5. "
            "For Alt+F4 send ALT down, F4 press, ALT up. One call takes at "
            "most 256 events (a press and a click count as two); the daemon "
            "checks the whole list before it plays the first event, and plays "
            "none when one is wrong. For plain "
            "text use ui_type_text; to set the text of a control or to press a "
            "button, ui_set_text and ui_click do not depend on the focus. "
            "Needs the write class general."
        ),
        annotations=DESTRUCTIVE,
    )
    async def ui_send_input(events: list[dict[str, Any]]) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            built, delay_ms = build_events(events)
            await guest.request(
                proto.UI_INPUT,
                uimsg.pack_input(built),
                timeout_ms=guest.deadline(delay_ms),
                changes=True,
            )
            return {"events": len(built), "delay_ms": delay_ms, "ok": True}

        return await bridge.run(
            "ui_send_input",
            {"events": events},
            body,
            changes=True,
            write_class=proto.W_GENERAL,
            caps=proto.CAP_UI,
            hints={
                proto.E_BAD_ARGS: (
                    "The daemon refused an event; none was played. One cause "
                    "is a move to a point outside the screen: x must be below "
                    "the width and y below the height of the screen, which "
                    "ui_capture with hwnd 0 reports."
                )
            },
        )

    @server.tool(
        description=(
            "Type text on the guest as the keyboard would. The keys go to the "
            "window that has the keyboard focus: bring the target to the "
            "foreground and give the control the focus first (ui_window_action "
            "with foreground, then focus). `text` is encoded in the ANSI code "
            "page of the guest, at most 4096 bytes; a line feed is typed as the "
            "Enter key. `key_delay_ms` is a pause after each key, up to 500. "
            "One text goes one way: when the keyboard layout of the guest has a "
            "key for every character, all are typed as keys (`typed` is the "
            "number of characters, `method` is 'keys'); otherwise all are "
            "posted as WM_CHAR messages to the focus window (`posted`, `method` "
            "'posted'). A posted text is read before keys that the window has "
            "not read yet: after a call that typed keys, wait until the text "
            "has arrived (ui_get_text) before a call that may be posted. To "
            "set the whole text of an edit control, ui_set_text is exact and "
            "does not depend on the focus. Needs the write class general."
        ),
        annotations=DESTRUCTIVE,
    )
    async def ui_type_text(text: str, key_delay_ms: int = 0) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            in_range(key_delay_ms, 0, KEY_DELAY_MAX_MS, "key_delay_ms")
            raw = encode_text(text, guest.codec)
            if not raw:
                raise Refusal("text is empty.")
            if len(raw) > uimsg.TYPE_TEXT_MAX:
                raise Refusal(
                    f"text has {len(raw)} bytes; one call takes at most "
                    f"{uimsg.TYPE_TEXT_MAX}. Send it in parts, and wait between "
                    "the parts until the window shows the text."
                )
            pause = key_delay_ms * len(raw)
            if pause > TYPE_TIME_MAX_MS:
                raise Refusal(
                    f"the pauses add up to {pause} ms; one call takes at most "
                    f"{TYPE_TIME_MAX_MS} ms. Use a shorter text or a shorter "
                    "key_delay_ms."
                )
            answer = await guest.request(
                proto.UI_TYPE_TEXT,
                uimsg.pack_type_text(key_delay_ms, raw),
                timeout_ms=guest.deadline(pause),
                changes=True,
            )
            typed, posted = uimsg.parse_type_text(answer)
            result: dict[str, Any] = {
                "bytes": len(raw),
                "typed": typed,
                "posted": posted,
                "method": "keys" if typed else "posted" if posted else "none",
            }
            if not typed and not posted:
                result["note"] = (
                    "No character arrived: the text has no key in the layout "
                    "and no window has the keyboard focus to post it to."
                )
            return result

        return await bridge.run(
            "ui_type_text",
            {"text": text, "key_delay_ms": key_delay_ms},
            body,
            changes=True,
            write_class=proto.W_GENERAL,
            caps=proto.CAP_UI,
            hints={
                proto.E_BAD_ARGS: (
                    "The daemon refused the text, or no window has the keyboard "
                    "focus to post it to."
                )
            },
        )
