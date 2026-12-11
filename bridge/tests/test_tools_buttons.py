"""The button tools, through an MCP client in process and the fake daemon."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fakewin import Button, Window
from mcp9x_bridge import proto
from mcp9x_bridge.audit import AuditLog
from support import audit_lines, sent, tool_commands, tools_for

if TYPE_CHECKING:
    from pathlib import Path

    from fakeguest import FakeGuest

# BS_* types of the model buttons.
PUSH, DEFAULT_PUSH, CHECK, AUTO_CHECK, AUTO_THREE = 0x0, 0x1, 0x2, 0x3, 0x6
GROUP, AUTO_RADIO, OWNER_DRAWN = 0x7, 0x9, 0xB
# A type that the BS_* table of Windows 9x does not have.
NO_TYPE = 0xC


def dialog(guest: FakeGuest) -> tuple[dict[str, Button], Window]:
    """A dialog with buttons of every kind, and a control of another class."""
    desk = guest.win.desk
    top = Window(
        desk, "#32770", "Options", pid=guest.win.daemon_pid, rect=(100, 100, 400, 300)
    )
    kinds = {
        "box": ("&Word wrap", AUTO_CHECK),
        "three": ("Read-only", AUTO_THREE),
        "manual": ("Manual", CHECK),
        "first": ("Small fonts", AUTO_RADIO),
        "second": ("Large fonts", AUTO_RADIO),
        "group": ("Font size", GROUP),
        "push": ("Apply", PUSH),
        "ok": ("OK", DEFAULT_PUSH),
        "drawn": ("Browse", OWNER_DRAWN),
        "off": ("Hidden files", AUTO_CHECK),
        "odd": ("Odd", NO_TYPE),
    }
    buttons: dict[str, Button] = {}
    for number, (name, (text, kind)) in enumerate(kinds.items()):
        button = Button(desk, "Button", text, parent=top, ctrl_id=101 + number)
        button.kind = kind
        buttons[name] = button
    buttons["three"].check = 1
    buttons["first"].check = 1
    buttons["off"].enabled = False
    label = Window(desk, "Static", "Size:", parent=top, ctrl_id=200)
    return buttons, label


def clicks(buttons: dict[str, Button]) -> dict[str, int]:
    """How many clicks each model button got, without the ones with none."""
    return {name: button.clicks for name, button in buttons.items() if button.clicks}


async def test_button_get_reads_text_kind_and_state(guest: FakeGuest) -> None:
    buttons, static = dialog(guest)
    box, push = buttons["box"], buttons["push"]
    async with tools_for(guest) as tools:
        first = await tools.call("ui_button_get", hwnd=box.hwnd)
        kinds = {
            name: (await tools.call("ui_button_get", hwnd=button.hwnd))["kind"]
            for name, button in buttons.items()
        }
        second = await tools.call("ui_button_get", hwnd=buttons["three"].hwnd)
        label = await tools.call("ui_button_get", hwnd=static.hwnd)
        # The states of BM_GETSTATE: pushed, and the keyboard focus.
        push.pushed = True
        pushed = await tools.call("ui_button_get", hwnd=push.hwnd)
        await tools.call("ui_window_action", hwnd=push.hwnd, action="focus")
        focused = await tools.call("ui_button_get", hwnd=push.hwnd)
        push.pushed = False
        released = await tools.call("ui_button_get", hwnd=push.hwnd)
        buttons["three"].check = 2
        third = await tools.call("ui_button_get", hwnd=buttons["three"].hwnd)
    assert first == {
        "hwnd": box.hwnd,
        "class": "Button",
        "kind": "check box",
        "text": "&Word wrap",
        "check": "unchecked",
        "pushed": False,
        "focused": False,
    }
    assert kinds == {
        "box": "check box",
        "three": "three-state check box",
        "manual": "check box",
        "first": "radio button",
        "second": "radio button",
        "group": "group box",
        "push": "push button",
        "ok": "default push button",
        "drawn": "owner-drawn button",
        "off": "check box",
        "odd": "unknown",
    }
    assert (second["text"], second["check"]) == ("Read-only", "checked")
    assert (label["class"], label["kind"], label["text"]) == (
        "Static",
        "unknown",
        "Size:",
    )
    assert (pushed["check"], pushed["pushed"], pushed["focused"]) == (
        "unchecked",
        True,
        False,
    )
    assert (focused["pushed"], focused["focused"]) == (True, True)
    assert (released["pushed"], released["focused"]) == (False, True)
    assert (third["check"], third["pushed"], third["focused"]) == (
        "indeterminate",
        False,
        False,
    )
    assert clicks(buttons) == {}
    assert guest.win.faults == []


async def test_button_set_check_clicks_until_the_state_is_reached(
    guest: FakeGuest,
) -> None:
    buttons, _static = dialog(guest)
    box, three = buttons["box"], buttons["three"]
    first, second = buttons["first"], buttons["second"]
    async with tools_for(guest) as tools:
        on = await tools.call("ui_button_set_check", hwnd=box.hwnd)
        same = await tools.call("ui_button_set_check", hwnd=box.hwnd, checked=True)
        off = await tools.call("ui_button_set_check", hwnd=box.hwnd, checked=False)
        # checked -> indeterminate -> unchecked takes two clicks.
        two = await tools.call("ui_button_set_check", hwnd=three.hwnd, checked=False)
        radio = await tools.call("ui_button_set_check", hwnd=second.hwnd)
    assert on == {
        "hwnd": box.hwnd,
        "kind": "check box",
        "check": "checked",
        "changed": True,
        "clicks": 1,
    }
    assert (same["check"], same["changed"], same["clicks"]) == ("checked", False, 0)
    assert (off["check"], off["clicks"]) == ("unchecked", 1)
    assert (two["kind"], two["check"], two["clicks"]) == (
        "three-state check box",
        "unchecked",
        2,
    )
    assert (radio["kind"], radio["check"], radio["clicks"]) == (
        "radio button",
        "checked",
        1,
    )
    assert (box.check, three.check, first.check, second.check) == (0, 0, 0, 1)
    assert clicks(buttons) == {"box": 2, "three": 2, "second": 1}
    assert guest.win.faults == []


async def test_button_set_check_clicks_nothing_that_has_no_check(
    guest: FakeGuest, tmp_path: Path
) -> None:
    buttons, static = dialog(guest)
    log = tmp_path / "audit.jsonl"
    async with tools_for(guest, audit=AuditLog(log)) as tools:
        refused = {
            name: await tools.error("ui_button_set_check", hwnd=buttons[name].hwnd)
            for name in ("push", "ok", "group", "drawn", "off", "odd")
        }
        label = await tools.error("ui_button_set_check", hwnd=static.hwnd)
        refused_off = await tools.error(
            "ui_button_set_check", hwnd=buttons["push"].hwnd, checked=False
        )
        radio = await tools.error(
            "ui_button_set_check", hwnd=buttons["first"].hwnd, checked=False
        )
        closed = await tools.error("ui_button_set_check", hwnd=0xFFF1)
    assert "The control is a push button, not a check box" in refused["push"]
    assert "The control is a default push button, not" in refused["ok"]
    assert "The control is a group box, not" in refused["group"]
    assert "The control is an owner-drawn button, not" in refused["drawn"]
    assert "The control is a window of the class 'Static', not" in label
    assert "The check box is disabled" in refused["off"]
    odd_style = buttons["odd"].style()
    assert f"a button of an unknown type (style {odd_style:#x})" in refused["odd"]
    assert "The control is a push button" in refused_off
    assert "A radio button is unchecked by checking another radio button" in radio
    assert "The window 65521 was not found among the windows" in closed
    for text in (*refused.values(), label, refused_off, radio, closed):
        assert "othing was clicked" in text
    # No button got a click, and no message but the reads of the tree went
    # to the guest.
    assert clicks(buttons) == {}
    assert sent(guest, proto.UI_MESSAGES) == 0
    assert buttons["first"].check == 1
    assert {line["status"] for line in audit_lines(log)} == {"refused"}
    assert len(audit_lines(log)) == 10


async def test_button_set_check_reports_a_check_box_that_did_not_change(
    guest: FakeGuest,
) -> None:
    buttons, _static = dialog(guest)
    manual = buttons["manual"]
    async with tools_for(guest) as tools:
        # The program of a check box that is not automatic sets no check.
        stays = await tools.error("ui_button_set_check", hwnd=manual.hwnd)
        manual.on_click = lambda: setattr(manual, "check", 1)
        done = await tools.call("ui_button_set_check", hwnd=manual.hwnd)
    assert "The check box got 1 click(s) and is unchecked, not checked" in stays
    assert (done["check"], done["clicks"]) == ("checked", 1)
    assert manual.clicks == 2


async def test_button_tools_name_a_wrong_hwnd(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        for tool in ("ui_button_get", "ui_button_set_check"):
            for hwnd in (-1, 0, 2**32):
                text = await tools.error(tool, hwnd=hwnd)
                assert f"hwnd must be from 1 to 4294967295; it is {hwnd}" in text
        closed = await tools.error("ui_button_get", hwnd=0xFFF1)
    assert "E_BAD_ARGS" in closed
    assert "The handle is not a window" in closed
    # The six refused calls sent nothing; the last one sent its messages.
    assert tool_commands(guest) == [proto.UI_MESSAGES]


async def test_button_set_check_needs_the_write_class_general(guest: FakeGuest) -> None:
    buttons, _static = dialog(guest)
    box = buttons["box"]
    async with tools_for(guest, write_classes=0) as tools:
        off = await tools.error("ui_button_set_check", hwnd=box.hwnd)
        read = await tools.call("ui_button_get", hwnd=box.hwnd)
    assert "write class general is off" in off
    assert read["check"] == "unchecked"
    assert (box.check, box.clicks) == (0, 0)
