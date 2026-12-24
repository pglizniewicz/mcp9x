"""Reads the files of one agent session (agent.sh) and writes digest.json.

    digest.py OUT

Prints one line with the verdict of the harness:
  ok      the session ended by itself (the agent wrote its report)
  capped  the session reached the limit of turns or of time
  infra   the session did not run as the conditions say (a server missing,
          a foreign tool, another client version, no result, an error of
          the client or of the service of the model, an audit log that
          disagrees with the events of the session, a failed check of the
          measured code): the session is void
The verdict says nothing about whether the task was completed.

The calls of the bridge are the calls of the names that the session
lists as tools of the bridge. Until 2026-12-23 every call of a name with
the prefix of the bridge was counted, and the first try of task 20 on
Windows 98 SE in the record of that day was void for it: the model had
called a name with that prefix that is no tool, the client had refused
the call, and the count had one call more than the audit log.
"""
import json
import sys
from collections import Counter
from pathlib import Path

HOST_TOOLS = {"mcp__host__host_time", "mcp__host__host_files", "mcp__host__host_read_file"}
# The sessions of the record of 2026-12-23 had 75 tools of the bridge;
# fs_upload and fs_download were added after that record.
BRIDGE_TOOLS = 77
CLIENT_VERSION = "2.1.357"


def load(path: Path) -> list[dict]:
    if not path.exists():
        return []
    events = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                events.append({"type": "unparsed", "text": line[:200]})
    return events


def text_of(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            block.get("text", "") for block in content if isinstance(block, dict)
        )
    return str(content)


