"""Payloads of the REG commands (docs/PROTOCOL.md, section REG)."""

from __future__ import annotations

import struct
from typing import cast

from .text import Cursor, decode_text, encode_text, pack_blob, pack_text, pack_u32

# Largest value that REG_GET returns.
VALUE_MAX = 0x100000

# Win32 values of the predefined keys, by the short and the long name.
_ROOTS = {
    "HKCR": ("HKEY_CLASSES_ROOT", 0x80000000),
    "HKCU": ("HKEY_CURRENT_USER", 0x80000001),
    "HKLM": ("HKEY_LOCAL_MACHINE", 0x80000002),
    "HKU": ("HKEY_USERS", 0x80000003),
    "HKCC": ("HKEY_CURRENT_CONFIG", 0x80000005),
    "HKDD": ("HKEY_DYN_DATA", 0x80000006),
}
ROOT_NAMES = tuple(_ROOTS)

REG_NONE = 0
REG_SZ = 1
REG_EXPAND_SZ = 2
REG_BINARY = 3
REG_DWORD = 4
REG_DWORD_BIG_ENDIAN = 5
REG_LINK = 6
REG_MULTI_SZ = 7
TYPE_NAMES = {
    REG_NONE: "REG_NONE",
    REG_SZ: "REG_SZ",
    REG_EXPAND_SZ: "REG_EXPAND_SZ",
    REG_BINARY: "REG_BINARY",
    REG_DWORD: "REG_DWORD",
    REG_DWORD_BIG_ENDIAN: "REG_DWORD_BIG_ENDIAN",
    REG_LINK: "REG_LINK",
    REG_MULTI_SZ: "REG_MULTI_SZ",
    8: "REG_RESOURCE_LIST",
    9: "REG_FULL_RESOURCE_DESCRIPTOR",
    10: "REG_RESOURCE_REQUIREMENTS_LIST",
}
_TYPE_VALUES = {name: value for value, name in TYPE_NAMES.items()}


def root_value(name: str) -> int:
    """The Win32 value of a predefined key, named HKLM or HKEY_LOCAL_MACHINE."""
    wanted = name.strip().upper()
    for short, (long_name, value) in _ROOTS.items():
        if wanted in (short, long_name):
            return value
    raise ValueError(
        f"unknown registry root {name!r}; the roots are {', '.join(ROOT_NAMES)}"
    )


def type_name(value_type: int) -> str:
    return TYPE_NAMES.get(value_type, f"type {value_type}")


def type_value(name: str | int) -> int:
    """The number of a value type, given by name (REG_SZ) or by number."""
    if isinstance(name, int):
        return name
    try:
        return _TYPE_VALUES[name.strip().upper()]
    except KeyError:
        raise ValueError(f"unknown registry value type {name!r}") from None


def decode_value(value_type: int, data: bytes, codec: str) -> object:
    """Turns the data of a registry value into a JSON-ready value.

    Strings lose their terminating zero byte, REG_MULTI_SZ becomes a list
    of strings, the two DWORD types become integers. Every other type, and
    a DWORD that is not four bytes long, becomes hexadecimal text.
    """
    if value_type in (REG_SZ, REG_EXPAND_SZ):
        end = data.find(b"\x00")
        return decode_text(data if end < 0 else data[:end], codec)
    if value_type == REG_MULTI_SZ:
        parts = data.split(b"\x00")
        while parts and not parts[-1]:
            parts.pop()
        return [decode_text(part, codec) for part in parts]
    if value_type == REG_DWORD and len(data) == 4:
        return int.from_bytes(data, "little")
    if value_type == REG_DWORD_BIG_ENDIAN and len(data) == 4:
        return int.from_bytes(data, "big")
    return data.hex()


def encode_value(value_type: int, value: object, codec: str) -> bytes:
    """Builds the data of a registry value from a JSON value.

    Strings get their terminating zero byte, as Win32 stores them. Binary
    data is given as hexadecimal text. Raises ValueError when the value
    does not fit the type.
    """
    if value_type in (REG_SZ, REG_EXPAND_SZ):
        if not isinstance(value, str):
            raise ValueError(f"{type_name(value_type)} needs a string value")
        return encode_text(value, codec) + b"\x00"
    if value_type == REG_MULTI_SZ:
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ValueError("REG_MULTI_SZ needs a list of strings")
        if any(not part for part in value):
            raise ValueError("REG_MULTI_SZ cannot hold an empty string")
        joined = b"".join(encode_text(part, codec) + b"\x00" for part in value)
        return joined + b"\x00"
    if value_type in (REG_DWORD, REG_DWORD_BIG_ENDIAN):
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{type_name(value_type)} needs an integer value")
        if not 0 <= value <= 0xFFFFFFFF:
            raise ValueError(f"{value} does not fit 32 bits")
        return value.to_bytes(4, "little" if value_type == REG_DWORD else "big")
    try:
        return bytes.fromhex(cast("str", value))
    except (TypeError, ValueError):
        raise ValueError(
            f"{type_name(value_type)} needs hexadecimal text, for example '01 ff 20'"
        ) from None


def _key(root: int, path: str, codec: str) -> bytes:
    return pack_u32(root) + pack_text(path, codec)


def pack_reg_enum(
    root: int, path: str, max_items: int, max_data: int, codec: str
) -> bytes:
    return _key(root, path, codec) + struct.pack("<II", max_items, max_data)


def parse_reg_enum(payload: bytes, codec: str) -> dict[str, object]:
    """Returns `truncated`, `keys` and `values` of a REG_ENUM response.

    A value has name, type, size (the full size) and data (its first
    `max_data` bytes).
    """
    cursor = Cursor(payload)
    truncated = bool(cursor.u8())
    keys = [cursor.text(codec) for _ in range(cursor.u32())]
    values = []
    for _ in range(cursor.u32()):
        name = cursor.text(codec)
        value_type, size = cursor.u32(), cursor.u32()
        values.append(
            {"name": name, "type": value_type, "size": size, "data": cursor.blob()}
        )
    cursor.expect_end()
    return {"truncated": truncated, "keys": keys, "values": values}


def pack_reg_value_ref(root: int, path: str, name: str, codec: str) -> bytes:
    """Request of REG_GET and REG_DELETE_VALUE."""
    return _key(root, path, codec) + pack_text(name, codec)


def parse_reg_get(payload: bytes) -> tuple[int, bytes]:
    """Returns the type and the data of the value."""
    cursor = Cursor(payload)
    value_type = cursor.u32()
    data = cursor.blob()
    cursor.expect_end()
    return value_type, data


def reg_set_prefix(
    root: int, path: str, name: str, value_type: int, codec: str
) -> bytes:
    """The REG_SET request up to the `blob` of the data."""
    return pack_reg_value_ref(root, path, name, codec) + pack_u32(value_type)


def pack_reg_set(
    root: int, path: str, name: str, value_type: int, data: bytes, codec: str
) -> bytes:
    return reg_set_prefix(root, path, name, value_type, codec) + pack_blob(data)


def pack_reg_create_key(root: int, path: str, codec: str) -> bytes:
    return _key(root, path, codec)


def parse_reg_create_key(payload: bytes) -> bool:
    """True when the key did not exist before."""
    cursor = Cursor(payload)
    created = cursor.u32()
    cursor.expect_end()
    return bool(created)


def pack_reg_delete_key(root: int, path: str, recursive: bool, codec: str) -> bytes:
    return _key(root, path, codec) + bytes([1 if recursive else 0])
