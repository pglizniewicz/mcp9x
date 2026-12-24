"""Compares the prompt of every task, as prompt.py builds it, with a
second reading of the list of tasks in docs/AUDIT.md, and the frame of
the prompt with the message that the document quotes.

    promptcheck.py PROMPT_PY AUDIT_MD

Prints one line per task and the number of differences; exit status 1
when there is a difference.
"""
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
prompt_py, doc_path = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
sys.path.insert(0, str(prompt_py.parent))
spec = importlib.util.spec_from_file_location("prompt", prompt_py)
prompt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prompt)

doc = doc_path.read_text(encoding="utf-8")
# The second reading: the section is split at the item numbers.
section = doc[doc.index("### The system") : doc.index("## The conditions of a run")]
section = re.sub(r"(?m)^###.*$", "", section)
parts = re.split(r"(?m)^(\d+)\. ", section)
want = {int(parts[i]): " ".join(parts[i + 1].split()) for i in range(1, len(parts), 2)}
print("items in the document:", len(want), "numbers", min(want), "to", max(want))

quote = doc[doc.index("The message is this text") :]
quote = quote[quote.index("\n\n") + 2 :]
block: list[str] = []
for line in quote.splitlines():
    if line.startswith(">"):
        block.append(line.lstrip("> ").rstrip())
    elif block:
        break
quoted = " ".join(" ".join(block).split())
frame = " ".join(prompt.FRAME.replace("{task}", "TASK").split())
print("frame equals the quoted message:", quoted == frame)
bad = int(quoted != frame) + int(sorted(want) != list(range(1, 31)))
for n in sorted(want):
    got = subprocess.run(
        [sys.executable, "-I", "-B", str(prompt_py), str(n)],
        capture_output=True, text=True, check=True,
    ).stdout
    same = got == prompt.FRAME.format(task=want[n])
    bad += not same
    print(f"{n:2d} {'same' if same else 'DIFFERENT'} | {want[n]}")
print("differences:", bad)
sys.exit(1 if bad else 0)
