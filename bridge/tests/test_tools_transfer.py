"""fs_upload and fs_download, through an MCP client in process and the
fake daemon: the copy itself, the one directory of the bridge host that
the two tools work in (the key host_dir of the configuration), and what
a copy that fails leaves on each side."""

from __future__ import annotations

import asyncio
import errno
import hashlib
import os
import re
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from fakeguest import FakeGuest
from mcp import Client
from mcp9x_bridge import fsmsg, proto, server, tools_fs
from mcp9x_bridge.audit import AuditLog
from mcp9x_bridge.runtime import Bridge, Refusal
from support import (
    Tools,
    audit_lines,
    config_for,
    sent,
    tool_commands,
    tools_for,
)

# DATA has 204800 bytes with every byte value; the frame cap of the fake
# is 65536.
DATA = bytes(range(256)) * 800
GUEST_FILE = "C:\\WINDOWS\\TEMP\\COPY.BIN"
NO_HOST_DIR = "names no directory for the file transfers (key host_dir of the table"


@pytest.fixture
def tmp_path(tmp_path: Path) -> Path:
    """The directory of the test as a path without symbolic links: the
    tools report the files of the host in that form."""
    return tmp_path.resolve()


@pytest.fixture
def host_dir(tmp_path: Path) -> Path:
    """The directory of the file transfers, below the directory of the test."""
    directory = tmp_path / "transfer"
    directory.mkdir()
    return directory


@asynccontextmanager
async def transfer(
    guest: FakeGuest, host_dir: Path, **overrides: Any
) -> AsyncIterator[Tools]:
    """The tools of a bridge whose configuration names `host_dir`."""
    async with tools_for(guest, host_dir=host_dir, **overrides) as tools:
        yield tools


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def left_in(directory: Path) -> list[str]:
    """The names in a directory of the host, with the hidden ones."""
    return sorted(entry.name for entry in directory.iterdir())


async def test_both_tools_are_refused_without_host_dir(
    guest: FakeGuest, tmp_path: Path
) -> None:
    log = tmp_path / "audit.jsonl"
    source = tmp_path / "in.bin"
    source.write_bytes(b"inside")
    guest.win.files.put(GUEST_FILE, b"from the guest")
    async with tools_for(guest, audit=AuditLog(log)) as tools:
        up = await tools.error(
            "fs_upload", host_path=str(source), guest_path=GUEST_FILE
        )
        down = await tools.error(
            "fs_download", guest_path=GUEST_FILE, host_path=str(tmp_path / "out.bin")
        )
        over = await tools.error(
            "fs_download", guest_path=GUEST_FILE, host_path=str(source), overwrite=True
        )
        # The bridge refused at once and opened no session with the daemon.
        assert guest.connections == 0
        info = await tools.call("sys_info")
    for text in (up, down, over):
        assert NO_HOST_DIR in text
        assert "No file of the bridge host was read or written" in text
    assert info["host_dir"] is None
    assert tool_commands(guest) == []
    assert bytes(guest.win.files.get(GUEST_FILE).data) == b"from the guest"
    assert source.read_bytes() == b"inside"
    assert left_in(tmp_path) == ["audit.jsonl", "in.bin"]
    lines = audit_lines(log)
    assert [(line["tool"], line["status"], line["destructive"]) for line in lines] == [
        ("fs_upload", "refused", True),
        ("fs_download", "refused", True),
        ("fs_download", "refused", True),
    ]


async def test_the_missing_host_dir_is_named_before_a_write_class(
    guest: FakeGuest, tmp_path: Path
) -> None:
    async with tools_for(guest, write_classes=0) as tools:
        text = await tools.error(
            "fs_upload", host_path=str(tmp_path / "in.bin"), guest_path=GUEST_FILE
        )
    assert NO_HOST_DIR in text
    assert guest.connections == 0


def test_host_source_and_host_target_require_host_dir_themselves() -> None:
    # The tools check for the key before every other check, and the
    # functions that resolve the paths check for it again.
    with pytest.raises(Refusal, match="names no directory for the file transfers"):
        tools_fs.host_source("in.bin", None)
    with pytest.raises(Refusal, match="names no directory for the file transfers"):
        tools_fs.host_target("out.bin", None, False)


async def test_a_host_dir_that_is_gone_refuses_both_tools(
    guest: FakeGuest, tmp_path: Path
) -> None:
    gone = tmp_path / "gone"
    file = tmp_path / "file"
    file.write_bytes(b"")
    guest.win.files.put(GUEST_FILE, b"from the guest")
    async with transfer(guest, gone) as tools:
        up = await tools.error("fs_upload", host_path="in.bin", guest_path=GUEST_FILE)
        down = await tools.error("fs_download", guest_path=GUEST_FILE, host_path="o")
    async with transfer(guest, file) as tools:
        not_directory = [
            await tools.error("fs_upload", host_path="in.bin", guest_path=GUEST_FILE),
            await tools.error("fs_download", guest_path=GUEST_FILE, host_path="o"),
        ]
    for text in (up, down):
        assert f"The directory {gone} of the file transfers" in text
        assert "cannot be used: No such file or directory" in text
    for text in not_directory:
        assert (
            f"{file}, which the key host_dir of the configuration of the bridge" in text
        )
        assert "is not a directory" in text
    assert tool_commands(guest) == []
    assert left_in(tmp_path) == ["file"]


