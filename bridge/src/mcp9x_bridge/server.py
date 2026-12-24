"""The MCP server of the bridge (stdio transport).

The tools are in the modules `tools_fs`, `tools_reg`, `tools_proc`,
`tools_ui`, `tools_buttons`, `tools_controls`, `tools_tabs`, `tools_toolbar`,
`tools_input`, `tools_com`, `tools_hw`, `tools_drv` (the tools that need
the driver of the Full profile) and `tools_sys` (sys_reset); this file
has sys_ping, sys_health and sys_info. The session with the daemon is
opened at the first tool call, so the server starts and lists its tools
while the guest is down.

The process ends when its input ends or when a signal of END_SIGNALS
ends it (`serve_stdio`). In both cases each call that still runs is
recorded with the status "cancelled", and the audit log gets its
summary line.
"""

from __future__ import annotations

import asyncio
import os
import signal
import sys
import time
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from typing import Any

from mcp.server.mcpserver import MCPServer

from . import (
    __version__,
    health,
    tools_buttons,
    tools_com,
    tools_controls,
    tools_drv,
    tools_fs,
    tools_hw,
    tools_input,
    tools_proc,
    tools_reg,
    tools_sys,
    tools_tabs,
    tools_toolbar,
    tools_ui,
)
from .audit import STATUS_OK, AuditLog
from .client import GuestClient
from .config import Config, ConfigError, build_parser, load_config
from .errors import ProtocolError
from .runtime import READ_ONLY, Bridge, make_client
from .sysmsg import WRITE_CLASS_NAMES, names_of

__all__ = ["READ_ONLY", "Bridge", "build_server", "main", "make_client"]

SERVER_NAME = "mcp9x-bridge"

INSTRUCTIONS = (
    "Bridge to the MCP9X daemon of a Windows 9x guest: files (fs_*), registry "
    "(reg_*), processes (proc_*), windows, controls, keyboard and mouse (ui_*), "
    "COM objects through IDispatch (com_*) and, on Windows 9x, I/O ports and "
    "disk sectors (hw_*). Physical and kernel memory, port I/O in Ring 0, "
    "whole hard disks and the mode 'hard' of sys_reset need the Full profile "
    "(the driver MCP9X.VXD on the guest). When a tool "
    "fails, or before a long task, call "
    "sys_health: it names the state of the guest (ok, ui_stalled, worker_down, "
    "worker_hung, unreachable, rejected) and the way to recover. Text of the "
    "guest is in its ANSI code page; a character that the code page lacks "
    "cannot be sent. The text of the com_* tools is UTF-16 and has no such "
    "limit. A window is named by its handle (hwnd), a number from "
    "ui_get_window_tree or ui_find_window; handles change when a program "
    "restarts. A COM object is named by a handle from com_create, com_attach "
    "or a result; a com_* tool that returns `pending` leaves its call running, "
    "and com_result returns the result. A tool that changes the guest needs "
    "its write class on the bridge and on the daemon; sys_info lists the "
    "classes in effect. fs_upload and fs_download copy a file between the "
    "bridge host and the guest, and the content of the file is neither an "
    "argument nor a result of the call. On the bridge host they work only "
    "in the directory that sys_info names as host_dir, and they are refused "
    "when it is null."
)


def forbid_unknown_arguments(server: MCPServer) -> None:
    """Makes every tool refuse an argument that it does not have.

    The SDK ignores unknown arguments, so a misspelled optional argument
    would give the result of a call without it. After this function a
    call with an unknown argument fails before the tool runs, and the
    schema of every tool has `additionalProperties: false`.

    This uses internals of the MCP SDK (mcp 2.3.0), which has no public
    setting for it: `_tool_manager`, `fn_metadata.arg_model` (the pydantic
    model that validates the arguments) and `parameters` (the published
    schema). A later SDK that changes them makes this function or
    test_tools.py fail.
    """
    for tool in server._tool_manager.list_tools():
        model = tool.fn_metadata.arg_model
        model.model_config["extra"] = "forbid"
        model.model_rebuild(force=True)
        tool.parameters = model.model_json_schema(by_alias=True)


