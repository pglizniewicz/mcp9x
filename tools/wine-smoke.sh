#!/bin/sh
# Wine smoke test of the daemon: starts build/debug/MCP9X.EXE under Wine
# and runs the live tests (tests/live) against it on the loopback address.
#
# Wine does not reproduce Windows 9x: there is no Win16Mutex, no shared
# arena, and no access to ports and sectors, so what depends on them is
# checked on the test VMs only (docs/TESTING.md). What this run checks is
# the protocol, the job queues, the supervisor and, through the Wine heap
# checks, the memory handling of the daemon.
#
# The daemon runs with the Wine heap checks (WINEDEBUG=warn+heap: tail
# bytes of used blocks, writes after free, double free). A line with
# ":heap:" in build/wine/heap.log fails the run.
#
# Uses its own prefix in .cache/wine, so ~/.wine is not touched.
#
# Usage: [PYTEST_VMEM_KB=N] tools/wine-smoke.sh [EXE] [pytest arguments...]
set -u

ROOT=$(cd "$(dirname "$0")/.." && pwd)
EXE=${1:-$ROOT/build/debug/MCP9X.EXE}
[ $# -gt 0 ] && shift
RUN="$ROOT/build/wine"
PORT=19800
export WINEPREFIX="$ROOT/.cache/wine"

echo "wine-smoke: preparing $RUN"
mkdir -p "$RUN"
cp "$EXE" "$RUN/MCP9X.EXE" || exit 1
rm -f "$RUN/MCP9X.LOG" "$RUN/heap.log"

# A Wine server of an earlier run stays for a few seconds after it, and
# programs started while it runs get the screen size of the display of
# that run. Waiting for it to end makes Wine read the display of this run.
wineserver -w

# Notepad keeps the size of its window from the last run. A size taken on
# a display larger than that of tools/headless.sh (1024x768) gives a
# window that the window manager maximizes at once, and the test of the
# window actions then fails.
WINEDEBUG=-all wine reg delete 'HKCU\Software\Microsoft\Notepad' /f >/dev/null 2>&1

printf '[mcp9x]\r\nSecret=test-secret\r\nPort=%s\r\nBridge=127.0.0.1\r\nLog=1\r\nHangSeconds=5\r\nMaxRestarts=1000\r\n' \
    "$PORT" > "$RUN/MCP9X.INI"

echo "wine-smoke: stopping a daemon left from an earlier run"
WINEDEBUG=-all wine "$RUN/MCP9X.EXE" /stop

echo "wine-smoke: starting the daemon on port $PORT"
WINEDEBUG=-all,err+heap,warn+heap wine "$RUN/MCP9X.EXE" > "$RUN/heap.log" 2>&1 &

echo "wine-smoke: waiting for the port"
tries=0
until python3 -I -c "import socket; socket.create_connection(('127.0.0.1', $PORT), 1)" 2>/dev/null; do
    tries=$((tries + 1))
    if [ "$tries" -ge 60 ]; then
        echo "wine-smoke: FAILED, the daemon does not listen"
        exit 1
    fi
    sleep 0.5
done

echo "wine-smoke: running the live tests"
# PYTEST_VMEM_KB, when set, is an address space limit in kB for pytest
# alone: a test that builds a value of any size then fails with
# MemoryError and does not use up the memory of the host. A limit on the
# whole script (`ulimit -v` before it) changes what is tested: with
# 8000000 kB the preloader of Wine could not reserve its address range,
# and a read of 0x400000 in the worker returned the header of an ELF file
# and not that of the EXE (docs/TESTING.md, "The COM tools on the guests").
if [ -n "${PYTEST_VMEM_KB:-}" ]; then
    prlimit --as="$((PYTEST_VMEM_KB * 1024))" \
        uv run --project "$ROOT/bridge" pytest "$ROOT/tests/live" \
        --guest 127.0.0.1 --guest-port "$PORT" "$@"
else
    uv run --project "$ROOT/bridge" pytest "$ROOT/tests/live" \
        --guest 127.0.0.1 --guest-port "$PORT" "$@"
fi
result=$?

echo "wine-smoke: stopping the daemon"
WINEDEBUG=-all wine "$RUN/MCP9X.EXE" /stop || result=1
wait

if grep -q ':heap:' "$RUN/heap.log"; then
    echo "wine-smoke: FAILED, Wine heap messages:"
    sed 's/^/    /' "$RUN/heap.log"
    result=1
else
    echo "wine-smoke: no Wine heap messages"
fi
if [ "$result" -eq 0 ]; then
    echo "wine-smoke: OK"
else
    echo "wine-smoke: FAILED (daemon log: $RUN/MCP9X.LOG)"
fi
exit "$result"