async def test_fs_upload_copies_a_file_in_parts(
    guest: FakeGuest, host_dir: Path
) -> None:
    source = host_dir / "copy.bin"
    source.write_bytes(DATA)
    async with transfer(guest, host_dir) as tools:
        info = await tools.call("sys_info")
        result = await tools.call(
            "fs_upload", host_path="copy.bin", guest_path=GUEST_FILE
        )
        full = await tools.call(
            "fs_upload", host_path=str(source), guest_path="C:\\FULL.BIN"
        )
    assert info["host_dir"] == str(host_dir)
    assert bytes(guest.win.files.get(GUEST_FILE).data) == DATA
    assert result == {
        "host_path": str(source),
        "guest_path": GUEST_FILE,
        "bytes": len(DATA),
        "sha256": sha(DATA),
        "requests": 4,
    }
    # A full path that leads into the directory names the same file.
    assert (full["host_path"], full["sha256"]) == (str(source), sha(DATA))
    assert sent(guest, proto.FS_WRITE) == 8
    assert source.read_bytes() == DATA


async def test_fs_upload_of_an_empty_file_makes_an_empty_file(
    guest: FakeGuest, host_dir: Path
) -> None:
    (host_dir / "empty.bin").write_bytes(b"")
    async with transfer(guest, host_dir) as tools:
        result = await tools.call(
            "fs_upload", host_path="empty.bin", guest_path=GUEST_FILE
        )
    assert bytes(guest.win.files.get(GUEST_FILE).data) == b""
    assert (result["bytes"], result["sha256"], result["requests"]) == (0, sha(b""), 1)


async def test_fs_upload_keeps_an_existing_file_unless_overwrite(
    guest: FakeGuest, host_dir: Path
) -> None:
    (host_dir / "new.bat").write_bytes(b"REM\r\n")
    path = "C:\\AUTOEXEC.BAT"
    async with transfer(guest, host_dir) as tools:
        exists = await tools.error("fs_upload", host_path="new.bat", guest_path=path)
        assert bytes(guest.win.files.get(path).data) == b"@ECHO OFF\r\n"
        result = await tools.call(
            "fs_upload", host_path="new.bat", guest_path=path, overwrite=True
        )
    assert "E_WIN32 80 (the file exists)" in exists
    assert "it was not changed" in exists
    assert "overwrite true" in exists
    # The shorter content replaced the whole file.
    assert bytes(guest.win.files.get(path).data) == b"REM\r\n"
    assert result["bytes"] == 5


async def test_a_name_that_starts_with_a_tilde_is_a_name_in_host_dir(
    guest: FakeGuest, host_dir: Path
) -> None:
    # Windows gives temporary files such names.
    (host_dir / "~DF1.TMP").write_bytes(b"inside")
    (host_dir / "~").mkdir()
    async with transfer(guest, host_dir) as tools:
        up = await tools.call("fs_upload", host_path="~DF1.TMP", guest_path="C:\\A.TMP")
        dotted = await tools.call(
            "fs_upload", host_path="./~DF1.TMP", guest_path="C:\\B.TMP"
        )
        down = await tools.call(
            "fs_download", guest_path="C:\\A.TMP", host_path="~/~OUT.TMP"
        )
    assert up["host_path"] == dotted["host_path"] == str(host_dir / "~DF1.TMP")
    assert down["host_path"] == str(host_dir / "~" / "~OUT.TMP")
    assert (host_dir / "~" / "~OUT.TMP").read_bytes() == b"inside"


async def test_fs_upload_takes_a_regular_file_only(
    guest: FakeGuest, host_dir: Path
) -> None:
    (host_dir / "sub").mkdir()
    os.mkfifo(host_dir / "pipe")
    async with transfer(guest, host_dir) as tools:
        missing = await tools.error(
            "fs_upload", host_path="none.bin", guest_path=GUEST_FILE
        )
        directory = await tools.error(
            "fs_upload", host_path="sub", guest_path=GUEST_FILE
        )
        # The open of a FIFO without a writer would block for ever.
        async with asyncio.timeout(10):
            pipe = await tools.error(
                "fs_upload", host_path="pipe", guest_path=GUEST_FILE
            )
        empty = await tools.error("fs_upload", host_path="", guest_path=GUEST_FILE)
        guest_relative = await tools.error(
            "fs_upload", host_path="none.bin", guest_path="COPY.BIN"
        )
    assert "cannot be read: No such file or directory" in missing
    assert f"{host_dir / 'sub'} of the bridge host is not a regular file" in directory
    assert f"{host_dir / 'pipe'} of the bridge host is not a regular file" in pipe
    assert "must name a file" in empty
    assert "guest_path must be a full path with a drive letter" in guest_relative
    # Nothing of these calls reached the daemon.
    assert tool_commands(guest) == []
    assert "C:\\WINDOWS\\TEMP\\COPY.BIN" not in guest.win.files.nodes


def test_fs_upload_opens_a_regular_file_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipe = tmp_path / "pipe"
    os.mkfifo(pipe)
    refused = (pipe, tmp_path, Path("/dev/null"))
    opened: list[Any] = []
    open_file = os.open

    def recording_open(path: Any, *args: Any, **kwargs: Any) -> int:
        if path in refused:
            opened.append(path)
        return open_file(path, *args, **kwargs)

    monkeypatch.setattr(os, "open", recording_open)
    for path in refused:
        with pytest.raises(Refusal, match="is not a regular file"):
            tools_fs._open_source(path)
    # The open of a device file can act on the device: none was opened.
    assert opened == []


