"""File tools: fs_list, fs_stat, fs_read, fs_write, fs_delete, fs_mkdir,
fs_rmdir, fs_move and fs_drives."""

from __future__ import annotations

import base64
import binascii
import re
from typing import Any

from mcp.server.mcpserver import MCPServer

from . import fsmsg, proto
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
