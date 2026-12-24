"""Prints every sentence about the Full profile, the driver or a tool of
another profile in the texts that an agent gets from the bridge: the
descriptions of the tools (tools/list), the instructions of the server
and the hints of sys_health.

    uv run --quiet --project bridge python tools/audit/sentences.py
"""
import asyncio
import re

from mcp import Client
from mcp9x_bridge import health, server
from mcp9x_bridge.config import Config

PROFILE = re.compile(r"[^.]*\b(Full profile|Minimal profile|MCP9X\.VXD|profile|the driver)\b[^.]*\.", re.IGNORECASE)
DRIVER_TOOLS = [
    "hw_physmem_read",
    "hw_physmem_write",
    "hw_kernmem_read",
    "hw_io_seq",
    "hw_disk_info",
    "hw_disk_read",
    "hw_disk_write",
    "hw_disk_lock",
    "hw_disk_unlock",
]


async def main() -> None:
    config = Config(host="127.0.0.1", port=9, secret=b"x", connect_timeout=1.0)
    async with Client(server.build_server(config)) as client:
        tools = (await client.list_tools()).tools
    print(f"{len(tools)} tools")
    print("-- sentences about the profile or the driver")
    for tool in tools:
        for match in PROFILE.finditer(tool.description or ""):
            print(f"{tool.name}: {' '.join(match.group(0).split())}")
    for match in PROFILE.finditer(server.INSTRUCTIONS):
        print(f"instructions: {' '.join(match.group(0).split())}")
    for state, hint in health.HINTS.items():
        for match in PROFILE.finditer(hint):
            print(f"hint of sys_health for {state}: {' '.join(match.group(0).split())}")
    print("-- names of other tools in the descriptions of the tools that need the driver")
    names = {tool.name for tool in tools}
    for tool in tools:
        if tool.name not in DRIVER_TOOLS:
            continue
        for sentence in re.split(r"(?<=\.)\s+", " ".join((tool.description or "").split())):
            others = sorted(n for n in names if n != tool.name and re.search(rf"\b{n}\b", sentence))
            if others:
                print(f"{tool.name}: {sentence}")


asyncio.run(main())
