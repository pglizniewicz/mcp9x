"""The exit scenarios of phases 2 and 3, through the tools of the bridge.

Each test drives a program of the guest with the MCP tools only: no
screenshot and no synthetic input. The scenarios of phase 2 need a
Windows 9x guest (the common-control tools need its shared arena); on
another daemon they are skipped. They work in the directory C:\\MCP9X
and start HANG32.EXE from it; the fixture `scenario_kit` puts both on a
guest that lacks them (tests/live/conftest.py).

The scenarios of phase 3 are at the end: a COM call that does not
return, and the two ways that the hint of the tool names to make it
return. They need the test servers of the fixture `com_servers`
(tests/live/conftest.py).

    uv run --project bridge pytest tests/live/test_scenarios.py --guest 10.0.9.98
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

import pytest
from conftest import SCENARIO_DIR, seen_in_this_run
from mcp9x_bridge import proto
from mcp9x_bridge.errors import BridgeError
from test_com import FORCED_END_ON_4_10_1998
from test_com_tools import (
    CREATE_MS,
    LOCAL,
    SERVERS,
    as_pid,
    boxes,
    create,
    late_result,
    run_com,
    server_pids,
    value_of,
)

if TYPE_CHECKING:
    from conftest import ComServers, Guest, GuestRun

pytestmark = pytest.mark.usefixtures("scenario_kit")

TEST_KEY = "Software\\MCP9X-Test"
NOTE_PATH = SCENARIO_DIR + "\\SCENARIO.TXT"
NOTE_TEXT = "Written through the bridge.\r\nSecond line: \u00e9\u00f3\u00fc 123\r\n"
# File types that the Explorer of Windows 9x hides by default.
HIDDEN_TYPES = (".sys", ".dll", ".vxd", ".386", ".drv")
# Command ids of the menu of Notepad: the same on the five systems measured on 2026-12-15,
# in English and in Polish (docs/TESTING.md).
NOTEPAD_SAVE_AS = 2
NOTEPAD_EXIT = 28
# The folder that the Explorer scenarios open. The root of C: of Windows Me
# shows a page of the Explorer ("Show Files") instead of a file list.
EXPLORER_DIR = SCENARIO_DIR
# The id of the file name box of the Save As dialog: 1152 on Windows 95 and
# 98 SE, 1148 (inside a ComboBoxEx32) on Windows Me.
FILE_NAME_IDS = (1152, 1148)

Scenario = Callable[["Guest"], Awaitable[None]]


async def attempt(guest: Guest, tool: str, /, **arguments: Any) -> None:
    """Calls a tool whose failure does not matter (cleaning up)."""
    with contextlib.suppress(BridgeError):
        await guest.mcp_client.call_tool(tool, arguments)


async def end_if_left(guest: Guest, pid: int, seconds: float = 5.0) -> None:
    """After a scenario: ends the program that the scenario started, if
    that program has not ended by itself.

    A program whose window has closed can still run for a moment, and
    Windows can give the id of an ended process to another process, so
    proc_kill is called only for a process that proc_list still shows
    after the wait.
    """
    with contextlib.suppress(BridgeError, AssertionError):

        async def gone() -> bool:
            return not await guest.alive(pid)

        if not await guest.wait_for(gone, seconds):
            await guest.mcp_client.call_tool("proc_kill", {"pid": pid})


def run_on_windows_9x(guest_run: GuestRun, scenario: Scenario) -> None:
    """Runs the scenario; skips the test when the daemon is not on Windows 9x."""

    async def body(guest: Guest) -> None:
        guest.need_win9x("a scenario of phase 2")
        await scenario(guest)

    guest_run(body)


async def wait_for(
    probe: Callable[[], Awaitable[Any]], what: str, seconds: float = 10.0
) -> Any:
    """Calls `probe` until its result is true; returns that result."""
    deadline = time.monotonic() + seconds
    while True:
        result = await probe()
        if result:
            return result
        assert time.monotonic() < deadline, f"{what}: not reached in {seconds:g} s"
        await asyncio.sleep(0.25)


async def windows(
    guest: Guest, class_name: str, pid: int | None = None
) -> list[dict[str, Any]]:
    found = await guest.call("ui_find_window", class_name=class_name)
    return [w for w in found["windows"] if pid is None or w["pid"] == pid]


async def children(guest: Guest, hwnd: int, max_depth: int = 1) -> list[dict[str, Any]]:
    tree = await guest.call("ui_get_window_tree", root=hwnd, max_depth=max_depth)
    return tree["windows"]


def control(
    nodes: list[dict[str, Any]], class_name: str, ident: int | None = None
) -> int:
    """The handle of the one control with this class (and control id)."""
    found = [
        node["hwnd"]
        for node in nodes
        if node["class"].lower() == class_name.lower()
        and (ident is None or node["id"] == ident)
    ]
    assert len(found) == 1, (class_name, ident, [(n["class"], n["id"]) for n in nodes])
    return found[0]


async def close_all(guest: Guest, class_name: str) -> None:
    for window in await windows(guest, class_name):
        await attempt(guest, "ui_window_action", hwnd=window["hwnd"], action="close")

    async def gone() -> bool:
        return not await windows(guest, class_name)

    await wait_for(gone, f"windows of class {class_name} closed")


# -- Notepad -----------------------------------------------------------


def test_notepad_text_is_saved_through_the_save_as_dialog(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        await attempt(guest, "fs_delete", path=NOTE_PATH)
        pid = (await guest.call("proc_exec", command="notepad.exe"))["pid"]
        try:
            notepad = (
                await wait_for(lambda: windows(guest, "Notepad", pid), "Notepad window")
            )[0]
            hwnd = notepad["hwnd"]
            edit = control(await children(guest, hwnd), "Edit")
            await guest.call("ui_set_text", hwnd=edit, text=NOTE_TEXT)

            invoked = await guest.call("ui_invoke_menu", hwnd=hwnd, id=NOTEPAD_SAVE_AS)
            assert invoked["posted"] is True
            dialog = (
                await wait_for(lambda: windows(guest, "#32770", pid), "Save As dialog")
            )[0]

            async def dialog_controls() -> list[dict[str, Any]]:
                nodes = await children(guest, dialog["hwnd"], max_depth=4)
                return (
                    nodes
                    if any(
                        n["class"] == "Edit" and n["id"] in FILE_NAME_IDS for n in nodes
                    )
                    else []
                )

            nodes = await wait_for(dialog_controls, "controls of the Save As dialog")
            name_box = next(
                n for n in nodes if n["class"] == "Edit" and n["id"] in FILE_NAME_IDS
            )
            await guest.call("ui_set_text", hwnd=name_box["hwnd"], text=NOTE_PATH)
            await guest.call("ui_click", hwnd=control(nodes, "Button", 1))

            async def dialog_gone() -> bool:
                return not await windows(guest, "#32770", pid)

            await wait_for(dialog_gone, "Save As dialog closed")
            saved = await guest.call("fs_read", path=NOTE_PATH, encoding="text")
            assert saved["text"] == NOTE_TEXT
            assert saved["eof"] is True

            await guest.call("ui_invoke_menu", hwnd=hwnd, id=NOTEPAD_EXIT)

            async def notepad_gone() -> bool:
                return not await windows(guest, "Notepad", pid)

            await wait_for(notepad_gone, "Notepad closed by File > Exit")
        finally:
            await end_if_left(guest, pid)
            await attempt(guest, "fs_delete", path=NOTE_PATH)

    run_on_windows_9x(guest_run, scenario)


# -- Registry Editor ---------------------------------------------------


def shown_data(value: dict[str, Any]) -> str:
    """The text of the Data column of the Registry Editor for a value."""
    if value["type"] == "REG_DWORD":
        return f"0x{value['value']:08x} ({value['value']})"
    return f'"{value["value"]}"'


def test_registry_editor_value_is_changed_through_edit_modify(
    guest_run: GuestRun,
) -> None:
    async def scenario(guest: Guest) -> None:
        await close_all(guest, "RegEdit_RegEdit")
        await attempt(
            guest, "reg_delete_key", root="HKCU", path=TEST_KEY, recursive=True
        )
        await guest.call("reg_create_key", root="HKCU", path=TEST_KEY)
        await guest.call(
            "reg_set_value",
            root="HKCU",
            path=TEST_KEY,
            name="Text",
            value="hello",
            type="REG_SZ",
        )
        await guest.call(
            "reg_set_value",
            root="HKCU",
            path=TEST_KEY,
            name="Number",
            value=7,
            type="REG_DWORD",
        )
        pid = (await guest.call("proc_exec", command="regedit.exe"))["pid"]
        try:
            hwnd = (
                await wait_for(
                    lambda: windows(guest, "RegEdit_RegEdit"), "Regedit window"
                )
            )[0]["hwnd"]
            nodes = await children(guest, hwnd, max_depth=3)
            tree = control(nodes, "SysTreeView32")
            values = control(nodes, "SysListView32")

            # The Registry Editor fills its tree a moment after the window appears.
            async def tree_filled() -> bool:
                return bool((await guest.call("ui_treeview_get", hwnd=tree))["items"])

            await wait_for(tree_filled, "tree of the Registry Editor filled")
            top = await guest.call("ui_treeview_get", hwnd=tree, max_depth=0)
            key_path = [top["items"][0]["text"], "HKEY_CURRENT_USER", "Software"]
            expanded = await guest.call("ui_treeview_expand", hwnd=tree, path=key_path)
            assert "MCP9X-Test" in expanded["children"]
            await guest.call(
                "ui_treeview_select", hwnd=tree, path=[*key_path, "MCP9X-Test"]
            )

            async def value_rows() -> list[dict[str, Any]]:
                listed = await guest.call("ui_listview_get", hwnd=values)
                return listed["rows"] if listed["item_count"] == 3 else []

            rows = await wait_for(value_rows, "value list of the test key")
            shown = {row["cells"][0]: row["cells"][1] for row in rows}
            stored = await guest.call("reg_list_key", root="HKCU", path=TEST_KEY)
            names = {v["name"] for v in stored["values"]}
            assert {v["name"]: shown_data(v) for v in stored["values"]} == {
                name: data for name, data in shown.items() if name in names
            }
            # The default value has no entry in the registry; its row has a
            # name and a text of the language of the system.
            assert len(set(shown) - names) == 1

            await guest.call("ui_listview_select", hwnd=values, text="Text")
            # Edit > Modify is the first command of the second menu; it exists
            # while the value list has the focus.
            menu = await guest.call("ui_get_menu", hwnd=hwnd)
            edit_menu = next(
                i["path"]
                for i in menu["items"]
                if i["depth"] == 0 and i["position"] == 1
            )
            modify = next(
                i
                for i in menu["items"]
                if (i["depth"], i["position"], i["kind"]) == (1, 0, "command")
                and i["path"].split(" > ")[0] == edit_menu
            )
            invoked = await guest.call("ui_invoke_menu", hwnd=hwnd, id=modify["id"])
            assert invoked["posted"] is True
            dialog = (
                await wait_for(
                    lambda: windows(guest, "#32770", pid), "Edit String dialog"
                )
            )[0]
            fields = await children(guest, dialog["hwnd"])
            await guest.call(
                "ui_set_text",
                hwnd=control(fields, "Edit", 1001),
                text="changed through the bridge",
            )
            await guest.call("ui_click", hwnd=control(fields, "Button", 1))

            async def changed() -> bool:
                value = await guest.call(
                    "reg_get_value", root="HKCU", path=TEST_KEY, name="Text"
                )
                return value["value"] == "changed through the bridge"

            await wait_for(changed, "new value in the registry")
            after = await guest.call("ui_listview_get", hwnd=values)
            assert ["Text", '"changed through the bridge"'] in [
                r["cells"] for r in after["rows"]
            ]
            await close_all(guest, "RegEdit_RegEdit")
        finally:
            await end_if_left(guest, pid)
            await attempt(
                guest, "reg_delete_key", root="HKCU", path=TEST_KEY, recursive=True
            )

    run_on_windows_9x(guest_run, scenario)


# -- Explorer ----------------------------------------------------------


async def open_explorer(guest: Guest) -> dict[str, Any]:
    """Opens an Explorer window on EXPLORER_DIR and returns its node."""
    await close_all(guest, "CabinetWClass")
    await guest.call("proc_exec", command=f"explorer.exe {EXPLORER_DIR}")
    return (await wait_for(lambda: windows(guest, "CabinetWClass"), "Explorer window"))[
        0
    ]


async def explorer_names(guest: Guest, hwnd: int) -> list[str]:
    """The names in the list view of an Explorer window, once it is filled."""

    async def list_view() -> list[dict[str, Any]]:
        nodes = await children(guest, hwnd, max_depth=4)
        return [n for n in nodes if n["class"] == "SysListView32"]

    # The first Explorer window after a start of Windows gets its controls
    # some seconds after the window itself.
    listing = (await wait_for(list_view, "list view of the Explorer window", 30.0))[0][
        "hwnd"
    ]
    counts: list[int] = []

    async def filled() -> list[str]:
        listed = await guest.call("ui_listview_get", hwnd=listing, count=1000)
        counts.append(listed["item_count"])
        steady = len(counts) >= 3 and counts[-1] == counts[-2] == counts[-3] > 0
        return [row["cells"][0] for row in listed["rows"]] if steady else []

    return await wait_for(filled, "list view of the Explorer window filled")


def test_explorer_shows_the_entries_that_fs_list_reports(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        window = await open_explorer(guest)
        try:
            shown = [
                name.lower() for name in await explorer_names(guest, window["hwnd"])
            ]
            listed = await guest.call("fs_list", directory=EXPLORER_DIR)
            assert listed["truncated"] is False
            # The Explorer of Windows Me showed TESTSRV.DLL (2026-12-22).
            # What it does with a file of the other four types was not
            # seen.
            hidden = HIDDEN_TYPES
            if guest.system["os_minor"] == 90:
                hidden = tuple(kind for kind in HIDDEN_TYPES if kind != ".dll")
            not_shown = []
            for entry in listed["entries"]:
                name = entry["name"].lower()
                if {"hidden", "system"} & set(entry["attributes"]):
                    continue
                if name.endswith(hidden):
                    continue
                # The Explorer hides the extension of a registered type.
                stem = name.rsplit(".", 1)[0]
                if name in shown:
                    shown.remove(name)
                elif stem in shown:
                    shown.remove(stem)
                else:
                    not_shown.append(entry["name"])
            assert (not_shown, shown) == ([], [])
        finally:
            await close_all(guest, "CabinetWClass")

    run_on_windows_9x(guest_run, scenario)


# The command of File > New > Folder in the menu of the Explorer of Windows
# 95 retail. The Explorer of Windows 98 SE has no window menu to read the
# id from, and it runs the same command when the id is posted to its window.
EXPLORER_NEW_FOLDER = 29281
WM_COMMAND = 0x0111


def test_explorer_makes_a_folder(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        if guest.system["os_minor"] == 90:
            # The id of 95 and 98 SE does nothing in the Explorer of Windows
            # Me (measured: 0x7050 to 0x7055 and 0x7261 to 0x7262 posted to
            # the frame and to the folder view); its id is not known
            # (PLAN.md section 10, item 14).
            pytest.skip("the id of File > New > Folder of Windows Me is not known")
        window = await open_explorer(guest)
        made: set[str] = set()
        try:
            await explorer_names(guest, window["hwnd"])
            before = {
                e["name"]
                for e in (await guest.call("fs_list", directory=EXPLORER_DIR))[
                    "entries"
                ]
            }
            menu = await guest.call("ui_get_menu", hwnd=window["hwnd"])
            if menu["count"]:
                invoked = await guest.call(
                    "ui_invoke_menu", hwnd=window["hwnd"], id=EXPLORER_NEW_FOLDER
                )
                assert invoked["id"] == EXPLORER_NEW_FOLDER
            else:
                # Its menu bar is a toolbar (PLAN.md section 10, item 14).
                invoked = await guest.call(
                    "ui_send_message",
                    hwnd=window["hwnd"],
                    msg=WM_COMMAND,
                    wparam=EXPLORER_NEW_FOLDER,
                    mode="post",
                )
            assert invoked["posted"] is True

            async def new_entries() -> set[str]:
                listed = await guest.call("fs_list", directory=EXPLORER_DIR)
                return {e["name"] for e in listed["entries"]} - before

            made |= await wait_for(new_entries, f"new folder in {EXPLORER_DIR}")
            # The new folder is named "New Folder" in English and "Nowy folder" in
            # Polish.
            assert len(made) == 1
            assert made <= set(await explorer_names(guest, window["hwnd"]))
        finally:
            for name in made:
                await attempt(guest, "fs_rmdir", path=f"{EXPLORER_DIR}\\{name}")
            await close_all(guest, "CabinetWClass")

    run_on_windows_9x(guest_run, scenario)


# -- HANG32 ------------------------------------------------------------


def test_a_window_that_does_not_answer_fails_alone(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        # The window procedure stops returning 2 s after the start, for 12 s.
        started = time.monotonic()
        command = SCENARIO_DIR + "\\HANG32.EXE 2 12"
        pid = (await guest.call("proc_exec", command=command))["pid"]
        try:
            window = (
                await wait_for(lambda: windows(guest, "Hang32", pid), "HANG32 window")
            )[0]
            edit = control(await children(guest, window["hwnd"]), "Edit")
            if time.monotonic() - started < 1.5:
                assert (await guest.call("ui_get_text", hwnd=edit))[
                    "text"
                ] == "edit text"
            await asyncio.sleep(max(0.0, 4.0 - (time.monotonic() - started)))

            began = time.monotonic()
            top = await guest.call("ui_get_window_tree")
            assert time.monotonic() - began < 2.0
            node = next(w for w in top["windows"] if w["hwnd"] == window["hwnd"])
            assert node.get("hung") is True
            assert all(
                w.get("hung") is True for w in await children(guest, window["hwnd"])
            )

            assert "E_TIMEOUT" in await guest.error("ui_get_text", hwnd=edit)
            assert "E_TIMEOUT" in await guest.error("ui_set_text", hwnd=edit, text="x")

            # Everything else works while that window does not answer.
            health = await guest.call("sys_health")
            assert health["state"] == "ok"
            assert health["ui_stalled_flag"] is False
            progman = (await windows(guest, "Progman"))[0]
            assert (await guest.call("ui_get_text", hwnd=progman["hwnd"]))["text"] == (
                "Program Manager"
            )
            assert (await guest.call("fs_list", directory=SCENARIO_DIR))["entries"]
            assert (await guest.call("proc_list"))["count"] > 0
            assert time.monotonic() - started < 13.0, "the checks ran past the hold"

            async def answers_again() -> bool:
                found = await guest.call(
                    "ui_get_window_tree", root=window["hwnd"], max_depth=1
                )
                return not any(w.get("hung") for w in found["windows"])

            await wait_for(answers_again, "HANG32 answers again", 20.0)
            assert (await guest.call("ui_get_text", hwnd=edit))["text"] == "edit text"
            await guest.call("ui_window_action", hwnd=window["hwnd"], action="close")

            async def closed() -> bool:
                return not await windows(guest, "Hang32", pid)

            await wait_for(closed, "HANG32 closed")
        finally:
            await end_if_left(guest, pid)

    run_on_windows_9x(guest_run, scenario)


# -- COM: a call that does not return -----------------------------------
#
# The hint of a com_* tool that returns `pending` names what to do, in
# this order: look at the windows of the guest and close the dialog that
# the call waits for; end the process of a local server that does not
# return; restart Windows for an in-process server that does not return.
# The first two are the scenarios here. The bridge has the request
# timeout that it has without a setting.

IDOK = 1


@SERVERS
def test_a_com_call_that_waits_for_a_dialog_returns_after_a_click_on_its_button(
    guest_run: GuestRun, com_servers: ComServers, server: str
) -> None:
    """The exit scenario of phase 3 (PLAN.md): ShowModal of the test
    object shows a message box and returns when the box is closed. The
    box of the local server belongs to MODALSRV.EXE, that of the
    in-process server to the worker of the daemon.
    """

    async def scenario(guest: Guest) -> None:
        handle = await create(guest, server, timeout_ms=CREATE_MS)
        pid = as_pid(await value_of(guest, "com_get", handle, "ProcessId"))
        began = time.monotonic()
        answer = await guest.call(
            "com_call", handle=handle, member="ShowModal", args=["close me"]
        )
        took = time.monotonic() - began
        assert answer["pending"] is True, answer
        seen_in_this_run(f"com_call returned pending after {took:.1f} s of the host")
        assert "ui_click" in answer["hint"]
        call = answer["call"]

        async def box_of_the_server() -> list[dict[str, Any]]:
            return [box for box in await boxes(guest) if box["pid"] == pid]

        (box,) = await wait_for(box_of_the_server, "the message box of ShowModal")
        button = control(await children(guest, box["hwnd"]), "Button", IDOK)
        clicked = await guest.call("ui_click", hwnd=button)
        assert clicked["posted"] is True
        late = await late_result(guest, call)
        assert (late["state"], late["call"], late["ok"]) == ("this", call, True), late
        assert late["value"] == IDOK, late
        assert not await box_of_the_server()
        # The object is as before the call, and the server of its own
        # process ends with it (run_com waits for that).
        assert await value_of(guest, "com_call", handle, "Counter") == 1
        await guest.call("com_release", handle=handle)

    run_com(guest_run, scenario, proto.DEFAULT_TIMEOUT_MS)


def test_a_local_server_that_does_not_return_is_ended_with_proc_kill(
    guest_run: GuestRun, com_servers: ComServers
) -> None:
    async def scenario(guest: Guest) -> None:
        # Under Wine the class of a server that proc_kill has ended cannot
        # be created for a time (tests/live/test_com.py,
        # test_get_active_attaches_to_a_running_server).
        guest.need_win9x("the HRESULTs are those of the OLE of Windows 9x")
        build = int(guest.system["os_build"]) & 0xFFFF
        if (guest.system["os_minor"], build) == (10, 1998):
            pytest.skip(FORCED_END_ON_4_10_1998)
        handle = await create(guest, LOCAL, timeout_ms=CREATE_MS)
        pid = as_pid(await value_of(guest, "com_get", handle, "ProcessId"))
        answer = await guest.call(
            "com_call", handle=handle, member="Sleep", args=[120000]
        )
        assert answer["pending"] is True, answer
        assert "proc_kill" in answer["hint"]
        # The server is the process that proc_list shows.
        assert await server_pids(guest) == [pid]
        await guest.call("proc_kill", pid=pid)
        # The call returns: within 1 s on Windows 95, 3 to 4 s after the
        # end of the process on Windows 98, 98 SE and Me (docs/TESTING.md,
        # M11).
        late = await late_result(guest, answer["call"])
        assert (late["state"], late["status"], late["ok"]) == (
            "this",
            "E_HRESULT",
            False,
        ), late
        assert late["error"] == {
            "hresult": "0x800706BE",
            "name": "RPC_S_CALL_FAILED",
            "step": "COM_STEP_INVOKE",
        }, late
        assert "The server process ended while the call waited." in late["note"]
        # The handle is still one: a call through it fails at once, and
        # its release does not wait.
        text = await guest.error("com_call", handle=handle, member="Counter")
        assert "HRESULT 0x800706BA (RPC_S_SERVER_UNAVAILABLE)" in text, text
        assert "still needs com_release" in text, text
        await guest.call("com_release", handle=handle)
        assert not await server_pids(guest)
        # A new object starts a new server.
        again = await create(guest, LOCAL, timeout_ms=CREATE_MS)
        assert await value_of(guest, "com_call", again, "Counter") == 1
        await guest.call("com_release", handle=again)

    run_com(guest_run, scenario, proto.DEFAULT_TIMEOUT_MS)
