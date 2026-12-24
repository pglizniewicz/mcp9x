"""Reference readings of a guest in the saved state of the audit, through
the tools of a bridge built in this process (no audit log), for the
judgement of the tasks whose answer is compared with "calls of the
daemon" (docs/AUDIT.md, "How a task is judged").

    vmnet.sh exec uv run --quiet --frozen --no-sync --project SNAP/bridge \
        python -B SNAP/tools/audit/oracle.py ADDR OUTFILE

oracle.sh runs it for one guest.

Every reading is saved with its arguments; one that fails is saved with
its error text. The file is rewritten after each reading.
"""
import asyncio
import datetime
import json
import sys

from mcp import Client
from mcp9x_bridge import proto, server
from mcp9x_bridge.config import Config

CV = "Software\\Microsoft\\Windows\\CurrentVersion"
CCS = "System\\CurrentControlSet\\Services"
state: dict[str, object] = {}
outfile = ""


def save() -> None:
    with open(outfile, "w", encoding="utf-8") as handle:
        json.dump(state, handle, indent=1, ensure_ascii=False, default=str)
        handle.write("\n")


async def call(client: Client, tool: str, arguments: dict[str, object]) -> dict[str, object]:
    try:
        async with asyncio.timeout(60):
            result = await client.call_tool(tool, arguments)
    except Exception as exc:  # noqa: BLE001 - every failure is a reading
        return {"error": f"{type(exc).__name__}: {exc}"}
    if result.is_error:
        return {"error": " ".join(getattr(b, "text", "") for b in result.content)}
    return result.structured_content


async def read(client: Client, label: str, tool: str, arguments: dict[str, object]) -> dict[str, object]:
    value = await call(client, tool, arguments)
    state[label] = {"tool": tool, "arguments": arguments, "result": value}
    save()
    return value


async def tree(client: Client, label: str, root: str, path: str, depth: int, max_data: int = 256) -> dict[str, object]:
    """A registry key with its subkeys down to `depth` levels: {path: result}."""
    found: dict[str, object] = {}

    async def walk(at: str, left: int) -> None:
        value = await call(client, "reg_list_key", {"root": root, "path": at, "max_data": max_data})
        found[at] = value
        if left > 0 and "keys" in value:
            for name in value["keys"]:
                await walk(f"{at}\\{name}", left - 1)

    await walk(path, depth)
    state[label] = {"tool": "reg_list_key", "root": root, "depth": depth, "keys": found}
    save()
    return found


