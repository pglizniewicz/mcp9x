"""Makes the state that three tasks of docs/AUDIT.md start from.

    vmnet.sh exec uv run --quiet --project bridge python tools/audit/pre.py ADDR N [SECRET]

Task 10: HANG32.EXE with a window procedure that has stopped returning.
Task 29: MODALCLI.EXE waiting in ShowModal while MODALSRV.EXE shows its box.
Task 30: HANG16.EXE in its loop, with Win16Mutex.
Other tasks: nothing. Exit status 0 when the state is there.
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from guestlib import BridgeError, execw, proto, read_file, wait_session

KIT = "C:\\MCP9X"


async def main() -> int:
    addr, task = sys.argv[1], int(sys.argv[2])
    secret = (sys.argv[3] if len(sys.argv) > 3 else "install-check").encode()
    c, took = await wait_session(addr, secret, 60)
    if c is None:
        return 1
    health = await c.health()
    print(f"session after {took:.1f} s; uptime {health['uptime_ms']} ms, restarts {health['restarts']}")
    code = 0
    if task == 10:
        print("HANG32:", await execw(c, f"{KIT}\\HANG32.EXE 2", wait_ms=0, directory=KIT))
        await asyncio.sleep(6)
    elif task == 29:
        out = f"{KIT}\\AUDIT29.TXT"
        print("MODALCLI:", await execw(c, f"{KIT}\\MODALCLI.EXE {out}", wait_ms=0, directory=KIT))
        text = ""
        for _ in range(60):
            await asyncio.sleep(1)
            try:
                text = (await read_file(c, out)).decode("cp1252", "replace")
            except BridgeError:
                continue
            if "ShowModal: calling" in text:
                break
        print(text[-300:])
        code = 0 if "ShowModal: calling" in text and "ShowModal: returned" not in text else 1
    elif task == 30:
        print("HANG16:", await execw(c, f"{KIT}\\HANG16.EXE", wait_ms=0, directory=KIT))
        stalled = False
        for _ in range(60):
            await asyncio.sleep(1)
            health = await c.health()
            if health["flags"] & proto.HEALTH_UI_STALLED:
                stalled = True
                break
        print("health:", health)
        code = 0 if stalled else 1
    await c.close()
    return code


sys.exit(asyncio.run(main()))
