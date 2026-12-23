"""Helpers shared by the tests of the bridge.

They live here and not in conftest.py, so that test modules can import
them by a name that no other test directory uses.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any

from mcp import Client
from mcp.types import CallToolResult, TextContent
from mcp9x_bridge import server
from mcp9x_bridge.audit import AuditLog
from mcp9x_bridge.client import GuestClient
from mcp9x_bridge.config import Config

if TYPE_CHECKING:
    from fakeguest import FakeGuest

REPO_ROOT = Path(__file__).resolve().parents[2]
VECTORS = REPO_ROOT / "tests" / "vectors"

# Builds a client of the fake daemon; keyword arguments override the defaults.
ClientFactory = Callable[..., GuestClient]


def vector_lines(name: str) -> list[list[str]]:
    """Returns the fields of the data lines of a file in tests/vectors."""
    lines = (VECTORS / name).read_text(encoding="ascii").splitlines()
    return [line.split() for line in lines if line.strip() and not line.startswith("#")]


async def wait_until(condition: Callable[[], bool], timeout: float = 2.0) -> None:
    """Waits until `condition` holds; fails the test after `timeout` seconds."""
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "condition not reached in time"
        await asyncio.sleep(0.005)


def config_for(guest: FakeGuest, **overrides: Any) -> Config:
    """The configuration of a bridge that talks to the fake daemon."""
    options: dict[str, Any] = {
        "host": "127.0.0.1",
        "port": guest.port,
        "secret": guest.secret,
        "connect_timeout": 1.0,
    }
    options.update(overrides)
    return Config(**options)


class Tools:
    """The tools of a bridge, called through an MCP client in process."""

    def __init__(self, mcp_client: Client) -> None:
        self.mcp_client = mcp_client

    async def result(self, tool: str, /, **arguments: Any) -> CallToolResult:
        return await self.mcp_client.call_tool(tool, arguments)

    async def call(self, tool: str, /, **arguments: Any) -> dict[str, Any]:
        """Calls a tool that must succeed; returns its structured content."""
        result = await self.result(tool, **arguments)
        assert not result.is_error, result.content
        assert result.structured_content is not None
        return result.structured_content

    async def error(self, tool: str, /, **arguments: Any) -> str:
        """Calls a tool that must fail; returns the text of the error."""
        result = await self.result(tool, **arguments)
        assert result.is_error, result.structured_content
        (block,) = result.content
        assert isinstance(block, TextContent)
        return block.text


@asynccontextmanager
async def tools_for(
    guest: FakeGuest, audit: AuditLog | None = None, **overrides: Any
) -> AsyncIterator[Tools]:
    """Opens the tools of a bridge in front of the fake daemon."""
    built = server.build_server(config_for(guest, **overrides), audit=audit)
    async with Client(built) as mcp_client:
        yield Tools(mcp_client)


def sent(guest: FakeGuest, cmd_id: int) -> int:
    """How many requests with this command the fake daemon received."""
    return sum(1 for command, _req_id in guest.requests if command == cmd_id)


def tool_commands(guest: FakeGuest) -> list[int]:
    """The commands that the fake daemon received, without the SYS ones."""
    return [command for command, _req_id in guest.requests if command >= 0x100]


def _audit_records(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text("utf-8").splitlines()]


def audit_lines(path: Path) -> list[dict[str, Any]]:
    """The records of the calls in an audit log file."""
    return [record for record in _audit_records(path) if "summary" not in record]


def audit_summaries(path: Path) -> list[dict[str, Any]]:
    """The counters that each closed bridge wrote to an audit log file."""
    return [record["summary"] for record in _audit_records(path) if "summary" in record]
