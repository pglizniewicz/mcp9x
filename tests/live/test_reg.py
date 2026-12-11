"""Live tests of the REG commands: through the client of the bridge and
through the MCP tools (reg_*).

The values of a test are in the key HKEY_CURRENT_USER\\Software\\MCP9X-LiveTest,
which the test removes.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from mcp9x_bridge import proto, regmsg
from mcp9x_bridge.errors import GuestError

if TYPE_CHECKING:
    from conftest import Guest, GuestRun

VERSION_KEY = "Software\\Microsoft\\Windows\\CurrentVersion"
TEST_KEY = "Software\\MCP9X-LiveTest"
ERROR_FILE_NOT_FOUND = 2


async def fresh_test_key(guest: Guest) -> None:
    """Removes the key of the tests now, if an earlier run left it, and
    after the test."""

    async def remove() -> None:
        await guest.mcp_client.call_tool(
            "reg_delete_key", {"root": "HKCU", "path": TEST_KEY, "recursive": True}
        )

    await remove()
    guest.later(remove)


def set_values(listing: dict[str, Any]) -> list[dict[str, Any]]:
    """The values of a listing without a default value that has no data.

    Windows may list the default value of a key that was never set.
    """
    return [value for value in listing["values"] if value["name"] or value["size"] > 1]


def test_reading_a_key_of_windows(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        hklm = regmsg.root_value("HKLM")
        raw = regmsg.parse_reg_enum(
            await guest.client.request(
                proto.REG_ENUM,
                regmsg.pack_reg_enum(hklm, VERSION_KEY, 0, 64, guest.codec),
            ),
            guest.codec,
        )
        listing = await guest.call("reg_list_key", root="HKLM", path=VERSION_KEY)
        assert listing["keys"] == raw["keys"]
        assert len(listing["keys"]) > 3
        assert len(listing["values"]) == len(raw["values"]) > 0  # type: ignore[arg-type]
        values = {value["name"].upper(): value for value in listing["values"]}
        assert "PROGRAMFILESDIR" in values
        assert values["PROGRAMFILESDIR"]["type"] == "REG_SZ"

        one = await guest.call(
            "reg_get_value",
            root="HKEY_LOCAL_MACHINE",
            path=VERSION_KEY,
            name="programfilesdir",
        )
        assert one["value"] == values["PROGRAMFILESDIR"]["value"]
        assert one["value"][1:3] == ":\\"
        assert one["size"] == len(one["value"].encode(guest.codec)) + 1

        few = await guest.call(
            "reg_list_key", root="HKLM", path=VERSION_KEY, max_items=2
        )
        assert few["truncated"] is True
        assert len(few["keys"]) == 2
        roots = await guest.call("reg_list_key", root="HKLM")
        assert "SOFTWARE" in {name.upper() for name in roots["keys"]}

        with pytest.raises(GuestError) as bad_root:
            await guest.client.request(
                proto.REG_ENUM, regmsg.pack_reg_enum(0x80000007, "", 0, 0, guest.codec)
            )
        assert bad_root.value.status == proto.E_BAD_ARGS
        missing = await guest.error(
            "reg_list_key", root="HKLM", path="Software\\MCP9X-None"
        )
        assert f"E_WIN32 {ERROR_FILE_NOT_FOUND}" in missing

    guest_run(scenario)


def test_values_of_every_type_round_trip(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        await fresh_test_key(guest)
        made = await guest.call("reg_create_key", root="HKCU", path=TEST_KEY)
        again = await guest.call("reg_create_key", root="HKCU", path=TEST_KEY)
        assert (made["created"], again["created"]) == (True, False)

        cases = [
            ("Text", "REG_SZ", "hello registry"),
            ("", "REG_SZ", "the default value"),
            ("Number", "REG_DWORD", 0x12345678),
            ("Bytes", "REG_BINARY", "00017f80ff"),
            ("Empty", "REG_SZ", ""),
        ]
        for name, value_type, value in cases:
            done = await guest.call(
                "reg_set_value",
                root="HKCU",
                path=TEST_KEY,
                name=name,
                value=value,
                type=value_type,
            )
            assert done["ok"] is True
        for name, value_type, value in cases:
            back = await guest.call(
                "reg_get_value", root="HKCU", path=TEST_KEY, name=name
            )
            assert (back["type"], back["value"]) == (value_type, value), name

        raw_type, raw = regmsg.parse_reg_get(
            await guest.client.request(
                proto.REG_GET,
                regmsg.pack_reg_value_ref(
                    regmsg.root_value("HKCU"), TEST_KEY, "text", guest.codec
                ),
            )
        )
        # The zero byte at the end is a part of the stored string.
        assert (raw_type, raw) == (regmsg.REG_SZ, b"hello registry\x00")

        listing = await guest.call(
            "reg_list_key", root="HKCU", path=TEST_KEY, max_data=4
        )
        values = {value["name"]: value for value in listing["values"]}
        assert set(values) == {"Text", "", "Number", "Bytes", "Empty"}
        assert values["Number"]["value"] == 0x12345678
        assert (values["Text"]["value"], values["Text"]["cut"]) == ("hell", True)
        assert (values["Text"]["size"], values["Bytes"]["size"]) == (15, 5)
        assert listing["keys"] == []

        await guest.call(
            "reg_set_value", root="HKCU", path=TEST_KEY, name="Text", value="replaced"
        )
        replaced = await guest.call(
            "reg_get_value", root="HKCU", path=TEST_KEY, name="TEXT"
        )
        assert replaced["value"] == "replaced"

    guest_run(scenario)


def test_multi_string_and_expandable_string(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        await fresh_test_key(guest)
        await guest.call("reg_create_key", root="HKCU", path=TEST_KEY)
        await guest.call(
            "reg_set_value",
            root="HKCU",
            path=TEST_KEY,
            name="List",
            value=["one", "two", "three"],
            type="REG_MULTI_SZ",
        )
        await guest.call(
            "reg_set_value",
            root="HKCU",
            path=TEST_KEY,
            name="Path",
            value="%windir%\\x",
            type="REG_EXPAND_SZ",
        )
        many = await guest.call(
            "reg_get_value", root="HKCU", path=TEST_KEY, name="List"
        )
        path = await guest.call(
            "reg_get_value", root="HKCU", path=TEST_KEY, name="Path"
        )
        assert (many["type"], many["value"]) == (
            "REG_MULTI_SZ",
            ["one", "two", "three"],
        )
        assert (path["type"], path["value"]) == ("REG_EXPAND_SZ", "%windir%\\x")

    guest_run(scenario)


def test_text_in_the_code_page_of_the_guest(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        await fresh_test_key(guest)
        try:
            text = bytes([0xD3, 0xF3, 0xFC]).decode(guest.codec)
        except UnicodeDecodeError:
            pytest.skip("the code page of the guest has no letters at 0xD3, 0xF3, 0xFC")
        await guest.call("reg_create_key", root="HKCU", path=TEST_KEY + "\\" + text)
        await guest.call(
            "reg_set_value", root="HKCU", path=TEST_KEY, name=text, value=text + " data"
        )
        listing = await guest.call("reg_list_key", root="HKCU", path=TEST_KEY)
        assert listing["keys"] == [text]
        assert set_values(listing) == [
            {"name": text, "type": "REG_SZ", "size": 9, "value": text + " data"}
        ]

    guest_run(scenario)


def test_deleting_values_and_keys(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        await fresh_test_key(guest)
        await guest.call("reg_create_key", root="HKCU", path=TEST_KEY + "\\Inner\\Deep")
        await guest.call(
            "reg_set_value", root="HKCU", path=TEST_KEY, name="V", value="x"
        )
        no_key = await guest.error(
            "reg_set_value", root="HKCU", path=TEST_KEY + "\\None", name="V", value="x"
        )
        assert "E_WIN32" in no_key
        assert "reg_create_key" in no_key

        await guest.call("reg_delete_value", root="HKCU", path=TEST_KEY, name="V")
        gone = await guest.error("reg_get_value", root="HKCU", path=TEST_KEY, name="V")
        assert f"E_WIN32 {ERROR_FILE_NOT_FOUND}" in gone
        listing = await guest.call("reg_list_key", root="HKCU", path=TEST_KEY)
        assert (listing["keys"], set_values(listing)) == (["Inner"], [])
        has_subkeys = await guest.error("reg_delete_key", root="HKCU", path=TEST_KEY)
        assert "E_BAD_ARGS" in has_subkeys
        assert "recursive" in has_subkeys
        await guest.call("reg_delete_key", root="HKCU", path=TEST_KEY + "\\Inner\\Deep")
        await guest.call("reg_delete_key", root="HKCU", path=TEST_KEY, recursive=True)
        missing = await guest.error("reg_list_key", root="HKCU", path=TEST_KEY)
        assert f"E_WIN32 {ERROR_FILE_NOT_FOUND}" in missing
        software = await guest.call("reg_list_key", root="HKCU", path="Software")
        assert "MCP9X-LIVETEST" not in {name.upper() for name in software["keys"]}

    guest_run(scenario)
