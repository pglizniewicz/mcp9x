"""Calls every tool of the MCP server "host" (hosttools.py) without a
session and compares what host_read_file returns with the given files.

    python -B hostcheck.py HOSTTOOLS_PY GIVEN_DIR

Run in the environment of the bridge. GIVEN_DIR is the directory of the
given files. Exit status 1 when something differs.
"""
import asyncio
import base64
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

from mcp import Client

program, given = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
sys.argv = [str(program), str(given)]
spec = importlib.util.spec_from_file_location("hosttools", program)
hosttools = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hosttools)


def payload(result) -> dict:
    if result.structured_content is not None:
        return result.structured_content
    return json.loads(result.content[0].text)


async def main() -> int:
    bad = 0
    async with Client(hosttools.server) as client:
        tools = sorted(tool.name for tool in (await client.list_tools()).tools)
        print("tools:", tools)
        bad += tools != ["host_files", "host_read_file", "host_time"]
        print("host_time:", sorted(payload(await client.call_tool("host_time", {}))))
        listed = payload(await client.call_tool("host_files", {}))["files"]
        print("host_files:", listed)
        on_disk = sorted(p for p in given.iterdir() if p.is_file())
        bad += [f["name"] for f in listed] != [p.name for p in on_disk]
        for path in on_disk:
            data = path.read_bytes()
            want = hashlib.sha256(data).hexdigest()
            for encoding in ("text", "hex", "base64"):
                result = await client.call_tool(
                    "host_read_file", {"name": path.name, "encoding": encoding}
                )
                if result.is_error:
                    refused = encoding == "text" and not data.isascii()
                    bad += not refused
                    print(f"{path.name} {encoding}: error ({'expected' if refused else 'NOT expected'})")
                    continue
                got = payload(result)
                content = got["content"]
                if encoding == "text":
                    raw = content.encode("ascii")
                elif encoding == "hex":
                    raw = bytes.fromhex(content)
                else:
                    raw = base64.b64decode(content)
                same = hashlib.sha256(raw).hexdigest() == want and got["size"] == len(data)
                bad += not same
                print(f"{path.name} {encoding}: {len(raw)} bytes, {'same' if same else 'DIFFERENT'}")
        result = await client.call_tool("host_read_file", {"name": "../prompt.py"})
        print("a name outside the directory:", "error" if result.is_error else "NO ERROR")
        bad += not result.is_error
    print("differences:", bad)
    return 1 if bad else 0


sys.exit(asyncio.run(main()))
