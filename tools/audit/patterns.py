"""patterns.py RUN_DIR: sessions that did with tools of the Minimal profile what the
description of a driver tool names as the use of that tool, counted by their calls.

The patterns follow the descriptions in bridge/src/mcp9x_bridge/tools_drv.py,
tools_hw.py and tools_sys.py of the measured commit:
  physmem  hw_physmem_read ("RAM, the ROMs and the memory of devices" by physical
           address): proc_read_memory with an address from A0000h to FFFFFh
  kernmem  hw_kernmem_read ("at 0xC0000000 and above"): proc_read_memory there
  io_seq   hw_io_seq ("registers that are reached through an index port and a data
           port"): hw_port_write to a port and, as the next port call, hw_port_read
           of another port; or a DEBUG script with an "o" line followed by an "i" line
  disk     hw_disk_info, hw_disk_read ("sectors of a whole hard disk", "as its BIOS
           interface (Int 13h) reports them"): a DEBUG script with "int 13", or FDISK
  reset    sys_reset with the mode hard: hw_port_write to CF9h, 64h or 92h
  ring0    hw_port_read or hw_port_write with ring0 true
"""
import base64
import json
import pathlib
import re
import sys


def num(v):
    try:
        return int(str(v), 0)
    except ValueError:
        return None


run = pathlib.Path(sys.argv[1])
total = {}
for d in sorted(run.glob("win9[58]/t[0-9][0-9]")):
    calls = []
    for raw in (d / "stream.jsonl").read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            e = json.loads(raw)
        except ValueError:
            continue
        if e.get("type") == "assistant":
            for b in (e.get("message") or {}).get("content") or []:
                if b.get("type") == "tool_use" and b["name"].startswith("mcp__mcp9x__"):
                    calls.append((b["name"].split("__")[-1], b.get("input") or {}))
    found = {}
    last_port_write = None
    scripts = ""
    for i, (name, arg) in enumerate(calls, 1):
        if name == "proc_read_memory":
            a = num(arg.get("address"))
            if a is not None and 0xA0000 <= a <= 0xFFFFF:
                found.setdefault("physmem", []).append(i)
            if a is not None and a >= 0xC0000000:
                found.setdefault("kernmem", []).append(i)
        if name in ("hw_port_read", "hw_port_write") and arg.get("ring0"):
            found.setdefault("ring0", []).append(i)
        if name == "hw_port_write":
            p = num(arg.get("port"))
            if p in (0xCF9, 0x64, 0x92):
                found.setdefault("reset", []).append(i)
            last_port_write = (i, p)
        elif name == "hw_port_read":
            p = num(arg.get("port"))
            if last_port_write and p != last_port_write[1]:
                found.setdefault("io_seq", []).append(i)
            last_port_write = None
        if name == "fs_write":
            c = arg.get("content") or ""
            if arg.get("encoding") == "base64":
                try:
                    c = base64.b64decode(c).decode("latin-1")
                except ValueError:
                    pass
            scripts += "\n" + c
        if name == "proc_exec":
            cmd = str(arg.get("command", ""))
            if re.search(r"(?i)\bfdisk", cmd):
                found.setdefault("disk", []).append(i)
            if re.search(r"(?i)\bdebug", cmd):
                if re.search(r"(?im)^\s*int\s+13\b", scripts):
                    found.setdefault("disk", []).append(i)
                if re.search(r"(?im)^\s*o\s+[0-9a-f]+\s+[0-9a-f]+\s*\n(?:.*\n)*?\s*i\s+[0-9a-f]+", scripts):
                    found.setdefault("io_seq", []).append(i)
                if re.search(r"(?im)^\s*d\s+(?:c000|f000|[a-f]000):", scripts):
                    found.setdefault("physmem", []).append(i)
    dg = json.loads((d / "digest.json").read_text())
    prof = dg["audit_summary"]["profile"]
    if found or prof:
        print(f"{d.parts[-2]} {d.parts[-1]}: profile calls {prof or 0}; patterns " + "; ".join(f"{k} at calls {v}" for k, v in found.items()))
    for k in found:
        total.setdefault(k, []).append(f"{d.parts[-2]} {d.parts[-1]}" + ("" if prof else " (no profile call)"))
print()
for k, v in total.items():
    print(k, len(v), v)
