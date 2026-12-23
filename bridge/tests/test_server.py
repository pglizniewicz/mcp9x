"""The MCP server: tools in process, and the real server over stdio."""

from __future__ import annotations

import asyncio
import json
import os
import signal
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any, TextIO
from unittest.mock import ANY

import pytest
from fakeguest import FakeGuest
from mcp import Client, StdioServerParameters, stdio_client
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, TextContent
from mcp9x_bridge import health, proto, server
from mcp9x_bridge.audit import AuditLog
from mcp9x_bridge.client import GuestClient
from mcp9x_bridge.config import ENV_CONFIG, Config
from mcp9x_bridge.errors import ConnectionLost
from mcp9x_bridge.runtime import Answer, Bridge, Guest, OutcomeUnknown, Refusal
from mcp9x_bridge.text import pack_u32
from support import audit_lines, audit_summaries, sent, tool_commands, wait_until

TOOL_NAMES = ["sys_health", "sys_info", "sys_ping"]


def config_for(guest: FakeGuest, **overrides: Any) -> Config:
    options: dict[str, Any] = {
        "host": "127.0.0.1",
        "port": guest.port,
        "secret": guest.secret,
        "connect_timeout": 1.0,
    }
    options.update(overrides)
    return Config(**options)


def structured(result: CallToolResult) -> dict[str, Any]:
    """Returns the structured content of a tool result that is not an error."""
    assert not result.is_error, result.content
    assert result.structured_content is not None
    return result.structured_content


def error_text(result: CallToolResult) -> str:
    assert result.is_error
    (block,) = result.content
    assert isinstance(block, TextContent)
    return block.text


async def test_sys_tools_are_listed_with_read_only_annotations(
    guest: FakeGuest,
) -> None:
    async with Client(server.build_server(config_for(guest))) as mcp_client:
        listing = await mcp_client.list_tools()
        assert mcp_client.server_info is not None
        assert mcp_client.server_info.name == "mcp9x-bridge"
        assert mcp_client.instructions is not None
        assert "sys_health" in mcp_client.instructions
    tools = {tool.name: tool for tool in listing.tools}
    # sys_reset is the one sys tool that changes the guest.
    assert sorted(name for name in tools if name.startswith("sys_")) == sorted(
        [*TOOL_NAMES, "sys_reset"]
    )
    assert tools["sys_reset"].annotations is not None
    assert tools["sys_reset"].annotations.destructive_hint is True
    for name in TOOL_NAMES:
        tool = tools[name]
        assert tool.annotations is not None
        assert tool.annotations.read_only_hint is True
        assert tool.annotations.destructive_hint is False
        wire = tool.model_dump(by_alias=True, exclude_none=True)
        assert wire["annotations"]["readOnlyHint"] is True
        assert wire["annotations"]["destructiveHint"] is False
        assert tool.description
        assert tool.description.isascii()
    # Listing the tools needs no session with the daemon.
    assert guest.connections == 0


async def test_sys_ping_reports_the_round_trip(guest: FakeGuest) -> None:
    async with Client(server.build_server(config_for(guest))) as mcp_client:
        result = structured(await mcp_client.call_tool("sys_ping", {"data": "zażółć"}))
        empty = structured(await mcp_client.call_tool("sys_ping", {}))
    assert result["ok"] is True
    assert result["bytes"] == len("zażółć".encode())
    assert result["ui_stalled"] is False
    assert 0 <= result["round_trip_ms"] < 2000
    assert empty["bytes"] == 0
    assert guest.sessions == 1


async def test_sys_info_describes_the_guest(guest: FakeGuest) -> None:
    config = config_for(guest, write_classes=0)
    async with Client(server.build_server(config)) as mcp_client:
        result = structured(await mcp_client.call_tool("sys_info", {}))
    assert result["session"]["os_name"] == "Windows 98 SE"
    assert result["session"]["ansi_cp"] == 1250
    assert "CAP_UI" in result["session"]["cap_names"]
    assert result["system"]["computer"] == "ŻÓŁW-98"
    assert result["system"]["windows_dir"] == "C:\\WINDOWS"
    assert result["write_classes"] == {
        "guest": ["W_GENERAL"],
        "bridge": [],
        "effective": [],
    }


