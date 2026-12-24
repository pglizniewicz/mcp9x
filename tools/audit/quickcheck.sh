#!/bin/sh
# The quick controls of a frozen copy before a run, with no VM and no
# session: the record of the copy, the check of the copy, the prompts of
# the 30 tasks against the list of tasks, the tools of the server
# "host" against the given files, and the texts about the profile that
# the bridge of the copy gives an agent.
#
#   quickcheck.sh SNAP OUTDIR
#
# The controls are those of the copy (SNAP/tools/audit), not those of
# the directory of this script.
#
# Exit status 0 when every control passed.
snap=$1 out=$2
bench=$snap/tools/audit
mkdir -p "$out" || exit 2
bad=0
run() { # NAME COMMAND...: output to OUTDIR/NAME.txt
    name=$1
    shift
    "$@" > "$out/$name.txt" 2>&1
    code=$?
    echo "exit=$code" >> "$out/$name.txt"
    echo "$name exit=$code"
    [ "$code" = 0 ] || bad=1
}
# shellcheck disable=SC2329  # called through run
in_env() {
    PYTHONDONTWRITEBYTECODE=1 uv run --quiet --frozen --no-sync --project "$snap/bridge" \
        python -B "$@"
}
python3 -I -c '
import json, sys
for key, value in json.load(open(sys.argv[1])).items():
    print(key, value)' "$snap/FROZEN.json" > "$out/frozen.txt"
{
    echo "manifest: $(grep -vc '(link)$' "$snap/MANIFEST.sha256") files," \
        "$(grep -c '(link)$' "$snap/MANIFEST.sha256") links"
    cat "$snap/audit/state-win95.sha256" "$snap/audit/state-win98.sha256"
} >> "$out/frozen.txt"
run verify-before "$bench/verify.sh"
run prompts python3 -I -B "$bench/promptcheck.py" "$bench/prompt.py" "$snap/docs/AUDIT.md"
run hosttools in_env "$bench/hostcheck.py" "$bench/hosttools.py" "$snap/audit/given"
run texts in_env "$bench/sentences.py"
run verify-after "$bench/verify.sh"
exit "$bad"
