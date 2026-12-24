"""The list of tools of the server: names, annotations and descriptions."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fakeguest import FakeGuest
from mcp import Client
from mcp.types import CallToolResult, TextContent
from mcp9x_bridge import proto, server
from support import config_for

READ_ONLY = {
    "sys_ping",
    "sys_health",
    "sys_info",
    "fs_list",
    "fs_stat",
    "fs_read",
    "fs_drives",
    "reg_list_key",
    "reg_get_value",
    "proc_list",
    "proc_read_memory",
    "ui_get_window_tree",
    "ui_find_window",
    "ui_get_text",
    "ui_get_menu",
    "ui_listview_get",
    "ui_treeview_get",
    "hw_port_read",
    "hw_sector_read",
    "ui_capture",
    "ui_listbox_get",
    "ui_combo_get",
    "ui_tab_get",
    "ui_header_get",
    "ui_toolbar_get",
    "ui_button_get",
    "com_members",
    "com_result",
    "hw_physmem_read",
    "hw_kernmem_read",
    "hw_disk_info",
    "hw_disk_read",
}
# Tools that add or change state without the loss of data.
CHANGES = {
    "fs_mkdir",
    "reg_create_key",
    "ui_listview_select",
    "ui_treeview_expand",
    "ui_treeview_select",
    "hw_volume_lock",
    "hw_volume_unlock",
    "ui_listbox_select",
    "ui_combo_select",
    "ui_tab_select",
    "ui_button_set_check",
    # A property read and a release run code of the server.
    "com_create",
    "com_attach",
    "com_get",
    "com_release",
    "hw_disk_lock",
    "hw_disk_unlock",
}
DESTRUCTIVE = {
    "fs_write",
    "fs_upload",
    # Writes a file of the bridge host; it changes nothing on the guest.
    "fs_download",
    "fs_delete",
    "fs_rmdir",
    "fs_move",
    "reg_set_value",
    "reg_delete_value",
    "reg_delete_key",
    "proc_kill",
    "proc_exec",
    "proc_write_memory",
    "ui_set_text",
    "ui_invoke_menu",
    "ui_window_action",
    "ui_click",
    "ui_send_message",
    "hw_port_write",
    "hw_sector_write",
    "ui_send_input",
    "ui_type_text",
    "sys_reset",
    "ui_toolbar_press",
    "com_call",
    "com_set",
    "hw_physmem_write",
    "hw_io_seq",
    "hw_disk_write",
}
# Tools that are not read-only and check no write class. The daemon
# checks none for COM_RELEASE, and without W_GENERAL no handle exists that
# the tool could take (docs/PROTOCOL.md, "Common rules of the tool
# commands"). fs_download only reads the guest; the file that it writes
# is a file of the bridge host (test_tools_transfer.py).
NO_WRITE_CLASS = {"com_release", "fs_download"}
# Tools that need a write class and the driver of the Full profile. For a
# call that needs the driver the bridge opens the session before it checks
# the class in its configuration (Bridge.run), so these are called on a
# fake daemon whose hello has the capabilities of the driver.
NEEDS_DRIVER = {"hw_physmem_write", "hw_disk_write", "hw_disk_lock", "hw_disk_unlock"}
# hw_io_seq needs the class port only for a list with an 'out' step, and
# the list is no argument that sample_value can fill (test_tools_drv.py).
CLASS_BY_ARGUMENT = {"hw_io_seq"}
DRIVER_CAPS = (
    proto.CAP_VXD_DYNAMIC
    | proto.CAP_HW_PHYSMEM
    | proto.CAP_HW_DISK
    | proto.CAP_HW_IO_SEQ
    | proto.CAP_HARD_RESET
)


async def test_every_tool_has_the_annotations_of_its_kind(guest: FakeGuest) -> None:
    async with Client(server.build_server(config_for(guest))) as mcp_client:
        listing = await mcp_client.list_tools()
    tools = {tool.name: tool for tool in listing.tools}
    assert set(tools) == READ_ONLY | CHANGES | DESTRUCTIVE
    assert len(listing.tools) == len(tools) == 77
    for name, tool in tools.items():
        hints = tool.annotations
        assert hints is not None, name
        assert hints.read_only_hint is (name in READ_ONLY), name
        assert hints.destructive_hint is (name in DESTRUCTIVE), name
        assert hints.open_world_hint is False, name
        wire = tool.model_dump(by_alias=True, exclude_none=True)["annotations"]
        assert wire["readOnlyHint"] is (name in READ_ONLY), name
        assert wire["destructiveHint"] is (name in DESTRUCTIVE), name
        assert tool.description, name
        assert tool.description.isascii(), name
        # A tool that changes the guest names its write class.
        if name in NO_WRITE_CLASS:
            assert "Needs no write class" in tool.description, name
        elif name not in READ_ONLY:
            assert "Needs the write class" in tool.description, name
    # Listing the tools needs no session with the daemon.
    assert guest.connections == 0


async def test_tool_arguments_are_typed(guest: FakeGuest) -> None:
    async with Client(server.build_server(config_for(guest))) as mcp_client:
        listing = await mcp_client.list_tools()
    schemas = {tool.name: tool.input_schema for tool in listing.tools}
    assert schemas["fs_read"]["required"] == ["path"]
    assert schemas["fs_read"]["properties"]["length"]["default"] == 65536
    assert schemas["reg_set_value"]["required"] == ["root", "path", "name", "value"]
    assert schemas["ui_invoke_menu"]["required"] == ["hwnd"]
    assert schemas["ui_treeview_select"]["required"] == ["hwnd", "path"]
    assert schemas["proc_write_memory"]["required"] == ["pid", "address", "data_hex"]
    assert schemas["com_create"]["required"] == ["class_name"]
    assert schemas["com_create"]["properties"]["context"]["default"] == "any"
    # A member is named by `member` or by `dispid`, so neither is required.
    for name in ("com_call", "com_get", "com_release", "com_members"):
        assert schemas[name]["required"] == ["handle"], name
        assert schemas[name]["properties"]["timeout_ms"]["default"] == 0, name
    assert schemas["com_set"]["required"] == ["handle", "args"]
    assert schemas["com_call"]["properties"]["args"]["anyOf"][0] == {
        "items": {},
        "type": "array",
    }
    assert schemas["com_call"]["properties"]["member"]["type"] == "string"
    assert schemas["com_members"]["properties"]["max_items"]["default"] == 1000
    assert "required" not in schemas["com_result"]
    assert schemas["com_result"]["properties"]["call"]["default"] == 0


def sample_value(schema: dict[str, Any]) -> object:
    """A value that the schema of one required argument accepts."""
    samples = {"integer": 1, "string": "x", "boolean": True, "array": []}
    for kind in (schema, *schema.get("anyOf", [])):
        if kind.get("type") in samples:
            return samples[kind["type"]]
    raise AssertionError(f"no sample value for {schema}")


def error_text(result: CallToolResult) -> str:
    assert result.is_error, result.structured_content
    (block,) = result.content
    assert isinstance(block, TextContent)
    return block.text


ALL_CLASSES = (
    proto.W_GENERAL | proto.W_PORT | proto.W_PHYSMEM | proto.W_SECTOR | proto.W_PROCMEM
)


async def refusals(
    guest: FakeGuest, bridge_classes: int, names: set[str], host_dir: Path
) -> dict[str, str]:
    """Calls the tools in `names`; returns the error of each.

    The configuration names `host_dir`, because without the key the
    bridge refuses fs_upload before it checks the write class of the tool.
    """
    config = config_for(guest, write_classes=bridge_classes, host_dir=host_dir)
    texts: dict[str, str] = {}
    async with Client(server.build_server(config)) as mcp_client:
        for tool in (await mcp_client.list_tools()).tools:
            if tool.name not in names:
                continue
            schema = tool.input_schema
            arguments = {
                name: sample_value(schema["properties"][name])
                for name in schema.get("required", [])
            }
            texts[tool.name] = error_text(
                await mcp_client.call_tool(tool.name, arguments)
            )
    return texts


async def test_no_tool_changes_the_guest_without_its_write_class(
    guest: FakeGuest, tmp_path: Path
) -> None:
    # The daemon checks no write class for the UI commands (PLAN.md,
    # section 10, item 17): for those the check of the bridge is the only
    # one, so it is tested for every tool that is not read-only.
    changing = (CHANGES | DESTRUCTIVE) - NO_WRITE_CLASS - CLASS_BY_ARGUMENT
    plain = changing - NEEDS_DRIVER
    assert NEEDS_DRIVER <= changing

    # The classes are off in the configuration of the bridge.
    off_here = await refusals(guest, 0, plain, tmp_path)
    assert set(off_here) == plain
    for name, text in off_here.items():
        assert "is off in the configuration of the bridge" in text, (name, text)
    # Refused before a session was opened.
    assert guest.connections == 0

    # The same for the tools that need the driver, on a guest that has it.
    guest.caps |= DRIVER_CAPS
    off_here = await refusals(guest, 0, NEEDS_DRIVER, tmp_path)
    assert set(off_here) == NEEDS_DRIVER
    for name, text in off_here.items():
        assert "is off in the configuration of the bridge" in text, (name, text)

    # The classes are on in the bridge and off on the daemon.
    guest.write_classes = 0
    off_there = await refusals(guest, ALL_CLASSES, changing, tmp_path)
    assert set(off_there) == changing
    for name, text in off_there.items():
        assert "is off on the daemon" in text, (name, text)
    # The session was opened; no request of a tool was sent.
    assert guest.connections > 0
    assert {cmd for cmd, _req in guest.requests} <= {
        proto.SYS_HELLO,
        proto.SYS_AUTH,
        proto.SYS_SYSINFO,
        proto.SYS_HEALTH,
    }


async def test_com_release_needs_no_write_class(guest: FakeGuest) -> None:
    # The class is off on both sides. The tool is refused for its handle,
    # which the session does not hold, and not for a class.
    guest.write_classes = 0
    config = config_for(guest, write_classes=0)
    async with Client(server.build_server(config)) as mcp_client:
        text = error_text(await mcp_client.call_tool("com_release", {"handle": 1}))
    assert "1 is no handle of the session with the daemon" in text
    assert "write class" not in text
    assert all(cmd < 0x100 for cmd, _req in guest.requests)


async def test_every_tool_refuses_an_unknown_argument(guest: FakeGuest) -> None:
    # server.forbid_unknown_arguments uses internals of the SDK. This test
    # fails when a later SDK ignores what that function sets.
    async with Client(server.build_server(config_for(guest))) as mcp_client:
        listing = await mcp_client.list_tools()
        assert len(listing.tools) == 77
        for tool in listing.tools:
            schema = tool.input_schema
            assert schema["additionalProperties"] is False, tool.name
            arguments = {
                name: sample_value(schema["properties"][name])
                for name in schema.get("required", [])
            }
            arguments["no_such_argument"] = 1
            text = error_text(await mcp_client.call_tool(tool.name, arguments))
            # The unknown argument is the one fault of the call.
            assert "1 validation error" in text, text
            assert "no_such_argument" in text, text
        # A misspelled optional argument of a tool that has other ones.
        misspelled = error_text(
            await mcp_client.call_tool(
                "reg_list_key", {"root": "HKLM", "key": "Software"}
            )
        )
        assert "1 validation error for reg_list_keyArguments\nkey\n" in misspelled
    # No tool ran: no session was opened and no request was sent.
    assert guest.connections == 0
    assert guest.requests == []
