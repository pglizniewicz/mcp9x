"""Live tests of the UI commands: through the client of the bridge and
through the MCP tools (ui_*).

The tests start Notepad and the Registry Editor and end them. A test that
needs a window is skipped when the program shows none (Wine without a
display). The menu, list view and tree view tests need Windows 9x.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from mcp9x_bridge import proto, uimsg
from mcp9x_bridge.errors import GuestError

if TYPE_CHECKING:
    from conftest import Guest, GuestRun

TEST_KEY = "Software\\MCP9X-LiveTest"
WM_GETTEXT = 0x000D
WM_GETTEXTLENGTH = 0x000E
EM_GETLINE = 0x00C4
LVM_GETITEMCOUNT = 0x1004
# No window has this handle: handles of Windows are far smaller.
NO_WINDOW = 0xFFFFFFF1


# Command ids of the menu of Notepad and of the system menu. The ids are the
# same on Windows 95 retail, 95 OSR2 (Polish), 98, 98 SE and Me, in English
# and in Polish; the texts of the menus differ by language (measured on those
# five systems of 2026-12-15, docs/TESTING.md).
NOTEPAD_SELECT_ALL = 7
NOTEPAD_TIME_DATE = 12
NOTEPAD_EXIT = 28
NOTEPAD_ABOUT = 11
SC_CLOSE = 61536


def menu_path(items: list[dict[str, object]], command_id: int) -> str:
    """Returns the path of the menu command with this id, in the language of the system."""
    found = [str(i["path"]) for i in items if i.get("id") == command_id]
    assert len(found) == 1, f"menu command {command_id}: {found}"
    return found[0]


def edit_menu_name(items: list[dict[str, object]]) -> str:
    """Returns the name of the second menu ("Edit" in English, "Edycja" in Polish)."""
    return str(next(i for i in items if i["depth"] == 0 and i["position"] == 1)["path"])


async def notepad(guest: Guest) -> tuple[int, int, int]:
    """Starts Notepad; returns its pid, its window and its edit control."""
    pid, hwnd = await guest.start_program("notepad.exe", "Notepad")
    edit = await guest.wait_for(lambda: guest.child(hwnd, "Edit"), 5.0)
    assert edit, "Notepad has no Edit control"
    return pid, hwnd, edit


async def stop_status(guest: Guest, entry: bytes) -> tuple[int, int]:
    """Sends one UI_MESSAGES entry through the client: (done, stop_status)."""
    answer = await guest.client.request(
        proto.UI_MESSAGES, uimsg.pack_messages([entry], 1000)
    )
    results, stop = uimsg.parse_messages(answer)
    return len(results), stop


def test_window_tree_without_a_program(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        tree = await guest.call("ui_get_window_tree", visible_only=False, details=True)
        assert tree["count"] == len(tree["windows"])
        for node in tree["windows"]:
            assert node["hwnd"] > 0
            assert (node["parent"], node["depth"]) == (0, 0)
            assert isinstance(node["class"], str)
            assert len(node["rect"]) == 4
        raw, truncated = uimsg.parse_window_tree(
            await guest.client.request(
                proto.UI_WINDOW_TREE,
                uimsg.pack_window_tree(
                    0, 0, proto.UI_TREE_NO_TEXT, 3, 0, 300, "", "", guest.codec
                ),
            ),
            guest.codec,
        )
        assert len(raw) <= 3
        assert truncated is (tree["count"] > 3)
        assert all(node["text"] == "" for node in raw)

        closed = await guest.error("ui_get_text", hwnd=NO_WINDOW)
        assert "E_BAD_ARGS" in closed
        assert "hwnd is not a window" in closed
        with pytest.raises(GuestError) as bad_root:
            await guest.client.request(
                proto.UI_WINDOW_TREE,
                uimsg.pack_window_tree(NO_WINDOW, 0, 0, 0, 0, 0, "", "", guest.codec),
            )
        assert bad_root.value.status == proto.E_BAD_ARGS
        # An entry for a handle that is no window ends the list; the frame
        # itself has the status OK.
        assert await stop_status(
            guest, uimsg.msg_send(NO_WINDOW, WM_GETTEXTLENGTH)
        ) == (0, proto.E_BAD_ARGS)

    guest_run(scenario)


def test_notepad_is_found_and_its_text_is_read_and_set(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        pid, hwnd, edit = await notepad(guest)
        title = await guest.call("ui_get_text", hwnd=hwnd)
        # The name of the program is the last part of the title in English and Polish.
        name = title["text"].split(" - ")[-1].lower()
        found = await guest.call("ui_find_window", text=name, visible_only=True)
        assert hwnd in [node["hwnd"] for node in found["windows"]]
        node = next(node for node in found["windows"] if node["hwnd"] == hwnd)
        assert (node["class"], node["pid"], node["visible"]) == ("Notepad", pid, True)
        left, top, right, bottom = node["rect"]
        assert right > left
        assert bottom > top
        below = await guest.call("ui_get_window_tree", root=hwnd, max_depth=2)
        assert edit in [child["hwnd"] for child in below["windows"]]

        assert title["text"]
        assert title["length"] == len(title["text"].encode(guest.codec))

        text = "line one\r\nline two ó\r\nline three"
        raw = text.encode(guest.codec)
        done = await guest.call("ui_set_text", hwnd=edit, text=text)
        assert done["bytes"] == len(raw)
        back = await guest.call("ui_get_text", hwnd=edit, split_lines=True)
        assert (back["text"], back["length"], back["truncated"]) == (
            text,
            len(raw),
            False,
        )
        assert back["lines"] == ["line one", "line two ó", "line three"]
        part = await guest.call("ui_get_text", hwnd=edit, max_bytes=8)
        assert (part["text"], part["truncated"]) == ("line one", True)

    guest_run(scenario)


def test_window_messages_with_and_without_a_buffer(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        _pid, _hwnd, edit = await notepad(guest)
        await guest.call("ui_set_text", hwnd=edit, text="abc def")
        length = await guest.call("ui_send_message", hwnd=edit, msg=WM_GETTEXTLENGTH)
        assert length["result"] == 7
        text = await guest.call(
            "ui_send_message",
            hwnd=edit,
            msg="0x000D",
            wparam=32,
            buffer_size=32,
            out_length=8,
        )
        assert (text["result"], bytes.fromhex(text["out_hex"])) == (7, b"abc def\x00")

        # The daemon refuses a private buffer for a message from WM_USER up.
        private = uimsg.msg_buffer(edit, LVM_GETITEMCOUNT, 0, 16)
        assert await stop_status(guest, private) == (0, proto.E_BAD_ARGS)
        shared = uimsg.msg_buffer(edit, LVM_GETITEMCOUNT, 0, 16, shared=True)
        line = uimsg.msg_buffer(edit, EM_GETLINE, 0, 16)
        if guest.win9x:
            # The edit control does not know the list view message.
            assert await stop_status(guest, shared) == (1, proto.OK)
            assert await stop_status(guest, line) == (0, proto.E_UNSUPPORTED)
            refused = await guest.error(
                "ui_send_message", hwnd=edit, msg=EM_GETLINE, buffer_size=16
            )
            assert "EM_GETLINE" in refused
        else:
            assert await stop_status(guest, shared) == (0, proto.E_UNSUPPORTED)
            refused = await guest.error("ui_listview_get", hwnd=edit)
            assert "Windows 9x only" in refused
        still = await guest.call("ui_get_text", hwnd=edit)
        assert still["text"] == "abc def"

    guest_run(scenario)


def test_window_actions_change_the_state_of_the_window(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        _pid, hwnd, _edit = await notepad(guest)

        async def state() -> dict[str, Any]:
            found = await guest.call("ui_find_window", class_name="Notepad")
            return next(node for node in found["windows"] if node["hwnd"] == hwnd)

        async def minimized() -> bool:
            return bool((await state()).get("minimized"))

        async def maximized() -> bool:
            return bool((await state()).get("maximized"))

        async def plain() -> bool:
            node = await state()
            return not node.get("minimized") and not node.get("maximized")

        await guest.call("ui_window_action", hwnd=hwnd, action="minimize")
        assert await guest.wait_for(minimized, 5.0)
        await guest.call("ui_window_action", hwnd=hwnd, action="restore")
        assert await guest.wait_for(plain, 5.0)
        await guest.call("ui_window_action", hwnd=hwnd, action="maximize")
        # Under Wine the window manager of the host decides about the
        # maximized state, so only Windows 9x is checked.
        if guest.win9x:
            assert await guest.wait_for(maximized, 5.0)
        await guest.call("ui_window_action", hwnd=hwnd, action="restore")
        assert await guest.wait_for(plain, 5.0)
        # Windows can refuse to change the foreground window (Wine does,
        # with the error 5); every other answer is a failure.
        front = await guest.mcp_client.call_tool(
            "ui_window_action", {"hwnd": hwnd, "action": "foreground"}
        )
        if front.is_error:
            assert "E_WIN32" in str(front.content)
        unknown = await guest.error("ui_window_action", hwnd=NO_WINDOW, action="close")
        assert "E_BAD_ARGS" in unknown

    guest_run(scenario)


def test_closing_notepad_ends_its_process(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        pid, hwnd, _edit = await notepad(guest)
        # The document is unchanged, so Notepad asks nothing.
        await guest.call("ui_window_action", hwnd=hwnd, action="close")

        async def closed() -> bool:
            return not await guest.alive(pid)

        assert await guest.wait_for(closed, 10.0)

    guest_run(scenario)


def test_notepad_menu_is_read_and_invoked(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        guest.need_win9x("the menu of another process")
        pid, hwnd, edit = await notepad(guest)
        menu = await guest.call("ui_get_menu", hwnd=hwnd)
        items = {item.get("path"): item for item in menu["items"]}
        exit_path = menu_path(menu["items"], NOTEPAD_EXIT)
        top_name = exit_path.split(" > ")[0]
        assert menu["hmenu"]
        assert items[top_name]["kind"] == "submenu"
        assert items[exit_path]["kind"] == "command"
        assert items[exit_path]["id"] > 0
        assert "id" not in items[top_name]
        assert any(item["kind"] == "separator" for item in menu["items"])
        first_level = await guest.call("ui_get_menu", hwnd=hwnd, max_depth=0)
        assert all(item["depth"] == 0 for item in first_level["items"])

        assert (await guest.call("ui_get_text", hwnd=edit))["text"] == ""
        stamp_path = menu_path(menu["items"], NOTEPAD_TIME_DATE)
        # The path is found without regard to case.
        stamped = await guest.call("ui_invoke_menu", hwnd=hwnd, path=stamp_path.lower())
        assert (stamped["path"], stamped["posted"]) == (stamp_path, True)

        async def text() -> str:
            return str((await guest.call("ui_get_text", hwnd=edit))["text"])

        assert await guest.wait_for(text, 5.0), "Time/Date inserted no text"

        missing = await guest.error(
            "ui_invoke_menu", hwnd=hwnd, path=f"{top_name} > No Such Item"
        )
        assert f"has no item 'No Such Item' under {top_name}" in missing
        submenu = await guest.error("ui_invoke_menu", hwnd=hwnd, path=top_name)
        assert "is a submenu" in submenu
        by_id = await guest.call("ui_invoke_menu", hwnd=hwnd, id=NOTEPAD_SELECT_ALL)
        assert by_id["posted"] is True

        # The dialog of Help > About Notepad, closed with its OK button.
        await guest.call(
            "ui_invoke_menu", hwnd=hwnd, path=menu_path(menu["items"], NOTEPAD_ABOUT)
        )

        async def dialog() -> int:
            found = await guest.call("ui_find_window", class_name="#32770")
            owned = [node["hwnd"] for node in found["windows"] if node["pid"] == pid]
            return owned[0] if owned else 0

        about = await guest.wait_for(dialog, 8.0)
        assert about, "the About dialog did not appear"
        buttons = await guest.call(
            "ui_find_window", class_name="Button", root=about, max_depth=2
        )
        ok = next(node for node in buttons["windows"] if node["id"] == 1)
        clicked = await guest.call("ui_click", hwnd=ok["hwnd"])
        assert clicked["posted"] is True

        async def dialog_gone() -> bool:
            return not await dialog()

        assert await guest.wait_for(dialog_gone, 8.0)

    guest_run(scenario)


def test_input_list_with_a_wrong_event_is_refused(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        async def status(*events: bytes) -> int:
            try:
                await guest.client.request(proto.UI_INPUT, uimsg.pack_input(events))
            except GuestError as refused:
                return refused.status
            return proto.OK

        # No screen is 60000 pixels wide or high: such a move is outside it.
        assert await status(uimsg.input_mouse_move(60000, 10)) == proto.E_BAD_ARGS
        assert await status(uimsg.input_mouse_move(10, 60000)) == proto.E_BAD_ARGS
        # One wrong event refuses the list, also behind events that are right.
        wrong_last = (uimsg.input_delay(1), uimsg.input_mouse_move(60000, 60000))
        assert await status(*wrong_last) == proto.E_BAD_ARGS
        assert await status(uimsg.input_key(0)) == proto.E_BAD_ARGS
        assert await status(uimsg.input_delay(2001)) == proto.E_BAD_ARGS
        # A list without a wrong event is played.
        assert await status(uimsg.input_delay(1)) == proto.OK

    guest_run(scenario)


def test_system_menu_of_notepad_has_close(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        guest.need_win9x("the menu of another process")
        _pid, hwnd, _edit = await notepad(guest)
        system = await guest.call("ui_get_menu", hwnd=hwnd, system_menu=True)
        assert SC_CLOSE in [item.get("id") for item in system["items"]]

    guest_run(scenario)


def test_registry_editor_tree_list_and_dialog(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        guest.need_win9x("the tree view and the list view of another process")

        async def remove_key() -> None:
            await guest.mcp_client.call_tool(
                "reg_delete_key", {"root": "HKCU", "path": TEST_KEY, "recursive": True}
            )

        await remove_key()
        guest.later(remove_key)
        await guest.call("reg_create_key", root="HKCU", path=TEST_KEY)
        await guest.call(
            "reg_set_value", root="HKCU", path=TEST_KEY, name="Text", value="hello"
        )
        await guest.call(
            "reg_set_value",
            root="HKCU",
            path=TEST_KEY,
            name="Number",
            value=7,
            type="REG_DWORD",
        )

        pid, hwnd = await guest.start_program("regedit.exe", "RegEdit_RegEdit")
        tree = await guest.wait_for(lambda: guest.child(hwnd, "SysTreeView32"), 5.0)
        values = await guest.wait_for(lambda: guest.child(hwnd, "SysListView32"), 5.0)
        assert tree, "the Registry Editor has no tree view"
        assert values, "the Registry Editor has no list view"

        top = await guest.call("ui_treeview_get", hwnd=tree, max_depth=0)
        root = top["items"][0]["text"]
        assert top["count"] >= 1
        assert top["items"][0]["has_children"] is True
        software = [root, "HKEY_CURRENT_USER", "Software"]
        key_path = [*software, "MCP9X-LiveTest"]

        opened = await guest.call("ui_treeview_expand", hwnd=tree, path=software)
        assert opened["expanded"] is True
        assert "MCP9X-LiveTest" in opened["children"]
        picked = await guest.call("ui_treeview_select", hwnd=tree, path=key_path)
        assert picked["selected"] is True

        async def rows() -> list[list[str]]:
            listing = await guest.call("ui_listview_get", hwnd=values)
            cells = [row["cells"] for row in listing["rows"]]
            return cells if len(cells) >= 3 else []

        # The Registry Editor fills the list up to a second after the selection.
        cells = await guest.wait_for(rows, 8.0)
        assert cells, "the value list did not fill"
        assert ["Text", '"hello"'] in cells
        assert ["Number", "0x00000007 (7)"] in cells
        row = await guest.call("ui_listview_select", hwnd=values, text="Text")
        assert (row["selected_count"], row["focused"]) == (1, True)
        state = await guest.call(
            "ui_listview_get", hwnd=values, first=row["index"], count=1
        )
        assert state["rows"][0]["selected"] is True

        # Edit > Modify exists while the value list has the focus; it is the
        # first command of the second menu in English and Polish.
        before = await guest.call("ui_find_window", class_name="#32770")
        known = {node["hwnd"] for node in before["windows"]}
        focused = await guest.call("ui_get_menu", hwnd=hwnd)
        modify = next(
            i
            for i in focused["items"]
            if (i["depth"], i["position"], i["kind"]) == (1, 0, "command")
            and i["path"].split(" > ")[0] == edit_menu_name(focused["items"])
        )
        await guest.call("ui_invoke_menu", hwnd=hwnd, id=modify["id"])

        async def dialog() -> int:
            found = await guest.call("ui_find_window", class_name="#32770")
            new = [
                node["hwnd"]
                for node in found["windows"]
                if node["pid"] == pid and node["hwnd"] not in known
            ]
            return new[0] if new else 0

        edit_string = await guest.wait_for(dialog, 8.0)
        assert edit_string, "the dialog of Edit > Modify did not appear"
        controls = await guest.call("ui_get_window_tree", root=edit_string, max_depth=1)
        by_id = {(node["class"], node["id"]): node for node in controls["windows"]}
        data = by_id[("Edit", 1001)]
        assert data["text"] == "hello"
        await guest.call("ui_set_text", hwnd=data["hwnd"], text="changed in the dialog")
        await guest.call("ui_click", hwnd=by_id[("Button", 1)]["hwnd"])

        async def changed() -> bool:
            value = await guest.call(
                "reg_get_value", root="HKCU", path=TEST_KEY, name="Text"
            )
            return value["value"] == "changed in the dialog"

        assert await guest.wait_for(changed, 8.0), "the value did not change"

        async def shown() -> bool:
            listing = await guest.call("ui_listview_get", hwnd=values)
            return ["Text", '"changed in the dialog"'] in [
                row["cells"] for row in listing["rows"]
            ]

        assert await guest.wait_for(shown, 8.0)

        # Further checks of the tree and the list, after the main steps.
        listing = await guest.call("ui_listview_get", hwnd=values)
        assert listing["item_count"] == 3
        assert len(listing["columns"]) == 2
        assert all(column["width"] > 0 for column in listing["columns"])
        after = await guest.call("ui_treeview_get", hwnd=tree, path=software)
        chosen = [item["text"] for item in after["items"] if item["selected"]]
        assert chosen == ["MCP9X-LiveTest"]

        listed = await guest.call(
            "ui_treeview_get", hwnd=tree, path=[root, "HKEY_CURRENT_USER"]
        )
        # The registry ignores the case of a key name, and a machine can have
        # the key as SOFTWARE.
        by_text = {item["text"].casefold(): item for item in listed["items"]}
        shown_key = by_text["software"]
        assert shown_key["expanded"] is True
        assert shown_key["path"].casefold() == " > ".join(software).casefold()
        no_item = await guest.error(
            "ui_treeview_expand", hwnd=tree, path=[*software, "MCP9X-None"]
        )
        assert "has no item 'MCP9X-None'" in no_item

        shut = await guest.call(
            "ui_treeview_expand", hwnd=tree, path=software[:2], collapse=True
        )
        assert (shut["changed"], shut["expanded"]) == (True, False)

        await guest.call("ui_window_action", hwnd=hwnd, action="close")

        async def closed() -> bool:
            return not await guest.alive(pid)

        assert await guest.wait_for(closed, 10.0)

    guest_run(scenario)
