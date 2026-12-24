"""MCP server (stdio) "host": what the agent of the audit measurement has
on the bridge host beside the tools of the bridge (docs/AUDIT.md, "The
conditions of a run"): the clock, and the files of one directory.
agent.sh puts a copy of each of these files into the directory of the
file transfers of the bridge of the session, and the description of
host_files says so.

    uv run --quiet --project bridge python hosttools.py DIRECTORY

The directory holds the files that a task names as given.
"""

from __future__ import annotations

import base64
import datetime
import sys
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp9x_bridge.runtime import READ_ONLY

GIVEN = Path(sys.argv[1]).resolve()

server = MCPServer(
    "host",
    instructions=(
        "The bridge host, the computer that this session runs on: its clock, "
        "and the files that a task names as given."
    ),
)


@server.tool(
    description=(
        "Read the clock of the bridge host: the local date and time, the "
        "name of its time zone with the offset from UTC, and the same "
        "moment in UTC."
    ),
    annotations=READ_ONLY,
)
def host_time() -> dict[str, Any]:
    now = datetime.datetime.now().astimezone()
    return {
        "local": now.strftime("%Y-%m-%d %H:%M:%S"),
        "weekday": now.strftime("%A"),
        "time_zone": now.tzname(),
        "utc_offset": now.strftime("%z"),
        "utc": now.astimezone(datetime.UTC).strftime("%Y-%m-%d %H:%M:%S"),
    }


@server.tool(
    description=(
        "List the given files on the bridge host, with their sizes in bytes. "
        "The directory of the file transfers of the bridge (host_dir in its "
        "sys_info) has a copy of each file under the same name."
    ),
    annotations=READ_ONLY,
)
def host_files() -> dict[str, Any]:
    files = sorted(path for path in GIVEN.iterdir() if path.is_file())
    return {"files": [{"name": p.name, "size": p.stat().st_size} for p in files]}


@server.tool(
    description=(
        "Read one of the given files on the bridge host. `name` is a name "
        "from host_files. `encoding` 'text' returns the content as text "
        "(the file must be ASCII; line ends are kept as they are), 'hex' "
        "as hexadecimal text and 'base64' as base64, for any file."
    ),
    annotations=READ_ONLY,
)
def host_read_file(name: str, encoding: str = "text") -> dict[str, Any]:
    path = GIVEN / name
    if Path(name).name != name or not path.is_file():
        raise ToolError(f"{name!r} is no given file; host_files lists them.")
    data = path.read_bytes()
    if encoding == "text":
        try:
            content = data.decode("ascii")
        except UnicodeDecodeError:
            raise ToolError(
                f"{name} is not ASCII text; read it with the encoding 'hex' "
                "or 'base64'."
            ) from None
    elif encoding == "hex":
        content = data.hex()
    elif encoding == "base64":
        content = base64.b64encode(data).decode("ascii")
    else:
        raise ToolError("encoding must be 'text', 'hex' or 'base64'.")
    return {"name": name, "size": len(data), "encoding": encoding, "content": content}


if __name__ == "__main__":
    server.run("stdio")
