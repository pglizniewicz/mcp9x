#!/bin/sh
# Runs the task agent of the audit measurement for one task and one
# guest, from a frozen copy of the audit (freeze.sh): this script is in
# SNAP/tools/audit, and the bridge, the text of the tasks and the given
# files come from SNAP.
#
#   agent.sh OUT win95|win98 N
#
# OUT gets bridge.toml (a copy of SNAP/audit/bridge-GUEST.toml, which
# freeze.sh made), the directory "transfer" (the directory of the file
# transfers of the bridge, host_dir in bridge.toml, with a copy of each
# given file; what fs_download of the session writes stays there),
# mcp.json, prompt.txt, meta.json (the commit, the manifest and the
# settings of the session), stream.jsonl (the events of the session),
# claude.err, claude.exit, claude.time (the seconds that the client ran
# and MAX_SECS), cwd.txt (what the client left in its working directory)
# and audit.jsonl (the audit log of the bridge). The agent is `claude -p`
# with the tools of the bridge and of hosttools.py and no built-in tool;
# its working directory is a new empty directory. Environment:
#   MODEL      default the model of FROZEN.json
#   MAX_TURNS  default 80
#   MAX_SECS   default 1800 (the session is ended after that time)
#   CLIENT     the program of the client, default the file of FROZEN.json
#              (the name `claude` points to another version after
#              each update of the client)
#   PROMPT_FILE  a file whose text is given in place of the task (trials)
#   TOOL_SEARCH  the value of ENABLE_TOOL_SEARCH for the client, default
#              false: the client gives the model every tool with its
#              description. "unset" leaves the variable out (trials).
#   BUILTIN    the value of --tools, default "": no built-in tool (trials)
#   NO_ISOLATION  1 leaves out the two variables that switch off the
#              instruction files and the memory of the client (a control)
#   NO_RESTRICTED  1 leaves out --restricted (a control)
set -u
out=$1 guest=$2 n=$3
here=$(cd "$(dirname "$0")" && pwd)
snap=$(cd "$here/../.." && pwd)
case $guest in
    win95 | win98) ;;
    *) echo "agent.sh: guest is win95 or win98" >&2; exit 2 ;;
esac
frozen() {
    python3 -I -c 'import json, sys; print(json.load(open(sys.argv[1]))[sys.argv[2]])' \
        "$snap/FROZEN.json" "$1"
}
mkdir -p "$out" || exit 2
out=$(cd "$out" && pwd)
client=${CLIENT:-$(frozen client)}
model=${MODEL:-$(frozen model)}
if [ ! -x "$client" ]; then
    echo "agent.sh: no client $client" > "$out/claude.err"
    echo 127 > "$out/claude.exit"
    exit 127
fi
cp "$snap/audit/bridge-$guest.toml" "$out/bridge.toml" && chmod u+w "$out/bridge.toml" || exit 2
# fs_upload and fs_download of the session read and write files of the
# host in this directory only, and not in the frozen copy.
mkdir -p "$out/transfer" && cp "$snap/audit/given/"* "$out/transfer/" &&
    chmod u+w "$out/transfer/"* || exit 2
cat > "$out/mcp.json" <<JSON
{"mcpServers": {
  "mcp9x": {"command": "${BOX86_HOME:-$HOME/sw/86box}/tools/vmnet.sh",
            "args": ["exec", "uv", "run", "--quiet", "--frozen", "--no-sync",
                     "--project", "$snap/bridge",
                     "mcp9x-bridge", "--config", "$out/bridge.toml"],
            "env": {"PYTHONDONTWRITEBYTECODE": "1"}},
  "host": {"command": "uv",
           "args": ["run", "--quiet", "--frozen", "--no-sync",
                    "--project", "$snap/bridge", "python",
                    "$here/hosttools.py", "$snap/audit/given"],
           "env": {"PYTHONDONTWRITEBYTECODE": "1"}}
}}
JSON
# PROMPT_FILE replaces the text of the task in a trial of the bench.
if [ -n "${PROMPT_FILE:-}" ]; then
    cp "$PROMPT_FILE" "$out/prompt.txt" || exit 2