def test_fs_upload_closes_a_file_whose_status_it_cannot_read(
    host_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = host_dir / "copy.bin"
    path.write_bytes(DATA)
    opened: list[int] = []
    open_, fstat = os.open, os.fstat

    def open_and_note(*args: Any, **kwargs: Any) -> int:
        opened.append(open_(*args, **kwargs))
        return opened[-1]

    def stale(_fd: int) -> os.stat_result:
        raise OSError(errno.ESTALE, "Stale file handle")

    monkeypatch.setattr(os, "open", open_and_note)
    monkeypatch.setattr(os, "fstat", stale)
    with pytest.raises(Refusal, match="cannot be read: Stale file handle"):
        tools_fs._open_source(path)
    monkeypatch.undo()
    (fd,) = opened
    # The descriptor is closed.
    with pytest.raises(OSError, match="Bad file descriptor"):
        fstat(fd)


def test_fs_upload_refuses_what_took_the_place_of_its_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    regular = tmp_path / "regular"
    regular.write_bytes(b"inside")
    pipe = tmp_path / "pipe"
    os.mkfifo(pipe)
    link = tmp_path / "link"
    link.symlink_to(regular)
    stat_file = os.stat
    of_a_regular_file = stat_file(regular)

    def stat_before_the_change(path: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        # os.stat reports a regular file for the path, and the name
        # belongs to a FIFO when the file is opened.
        if path == pipe:
            return of_a_regular_file
        return stat_file(path, *args, **kwargs)

    monkeypatch.setattr(os, "stat", stat_before_the_change)
    outcome: list[str] = []
    done = threading.Event()

    def open_the_pipe() -> None:
        try:
            fd, _ = tools_fs._open_source(pipe)
        except Refusal as exc:
            outcome.append(str(exc))
        else:
            os.close(fd)
            outcome.append("opened")
        done.set()

    thread = threading.Thread(target=open_the_pipe, daemon=True)
    thread.start()
    if not done.wait(5):
        # A writer lets the open return, so that the thread ends.
        os.close(os.open(pipe, os.O_WRONLY))
        thread.join(5)
        pytest.fail("the open of a FIFO waited for a writer")
    assert len(outcome) == 1
    assert f"{pipe} of the bridge host is not a regular file" in outcome[0]
    # A symbolic link that has the name when the file is opened is not
    # followed, wherever it leads.
    with pytest.raises(Refusal, match="cannot be read: Too many levels of symbolic"):
        tools_fs._open_source(link)


async def test_both_tools_reach_no_file_outside_host_dir(
    guest: FakeGuest, tmp_path: Path, host_dir: Path
) -> None:
    (host_dir / "sub").mkdir()
    (host_dir / "in.bin").write_bytes(b"inside")
    outside = tmp_path / "outside.bin"
    outside.write_bytes(b"outside")
    (host_dir / "link-out").symlink_to(outside)
    (host_dir / "link-in").symlink_to(host_dir / "in.bin")
    (host_dir / "link-none").symlink_to(tmp_path / "none.bin")
    (host_dir / "dir-out").symlink_to(tmp_path)
    (host_dir / "dir-in").symlink_to(host_dir / "sub")
    guest.win.files.put(GUEST_FILE, b"from the guest")
    async with transfer(guest, host_dir) as tools:
        # A link that stays in the directory is followed to its file.
        link = await tools.call(
            "fs_upload", host_path="link-in", guest_path="C:\\C.BIN"
        )
        down = await tools.call(
            "fs_download", guest_path=GUEST_FILE, host_path="dir-in/out.bin"
        )
        before = tool_commands(guest)
        up_refused = [
            await tools.error("fs_upload", host_path=path, guest_path="C:\\X.BIN")
            for path in (
                str(outside),
                "../outside.bin",
                "sub/../../outside.bin",
                "link-out",
                "dir-out/outside.bin",
                ".",
                str(host_dir),
            )
        ]
        down_refused = [
            await tools.error(
                "fs_download", guest_path=GUEST_FILE, host_path=path, overwrite=True
            )
            for path in (
                str(tmp_path / "new.bin"),
                "../new.bin",
                "sub/../../new.bin",
                "dir-out/new.bin",
                str(host_dir),
            )
        ]
        # A symbolic link as the name of the target is refused wherever
        # it leads, with `overwrite` too.
        links = [
            await tools.error(
                "fs_download", guest_path=GUEST_FILE, host_path=path, overwrite=True
            )
            for path in ("link-out", "link-in", "link-none")
        ]
        no_name = [
            await tools.error("fs_download", guest_path=GUEST_FILE, host_path=path)
            for path in ("sub/..", "..")
        ]
        # The refused calls sent nothing to the daemon.
        assert tool_commands(guest) == before
    assert link["host_path"] == str(host_dir / "in.bin")
    assert bytes(guest.win.files.get("C:\\C.BIN").data) == b"inside"
    assert down["host_path"] == str(host_dir / "sub" / "out.bin")
    assert (host_dir / "sub" / "out.bin").read_bytes() == b"from the guest"
    for text in up_refused + down_refused:
        assert f"must be a file in {host_dir}" in text, text
        assert "key host_dir of the table [bridge]" in text, text
    for text in links:
        assert "is a symbolic link" in text, text
    for text in no_name:
        assert "host_path must name a file" in text, text
    assert "C:\\X.BIN" not in guest.win.files.nodes
    # No file outside the directory was made or changed, and the links
    # are unchanged.
    assert outside.read_bytes() == b"outside"
    assert (host_dir / "in.bin").read_bytes() == b"inside"
    assert left_in(tmp_path) == ["outside.bin", "transfer"]
    assert left_in(host_dir) == [
        "dir-in",
        "dir-out",
        "in.bin",
        "link-in",
        "link-none",
        "link-out",
        "sub",
    ]
    assert all((host_dir / name).is_symlink() for name in left_in(host_dir)[-4:-1])


async def test_fs_upload_that_stops_reports_the_confirmed_bytes(
    guest: FakeGuest, host_dir: Path
) -> None:
    (host_dir / "copy.bin").write_bytes(DATA)
    async with transfer(guest, host_dir) as tools:
        # The answers of the handshake and of two parts pass; the answer
        # to the third part is not sent.
        guest.drop_after_frames = 4
        text = await tools.error(
            "fs_upload", host_path="copy.bin", guest_path=GUEST_FILE
        )
    assert "unknown whether the guest made the change" in text
    found = re.search(r"the guest confirmed (\d+) of 204800 bytes of C:", text)
    assert found, text
    confirmed = int(found.group(1))
    # The part whose answer was lost is not sent again.
    assert sent(guest, proto.FS_WRITE) == 3
    written = bytes(guest.win.files.get(GUEST_FILE).data)
    assert 0 < confirmed < len(written) < len(DATA)
    assert confirmed * 3 == len(written) * 2
    assert written == DATA[: len(written)]


async def test_fs_upload_reports_a_file_of_the_host_that_it_cannot_read(
    guest: FakeGuest, tmp_path: Path, host_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = tmp_path / "audit.jsonl"
    (host_dir / "copy.bin").write_bytes(DATA)
    read = os.read
    parts = 0

    def failing_read(fd: int, count: int) -> bytes:
        # The third read of a part of the file fails; other reads of the
        # process ask for fewer bytes.
        nonlocal parts
        if count > 60000:
            parts += 1
            if parts == 3:
                raise OSError(errno.EIO, "Input/output error")
        return read(fd, count)

    monkeypatch.setattr(os, "read", failing_read)
    async with transfer(guest, host_dir, audit=AuditLog(log)) as tools:
        text = await tools.error(
            "fs_upload", host_path="copy.bin", guest_path=GUEST_FILE
        )
    written = len(guest.win.files.get(GUEST_FILE).data)
    assert 0 < written < len(DATA)
    assert f"The file {host_dir / 'copy.bin'} of the bridge host cannot be read" in text
    assert "Input/output error" in text
    assert f"the guest confirmed {written} of 204800 bytes" in text
    assert sent(guest, proto.FS_WRITE) == 2
    # The call is in the audit log, with the number of the confirmed bytes.
    (line,) = audit_lines(log)
    assert (line["tool"], line["status"]) == ("fs_upload", "failed")
    assert f"the guest confirmed {written} of 204800 bytes" in line["detail"]


async def test_fs_upload_succeeds_when_the_close_of_its_file_fails(
    guest: FakeGuest, tmp_path: Path, host_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = tmp_path / "audit.jsonl"
    (host_dir / "copy.bin").write_bytes(DATA)
    failing = FailingClose(monkeypatch, "copy.bin")
    async with transfer(guest, host_dir, audit=AuditLog(log)) as tools:
        result = await tools.call(
            "fs_upload", host_path="copy.bin", guest_path=GUEST_FILE
        )
    assert failing.closes == 1
    assert result["bytes"] == len(DATA)
    assert bytes(guest.win.files.get(GUEST_FILE).data) == DATA
    (line,) = audit_lines(log)
    assert (line["tool"], line["status"]) == ("fs_upload", "OK")


async def test_fs_upload_reports_a_guest_that_writes_less(
    guest: FakeGuest, host_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (host_dir / "copy.bin").write_bytes(DATA)
    write = guest.win.files.write
    calls = 0

    def short_write(path: str, offset: int, flags: int, data: bytes) -> int:
        # The second write stores only half of its bytes, as on a full
        # disk.
        nonlocal calls
        calls += 1
        if calls == 2:
            data = data[: len(data) // 2]
        return write(path, offset, flags, data)

    monkeypatch.setattr(guest.win.files, "write", short_write)
    async with transfer(guest, host_dir) as tools:
        text = await tools.error(
            "fs_upload", host_path="copy.bin", guest_path=GUEST_FILE
        )
    written = len(guest.win.files.get(GUEST_FILE).data)
    assert f"The guest wrote {written} bytes" in text
    assert f"the guest confirmed {written} of 204800 bytes" in text
    assert sent(guest, proto.FS_WRITE) == 2


async def test_fs_download_copies_a_file_in_parts(
    guest: FakeGuest, host_dir: Path
) -> None:
    data = hashlib.sha256(b"mcp9x").digest() * 18750  # 600000 bytes
    guest.win.files.put(GUEST_FILE, data)
    target = host_dir / "copy.bin"
    async with transfer(guest, host_dir) as tools:
        result = await tools.call(
            "fs_download", guest_path=GUEST_FILE, host_path="copy.bin"
        )
    assert target.read_bytes() == data
    assert result == {
        "guest_path": GUEST_FILE,
        "host_path": str(target),
        "bytes": len(data),
        "sha256": sha(data),
        "requests": 3,
    }
    assert left_in(host_dir) == ["copy.bin"]
    # The file has the mode of a new file of this user.
    mask = os.umask(0)
    os.umask(mask)
    assert target.stat().st_mode & 0o777 == 0o666 & ~mask
    assert tool_commands(guest) == [proto.FS_READ] * 3
    assert bytes(guest.win.files.get(GUEST_FILE).data) == data


async def test_fs_download_asks_for_no_part_past_the_end(
    guest: FakeGuest, host_dir: Path
) -> None:
    data = bytes(2 * tools_fs.DOWNLOAD_STEP)
    guest.win.files.put(GUEST_FILE, data)
    guest.win.files.put("C:\\EMPTY.BIN", b"")
    async with transfer(guest, host_dir) as tools:
        whole = await tools.call("fs_download", guest_path=GUEST_FILE, host_path="two")
        empty = await tools.call(
            "fs_download", guest_path="C:\\EMPTY.BIN", host_path="none"
        )
    assert (whole["bytes"], whole["requests"]) == (len(data), 2)
    assert (empty["bytes"], empty["sha256"], empty["requests"]) == (0, sha(b""), 1)
    assert (host_dir / "none").read_bytes() == b""
    assert sent(guest, proto.FS_READ) == 3


async def test_fs_download_keeps_an_existing_file_unless_overwrite(
    guest: FakeGuest, host_dir: Path
) -> None:
    guest.win.files.put(GUEST_FILE, b"from the guest")
    target = host_dir / "kept.txt"
    target.write_bytes(b"of the host")
    target.chmod(0o600)
    async with transfer(guest, host_dir) as tools:
        exists = await tools.error(
            "fs_download", guest_path=GUEST_FILE, host_path="kept.txt"
        )
        assert tool_commands(guest) == []
        assert target.read_bytes() == b"of the host"
        result = await tools.call(
            "fs_download", guest_path=GUEST_FILE, host_path="kept.txt", overwrite=True
        )
    assert f"The file {target} exists on the bridge host" in exists
    assert "overwrite true" in exists
    assert target.read_bytes() == b"from the guest"
    assert result["bytes"] == 14
    # The copy has the permissions of the file that it replaced.
    assert target.stat().st_mode & 0o777 == 0o600
    assert left_in(host_dir) == ["kept.txt"]


def no_hard_links(*_args: Any, **_kwargs: Any) -> None:
    """os.link on a file system that has no hard links."""
    raise OSError(errno.EPERM, "Operation not permitted")


@pytest.mark.parametrize("hard_links", [True, False])
@pytest.mark.parametrize("appears", ["file", "link"])
async def test_fs_download_without_overwrite_takes_no_name_that_something_has(
    guest: FakeGuest,
    tmp_path: Path,
    host_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    appears: str,
    hard_links: bool,
) -> None:
    if not hard_links:
        monkeypatch.setattr(os, "link", no_hard_links)
    guest.win.files.put(GUEST_FILE, b"from the guest")
    target = host_dir / "copy.bin"
    outside = tmp_path / "outside.bin"
    outside.write_bytes(b"outside")
    parse = fsmsg.parse_fs_read

    def parse_and_take_the_name(payload: bytes) -> tuple[int, bytes]:
        # The name is taken after the tool has checked it and before the
        # finished copy gets the name.
        if appears == "file":
            target.write_bytes(b"of the host")
        else:
            target.symlink_to(outside)
        return parse(payload)

    monkeypatch.setattr(fsmsg, "parse_fs_read", parse_and_take_the_name)
    async with transfer(guest, host_dir) as tools:
        text = await tools.error(
            "fs_download", guest_path=GUEST_FILE, host_path="copy.bin"
        )
    assert f"{target} appeared on the bridge host after the copy had started" in text
    assert "it was not changed" in text
    assert outside.read_bytes() == b"outside"
    assert left_in(host_dir) == ["copy.bin"]
    if appears == "file":
        assert target.read_bytes() == b"of the host"
    else:
        assert target.is_symlink()


async def test_fs_download_without_hard_links(
    guest: FakeGuest, host_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(os, "link", no_hard_links)
    guest.win.files.put(GUEST_FILE, b"from the guest")
    target = host_dir / "copy.bin"
    async with transfer(guest, host_dir) as tools:
        made = await tools.call(
            "fs_download", guest_path=GUEST_FILE, host_path="copy.bin"
        )
        target.chmod(0o640)
        await tools.call(
            "fs_download", guest_path=GUEST_FILE, host_path="copy.bin", overwrite=True
        )
    assert made["bytes"] == 14
    assert target.read_bytes() == b"from the guest"
    assert target.stat().st_mode & 0o777 == 0o640
    assert left_in(host_dir) == ["copy.bin"]


async def test_fs_download_has_its_unfinished_file_under_another_name(
    guest: FakeGuest, host_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = bytes(range(256)) * 2344  # 600064 bytes, three parts
    guest.win.files.put(GUEST_FILE, data)
    bridge = Bridge(config_for(guest, host_dir=host_dir))
    seen: list[tuple[set[Path], list[str]]] = []
    parse = fsmsg.parse_fs_read

    def parse_and_look(payload: bytes) -> tuple[int, bytes]:
        seen.append((set(bridge.part_files), left_in(host_dir)))
        return parse(payload)

    monkeypatch.setattr(fsmsg, "parse_fs_read", parse_and_look)
    async with Client(server.build_server(bridge.config, bridge=bridge)) as client:
        result = await client.call_tool(
            "fs_download", {"guest_path": GUEST_FILE, "host_path": "copy.bin"}
        )
    assert not result.is_error, result.content
    # No file is made before the first answer. While the copy runs, its
    # bytes are in a file of another name, which the bridge would remove
    # if a signal ended it (Bridge.give_up).
    assert seen[0] == (set(), [])
    (part,) = seen[1][0]
    assert part.parent == host_dir
    assert re.fullmatch(r"\.copy\.bin\.[0-9a-f]{8}\.part", part.name)
    assert seen[1][1] == [part.name]
    assert seen[2] == seen[1]
    assert bridge.part_files == set()
    assert left_in(host_dir) == ["copy.bin"]
    assert (host_dir / "copy.bin").read_bytes() == data


async def test_give_up_removes_the_unfinished_files(
    guest: FakeGuest, tmp_path: Path
) -> None:
    bridge = Bridge(config_for(guest))
    part = tmp_path / ".copy.bin.0123abcd.part"
    part.write_bytes(b"a part")
    kept = tmp_path / "kept.bin"
    kept.write_bytes(b"of the host")
    # The second file does not exist, and that is no error.
    bridge.part_files.update({part, tmp_path / ".gone.89abcdef.part"})
    try:
        bridge.give_up()
    finally:
        await bridge.client.close()
    assert left_in(tmp_path) == ["kept.bin"]
    assert bridge.part_files == set()


async def test_give_up_removes_the_unfinished_files_before_it_writes_the_log(
    guest: FakeGuest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bridge = Bridge(config_for(guest))
    part = tmp_path / ".copy.bin.0123abcd.part"
    part.write_bytes(b"a part")
    bridge.part_files.add(part)

    def full_disk(*_args: Any, **_kwargs: Any) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    # The record of the running call cannot be written.
    monkeypatch.setattr(bridge.audit, "record", full_disk)
    try:
        with (
            bridge.running("fs_download", {}, changes=True),
            pytest.raises(OSError, match="No space left on device"),
        ):
            bridge.give_up()
    finally:
        await bridge.client.close()
    assert left_in(tmp_path) == []


async def test_fs_download_with_overwrite_replaces_no_symbolic_link(
    guest: FakeGuest, tmp_path: Path, host_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    guest.win.files.put(GUEST_FILE, b"from the guest")
    target = host_dir / "copy.bin"
    target.write_bytes(b"of the host")
    outside = tmp_path / "outside.bin"
    outside.write_bytes(b"outside")
    parse = fsmsg.parse_fs_read

    def parse_and_make_a_link(payload: bytes) -> tuple[int, bytes]:
        # A link takes the name after the tool has checked it.
        target.unlink()
        target.symlink_to(outside)
        return parse(payload)

    monkeypatch.setattr(fsmsg, "parse_fs_read", parse_and_make_a_link)
    async with transfer(guest, host_dir) as tools:
        text = await tools.error(
            "fs_download", guest_path=GUEST_FILE, host_path="copy.bin", overwrite=True
        )
    assert f"{target} of the bridge host is not a regular file" in text
    assert "it was not replaced" in text
    assert outside.read_bytes() == b"outside"
    assert left_in(host_dir) == ["copy.bin"]
    assert target.is_symlink()


async def test_fs_download_refuses_a_target_that_it_cannot_make(
    guest: FakeGuest, host_dir: Path
) -> None:
    guest.win.files.put(GUEST_FILE, b"from the guest")
    (host_dir / "sub").mkdir()
    (host_dir / "file").write_bytes(b"of the host")
    async with transfer(guest, host_dir) as tools:
        no_directory = await tools.error(
            "fs_download", guest_path=GUEST_FILE, host_path="no/f"
        )
        below_a_file = await tools.error(
            "fs_download", guest_path=GUEST_FILE, host_path="file/f"
        )
        directory = await tools.error(
            "fs_download", guest_path=GUEST_FILE, host_path="sub", overwrite=True
        )
        assert tool_commands(guest) == []
        missing = await tools.error(
            "fs_download",
            guest_path="C:\\WINDOWS\\TEMP\\NONE.BIN",
            host_path="none.bin",
        )
    assert f"The directory {host_dir / 'no'} does not exist" in no_directory
    assert f"{host_dir / 'file'} of the bridge host is not a directory" in below_a_file
    assert f"{host_dir / 'sub'} of the bridge host is not a regular file" in directory
    assert "E_WIN32 2 (file or name not found)" in missing
    assert (
        f"The file {host_dir / 'none.bin'} of the bridge host was not written"
        in missing
    )
    # No call left a file, with any name.
    assert left_in(host_dir) == ["file", "sub"]
    assert left_in(host_dir / "sub") == []
    assert (host_dir / "file").read_bytes() == b"of the host"


@pytest.mark.parametrize("overwrite", [False, True])
async def test_fs_download_that_stops_leaves_the_host_as_it_was(
    guest: FakeGuest, host_dir: Path, monkeypatch: pytest.MonkeyPatch, overwrite: bool
) -> None:
    data = bytes(range(256)) * 2344  # 600064 bytes, three parts
    guest.win.files.put(GUEST_FILE, data)
    target = host_dir / "copy.bin"
    if overwrite:
        target.write_bytes(b"of the host")
    parse = fsmsg.parse_fs_read

    def parse_and_delete(payload: bytes) -> tuple[int, bytes]:
        # The file is deleted on the guest after its first part was read.
        guest.win.files.nodes.pop(guest.win.files.key(GUEST_FILE), None)
        return parse(payload)

    monkeypatch.setattr(fsmsg, "parse_fs_read", parse_and_delete)
    async with transfer(guest, host_dir) as tools:
        text = await tools.error(
            "fs_download",
            guest_path=GUEST_FILE,
            host_path="copy.bin",
            overwrite=overwrite,
        )
    assert "E_WIN32 2 (file or name not found)" in text
    assert f"The copy stopped after {tools_fs.DOWNLOAD_STEP} bytes" in text
    assert f"The file {target} of the bridge host was not written" in text
    assert sent(guest, proto.FS_READ) == 2
    # Nothing is left of the part that was read, and a file that the copy
    # would have replaced has its content.
    if overwrite:
        assert left_in(host_dir) == ["copy.bin"]
        assert target.read_bytes() == b"of the host"
    else:
        assert left_in(host_dir) == []


class FailingClose:
    """os.open and os.close of a process in which the close of one file
    fails after it has closed the file: the file whose name ends with
    `suffix`, by default the unfinished file of fs_download."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, suffix: str = ".part") -> None:
        self.suffix = suffix
        self.open, self.close = os.open, os.close
        self.part: int | None = None
        self.closes = 0
        monkeypatch.setattr(os, "open", self.open_and_note)
        monkeypatch.setattr(os, "close", self.close_with_an_error)

    def open_and_note(self, path: Any, flags: int, mode: int = 0o777) -> int:
        fd = self.open(path, flags, mode)
        if str(path).endswith(self.suffix):
            self.part = fd
        elif fd == self.part:
            # Another file has the number of the closed descriptor.
            self.part = None
        return fd

    def close_with_an_error(self, fd: int) -> None:
        if fd != self.part:
            self.close(fd)
            return
        self.closes += 1
        if self.closes == 1:
            self.close(fd)
        raise OSError(errno.EDQUOT, "Disk quota exceeded")


async def test_fs_download_reports_a_close_that_fails(
    guest: FakeGuest, tmp_path: Path, host_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = tmp_path / "audit.jsonl"
    guest.win.files.put(GUEST_FILE, b"from the guest")
    failing = FailingClose(monkeypatch)
    async with transfer(guest, host_dir, audit=AuditLog(log)) as tools:
        text = await tools.error(
            "fs_download", guest_path=GUEST_FILE, host_path="copy.bin"
        )
    assert f"The file {host_dir / 'copy.bin'} of the bridge host cannot be" in text
    assert "Disk quota exceeded" in text
    # The descriptor was closed once: a second close could close a file
    # that another part of the process has opened since.
    assert failing.closes == 1
    assert left_in(host_dir) == []
    (line,) = audit_lines(log)
    assert (line["tool"], line["status"]) == ("fs_download", "failed")


async def test_fs_download_that_stops_reports_that_error_when_the_close_fails_too(
    guest: FakeGuest, tmp_path: Path, host_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = tmp_path / "audit.jsonl"
    guest.win.files.put(GUEST_FILE, bytes(range(256)) * 2344)
    parse = fsmsg.parse_fs_read

    def parse_and_delete(payload: bytes) -> tuple[int, bytes]:
        # The file is deleted on the guest after its first part was read.
        guest.win.files.nodes.pop(guest.win.files.key(GUEST_FILE), None)
        return parse(payload)

    monkeypatch.setattr(fsmsg, "parse_fs_read", parse_and_delete)
    failing = FailingClose(monkeypatch)
    async with transfer(guest, host_dir, audit=AuditLog(log)) as tools:
        text = await tools.error(
            "fs_download", guest_path=GUEST_FILE, host_path="copy.bin"
        )
    assert "E_WIN32 2 (file or name not found)" in text
    assert failing.closes == 1
    assert left_in(host_dir) == []
    (line,) = audit_lines(log)
    assert (line["tool"], line["status"]) == ("fs_download", "E_WIN32")


@pytest.mark.parametrize("name", ["n" * 251 + ".bin", "\u017c" * 120 + ".bin"])
async def test_fs_download_takes_a_name_whose_part_name_would_be_too_long(
    guest: FakeGuest, host_dir: Path, name: str
) -> None:
    # The names have 255 and 244 bytes. With such a name in full, the name
    # of the unfinished file would be longer than a file name may be.
    assert len(os.fsencode(name)) in (255, 244)
    guest.win.files.put(GUEST_FILE, b"from the guest")
    async with transfer(guest, host_dir) as tools:
        await tools.call("fs_download", guest_path=GUEST_FILE, host_path=name)
    assert left_in(host_dir) == [name]
    assert (host_dir / name).read_bytes() == b"from the guest"


async def test_fs_download_refuses_a_name_that_the_host_cannot_have(
    guest: FakeGuest, host_dir: Path
) -> None:
    guest.win.files.put(GUEST_FILE, b"from the guest")
    async with transfer(guest, host_dir) as tools:
        text = await tools.error(
            "fs_download", guest_path=GUEST_FILE, host_path="n" * 256
        )
    assert "cannot be used: File name too long" in text
    assert "Nothing was read from the guest" in text
    assert sent(guest, proto.FS_READ) == 0
    assert left_in(host_dir) == []


async def test_fs_download_without_hard_links_leaves_no_file_when_a_close_fails(
    guest: FakeGuest, host_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(os, "link", no_hard_links)
    guest.win.files.put(GUEST_FILE, b"from the guest")
    # The close of the empty file that takes the name of the target
    # fails.
    failing = FailingClose(monkeypatch, "copy.bin")
    async with transfer(guest, host_dir) as tools:
        text = await tools.error(
            "fs_download", guest_path=GUEST_FILE, host_path="copy.bin"
        )
    assert "cannot be written: Disk quota exceeded" in text
    assert failing.closes == 1
    assert left_in(host_dir) == []


@pytest.mark.parametrize("tool", ["fs_upload", "fs_download"])
async def test_an_error_of_the_host_that_no_check_foresees_is_a_recorded_failure(
    guest: FakeGuest,
    tmp_path: Path,
    host_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    tool: str,
) -> None:
    log = tmp_path / "audit.jsonl"

    def broken(*_args: Any, **_kwargs: Any) -> Path:
        raise OSError(errno.EIO, "Input/output error")

    monkeypatch.setattr(tools_fs, "host_source", broken)
    monkeypatch.setattr(tools_fs, "host_target", broken)
    async with transfer(guest, host_dir, audit=AuditLog(log)) as tools:
        text = await tools.error(tool, host_path="copy.bin", guest_path=GUEST_FILE)
    assert "A file operation on the bridge host failed" in text
    assert "Input/output error" in text
    (line,) = audit_lines(log)
    assert (line["tool"], line["status"]) == (tool, "failed")


def test_the_name_of_the_unfinished_file() -> None:
    short = tools_fs._part_name("copy.bin")
    assert re.fullmatch(r"\.copy\.bin\.[0-9a-f]{8}\.part", short)
    assert short != tools_fs._part_name("copy.bin")
    for name in ("n" * 255, "\u017c" * 127):
        cut = tools_fs._part_name(name)
        assert len(os.fsencode(cut)) in (254, 255)
        assert re.fullmatch(rf"\.{name[0]}+\.[0-9a-f]{{8}}\.part", cut)


async def test_fs_download_sends_a_read_again_after_a_lost_connection(
    guest: FakeGuest, host_dir: Path
) -> None:
    data = bytes(range(256)) * 2344
    guest.win.files.put(GUEST_FILE, data)
    async with transfer(guest, host_dir) as tools:
        # The answer to the second part is not sent; the frames of the
        # first answer are counted with those of the handshake.
        guest.drop_after_frames = 2 + -(-(tools_fs.DOWNLOAD_STEP + 12) // 65536)
        result = await tools.call(
            "fs_download", guest_path=GUEST_FILE, host_path="copy.bin"
        )
    assert (host_dir / "copy.bin").read_bytes() == data
    assert result["sha256"] == sha(data)
    assert guest.sessions == 2
    assert sent(guest, proto.FS_READ) == 4


async def test_fs_download_needs_no_write_class(
    guest: FakeGuest, host_dir: Path
) -> None:
    guest.win.files.put(GUEST_FILE, b"from the guest")
    guest.write_classes = 0
    async with transfer(guest, host_dir, write_classes=0) as tools:
        await tools.call("fs_download", guest_path=GUEST_FILE, host_path="copy.bin")
        refused = await tools.error(
            "fs_upload", host_path="copy.bin", guest_path="C:\\BACK.BIN"
        )
    assert (host_dir / "copy.bin").read_bytes() == b"from the guest"
    assert "is off in the configuration of the bridge" in refused


async def test_both_tools_go_to_the_audit_log(
    guest: FakeGuest, tmp_path: Path, host_dir: Path
) -> None:
    log = tmp_path / "audit.jsonl"
    source = host_dir / "in.bin"
    source.write_bytes(b"inside")
    target = host_dir / "out.bin"
    guest.win.files.put(GUEST_FILE, b"from the guest")
    async with transfer(guest, host_dir, audit=AuditLog(log)) as tools:
        await tools.call("fs_upload", host_path="in.bin", guest_path="C:\\A.BIN")
        await tools.call("fs_download", guest_path=GUEST_FILE, host_path="out.bin")
        await tools.error("fs_download", guest_path=GUEST_FILE, host_path="out.bin")
        await tools.error("fs_upload", host_path="in.bin", guest_path="C:\\A.BIN")
    lines = audit_lines(log)
    assert [(line["tool"], line["status"]) for line in lines] == [
        ("fs_upload", "OK"),
        ("fs_download", "OK"),
        ("fs_download", "refused"),
        ("fs_upload", "E_WIN32"),
    ]
    assert all(line["destructive"] is True for line in lines)
    assert lines[0]["arguments"] == {
        "host_path": "in.bin",
        "guest_path": "C:\\A.BIN",
        "overwrite": False,
    }
    # The line names the file of the host by its full path.
    assert lines[0]["detail"] == f"{source}: 6 bytes, sha256 {sha(b'inside')}"
    assert lines[1]["arguments"] == {
        "guest_path": GUEST_FILE,
        "host_path": "out.bin",
        "overwrite": False,
    }
    assert lines[1]["detail"] == f"{target}: 14 bytes, sha256 {sha(b'from the guest')}"
    assert "exists on the guest" in lines[3]["detail"]
