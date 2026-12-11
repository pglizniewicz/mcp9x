"""The file tools, through an MCP client in process and the fake daemon."""

from __future__ import annotations

import base64
from pathlib import Path

import pytest
from fakeguest import FakeGuest
from mcp9x_bridge import proto
from mcp9x_bridge.audit import AuditLog
from support import audit_lines, sent, tool_commands, tools_for

POLISH = "Za\u017c\u00f3\u0142\u0107 g\u0119\u015bl\u0105 ja\u017a\u0144\r\n"


async def test_fs_list_describes_the_entries(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        root = await tools.call("fs_list", directory="C:\\")
        batch = await tools.call("fs_list", directory="C:\\", pattern="*.bat")
        cut = await tools.call("fs_list", directory="C:\\", max_items=2)
        missing = await tools.error("fs_list", directory="C:\\NOWHERE")
    entries = {entry["name"]: entry for entry in root["entries"]}
    assert root["truncated"] is False
    assert {"WINDOWS", "AUTOEXEC.BAT", "Program Files", "MSDOS.SYS"} <= set(entries)
    assert entries["Program Files"]["short_name"] == "PROGRA~1"
    assert entries["Program Files"]["is_directory"] is True
    assert entries["WINDOWS"]["short_name"] == ""
    assert entries["MSDOS.SYS"]["attributes"] == ["readonly", "hidden", "system"]
    assert entries["AUTOEXEC.BAT"]["size"] == 11
    assert entries["AUTOEXEC.BAT"]["modified"].startswith("1998-05-11T20:")
    assert [entry["name"] for entry in batch["entries"]] == ["AUTOEXEC.BAT"]
    assert (cut["truncated"], len(cut["entries"])) == (True, 2)
    assert "E_WIN32 3 (path not found)" in missing


async def test_fs_stat_of_a_file_a_root_and_a_missing_path(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        file = await tools.call("fs_stat", path="C:\\WINDOWS\\WIN.INI")
        root = await tools.call("fs_stat", path="C:\\")
        missing = await tools.error("fs_stat", path="C:\\WINDOWS\\NONE.TXT")
        relative = await tools.error("fs_stat", path="WIN.INI")
    assert (file["is_directory"], file["size"]) == (False, 18)
    assert file["attributes"] == ["archive"]
    assert file["modified"] == file["created"]
    assert root == {
        "path": "C:\\",
        "is_directory": True,
        "size": 0,
        "attributes": ["directory"],
        "created": None,
        "accessed": None,
        "modified": None,
    }
    assert "E_WIN32 2 (file or name not found)" in missing
    assert "full path with a drive letter" in relative
    # The relative path was refused by the bridge.
    assert sent(guest, proto.FS_STAT) == 3


async def test_fs_read_decodes_text_in_the_code_page_of_the_guest(
    guest: FakeGuest,
) -> None:
    guest.win.files.put("C:\\WINDOWS\\TEMP\\PL.TXT", POLISH.encode("cp1250"))
    async with tools_for(guest) as tools:
        whole = await tools.call("fs_read", path="C:\\WINDOWS\\TEMP\\PL.TXT")
        part = await tools.call(
            "fs_read", path="C:\\WINDOWS\\TEMP\\PL.TXT", offset=7, length=5
        )
        raw = await tools.call(
            "fs_read", path="C:\\WINDOWS\\TEMP\\PL.TXT", encoding="base64"
        )
        bad = await tools.error("fs_read", path="C:\\WINDOWS", encoding="hex")
        directory = await tools.error("fs_read", path="C:\\WINDOWS")
    assert whole["text"] == POLISH
    assert (whole["size"], whole["bytes"], whole["eof"]) == (19, 19, True)
    assert (part["text"], part["offset"], part["eof"]) == (
        "g\u0119\u015bl\u0105",
        7,
        False,
    )
    assert base64.b64decode(raw["base64"]) == POLISH.encode("cp1250")
    assert "encoding must be" in bad
    assert "E_WIN32 5 (access denied)" in directory


async def test_fs_read_takes_a_long_range_in_several_requests(guest: FakeGuest) -> None:
    data = bytes(range(256)) * 10240  # 2.5 MiB
    guest.win.files.put("C:\\BIG.BIN", data)
    async with tools_for(guest) as tools:
        result = await tools.call(
            "fs_read", path="C:\\BIG.BIN", length=8 * 1024 * 1024, encoding="base64"
        )
        head = await tools.call(
            "fs_read", path="C:\\BIG.BIN", length=1500000, encoding="base64"
        )
        too_long = await tools.error("fs_read", path="C:\\BIG.BIN", length=9000000)
    assert base64.b64decode(result["base64"]) == data
    assert (result["size"], result["eof"]) == (len(data), True)
    assert base64.b64decode(head["base64"]) == data[:1500000]
    assert head["eof"] is False
    assert "length must be from 1 to" in too_long
    # 2.5 MiB in parts of at most 1 MiB, then 1.5 MB in two parts.
    assert sent(guest, proto.FS_READ) == 3 + 2


async def test_fs_write_modes(guest: FakeGuest) -> None:
    path = "C:\\WINDOWS\\TEMP\\\u017b\u00d3\u0141W.TXT"
    files = guest.win.files
    async with tools_for(guest) as tools:
        created = await tools.call("fs_write", path=path, content=POLISH)
        assert bytes(files.get(path).data) == POLISH.encode("cp1250")
        exists = await tools.error("fs_write", path=path, content="x", mode="new")
        patched = await tools.call(
            "fs_write", path=path, content="XY", mode="patch", offset=2
        )
        assert bytes(files.get(path).data)[:6] == b"ZaXY\xb3\xe6"
        appended = await tools.call(
            "fs_write",
            path=path,
            content=base64.b64encode(b"\x00\x01").decode(),
            encoding="base64",
            mode="append",
        )
        assert bytes(files.get(path).data)[-4:] == b"\r\n\x00\x01"
        replaced = await tools.call("fs_write", path=path, content="")
        assert bytes(files.get(path).data) == b""
        fresh = await tools.call(
            "fs_write", path="C:\\WINDOWS\\TEMP\\NEW.TXT", content="n", mode="new"
        )
        no_file = await tools.error(
            "fs_write", path="C:\\WINDOWS\\TEMP\\NONE.TXT", content="x", mode="patch"
        )
        bad_mode = await tools.error("fs_write", path=path, content="x", mode="w")
        bad_offset = await tools.error("fs_write", path=path, content="x", offset=3)
        bad_base64 = await tools.error(
            "fs_write", path=path, content="***", encoding="base64"
        )
    assert created["bytes_written"] == 19
    assert (created["mode"], created["requests"]) == ("create", 1)
    assert "E_WIN32 80 (the file exists)" in exists
    assert (patched["offset"], patched["bytes_written"]) == (2, 2)
    assert (appended["offset"], appended["bytes_written"]) == (19, 2)
    assert (replaced["bytes_written"], fresh["bytes_written"]) == (0, 1)
    assert "E_WIN32 2" in no_file
    assert "mode must be one of" in bad_mode
    assert "offset applies to the mode 'patch'" in bad_offset
    assert "not valid base64" in bad_base64


async def test_fs_write_sends_large_content_in_parts(guest: FakeGuest) -> None:
    data = bytes(range(256)) * 800  # 204800 bytes; the frame cap is 65536
    async with tools_for(guest) as tools:
        result = await tools.call(
            "fs_write",
            path="C:\\BIG.BIN",
            content=base64.b64encode(data).decode(),
            encoding="base64",
        )
    assert bytes(guest.win.files.get("C:\\BIG.BIN").data) == data
    assert result["bytes_written"] == len(data)
    assert result["requests"] == sent(guest, proto.FS_WRITE) == 4


async def test_text_outside_the_code_page_is_refused_before_a_request(
    guest: FakeGuest,
) -> None:
    async with tools_for(guest) as tools:
        content = await tools.error(
            "fs_write", path="C:\\A.TXT", content="price: 5 \u20bd"
        )
        name = await tools.error("fs_stat", path="C:\\\u65e5\u672c.TXT")
    assert "'\u20bd'" in content
    assert "code page 1250 of the guest" in content
    assert "'\u65e5\u672c'" in name
    assert sent(guest, proto.FS_WRITE) == sent(guest, proto.FS_STAT) == 0


async def test_fs_delete_mkdir_rmdir_and_move(guest: FakeGuest) -> None:
    files = guest.win.files
    async with tools_for(guest) as tools:
        made = await tools.call("fs_mkdir", path="C:\\WORK")
        again = await tools.error("fs_mkdir", path="C:\\WORK")
        await tools.call("fs_write", path="C:\\WORK\\A.TXT", content="a")
        full = await tools.error("fs_rmdir", path="C:\\WORK")
        moved = await tools.call(
            "fs_move", source="C:\\WORK\\A.TXT", destination="C:\\WORK\\B.TXT"
        )
        taken = await tools.error(
            "fs_move", source="C:\\WORK\\B.TXT", destination="C:\\AUTOEXEC.BAT"
        )
        assert "C:\\WORK\\B.TXT" in files.nodes
        assert "C:\\WORK\\A.TXT" not in files.nodes
        deleted = await tools.call("fs_delete", path="C:\\WORK\\B.TXT")
        protected = await tools.error("fs_delete", path="C:\\MSDOS.SYS")
        removed = await tools.call("fs_rmdir", path="C:\\WORK")
    assert made == {"path": "C:\\WORK", "ok": True}
    assert "E_WIN32 183 (the name exists already)" in again
    assert "E_WIN32 145 (the directory is not empty)" in full
    assert moved["ok"] is deleted["ok"] is removed["ok"] is True
    assert "E_WIN32 183" in taken
    assert "E_WIN32 5 (access denied)" in protected
    assert "C:\\WORK" not in files.nodes


async def test_fs_drives(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        drives = (await tools.call("fs_drives"))["drives"]
    assert drives[0] == {
        "letter": "A",
        "type": "removable",
        "ready": False,
        "total_kb": 0,
        "free_kb": 0,
        "label": "",
        "file_system": "",
    }
    assert drives[1]["label"] == "\u017b\u00d3\u0141W"
    assert (drives[1]["type"], drives[1]["file_system"]) == ("fixed", "FAT32")
    assert drives[2]["type"] == "cdrom"


async def test_write_class_off_on_the_bridge_sends_nothing(guest: FakeGuest) -> None:
    async with tools_for(guest, write_classes=0) as tools:
        for name, arguments in (
            ("fs_write", {"path": "C:\\A.TXT", "content": "x"}),
            ("fs_delete", {"path": "C:\\AUTOEXEC.BAT"}),
            ("fs_mkdir", {"path": "C:\\D"}),
            ("fs_rmdir", {"path": "C:\\MCP9X"}),
            ("fs_move", {"source": "C:\\AUTOEXEC.BAT", "destination": "C:\\A.BAK"}),
        ):
            text = await tools.error(name, **arguments)
            assert (
                "write class general is off in the configuration of the bridge" in text
            )
            assert "Nothing was sent" in text
        # The refusal needs no session.
        assert guest.connections == 0
        listing = await tools.call("fs_list", directory="C:\\")
    assert len(listing["entries"]) > 3
    assert tool_commands(guest) == [proto.FS_LIST]


async def test_write_class_off_on_the_daemon_sends_no_request(guest: FakeGuest) -> None:
    guest.write_classes = 0
    async with tools_for(guest) as tools:
        text = await tools.error("fs_delete", path="C:\\AUTOEXEC.BAT")
    assert "write class general is off on the daemon" in text
    assert "key General" in text
    assert tool_commands(guest) == []
    assert "C:\\AUTOEXEC.BAT" in guest.win.files.nodes


async def test_missing_capability_is_refused_before_a_request(guest: FakeGuest) -> None:
    guest.caps &= ~proto.CAP_FS
    async with tools_for(guest) as tools:
        text = await tools.error("fs_list", directory="C:\\")
    assert "no file commands (CAP_FS)" in text
    assert tool_commands(guest) == []


async def test_destructive_calls_go_to_the_audit_log(
    guest: FakeGuest, tmp_path: Path
) -> None:
    log = tmp_path / "audit.jsonl"
    audit = AuditLog(log)
    long_text = "0123456789" * 40
    async with tools_for(guest, audit=audit) as tools:
        await tools.call("fs_list", directory="C:\\")
        await tools.call("fs_write", path="C:\\A.TXT", content="short")
        await tools.call("fs_write", path="C:\\B.TXT", content=long_text)
        await tools.error("fs_delete", path="C:\\NONE.TXT")
        guest.write_classes = 0
    lines = audit_lines(log)
    assert [(line["tool"], line["status"]) for line in lines] == [
        ("fs_write", "OK"),
        ("fs_write", "OK"),
        ("fs_delete", "E_WIN32"),
    ]
    assert all(line["destructive"] is True for line in lines)
    assert lines[0]["arguments"]["content"] == "short"
    # A long text is logged as its length and digest.
    assert lines[1]["arguments"]["content"]["length"] == 400
    assert len(lines[1]["arguments"]["content"]["sha256"]) == 64
    assert lines[2]["arguments"] == {"path": "C:\\NONE.TXT"}


async def test_refused_calls_are_logged_too(guest: FakeGuest, tmp_path: Path) -> None:
    log = tmp_path / "audit.jsonl"
    async with tools_for(guest, audit=AuditLog(log), write_classes=0) as tools:
        await tools.error("fs_delete", path="C:\\AUTOEXEC.BAT")
    (line,) = audit_lines(log)
    assert (line["tool"], line["status"], line["destructive"]) == (
        "fs_delete",
        "refused",
        True,
    )


async def test_lost_connection_of_a_change_is_not_sent_again(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        # The handshake passes; the response to the request is not sent.
        guest.drop_after_frames = 2
        text = await tools.error("fs_delete", path="C:\\AUTOEXEC.BAT")
        assert "unknown whether the guest made the change" in text
        assert "sys_health" in text
        assert sent(guest, proto.FS_DELETE) == 1
        # The fake made the change before the connection ended.
        assert "C:\\AUTOEXEC.BAT" not in guest.win.files.nodes
        again = await tools.error("fs_delete", path="C:\\AUTOEXEC.BAT")
    assert "E_WIN32 2" in again


async def test_lost_connection_of_a_read_is_sent_again(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        guest.drop_after_frames = 2
        stat = await tools.call("fs_stat", path="C:\\AUTOEXEC.BAT")
    assert stat["size"] == 11
    assert sent(guest, proto.FS_STAT) == 2
    assert guest.sessions == 2


async def test_guest_that_is_down_gives_a_clear_error(guest: FakeGuest) -> None:
    async with tools_for(guest) as tools:
        await guest.stop()
        text = await tools.error("fs_list", directory="C:\\")
    assert "No session with the guest" in text
    assert "State worker_down" in text


@pytest.mark.parametrize("status", [proto.E_UI_STALLED])
async def test_stall_reaches_the_process_tools_only(
    guest: FakeGuest, status: int
) -> None:
    guest.set_ui_stalled(True)
    async with tools_for(guest) as tools:
        listing = await tools.call("fs_list", directory="C:\\")
        text = await tools.error("proc_kill", pid=5)
    assert listing["entries"]
    assert proto.STATUS_NAMES[status] in text
    assert "Win16Mutex" in text
