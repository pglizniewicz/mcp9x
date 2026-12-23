#!/usr/bin/env python3
"""Restarts Windows through the daemon and waits for the daemon of the next run.

    uv run --project bridge python tools/restart_check.py --guest ADDRESS --secret SECRET

The tool runs where the machine is reachable; for the test VMs that is
under `vmnet.sh exec` of 86box-vm-tools (docs/TESTING.md).

Steps:

1. The tool opens a session with the daemon and reads its `SYS_HEALTH`
   report.
2. It sends `SYS_RESET` with the mode restart. With --force Windows ends
   the programs without asking them, and unsaved data is lost. Without
   it a program with an unsaved document asks whether to save it, and
   Windows waits for the answer.
3. It waits up to --wait seconds for the `SYS_HEALTH` report of a daemon
   that a new run of Windows started. The wait and the test for the new
   run are those of the tool `sys_reset` of the bridge
   (`wait_for_restart` in `mcp9x_bridge.tools_sys`).

The exit status is 0 when such a daemon answered. It is 1 when step 1 or
step 2 failed or when no such daemon answered in the wait, and the last
line says which: no restart was requested, the request started no
restart (the daemon answered it with an error, or could not be reached
for it), the request got no valid response (the daemon may have started
the restart), or which daemon, if any, answered at the end of the wait.
A wrong argument ends the tool with 2. A daemon that was started by hand and not with
`/install` does not start with Windows, so no daemon answers after
Windows has restarted.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import struct
import sys

from mcp9x_bridge import proto
from mcp9x_bridge.client import GuestClient
from mcp9x_bridge.errors import BridgeError, GuestError, GuestUnavailable
from mcp9x_bridge.tools_sys import MODES, NEW_WORKER, WAIT_MAX_S, wait_for_restart

# The request of SYS_RESET: the mode and the force flag (docs/PROTOCOL.md).
RESET_REQUEST = struct.Struct("<IB")


async def restart(args: argparse.Namespace) -> int:
    client = GuestClient(
        args.guest,
        args.port,
        args.secret.encode(),
        connect_timeout=3.0,
        backoff_initial=0.3,
        backoff_max=1.0,
    )
    try:
        try:
            await client.connect()
            before = await client.health()
        except BridgeError as exc:
            print(f"{args.guest}: no restart was requested: {exc}")
            return 1
        try:
            await client.request(
                proto.SYS_RESET, RESET_REQUEST.pack(MODES["restart"], 1 if args.force else 0)
            )
        except (GuestError, GuestUnavailable) as exc:
            # The daemon answered with an error, or the request was not sent.
            # With E_BUSY an earlier SYS_RESET may still restart Windows.
            print(f"{args.guest}: this request started no restart: {exc}")
            return 1
        except BridgeError as exc:
            # No valid response came. The request may have reached the daemon,
            # so the tool does not say that it started no restart.
            print(
                f"{args.guest}: SYS_RESET got no valid response, so it is not known "
                f"whether Windows restarts: {exc}"
            )
            return 1
        forced = "forced" if args.force else "not forced"
        print(
            f"{args.guest}: SYS_RESET accepted ({forced}); before it the tick count was "
            f"{before['tick']} and the worker had run for {before['uptime_ms']} ms"
        )
        result = await wait_for_restart(client, before, args.wait)
        if result["restarted"]:
            print(
                f"{args.guest}: the daemon of a new run of Windows answers after "
                f"{result['seconds']} s; its worker has run for {result['uptime_ms']} ms"
            )
            return 0
        if not result["answers"]:
            print(f"{args.guest}: no daemon answered at the end of the {args.wait} s")
        elif result["daemon"] == NEW_WORKER:
            print(
                f"{args.guest}: Windows did not restart within {args.wait} s: its tick count "
                "went on, and the supervisor of the daemon started the worker again"
            )
        else:
            print(
                f"{args.guest}: Windows did not restart within {args.wait} s: the daemon of "
                "before the call still answers (a program may be asking a question)"
            )
        return 1
    finally:
        await client.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--guest", required=True, metavar="HOST", help="address of the daemon")
    parser.add_argument("--port", type=int, default=proto.TCP_PORT)
    parser.add_argument("--secret", default="test-secret", help="shared secret of the daemon")
    parser.add_argument(
        "--force", action="store_true", help="Windows ends the programs without asking them"
    )
    parser.add_argument(
        "--wait",
        type=int,
        default=180,
        metavar="SECONDS",
        help=f"longest wait for the daemon of the next run (default 180, at most {WAIT_MAX_S})",
    )
    args = parser.parse_args()
    if not 1 <= args.wait <= WAIT_MAX_S:
        parser.error(f"--wait is between 1 and {WAIT_MAX_S}")
    # The level ERROR hides the client's reports of refused connections
    # while Windows restarts.
    logging.getLogger("mcp9x_bridge").setLevel(logging.ERROR)
    return asyncio.run(restart(args))


if __name__ == "__main__":
    sys.exit(main())
