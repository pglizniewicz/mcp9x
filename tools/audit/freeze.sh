#!/bin/sh
# Makes the frozen copy that the sessions of the audit measurement run
# from. The copy is the tree of HEAD (git archive, no .git), with the
# scripts of the bench in its tools/audit. This script also makes files
# in the directory "audit" of the copy: the configuration of the bridge
# for each guest, the given files (given.py) and the lists of the saved
# states of the guests.
# The configuration names the directory of the file transfers as
# "transfer", a path relative to the configuration file that agent.sh
# copies into the directory of a session.
# The Python environment of the bridge is built once in the copy. Nothing
# of a session comes from the working tree of the repository.
#
#   freeze.sh [--allow-dirty]
#
# The working tree must be clean. With --allow-dirty (trials of the
# bench) the copy is still the tree of HEAD, and FROZEN.json says that
# the working tree was not clean; runcheck.py refuses such a copy for a
# record. FROZEN.json in the copy names the commit, the manifest
# (manifest.sh), the model, the directory of the results, what a session
# uses outside the copy (host.sh) and the saved states of the guests
# (guests.sh). Prints the path of the copy as its last line.
#
# Environment:
#   AUDIT_SNAP_DIR  the directory that the copy is made in, as
#                   mcp9x-audit-COMMIT (default /var/tmp; a disk, not a
#                   file system in memory)
#   AUDIT_RESULTS   the directory that the sessions write to (default
#                   records/audit of the repository, which git ignores)
#   AUDIT_CLIENT    the program file of the client (default the file of
#                   the version below in ~/.local/share/claude/versions)
#   BOX86_HOME      the directory of 86box-vm-tools (default ~/sw/86box)
here=$(cd "$(dirname "$0")" && pwd)
repo=$(git -C "$here" rev-parse --show-toplevel) || exit 2
client_version=2.1.357
client=${AUDIT_CLIENT:-$HOME/.local/share/claude/versions/$client_version}
model=claude-sonnet-5-6
results=${AUDIT_RESULTS:-$repo/records/audit}
cd "$repo" || exit 2
status=$(git status --porcelain)
dirty=false
if [ -n "$status" ]; then
    if [ "${1:-}" != --allow-dirty ]; then
        echo "freeze.sh: the working tree is not clean:" >&2
        echo "$status" >&2
        exit 1
    fi
    dirty=true
fi
commit=$(git rev-parse HEAD) || exit 2
snap=${AUDIT_SNAP_DIR:-/var/tmp}/mcp9x-audit-$(git rev-parse --short HEAD)
[ "$dirty" = true ] && snap=$snap-trial
if [ -e "$snap" ]; then
    echo "freeze.sh: $snap exists" >&2
    exit 1
fi
[ -x "$client" ] || { echo "freeze.sh: no client $client" >&2; exit 1; }
mkdir "$snap" && git archive "$commit" | tar -x -C "$snap" || exit 2
# From here on the scripts of the copy are used, not those of the
# working tree.
bench=$snap/tools/audit
mkdir "$snap/audit" || exit 2
python3 -I -B "$bench/given.py" "$snap/audit/given" > /dev/null || exit 2
for guest in win95:10.0.9.95 win98:10.0.9.98; do
    cat > "$snap/audit/bridge-${guest%%:*}.toml" <<TOML
[guest]
host = "${guest##*:}"
secret = "install-check"

[write]
general = true
port = true
physmem = false
sector = false
procmem = false

[bridge]
audit_log = "audit.jsonl"
host_dir = "transfer"
TOML
done
uv sync --quiet --frozen --no-dev --compile-bytecode --project "$snap/bridge" || exit 2
# The files of the saved states with their hashes, for the record; the
# check itself (guests.sh) reads the saved states again every time.
for guest in win95 win98; do
    "$bench/guests.sh" --files "$guest" > "$snap/audit/state-$guest.sha256" || exit 2
done
"$bench/manifest.sh" "$snap" > "$snap/MANIFEST.sha256" || exit 2
{
    echo "commit $commit"
    echo "dirty $dirty"
    echo "created $(date '+%FT%T%:z')"
    echo "manifest_sha256 $(sha256sum "$snap/MANIFEST.sha256" | cut -d' ' -f1)"
    echo "results $results"
    echo "client $client"
    echo "client_version $client_version"
    echo "model $model"
    echo "tool_search false"
    "$bench/host.sh" "$snap" "$client"
    "$bench/guests.sh"
} | python3 -I -c '
import json, sys
pairs = dict(line.rstrip("\n").split(" ", 1) for line in sys.stdin)
pairs["dirty"] = pairs["dirty"] == "true"
json.dump(pairs, open(sys.argv[1], "w"), indent=1)
' "$snap/FROZEN.json" || exit 2
# The write permission is taken away as a guard against a slip; a process
# in the network namespace of the bench can write all the same, so
# verify.sh, before and after every session, is what shows a change.
chmod -R a-w "$snap"
"$bench/verify.sh" || exit 1
echo "$snap"
