"""Registry tools: reg_list_key, reg_get_value, reg_set_value,
reg_create_key, reg_delete_value and reg_delete_key."""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer

from . import proto, regmsg
from .runtime import CHANGES, DESTRUCTIVE, READ_ONLY, Bridge, Guest, Refusal
from .text import encode_text

KEY_PATH_MAX = 512

_KEY_RULE = (
    "`root` is HKLM, HKCU, HKCR, HKU, HKCC or HKDD (the long names work too); "
    "`path` is the key below it with backslashes, for example "
    "Software\\Microsoft\\Windows\\CurrentVersion, empty for the root itself. "
)
_VALUE_RULE = (
    "A value is decoded by its type: REG_SZ and REG_EXPAND_SZ as text, "
    "REG_DWORD and REG_DWORD_BIG_ENDIAN as a number, REG_MULTI_SZ as a list of "
    "texts, every other type as hexadecimal text. "
)


def key_ref(root: str, path: str, codec: str, *, allow_root: bool = True) -> int:
    """Checks the key of a call and returns the value of its root."""
    try:
        value = regmsg.root_value(root)
    except ValueError as exc:
        raise Refusal(f"{exc}.") from None
    if "\x00" in path or len(encode_text(path, codec)) >= KEY_PATH_MAX:
        raise Refusal(
            f"path must be shorter than {KEY_PATH_MAX} bytes, without a zero byte."
        )
    if path.startswith("\\") or path.upper().startswith("HK"):
        head = path.split("\\", 1)[0].upper()
        if (
            path.startswith("\\")
            or head in regmsg.ROOT_NAMES
            or head.startswith("HKEY_")
        ):
            raise Refusal(
                "path is the key below the root, without the root name and "
                "without a backslash at its start."
            )
    if not allow_root and not path:
        raise Refusal("path must name a key below the root.")
    return value


