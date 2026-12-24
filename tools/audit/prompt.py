"""Prints the prompt of the task agent for one task of docs/AUDIT.md.

    prompt.py N
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from tasks import tasks

FRAME = """\
You work on a PC that runs Windows. You reach it only through the tools of \
the MCP server "mcp9x". The MCP server "host" belongs to the computer that \
this session runs on, the bridge host: it has the clock of the bridge host \
and the files that a task names as given. Nobody can answer a question or \
touch the PC while you work.

Task: {task}

End with a short report: what you found or did, or why the task could not \
be done."""

if __name__ == "__main__":
    print(FRAME.format(task=tasks()[int(sys.argv[1])]), end="")
