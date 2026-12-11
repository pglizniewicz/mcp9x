"""Process tools: proc_list, proc_kill, proc_exec, proc_read_memory and
proc_write_memory."""

from __future__ import annotations

import base64
from typing import Any

from mcp.server.mcpserver import MCPServer

from . import procmsg, proto
from .runtime import DESTRUCTIVE, READ_ONLY, Bridge, Guest, Refusal, in_range, number
from .text import decode_text, encode_text

# Longest wait of one proc_exec call, in milliseconds.
WAIT_MAX_MS = 600000
# Wait of a call that captures the output and names no wait.
CAPTURE_WAIT_MS = 10000

_WINDOW_FLAGS = {
    "normal": 0,
    "hidden": proto.EXEC_HIDE,
    "minimized": proto.EXEC_MINIMIZE,
}


def register(server: MCPServer, bridge: Bridge) -> None:
    """Adds the process tools to the server."""

    @server.tool(
        description=(
            "List the processes of the guest: pid, parent_pid, threads, priority "
            "(base priority of the threads), exe (full path) and name (the file "
            "name of exe). Process ids of Windows 9x are large numbers."
        ),
        annotations=READ_ONLY,
    )
    async def proc_list() -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            answer = await guest.request(proto.PROC_LIST)
            processes = procmsg.parse_proc_list(answer, guest.codec)
            for process in processes:
                process["name"] = str(process["exe"]).rpartition("\\")[2]
            return {"count": len(processes), "processes": processes}

        return await bridge.run("proc_list", {}, body, caps=proto.CAP_PROC)

    @server.tool(
        description=(
            "End a process of the guest at once (TerminateProcess): the program "
            "gets no chance to save data. `pid` is a process id from proc_list; "
            "`exit_code` becomes the exit code of the process. The daemon "
            "refuses its own pid. To close a program in the regular way use "
            "ui_window_action with the action close. Needs the write class "
            "general."
        ),
        annotations=DESTRUCTIVE,
    )
    async def proc_kill(pid: int, exit_code: int = 1) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            in_range(pid, 1, 0xFFFFFFFF, "pid")
            in_range(exit_code, 0, 0xFFFFFFFF, "exit_code")
            await guest.request(
                proto.PROC_KILL, procmsg.pack_proc_kill(pid, exit_code), changes=True
            )
            return {"pid": pid, "ok": True}

        return await bridge.run(
            "proc_kill",
            {"pid": pid, "exit_code": exit_code},
            body,
            changes=True,
            write_class=proto.W_GENERAL,
            caps=proto.CAP_PROC,
            hints={
                proto.E_BAD_ARGS: "The pid is the one of the daemon itself.",
                proto.E_WIN32: "No process has this pid, or it cannot be opened.",
            },
        )

    @server.tool(
        description=(
            "Start a program on the guest. `command` is the command line "
            "(shorter than 1024 bytes); `directory` is its working directory "
            "(default: the directory of the daemon). `wait_ms` above 0 waits "
            "that long for the exit: `exited` and `exit_code` tell the outcome, "
            "and a program that still runs is not an error. `capture_output` "
            "true runs the command through COMMAND.COM /C with a hidden window "
            "and returns what it printed as `output` (decoded from the OEM code "
            "page; at most `max_output` bytes); it waits `wait_ms`, 10000 by "
            "default. Use it for console commands such as DIR or VER, not for "
            "programs with a window. `window` is normal, hidden or minimized. "
            "The result has the `pid` of the new process. Needs the write class "
            "general."
        ),
        annotations=DESTRUCTIVE,
    )
    async def proc_exec(
        command: str,
        directory: str = "",
        wait_ms: int = 0,
        capture_output: bool = False,
        window: str = "normal",
        max_output: int = 65536,
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            if window not in _WINDOW_FLAGS:
                raise Refusal("window must be normal, hidden or minimized.")
            in_range(wait_ms, 0, WAIT_MAX_MS, "wait_ms")
            in_range(max_output, 1, procmsg.READ_MAX, "max_output")
            if not command.strip():
                raise Refusal("command is empty.")
            if len(encode_text(command, guest.codec)) >= procmsg.COMMAND_MAX:
                raise Refusal(
                    f"command must be shorter than {procmsg.COMMAND_MAX} bytes."
                )
            wait = wait_ms or (CAPTURE_WAIT_MS if capture_output else 0)
            flags = _WINDOW_FLAGS[window]
            if capture_output:
                flags |= proto.EXEC_CAPTURE
            elif wait:
                flags |= proto.EXEC_WAIT
            payload = procmsg.pack_proc_exec(
                flags, wait, max_output, command, directory, guest.codec
            )
            # The deadline of the request has to be longer than the wait.
            answer = await guest.request(
                proto.PROC_EXEC, payload, timeout_ms=guest.deadline(wait), changes=True
            )
            result = procmsg.parse_proc_exec(answer)
            output = result.pop("output")
            assert isinstance(output, bytes)
            if capture_output:
                result["output"] = decode_text(output, guest.oem_codec)
                result["output_bytes"] = len(output)
            return result

        arguments = {
            "command": command,
            "directory": directory,
            "wait_ms": wait_ms,
            "capture_output": capture_output,
            "window": window,
            "max_output": max_output,
        }
        return await bridge.run(
            "proc_exec",
            arguments,
            body,
            changes=True,
            write_class=proto.W_GENERAL,
            caps=proto.CAP_PROC,
            hints={
                proto.E_WIN32: (
                    "The program or the directory was not found, or the program "
                    "could not start."
                )
            },
        )

    @server.tool(
        description=(
            "Read the memory of a process of the guest. `pid` is a process id "
            "from proc_list, `address` the first byte (a number, or text such as "
            "'0x400000') and `length` the number of bytes, at most 1048576. "
            "`encoding` 'hex' returns hexadecimal text, 'base64' base64. A range "
            "that is not readable gives the error E_WIN32."
        ),
        annotations=READ_ONLY,
    )
    async def proc_read_memory(
        pid: int, address: int | str, length: int, encoding: str = "hex"
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            first = in_range(number(address, "address"), 0, 0xFFFFFFFF, "address")
            in_range(pid, 1, 0xFFFFFFFF, "pid")
            in_range(length, 1, procmsg.READ_MAX, "length")
            if encoding not in ("hex", "base64"):
                raise Refusal("encoding must be 'hex' or 'base64'.")
            payload = procmsg.pack_proc_read_mem(pid, first, length)
            data = procmsg.parse_blob(await guest.request(proto.PROC_READ_MEM, payload))
            result: dict[str, Any] = {
                "pid": pid,
                "address": first,
                "bytes": len(data),
                "encoding": encoding,
            }
            if encoding == "hex":
                result["hex"] = data.hex()
            else:
                result["base64"] = base64.b64encode(data).decode("ascii")
            return result

        arguments = {
            "pid": pid,
            "address": address,
            "length": length,
            "encoding": encoding,
        }
        return await bridge.run(
            "proc_read_memory", arguments, body, caps=proto.CAP_PROC
        )

    @server.tool(
        description=(
            "Write bytes into the memory of a process of the guest. `pid` is a "
            "process id from proc_list, `address` the first byte (a number, or "
            "text such as '0x400000'), `data_hex` the bytes as hexadecimal text. "
            "A wrong address can crash the process or, on Windows 9x, the whole "
            "system. Needs the write class procmem, which is off by default on "
            "the bridge and on the daemon."
        ),
        annotations=DESTRUCTIVE,
    )
    async def proc_write_memory(
        pid: int, address: int | str, data_hex: str
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            first = in_range(number(address, "address"), 0, 0xFFFFFFFF, "address")
            in_range(pid, 1, 0xFFFFFFFF, "pid")
            try:
                data = bytes.fromhex(data_hex)
            except ValueError:
                raise Refusal("data_hex is not hexadecimal text.") from None
            if not data or first + len(data) > 0x100000000:
                raise Refusal("data_hex is empty, or the range ends above 4 GiB.")
            room = guest.max_payload - 12
            done = 0
            while done < len(data):
                part = data[done : done + room]
                payload = procmsg.pack_proc_write_mem(pid, first + done, part)
                await guest.request(proto.PROC_WRITE_MEM, payload, changes=True)
                done += len(part)
            return {"pid": pid, "address": first, "bytes_written": done, "ok": True}

        arguments = {"pid": pid, "address": address, "data_hex": data_hex}
        return await bridge.run(
            "proc_write_memory",
            arguments,
            body,
            changes=True,
            write_class=proto.W_PROCMEM,
            caps=proto.CAP_PROC,
        )
