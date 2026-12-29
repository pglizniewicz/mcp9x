"""Puts a bench guest into the configuration of the audit measurement
(docs/AUDIT.md, "The conditions of a run").

    vmnet.sh exec uv run --quiet --project bridge python tools/audit/prep.py ADDR [SHA256]

Through the test daemon of the guest (secret test-secret):
  * MODALSRV.EXE /regserver in C:\\MCP9X (task 29 needs the class);
  * four files of build/dist (MCP9X.EXE, MCP9X.INI, README.TXT and
    LICENSE.TXT; not the driver) to C:\\Program Files\\MCP9X, with Secret,
    Bridge, Log=1 and, in [write], Port=1 set in MCP9X.INI;
  * MCP9X.EXE /install /quiet there, which stops the test daemon and
    writes the RunServices value of the package daemon.
Then the hello of the package daemon is printed. Run from the repository
root (build/dist is read there). SHA256 is the SHA-256 that
build/dist/MCP9X.EXE must have; the default is that of the release build
of the Milestone A record. Exit status 0 when the package daemon
answers, its file is that build and its hello has the write classes
General and Port and no other.
"""
import asyncio
import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from guestlib import (
    CODEC,
    BridgeError,
    execw,
    fsmsg,
    mkdir,
    procs,
    proto,
    read_file,
    runservices,
    wait_session,
    write_file,
)

HOME = "C:\\Program Files\\MCP9X"
KIT = "C:\\MCP9X"
SECRET = b"install-check"
DIST = Path("build/dist")
FILES = ("MCP9X.EXE", "MCP9X.INI", "README.TXT", "LICENSE.TXT")
RELEASE = "b1747327dfccc45eec2159f659a4cdabe5cf3b1e5f5ce08ad04fb62c79d3da9b"


def package() -> dict[str, bytes]:
    files = {name: (DIST / name).read_bytes() for name in FILES}
    ini = files["MCP9X.INI"]
    for old, new in (
        (b"Secret=\r\n", b"Secret=" + SECRET + b"\r\n"),
        (b"Bridge=\r\n", b"Bridge=10.0.9.1\r\n"),
        (b";Log=0\r\n", b"Log=1\r\n"),
        (b";Port=0\r\n", b"Port=1\r\n"),
    ):
        if ini.count(old) != 1:
            raise SystemExit(f"build/dist/MCP9X.INI has {ini.count(old)} lines {old!r}, not 1")
        ini = ini.replace(old, new)
    files["MCP9X.INI"] = ini
    return files


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


async def main() -> int:
    addr = sys.argv[1]
    release = sys.argv[2] if len(sys.argv) > 2 else RELEASE
    files = package()
    if sha(files["MCP9X.EXE"]) != release:
        print(f"build/dist/MCP9X.EXE does not have the SHA-256 {release}; nothing was written")
        return 1
    c, _ = await wait_session(addr, b"test-secret", 60)
    if c is None:
        return 1
    print("test daemon:", c.session.os_name, c.session.cap_names, c.session.write_class_names)
    print("MODALSRV /regserver:", await execw(c, f"{KIT}\\MODALSRV.EXE /regserver", wait_ms=30000, directory=KIT))
    await mkdir(c, HOME)
    for name in FILES:
        await write_file(c, f"{HOME}\\{name}", files[name])
    a = await c.request(proto.FS_LIST, fsmsg.pack_fs_list(HOME, "*", 100, CODEC))
    print("files:", [(e["name"], e["size"]) for e in fsmsg.parse_fs_list(a, CODEC)["entries"]])
    try:
        print("install:", await execw(c, f'"{HOME}\\MCP9X.EXE" /install /quiet', wait_ms=60000))
    except BridgeError as exc:
        print(f"the answer of PROC_EXEC did not come ({type(exc).__name__}): the test daemon was stopped")
    await c.close()
    c, took = await wait_session(addr, SECRET, 60)
    if c is None:
        return 1
    hello = c.session
    print(f"the package daemon answers after {took:.1f} s: {hello.os_name}, daemon "
          f"{hello.daemon_version_text}, caps {hello.cap_names}, write classes {hello.write_class_names}")
    print("RunServices:", (await runservices(c)).get("MCP9X"))
    print("processes:", await procs(c))
    data = await read_file(c, HOME + "\\MCP9X.EXE")
    same = sha(data) == release
    print(f"{HOME}\\MCP9X.EXE: {len(data)} bytes, sha256 {sha(data)}, the expected build: {same}")
    print("INI:", (await read_file(c, HOME + "\\MCP9X.INI")).decode("ascii", "replace").count("\r\n"), "lines")
    classes = sorted(hello.write_class_names) == ["W_GENERAL", "W_PORT"]
    await c.close()
    return 0 if same and classes else 1


sys.exit(asyncio.run(main()))
