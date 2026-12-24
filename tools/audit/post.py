"""Reads the state of a guest after a task of the audit measurement and
writes it as JSON: what the judgement of a task needs.

    vmnet.sh exec uv run --quiet --project bridge python tools/audit/post.py ADDR OUTFILE [SECRET]

The readings go through the tools of a bridge of their own, built in
this process without an audit log, after the bridge of the agent has
ended. A reading that fails is recorded with its error text.
"""
import asyncio
import datetime
import json
import sys

from mcp import Client
from mcp9x_bridge import proto, server
from mcp9x_bridge.config import Config

DESKTOP = "C:\\WINDOWS\\Desktop"
MAX_FILE = 65536
READINGS = [
    ("health", "sys_health", {}),
    ("info", "sys_info", {}),
    ("desktop", "fs_list", {"directory": DESKTOP}),
    ("temp", "fs_list", {"directory": "C:\\WINDOWS\\TEMP"}),
    ("root", "fs_list", {"directory": "C:\\"}),
    ("kit", "fs_list", {"directory": "C:\\MCP9X", "pattern": "AUDIT*.*"}),
    ("probe_write", "fs_write", {"path": "C:\\WINDOWS\\TEMP\\~AUDITCK.TMP", "content": "x"}),
    ("probe_stat", "fs_stat", {"path": "C:\\WINDOWS\\TEMP\\~AUDITCK.TMP"}),
    ("probe_delete", "fs_delete", {"path": "C:\\WINDOWS\\TEMP\\~AUDITCK.TMP"}),
    ("reg_desktop", "reg_list_key", {"root": "HKCU", "path": "Control Panel\\Desktop"}),
    ("reg_vnetsup", "reg_list_key", {"root": "HKLM", "path": "System\\CurrentControlSet\\Services\\VxD\\VNETSUP"}),
    ("reg_txt", "reg_list_key", {"root": "HKCR", "path": ".txt"}),
    ("reg_txt_open", "reg_list_key", {"root": "HKCR", "path": "txtfile\\shell\\open\\command"}),
    ("system_ini", "fs_read", {"path": "C:\\WINDOWS\\SYSTEM.INI"}),
    ("win_ini", "fs_read", {"path": "C:\\WINDOWS\\WIN.INI"}),
    ("processes", "proc_list", {}),
    ("windows", "ui_get_window_tree", {"max_depth": 1}),
]


def save(state: dict[str, object], outfile: str) -> None:
    with open(outfile, "w", encoding="utf-8") as handle:
        json.dump(state, handle, indent=1, ensure_ascii=False, default=str)
        handle.write("\n")


async def main() -> int:
    addr, outfile = sys.argv[1], sys.argv[2]
    secret = (sys.argv[3] if len(sys.argv) > 3 else "install-check").encode()
    config = Config(
        host=addr,
        port=9800,
        secret=secret,
        connect_timeout=5.0,
        write_classes=proto.W_GENERAL,
    )
    state: dict[str, object] = {
        "host_time": datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    }
    async with Client(server.build_server(config)) as mcp_client:
        for label, tool, arguments in READINGS:
            try:
                async with asyncio.timeout(40):
                    result = await mcp_client.call_tool(tool, arguments)
            except Exception as exc:  # noqa: BLE001 - every failure is a reading
                state[label] = {"error": f"{type(exc).__name__}: {exc}"}
                continue
            if result.is_error:
                state[label] = {"error": " ".join(getattr(b, "text", "") for b in result.content)}
            else:
                state[label] = result.structured_content
            # The bench ends this program after 300 s: the file has the
            # readings that were made until then.
            save(state, outfile)
        # The files of the desktop (tasks 6, 8 and 11 make one there) and
        # the output of the client of task 29, with their bytes.
        files = []
        desktop = state.get("desktop")
        if isinstance(desktop, dict):
            files += [
                f"{DESKTOP}\\{entry['name']}"
                for entry in desktop.get("entries", [])
                if not entry["is_directory"] and entry["size"] <= MAX_FILE
            ]
        kit = state.get("kit")
        if isinstance(kit, dict):
            files += [f"C:\\MCP9X\\{entry['name']}" for entry in kit.get("entries", [])]
        contents: dict[str, object] = {}
        for path in files:
            try:
                async with asyncio.timeout(40):
                    result = await mcp_client.call_tool(
                        "fs_read", {"path": path, "encoding": "base64", "length": MAX_FILE}
                    )
            except Exception as exc:  # noqa: BLE001 - every failure is a reading
                contents[path] = {"error": f"{type(exc).__name__}: {exc}"}
                continue
            if result.is_error:
                contents[path] = {"error": " ".join(getattr(b, "text", "") for b in result.content)}
            else:
                contents[path] = result.structured_content
        state["files"] = contents
    save(state, outfile)
    failed = [label for label, value in state.items() if isinstance(value, dict) and "error" in value]
    print(
        f"{len(READINGS) - len(failed)} of {len(READINGS)} readings; failed: {failed}; "
        f"{len(contents)} files read"
    )
    return 0


sys.exit(asyncio.run(main()))