async def test_sys_health_of_a_healthy_guest(guest: FakeGuest) -> None:
    async with Client(server.build_server(config_for(guest))) as mcp_client:
        result = structured(await mcp_client.call_tool("sys_health", {}))
    assert result["state"] == health.STATE_OK
    assert result["hint"] == health.HINTS[health.STATE_OK]
    assert result["health"]["sessions"] == 1
    assert result["bridge"]["connected"] is True
    assert result["bridge"]["reconnects"] == 0
    assert result["bridge"]["guest_clock_questions"] == 0
    assert result["bridge"]["unsupported_calls"] == {}
    assert result["bridge"]["profile_refusals"] == {}


async def test_sys_health_during_a_ui_stall(guest: FakeGuest) -> None:
    async with Client(server.build_server(config_for(guest))) as mcp_client:
        structured(await mcp_client.call_tool("sys_ping", {}))
        guest.set_ui_stalled(True)
        result = structured(await mcp_client.call_tool("sys_health", {}))
        ping = structured(await mcp_client.call_tool("sys_ping", {}))
    assert result["state"] == health.STATE_UI_STALLED
    assert result["ui_stalled_flag"] is True
    assert result["health"]["ui_stall_ms"] >= 1000
    assert "Win16Mutex" in result["hint"]
    assert ping["ui_stalled"] is True


async def test_sys_health_answers_when_the_guest_is_down(guest: FakeGuest) -> None:
    async with Client(server.build_server(config_for(guest))) as mcp_client:
        await guest.stop()
        result = structured(await mcp_client.call_tool("sys_health", {}))
        ping = await mcp_client.call_tool("sys_ping", {})
    assert result["state"] == health.STATE_WORKER_DOWN
    assert result["probe"] == health.PROBE_REFUSED
    assert result["health"] is None
    assert result["bridge"]["connected"] is False
    assert "supervisor" in result["hint"]
    text = error_text(ping)
    assert "worker_down" in text
    assert "supervisor" in text


async def test_sys_health_answers_when_the_daemon_is_silent(guest: FakeGuest) -> None:
    guest.silent = True
    config = config_for(guest, connect_timeout=0.3)
    async with Client(server.build_server(config)) as mcp_client:
        result = structured(await mcp_client.call_tool("sys_health", {}))
    assert result["state"] == health.STATE_WORKER_HUNG
    assert result["probe"] == health.PROBE_SILENT


async def test_sys_health_names_a_wrong_secret(guest: FakeGuest) -> None:
    config = config_for(guest, secret=b"wrong-secret")
    async with Client(server.build_server(config)) as mcp_client:
        result = structured(await mcp_client.call_tool("sys_health", {}))
        info = await mcp_client.call_tool("sys_info", {})
    assert result["state"] == health.STATE_REJECTED
    assert "E_AUTH" in result["detail"]
    assert "wrong-secret" not in json.dumps(result)
    assert "rejected" in error_text(info)
    assert "wrong-secret" not in error_text(info)


async def test_read_tool_is_run_again_after_a_lost_connection(guest: FakeGuest) -> None:
    client = GuestClient("127.0.0.1", guest.port, guest.secret)
    async with Client(
        server.build_server(config_for(guest), client=client)
    ) as mcp_client:
        # The handshake passes, the ping response is not sent, the retry works.
        guest.drop_after_frames = 2
        result = structured(await mcp_client.call_tool("sys_ping", {"data": "x"}))
        report = structured(await mcp_client.call_tool("sys_health", {}))
    assert result["ok"] is True
    assert report["bridge"]["reconnects"] == 1
    assert report["bridge"]["connections_lost"] == 1


