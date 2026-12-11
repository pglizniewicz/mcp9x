"""Payloads of the SYS commands."""

from __future__ import annotations

import struct

import pytest
from mcp9x_bridge import proto, sysmsg
from mcp9x_bridge.errors import GuestError, ProtocolError
from mcp9x_bridge.text import pack_text

HELLO_RESPONSE = struct.pack(
    "<BBBBHHHHIIIII16s",
    1,
    1,
    4,
    10,
    2222,
    1250,
    852,
    0x0102,
    0x8000,
    0x400000,
    proto.CAP_WIN9X | proto.CAP_UI | proto.CAP_REG,
    proto.W_GENERAL | proto.W_PORT,
    0,
    bytes(range(16)),
)


def test_hello_request_layout() -> None:
    payload = sysmsg.pack_hello_request(bytes(range(16)), max_payload=0x8000)
    assert len(payload) == sysmsg.HELLO_REQUEST_SIZE == 24
    assert payload[:8] == bytes([1, 1, 0, 0, 0x00, 0x80, 0x00, 0x00])
    assert payload[8:] == bytes(range(16))


def test_hello_request_rejects_a_nonce_of_wrong_size() -> None:
    with pytest.raises(ValueError, match="16 bytes"):
        sysmsg.pack_hello_request(b"short")


def test_hello_response_is_parsed_into_session_info() -> None:
    assert len(HELLO_RESPONSE) == sysmsg.HELLO_RESPONSE_SIZE == 48
    info, nonce = sysmsg.parse_hello_response(HELLO_RESPONSE)
    assert nonce == bytes(range(16))
    assert (info.version, info.platform) == (1, 1)
    assert (info.os_major, info.os_minor, info.os_build) == (4, 10, 2222)
    assert (info.ansi_cp, info.oem_cp) == (1250, 852)
    assert (info.ansi_codec, info.oem_codec) == ("cp1250", "cp852")
    assert info.daemon_version == 0x0102
    assert info.daemon_version_text == "1.2"
    assert (info.max_payload, info.max_response) == (0x8000, 0x400000)
    assert info.cap_names == ["CAP_WIN9X", "CAP_UI", "CAP_REG"]
    assert info.write_class_names == ["W_PORT", "W_GENERAL"]
    assert info.has_cap(proto.CAP_UI)
    assert not info.has_cap(proto.CAP_COM)
    assert info.os_name == "Windows 98 SE"


def test_session_info_as_dict_is_json_ready() -> None:
    info, _nonce = sysmsg.parse_hello_response(HELLO_RESPONSE)
    data = info.as_dict()
    assert data["os_build"] == 2222
    assert data["cap_names"] == ["CAP_WIN9X", "CAP_UI", "CAP_REG"]
    assert data["os_name"] == "Windows 98 SE"
    assert "nonce" not in data


def test_hello_response_too_short_is_a_protocol_error() -> None:
    with pytest.raises(ProtocolError, match="47 bytes, 48 expected"):
        sysmsg.parse_hello_response(HELLO_RESPONSE[:-1])


@pytest.mark.parametrize(
    ("version", "name"),
    [
        ((1, 4, 0, 950), "Windows 95"),
        ((1, 4, 0, 1111), "Windows 95 OSR2"),
        ((1, 4, 10, 1998), "Windows 98"),
        ((1, 4, 10, 2222), "Windows 98 SE"),
        ((1, 4, 90, 3000), "Windows Me"),
        ((1, 4, 10, 2000), "Windows 98 (build 2000)"),
        ((2, 5, 1, 2600), "Windows NT 5.1 (build 2600)"),
        ((7, 1, 2, 3), "platform 7 1.2 (build 3)"),
    ],
)
def test_os_name(version: tuple[int, int, int, int], name: str) -> None:
    assert sysmsg.os_name(*version) == name


