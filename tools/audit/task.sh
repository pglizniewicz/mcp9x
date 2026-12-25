#!/bin/sh
# One task of the audit measurement on one guest, from the saved state
# and from a frozen copy of the audit (freeze.sh): this script is in
# SNAP/tools/audit, and every program of the task comes from SNAP. The
# scripts that start, stop and restore the VM are those of
# $BOX86_HOME/tools (default ~/sw/86box/tools).
#
#   task.sh RUN win95|win98 N
#
# Steps: check the frozen copy, the client and the saved state of the
# guest (verify.sh; once more after the session), stop the VM when it
# runs (the power is cut: its state is thrown away), restore the saved
# state STATE (default audit0), start the VM, wait for the desktop and
# the daemon, make the starting state of the task (pre.py), run the
# agent (agent.sh), read the state of the guest (post.py) and the
# screen, stop the VM, digest the session (digest.py).
#
# The output goes to RESULTS/RUN/GUEST/tNN/, where RESULTS is the
# directory that FROZEN.json names, or AUDIT_RESULTS. One line per
# task is appended to RESULTS/RUN/status.txt:
#   GUEST tNN VERDICT seconds=S digest: ...
# VERDICT is ok or capped (digest.py), or infra-STEP when a step of the
# bench failed; an infra verdict makes the session void.
# Exit status: 0 for ok and capped, 1 for infra.
# NO_AGENT=1 leaves the session out (a check of pre.py and post.py); the
# verdict is then infra.
here=$(cd "$(dirname "$0")" && pwd)
snap=$(cd "$here/../.." && pwd)
results=${AUDIT_RESULTS:-$(python3 -I -c 'import json, sys; print(json.load(open(sys.argv[1]))["results"])' \
    "$snap/FROZEN.json")} || exit 2
cd "$snap" || exit 2
run=$1 guest=$2 n=$3
tools=${BOX86_HOME:-$HOME/sw/86box}/tools
case $guest in
    win95) vm=win95en-rtm-thor-mcp9x addr=10.0.9.95 ;;
    win98) vm=win98se-p55t2p4-mcp9x addr=10.0.9.98 ;;
    *) echo "task.sh: guest is win95 or win98" >&2; exit 2 ;;
esac
state=${STATE:-audit0}
out=$results/$run/$guest/$(printf 't%02d' "$n")
mkdir -p "$out" || exit 2
log=$out/bench.txt
began=$(date +%s)

finish() { # VERDICT TEXT
    echo "$guest $(printf 't%02d' "$n") $1 seconds=$(($(date +%s) - began)) $2" \
        >> "$results/$run/status.txt"
    case $1 in ok | capped) exit 0 ;; *) exit 1 ;; esac
}
running() { pgrep -f "Virtual Machines/$vm " > /dev/null; }
# -B: a process in the network namespace of the bench has the
# capabilities of its user namespace, so the missing write permission of
# the copy does not stop it, and Python would write bytecode files there.
in_ns() {
    "$tools/vmnet.sh" exec uv run --quiet --frozen --no-sync --project "$snap/bridge" \
        python -B "$@"
}

echo "== $(date '+%F %T') task $n on $guest ($vm), state $state, copy $snap" > "$log"
"$here/verify.sh" "$guest" > "$out/frozen.txt" 2>&1 || finish infra-frozen "see $out/frozen.txt"

{
    if running; then "$tools/stop-auto.sh" "$vm"; fi
    "$tools/vmbackup.sh" restore "$vm" "$state" > "$out/restore.txt" 2>&1
} >> "$log" 2>&1 || finish infra-restore "see $out/restore.txt"

{
    "$tools/start-auto.sh" "$vm" &&
        python3 -I tools/vmctl.py "$vm" wait desktop 300 &&
        sleep 25 &&
        "$tools/vmnet.sh" exec python3 -I "$here/waitport.py" "$addr" 120
} >> "$log" 2>&1 || finish infra-start "see $log"

{
    echo "== $(date '+%F %T') pre"
    in_ns "$here/pre.py" "$addr" "$n"
} >> "$log" 2>&1 || finish infra-pre "see $log"

# Windows 95 suspends after 7 to 10 minutes without a key or the mouse,
# and no tool call of the agent counts as one: a Shift key every 4 minutes.
keeper=
if [ "$guest" = win95 ]; then
    (while sleep 240; do
        python3 -I tools/vmctl.py "$vm" keys shift > /dev/null 2>&1
        echo "$(date '+%T') key" >> "$out/keys.txt"
    done) &
    keeper=$!
fi
echo "== $(date '+%F %T') agent" >> "$log"
if [ -n "${NO_AGENT:-}" ]; then
    sleep "${NO_AGENT_SECS:-20}"
    echo "== $(date '+%F %T') no agent" >> "$log"
else
    STATE=$state "$here/agent.sh" "$out" "$guest" "$n"
    # Kept in a variable: after the $(date) of the next line, $? is the
    # status of date.
    agent=$?
    echo "== $(date '+%F %T') agent exit=$agent" >> "$log"
fi
# The bridge of the session ends with the client. One that is left would
# keep the one session that the daemon gives, and post.py would wait.
left=$(pgrep -f "mcp9x-bridge --config $out/bridge.toml")
if [ -n "$left" ]; then
    echo "a bridge of the session is left: $left; ended with SIGKILL" >> "$log"
    echo "$left" > "$out/bridge-left.txt"
    # shellcheck disable=SC2086
    kill -9 $left
fi
if [ -n "$keeper" ]; then
    kill "$keeper" 2> /dev/null
    wait "$keeper" 2> /dev/null
fi

{
    echo "== $(date '+%F %T') post"
    python3 -I tools/vmctl.py "$vm" shot "$out/screen.png"
    python3 -I tools/vmctl.py "$vm" screen
    timeout 300 "$tools/vmnet.sh" exec uv run --quiet --frozen --no-sync \
        --project "$snap/bridge" python -B "$here/post.py" "$addr" "$out/state.json"
    echo "post exit=$?"
    "$tools/stop-auto.sh" "$vm"
    echo "== $(date '+%F %T') stopped"
} >> "$log" 2>&1

# digest.py reads the two checks: a session with a failed check is infra.
"$here/verify.sh" "$guest" > "$out/frozen-after.txt" 2>&1
line=$(python3 -I "$here/digest.py" "$out")
verdict=${line%% *}
finish "$verdict" "digest: ${line#* }"
