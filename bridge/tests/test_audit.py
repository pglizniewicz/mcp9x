"""Audit log: JSON lines, the two feature counters and the summary line."""

from __future__ import annotations

import json
import stat
from datetime import UTC, datetime
from pathlib import Path

from mcp9x_bridge.audit import AuditLog


def read_lines(path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def fixed_clock() -> datetime:
    return datetime(2026, 12, 11, 2, 30, 0, 123000, tzinfo=UTC)


def test_destructive_call_is_written_as_one_json_line(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    log = AuditLog(path, clock=fixed_clock)
    log.record(
        "reg_set_value",
        {"key": "HKLM\\Software\\Żółw", "data": b"\x01\x02"},
        "OK",
        destructive=True,
    )
    raw = path.read_text(encoding="utf-8")
    assert raw.endswith("\n")
    assert raw.count("\n") == 1
    assert read_lines(path) == [
        {
            "ts": "2026-12-11T02:30:00.123+00:00",
            "tool": "reg_set_value",
            "arguments": {"key": "HKLM\\Software\\Żółw", "data": {"hex": "0102"}},
            "status": "OK",
            "destructive": True,
        }
    ]


def test_failed_destructive_call_is_written_with_status_and_detail(
    tmp_path: Path,
) -> None:
    path = tmp_path / "audit.jsonl"
    log = AuditLog(path)
    log.record(
        "fs_delete", {"path": "C:\\X"}, "E_DENIED", destructive=True, detail="W_GENERAL"
    )
    (entry,) = read_lines(path)
    assert (entry["status"], entry["detail"]) == ("E_DENIED", "W_GENERAL")
    assert datetime.fromisoformat(str(entry["ts"])).tzinfo is not None


def test_read_only_call_is_counted_and_not_written(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    log = AuditLog(path)
    log.record("sys_ping", {"data": ""}, "OK")
    assert not path.exists()
    assert log.counters() == {
        "calls": 1,
        "by_status": {"OK": 1},
        "unsupported": {},
        "profile": {},
    }


def test_unsupported_refusals_are_counted_per_tool_and_written(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    log = AuditLog(path)
    log.record("hw_physmem_read", {"address": 0xA0000}, "E_UNSUPPORTED")
    log.record("hw_physmem_read", {"address": 0xB8000}, "E_UNSUPPORTED")
    log.record("hw_disk_read", {"lba": 0}, "E_UNSUPPORTED")
    log.record("sys_ping", {}, "OK")
    assert dict(log.unsupported) == {"hw_physmem_read": 2, "hw_disk_read": 1}
    assert log.counters() == {
        "calls": 4,
        "by_status": {"E_UNSUPPORTED": 3, "OK": 1},
        "unsupported": {"hw_physmem_read": 2, "hw_disk_read": 1},
        "profile": {},
    }
    lines = read_lines(path)
    assert [line["tool"] for line in lines] == [
        "hw_physmem_read",
        "hw_physmem_read",
        "hw_disk_read",
    ]
    assert all(line["status"] == "E_UNSUPPORTED" for line in lines)


def test_profile_refusals_are_counted_apart_from_unsupported(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    log = AuditLog(path)
    log.record("hw_physmem_read", {"address": 0xA0000}, "profile")
    log.record("hw_physmem_read", {"address": 0xB8000}, "profile")
    log.record("hw_port_read", {"port": 0x80}, "E_UNSUPPORTED")
    log.record("ui_window_tree", {}, "refused")
    log.record("sys_ping", {}, "OK")
    assert log.counters() == {
        "calls": 5,
        "by_status": {"profile": 2, "E_UNSUPPORTED": 1, "refused": 1, "OK": 1},
        "unsupported": {"hw_port_read": 1},
        "profile": {"hw_physmem_read": 2},
    }
    # A line for each call of the two counters; none for the other refusal
    # of the bridge and none for the call that ran.
    assert [(line["tool"], line["status"]) for line in read_lines(path)] == [
        ("hw_physmem_read", "profile"),
        ("hw_physmem_read", "profile"),
        ("hw_port_read", "E_UNSUPPORTED"),
    ]


def test_close_writes_the_counters_as_a_summary_line(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    log = AuditLog(path, clock=fixed_clock)
    log.record("sys_ping", {}, "OK")
    log.record("sys_info", {}, "OK")
    log.record("hw_physmem_read", {"address": 0}, "profile")
    log.close()
    log.close()
    lines = read_lines(path)
    assert [line.get("tool") for line in lines] == ["hw_physmem_read", None]
    assert lines[-1] == {
        "ts": "2026-12-11T02:30:00.123+00:00",
        "summary": {
            "calls": 3,
            "by_status": {"OK": 2, "profile": 1},
            "unsupported": {},
            "profile": {"hw_physmem_read": 1},
        },
    }


def test_close_of_a_log_without_calls_writes_nothing(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    AuditLog(path).close()
    assert not path.exists()


def test_log_all_writes_read_only_calls_too(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    log = AuditLog(path, log_all=True)
    log.record("sys_ping", {"data": "x"}, "OK")
    assert [line["tool"] for line in read_lines(path)] == ["sys_ping"]


def test_without_a_path_only_the_counters_work() -> None:
    log = AuditLog()
    log.record("fs_delete", {"path": "C:\\X"}, "OK", destructive=True)
    log.record("hw_port_write", {"port": 0x80}, "E_UNSUPPORTED", destructive=True)
    assert log.counters()["calls"] == 2
    assert dict(log.unsupported) == {"hw_port_write": 1}
    log.close()


def test_lines_are_appended_and_the_file_is_private(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "audit.jsonl"
    first = AuditLog(path)
    first.record("a", {}, "OK", destructive=True)
    first.close()
    second = AuditLog(path)
    second.record("b", {}, "OK", destructive=True)
    second.close()
    # Each of the two logs wrote its call and, when it closed, its summary.
    assert [line.get("tool") for line in read_lines(path)] == ["a", None, "b", None]
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_values_without_a_json_form_are_written_as_text(tmp_path: Path) -> None:
    class Handle:
        def __repr__(self) -> str:
            return "<Handle 7>"

    path = tmp_path / "audit.jsonl"
    log = AuditLog(path)
    arguments = {
        "handle": Handle(),
        "ids": (1, 2),
        "raw": bytearray(b"\xff"),
        "set": {3},
    }
    log.record("t", arguments, "OK", destructive=True)
    (entry,) = read_lines(path)
    assert entry["arguments"] == {
        "handle": "<Handle 7>",
        "ids": [1, 2],
        "raw": {"hex": "ff"},
        "set": [3],
    }
