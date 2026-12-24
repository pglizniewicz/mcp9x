"""Lists C:\\WINDOWS\\TEMP of a guest through its daemon. The list shows
whether the files of tempfiles.py are in a saved state.

    vmnet.sh exec uv run --quiet --project bridge python tools/audit/lstemp.py ADDR [SECRET]

Prints the session, then each entry as the daemon lists it, the
largest first, then the number of the entries.
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from guestlib import CODEC, fsmsg, proto, wait_session


async def main() -> int:
    addr = sys.argv[1]
    secret = (sys.argv[2] if len(sys.argv) > 2 else "install-check").encode()
    c, took = await wait_session(addr, secret, 90)
    if c is None:
        return 1
    print(f"session after {took:.1f} s: {c.session.os_name}, caps {c.session.cap_names}, "
          f"classes {c.session.write_class_names}")
    a = await c.request(proto.FS_LIST, fsmsg.pack_fs_list("C:\\WINDOWS\\TEMP", "*", 100, CODEC))
    entries = fsmsg.parse_fs_list(a, CODEC)["entries"]
    for e in sorted(entries, key=lambda e: -e["size"]):
        print(e)
    print(len(entries), "entries")
    await c.close()
    return 0


sys.exit(asyncio.run(main()))