def test_names_of_lists_bits_in_ascending_order_and_unknown_bits_as_hex() -> None:
    table = {1: "ONE", 4: "FOUR"}
    assert sysmsg.names_of(0, table) == []
    assert sysmsg.names_of(0b1111, table) == ["ONE", "0x2", "FOUR", "0x8"]


def test_name_tables_come_from_proto() -> None:
    assert sysmsg.CAP_NAMES[proto.CAP_DEBUG] == "CAP_DEBUG"
    assert sysmsg.WRITE_CLASS_NAMES[proto.W_SECTOR] == "W_SECTOR"
    assert sysmsg.HEALTH_FLAG_NAMES[proto.HEALTH_EXEC_FULL] == "HEALTH_EXEC_FULL"
    assert len(sysmsg.CAP_NAMES) == 14


def test_health_response_is_parsed_into_named_fields() -> None:
    payload = struct.pack("<9I", 60000, 1500, 2, 1, 3, 0x0003, 4, 123456, 0xC0000005)
    assert len(payload) == sysmsg.HEALTH_SIZE == 36
    health = sysmsg.parse_health(payload)
    assert health == {
        "uptime_ms": 60000,
        "ui_stall_ms": 1500,
        "jobs_pending": 2,
        "jobs_abandoned": 1,
        "restarts": 3,
        "flags": 3,
        "sessions": 4,
        "tick": 123456,
        "last_exit": 0xC0000005,
        "flag_names": ["HEALTH_UI_STALLED", "HEALTH_UI_BUSY"],
    }


def test_health_response_too_short_is_a_protocol_error() -> None:
    with pytest.raises(ProtocolError, match="35 bytes, 36 expected"):
        sysmsg.parse_health(bytes(35))


def _sysinfo_payload(codec: str) -> bytes:
    payload = struct.pack("<10I", 1, 4, 10, 2222, 1250, 852, 586, 1, 65024, 4096)
    for value in (
        " A",
        "ŻÓŁW",
        "C:\\WINDOWS",
        "C:\\WINDOWS\\SYSTEM",
        "C:\\MCP9X\\MCP9X.EXE",
    ):
        payload += pack_text(value, codec)
    return payload


def test_sysinfo_response_is_parsed_and_decoded_as_ansi() -> None:
    info = sysmsg.parse_sysinfo(_sysinfo_payload("cp1250"), "cp1250")
    assert info["platform"] == 1
    assert info["os_build"] == 2222
    assert info["processor_type"] == 586
    assert info["mem_total_kb"] == 65024
    assert info["page_size"] == 4096
    assert info["csd"] == " A"
    assert info["computer"] == "ŻÓŁW"
    assert info["exe_path"] == "C:\\MCP9X\\MCP9X.EXE"
    assert list(info) == [*sysmsg.SYSINFO_INT_FIELDS, *sysmsg.SYSINFO_STR_FIELDS]


def test_sysinfo_response_cut_short_is_a_protocol_error() -> None:
    payload = _sysinfo_payload("cp1250")
    with pytest.raises(ProtocolError, match="SYS_SYSINFO"):
        sysmsg.parse_sysinfo(payload[:-3], "cp1250")
    with pytest.raises(ProtocolError, match="SYS_SYSINFO"):
        sysmsg.parse_sysinfo(payload[:20], "cp1250")


def test_guest_error_names_the_status_and_reads_the_error_value() -> None:
    plain = GuestError(proto.E_UNSUPPORTED)
    assert (plain.status_name, plain.code, str(plain)) == (
        "E_UNSUPPORTED",
        None,
        "E_UNSUPPORTED",
    )
    win32 = GuestError(proto.E_WIN32, struct.pack("<I", 5))
    assert (win32.code, str(win32)) == (5, "E_WIN32 5")
    hresult = GuestError(proto.E_HRESULT, struct.pack("<I", 0x80020009) + b"rest")
    assert (hresult.code, str(hresult)) == (0x80020009, "E_HRESULT 0x80020009")
    assert GuestError(proto.E_WIN32, b"\x05").code is None
    assert str(GuestError(999)) == "status 999"