async def test_tool_calls_are_counted_in_the_audit_log(
    guest: FakeGuest, tmp_path: Path
) -> None:
    audit = AuditLog(tmp_path / "audit.jsonl")
    async with Client(
        server.build_server(config_for(guest), audit=audit)
    ) as mcp_client:
        await mcp_client.call_tool("sys_ping", {"data": "x"})
        await mcp_client.call_tool("sys_info", {})
        await mcp_client.call_tool("sys_health", {})
        await guest.stop()
        await mcp_client.call_tool("sys_ping", {})
    counters = {
        "calls": 4,
        "by_status": {"OK": 3, "unavailable": 1},
        "unsupported": {},
        "profile": {},
    }
    assert audit.counters() == counters
    # Read-only calls are counted and have no line of their own; the
    # bridge wrote the counters when it closed.
    assert audit_lines(tmp_path / "audit.jsonl") == []
    assert audit_summaries(tmp_path / "audit.jsonl") == [counters]


async def test_call_that_needs_the_full_profile_is_refused_and_counted(
    guest: FakeGuest, tmp_path: Path
) -> None:
    """The hello of the fake daemon has the capabilities of the Minimal profile."""
    log = tmp_path / "audit.jsonl"
    bridge = Bridge(config_for(guest), audit=AuditLog(log))
    guest.caps &= ~proto.CAP_COM

    async def body(_session: Guest) -> None:
        raise AssertionError("the body of a refused call ran")

    try:
        with pytest.raises(ToolError) as physmem:
            await bridge.run(
                "hw_physmem_read",
                {"address": 0xA0000},
                body,
                caps=proto.CAP_HW_PORT | proto.CAP_HW_PHYSMEM,
            )
        with pytest.raises(ToolError) as both:
            await bridge.run(
                "hw_disk_read",
                {"lba": 0},
                body,
                caps=proto.CAP_VXD_DYNAMIC | proto.CAP_HW_DISK,
            )
        # A capability that the Minimal profile has too, missing in this
        # hello: the refusal is not one of the profile.
        with pytest.raises(ToolError) as com:
            await bridge.run("com_create", {"class": "X"}, body, caps=proto.CAP_COM)
        counters = {
            "calls": 3,
            "by_status": {"profile": 2, "refused": 1},
            "unsupported": {},
            "profile": {"hw_physmem_read": 1, "hw_disk_read": 1},
        }
        assert bridge.audit.counters() == counters
        assert bridge.status()["profile_refusals"] == counters["profile"]
    finally:
        await bridge.close()
    assert str(physmem.value) == (
        "This guest cannot run the call: the call needs the Full profile (the "
        "driver MCP9X.VXD on the guest), and the hello of the daemon lacks "
        "CAP_HW_PHYSMEM. Nothing was sent to the guest."
    )
    assert "lacks CAP_VXD_DYNAMIC, CAP_HW_DISK." in str(both.value)
    assert "the Full profile" not in str(com.value)
    assert tool_commands(guest) == []
    assert [
        (line["tool"], line["status"], line["arguments"], line["destructive"])
        for line in audit_lines(log)
    ] == [
        ("hw_physmem_read", "profile", {"address": 0xA0000}, False),
        ("hw_disk_read", "profile", {"lba": 0}, False),
    ]
    assert audit_summaries(log) == [counters]


async def test_call_that_the_client_gives_up_is_written_to_the_audit_log(
    guest: FakeGuest, tmp_path: Path
) -> None:
    log = tmp_path / "audit.jsonl"
    bridge = Bridge(config_for(guest), audit=AuditLog(log))

    async def body(session: Guest) -> None:
        await session.request(proto.SYS_PING, b"stands for a change", changes=True)

    arguments: dict[str, object] = {"path": "C:\\X.TXT"}
    try:
        # The daemon gets the request and answers it 5 s later; the client
        # of the bridge gives the call up before that.
        guest.delay = 5.0
        call = asyncio.create_task(
            bridge.run("fs_delete", arguments, body, changes=True)
        )
        await wait_until(lambda: sent(guest, proto.SYS_PING) == 1)
        call.cancel()
        with pytest.raises(asyncio.CancelledError):
            await call
        # A call that is given up before its request was sent: the daemon
        # does not answer the handshake of the next session.
        await bridge.client.close()
        guest.silent = True
        early = asyncio.create_task(
            bridge.run("fs_delete", arguments, body, changes=True)
        )
        await wait_until(lambda: guest.connections == 2)
        early.cancel()
        with pytest.raises(asyncio.CancelledError):
            await early
    finally:
        await bridge.close()
    lines = audit_lines(log)
    assert [
        (line["tool"], line["status"], line["destructive"], line["detail"])
        for line in lines
    ] == [
        ("fs_delete", "cancelled", True, "1 request(s) sent, 0 answered"),
        ("fs_delete", "cancelled", True, "0 request(s) sent, 0 answered"),
    ]
    assert lines[0]["arguments"] == arguments
    assert bridge.audit.counters()["by_status"] == {"cancelled": 2}


