"""The screen and input tools, through an MCP client in process and the
fake daemon."""

from __future__ import annotations

import base64
import json
import struct
import zlib
from typing import TYPE_CHECKING, Any

from fakewin import Window
from mcp.types import ImageContent, TextContent
from mcp9x_bridge import proto
from support import sent, tool_commands, tools_for

if TYPE_CHECKING:
    from fakeguest import FakeGuest
    from mcp.types import CallToolResult

DESKTOP = (0x00, 0x80, 0x80)
FACE = (0xC0, 0xC0, 0xC0)
TITLE = (0x00, 0x00, 0x80)


def picture(
    result: CallToolResult,
) -> tuple[dict[str, Any], list[list[tuple[int, ...]]]]:
    """The text block of ui_capture and the rows of red, green, blue pixels."""
    assert not result.is_error, result.content
    text, image = result.content
    assert isinstance(text, TextContent)
    assert isinstance(image, ImageContent)
    info = json.loads(text.text)
    wire = image.model_dump(by_alias=True)
    assert wire["mimeType"] == "image/png"
    png = base64.b64decode(image.data)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert len(png) == info["png_bytes"]
    width, height, depth, colour = struct.unpack_from(">IIBB", png, 16)
    assert (width, height, depth, colour) == (info["width"], info["height"], 8, 2)
    data = b""
    tags = []
    pos = 8
    while pos < len(png):
        (length,) = struct.unpack_from(">I", png, pos)
        tag = png[pos + 4 : pos + 8]
        body = png[pos + 8 : pos + 8 + length]
        assert len(body) == length, tag
        # The CRC of a chunk covers its tag and its data.
        (crc,) = struct.unpack_from(">I", png, pos + 8 + length)
        assert crc == zlib.crc32(tag + body), tag
        tags.append(tag)
        if tag == b"IDAT":
            data += body
        pos += 12 + length
    assert pos == len(png)
    assert (tags[0], tags[-1]) == (b"IHDR", b"IEND")
    assert set(tags[1:-1]) == {b"IDAT"}
    raw = zlib.decompress(data)
    row = 1 + 3 * width
    assert len(raw) == row * height
    rows = []
    for y in range(height):
        line = raw[y * row : (y + 1) * row]
        assert line[0] == 0
        rows.append([tuple(line[1 + 3 * x : 4 + 3 * x]) for x in range(width)])
    return info, rows


async def notepad(tools: Any) -> tuple[int, int]:
    """Starts the model Notepad; returns its window and its edit control."""
    await tools.call("proc_exec", command="notepad.exe")
    found = await tools.call("ui_find_window", class_name="Notepad")
    hwnd = found["windows"][0]["hwnd"]
    edit = await tools.call("ui_find_window", class_name="Edit", root=hwnd)
    return hwnd, edit["windows"][0]["hwnd"]