def build_server(
    config: Config,
    client: GuestClient | None = None,
    audit: AuditLog | None = None,
    bridge: Bridge | None = None,
) -> MCPServer:
    """Builds the MCP server with its tools.

    `bridge` is the bridge that the tools use; without it the server has
    one of its own, made of the three other arguments.
    """
    if bridge is None:
        bridge = Bridge(config, client, audit)

    @asynccontextmanager
    async def lifespan(_server: MCPServer) -> AsyncIterator[None]:
        try:
            yield
        finally:
            await bridge.close()

    server = MCPServer(
        SERVER_NAME,
        instructions=INSTRUCTIONS,
        version=__version__,
        lifespan=lifespan,
    )

    @server.tool(
        description=(
            "Send bytes to the daemon and check that it returns them. Reports the "
            "round trip time. Use it to check that the guest answers."
        ),
        annotations=READ_ONLY,
    )
    async def sys_ping(data: str = "") -> dict[str, Any]:
        """`data` is text to send (UTF-8); it may be empty."""
        payload = data.encode("utf-8")

        async def call() -> float:
            start = time.monotonic()
            echoed = await bridge.client.ping(payload)
            elapsed = time.monotonic() - start
            if echoed != payload:
                raise ProtocolError("the daemon returned other bytes than it got")
            return elapsed

        elapsed = await bridge.run_read("sys_ping", {"data": data}, call)
        return {
            "ok": True,
            "bytes": len(payload),
            "round_trip_ms": round(elapsed * 1000, 3),
            "ui_stalled": bridge.client.ui_stalled,
        }

    @server.tool(
        description=(
            "Report the state of the guest: ok, ui_stalled, worker_down, "
            "worker_hung, unreachable or rejected, with a recovery hint and the "
            "counters of the daemon. Works when the guest is down or stalled. "
            "`bridge` has the counters of the bridge; guest_clock_questions "
            "counts how often the bridge asked the daemon for the clock of "
            "the guest, because a request had no response by its deadline on "
            "the clock of the host: on a guest whose clock runs slower, as "
            "that of an emulated machine can, an answer takes that much longer."
        ),
        annotations=READ_ONLY,
    )
    async def sys_health() -> dict[str, Any]:
        with bridge.running("sys_health", {}):
            report = await health.check(bridge.client)
        bridge.audit.record("sys_health", {}, STATUS_OK, detail=report.state)
        result = report.as_dict()
        result["bridge"] = bridge.status()
        return result

    @server.tool(
        description=(
            "Describe the guest: Windows version and build, code pages, memory, "
            "processor, directories, daemon version, capabilities and enabled "
            "write classes. `host_dir` is the directory of the bridge host that "
            "fs_upload and fs_download work in, or null when the configuration "
            "of the bridge names none: the two tools are then refused."
        ),
        annotations=READ_ONLY,
    )
    async def sys_info() -> dict[str, Any]:
        system = await bridge.run_read("sys_info", {}, bridge.client.sysinfo)
        session = bridge.client.session
        guest_classes = 0 if session is None else session.write_classes
        return {
            "session": None if session is None else session.as_dict(),
            "system": system,
            "write_classes": {
                "guest": names_of(guest_classes, WRITE_CLASS_NAMES),
                "bridge": config.write_class_names,
                "effective": names_of(
                    guest_classes & config.write_classes, WRITE_CLASS_NAMES
                ),
            },
            "host_dir": None if config.host_dir is None else str(config.host_dir),
        }

    tools_fs.register(server, bridge)
    tools_reg.register(server, bridge)
    tools_proc.register(server, bridge)
    tools_ui.register(server, bridge)
    tools_buttons.register(server, bridge)
    tools_controls.register(server, bridge)
    tools_tabs.register(server, bridge)
    tools_toolbar.register(server, bridge)
    tools_input.register(server, bridge)
    tools_com.register(server, bridge)
    tools_hw.register(server, bridge)
    tools_drv.register(server, bridge)
    tools_sys.register(server, bridge)
    forbid_unknown_arguments(server)
    return server


# The signals that end the bridge. An MCP client can end the server that
# it started by sending it a signal, without closing the input of the
# server first: Claude Code 2.1.357 sent SIGINT and, 100 ms later, SIGTERM,
# and a server that ignored both had stopped running 400 ms after SIGTERM
# (docs/TESTING.md, "The end of the bridge by a signal"). SIGHUP comes from
# a terminal that closes. The names that a host system lacks are left out.
END_SIGNALS = tuple(
    getattr(signal, name)
    for name in ("SIGINT", "SIGTERM", "SIGHUP")
    if hasattr(signal, name)
)


async def serve_stdio(server: MCPServer, bridge: Bridge) -> None:
    """Runs the server on the standard streams until its input ends.

    A signal of END_SIGNALS ends the process before that. The unfinished
    file of a running fs_download is removed. Each call that still runs
    is recorded with the status "cancelled", as when the input ends: the
    summary line counts it, and a call that changes the guest also gets
    a line of its own. Then the audit log gets its summary line and the
    signal has its default action, so the exit status of the process
    shows which signal ended it. The process does not wait for the
    cancelled calls: Claude Code 2.1.357 gave a server that it had
    started itself about half a second (docs/TESTING.md).

    The session with the daemon ends with the process. For the daemon
    this is the same as when the bridge closes the session, because the
    bridge sends nothing before it closes the connection.

    The event loop calls `end` between two steps of its tasks, never
    inside one, so `end` does not interrupt the write of an audit line.
    On a Windows host the signals are not handled.
    """
    loop = asyncio.get_running_loop()

    def end(number: int) -> None:
        try:
            bridge.give_up()
        finally:
            signal.signal(number, signal.SIG_DFL)
            os.kill(os.getpid(), number)

    for number in END_SIGNALS:
        try:
            loop.add_signal_handler(number, end, number)
        except NotImplementedError:
            # The event loop of a Windows host takes no signal handler.
            break
    await server.run_stdio_async()


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point of the `mcp9x-bridge` command."""
    try:
        config = load_config(argv)
    except ConfigError as exc:
        build_parser().print_usage(sys.stderr)
        sys.stderr.write(f"mcp9x-bridge: error: {exc}\n")
        return 2
    bridge = Bridge(config)
    asyncio.run(serve_stdio(build_server(config, bridge=bridge), bridge))
    return 0


if __name__ == "__main__":
    sys.exit(main())