def register(server: MCPServer, bridge: Bridge) -> None:
    """Adds the registry tools to the server."""

    @server.tool(
        description=(
            "List the subkeys and the values of a registry key of the guest. "
            + _KEY_RULE
            + _VALUE_RULE
            + "Each value has name (empty for the "
            "default value), type, size and value. `max_data` is the most bytes "
            "of data per value (default 256): a longer value has `cut` true and "
            "only its start; read it whole with reg_get_value. `truncated` is "
            "true when a list has more than `max_items` entries."
        ),
        annotations=READ_ONLY,
    )
    async def reg_list_key(
        root: str, path: str = "", max_items: int = 1000, max_data: int = 256
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            root_id = key_ref(root, path, guest.codec)
            if not 1 <= max_items <= 100000 or not 0 <= max_data <= regmsg.VALUE_MAX:
                raise Refusal(
                    "max_items must be from 1 to 100000 and max_data from 0 to "
                    f"{regmsg.VALUE_MAX}."
                )
            payload = regmsg.pack_reg_enum(
                root_id, path, max_items, max_data, guest.codec
            )
            answer = await guest.request(proto.REG_ENUM, payload)
            listing = regmsg.parse_reg_enum(answer, guest.codec)
            values = []
            for raw in listing["values"]:  # type: ignore[attr-defined]
                data, size = raw["data"], raw["size"]
                value: dict[str, Any] = {
                    "name": raw["name"],
                    "type": regmsg.type_name(raw["type"]),
                    "size": size,
                    "value": regmsg.decode_value(raw["type"], data, guest.codec),
                }
                if size > len(data):
                    value["cut"] = True
                    if raw["type"] in (regmsg.REG_DWORD, regmsg.REG_DWORD_BIG_ENDIAN):
                        value["value"] = data.hex()
                values.append(value)
            return {
                "root": root,
                "path": path,
                "truncated": listing["truncated"],
                "keys": listing["keys"],
                "values": values,
            }

        arguments = {
            "root": root,
            "path": path,
            "max_items": max_items,
            "max_data": max_data,
        }
        return await bridge.run("reg_list_key", arguments, body, caps=proto.CAP_REG)

    @server.tool(
        description=(
            "Read one value of a registry key of the guest. "
            + _KEY_RULE
            + "`name` is the value name, empty for the default value. "
            + _VALUE_RULE
            + "A missing key or value gives the error E_WIN32 2."
        ),
        annotations=READ_ONLY,
    )
    async def reg_get_value(root: str, path: str, name: str = "") -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            root_id = key_ref(root, path, guest.codec)
            payload = regmsg.pack_reg_value_ref(root_id, path, name, guest.codec)
            value_type, data = regmsg.parse_reg_get(
                await guest.request(proto.REG_GET, payload)
            )
            return {
                "root": root,
                "path": path,
                "name": name,
                "type": regmsg.type_name(value_type),
                "size": len(data),
                "value": regmsg.decode_value(value_type, data, guest.codec),
            }

        arguments = {"root": root, "path": path, "name": name}
        return await bridge.run("reg_get_value", arguments, body, caps=proto.CAP_REG)

    @server.tool(
        description=(
            "Set one value of an existing registry key of the guest (create the "
            "key with reg_create_key first). " + _KEY_RULE + "`name` is the value "
            "name, empty for the default value. `type` and `value`: REG_SZ or "
            "REG_EXPAND_SZ with text; REG_DWORD or REG_DWORD_BIG_ENDIAN with a "
            "number from 0 to 4294967295; REG_MULTI_SZ with a list of texts; "
            "REG_BINARY or REG_NONE with hexadecimal text such as '01 ff 20'. An "
            "existing value is replaced. Needs the write class general."
        ),
        annotations=DESTRUCTIVE,
    )
    async def reg_set_value(
        root: str,
        path: str,
        name: str,
        value: str | int | list[str],
        type: str = "REG_SZ",
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            root_id = key_ref(root, path, guest.codec)
            try:
                value_type = regmsg.type_value(type)
                data = regmsg.encode_value(value_type, value, guest.codec)
            except UnicodeEncodeError:
                raise
            except ValueError as exc:
                raise Refusal(f"{exc}.") from None
            prefix = regmsg.reg_set_prefix(root_id, path, name, value_type, guest.codec)
            if len(prefix) + 4 + len(data) > guest.max_payload:
                raise Refusal(
                    f"The value of {len(data)} bytes does not fit one request "
                    f"(frame cap {guest.max_payload} bytes)."
                )
            payload = regmsg.pack_reg_set(
                root_id, path, name, value_type, data, guest.codec
            )
            await guest.request(proto.REG_SET, payload, changes=True)
            return {
                "root": root,
                "path": path,
                "name": name,
                "type": regmsg.type_name(value_type),
                "size": len(data),
                "ok": True,
            }

        arguments = {
            "root": root,
            "path": path,
            "name": name,
            "value": value,
            "type": type,
        }
        return await bridge.run(
            "reg_set_value",
            arguments,
            body,
            changes=True,
            write_class=proto.W_GENERAL,
            caps=proto.CAP_REG,
            hints={proto.E_WIN32: "The key must exist: create it with reg_create_key."},
        )

    @server.tool(
        description=(
            "Create a registry key of the guest, with the keys above it that are "
            "missing. " + _KEY_RULE + "`created` is false when the key existed. "
            "Needs the write class general."
        ),
        annotations=CHANGES,
    )
    async def reg_create_key(root: str, path: str) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            root_id = key_ref(root, path, guest.codec, allow_root=False)
            payload = regmsg.pack_reg_create_key(root_id, path, guest.codec)
            answer = await guest.request(proto.REG_CREATE_KEY, payload, changes=True)
            return {
                "root": root,
                "path": path,
                "created": regmsg.parse_reg_create_key(answer),
            }

        return await bridge.run(
            "reg_create_key",
            {"root": root, "path": path},
            body,
            changes=True,
            write_class=proto.W_GENERAL,
            caps=proto.CAP_REG,
        )

    @server.tool(
        description=(
            "Delete one value of a registry key of the guest. "
            + _KEY_RULE
            + "`name` is the value name, empty for the default value. Needs the "
            "write class general."
        ),
        annotations=DESTRUCTIVE,
    )
    async def reg_delete_value(root: str, path: str, name: str) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            root_id = key_ref(root, path, guest.codec)
            payload = regmsg.pack_reg_value_ref(root_id, path, name, guest.codec)
            await guest.request(proto.REG_DELETE_VALUE, payload, changes=True)
            return {"root": root, "path": path, "name": name, "ok": True}

        return await bridge.run(
            "reg_delete_value",
            {"root": root, "path": path, "name": name},
            body,
            changes=True,
            write_class=proto.W_GENERAL,
            caps=proto.CAP_REG,
        )

    @server.tool(
        description=(
            "Delete a registry key of the guest with its values. "
            + _KEY_RULE
            + "A key that has subkeys is deleted only with `recursive` true, and "
            "then with all of them. A root cannot be deleted. Needs the write "
            "class general."
        ),
        annotations=DESTRUCTIVE,
    )
    async def reg_delete_key(
        root: str, path: str, recursive: bool = False
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            root_id = key_ref(root, path, guest.codec, allow_root=False)
            payload = regmsg.pack_reg_delete_key(root_id, path, recursive, guest.codec)
            await guest.request(proto.REG_DELETE_KEY, payload, changes=True)
            return {"root": root, "path": path, "ok": True}

        return await bridge.run(
            "reg_delete_key",
            {"root": root, "path": path, "recursive": recursive},
            body,
            changes=True,
            write_class=proto.W_GENERAL,
            caps=proto.CAP_REG,
            hints={
                proto.E_BAD_ARGS: (
                    "The key has subkeys: pass recursive true to delete it with them."
                )
            },
        )