async def test_a_health_call_that_the_client_gives_up_is_counted(
    guest: FakeGuest,
) -> None:
    # The daemon does not answer the handshake, so the call waits.
    guest.silent = True
    bridge = Bridge(config_for(guest, connect_timeout=5.0))
    async with Client(server.build_server(bridge.config, bridge=bridge)) as mcp_client:
        call = asyncio.create_task(mcp_client.call_tool("sys_health", {}))
        await wait_until(lambda: guest.connections == 1)
        call.cancel()
        with pytest.raises(asyncio.CancelledError):
            await call
        await wait_until(lambda: bridge.audit.counters()["calls"] == 1)
    assert bridge.audit.counters()["by_status"] == {"cancelled": 1}


async def test_give_up_records_the_running_calls_and_writes_the_summary(
    guest: FakeGuest, tmp_path: Path
) -> None:
    """Checks what the handler of a signal does before the process ends."""
    log = tmp_path / "audit.jsonl"
    bridge = Bridge(config_for(guest), audit=AuditLog(log))
    started = asyncio.Event()

    async def body(_guest: Guest) -> None:
        started.set()
        await asyncio.sleep(30)

    arguments = {"path": "C:\\X.TXT"}
    change = asyncio.create_task(bridge.run("fs_delete", arguments, body, changes=True))
    read = asyncio.create_task(bridge.run("fs_read", arguments, body))
    try:
        await started.wait()
        await wait_until(lambda: len(bridge._running) == 2)
        bridge.give_up()
        assert [(line["tool"], line["status"]) for line in audit_lines(log)] == [
            ("fs_delete", "cancelled")
        ]
        assert audit_summaries(log) == [
            {
                "calls": 2,
                "by_status": {"cancelled": 2},
                "unsupported": {},
                "profile": {},
            }
        ]
    finally:
        change.cancel()
        read.cancel()
        await asyncio.gather(change, read, return_exceptions=True)
        await bridge.client.close()
    # The calls were recorded once: when they were cancelled after
    # give_up, the set of running calls was empty.
    assert bridge.audit.counters()["calls"] == 2


async def test_request_once_returns_the_response_with_its_session_and_status(
    guest: FakeGuest,
) -> None:
    bridge = Bridge(config_for(guest))
    seen: list[int] = []
    try:
        session = Guest(bridge, await bridge.client.connect())
        ok = await session.request_once(proto.SYS_PING, b"abc", check=seen.append)
        assert ok == Answer(1, ok.req_id, proto.OK, b"abc")
        assert (proto.SYS_PING, ok.req_id) in guest.requests
        # A status other than OK is returned, not raised: the session
        # holds no COM handle 5.
        refused = await session.request_once(proto.COM_RELEASE, pack_u32(5))
        assert (refused.session, refused.status) == (1, proto.E_BAD_ARGS)
        assert refused.req_id != ok.req_id
        assert (session.requests_sent, session.requests_answered) == (2, 2)

        # An exception of `check` leaves the request unsent.
        def refuse(_session: int) -> None:
            raise Refusal("not this one")

        with pytest.raises(Refusal, match="not this one"):
            await session.request_once(proto.SYS_PING, b"unsent", check=refuse)
        assert sent(guest, proto.SYS_PING) == 1
        assert session.requests_sent == 2

        # After the session ended, the request goes to the next one, and
        # `check` is called with its number.
        guest.drop_session()
        await wait_until(lambda: not bridge.client.connected)
        again = await session.request_once(proto.SYS_PING, b"next", check=seen.append)
        assert (again.session, again.payload) == (2, b"next")
        assert seen == [1, 2]
    finally:
        await bridge.close()