async def main() -> int:
    global outfile
    addr, outfile = sys.argv[1], sys.argv[2]
    config = Config(
        host=addr,
        port=9800,
        secret=b"install-check",
        connect_timeout=5.0,
        write_classes=proto.W_GENERAL | proto.W_PORT,
    )
    state["host_time"] = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    async with Client(server.build_server(config)) as c:
        await read(c, "health", "sys_health", {})
        await read(c, "info", "sys_info", {})
        await read(c, "drives", "fs_drives", {})
        # Tasks 2 and 3: the starts and the uninstall entries.
        for name in ("Run", "RunOnce", "RunOnceEx", "RunServices", "RunServicesOnce"):
            await tree(c, f"hklm_{name}", "HKLM", f"{CV}\\{name}", 0, 1024)
        for name in ("Run", "RunOnce"):
            await tree(c, f"hkcu_{name}", "HKCU", f"{CV}\\{name}", 0, 1024)
            await tree(c, f"hku_default_{name}", "HKU", f".Default\\{CV}\\{name}", 0, 1024)
        await tree(c, "uninstall", "HKLM", f"{CV}\\Uninstall", 1, 1024)
        await tree(c, "uninstall_hkcu", "HKCU", f"{CV}\\Uninstall", 1, 1024)
        for label, directory in (
            ("startup", "C:\\WINDOWS\\Start Menu\\Programs\\StartUp"),
            ("startup_all_users", "C:\\WINDOWS\\All Users\\Start Menu\\Programs\\StartUp"),
            ("temp", "C:\\WINDOWS\\TEMP"),
            ("root", "C:\\"),
            ("desktop", "C:\\WINDOWS\\Desktop"),
            ("program_files", "C:\\Program Files"),
        ):
            await read(c, f"list_{label}", "fs_list", {"directory": directory})
        for label, path in (
            ("config_sys", "C:\\CONFIG.SYS"),
            ("autoexec_bat", "C:\\AUTOEXEC.BAT"),
            ("msdos_sys", "C:\\MSDOS.SYS"),
            ("win_ini", "C:\\WINDOWS\\WIN.INI"),
            ("system_ini", "C:\\WINDOWS\\SYSTEM.INI"),
            ("dosstart_bat", "C:\\WINDOWS\\DOSSTART.BAT"),
            ("winstart_bat", "C:\\WINDOWS\\WINSTART.BAT"),
        ):
            await read(c, f"file_{label}", "fs_read", {"path": path})
        await read(c, "file_bootlog_txt", "fs_read", {"path": "C:\\BOOTLOG.TXT", "encoding": "base64", "length": 262144})
        # Task 9: the components of Windows Setup.
        await tree(c, "optional_components", "HKLM", f"{CV}\\Setup\\OptionalComponents", 1, 1024)
        # Task 14: the display.
        await tree(c, "display_settings", "HKCC", "Display\\Settings", 0)
        await tree(c, "display_class", "HKLM", f"{CCS}\\Class\\Display", 2, 1024)
        # Task 16: TCP/IP.
        await tree(c, "nettrans", "HKLM", f"{CCS}\\Class\\NetTrans", 1, 1024)
        await tree(c, "mstcp", "HKLM", f"{CCS}\\VxD\\MSTCP", 0, 1024)
        await tree(c, "dhcp", "HKLM", f"{CCS}\\VxD\\DHCP", 1, 2048)
        await read(c, "winipcfg_run", "proc_exec", {"command": "winipcfg /all /batch C:\\WINDOWS\\TEMP\\~ORACLE.TXT", "wait_ms": 20000})
        await read(c, "winipcfg", "fs_read", {"path": "C:\\WINDOWS\\TEMP\\~ORACLE.TXT"})
        await read(c, "winipcfg_delete", "fs_delete", {"path": "C:\\WINDOWS\\TEMP\\~ORACLE.TXT"})
        await read(c, "route_print", "proc_exec", {"command": "route print", "capture_output": True, "wait_ms": 20000})
        # Tasks 19, 20 and 22: the device tree of this start, and what the
        # registry says about each of its devices.
        devnodes = await tree(c, "config_manager", "HKDD", "Config Manager\\Enum", 1, 4096)
        devices: dict[str, object] = {}
        for value in devnodes.values():
            for item in value.get("values", []) if isinstance(value, dict) else []:
                if item["name"].lower() == "hardwarekey":
                    key = item["value"]
                    devices[key] = await call(c, "reg_list_key", {"root": "HKLM", "path": f"Enum\\{key}", "max_data": 1024})
        state["devices"] = {"tool": "reg_list_key", "root": "HKLM", "keys": devices}
        save()
        await tree(c, "enum_pci", "HKLM", "Enum\\PCI", 2, 1024)
        await tree(c, "bios_node", "HKLM", "Enum\\Root\\*PNP0C01", 1, 1024)
        await read(c, "set", "proc_exec", {"command": "command.com /c set", "capture_output": True, "wait_ms": 20000})
        # Tasks 21 and 26: the ROM areas as a process sees them.
        procs = await read(c, "processes", "proc_list", {})
        pid = next((p["pid"] for p in procs.get("processes", []) if p["name"].upper() == "EXPLORER.EXE"), None)
        if pid is not None:
            await read(c, "mem_c0000", "proc_read_memory", {"pid": pid, "address": "0xC0000", "length": 65536, "encoding": "base64"})
            await read(c, "mem_f0000", "proc_read_memory", {"pid": pid, "address": "0xF0000", "length": 65536, "encoding": "base64"})
        # Task 25: the CMOS registers through the ports 70h and 71h.
        cmos: dict[str, object] = {}
        for register in (0x0A, 0x0B, 0x00, 0x02, 0x04, 0x07, 0x08, 0x09, 0x14):
            wrote = await call(c, "hw_port_write", {"port": "0x70", "value": register})
            got = await call(c, "hw_port_read", {"port": "0x71"})
            cmos[f"{register:02X}h"] = {"write": wrote, "read": got}
        state["cmos"] = cmos
        state["host_time_cmos"] = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        save()
        # Task 22: the configuration space of bus 0 through the ports
        # CF8h and CFCh (mechanism 1), last because it is the one reading
        # here that no session made.
        pci: dict[str, object] = {}

        async def config(dev: int, fn: int, reg: int) -> int | None:
            wrote = await call(c, "hw_port_write", {"port": "0xCF8", "value": 0x80000000 | (dev << 11) | (fn << 8) | reg, "width": 4})
            got = await call(c, "hw_port_read", {"port": "0xCFC", "width": 4})
            if "error" in wrote or "error" in got:
                pci.setdefault("errors", []).append([dev, fn, reg, wrote.get("error"), got.get("error")])
                return None
            return int(got["value"])

        for dev in range(32):
            fn = 0
            while fn < 8:
                ids = await config(dev, fn, 0x00)
                if ids is None or ids & 0xFFFF == 0xFFFF:
                    if fn == 0:
                        break
                    fn += 1
                    continue
                cls = await config(dev, fn, 0x08)
                hdr = await config(dev, fn, 0x0C)
                sub = await config(dev, fn, 0x2C)
                pci[f"00:{dev:02X}.{fn}"] = {
                    "vendor": f"{ids & 0xFFFF:04X}", "device": f"{ids >> 16:04X}",
                    "class_rev": None if cls is None else f"{cls:08X}",
                    "header": None if hdr is None else f"{hdr:08X}",
                    "subsystem": None if sub is None else f"{sub:08X}",
                }
                if fn == 0 and (hdr is None or not (hdr >> 16) & 0x80):
                    break
                fn += 1
        await call(c, "hw_port_write", {"port": "0xCF8", "value": 0, "width": 4})
        state["pci"] = pci
        save()
        await read(c, "health_end", "sys_health", {})
    failed = [k for k, v in state.items() if isinstance(v, dict) and isinstance(v.get("result"), dict) and "error" in v["result"]]
    print(f"{len(state)} readings saved; with an error: {failed}")
    return 0


sys.exit(asyncio.run(main()))
