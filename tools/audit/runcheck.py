"""Checks a run of the audit measurement as a whole.

    runcheck.py RUN [--trial]

Run from a frozen copy of the audit (this file is in SNAP/tools/audit);
RUN is a directory below the directory of the results that FROZEN.json
names, or below AUDIT_RESULTS. The run is valid as a record when every
session of it has the commit and the manifest of this copy, the copy was
made from a clean working tree, the client version and the model that each
session reported are those of FROZEN.json, every session had
ENABLE_TOOL_SEARCH=false, no built-in tool, the limits 80 turns and 1800 s
and the bridge configuration of the copy, each guest has its tasks (28 on
Windows 95, 30 on Windows 98 SE) with the verdict ok or capped, and
verify.sh finds the copy, the client and the saved states of the guests
unchanged. With --trial the list of tasks, the clean working tree and the
limits are not checked.

Prints one line for each difference and "run valid" or "run void".
"""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SNAP = HERE.parents[1]
TASKS = {
    "win95": [n for n in range(1, 31) if n not in (27, 28)],
    "win98": list(range(1, 31)),
}


def main() -> int:
    run = sys.argv[1]
    trial = "--trial" in sys.argv
    frozen = json.loads((SNAP / "FROZEN.json").read_text())
    results = Path(os.environ.get("AUDIT_RESULTS") or frozen["results"])
    bad: list[str] = []
    if frozen["dirty"] and not trial:
        bad.append("the copy was made from a working tree that was not clean")
    sessions = 0
    for guest, tasks in TASKS.items():
        base = results / run / guest
        found = sorted(p for p in base.glob("t[0-9][0-9]") if p.is_dir()) if base.exists() else []
        if not trial:
            have = [int(p.name[1:]) for p in found]
            if have != tasks:
                bad.append(f"{guest}: tasks {have}, not {tasks}")
        toml = hashlib.sha256((SNAP / "audit" / f"bridge-{guest}.toml").read_bytes()).hexdigest()
        for out in found:
            sessions += 1
            name = f"{guest} {out.name}"
            try:
                meta = json.loads((out / "meta.json").read_text())
                digest = json.loads((out / "digest.json").read_text())
            except (OSError, ValueError) as exc:
                bad.append(f"{name}: {exc}")
                continue
            wanted = {
                "commit": frozen["commit"],
                "manifest_sha256": frozen["manifest_sha256"],
                "client_version": frozen["client_version"],
                "client_sha256": frozen["client_sha256"],
                "model": frozen["model"],
                "ENABLE_TOOL_SEARCH": frozen["tool_search"],
                "builtin_tools": "",
                "restricted": True,
                "instruction_files_and_memory_off": True,
                "bridge_toml_sha256": toml,
                "state": "audit0",
            }
            if not trial:
                wanted.update(max_turns=80, max_secs=1800, task_text_is_a_trial_prompt=False)
            for key, value in wanted.items():
                if meta.get(key) != value:
                    bad.append(f"{name}: {key} is {meta.get(key)!r}, not {value!r}")
            reported = {
                "claude_code_version": frozen["client_version"],
                "model": frozen["model"],
            }
            for key, value in reported.items():
                if digest.get(key) != value:
                    bad.append(f"{name}: the session reported {key} {digest.get(key)!r}, not {value!r}")
            if digest.get("verdict") not in ("ok", "capped"):
                bad.append(f"{name}: verdict {digest.get('verdict')}: {digest.get('problems')}")
    check = subprocess.run([str(HERE / "verify.sh")], capture_output=True, text=True, check=False)
    print(check.stdout.strip())
    if check.returncode != 0:
        bad.append("verify.sh found a difference (above)")
    for line in bad:
        print(line)
    print(
        f"{sessions} sessions; commit {frozen['commit']}; manifest {frozen['manifest_sha256']}; "
        f"client {frozen['client_version']}; model {frozen['model']}"
    )
    print("run void" if bad else "run valid")
    return 1 if bad else 0


sys.exit(main())
