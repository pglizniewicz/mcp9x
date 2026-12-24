#!/bin/sh
# Checks that a frozen copy of the audit (freeze.sh) and what a session
# uses outside it (host.sh: the client, uv, Python, the emulator, the VM
# scripts; guests.sh: the saved states of the guests) are what
# FROZEN.json names. This script is in SNAP/tools/audit.
#
#   verify.sh [win95|win98]...     (default: both guests)
#
# Prints one line for each difference, and a line that starts with
# "verified:" when there is none. Exit status 0 when there is none.
here=$(cd "$(dirname "$0")" && pwd)
snap=$(cd "$here/../.." && pwd)
want() {
    python3 -I -c 'import json, sys; print(json.load(open(sys.argv[1]))[sys.argv[2]])' \
        "$snap/FROZEN.json" "$1"
}
bad=0
check() { # NAME HAVE
    if [ "$2" != "$(want "$1")" ]; then
        echo "$1 is $2, not $(want "$1")"
        bad=1
    fi
}
[ -f "$snap/FROZEN.json" ] || { echo "$snap is not a frozen copy: no FROZEN.json"; exit 1; }
check manifest_sha256 "$("$here/manifest.sh" "$snap" | sha256sum | cut -d' ' -f1)"
list=$(mktemp /var/tmp/mcp9x-audit-verify.XXXXXX) || exit 2
{
    "$here/host.sh" "$snap" "$(want client)"
    "$here/guests.sh" "$@"
} > "$list" 2>&1
while read -r key value; do
    check "$key" "$value"
done < "$list"
rm -f "$list"
if [ "$bad" = 0 ]; then
    echo "verified: commit $(want commit), manifest $(want manifest_sha256)"
fi
exit "$bad"
