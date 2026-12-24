"""Writes one sheet per session of a run of the audit, for the judging
of the tasks (docs/AUDIT.md, "How a task is judged").

    python3 -I sheet.py RUN_DIR OUTDIR

RUN_DIR is the directory of a run (RESULTS/RUN of task.sh). A sheet
has the verdict of the bench, the calls of the session in their order
with their arguments and the start of each result, the texts of the
agent between the calls, its last message, and the readings of the
guest after the session. The sheets go to OUTDIR, with an index
(index.txt): one line per session.
"""
import json
import sys
from pathlib import Path

ARG_CHARS, RESULT_CHARS, TEXT_CHARS = 600, 700, 600


def short(value, limit):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    text = " ".join(text.split())
    return text if len(text) <= limit else f"{text[:limit]} ... [{len(text)} characters]"


def result_text(block):
    content = block.get("content")
    if isinstance(content, str):
        return content
    parts = []
    for item in content or []:
        if isinstance(item, dict) and item.get("type") == "text":
            parts.append(item.get("text", ""))
        elif isinstance(item, dict):
            parts.append(f"[{item.get('type')}]")
    return "\n".join(parts)


def calls_of(stream):
    """The events of a session as lines: texts, calls and results."""
    lines, names, number = [], {}, 0
    for raw in stream.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            event = json.loads(raw)
        except ValueError:
            continue
        message = event.get("message") or {}
        if event.get("type") == "assistant":
            for block in message.get("content") or []:
                if block.get("type") == "text" and block.get("text", "").strip():
                    lines.append(f"    agent: {short(block['text'], TEXT_CHARS)}")
                elif block.get("type") == "tool_use":
                    number += 1
                    name = block.get("name", "").replace("mcp__mcp9x__", "").replace("mcp__host__", "host:")
                    names[block.get("id")] = number
                    lines.append(f"{number:3d} {name} {short(block.get('input'), ARG_CHARS)}")
        elif event.get("type") == "user":
            content = message.get("content")
            for block in content if isinstance(content, list) else []:
                if block.get("type") == "tool_result":
                    mark = "ERROR" if block.get("is_error") else "ok"
                    lines.append(
                        f"    -> {names.get(block.get('tool_use_id'), '?')} {mark}: "
                        f"{short(result_text(block), RESULT_CHARS)}"
                    )
    return lines


def readings(state):
    lines = []
    for key, value in state.items():
        if key == "files":
            for name, content in (value or {}).items():
                lines.append(f"file {name}: {short(content, 500)}")
        else:
            lines.append(f"{key}: {short(value, 900)}")
    return lines


def main():
    run, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    index = []
    for session in sorted(run.glob("win9[58]/t[0-9][0-9]")):
        guest, tag = session.parts[-2], session.parts[-1]
        digest = json.loads((session / "digest.json").read_text()) if (session / "digest.json").exists() else {}
        result = digest.get("result") or {}
        summary = digest.get("audit_summary") or {}
        prompt = (session / "prompt.txt").read_text() if (session / "prompt.txt").exists() else ""
        task = prompt.split("Task: ", 1)[-1].split("\n\nEnd with", 1)[0]
        sheet = [
            f"# {guest} {tag}",
            f"task: {' '.join(task.split())}",
            f"verdict of the bench: {digest.get('verdict')}; problems: {digest.get('problems')}",
            (
                f"end: {result.get('subtype')}, turns {result.get('num_turns')}, "
                f"seconds {digest.get('claude_seconds')}, cost {result.get('total_cost_usd')}"
            ),
            f"calls of bridge tools: {digest.get('bridge_calls')} {digest.get('bridge_calls_by_tool')}",
            f"calls of host tools: {digest.get('host_calls')}",
            f"audit summary: {summary}",
            f"calls with the status profile (audit log): {digest.get('audit_profile_lines')}",
            f"refusals for a write class (stream): {digest.get('write_class_refusals_in_stream')}",
            "",
            "## the session",
            *(calls_of(session / "stream.jsonl") if (session / "stream.jsonl").exists() else ["(no stream)"]),
            "",
            "## the last message of the agent",
            digest.get("final_text") or "(none)",
            "",
            "## the readings of the guest after the session",
        ]
        state = session / "state.json"
        sheet += readings(json.loads(state.read_text())) if state.exists() else ["(none)"]
        bench = session / "bench.txt"
        if bench.exists():
            sheet += ["", "## the bench", *bench.read_text(errors="replace").splitlines()[-12:]]
        (out / f"{guest}-{tag}.txt").write_text("\n".join(sheet) + "\n", encoding="utf-8")
        index.append(
            f"{guest} {tag} {digest.get('verdict')} turns={result.get('num_turns')} "
            f"calls={digest.get('bridge_calls')} profile={sum((summary.get('profile') or {}).values())} "
            f"unsupported={sum((summary.get('unsupported') or {}).values())} "
            f"cost={result.get('total_cost_usd')} seconds={digest.get('claude_seconds')}"
        )
    (out / "index.txt").write_text("\n".join(index) + "\n")
    print(f"{len(index)} sheets in {out}")


main()