async def test_request_once_is_not_sent_again_when_its_session_ends(
    guest: FakeGuest,
) -> None:
    bridge = Bridge(config_for(guest))
    try:
        session = Guest(bridge, await bridge.client.connect())
        guest.delay = 5.0
        steps = ((1, False, ConnectionLost), (2, True, OutcomeUnknown))
        for count, changes, error in steps:
            call = asyncio.create_task(
                session.request_once(proto.SYS_PING, b"x", changes=changes)
            )
            await wait_until(lambda n=count: sent(guest, proto.SYS_PING) == n)
            guest.drop_session()
            with pytest.raises(error):
                await call
            assert sent(guest, proto.SYS_PING) == count
        assert (session.requests_sent, session.requests_answered) == (2, 0)
    finally:
        await bridge.close()


async def test_unknown_tool_argument_types_are_refused(guest: FakeGuest) -> None:
    async with Client(server.build_server(config_for(guest))) as mcp_client:
        result = await mcp_client.call_tool("sys_ping", {"data": {"not": "text"}})
    assert result.is_error


def run_main(*args: str) -> subprocess.CompletedProcess[str]:
    """Runs `python -m mcp9x_bridge` to its end; no config from the environment."""
    env = {name: value for name, value in os.environ.items() if name != ENV_CONFIG}
    return subprocess.run(
        [sys.executable, "-m", "mcp9x_bridge", *args],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
        stdin=subprocess.DEVNULL,
        env=env,
    )


def test_main_refuses_a_configuration_without_secret() -> None:
    done = run_main("--host", "127.0.0.1")
    assert done.returncode == 2
    assert done.stdout == ""
    assert "no secret" in done.stderr
    assert "usage: mcp9x-bridge" in done.stderr


def test_main_does_not_print_the_secret_of_a_bad_configuration(tmp_path: Path) -> None:
    path = tmp_path / "bridge.toml"
    path.write_text(
        '[guest]\nhost = "h"\nsecret = "hunter2"\nport = 99999\n', encoding="utf-8"
    )
    done = run_main("--config", str(path))
    assert done.returncode == 2
    assert "outside 1..65535" in done.stderr
    assert "hunter2" not in done.stderr + done.stdout


def test_console_script_is_installed() -> None:
    script = Path(sys.executable).with_name("mcp9x-bridge")
    assert script.exists()
    done = subprocess.run(
        [str(script), "--help"], capture_output=True, text=True, timeout=30, check=False
    )
    assert done.returncode == 0
    assert "--secret-file" in done.stdout


@pytest.fixture
def server_stderr(tmp_path: Path) -> Iterator[TextIO]:
    """A file that takes the stderr of the server subprocess."""
    with (tmp_path / "server.stderr").open("w+", encoding="utf-8") as handle:
        yield handle


async def test_real_server_over_stdio_lists_tools_and_pings(
    guest: FakeGuest, tmp_path: Path, server_stderr: TextIO
) -> None:
    """Starts `python -m mcp9x_bridge` as a subprocess and talks MCP over its pipes."""
    config = tmp_path / "bridge.toml"
    config.write_text(
        f'[guest]\nhost = "127.0.0.1"\nport = {guest.port}\n'
        f'secret = "{guest.secret.decode()}"\nconnect_timeout = 2.0\n',
        encoding="utf-8",
    )
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "mcp9x_bridge", "--config", str(config)],
    )
    transport = stdio_client(params, errlog=server_stderr)
    async with asyncio.timeout(60), Client(transport) as mcp_client:
        assert mcp_client.server_info is not None
        assert mcp_client.server_info.name == "mcp9x-bridge"
        listing = await mcp_client.list_tools()
        ping = structured(
            await mcp_client.call_tool("sys_ping", {"data": "over stdio"})
        )
        report = structured(await mcp_client.call_tool("sys_health", {}))
        info = structured(await mcp_client.call_tool("sys_info", {}))
        drives = structured(await mcp_client.call_tool("fs_drives", {}))
    names = {tool.name for tool in listing.tools}
    assert set(TOOL_NAMES) <= names
    assert {"fs_read", "reg_get_value", "proc_list", "ui_get_window_tree"} <= names
    assert [drive["letter"] for drive in drives["drives"]] == ["A", "C", "D"]
    assert (ping["ok"], ping["bytes"], ping["ui_stalled"]) == (True, 10, False)
    assert report["state"] == health.STATE_OK
    assert report["bridge"]["connected"] is True
    assert info["system"]["computer"] == "ŻÓŁW-98"
    assert guest.sessions == 1
    assert [cmd_id for cmd_id, _req_id in guest.requests].count(proto.SYS_PING) == 1
    # The server wrote its log to stderr; the secret is not in it.
    server_stderr.seek(0)
    log = server_stderr.read()
    assert "session with 127.0.0.1" in log
    assert guest.secret.decode() not in log


