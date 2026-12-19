#!/bin/sh
# Wine run of the COM fixtures: registers MODALSRV.EXE and TESTSRV.DLL,
# runs MODALCLI.EXE against both servers, then the /active pair, and
# removes the registration.
#
# Wine is not the OLE of Windows 9x. Two steps of MODALCLI are left out:
# ShowModal (/nomodal: nobody closes the box) and the deferred Raise on
# the local server (/nodeferred: Wine 11.23 hands the client the address
# that the fill-in function has in the server process). Three arrays of
# the local server are only written (/typedlocal: between two processes
# Wine 11.23 hands over an array of VT_ERROR with every element 0, and
# does not take an array of objects back). Wine also does
# not consult the message filter of the server, so the Reject line shows
# a call that was not rejected; MODALCLI counts that line as no failure.
# The test VMs run every step (docs/TESTING.md).
#
# Uses its own prefix in .cache/wine-fixtures, so ~/.wine is not touched.
# Wine opens no window here, but needs a display: without one, run it
# under tools/headless.sh.
#
# Usage: tools/wine-fixtures.sh
set -u

ROOT=$(cd "$(dirname "$0")/.." && pwd)
FIX="$ROOT/build/fixtures"
RUN="$ROOT/build/wine-fixtures"
export WINEPREFIX="$ROOT/.cache/wine-fixtures"
export WINEDEBUG=-all

fail() {
    echo "wine-fixtures: FAILED, $1"
    exit 1
}

echo "wine-fixtures: preparing $RUN"
rm -rf "$RUN"
mkdir -p "$RUN"
cp "$FIX/MODALSRV.EXE" "$FIX/MODALCLI.EXE" "$FIX/TESTSRV.DLL" "$RUN/" || exit 1
cd "$RUN" || exit 1

# See tools/wine-smoke.sh: a Wine server of an earlier run is left to end.
wineserver -w

wine MODALSRV.EXE /regserver || fail "MODALSRV.EXE /regserver"
[ -s MODALSRV.TLB ] || fail "/regserver wrote no MODALSRV.TLB"

timeout 120 wine MODALCLI.EXE local.txt /nomodal /nodeferred /typedlocal
rc=$?
cat local.txt
[ "$rc" -eq 0 ] || fail "MODALCLI.EXE /nomodal /nodeferred /typedlocal ended with exit code $rc"

wine MODALSRV.EXE /active &
server=$!
sleep 3
timeout 60 wine MODALCLI.EXE active.txt /active
rc=$?
cat active.txt
[ "$rc" -eq 0 ] || fail "MODALCLI.EXE /active ended with exit code $rc"
# Quit of the client ends the server that /active started.
wait "$server" || fail "MODALSRV.EXE /active ended with an exit code that is not 0"

wine MODALSRV.EXE /unregserver || fail "MODALSRV.EXE /unregserver"
[ ! -e MODALSRV.TLB ] || fail "/unregserver left MODALSRV.TLB"

echo "wine-fixtures: OK"
