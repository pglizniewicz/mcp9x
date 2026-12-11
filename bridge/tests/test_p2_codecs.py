"""Payload codecs of the FS, REG, PROC, UI and HW commands.

The request encoders are compared with tests/vectors/p2_requests.txt: the
bytes of a client that was run against Windows 95 and Windows 98 SE. The
responses are built here from the layouts of docs/PROTOCOL.md.
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import pytest
from mcp9x_bridge import fsmsg, hwmsg, procmsg, proto, regmsg, uimsg
from mcp9x_bridge.text import PayloadError

C = "cp1252"
HKLM = 0x80000002
HKCU = 0x80000001
VECTORS = Path(__file__).parent / "vectors" / "p2_requests.txt"
# The LVITEMA of the vector: mask LVIF_TEXT, iItem 3, iSubItem 1, cchTextMax 260.
LVITEM = struct.pack("<IiiIIIiii", 1, 3, 1, 0, 0, 0, 260, 0, 0)

ENCODED = {
    "fs_list": fsmsg.pack_fs_list("C:\\WINDOWS", "*.TXT", 50, C),
    "fs_stat": fsmsg.pack_path("C:\\AUTOEXEC.BAT", C),
    "fs_read": fsmsg.pack_fs_read("C:\\A.BIN", 0x123456789, 4096, C),
    "fs_write": fsmsg.pack_fs_write("C:\\A.BIN", 7, 1, b"data!", C),
    "fs_delete": fsmsg.pack_path("C:\\A.BIN", C),
    "fs_mkdir": fsmsg.pack_path("C:\\DIR", C),
    "fs_rmdir": fsmsg.pack_path("C:\\DIR", C),
    "fs_move": fsmsg.pack_fs_move("C:\\A", "C:\\B", C),
    "fs_drives": b"",
    "reg_enum": regmsg.pack_reg_enum(HKLM, "Software\\Microsoft", 10, 64, C),
    "reg_get": regmsg.pack_reg_value_ref(HKCU, "Software\\X", "Name", C),
    "reg_set": regmsg.pack_reg_set(HKCU, "Software\\X", "Name", 1, b"value\0", C),
    "reg_create_key": regmsg.pack_reg_create_key(HKCU, "Software\\X", C),
    "reg_delete_value": regmsg.pack_reg_value_ref(HKCU, "Software\\X", "Name", C),
    "reg_delete_key": regmsg.pack_reg_delete_key(HKCU, "Software\\X", True, C),
    "proc_list": b"",
    "proc_kill": procmsg.pack_proc_kill(1234, 9),
    "proc_exec": procmsg.pack_proc_exec(5, 2000, 100, "notepad.exe", "C:\\", C),
    "proc_read_mem": procmsg.pack_proc_read_mem(1234, 0x400000, 256),
    "ui_window_tree": uimsg.pack_window_tree(
        0x1234, 3, 1, 100, 64, 250, "Notepad", "Untitled", C
    ),
    "ui_get_text": uimsg.pack_get_text(0x1234, 500, 100),
    "ui_set_text": uimsg.pack_set_text(0x1234, 500, b"hello"),
    "ui_messages": uimsg.pack_messages(
        [
            uimsg.msg_send(0x1234, 0x1004),
            uimsg.msg_post(0x1234, 0x0111, 2, -1),
            uimsg.msg_buffer(0x1234, 0x000D, 64, 64, out=(0, 64)),
            uimsg.msg_buffer(
                0x5678,
                0x102D,
                3,
                36 + 260,
                LVITEM,
                fixups=[(20, 36)],
                out=(36, 64),
                shared=True,
            ),
        ],
        1000,
    ),
    "ui_get_menu": uimsg.pack_get_menu(0x1234, 0, True, 8, 300),
    "ui_invoke_menu": uimsg.pack_invoke_menu(0x1234, 10, 0, True),
    "ui_window_action": uimsg.pack_window_action(0x1234, proto.UI_ACT_CLOSE),
    "ui_capture": uimsg.pack_capture(0x1234, True),
    "ui_input": uimsg.pack_input(
        [
            uimsg.input_key(0x41, up=True),
            uimsg.input_mouse_move(100, 200),
            uimsg.input_mouse_button(1, release=True),
            uimsg.input_delay(50),
        ]
    ),
    "ui_type_text": uimsg.pack_type_text(20, b"Abc"),
    "hw_port_read": hwmsg.pack_port_read(0x70, 1),
    "hw_sector_read": hwmsg.pack_sector_read(2, 63, 2),
    "hw_sector_write": hwmsg.pack_sector_write(2, 63, b"\xe5" * 512),
    "hw_vol_lock": hwmsg.pack_vol_lock(2, 1, 3),
    "hw_vol_unlock": hwmsg.pack_vol_unlock(2),
}


def vectors() -> list[tuple[str, int, bytes]]:
    rows = []
    for line in VECTORS.read_text(encoding="ascii").splitlines():
        if line and not line.startswith("#"):
            name, cmd_id, payload = line.split()
            data = b"" if payload == "-" else bytes.fromhex(payload)
            rows.append((name, int(cmd_id, 16), data))
    return rows


def test_every_vector_has_an_encoder() -> None:
    assert sorted(name for name, _, _ in vectors()) == sorted(ENCODED)


@pytest.mark.parametrize(("name", "cmd_id", "payload"), vectors())
def test_request_equals_the_bytes_of_the_reference_client(
    name: str, cmd_id: int, payload: bytes
) -> None:
    assert ENCODED[name] == payload
    assert proto.CMD_NAMES[cmd_id].lower() == {
        "reg_get": "reg_get",
        "ui_window_tree": "ui_window_tree",
    }.get(name, name)


def test_requests_without_a_vector_follow_the_document() -> None:
    assert (
        procmsg.pack_proc_write_mem(7, 0x1000, b"ab")
        == struct.pack("<III", 7, 0x1000, 2) + b"ab"
    )
    assert hwmsg.pack_port_write(0x3F8, 2, 0x1234) == struct.pack(
        "<HBI", 0x3F8, 2, 0x1234
    )
    assert len(hwmsg.pack_port_write(0x70, 1, 0)) == 7


def s(text: str) -> bytes:
    data = text.encode(C)
    return struct.pack("<H", len(data)) + data


def blob(data: bytes) -> bytes:
    return struct.pack("<I", len(data)) + data


# -- FS ------------------------------------------------------------------

# 1998-05-11 20:01:00 UTC as a FILETIME.
FT_LOW, FT_HIGH = 0x84AEA600, 0x01BD7D17


def test_filetime_conversion() -> None:
    assert fsmsg.filetime_to_iso(FT_LOW, FT_HIGH) == "1998-05-11T20:01:00Z"
    assert fsmsg.filetime_to_iso(0, 0) is None
    assert fsmsg.filetime_to_iso(0xFFFFFFFF, 0xFFFFFFFF) is None


def test_fs_list_response() -> None:
    payload = struct.pack("<BI", 1, 2)
    payload += struct.pack("<5I", 0x20, 5, 1, FT_LOW, FT_HIGH)
    payload += s("Long Name.txt") + s("LONGNA~1.TXT")
    payload += struct.pack("<5I", 0x10, 0, 0, 0, 0) + s("DIR") + s("")
    listing = fsmsg.parse_fs_list(payload, C)
    assert listing["truncated"] is True
    assert listing["entries"] == [
        {
            "name": "Long Name.txt",
            "short_name": "LONGNA~1.TXT",
            "is_directory": False,
            "size": 5 + (1 << 32),
            "attributes": ["archive"],
            "modified": "1998-05-11T20:01:00Z",
        },
        {
            "name": "DIR",
            "short_name": "",
            "is_directory": True,
            "size": 0,
            "attributes": ["directory"],
            "modified": None,
        },
    ]
    with pytest.raises(PayloadError):
        fsmsg.parse_fs_list(payload + b"\x00", C)
    with pytest.raises(PayloadError):
        fsmsg.parse_fs_list(payload[:-1], C)


def test_fs_stat_read_write_and_drives_responses() -> None:
    stat = fsmsg.parse_fs_stat(
        struct.pack("<9I", 0x21, 100, 0, 0, 0, 0, 0, FT_LOW, FT_HIGH)
    )
    assert stat == {
        "is_directory": False,
        "size": 100,
        "attributes": ["readonly", "archive"],
        "created": None,
        "accessed": None,
        "modified": "1998-05-11T20:01:00Z",
    }
    assert fsmsg.parse_fs_read(struct.pack("<II", 7, 1) + blob(b"abc")) == (
        7 + (1 << 32),
        b"abc",
    )
    assert fsmsg.parse_fs_write(struct.pack("<I", 5)) == 5
    drives = fsmsg.parse_fs_drives(
        struct.pack("<I", 2)
        + struct.pack("<BBBII", ord("A"), 2, 0, 0, 0)
        + s("")
        + s("")
        + struct.pack("<BBBII", ord("C"), 3, 1, 2000000, 1500000)
        + s("WIN98")
        + s("FAT32"),
        C,
    )
    assert drives[0] == {
        "letter": "A",
        "type": "removable",
        "ready": False,
        "total_kb": 0,
        "free_kb": 0,
        "label": "",
        "file_system": "",
    }
    assert (drives[1]["letter"], drives[1]["type"], drives[1]["label"]) == (
        "C",
        "fixed",
        "WIN98",
    )


def test_path_that_the_code_page_lacks_is_refused() -> None:
    with pytest.raises(UnicodeEncodeError):
        fsmsg.pack_path("C:\\\u017c\u00f3\u0142w.txt", C)
    polish = fsmsg.pack_path("C:\\\u017c\u00f3\u0142w", "cp1250")
    assert polish == b"\x07\x00C:\\\xbf\xf3\xb3w"


# -- REG -----------------------------------------------------------------


def test_registry_roots_and_types() -> None:
    assert regmsg.root_value("hklm") == HKLM
    assert regmsg.root_value("HKEY_DYN_DATA") == 0x80000006
    assert regmsg.root_value(" HKCC ") == 0x80000005
    with pytest.raises(ValueError, match="unknown registry root"):
        regmsg.root_value("HKXX")
    assert regmsg.type_value("reg_dword") == 4
    assert regmsg.type_value(7) == 7
    assert regmsg.type_name(1) == "REG_SZ"
    assert regmsg.type_name(99) == "type 99"
    with pytest.raises(ValueError, match="unknown registry value type"):
        regmsg.type_value("REG_QWORD")


@pytest.mark.parametrize(
    ("value_type", "data", "value"),
    [
        (regmsg.REG_SZ, b"text\x00", "text"),
        (regmsg.REG_EXPAND_SZ, b"%windir%\\x\x00", "%windir%\\x"),
        (regmsg.REG_DWORD, b"\x78\x56\x34\x12", 0x12345678),
        (regmsg.REG_DWORD_BIG_ENDIAN, b"\x12\x34\x56\x78", 0x12345678),
        (regmsg.REG_MULTI_SZ, b"one\x00two\x00\x00", ["one", "two"]),
        (regmsg.REG_BINARY, b"\x01\xff\x20", "01ff20"),
        (regmsg.REG_NONE, b"", ""),
    ],
)
def test_registry_value_round_trip(value_type: int, data: bytes, value: object) -> None:
    assert regmsg.decode_value(value_type, data, C) == value
    assert regmsg.encode_value(value_type, value, C) == data


def test_registry_value_edge_cases() -> None:
    # A string without its zero byte, and a DWORD of another size.
    assert regmsg.decode_value(regmsg.REG_SZ, b"abc", C) == "abc"
    assert regmsg.decode_value(regmsg.REG_DWORD, b"\x01\x02", C) == "0102"
    assert regmsg.decode_value(regmsg.REG_MULTI_SZ, b"\x00", C) == []
    assert regmsg.encode_value(regmsg.REG_BINARY, "01 FF 20", C) == b"\x01\xff\x20"
    for value_type, value in (
        (regmsg.REG_SZ, 5),
        (regmsg.REG_DWORD, "5"),
        (regmsg.REG_DWORD, True),
        (regmsg.REG_DWORD, 1 << 32),
        (regmsg.REG_MULTI_SZ, "one"),
        (regmsg.REG_MULTI_SZ, ["one", ""]),
        (regmsg.REG_BINARY, "xyz"),
        (regmsg.REG_BINARY, 5),
    ):
        with pytest.raises(ValueError, match="needs|fit|cannot"):
            regmsg.encode_value(value_type, value, C)


def test_reg_responses() -> None:
    payload = struct.pack("<BI", 0, 2) + s("Alpha") + s("Beta") + struct.pack("<I", 2)
    payload += s("") + struct.pack("<II", 1, 6) + blob(b"hello\x00")
    payload += s("Big") + struct.pack("<II", 3, 5000) + blob(b"\x01\x02")
    listing = regmsg.parse_reg_enum(payload, C)
    assert listing == {
        "truncated": False,
        "keys": ["Alpha", "Beta"],
        "values": [
            {"name": "", "type": 1, "size": 6, "data": b"hello\x00"},
            {"name": "Big", "type": 3, "size": 5000, "data": b"\x01\x02"},
        ],
    }
    assert regmsg.parse_reg_get(struct.pack("<I", 4) + blob(b"\x05\0\0\0")) == (
        4,
        b"\x05\x00\x00\x00",
    )
    assert regmsg.parse_reg_create_key(struct.pack("<I", 1)) is True
    assert regmsg.parse_reg_create_key(struct.pack("<I", 0)) is False


# -- PROC ----------------------------------------------------------------


def test_proc_responses() -> None:
    payload = struct.pack("<I", 2)
    payload += struct.pack("<4I", 0xFFF12345, 0xFFF00001, 3, 8) + s("C:\\MCP9X.EXE")
    payload += struct.pack("<4I", 2, 1, 1, 13) + s("C:\\WINDOWS\\EXPLORER.EXE")
    assert procmsg.parse_proc_list(payload, C) == [
        {
            "pid": 0xFFF12345,
            "parent_pid": 0xFFF00001,
            "threads": 3,
            "priority": 8,
            "exe": "C:\\MCP9X.EXE",
        },
        {
            "pid": 2,
            "parent_pid": 1,
            "threads": 1,
            "priority": 13,
            "exe": "C:\\WINDOWS\\EXPLORER.EXE",
        },
    ]
    ended = procmsg.parse_proc_exec(struct.pack("<IBI", 77, 1, 3) + blob(b"out\r\n"))
    assert ended == {"pid": 77, "exited": True, "exit_code": 3, "output": b"out\r\n"}
    # The exit code field is present while the process runs; it means nothing.
    running = procmsg.parse_proc_exec(struct.pack("<IBI", 78, 0, 259) + blob(b""))
    assert running == {"pid": 78, "exited": False, "exit_code": None, "output": b""}
    assert procmsg.parse_blob(blob(b"MZ")) == b"MZ"
    with pytest.raises(PayloadError):
        procmsg.parse_blob(struct.pack("<I", 9) + b"short")


# -- UI ------------------------------------------------------------------


def node(hwnd: int, parent: int, depth: int, flags: int, cls: str, text: str) -> bytes:
    return (
        struct.pack("<IIHH", hwnd, parent, depth, flags)
        + struct.pack("<5I", 0x14CF0000, 0x100, 15, 0xFFF1, 0xFFF2)
        + struct.pack("<4i", -4, -4, 644, 484)
        + s(cls)
        + s(text)
    )


def test_window_tree_response() -> None:
    payload = struct.pack("<IB", 2, 1)
    payload += node(0x1C4, 0, 0, 0x23, "Notepad", "Untitled - Notepad")
    payload += node(0x1C8, 0x1C4, 1, 0x05, "Edit", "")
    nodes, truncated = uimsg.parse_window_tree(payload, C)
    assert truncated is True
    assert nodes[0] == {
        "hwnd": 0x1C4,
        "parent": 0,
        "depth": 0,
        "class": "Notepad",
        "text": "Untitled - Notepad",
        "id": 15,
        "pid": 0xFFF1,
        "tid": 0xFFF2,
        "rect": [-4, -4, 644, 484],
        "style": 0x14CF0000,
        "exstyle": 0x100,
        "visible": True,
        "enabled": True,
        "hung": False,
        "text_cut": False,
        "minimized": False,
        "maximized": True,
        "more_children": False,
    }
    assert (nodes[1]["parent"], nodes[1]["depth"], nodes[1]["hung"]) == (0x1C4, 1, True)
    assert nodes[1]["enabled"] is False


def test_text_responses() -> None:
    assert uimsg.parse_get_text(struct.pack("<I", 300) + blob(b"abc")) == (300, b"abc")
    assert uimsg.parse_u32(struct.pack("<I", 1)) == 1


def test_messages_response() -> None:
    payload = struct.pack("<HH", 2, proto.E_TIMEOUT)
    payload += struct.pack("<I", 7) + blob(b"") + struct.pack("<I", 3) + blob(b"abc\0")
    assert uimsg.parse_messages(payload) == (
        [(7, b""), (3, b"abc\x00")],
        proto.E_TIMEOUT,
    )
    assert uimsg.parse_messages(struct.pack("<HH", 0, proto.OK)) == ([], proto.OK)


def test_message_entries_are_checked() -> None:
    with pytest.raises(PayloadError, match="exceeds the arena"):
        uimsg.msg_buffer(1, 0x0D, 0, proto.UI_MSG_ARENA_SIZE + 1)
    with pytest.raises(PayloadError, match="exceed the buffer"):
        uimsg.msg_buffer(1, 0x0D, 0, 4, b"12345")
    with pytest.raises(PayloadError, match="outside the buffer"):
        uimsg.msg_buffer(1, 0x0D, 0, 8, fixups=[(6, 0)])
    with pytest.raises(PayloadError, match="to return"):
        uimsg.msg_buffer(1, 0x0D, 0, 8, out=(4, 8))
    with pytest.raises(PayloadError, match="pointer fields"):
        uimsg.msg_buffer(1, 0x0D, 0, 64, fixups=[(0, 0)] * 9)
    with pytest.raises(PayloadError, match="1 to 256"):
        uimsg.pack_messages([], 0)
    with pytest.raises(PayloadError, match="1 to 256"):
        uimsg.pack_messages([uimsg.msg_send(1, 2)] * 257, 0)


def menu_item(depth: int, position: int, item_id: int, state: int, text: str) -> bytes:
    return struct.pack("<HHII", depth, position, item_id, state) + s(text)


def notepad_menu() -> bytes:
    items = [
        menu_item(0, 0, 0x5F4, proto.UI_MENU_POPUP, "&File"),
        menu_item(1, 0, 9, 0, "&New"),
        menu_item(1, 1, 10, 0, "&Open..."),
        menu_item(1, 2, 0, proto.UI_MENU_SEPARATOR, ""),
        menu_item(1, 3, 2, 0, "Save &As..."),
        menu_item(0, 1, 0x5F8, proto.UI_MENU_POPUP, "&Edit"),
        menu_item(1, 0, 25, proto.UI_MENU_GRAYED, "&Undo\tCtrl+Z"),
        menu_item(1, 1, 30, proto.UI_MENU_CHECKED, "&Word Wrap && more"),
    ]
    return struct.pack("<II", 0x7A4, len(items)) + b"".join(items)


def test_menu_response_and_path_lookup() -> None:
    hmenu, items = uimsg.parse_get_menu(notepad_menu(), C)
    assert hmenu == 0x7A4
    assert [item["path"] for item in items] == [
        ["File"],
        ["File", "New"],
        ["File", "Open..."],
        ["File", ""],
        ["File", "Save As..."],
        ["Edit"],
        ["Edit", "Undo"],
        ["Edit", "Word Wrap & more"],
    ]
    undo = items[6]
    assert (undo["label"], undo["accelerator"], undo["grayed"]) == (
        "Undo",
        "Ctrl+Z",
        True,
    )
    assert items[0]["submenu"] is True
    assert items[3]["separator"] is True

    found = uimsg.find_menu_item(items, ["file", "save as"])
    assert found is not None
    assert found["id"] == 2
    assert uimsg.find_menu_item(items, ["File", "Open..."]) is items[2]
    assert uimsg.find_menu_item(items, ["Edit"]) is items[5]
    assert uimsg.find_menu_item(items, ["File", "Print"]) is None
    assert uimsg.find_menu_item(items, ["Save As..."]) is None
    assert uimsg.menu_state_names(proto.UI_MENU_GRAYED | proto.UI_MENU_DEFAULT) == [
        "grayed",
        "default",
    ]
    assert uimsg.parse_invoke_menu(struct.pack("<II", 1, proto.UI_MENU_CHECKED)) == (
        True,
        proto.UI_MENU_CHECKED,
    )


def test_capture_decodes_runs_and_literals() -> None:
    red, blue = b"\x00\x00\xff", b"\xff\x00\x00"
    # Row 1: a run of three red pixels. Row 2: literal blue, red, blue.
    data = bytes([128 + 1]) + red + bytes([2]) + blue + red + blue
    width, height, pixels = uimsg.parse_capture(struct.pack("<IIB", 3, 2, 1) + data)
    assert (width, height) == (3, 2)
    assert pixels == red * 3 + blue + red + blue
    with pytest.raises(PayloadError, match="bytes of pixels"):
        uimsg.parse_capture(struct.pack("<IIB", 4, 2, 1) + data)
    with pytest.raises(PayloadError, match="inside a run"):
        uimsg.parse_capture(struct.pack("<IIB", 3, 2, 1) + data[:-2])
    with pytest.raises(PayloadError, match="unknown pixel encoding"):
        uimsg.parse_capture(struct.pack("<IIB", 3, 2, 0) + data)
    # The daemon answers E_BAD_ARGS for an empty area and sends no picture.
    with pytest.raises(PayloadError, match="a picture of 0 x 2 pixels"):
        uimsg.parse_capture(struct.pack("<IIB", 0, 2, 1))
    with pytest.raises(PayloadError, match="a picture of 3 x 0 pixels"):
        uimsg.parse_capture(struct.pack("<IIB", 3, 0, 1))


def test_png_has_the_pixels_in_rgb_order() -> None:
    red, blue = b"\x00\x00\xff", b"\xff\x00\x00"
    png = uimsg.bgr_to_png(2, 2, red + blue + blue + red)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    length = struct.unpack(">I", png[8:12])[0]
    assert png[12:16] == b"IHDR"
    assert struct.unpack(">IIBBBBB", png[16 : 16 + length]) == (2, 2, 8, 2, 0, 0, 0)
    start = png.index(b"IDAT")
    size = struct.unpack(">I", png[start - 4 : start])[0]
    raw = zlib.decompress(png[start + 4 : start + 4 + size])
    assert raw == b"\x00\xff\x00\x00\x00\x00\xff" + b"\x00\x00\x00\xff\xff\x00\x00"
    crc = struct.unpack(">I", png[start + 4 + size : start + 8 + size])[0]
    assert crc == zlib.crc32(png[start : start + 4 + size])
    assert png.endswith(b"IEND\xaeB`\x82")
    with pytest.raises(ValueError, match="does not match"):
        uimsg.bgr_to_png(2, 2, red)


def test_input_and_type_text() -> None:
    assert uimsg.input_key(0x0D, extended=True, scan_code=0x1C) == struct.pack(
        "<BBHII", 0, 2, 0x0D, 0x1C, 0
    )
    assert uimsg.input_mouse_move(-5, 7) == struct.pack(
        "<BBHII", 1, 0, 0, 0xFFFFFFFB, 7
    )
    assert uimsg.input_mouse_button(0) == struct.pack("<BBHII", 2, 0, 0, 0, 0)
    assert uimsg.parse_type_text(struct.pack("<II", 9, 1)) == (9, 1)
    with pytest.raises(PayloadError, match="exceed 4096"):
        uimsg.pack_type_text(0, bytes(4097))
    with pytest.raises(PayloadError, match="exceed 256"):
        uimsg.pack_input([uimsg.input_delay(1)] * 257)


# -- HW ------------------------------------------------------------------


def test_hw_helpers() -> None:
    assert hwmsg.parse_port_read(struct.pack("<I", 0x26)) == 0x26
    assert [hwmsg.drive_number(name) for name in ("a", "C:", "c:\\", " Z ")] == [
        0,
        2,
        2,
        25,
    ]
    for name in ("", "CD", "1"):
        with pytest.raises(ValueError, match="not a drive letter"):
            hwmsg.drive_number(name)
