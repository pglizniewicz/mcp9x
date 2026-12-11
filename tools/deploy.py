#!/usr/bin/env python3
"""Replaces the daemon of a running guest through the daemon itself.

    uv run --project bridge python tools/deploy.py --guest 10.0.9.98 build/debug/MCP9X.EXE

The tool runs where the guest is reachable; for the test VMs that is
under `vmnet.sh exec` of 86box-vm-tools (docs/TESTING.md).

Steps:

1. The new program is written beside the installed one as `<name>.NEW`
   and read back.
2. With --ini, the file is written as MCP9X.INI with CR LF line ends.
3. A batch file on the guest stops the daemon (`/stop`), copies the new
   program over the installed one and starts it.
4. The tool waits until the old connection has ended, makes a session
   with the new daemon and compares the installed program with the
   local file.

The installed program is the one that `RunServices` starts, so the next
start of Windows runs the new build too.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import time
from pathlib import Path

from mcp9x_bridge import fsmsg, procmsg, proto
from mcp9x_bridge.client import GuestClient
from mcp9x_bridge.errors import BridgeError

CODEC = "cp1252"
CHUNK = 0x8000


async def write_file(client: GuestClient, path: str, data: bytes) -> None:
    offset = 0
    flags = proto.FS_WRITE_CREATE
    while True:
        part = data[offset : offset + CHUNK]
        payload = fsmsg.pack_fs_write(path, offset, flags, part, CODEC)
        written = fsmsg.parse_fs_write(await client.request(proto.FS_WRITE, payload))
        if written != len(part):
            raise SystemExit(f"{path}: {written} of {len(part)} bytes written at {offset}")
        offset += len(part)
        flags = 0
        if offset >= len(data):
            return


async def read_file(client: GuestClient, path: str) -> bytes:
    data = b""
    while True:
        payload = fsmsg.pack_fs_read(path, len(data), CHUNK, CODEC)
        size, part = fsmsg.parse_fs_read(await client.request(proto.FS_READ, payload))
        data += part
        if len(data) >= size or not part:
            return data


async def session_with_the_new_daemon(client: GuestClient, seconds: float) -> None:
    deadline = time.monotonic() + seconds
    while True:
        try:
            await client.connect(force=True)
            return
        except BridgeError as exc:
            if time.monotonic() >= deadline:
                raise SystemExit(f"no session with the new daemon in {seconds:g} s: {exc}") from exc
            await asyncio.sleep(0.5)


async def deploy(args: argparse.Namespace) -> None:
    program = Path(args.program).read_bytes()
    installed = f"{args.dir}\\{args.name}"
    staged = f"{args.dir}\\{Path(args.name).stem}.NEW"
    batch = f"{args.dir}\\SWAP.BAT"
    client = GuestClient(
        args.guest,
        args.port,
        args.secret.encode(),
        connect_timeout=3.0,
        backoff_initial=0.3,
        backoff_max=1.0,
    )
    try:
        await client.connect()
        await write_file(client, staged, program)
        if await read_file(client, staged) != program:
            raise SystemExit(f"{staged}: the file read back differs")
        if args.ini:
            text = Path(args.ini).read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
            await write_file(client, f"{args.dir}\\MCP9X.INI", text)
        script = (
            "@echo off\r\n"
            f"start /w {installed} /stop\r\n"
            f"copy /y {staged} {installed} > NUL\r\n"
            f"start {installed}\r\n"
        )
        await write_file(client, batch, script.encode("ascii"))
        started = time.monotonic()
        await client.request(
            proto.PROC_EXEC, procmsg.pack_proc_exec(proto.EXEC_HIDE, 0, 0, batch, "", CODEC)
        )
        while client.connected:
            if time.monotonic() - started > 30.0:
                raise SystemExit("the old daemon did not stop in 30 s")
            await asyncio.sleep(0.1)
        await session_with_the_new_daemon(client, 60.0)
        seconds = time.monotonic() - started
        if await read_file(client, installed) != program:
            raise SystemExit(f"{installed}: the installed program differs from {args.program}")
        health = await client.health()
        print(
            f"{args.guest}: {installed} replaced ({len(program)} bytes), "
            f"the daemon answers after {seconds:.1f} s, uptime {health['uptime_ms']} ms"
        )
    finally:
        await client.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("program", help="the new MCP9X.EXE on the host")
    parser.add_argument("--guest", required=True, metavar="HOST", help="address of the daemon")
    parser.add_argument("--port", type=int, default=proto.TCP_PORT)
    parser.add_argument("--secret", default="test-secret", help="shared secret of the daemon")
    parser.add_argument("--dir", default="C:\\MCP9X", help="directory of the daemon on the guest")
    parser.add_argument(
        "--name", default="MCP9XD.EXE", help="file name of the installed program (test daemon)"
    )
    parser.add_argument("--ini", metavar="FILE", help="also write FILE as MCP9X.INI")
    # The client reports the refused connections between the two daemons.
    logging.getLogger("mcp9x_bridge").setLevel(logging.ERROR)
    asyncio.run(deploy(parser.parse_args()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
