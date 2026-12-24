"""Audit log of the bridge (PLAN.md section 4.3, "Audit log").

Every call of a tool that changes the guest is written with its
arguments, one JSON object per line; its line has `destructive` true,
also for a tool whose annotation is not the destructive hint. A call of
fs_download changes nothing on the guest. It is written in the same way
because it writes a file of the bridge host. The line of a call of
fs_upload or fs_download that copied a file has, as `detail`, the file
of the bridge host, the number of the bytes and their SHA-256.

The log also counts, per tool, the calls that did not run for lack of a
feature, in two counters:

* `profile`: the bridge refused the call because the hello of the guest
  lacks a capability that only the Full profile gives. Such a call has
  the status "profile". This count, against the number of all calls, is
  the measure of how far the Minimal profile reaches (PLAN.md,
  Milestone A).
* `unsupported`: the daemon answered E_UNSUPPORTED. The daemon gives
  that status also to a command that the Windows version of the guest
  cannot serve and to a command that the build does not know, so this
  count is not a count of profile refusals.

A call of either kind is written as a line too, so both counts can be
made again from the file.

Line format:

    {"ts": "2026-12-11T02:30:00.123+00:00", "tool": "reg_set_value",
     "arguments": {...}, "status": "OK", "destructive": true}

`status` is "OK", the name of the status code of the daemon, or a word of
the bridge such as "unavailable". A call that the MCP client gave up while
it ran has the status "cancelled". A `detail` key is present when the
caller gave one.

A call that only reads and that ran has no line. The number of all calls
is in the line that `close` writes, with the counters of the bridge
process:

    {"ts": "2026-12-22T17:00:00.000+00:00",
     "summary": {"calls": 412, "by_status": {"OK": 409, "profile": 3},
                 "unsupported": {}, "profile": {"hw_physmem_read": 3}}}

The bridge writes the line when its input ends and when a signal of
`server.END_SIGNALS` ends the process (`server.serve_stdio`); a call that
still runs then has the status "cancelled" too. A bridge process that is
ended in another way, for example by SIGKILL, writes no such line and
has no record of the calls that still ran.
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
STATUS_PROFILE = "profile"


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
    and for the calls that the two feature counters count.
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
        # Calls per status name; per tool, the E_UNSUPPORTED answers of
        # the daemon and the profile refusals of the bridge.
        self.statuses: Counter[str] = Counter()
        self.unsupported: Counter[str] = Counter()
        self.profile: Counter[str] = Counter()
        self._summarized = False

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
        elif status == STATUS_PROFILE:
            self.profile[tool] += 1
        if self.path is None:
            return
        counted = status in (STATUS_UNSUPPORTED, STATUS_PROFILE)
        if not (destructive or self.log_all or counted):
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
            "profile": dict(self.profile),
        }

    def close(self) -> None:
        """Writes the summary line of a log with calls and closes the file."""
        if self.path is not None and self.statuses and not self._summarized:
            self._summarized = True
            entry = {
                "ts": self._clock().isoformat(timespec="milliseconds"),
                "summary": self.counters(),
            }
            line = json.dumps(entry, ensure_ascii=False, separators=(",", ":"))
            self._write(self.path, line.encode("utf-8") + b"\n")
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
