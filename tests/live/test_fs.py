"""Live tests of the FS commands: through the client of the bridge and
through the MCP tools (fs_*).

The files of a test are in a directory MCP9XT below the TEMP directory of
the guest, which the fixture removes after the test. The files that
fs_upload and fs_download use on the host are in the temporary directory
of the test.
"""

from __future__ import annotations

import base64
import hashlib
import time
from typing import TYPE_CHECKING

import pytest
from conftest import seen_in_this_run
from mcp9x_bridge import fsmsg, proto
from mcp9x_bridge.errors import GuestError

if TYPE_CHECKING:
    from pathlib import Path

    from conftest import Guest, GuestRun

ERROR_FILE_NOT_FOUND = 2
ERROR_FILE_EXISTS = 80


def guest_text(codec: str) -> str:
    """Text with letters of the ANSI code page of the guest above 0x7F."""
    extra = ""
    for value in (0xB3, 0xBF, 0xD3, 0xE6, 0xF1, 0xFC):
        try:
            letter = bytes([value]).decode(codec)
        except UnicodeDecodeError:
            continue
        if letter.encode(codec, "ignore") == bytes([value]):
            extra += letter
    return f"first line {extra}\r\nsecond line\r\n"


def test_drives_and_the_windows_directory(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        windows = str(guest.system["windows_dir"])
        drives = (await guest.call("fs_drives"))["drives"]
        system_drive = next(d for d in drives if d["letter"] == windows[0].upper())
        assert system_drive["ready"] is True
        assert system_drive["total_kb"] >= system_drive["free_kb"] > 0
        assert system_drive["file_system"]

        stat = await guest.call("fs_stat", path=windows)
        assert stat["is_directory"] is True
        assert "directory" in stat["attributes"]
        listing = await guest.call("fs_list", directory=windows, max_items=5000)
        names = {entry["name"].upper() for entry in listing["entries"]}
        assert str(guest.system["system_dir"]).rpartition("\\")[2].upper() in names
        assert "." not in names
        assert ".." not in names
        few = await guest.call("fs_list", directory=windows, max_items=2)
        assert (few["truncated"], len(few["entries"])) == (True, 2)

        root = await guest.call("fs_stat", path=windows[:3])
        assert root["is_directory"] is True

    guest_run(scenario)


def test_file_round_trip_through_the_client(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        codec = guest.codec
        path = await guest.scratch_dir() + "\\CLIENT.BIN"
        data = bytes(range(256))
        written = await guest.client.request(
            proto.FS_WRITE,
            fsmsg.pack_fs_write(path, 0, proto.FS_WRITE_CREATE, data, codec),
        )
        assert fsmsg.parse_fs_write(written) == 256
        stat = fsmsg.parse_fs_stat(
            await guest.client.request(proto.FS_STAT, fsmsg.pack_path(path, codec))
        )
        assert (stat["size"], stat["is_directory"]) == (256, False)
        assert stat["modified"] is not None
        size, part = fsmsg.parse_fs_read(
            await guest.client.request(
                proto.FS_READ, fsmsg.pack_fs_read(path, 250, 100, codec)
            )
        )
        assert (size, part) == (256, data[250:])
        with pytest.raises(GuestError) as existing:
            await guest.client.request(
                proto.FS_WRITE,
                fsmsg.pack_fs_write(path, 0, proto.FS_WRITE_NEW, b"x", codec),
            )
        assert (existing.value.status, existing.value.code) == (
            proto.E_WIN32,
            ERROR_FILE_EXISTS,
        )
        await guest.client.request(proto.FS_DELETE, fsmsg.pack_path(path, codec))
        with pytest.raises(GuestError) as missing:
            await guest.client.request(proto.FS_STAT, fsmsg.pack_path(path, codec))
        assert (missing.value.status, missing.value.code) == (
            proto.E_WIN32,
            ERROR_FILE_NOT_FOUND,
        )
        with pytest.raises(GuestError) as no_flag:
            await guest.client.request(
                proto.FS_WRITE, fsmsg.pack_fs_write(path, 0, 0, b"x", codec)
            )
        assert no_flag.value.status == proto.E_WIN32

    guest_run(scenario)


def test_text_file_through_the_tools(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        directory = await guest.scratch_dir()
        path = directory + "\\NOTES.TXT"
        text = guest_text(guest.codec)
        raw = text.encode(guest.codec)

        created = await guest.call("fs_write", path=path, content=text)
        assert (created["bytes_written"], created["requests"]) == (len(raw), 1)
        whole = await guest.call("fs_read", path=path)
        assert whole["text"] == text
        assert (whole["size"], whole["bytes"], whole["eof"]) == (
            len(raw),
            len(raw),
            True,
        )
        as_bytes = await guest.call("fs_read", path=path, encoding="base64")
        assert base64.b64decode(as_bytes["base64"]) == raw
        part = await guest.call("fs_read", path=path, offset=6, length=4)
        assert (part["text"], part["eof"]) == ("line", False)

        listing = await guest.call("fs_list", directory=directory, pattern="*.TXT")
        (entry,) = listing["entries"]
        assert (entry["name"].upper(), entry["size"]) == ("NOTES.TXT", len(raw))
        assert entry["is_directory"] is False
        assert entry["modified"] is not None

        await guest.call("fs_write", path=path, content="FIRST", mode="patch")
        await guest.call("fs_write", path=path, content="end\r\n", mode="append")
        changed = await guest.call("fs_read", path=path)
        assert changed["text"] == "FIRST" + text[5:] + "end\r\n"

        exists = await guest.error("fs_write", path=path, content="x", mode="new")
        assert f"E_WIN32 {ERROR_FILE_EXISTS}" in exists
        replaced = await guest.call("fs_write", path=path, content="")
        assert replaced["bytes_written"] == 0
        assert (await guest.call("fs_stat", path=path))["size"] == 0

        await guest.call("fs_delete", path=path)
        gone = await guest.error("fs_stat", path=path)
        assert f"E_WIN32 {ERROR_FILE_NOT_FOUND}" in gone
        no_file = await guest.error("fs_write", path=path, content="x", mode="patch")
        assert "E_WIN32" in no_file

    guest_run(scenario)


def test_file_larger_than_one_request(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        path = await guest.scratch_dir() + "\\LARGE.BIN"
        # More than one FS_READ can return (1048576 bytes), and many frames.
        data = hashlib.sha256(b"mcp9x").digest() * 37500  # 1200000 bytes
        written = await guest.call(
            "fs_write",
            path=path,
            content=base64.b64encode(data).decode("ascii"),
            encoding="base64",
        )
        assert written["bytes_written"] == len(data)
        assert written["requests"] > len(data) // guest.session.max_payload
        assert (await guest.call("fs_stat", path=path))["size"] == len(data)
        back = await guest.call(
            "fs_read", path=path, length=2 * 1024 * 1024, encoding="base64"
        )
        assert (back["size"], back["bytes"], back["eof"]) == (
            len(data),
            len(data),
            True,
        )
        assert base64.b64decode(back["base64"]) == data
        tail = await guest.call(
            "fs_read", path=path, offset=len(data) - 3, length=64, encoding="base64"
        )
        assert base64.b64decode(tail["base64"]) == data[-3:]
        assert tail["eof"] is True

    guest_run(scenario)


def test_file_copies_between_the_host_and_the_guest(
    guest_run: GuestRun, tmp_path: Path
) -> None:
    # The data has every byte value and is longer than the 262144 bytes
    # that one FS_READ request of fs_download asks for.
    data = bytes(range(256)) + hashlib.sha256(b"mcp9x").digest() * 37500
    digest = hashlib.sha256(data).hexdigest()
    short = b"\x00\xff\x1a short\r\n"
    # The directory of the file transfers of this bridge (host_dir).
    host_dir = tmp_path / "transfer"
    host_dir.mkdir()
    outside = tmp_path / "outside.bin"
    outside.write_bytes(b"outside")
    (host_dir / "source.bin").write_bytes(data)
    (host_dir / "small").write_bytes(short)
    (host_dir / "link-out").symlink_to(outside)

    async def scenario(guest: Guest) -> None:
        path = await guest.scratch_dir() + "\\COPY.BIN"
        started = time.monotonic()
        up = await guest.call("fs_upload", host_path="source.bin", guest_path=path)
        up_seconds = time.monotonic() - started
        assert (up["bytes"], up["sha256"]) == (len(data), digest)
        assert up["requests"] > len(data) // guest.session.max_payload
        assert (await guest.call("fs_stat", path=path))["size"] == len(data)
        started = time.monotonic()
        down = await guest.call("fs_download", guest_path=path, host_path="back.bin")
        down_seconds = time.monotonic() - started
        assert (host_dir / "back.bin").read_bytes() == data
        assert (down["bytes"], down["sha256"]) == (len(data), digest)
        assert down["requests"] == 5
        seen_in_this_run(
            f"{len(data)} bytes: fs_upload {up_seconds:.1f} s in {up['requests']} "
            f"requests, fs_download {down_seconds:.1f} s in 5 requests"
        )

        # Without `overwrite` a file that exists stays, on each side.
        exists = await guest.error("fs_upload", host_path="small", guest_path=path)
        assert f"E_WIN32 {ERROR_FILE_EXISTS}" in exists
        assert (await guest.call("fs_stat", path=path))["size"] == len(data)
        kept = await guest.error("fs_download", guest_path=path, host_path="small")
        assert "exists on the bridge host" in kept
        assert (host_dir / "small").read_bytes() == short

        # With `overwrite` the copy replaces the whole file.
        await guest.call(
            "fs_upload", host_path="small", guest_path=path, overwrite=True
        )
        whole = await guest.call("fs_read", path=path, encoding="base64")
        assert base64.b64decode(whole["base64"]) == short
        await guest.call(
            "fs_download", guest_path=path, host_path="back.bin", overwrite=True
        )
        assert (host_dir / "back.bin").read_bytes() == short

        # A path that leaves the directory is refused in both directions.
        for host_path in (str(outside), "../outside.bin", "link-out"):
            up_out = await guest.error(
                "fs_upload", host_path=host_path, guest_path=path + "X"
            )
            assert "must be a file in" in up_out
            down_out = await guest.error(
                "fs_download", guest_path=path, host_path=host_path, overwrite=True
            )
            assert "must be a file in" in down_out or "symbolic link" in down_out
        assert outside.read_bytes() == b"outside"
        assert not await guest.exists(path + "X")

        # A file that the guest lacks leaves nothing on the host.
        missing = await guest.error(
            "fs_download", guest_path=path + "X", host_path="none.bin"
        )
        assert f"E_WIN32 {ERROR_FILE_NOT_FOUND}" in missing
        left = sorted(entry.name for entry in host_dir.iterdir())
        assert left == ["back.bin", "link-out", "small", "source.bin"]
        assert sorted(entry.name for entry in tmp_path.iterdir()) == [
            "outside.bin",
            "transfer",
        ]

    guest_run(scenario, host_dir=host_dir)


def test_file_tools_of_a_bridge_without_host_dir(
    guest_run: GuestRun, tmp_path: Path
) -> None:
    source = tmp_path / "source.bin"
    source.write_bytes(b"of the host")

    async def scenario(guest: Guest) -> None:
        path = await guest.scratch_dir() + "\\COPY.BIN"
        await guest.call("fs_write", path=path, content="of the guest")
        up = await guest.error(
            "fs_upload", host_path=str(source), guest_path=path + "X"
        )
        down = await guest.error(
            "fs_download", guest_path=path, host_path=str(tmp_path / "back.bin")
        )
        for text in (up, down):
            assert "names no directory for the file transfers" in text
        assert not await guest.exists(path + "X")
        assert sorted(entry.name for entry in tmp_path.iterdir()) == ["source.bin"]
        assert (await guest.call("sys_info"))["host_dir"] is None

    guest_run(scenario)


def test_directories_and_moves(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        directory = await guest.scratch_dir()
        sub = directory + "\\SUB"
        await guest.call("fs_mkdir", path=sub)
        assert (await guest.call("fs_stat", path=sub))["is_directory"] is True
        again = await guest.error("fs_mkdir", path=sub)
        assert "E_WIN32" in again

        long_name = sub + "\\Long file name.txt"
        await guest.call("fs_write", path=long_name, content="x")
        listing = await guest.call("fs_list", directory=sub)
        (entry,) = listing["entries"]
        assert entry["name"] == "Long file name.txt"
        # A name that is no 8.3 name has a short name beside it.
        assert 0 < len(entry["short_name"]) <= 12
        assert " " not in entry["short_name"]

        not_empty = await guest.error("fs_rmdir", path=sub)
        assert "E_WIN32" in not_empty
        assert await guest.exists(sub)

        moved = sub + "\\MOVED.TXT"
        await guest.call("fs_move", source=long_name, destination=moved)
        assert not await guest.exists(long_name)
        assert (await guest.call("fs_read", path=moved))["text"] == "x"
        renamed = directory + "\\RENAMED"
        await guest.call("fs_move", source=sub, destination=renamed)
        assert await guest.exists(renamed + "\\MOVED.TXT")
        missing = await guest.error(
            "fs_move", source=sub, destination=directory + "\\X"
        )
        assert "E_WIN32" in missing

        await guest.call("fs_delete", path=renamed + "\\MOVED.TXT")
        await guest.call("fs_rmdir", path=renamed)
        assert not await guest.exists(renamed)
        empty = await guest.call("fs_list", directory=directory)
        assert empty["entries"] == []
        no_match = await guest.call("fs_list", directory=directory, pattern="*.XYZ")
        assert no_match["entries"] == []
        no_directory = await guest.error("fs_list", directory=sub)
        assert "E_WIN32" in no_directory

    guest_run(scenario)


def test_scratch_directory_is_removed_after_a_test(guest_run: GuestRun) -> None:
    made: list[str] = []

    async def make(guest: Guest) -> None:
        made.append(await guest.scratch_dir())
        await guest.call("fs_write", path=made[0] + "\\LEFT.TXT", content="x")
        await guest.call("fs_mkdir", path=made[0] + "\\DIR")
        await guest.call("fs_write", path=made[0] + "\\DIR\\IN.TXT", content="x")

    async def look(guest: Guest) -> None:
        assert not await guest.exists(made[0])

    guest_run(make)
    guest_run(look)
