#!/bin/sh
# Runs tasks of the audit measurement on one guest, one after the other,
# from a frozen copy of the audit (this script is in SNAP/tools/audit).
# The results go to the directory that FROZEN.json names, or to
# AUDIT_RESULTS.
#
#   queue.sh RUN win95|win98 N...
#
# A task whose verdict is infra (task.sh) is tried once more; when the
# second try is infra too, the queue stops, and the line
# "GUEST queue stopped at tNN" is appended to status.txt. A task that has
# a digest with the verdict ok or capped in RUN is not run again.
#
# Every try starts with an empty directory: the directory of an earlier
# try of the task (after an infra verdict, or left by a queue that was
# stopped) is first moved to tNN.voidK.
here=$(cd "$(dirname "$0")" && pwd)
snap=$(cd "$here/../.." && pwd)
results=${AUDIT_RESULTS:-$(python3 -I -c 'import json, sys; print(json.load(open(sys.argv[1]))["results"])' \
    "$snap/FROZEN.json")} || exit 2
run=$1 guest=$2
shift 2
status=$results/$run/status.txt
mkdir -p "$results/$run" || exit 2
try() { # runs task $n; an earlier try is moved away first
    if [ -e "$out" ]; then
        k=1
        while [ -e "$out.void$k" ]; do k=$((k + 1)); done
        mv "$out" "$out.void$k" || exit 2
    fi
    "$here/task.sh" "$run" "$guest" "$n"
}
for n in "$@"; do
    tag=$(printf 't%02d' "$n")
    out=$results/$run/$guest/$tag
    if grep -q '"verdict": "\(ok\|capped\)"' "$out/digest.json" 2> /dev/null; then
        echo "$guest $tag kept" >> "$status"
        continue
    fi
    if ! try && ! try; then
        echo "$guest queue stopped at $tag" >> "$status"
        exit 1
    fi
done
echo "$guest queue done" >> "$status"
