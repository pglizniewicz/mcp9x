"""File tools: fs_list, fs_stat, fs_read, fs_write, fs_delete, fs_mkdir,
fs_rmdir, fs_move and fs_drives, and the two tools that copy a file
between the bridge host and the guest, fs_upload and fs_download.

The bytes of a file that fs_upload or fs_download copies are no argument
and no result of the call: the bridge reads them from one side and writes
them to the other. The two tools work in one directory of the bridge
host, which the key `host_dir` of the configuration names, and a bridge
without the key refuses both (`require_host_dir`). `host_source` and
`host_target` check which files of that directory the tools may use.

The paths are checked when a call starts. A program of the bridge host
that changes the directory while a copy runs, for example one that
replaces a directory in it with a symbolic link, is not guarded against.
When a bridge process is killed while fs_download runs, the unfinished
file of the copy, .NAME.XXXXXXXX.part, can remain beside the target. On
a file system without hard links, an empty file under the name of the
target can remain too, when the process is killed while the finished
copy of a call without `overwrite` gets its name. A process that a
signal of `server.END_SIGNALS` ends removes the unfinished file first
(`Bridge.give_up`).

An error of the file system of the bridge host that ends a copy ends
the call as a refusal or as a failure, so the call has its record in
the audit log. An error of the write of the audit log itself is the
exception: that call has no record.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import hashlib
import os
import re
import secrets
import stat
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from . import fsmsg, proto
from .errors import BridgeError, GuestError
from .runtime import (
    CHANGES,
    DESTRUCTIVE,
    READ_ONLY,
    Bridge,
    Guest,
    Refusal,
    ToolFailure,
)
from .text import decode_text, encode_text

# Most bytes that one fs_read call returns.
READ_LIMIT = 8 * 1024 * 1024
PATH_MAX = 260

_FULL_PATH = re.compile(r"[A-Za-z]:\\")
_PATH_RULE = (
    "A path is a full path of the guest with a drive letter and backslashes, "
    "for example C:\\WINDOWS\\WIN.INI. "
)
_WRITE_MODES = ("create", "new", "patch", "append")
_HOST_RULE = (
    "`host_path` names a file of the bridge host, the computer that the "
    "bridge runs on, in the directory that the configuration of the bridge "
    "sets for the file transfers (sys_info: host_dir): a path relative to "
    "that directory, or a full path that leads into it. A bridge whose "
    "configuration names no such directory refuses the call. "
)
# Most bytes that one FS_READ request of fs_download asks for. To be
# answered within the default deadline of a request, a part of this size
# needs a quarter of the transfer rate that a part of fsmsg.READ_MAX
# bytes would need.
DOWNLOAD_STEP = 0x40000
# The most bytes that the name of the unfinished file of fs_download has:
# the longest file name of the usual file systems.
PART_NAME_MAX = 255
ERROR_FILE_EXISTS = 80


def check_path(path: str, codec: str, what: str = "path") -> str:
    """Refuses a path that the daemon would refuse or misread."""
    if not _FULL_PATH.match(path):
        raise Refusal(
            f"{what} must be a full path with a drive letter, such as "
            f"C:\\WINDOWS\\WIN.INI; it is {path!r}."
        )
    if "\x00" in path or len(encode_text(path, codec)) >= PATH_MAX:
        raise Refusal(
            f"{what} must be shorter than {PATH_MAX} bytes, without a zero byte."
        )
    return path


def content_bytes(content: str, encoding: str, codec: str) -> bytes:
    """The bytes of a `content` argument given as text or as base64."""
    if encoding == "text":
        return encode_text(content, codec)
    if encoding == "base64":
        try:
            return base64.b64decode(content, validate=True)
        except (binascii.Error, ValueError):
            raise Refusal("content is not valid base64.") from None
    raise Refusal(f"encoding must be 'text' or 'base64'; it is {encoding!r}.")


def require_host_dir(host_dir: Path | None) -> None:
    """Refuses a transfer tool on a bridge whose configuration lacks the
    key `host_dir`. Touches no file."""
    if host_dir is None:
        raise Refusal(
            "The configuration of the bridge names no directory for the file "
            "transfers (key host_dir of the table [bridge]), and without one "
            "the bridge runs neither fs_upload nor fs_download. No file of the "
            "bridge host was read or written, and nothing was sent to the "
            "guest."
        )


def _transfer_dir(host_dir: Path | None) -> Path:
    """The directory of the file transfers, with its symbolic links followed."""
    require_host_dir(host_dir)
    assert host_dir is not None
    try:
        base = host_dir.resolve(strict=True)
        is_directory = stat.S_ISDIR(os.stat(base).st_mode)
    except (OSError, RuntimeError) as exc:
        reason = exc.strerror if isinstance(exc, OSError) else str(exc)
        raise Refusal(
            f"The directory {host_dir} of the file transfers (key host_dir of "
            f"the configuration of the bridge) cannot be used: {reason}. "
            "Nothing was sent to the guest."
        ) from None
    if not is_directory:
        raise Refusal(
            f"{base}, which the key host_dir of the configuration of the bridge "
            "names, is not a directory. Nothing was sent to the guest."
        )
    return base


def _named(path: str, base: Path) -> Path:
    """The path that `host_path` names, with no symbolic link followed.

    A name that starts with "~" is a name like any other (Windows gives
    temporary files such names): the bridge does not expand it to a home
    directory.
    """
    if not path or "\x00" in path:
        raise Refusal("host_path must name a file; it is empty or has a zero byte.")
    return base / path


def _outside(path: str, base: Path) -> Refusal:
    return Refusal(
        f"host_path must be a file in {base}, the directory that the "
        "configuration of the bridge sets for the file transfers (key host_dir "
        f"of the table [bridge]); it is {path!r}. A relative path is taken "
        "from that directory. Nothing was sent to the guest."
    )


def host_source(path: str, host_dir: Path | None) -> Path:
    """The file of the bridge host that fs_upload reads.

    A relative path is taken from `host_dir`. With every symbolic link
    followed, the path must lead to a place in that directory; a link
    that leads out of the directory is refused.
    """
    base = _transfer_dir(host_dir)
    try:
        found = _named(path, base).resolve()
    except (OSError, RuntimeError) as exc:
        raise Refusal(f"host_path {path!r} cannot be used: {exc}.") from None
    if found == base or not found.is_relative_to(base):
        raise _outside(path, base)
    return found


def _close(fd: int) -> None:
    """Closes the descriptor of a file that was only read or that is given
    up. An error of such a close loses no data, and it is not reported."""
    with contextlib.suppress(OSError):
        os.close(fd)


def _host_error(exc: OSError) -> ToolFailure:
    """The failure for an error of the bridge host that no other place of
    a copy has turned into a refusal or a failure."""
    return ToolFailure(f"A file operation on the bridge host failed: {exc}.")


def _open_source(path: Path) -> tuple[int, int]:
    """Opens a regular file of the bridge host for fs_upload; returns the
    descriptor and the size of the file."""
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    # The open does not wait for the writer of a FIFO, and it does not
    # follow a symbolic link that replaced the file after host_source
    # resolved the path.
    flags |= getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
    not_regular = Refusal(
        f"{path} of the bridge host is not a regular file. Nothing was sent to "
        "the guest."
    )

    def cannot_read(exc: OSError) -> Refusal:
        return Refusal(
            f"The file {path} of the bridge host cannot be read: {exc.strerror}. "
            "Nothing was sent to the guest."
        )

    try:
        if not stat.S_ISREG(os.stat(path).st_mode):
            raise not_regular
        fd = os.open(path, flags)
    except OSError as exc:
        raise cannot_read(exc) from None
    try:
        status = os.fstat(fd)
    except OSError as exc:
        _close(fd)
        raise cannot_read(exc) from None
    if not stat.S_ISREG(status.st_mode):
        _close(fd)
        raise not_regular
    return fd, status.st_size


def host_target(path: str, host_dir: Path | None, overwrite: bool) -> Path:
    """The file of the bridge host that fs_download makes or replaces.

    A relative path is taken from `host_dir`. The directory part of the
    path must exist and, with its symbolic links followed, be `host_dir`
    or a directory in it. The name itself must not be a symbolic link,
    wherever the link leads: fs_download neither writes through a
    symbolic link nor replaces one. An existing file is refused without
    `overwrite`.
    """
    base = _transfer_dir(host_dir)
    named = _named(path, base)
    if named.name in ("", ".", ".."):
        raise Refusal(f"host_path must name a file; it is {path!r}.")
    nothing_read = "Nothing was read from the guest."
    try:
        parent = named.parent.resolve(strict=True)
    except FileNotFoundError:
        raise Refusal(
            f"The directory {named.parent} does not exist on the bridge host. "
            + nothing_read
        ) from None
    except (OSError, RuntimeError) as exc:
        raise Refusal(f"host_path {path!r} cannot be used: {exc}.") from None
    if not parent.is_relative_to(base):
        raise _outside(path, base)
    target = parent / named.name
    try:
        if not stat.S_ISDIR(os.stat(parent).st_mode):
            raise Refusal(
                f"{parent} of the bridge host is not a directory. " + nothing_read
            )
        # The status of the name itself, with no symbolic link followed.
        # A name that is too long for the file system fails here, before
        # anything is read from the guest.
        status = os.lstat(target)
    except FileNotFoundError:
        return target
    except OSError as exc:
        raise Refusal(
            f"host_path {path!r} cannot be used: {exc.strerror}. " + nothing_read
        ) from None
    if stat.S_ISLNK(status.st_mode):
        raise Refusal(
            f"{target} of the bridge host is a symbolic link, and fs_download "
            "neither writes through a symbolic link nor replaces one. " + nothing_read
        )
    if not stat.S_ISREG(status.st_mode):
        raise Refusal(
            f"{target} of the bridge host is not a regular file. " + nothing_read
        )
    if not overwrite:
        raise Refusal(
            f"The file {target} exists on the bridge host, and it was not "
            f"changed. {nothing_read} A call with overwrite true replaces an "
            "existing file."
        )
    return target


def _incomplete(guest_path: str, done: int, size: int) -> str:
    return (
        f"The copy is not complete: the guest confirmed {done} of {size} bytes "
        f"of {guest_path}."
    )


def _cannot_write(target: Path, exc: OSError) -> ToolFailure:
    return ToolFailure(
        f"The file {target} of the bridge host cannot be written: "
        f"{exc.strerror}. It was not changed."
    )


def _part_name(name: str) -> str:
    """The name of the unfinished file of a copy to the file `name`:
    .NAME.XXXXXXXX.part, where the X are random hexadecimal digits.

    NAME is `name`, without its last characters when the whole name
    would otherwise be longer than PART_NAME_MAX bytes.
    """
    end = f".{secrets.token_hex(4)}.part"
    kept = name
    while len(os.fsencode(f".{kept}{end}")) > PART_NAME_MAX:
        kept = kept[:-1]
    return f".{kept}{end}"


def _publish(part: Path, target: Path, overwrite: bool) -> None:
    """Gives the finished copy `part` the name `target`.

    Without `overwrite` the name is made only when nothing has it: a
    file or a symbolic link that has taken the name since `host_target`
    checked it stays as it is, and FileExistsError is raised. With
    `overwrite` a regular file that has the name is replaced, and the
    copy gets its permissions; when something other than a regular file
    has the name, nothing is replaced and ToolFailure is raised.
    """
    if overwrite:
        try:
            old = os.lstat(target)
        except FileNotFoundError:
            old = None
        if old is not None:
            if not stat.S_ISREG(old.st_mode):
                raise ToolFailure(
                    f"{target} of the bridge host is not a regular file: it "
                    "changed after the copy had started, and it was not "
                    "replaced."
                )
            os.chmod(part, stat.S_IMODE(old.st_mode))
        os.replace(part, target)
        return
    try:
        # A hard link is made only when nothing has the name.
        os.link(part, target)
    except FileExistsError:
        raise
    except OSError:
        # No hard link can be made, as on a file system that has none. An
        # empty file takes the name in exclusive mode, and the copy then
        # replaces that file.
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
        try:
            os.close(fd)
            os.replace(part, target)
        except OSError:
            with contextlib.suppress(OSError):
                os.unlink(target)
            raise
        return
    # The copy has the name of the target. Its other name is removed.
    with contextlib.suppress(OSError):
        os.unlink(part)


def register(server: MCPServer, bridge: Bridge) -> None:
    """Adds the file tools to the server."""

    @server.tool(
        description=(
            "List a directory of the guest. " + _PATH_RULE + "`pattern` is a "
            "Windows wildcard such as *.TXT (default: every entry). Each entry "
            "has name, short_name (the 8.3 name, empty when it equals the name), "
            "is_directory, size in bytes, attributes and modified (UTC). "
            "`truncated` is true when more than `max_items` entries exist."
        ),
        annotations=READ_ONLY,
    )
    async def fs_list(
        directory: str, pattern: str = "*", max_items: int = 1000
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            check_path(directory, guest.codec, "directory")
            if not 1 <= max_items <= 100000:
                raise Refusal("max_items must be from 1 to 100000.")
            payload = fsmsg.pack_fs_list(directory, pattern, max_items, guest.codec)
            answer = await guest.request(proto.FS_LIST, payload)
            listing = fsmsg.parse_fs_list(answer, guest.codec)
            return {"directory": directory, "pattern": pattern or "*", **listing}

        arguments = {"directory": directory, "pattern": pattern, "max_items": max_items}
        return await bridge.run("fs_list", arguments, body, caps=proto.CAP_FS)

    @server.tool(
        description=(
            "Describe one file or directory of the guest: is_directory, size, "
            "attributes and the times created, accessed and modified (UTC; null "
            "when the file system does not keep the time). " + _PATH_RULE + "For "
            "the root of a drive only the attributes are filled. A missing path "
            "gives the error E_WIN32 2 or 3."
        ),
        annotations=READ_ONLY,
    )
    async def fs_stat(path: str) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            payload = fsmsg.pack_path(check_path(path, guest.codec), guest.codec)
            answer = await guest.request(proto.FS_STAT, payload)
            return {"path": path, **fsmsg.parse_fs_stat(answer)}

        return await bridge.run("fs_stat", {"path": path}, body, caps=proto.CAP_FS)

    @server.tool(
        description=(
            "Read a file of the guest, or a part of it. " + _PATH_RULE + "`offset` "
            "is the first byte and `length` the most bytes to return (default "
            "65536, at most 8388608); a long range is read in several requests. "
            "`encoding` 'text' returns the bytes as text in the ANSI code page of "
            "the guest, 'base64' returns them unchanged. The result has `size` "
            "(of the whole file), `bytes` (returned) and `eof`; continue at "
            "offset + bytes while `eof` is false."
        ),
        annotations=READ_ONLY,
    )
    async def fs_read(
        path: str, offset: int = 0, length: int = 65536, encoding: str = "text"
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            check_path(path, guest.codec)
            if encoding not in ("text", "base64"):
                raise Refusal(
                    f"encoding must be 'text' or 'base64'; it is {encoding!r}."
                )
            if offset < 0 or not 1 <= length <= READ_LIMIT:
                raise Refusal(
                    f"offset must not be negative and length must be from 1 to "
                    f"{READ_LIMIT}."
                )
            step = min(fsmsg.READ_MAX, guest.session.max_response - 12)
            data = bytearray()
            size = 0
            while len(data) < length:
                want = min(step, length - len(data))
                payload = fsmsg.pack_fs_read(
                    path, offset + len(data), want, guest.codec
                )
                answer = await guest.request(proto.FS_READ, payload)
                size, part = fsmsg.parse_fs_read(answer)
                data += part
                if len(part) < want:
                    break
            result: dict[str, Any] = {
                "path": path,
                "size": size,
                "offset": offset,
                "bytes": len(data),
                "eof": offset + len(data) >= size,
                "encoding": encoding,
            }
            if encoding == "text":
                result["text"] = decode_text(bytes(data), guest.codec)
            else:
                result["base64"] = base64.b64encode(bytes(data)).decode("ascii")
            return result

        arguments = {
            "path": path,
            "offset": offset,
            "length": length,
            "encoding": encoding,
        }
        return await bridge.run("fs_read", arguments, body, caps=proto.CAP_FS)

    @server.tool(
        description=(
            "Write a file of the guest. " + _PATH_RULE + "`content` is text "
            "(`encoding` 'text': written in the ANSI code page of the guest, line "
            "ends as given; Windows programs expect CR LF) or base64 (`encoding` "
            "'base64'). `mode`: 'create' makes the file or replaces its whole "
            "content; 'new' fails when the file exists; 'patch' overwrites bytes "
            "of an existing file from `offset` on and keeps the rest; 'append' "
            "adds to the end of an existing file. Large content goes in several "
            "requests. Needs the write class general."
        ),
        annotations=DESTRUCTIVE,
    )
    async def fs_write(
        path: str,
        content: str,
        encoding: str = "text",
        mode: str = "create",
        offset: int = 0,
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            check_path(path, guest.codec)
            if mode not in _WRITE_MODES:
                raise Refusal(f"mode must be one of {', '.join(_WRITE_MODES)}.")
            if offset < 0 or (offset and mode != "patch"):
                raise Refusal(
                    "offset applies to the mode 'patch' only; it starts at 0."
                )
            data = content_bytes(content, encoding, guest.codec)
            start = offset
            if mode == "append":
                stat = await guest.request(
                    proto.FS_STAT, fsmsg.pack_path(path, guest.codec)
                )
                start = int(fsmsg.parse_fs_stat(stat)["size"])  # type: ignore[call-overload]
            flags = {"create": proto.FS_WRITE_CREATE, "new": proto.FS_WRITE_NEW}.get(
                mode, 0
            )
            done = requests = 0
            while True:
                prefix = fsmsg.fs_write_prefix(path, start + done, flags, guest.codec)
                room = guest.max_payload - len(prefix) - 4
                if room < 1:
                    raise Refusal("The path leaves no room for data in one request.")
                part = data[done : done + room]
                answer = await guest.request(
                    proto.FS_WRITE,
                    fsmsg.pack_fs_write(path, start + done, flags, part, guest.codec),
                    changes=True,
                )
                written = fsmsg.parse_fs_write(answer)
                requests += 1
                done += written
                if written != len(part):
                    raise ToolFailure(
                        f"The guest wrote {done} of {len(data)} bytes and then "
                        f"stopped (the disk may be full). The file {path} is "
                        "incomplete."
                    )
                flags = 0
                if done >= len(data):
                    break
            return {
                "path": path,
                "mode": mode,
                "offset": start,
                "bytes_written": done,
                "requests": requests,
            }

        arguments = {
            "path": path,
            "content": content,
            "encoding": encoding,
            "mode": mode,
            "offset": offset,
        }
        return await bridge.run(
            "fs_write",
            arguments,
            body,
            changes=True,
            write_class=proto.W_GENERAL,
            caps=proto.CAP_FS,
        )

    @server.tool(
        description=(
            "Copy a file of the bridge host to the guest, byte for byte. The "
            "content is no argument of the call: the bridge reads the file and "
            "sends it. "
            + _HOST_RULE
            + "The file that `host_path` names must be a regular file. "
            "`guest_path` is the file to make: "
            + _PATH_RULE
            + "An existing `guest_path` gives the error E_WIN32 80 "
            "and stays as it is, unless `overwrite` is true: then the copy "
            "replaces its content. The result has `bytes` and `sha256`: the "
            "number and the SHA-256 of the bytes that were sent, all of which "
            "the guest confirmed as written. Needs the write class general."
        ),
        annotations=DESTRUCTIVE,
    )
    async def fs_upload(
        host_path: str, guest_path: str, overwrite: bool = False
    ) -> dict[str, Any]:
        async def upload(guest: Guest) -> dict[str, Any]:
            check_path(guest_path, guest.codec, "guest_path")
            source = host_source(host_path, bridge.config.host_dir)
            flags = proto.FS_WRITE_CREATE if overwrite else proto.FS_WRITE_NEW
            prefix = fsmsg.fs_write_prefix(guest_path, 0, flags, guest.codec)
            room = guest.max_payload - len(prefix) - 4
            if room < 1:
                raise Refusal("The path leaves no room for data in one request.")
            fd, size = _open_source(source)
            digest = hashlib.sha256()
            done = requests = 0
            try:
                while True:
                    try:
                        part = await asyncio.to_thread(os.read, fd, room)
                    except OSError as exc:
                        raise ToolFailure(
                            f"The file {source} of the bridge host cannot be "
                            f"read: {exc.strerror}."
                        ) from None
                    if not part and requests:
                        break
                    answer = await guest.request(
                        proto.FS_WRITE,
                        fsmsg.pack_fs_write(guest_path, done, flags, part, guest.codec),
                        changes=True,
                    )
                    written = fsmsg.parse_fs_write(answer)
                    requests += 1
                    done += written
                    digest.update(part[:written])
                    if written != len(part):
                        raise ToolFailure(
                            f"The guest wrote {done} bytes of {source}, fewer "
                            "than the bridge sent (the disk may be full)."
                        )
                    flags = 0
            except GuestError as exc:
                exists = exc.status == proto.E_WIN32 and exc.code == ERROR_FILE_EXISTS
                if not requests and exists:
                    exc.add_note(
                        f"The file {guest_path} exists on the guest, and it was "
                        "not changed. A call with overwrite true replaces an "
                        "existing file."
                    )
                elif requests:
                    exc.add_note(_incomplete(guest_path, done, size))
                raise
            except (BridgeError, ToolFailure) as exc:
                exc.add_note(_incomplete(guest_path, done, size))
                raise
            finally:
                _close(fd)
            sha256 = digest.hexdigest()
            guest.audit_detail = f"{source}: {done} bytes, sha256 {sha256}"
            return {
                "host_path": str(source),
                "guest_path": guest_path,
                "bytes": done,
                "sha256": sha256,
                "requests": requests,
            }

        async def body(guest: Guest) -> dict[str, Any]:
            try:
                return await upload(guest)
            except OSError as exc:
                raise _host_error(exc) from None

        arguments = {
            "host_path": host_path,
            "guest_path": guest_path,
            "overwrite": overwrite,
        }
        return await bridge.run(
            "fs_upload",
            arguments,
            body,
            changes=True,
            write_class=proto.W_GENERAL,
            caps=proto.CAP_FS,
            first=lambda: require_host_dir(bridge.config.host_dir),
        )

    @server.tool(
        description=(
            "Copy a file of the guest to the bridge host, byte for byte. The "
            "content is no result of the call: the bridge reads the file and "
            "writes it. `guest_path` is the file to read: "
            + _PATH_RULE
            + _HOST_RULE
            + "The directory of `host_path` must exist, and `host_path` must "
            "not be a symbolic link. An existing `host_path` is an error and "
            "stays as it is, unless `overwrite` is true: then the copy "
            "replaces it. The file gets the name `host_path` only when the "
            "copy is complete. After a copy that fails, the bridge host has "
            "no new file and no changed file. The result "
            "has `bytes` and `sha256`: the number and the SHA-256 of the bytes "
            "that were read from the guest and written. Changes nothing on the "
            "guest. Needs no write class."
        ),
        annotations=DESTRUCTIVE,
    )
    async def fs_download(
        guest_path: str, host_path: str, overwrite: bool = False
    ) -> dict[str, Any]:
        async def download(guest: Guest) -> dict[str, Any]:
            check_path(guest_path, guest.codec, "guest_path")
            target = host_target(host_path, bridge.config.host_dir, overwrite)
            step = min(DOWNLOAD_STEP, guest.session.max_response - 12)
            digest = hashlib.sha256()
            done = requests = 0
            fd = -1
            # The bytes go to a file of another name in the directory of
            # the target. That file gets the name of the target when the
            # copy is complete (_publish). Before _publish runs, the
            # bridge writes nothing under the name of the target. In a
            # call without `overwrite`, where no hard link can be made,
            # _publish makes an empty file there and replaces it with the
            # copy.
            part = target.parent / _part_name(target.name)
            made = False
            exclusive = (
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
            )
            try:
                while True:
                    answer = await guest.request(
                        proto.FS_READ,
                        fsmsg.pack_fs_read(guest_path, done, step, guest.codec),
                    )
                    size, data = fsmsg.parse_fs_read(answer)
                    requests += 1
                    try:
                        if fd < 0:
                            # The file is made after the first answer, so
                            # that no file is made on the bridge host for a
                            # path that the guest cannot read.
                            fd = os.open(part, exclusive, 0o666)
                            made = True
                            # A process that a signal of server.END_SIGNALS
                            # ends removes the file (Bridge.give_up).
                            bridge.part_files.add(part)
                        view = memoryview(data)
                        while view:
                            count = await asyncio.to_thread(os.write, fd, view)
                            view = view[count:]
                    except OSError as exc:
                        raise _cannot_write(target, exc) from None
                    digest.update(data)
                    done += len(data)
                    if len(data) < step or done >= size:
                        break
                try:
                    # On Linux, a close that fails has closed the
                    # descriptor all the same, so the descriptor is not
                    # closed a second time.
                    closing, fd = fd, -1
                    os.close(closing)
                    _publish(part, target, overwrite)
                    made = False
                except FileExistsError:
                    raise ToolFailure(
                        f"{target} appeared on the bridge host after the copy "
                        "had started, and it was not changed. A call with "
                        "overwrite true replaces an existing file."
                    ) from None
                except OSError as exc:
                    raise _cannot_write(target, exc) from None
            except BridgeError as exc:
                exc.add_note(
                    f"The copy stopped after {done} bytes. The file {target} of "
                    "the bridge host was not written."
                )
                raise
            finally:
                if fd >= 0:
                    _close(fd)
                if made:
                    with contextlib.suppress(OSError):
                        os.unlink(part)
                bridge.part_files.discard(part)
            sha256 = digest.hexdigest()
            guest.audit_detail = f"{target}: {done} bytes, sha256 {sha256}"
            return {
                "guest_path": guest_path,
                "host_path": str(target),
                "bytes": done,
                "sha256": sha256,
                "requests": requests,
            }

        async def body(guest: Guest) -> dict[str, Any]:
            try:
                return await download(guest)
            except OSError as exc:
                raise _host_error(exc) from None

        arguments = {
            "guest_path": guest_path,
            "host_path": host_path,
            "overwrite": overwrite,
        }
        # `changes` puts the call into the audit log, because the call
        # writes a file of the bridge host. Its requests only read the
        # guest, so they are sent again after a lost connection, and no
        # write class applies.
        return await bridge.run(
            "fs_download",
            arguments,
            body,
            changes=True,
            caps=proto.CAP_FS,
            first=lambda: require_host_dir(bridge.config.host_dir),
        )

    async def change_path(tool: str, cmd_id: int, path: str) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            payload = fsmsg.pack_path(check_path(path, guest.codec), guest.codec)
            await guest.request(cmd_id, payload, changes=True)
            return {"path": path, "ok": True}

        return await bridge.run(
            tool,
            {"path": path},
            body,
            changes=True,
            write_class=proto.W_GENERAL,
            caps=proto.CAP_FS,
        )

    @server.tool(
        description=(
            "Delete one file of the guest. " + _PATH_RULE + "The file does not go "
            "to the Recycle Bin. A directory is removed with fs_rmdir. Needs the "
            "write class general."
        ),
        annotations=DESTRUCTIVE,
    )
    async def fs_delete(path: str) -> dict[str, Any]:
        return await change_path("fs_delete", proto.FS_DELETE, path)

    @server.tool(
        description=(
            "Create one directory on the guest. " + _PATH_RULE + "The parent "
            "directory must exist; an existing name gives the error E_WIN32 183. "
            "Needs the write class general."
        ),
        annotations=CHANGES,
    )
    async def fs_mkdir(path: str) -> dict[str, Any]:
        return await change_path("fs_mkdir", proto.FS_MKDIR, path)

    @server.tool(
        description=(
            "Remove one empty directory of the guest. " + _PATH_RULE + "A "
            "directory with entries gives the error E_WIN32 145. Needs the write "
            "class general."
        ),
        annotations=DESTRUCTIVE,
    )
    async def fs_rmdir(path: str) -> dict[str, Any]:
        return await change_path("fs_rmdir", proto.FS_RMDIR, path)

    @server.tool(
        description=(
            "Rename or move a file or a directory of the guest. "
            + _PATH_RULE
            + "A file can move to another drive, a directory cannot. An existing "
            "`destination` gives the error E_WIN32 183. Needs the write class "
            "general."
        ),
        annotations=DESTRUCTIVE,
    )
    async def fs_move(source: str, destination: str) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            check_path(source, guest.codec, "source")
            check_path(destination, guest.codec, "destination")
            payload = fsmsg.pack_fs_move(source, destination, guest.codec)
            await guest.request(proto.FS_MOVE, payload, changes=True)
            return {"source": source, "destination": destination, "ok": True}

        return await bridge.run(
            "fs_move",
            {"source": source, "destination": destination},
            body,
            changes=True,
            write_class=proto.W_GENERAL,
            caps=proto.CAP_FS,
        )

    @server.tool(
        description=(
            "List the drives of the guest: letter, type (removable, fixed, "
            "remote, cdrom, ramdisk), ready, total_kb, free_kb, label and "
            "file_system. The drives A: and B: are listed with ready false and "
            "are not touched."
        ),
        annotations=READ_ONLY,
    )
    async def fs_drives() -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            answer = await guest.request(proto.FS_DRIVES)
            return {"drives": fsmsg.parse_fs_drives(answer, guest.codec)}

        return await bridge.run("fs_drives", {}, body, caps=proto.CAP_FS)