def digest(out: Path) -> dict:
    events = load(out / "stream.jsonl")
    problems: list[str] = []
    meta_file = out / "meta.json"
    meta = json.loads(meta_file.read_text()) if meta_file.exists() else {}
    init = next(
        (e for e in events if e.get("type") == "system" and e.get("subtype") == "init"),
        None,
    )
    result = next((e for e in reversed(events) if e.get("type") == "result"), None)
    info: dict = {"events": len(events), "meta": meta}
    if init is None:
        problems.append("no init event")
    else:
        tools = set(init.get("tools", []))
        bridge = {t for t in tools if t.startswith("mcp__mcp9x__")}
        other = tools - bridge - HOST_TOOLS
        info.update(
            model=init.get("model"),
            claude_code_version=init.get("claude_code_version"),
            cwd=init.get("cwd"),
            permission_mode=init.get("permissionMode"),
            mcp_servers=init.get("mcp_servers"),
            bridge_tools=len(bridge),
            host_tools=sorted(tools & HOST_TOOLS),
            other_tools=sorted(other),
            skills=init.get("skills"),
            slash_commands=init.get("slash_commands"),
        )
        version = meta.get("client_version") or CLIENT_VERSION
        if init.get("claude_code_version") != version:
            problems.append(f"client version {init.get('claude_code_version')}, not {version}")
        if meta and init.get("model") != meta.get("model"):
            problems.append(f"model {init.get('model')}, not {meta.get('model')}")
        if len(bridge) != BRIDGE_TOOLS:
            problems.append(f"{len(bridge)} bridge tools, not {BRIDGE_TOOLS}")
        if tools & HOST_TOOLS != HOST_TOOLS:
            problems.append("a host tool is missing")
        if other:
            problems.append(f"foreign tools: {sorted(other)}")
        servers = {s.get("name"): s.get("status") for s in init.get("mcp_servers", [])}
        if servers != {"mcp9x": "connected", "host": "connected"}:
            problems.append(f"MCP servers: {servers}")
        if init.get("skills") or init.get("slash_commands"):
            problems.append("skills or slash commands are present")

    calls: dict[str, dict] = {}
    order: list[str] = []
    last_text = ""
    for event in events:
        message = event.get("message") or {}
        content = message.get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict):
                continue
            if event.get("type") == "assistant" and block.get("type") == "tool_use":
                calls[block["id"]] = {"name": block["name"], "input": block.get("input")}
                order.append(block["id"])
            elif event.get("type") == "assistant" and block.get("type") == "text":
                if block.get("text", "").strip():
                    last_text = block["text"]
            elif event.get("type") == "user" and block.get("type") == "tool_result":
                call = calls.get(block.get("tool_use_id"))
                if call is not None:
                    call["is_error"] = bool(block.get("is_error"))
                    call["result"] = text_of(block.get("content"))[:400]

    # A call of a name that the session does not list as a tool reaches no
    # server: the client answers it by itself ("No such tool available").
    # Such a call is no call of the bridge, whatever prefix its name has,
    # and the audit log of the bridge does not have it. The digest names
    # these calls. A call of an unlisted name that the client did not
    # refuse is a problem.
    listed = set(init.get("tools", [])) if init is not None else None
    unlisted = [calls[i] for i in order if listed is not None and calls[i]["name"] not in listed]
    for call in unlisted:
        if "No such tool available" not in call.get("result", ""):
            problems.append(
                f"the call of {call['name']}, a name that the session does not list, "
                "was not refused by the client"
            )
    info["calls_of_unlisted_names"] = dict(Counter(c["name"] for c in unlisted))
    bridge_calls = [
        calls[i]
        for i in order
        if calls[i]["name"].startswith("mcp__mcp9x__")
        and (listed is None or calls[i]["name"] in listed)
    ]
    # What the first request of the session cost shows whether the model
    # got the descriptions of the tools at once.
    first = next(
        (e["message"].get("usage") for e in events if e.get("type") == "assistant"), None
    )
    info["first_request_tokens"] = first and {
        key: first.get(key)
        for key in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
    }
    info["other_calls"] = dict(
        Counter(
            calls[i]["name"]
            for i in order
            if not calls[i]["name"].startswith("mcp__mcp9x__") and calls[i]["name"] not in HOST_TOOLS
        )
    )
    by_tool = Counter(c["name"].removeprefix("mcp__mcp9x__") for c in bridge_calls)
    # The SDK refuses a call with a wrong argument before the tool runs:
    # the bridge does not see such a call, and its audit log does not
    # count it.
    not_run = [c for c in bridge_calls if "validation error" in c.get("result", "")]
    unanswered = [c for c in bridge_calls if "is_error" not in c]
    info.update(
        tool_calls=len(order),
        bridge_calls=len(bridge_calls),
        bridge_calls_by_tool=dict(by_tool.most_common()),
        bridge_calls_with_error=sum(1 for c in bridge_calls if c.get("is_error")),
        bridge_calls_refused_by_the_sdk=len(not_run),
        bridge_calls_without_result=len(unanswered),
        host_calls=dict(Counter(calls[i]["name"] for i in order if calls[i]["name"] in HOST_TOOLS)),
        profile_calls_in_stream=[
            {"tool": c["name"].removeprefix("mcp__mcp9x__"), "input": c["input"]}
            for c in bridge_calls
            if "needs the Full profile" in c.get("result", "")
        ],
        write_class_refusals_in_stream=[
            {"tool": c["name"].removeprefix("mcp__mcp9x__"), "result": c.get("result", "")[:160]}
            for c in bridge_calls
            if "The write class" in c.get("result", "")
        ],
        final_text=last_text,
    )

    audit = load(out / "audit.jsonl")
    summaries = [e["summary"] for e in audit if "summary" in e]
    lines = [e for e in audit if "summary" not in e]
    info["audit_lines"] = len(lines)
    info["audit_profile_lines"] = [
        {"tool": e["tool"], "arguments": e["arguments"]} for e in lines if e.get("status") == "profile"
    ]
    if len(summaries) == 1:
        info["audit_summary"] = summaries[0]
        # A call without a result in the stream (the session was ended
        # while it ran) is in the summary when the bridge had begun it.
        most = len(bridge_calls) - len(not_run)
        least = most - len(unanswered)
        info["audit_calls_expected_from_stream"] = [least, most]
        if not least <= summaries[0]["calls"] <= most:
            problems.append(
                f"the audit summary has {summaries[0]['calls']} calls, the stream "
                f"{least} to {most} bridge calls that ran"
            )
    elif bridge_calls and len(bridge_calls) > len(not_run):
        problems.append(f"{len(summaries)} summary lines in the audit log")
    else:
        info["audit_summary"] = None

    # The checks of the measured code before and after the session
    # (verify.sh): a session of a frozen copy has both, and both passed.
    for name, when in (("frozen.txt", "before"), ("frozen-after.txt", "after")):
        check = out / name
        if not check.exists():
            if meta:
                problems.append(f"no check of the measured code {when} the session")
            continue
        lines = check.read_text().splitlines()
        info[f"measured_code_{when}"] = lines[-1] if lines else ""
        if not any(line.startswith("verified:") for line in lines):
            problems.append(f"the check of the measured code {when} the session failed: {lines[:3]}")
    if (out / "bridge-left.txt").exists():
        problems.append("the bridge of the session did not end with the client")
    exit_file = out / "claude.exit"
    info["claude_exit"] = exit_file.read_text().strip() if exit_file.exists() else None
    # timeout(1) gives 124 when it ended the client at the limit, and 137
    # when the client was killed: by timeout after the limit, or by
    # another sender before it. Only an end at the limit is a cap.
    time_file = out / "claude.time"
    seconds, limit = (
        (int(part) for part in time_file.read_text().split()) if time_file.exists() else (None, None)
    )
    info["claude_seconds"] = seconds
    info["limit_seconds"] = limit
    if result is None:
        at_limit = (
            info["claude_exit"] in ("124", "137") and seconds is not None and seconds >= limit
        )
        verdict = "capped" if at_limit else "infra"
        if verdict == "infra":
            problems.append("no result event before the limit of time")
        info["result"] = None
    else:
        info["result"] = {
            key: result.get(key)
            for key in ("subtype", "is_error", "num_turns", "duration_ms", "total_cost_usd", "stop_reason")
        }
        info["usage"] = result.get("modelUsage")
        info["permission_denials"] = result.get("permission_denials")
        if result.get("subtype") == "success" and not result.get("is_error"):
            verdict = "ok"
        elif result.get("subtype") in ("error_max_turns", "error_max_budget_usd"):
            verdict = "capped"
        else:
            verdict = "infra"
            problems.append(f"result {result.get('subtype')}: {str(result.get('result'))[:200]}")
    if problems:
        verdict = "infra"
    info["problems"] = problems
    info["verdict"] = verdict
    return info


if __name__ == "__main__":
    out = Path(sys.argv[1])
    info = digest(out)
    (out / "digest.json").write_text(json.dumps(info, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    result = info.get("result") or {}
    summary = info.get("audit_summary") or {}
    print(
        f"{info['verdict']} turns={result.get('num_turns')} cost={result.get('total_cost_usd')} "
        f"bridge_calls={info.get('bridge_calls')} audit_calls={summary.get('calls')} "
        f"profile={sum((summary.get('profile') or {}).values())} "
        f"problems={info['problems']}"
    )
    sys.exit(0 if info["verdict"] != "infra" else 1)
