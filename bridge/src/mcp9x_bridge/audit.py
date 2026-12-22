"""Audit log of the bridge (PLAN.md section 4.3, "Audit log").

Every call of a tool that changes the guest is written with its
arguments, one JSON object per line; its line has `destructive` true,
also for a tool whose annotation is not the destructive hint. The log
also counts the calls that were refused with
E_UNSUPPORTED, per tool: the count measures how often the profile of the
guest lacked a feature. Such a refusal is written as a line too, so the
count can be made again from the file.

Line format:

    {"ts": "2026-12-11T02:30:00.123+00:00", "tool": "reg_set_value",
     "arguments": {...}, "status": "OK", "destructive": true}

`status` is "OK", the name of the status code of the daemon, or a word of
the bridge such as "unavailable". A call that the MCP client gave up while
it ran has the status "cancelled". A `detail` key is present when the
caller gave one.
"""

from __future__ import annotations

import json
import os
from collections import Counter
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path

STATUS_OK = "OK"
STATUS_UNSUPPORTED = "E_UNSUPPORTED"


def _jsonable(value: object) -> object:
    """Converts values that JSON lacks: bytes become {"hex": "..."}."""
    if isinstance(value, (bytes, bytearray, memoryview)):
        return {"hex": bytes(value).hex()}
    if isinstance(value, (set, frozenset, tuple)):
        return list(value)
    return repr(value)


def _utc_now() -> datetime:
    return datetime.now(UTC)


class AuditLog:
    """Writes audit lines and counts the tool calls.

    With `path` None nothing is written; the counters still work.
    `log_all` writes a line for every call, not only for destructive calls
    and E_UNSUPPORTED refusals.
    """

    def __init__(
        self,
        path: Path | None = None,
        *,
        log_all: bool = False,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self.path = path
        self.log_all = log_all
        self._clock = clock
        self._fd: int | None = None
        # Calls per status name, and E_UNSUPPORTED refusals per tool.
        self.statuses: Counter[str] = Counter()
        self.unsupported: Counter[str] = Counter()

    def record(
        self,
        tool: str,
        arguments: Mapping[str, object],
        status: str,
        *,
        destructive: bool = False,
        detail: str | None = None,
    ) -> None:
        """Counts one tool call and writes its line when the call needs one."""
        self.statuses[status] += 1
        if status == STATUS_UNSUPPORTED:
            self.unsupported[tool] += 1
        if self.path is None:
            return
        if not (destructive or self.log_all or status == STATUS_UNSUPPORTED):
            return
        entry: dict[str, object] = {
            "ts": self._clock().isoformat(timespec="milliseconds"),
            "tool": tool,
            "arguments": dict(arguments),
            "status": status,
            "destructive": destructive,
        }
        if detail is not None:
            entry["detail"] = detail
        line = json.dumps(
            entry, ensure_ascii=False, separators=(",", ":"), default=_jsonable
        )
        self._write(self.path, line.encode("utf-8") + b"\n")

    def counters(self) -> dict[str, object]:
        """Returns the counters as a JSON-ready dict."""
        return {
            "calls": sum(self.statuses.values()),
            "by_status": dict(self.statuses),
            "unsupported": dict(self.unsupported),
        }

    def close(self) -> None:
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None

    def _write(self, path: Path, data: bytes) -> None:
        if self._fd is None:
            path.parent.mkdir(parents=True, exist_ok=True)
            # One write() per line on a descriptor opened for append keeps
            # the lines of two bridge processes apart.
            self._fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        os.write(self._fd, data)