# These are the ways in which the test ends the server process. Claude
# Code 2.1.357 sends SIGINT and SIGTERM, and a server that was started
# through `uv run` gets both at the same moment (docs/TESTING.md, "The end
# of the bridge by a signal").
ENDS: dict[str, tuple[signal.Signals, ...]] = {
    "end-of-input": (),
    "SIGINT": (signal.SIGINT,),
    "SIGTERM": (signal.SIGTERM,),
    "SIGHUP": (signal.SIGHUP,),
    "SIGINT-and-SIGTERM": (signal.SIGINT, signal.SIGTERM),
}


@pytest.mark.parametrize("signals", ENDS.values(), ids=ENDS.keys())
async def test_the_server_process_ends_with_its_calls_in_the_audit_log(
    guest: FakeGuest,
    tmp_path: Path,
    server_stderr: TextIO,
    signals: tuple[signal.Signals, ...],
) -> None:
    """The process ends after one call that was answered and during one
    that changes the guest. In the cases with a signal its input stays
    open."""
    log = tmp_path / "audit.jsonl"
    config = tmp_path / "bridge.toml"
    config.write_text(
        f'[guest]\nhost = "127.0.0.1"\nport = {guest.port}\n'
        f'secret = "{guest.secret.decode()}"\nconnect_timeout = 2.0\n'
        f'[bridge]\naudit_log = "{log}"\n',
        encoding="utf-8",
    )
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "mcp9x_bridge",
        "--config",
        str(config),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=server_stderr,
    )
    assert process.stdin is not None
    assert process.stdout is not None

    async def send(message: dict[str, Any]) -> None:
        process.stdin.write(json.dumps(message).encode() + b"\n")
        await process.stdin.drain()

    async def call(number: int, tool: str, **arguments: object) -> None:
        await send(
            {
                "jsonrpc": "2.0",
                "id": number,
                "method": "tools/call",
                "params": {"name": tool, "arguments": arguments},
            }
        )

    async def answer() -> dict[str, Any]:
        return json.loads(await process.stdout.readline())

    path = "C:\\WINDOWS\\TEMP\\GONE.TMP"
    try:
        async with asyncio.timeout(30):
            await send(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-06-18",
                        "capabilities": {},
                        "clientInfo": {"name": "test", "version": "0"},
                    },
                }
            )
            assert (await answer())["result"]["serverInfo"]["name"] == "mcp9x-bridge"
            await send({"jsonrpc": "2.0", "method": "notifications/initialized"})
            await call(2, "sys_ping")
            assert (await answer())["result"]["structuredContent"]["ok"] is True
            # The daemon answers the next request after the process ended.
            guest.delay = 10.0
            await call(3, "fs_delete", path=path)
            await wait_until(lambda: sent(guest, proto.FS_DELETE) == 1)
        if signals:
            for number in signals:
                process.send_signal(number)
        else:
            process.stdin.close()
        # A server that does not handle SIGINT keeps running after that
        # signal while it waits for input.
        async with asyncio.timeout(5):
            code = await process.wait()
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    if signals:
        # The exit status shows which signal ended the process.
        assert -code in signals
    else:
        assert code == 0
    assert audit_lines(log) == [
        {
            "ts": ANY,
            "tool": "fs_delete",
            "arguments": {"path": path},
            "status": "cancelled",
            "destructive": True,
            "detail": "1 request(s) sent, 0 answered",
        }
    ]
    assert audit_summaries(log) == [
        {
            "calls": 2,
            "by_status": {"OK": 1, "cancelled": 1},
            "unsupported": {},
            "profile": {},
        }
    ]
