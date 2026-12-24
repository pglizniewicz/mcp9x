"""What pre.py, prep.py and lstemp.py share: a client of the daemon of a
guest and short forms of the requests that they send."""
import asyncio
import sys
import time
from pathlib import Path

# deploy.py is in tools, the directory above this one.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from deploy import read_file, write_file
from mcp9x_bridge import fsmsg, procmsg, proto, regmsg
from mcp9x_bridge.client import GuestClient
from mcp9x_bridge.errors import BridgeError, GuestError

# The names that a script may import from this module. Some of them are
# names that this module itself imports.
__all__ = [
    "CODEC",
    "BridgeError",
    "client",
    "execw",
    "fsmsg",
    "listing",
    "mkdir",
    "procs",
    "proto",
    "read_file",
    "runservices",
    "user_ini",
    "wait_session",
    "write_file",
]
CODEC = "cp1252"
RS = "Software\\Microsoft\\Windows\\CurrentVersion\\RunServices"


def client(addr, secret=b"test-secret"):
    return GuestClient(addr, 9800, secret, connect_timeout=5, backoff_initial=0.3, backoff_max=1.0)


async def runservices(c):
    a = await c.request(proto.REG_ENUM, regmsg.pack_reg_enum(regmsg.root_value("HKLM"), RS, 100, 600, CODEC))
    e = regmsg.parse_reg_enum(a, CODEC)
    return {v["name"]: regmsg.decode_value(v["type"], v["data"], CODEC) for v in e["values"]}


async def procs(c, word="MCP9X"):
    a = await c.request(proto.PROC_LIST)
    return [(p["pid"], p["exe"]) for p in procmsg.parse_proc_list(a, CODEC) if word.upper() in str(p["exe"]).upper()]


async def execw(c, command, wait_ms=30000, directory="C:\\"):
    flags = proto.EXEC_WAIT if wait_ms else 0
    a = await c.request(proto.PROC_EXEC, procmsg.pack_proc_exec(flags, wait_ms, 0, command, directory, CODEC), timeout_ms=wait_ms + 10000)
    r = procmsg.parse_proc_exec(a)
    return {k: r[k] for k in ("pid", "exited", "exit_code")}


async def mkdir(c, path):
    try:
        await c.request(proto.FS_MKDIR, fsmsg.pack_path(path, CODEC))
    except GuestError as exc:
        print(f"  mkdir {path}: {exc}")


async def listing(c, path):
    a = await c.request(proto.FS_LIST, fsmsg.pack_fs_list(path, "*", 100, CODEC))
    return [(e["name"], e["size"]) for e in fsmsg.parse_fs_list(a, CODEC)["entries"]]


def user_ini(secret="install-check", bridge="10.0.9.1"):
    text = Path("pkg/MCP9X.INI").read_text()
    assert "Secret=\n" in text and "Bridge=\n" in text
    text = text.replace("Secret=\n", f"Secret={secret}\n").replace("Bridge=\n", f"Bridge={bridge}\n")
    return text.replace("\n", "\r\n").encode("ascii")


async def wait_session(addr, secret, seconds):
    """A client with a session, or None when none came in the time."""
    started = time.monotonic()
    while True:
        c = client(addr, secret)
        try:
            await c.connect()
            return c, time.monotonic() - started
        except BridgeError as exc:
            await c.close()
            if time.monotonic() - started >= seconds:
                print(f"  no session in {seconds:g} s: {exc}")
                return None, seconds
            await asyncio.sleep(0.5)
