"""The task texts of docs/AUDIT.md, "The workload", by number.

    tasks.py            prints every task as "N<TAB>text"
    tasks.py N          prints the text of task N

The text of a task is the text of its list item with the line breaks of
the document replaced by spaces.
"""
import re
import sys
from pathlib import Path

# This file is in tools/audit of the repository, or of a frozen copy of
# the audit (freeze.sh).
DOC = Path(__file__).resolve().parents[2] / "docs" / "AUDIT.md"


def tasks(doc: Path = DOC) -> dict[int, str]:
    text = doc.read_text(encoding="utf-8")
    start = text.index("### The system")
    end = text.index("## The conditions of a run")
    found: dict[int, str] = {}
    number = 0
    for line in text[start:end].splitlines():
        item = re.match(r"^(\d+)\. +(.*)$", line)
        if item:
            number = int(item.group(1))
            found[number] = item.group(2).strip()
        elif number and line.startswith(("   ", "    ")) and line.strip():
            found[number] += " " + line.strip()
        else:
            number = 0
    return found


if __name__ == "__main__":
    every = tasks()
    if len(sys.argv) > 1:
        print(every[int(sys.argv[1])])
    else:
        for number in sorted(every):
            print(f"{number}\t{every[number]}")
