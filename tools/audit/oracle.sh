#!/bin/sh
# Reference readings of one guest in the saved state audit0 (oracle.py).
#
#   oracle.sh win95|win98
#
# Steps as in task.sh: restore the saved state, start the VM, wait for
# the desktop and the daemon, read, take a picture of the screen, stop
# the VM. This script is in SNAP/tools/audit of a frozen copy of the
# audit, and the programs come from that copy.
# Output: RESULTS/oracle/GUEST.json, GUEST.log, GUEST.png and
# GUEST.restore.txt, where RESULTS is the directory that FROZEN.json
# names, or AUDIT_RESULTS.
here=$(cd "$(dirname "$0")" && pwd)
snap=$(cd "$here/../.." && pwd)
results=${AUDIT_RESULTS:-$(python3 -I -c 'import json, sys; print(json.load(open(sys.argv[1]))["results"])' \
    "$snap/FROZEN.json")} || exit 2
tools=${BOX86_HOME:-$HOME/sw/86box}/tools
guest=$1
case $guest in
    win95) vm=win95en-rtm-thor-mcp9x addr=10.0.9.95 ;;
    win98) vm=win98se-p55t2p4-mcp9x addr=10.0.9.98 ;;
    *) echo "oracle.sh: guest is win95 or win98" >&2; exit 2 ;;
esac
out=$results/oracle
mkdir -p "$out" || exit 2
log=$out/$guest.log
cd "$snap" || exit 2
if pgrep -f "Virtual Machines/$vm " > /dev/null; then
    echo "oracle.sh: $vm runs; not touched" >&2
    exit 2
fi
echo "== $(date '+%F %T') reference readings of $guest ($vm), state audit0, copy $snap" > "$log"
"$here/verify.sh" "$guest" >> "$log" 2>&1 || { echo "verify failed, see $log"; exit 1; }
"$tools/vmbackup.sh" restore "$vm" audit0 > "$out/$guest.restore.txt" 2>&1 || { echo "restore failed"; exit 1; }
{
    "$tools/start-auto.sh" "$vm" &&
        python3 -I tools/vmctl.py "$vm" wait desktop 300 &&
        sleep 25 &&
        "$tools/vmnet.sh" exec python3 -I "$here/waitport.py" "$addr" 120
} >> "$log" 2>&1 || { echo "start failed, see $log"; "$tools/stop-auto.sh" "$vm" >> "$log" 2>&1; exit 1; }
{
    echo "== $(date '+%F %T') read"
    timeout 600 "$tools/vmnet.sh" exec uv run --quiet --frozen --no-sync \
        --project "$snap/bridge" python -B "$here/oracle.py" "$addr" "$out/$guest.json"
    echo "oracle exit=$?"
    python3 -I tools/vmctl.py "$vm" shot "$out/$guest.png"
    python3 -I tools/vmctl.py "$vm" screen
    "$tools/stop-auto.sh" "$vm"
    echo "== $(date '+%F %T') stopped"
} >> "$log" 2>&1
"$here/verify.sh" "$guest" >> "$log" 2>&1 || { echo "verify after the readings failed, see $log"; exit 1; }
tail -n 12 "$log"