async def test_capture_of_the_screen(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        info, rows = picture(await tools.result("ui_capture"))
    assert info == {
        "hwnd": 0,
        "client_area": False,
        "width": 640,
        "height": 480,
        "png_bytes": info["png_bytes"],
    }
    # The first row has unlike pixels (blue x, green 7x, red 0x40).
    assert rows[0][0] == (0x40, 0, 0)
    assert rows[0][300] == (0x40, (300 * 7) % 256, 300 % 256)
    assert rows[0][639] == (0x40, (639 * 7) % 256, 639 % 256)
    assert all(pixel == DESKTOP for pixel in rows[1])
    assert all(pixel == DESKTOP for pixel in rows[479])
    assert tool_commands(guest) == [proto.UI_CAPTURE]


async def test_capture_of_a_window_and_of_its_client_area(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        hwnd, _edit = await notepad(tools)
        node = (await tools.call("ui_find_window", class_name="Notepad"))["windows"][0]
        left, top, right, bottom = node["rect"]
        info, rows = picture(await tools.result("ui_capture", hwnd=hwnd))
        inner, inner_rows = picture(
            await tools.result("ui_capture", hwnd=hwnd, client_area=True)
        )
        closed = await tools.error("ui_capture", hwnd=0xFFF1)
        # A window without an area, and one above 4096 pixels in a direction.
        desk = guest.win.desk
        flat = Window(desk, "Flat", pid=guest.win.daemon_pid, rect=(10, 10, 200, 10))
        wide = Window(desk, "Wide", pid=guest.win.daemon_pid, rect=(0, 0, 4097, 100))
        fits = Window(desk, "Fits", pid=guest.win.daemon_pid, rect=(0, 0, 4096, 30))
        empty = await tools.error("ui_capture", hwnd=flat.hwnd)
        large = await tools.error("ui_capture", hwnd=wide.hwnd)
        most, _rows = picture(await tools.result("ui_capture", hwnd=fits.hwnd))
        wrong = await tools.error("ui_capture", hwnd=-1)
    assert (info["width"], info["height"]) == (right - left, bottom - top)
    assert rows[0][0] == TITLE
    assert rows[22][info["width"] - 1] == TITLE
    assert rows[23][5] == (0x40, 35, 5)
    assert rows[24][0] == FACE
    assert rows[info["height"] - 1][info["width"] - 1] == FACE
    assert (inner["width"], inner["height"]) == (right - left - 8, bottom - top - 27)
    assert inner_rows[0][1] == (0x40, 7, 1)
    assert inner_rows[1][0] == FACE
    for text in (closed, empty, large):
        assert "E_BAD_ARGS" in text
        assert "hwnd is not a window (it may be closed)" in text
        assert "the area is empty" in text
        assert "more than 4096 pixels in a direction" in text
    assert (most["width"], most["height"]) == (4096, 30)
    assert "hwnd must be from 0 to 4294967295; it is -1" in wrong


async def test_send_input_plays_keys_buttons_moves_and_delays(guest: FakeGuest) -> None:
    events = [
        {"type": "move", "x": 100, "y": 200},
        {"type": "button"},
        {"type": "button", "button": "right", "action": "down"},
        {"type": "button", "button": "right", "action": "up"},
        {"type": "delay", "ms": 20},
        {"type": "key", "key": "ALT", "action": "down"},
        {"type": "key", "key": "f4"},
        {"type": "key", "key": "ALT", "action": "up"},
        {"type": "key", "key": "0x0D"},
        {"type": "key", "key": "DELETE", "action": "down"},
        {"type": "key", "key": 65, "action": "up", "extended": True},
        {"type": "key", "key": "DELETE", "action": "up", "extended": False},
        # The text "5" is the digit key; the number 5 is the virtual key 5.
        {"type": "key", "key": "5", "action": "down"},
        {"type": "key", "key": 5, "action": "down"},
        # The corners of the screen of 640 x 480 pixels; numbers as text.
        {"type": "move", "x": 0, "y": 0},
        {"type": "move", "x": "639", "y": "0x1DF"},
        {"type": "delay", "ms": "0"},
    ]
    async with tools_for(guest) as tools:
        done = await tools.call("ui_send_input", events=events)
    assert done == {"events": 20, "delay_ms": 20, "ok": True}
    assert guest.win.input_log == [
        ("move", 100, 200),
        ("button", 0, False),
        ("button", 0, True),
        ("button", 1, False),
        ("button", 1, True),
        ("delay", 20),
        ("key", 0x12, False, False, 0),
        ("key", 0x73, False, False, 0),
        ("key", 0x73, True, False, 0),
        ("key", 0x12, True, False, 0),
        ("key", 0x0D, False, False, 0),
        ("key", 0x0D, True, False, 0),
        # DELETE is a key of the extended part of the keyboard.
        ("key", 0x2E, False, True, 0),
        ("key", 0x41, True, True, 0),
        ("key", 0x2E, True, False, 0),
        ("key", 0x35, False, False, 0),
        ("key", 0x05, False, False, 0),
        ("move", 0, 0),
        ("move", 639, 479),
        ("delay", 0),
    ]
    assert sent(guest, proto.UI_INPUT) == 1


async def test_send_input_checks_the_events_before_sending(guest: FakeGuest) -> None:
    wrong: dict[str, tuple[list[Any], str]] = {
        "empty": ([], "events is empty"),
        "kind": ([{"type": "wheel"}], "unknown event type 'wheel'"),
        "no kind": ([{"key": "A"}], "unknown event type None"),
        "kind list": ([{"type": ["key"]}], "unknown event type ['key']"),
        "key": ([{"type": "key", "key": "FOO"}], "'FOO' is no key name"),
        "no key": ([{"type": "key"}], "an event of the type 'key' needs `key`"),
        "key 0": ([{"type": "key", "key": 0}], "key must be from 1 to 255; it is 0"),
        "key list": (
            [{"type": "key", "key": [65]}],
            "key must be a key name or a virtual key code; it is [65]",
        ),
        "action": (
            [{"type": "key", "key": "A", "action": "hold"}],
            "the action of a key event is press, down or up; it is 'hold'",
        ),
        "click": (
            [{"type": "button", "action": "press"}],
            "the action of a button event is click, down or up; it is 'press'",
        ),
        "button": (
            [{"type": "button", "button": "fourth"}],
            "button must be left, right or middle; it is 'fourth'",
        ),
        "delay": (
            [{"type": "delay", "ms": 2001}],
            "`ms` of a delay event must be from 0 to 2000; it is 2001",
        ),
        "many": ([{"type": "key", "key": "A"}] * 129, "258 input events"),
        # A number that is no whole number, or no number.
        "x text": (
            [{"type": "move", "x": "abc", "y": 1}],
            "`x` of a move event is not a number: 'abc'",
        ),
        "y float": (
            [{"type": "move", "x": 1, "y": 1.5}],
            "`y` of a move event must be a whole number; it is 1.5",
        ),
        "x list": (
            [{"type": "move", "x": [1], "y": 1}],
            "`x` of a move event must be a whole number; it is [1]",
        ),
        "y bool": (
            [{"type": "move", "x": 1, "y": True}],
            "`y` of a move event must be a whole number; it is True",
        ),
        "no y": ([{"type": "move", "x": 1}], "an event of the type 'move' needs `y`"),
        "ms text": (
            [{"type": "delay", "ms": "soon"}],
            "`ms` of a delay event is not a number: 'soon'",
        ),
        "ms float": (
            [{"type": "delay", "ms": 0.5}],
            "`ms` of a delay event must be a whole number; it is 0.5",
        ),
        # A point left of or above the screen.
        "x negative": (
            [{"type": "move", "x": -1, "y": 0}],
            "`x` of a move event must be from 0 to 32767; it is -1",
        ),
        "y negative": (
            [{"type": "move", "x": 0, "y": -32768}],
            "`y` of a move event must be from 0 to 32767; it is -32768",
        ),
        # `extended` is true or false, no text.
        "extended": (
            [{"type": "key", "key": "A", "extended": "false"}],
            "`extended` of a key event must be true or false; it is 'false'",
        ),
        # A field that the type of the event does not have.
        "button place": (
            [{"type": "button", "x": 5, "y": 6}],
            (
                "an event of the type 'button' has no field `x`, `y`; its "
                "fields are button, action. A button event acts at the place "
                "of the pointer"
            ),
        ),
        "key field": (
            [{"type": "key", "key": "A", "ms": 5}],
            (
                "an event of the type 'key' has no field `ms`; its fields are "
                "key, action, extended."
            ),
        ),
        "move field": (
            [{"type": "move", "x": 1, "y": 2, "button": "left"}],
            ("an event of the type 'move' has no field `button`; its fields are x, y."),
        ),
        "delay field": (
            [{"type": "delay", "ms": 5, "key": "A"}],
            "an event of the type 'delay' has no field `key`; its fields are ms.",
        ),
    }
    async with tools_for(guest) as tools:
        for name, (events, text) in wrong.items():
            # A right event before the wrong one is not played either.
            first = [] if name in ("empty", "many") else [{"type": "key", "key": "A"}]
            error = await tools.error("ui_send_input", events=[*first, *events])
            assert text in error, name
        assert tool_commands(guest) == []
        most = await tools.call(
            "ui_send_input", events=[{"type": "key", "key": "A"}] * 128
        )
    assert most["events"] == 256
    assert tool_commands(guest) == [proto.UI_INPUT]


async def test_send_input_plays_nothing_when_a_move_is_outside_the_screen(
    guest: FakeGuest,
) -> None:
    # The screen of the model has 640 x 480 pixels.
    async with tools_for(guest) as tools:
        for x, y in ((640, 0), (0, 480), (32767, 32767)):
            outside = await tools.error(
                "ui_send_input",
                events=[
                    {"type": "key", "key": "A"},
                    {"type": "move", "x": x, "y": y},
                    {"type": "button"},
                ],
            )
            assert "E_BAD_ARGS" in outside
            assert "none was played" in outside
            assert "a move to a point outside the screen" in outside
    # The daemon got the three lists and played no event of them.
    assert sent(guest, proto.UI_INPUT) == 3
    assert guest.win.input_log == []


async def test_type_text_types_keys_into_the_focus_window(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        _hwnd, edit = await notepad(tools)
        await tools.call("ui_window_action", hwnd=edit, action="focus")
        typed = await tools.call(
            "ui_type_text", text="dir c:\\\r\nver\n", key_delay_ms=5
        )
        text = await tools.call("ui_get_text", hwnd=edit)
    # The carriage return before the line feed is skipped.
    assert typed == {"bytes": 13, "typed": 12, "posted": 0, "method": "keys"}
    assert text["text"] == "dir c:\\\r\nver\r\n"
    assert guest.win.typed_log == [("keys", b"dir c:\\\r\nver\n", 5)]


async def test_type_text_posts_a_text_that_the_layout_cannot_type(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest) as tools:
        _hwnd, edit = await notepad(tools)
        await tools.call("ui_window_action", hwnd=edit, action="focus")
        posted = await tools.call("ui_type_text", text="\u017c\u00f3\u0142w 1")
        text = await tools.call("ui_get_text", hwnd=edit)
    assert posted == {"bytes": 6, "typed": 0, "posted": 6, "method": "posted"}
    assert text["text"] == "\u017c\u00f3\u0142w 1"
    assert guest.win.typed_log == [("posted", b"\xbf\xf3\xb3w 1", 0)]


async def test_type_text_without_a_focus_window(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        nothing = await tools.call("ui_type_text", text="\u017c")
    assert (nothing["typed"], nothing["posted"], nothing["method"]) == (0, 0, "none")
    assert "no window has the keyboard focus" in nothing["note"]


async def test_type_text_checks_its_arguments_before_sending(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        empty = await tools.error("ui_type_text", text="")
        long = await tools.error("ui_type_text", text="x" * 4097)
        delay = await tools.error("ui_type_text", text="x", key_delay_ms=501)
        slow = await tools.error("ui_type_text", text="x" * 300, key_delay_ms=500)
        letter = await tools.error("ui_type_text", text="\u4e2d")
    assert "text is empty" in empty
    assert "4097 bytes" in long
    assert "key_delay_ms must be from 0 to 500; it is 501" in delay
    assert "pauses add up to 150000 ms" in slow
    assert "which the code page 1250 of the guest lacks" in letter
    assert tool_commands(guest) == []


async def test_input_tools_need_the_write_class_general(guest: FakeGuest) -> None:
    async with tools_for(guest, write_classes=0) as tools:
        keys = await tools.error("ui_send_input", events=[{"type": "key", "key": "A"}])
        text = await tools.error("ui_type_text", text="x")
        info, _rows = picture(await tools.result("ui_capture"))
    assert "write class general is off" in keys
    assert "write class general is off" in text
    assert info["width"] == 640
    assert tool_commands(guest) == [proto.UI_CAPTURE]
