"""The registry tools, through an MCP client in process and the fake daemon."""

from __future__ import annotations

import pytest
from fakeguest import FakeGuest
from fakewin import HKCU
from mcp9x_bridge import proto
from support import sent, tool_commands, tools_for

VERSION = "Software\\Microsoft\\Windows\\CurrentVersion"
TEST_KEY = "Software\\MCP9X-Test"


async def test_reg_list_key_decodes_the_values_by_type(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        version = await tools.call("reg_list_key", root="HKLM", path=VERSION)
        short = await tools.call("reg_list_key", root="hklm", path=VERSION, max_data=4)
        desktop = await tools.call(
            "reg_list_key", root="HKEY_CURRENT_USER", path="Control Panel\\Desktop"
        )
        root = await tools.call("reg_list_key", root="HKCU")
        one = await tools.call("reg_list_key", root="HKLM", path=VERSION, max_items=1)
        missing = await tools.error("reg_list_key", root="HKLM", path="Software\\None")
    values = {value["name"]: value for value in version["values"]}
    assert version["keys"] == ["App Paths", "Explorer", "Run", "Setup", "Uninstall"]
    assert values["ProductName"] == {
        "name": "ProductName",
        "type": "REG_SZ",
        "size": 21,
        "value": "Microsoft Windows 98",
    }
    assert values["InstallType"]["value"] == 3
    assert values["DigitalProductId"]["value"] == bytes(range(200)).hex()
    cut = {value["name"]: value for value in short["values"]}
    assert cut["ProductName"] == {
        "name": "ProductName",
        "type": "REG_SZ",
        "size": 21,
        "value": "Micr",
        "cut": True,
    }
    assert cut["DigitalProductId"]["value"] == "00010203"
    assert "cut" not in cut["InstallType"]
    assert desktop["values"][0]["value"] == "C:\\WINDOWS\\\u017b\u00f3\u0142w.bmp"
    assert root["keys"] == ["Control Panel", "Software"]
    # The limit holds for the subkeys and for the values separately.
    assert (one["truncated"], one["keys"]) == (True, ["App Paths"])
    assert [value["name"] for value in one["values"]] == ["ProductName"]
    assert "E_WIN32 2 (file or name not found)" in missing


async def test_reg_get_value(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        text = await tools.call(
            "reg_get_value", root="HKLM", path=VERSION, name="systemroot"
        )
        default = await tools.call("reg_get_value", root="HKCR", path=".txt")
        missing = await tools.error(
            "reg_get_value", root="HKLM", path=VERSION, name="X"
        )
    assert text == {
        "root": "HKLM",
        "path": VERSION,
        "name": "systemroot",
        "type": "REG_SZ",
        "size": 11,
        "value": "C:\\WINDOWS",
    }
    assert (default["name"], default["value"]) == ("", "txtfile")
    assert "E_WIN32 2" in missing


@pytest.mark.parametrize(
    ("value_type", "value", "stored_type", "stored"),
    [
        ("REG_SZ", "\u017c\u00f3\u0142w", 1, b"\xbf\xf3\xb3w\x00"),
        ("REG_EXPAND_SZ", "%windir%", 2, b"%windir%\x00"),
        ("REG_DWORD", 0x12345678, 4, b"\x78\x56\x34\x12"),
        ("reg_dword_big_endian", 1, 5, b"\x00\x00\x00\x01"),
        ("REG_MULTI_SZ", ["one", "two"], 7, b"one\x00two\x00\x00"),
        ("REG_BINARY", "01 ff 20", 3, b"\x01\xff\x20"),
    ],
)
async def test_reg_set_value_stores_the_win32_form(
    guest: FakeGuest, value_type: str, value: object, stored_type: int, stored: bytes
) -> None:
    guest.win.registry.create(HKCU, TEST_KEY)
    async with tools_for(guest) as tools:
        done = await tools.call(
            "reg_set_value",
            root="HKCU",
            path=TEST_KEY,
            name="V",
            value=value,
            type=value_type,
        )
        back = await tools.call("reg_get_value", root="HKCU", path=TEST_KEY, name="V")
    key = guest.win.registry.find(HKCU, TEST_KEY)
    assert key.values["V"] == ("V", stored_type, stored)
    assert (done["ok"], done["size"]) == (True, len(stored))
    assert back["value"] == ("01ff20" if value_type == "REG_BINARY" else value)


async def test_reg_set_value_refusals(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        no_key = await tools.error(
            "reg_set_value", root="HKCU", path="Software\\None", name="V", value="x"
        )
        wrong = await tools.error(
            "reg_set_value",
            root="HKCU",
            path="Software",
            name="V",
            value="5",
            type="REG_DWORD",
        )
        kind = await tools.error(
            "reg_set_value",
            root="HKCU",
            path="Software",
            name="V",
            value="x",
            type="REG_QWORD",
        )
        root = await tools.error(
            "reg_set_value", root="HKXX", path="Software", name="V", value="x"
        )
        doubled = await tools.error(
            "reg_get_value", root="HKCU", path="HKEY_CURRENT_USER\\Software"
        )
        big = await tools.error(
            "reg_set_value",
            root="HKCU",
            path="Software",
            name="V",
            value="ab" * 70000,
            type="REG_BINARY",
        )
    assert "E_WIN32 2" in no_key
    assert "create it with reg_create_key" in no_key
    assert "REG_DWORD needs an integer value" in wrong
    assert "unknown registry value type 'REG_QWORD'" in kind
    assert "unknown registry root 'HKXX'" in root
    assert "without the root name" in doubled
    assert "does not fit one request" in big
    # Only the request for the missing key reached the daemon.
    assert tool_commands(guest) == [proto.REG_SET]


async def test_reg_create_and_delete(guest: FakeGuest) -> None:
    registry = guest.win.registry
    async with tools_for(guest) as tools:
        first = await tools.call("reg_create_key", root="HKCU", path=TEST_KEY + "\\Sub")
        second = await tools.call("reg_create_key", root="HKCU", path=TEST_KEY)
        await tools.call(
            "reg_set_value", root="HKCU", path=TEST_KEY, name="A", value="a"
        )
        await tools.call("reg_delete_value", root="HKCU", path=TEST_KEY, name="a")
        gone = await tools.error(
            "reg_delete_value", root="HKCU", path=TEST_KEY, name="A"
        )
        has_subkeys = await tools.error("reg_delete_key", root="HKCU", path=TEST_KEY)
        assert registry.find(HKCU, TEST_KEY + "\\Sub").name == "Sub"
        deleted = await tools.call(
            "reg_delete_key", root="HKCU", path=TEST_KEY, recursive=True
        )
        whole_root = await tools.error("reg_delete_key", root="HKCU", path="")
    assert (first["created"], second["created"]) == (True, False)
    assert "E_WIN32 2" in gone
    assert "pass recursive true" in has_subkeys
    assert deleted["ok"] is True
    assert "MCP9X-TEST" not in registry.find(HKCU, "Software").keys
    assert "must name a key below the root" in whole_root
    assert sent(guest, proto.REG_DELETE_KEY) == 2


async def test_registry_changes_need_the_write_class(guest: FakeGuest) -> None:
    before = guest.win.registry.dump()
    async with tools_for(guest, write_classes=proto.W_PROCMEM) as tools:
        for name, arguments in (
            ("reg_set_value", {"path": "Software", "name": "V", "value": "x"}),
            ("reg_create_key", {"path": "Software\\New"}),
            (
                "reg_delete_value",
                {"path": "Control Panel\\Desktop", "name": "Wallpaper"},
            ),
            ("reg_delete_key", {"path": "Software", "recursive": True}),
        ):
            text = await tools.error(name, root="HKCU", **arguments)
            assert "write class general is off in the configuration" in text
        listing = await tools.call("reg_list_key", root="HKCU", path="Software")
    assert listing["keys"] == ["Microsoft"]
    assert guest.win.registry.dump() == before
    assert tool_commands(guest) == [proto.REG_ENUM]