else
    python3 -I -B "$here/prompt.py" "$n" > "$out/prompt.txt" || exit 2
fi
rm -f "$out/audit.jsonl"
# PYTHONDONTWRITEBYTECODE: the bridge runs in the network namespace of
# the bench with the capabilities of its user namespace, so the missing
# write permission of the copy does not stop Python from writing
# bytecode files into it.
mds=CLAUDE_CODE_DISABLE_CLAUDE_MDS=1 memory=CLAUDE_CODE_DISABLE_AUTO_MEMORY=1
if [ -n "${NO_ISOLATION:-}" ]; then mds='' memory=''; fi
restricted=--restricted
if [ -n "${NO_RESTRICTED:-}" ]; then restricted=''; fi
case ${TOOL_SEARCH:-false} in
    unset) search= ;;
    *) search="ENABLE_TOOL_SEARCH=${TOOL_SEARCH:-false}" ;;
esac
python3 -I - "$snap/FROZEN.json" "$out" <<PY || exit 2
import datetime, hashlib, json, sys
frozen = json.load(open(sys.argv[1]))
out = sys.argv[2]
meta = {
    "commit": frozen["commit"],
    "manifest_sha256": frozen["manifest_sha256"],
    "dirty": frozen["dirty"],
    "snapshot": "$snap",
    "guest": "$guest",
    "task": int("$n"),
    "task_text_is_a_trial_prompt": bool("${PROMPT_FILE:-}"),
    "state": "${STATE:-audit0}",
    "client": "$client",
    "client_version": frozen["client_version"] if "$client" == frozen["client"] else None,
    "client_sha256": frozen["client_sha256"] if "$client" == frozen["client"] else None,
    "model": "$model",
    "ENABLE_TOOL_SEARCH": "${TOOL_SEARCH:-false}",
    "builtin_tools": "${BUILTIN:-}",
    "restricted": bool("$restricted"),
    "instruction_files_and_memory_off": bool("$mds"),
    "max_turns": int("${MAX_TURNS:-80}"),
    "max_secs": int("${MAX_SECS:-1800}"),
    "bridge_toml_sha256": hashlib.sha256(open(out + "/bridge.toml", "rb").read()).hexdigest(),
    "prompt_sha256": hashlib.sha256(open(out + "/prompt.txt", "rb").read()).hexdigest(),
    "started": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
}
json.dump(meta, open(out + "/meta.json", "w"), indent=1)
PY

cwd=$(mktemp -d /var/tmp/mcp9x-audit-cwd.XXXXXX) || exit 2
cd "$cwd" || exit 2
began=$(date +%s)
env -i HOME="$HOME" PATH="$PATH" USER="$USER" LOGNAME="$USER" LANG=C.UTF-8 \
    XDG_RUNTIME_DIR="$XDG_RUNTIME_DIR" TERM=dumb \
    ${mds:+"$mds"} ${memory:+"$memory"} \
    DISABLE_AUTOUPDATER=1 PYTHONDONTWRITEBYTECODE=1 ${search:+"$search"} \
    timeout --signal=TERM --kill-after=20 "${MAX_SECS:-1800}" \
    "$client" -p --model "$model" ${restricted:+"$restricted"} \
    --strict-mcp-config --mcp-config "$out/mcp.json" \
    --tools "${BUILTIN:-}" --allowedTools "mcp__mcp9x__*" "mcp__host__*" \
    --disable-slash-commands --permission-prompts none \
    --max-turns "${MAX_TURNS:-80}" --no-session-persistence \
    --output-format stream-json --verbose \
    < "$out/prompt.txt" > "$out/stream.jsonl" 2> "$out/claude.err"
code=$?
echo "$code" > "$out/claude.exit"
echo "$(($(date +%s) - began)) ${MAX_SECS:-1800}" > "$out/claude.time"
cd / || exit 2
ls -A "$cwd" > "$out/cwd.txt"
rm -rf "$cwd"
exit "$code"
