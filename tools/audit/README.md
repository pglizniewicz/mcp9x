# The bench of the audit measurement

The scripts in this directory run the second workload of
[`docs/AUDIT.md`](../../docs/AUDIT.md). They run each task of its list
in a session of an agent that has the tools of the bridge, on a VM with
Windows 95 and on a VM with Windows 98 SE. Tasks 27 and 28 run only on
the VM with Windows 98 SE. The conditions of a session are in that
document ("The conditions of a run"); what the bench was tried with,
and the record of its runs, are in
[`docs/TESTING.md`](../../docs/TESTING.md) ("The bench of the agent
sessions" and the sections after it).

The scripts judge no task. A task is judged by the Claude session that
runs the measurement, with the table in `docs/AUDIT.md` ("How a task is
judged") and the files that the bench wrote for the session. `sheet.py`,
`oracle.sh` and `patterns.py` prepare the material for the judging.

## What the bench needs outside the repository

- The scripts of 86box-vm-tools and the emulator in `$BOX86_HOME`
  (default `~/sw/86box`): `tools/vmnet.sh`, `tools/start-auto.sh`,
  `tools/stop-auto.sh`, `tools/vmbackup.sh` and `86Box-auto/86Box`.
- The two VMs of the test bench, `win95en-rtm-thor-mcp9x` at 10.0.9.95
  and `win98se-p55t2p4-mcp9x` at 10.0.9.98, each with the saved state
  `audit0` ("The saved state" below). `task.sh`, `oracle.sh` and
  `guests.sh` contain these names.
- Claude Code in the version that `freeze.sh` names, as a program file
  of that version (`AUDIT_CLIENT`), and a login of that client.
- 86box-mcp, whose modules `tools/vmctl.py` imports (`docs/TESTING.md`,
  "Parts outside the repository"), and Pillow for the system Python
  (`python3-pillow`), which the commands `wait` and `screen` of
  `tools/vmctl.py` need. `task.sh` and `oracle.sh` call `tools/vmctl.py`.
- `uv`, and `mcopy` of mtools: `guests.sh` reads the daemon program of
  a saved state with it, in every freeze and before and after every
  session, and step 3 of "The saved state" writes files with it.

## A run

1. `tools/audit/freeze.sh` makes the frozen copy of the commit at `HEAD`
   in `/var/tmp` (`AUDIT_SNAP_DIR`) and prints its path, `SNAP` below.
   Every later step runs the scripts of the copy, `SNAP/tools/audit`.
2. `SNAP/tools/audit/quickcheck.sh SNAP OUTDIR` runs the controls that
   need no VM and no session.
3. `SNAP/tools/audit/queue.sh RUN win95 N...` and the same with `win98`
   run the tasks with the numbers `N` on one guest, one after the other.
   The two queues can run at the same time. `vmnet.sh up` comes first;
   the queue restores, starts and stops the VM for every task.
4. `python3 -I SNAP/tools/audit/runcheck.py RUN` checks the run as a
   whole. Without `--trial` it reports as void a run that does not have
   every task of both guests; a run of some tasks, such as an addendum,
   is checked with `--trial`.

The sessions write to `records/audit/RUN/GUEST/tNN/` of the repository
that the copy was made from (`AUDIT_RESULTS` names another directory).
Git ignores `records/`: the files of a session hold what the model read
on the guest, and are not published.

## The files

| File | What it does |
| :--- | :--- |
| `freeze.sh` | Makes the frozen copy: the tree of the commit, the Python environment of the bridge, the configuration of the bridge for each guest, the given files, `MANIFEST.sha256` and `FROZEN.json`. |
| `manifest.sh` | Prints the SHA-256 of every file of a copy. |
| `host.sh` | Prints what a session uses outside the copy: the client, `uv`, Python, the emulator and the VM scripts, each with its hash. |
| `guests.sh` | Prints the hash of the saved state of each guest. |
| `verify.sh` | Compares the copy, the host and the saved states with `FROZEN.json`. `task.sh` runs it before and after every session. |
| `quickcheck.sh` | The controls of a copy before a run: `verify.sh`, `promptcheck.py`, `hostcheck.py`, `sentences.py`. |
| `queue.sh` | Runs tasks on one guest in their order; tries a task with a void session once more. |
| `task.sh` | One task: restores the saved state, starts the VM, makes the starting state (`pre.py`), runs the session (`agent.sh`), reads the guest (`post.py`), stops the VM, digests the session (`digest.py`). |
| `agent.sh` | Runs `claude -p` for one task with two MCP servers, the bridge and `host`, and no built-in tool. The directory of the file transfers of that bridge (`host_dir`) is `transfer` in the directory of the session, with a copy of each given file. |
| `tasks.py`, `prompt.py` | Read the text of a task from `docs/AUDIT.md` and build the prompt of its session. |
| `promptcheck.py` | Compares the 30 prompts with a second reading of the document. |
| `hosttools.py` | The MCP server `host`: the clock of the bridge host and the given files. |
| `hostcheck.py` | Calls every tool of `host` and compares its answers with the given files. |
| `given.py` | Makes the three given files. They are made from text and a formula in that script; none is a copy of a file of another origin. |
| `sentences.py` | Prints what the bridge tells an agent about the profiles and the driver. |
| `pre.py` | Makes the starting state of tasks 10, 29 and 30 with test programs of the guest kit. |
| `post.py` | Reads the state of the guest after a session. |
| `digest.py` | Reads the events of a session and the audit log of its bridge; writes `digest.json` and the verdict of the bench (`ok`, `capped` or `infra`). |
| `runcheck.py` | Checks that every session of a run had the conditions of the record. |
| `waitport.py` | Waits until the daemon of a guest accepts a connection. |
| `guestlib.py` | A client of the daemon for `pre.py`, `prep.py` and `lstemp.py`. |
| `prep.py`, `tempfiles.py`, `lstemp.py` | Make and check the saved state `audit0` (below). |
| `sheet.py` | Writes one text file per session for the judging: the calls with their arguments and the start of each result, the texts of the agent, the readings of the guest. |
| `oracle.sh`, `oracle.py` | Reference readings of a guest in the saved state, for the tasks whose answer is compared with calls of the daemon. |
| `patterns.py` | Counts the sessions that did with tools of the Minimal profile what the description of a driver tool names as its use. |

## The saved state

Each guest starts every task from the saved state `audit0`. It was made
from a state of the test bench in which the test daemon runs from
`C:\MCP9X` with the secret `test-secret`, in these steps per guest
(`ADDR` is the address of the guest, `VM` its name, `IMAGE` its disk
image; the commands run in the repository, with `build/dist` built):

1. With the VM running:
   `vmnet.sh exec uv run --quiet --project bridge python tools/audit/prep.py ADDR`.
   It installs the package daemon with the write classes General and
   Port and registers the class that task 29 needs.
2. Shut Windows down and stop the emulator (`stop-auto.sh VM`).
3. `python3 -I tools/audit/tempfiles.py OUTDIR`, then
   `mcopy -m -n -i IMAGE@@32256 OUTDIR/* ::/WINDOWS/TEMP/`: the files of
   task 5, with their dates.
4. Start the VM and list the directory:
   `vmnet.sh exec uv run --quiet --project bridge python tools/audit/lstemp.py ADDR`.
5. Shut Windows down, stop the emulator, and `vmbackup.sh save VM audit0`.

`prep.py` refuses another `build/dist/MCP9X.EXE` than the release build
of the Milestone A record, unless the SHA-256 of the build is given as
its second argument.

## Environment

| Variable | Meaning | Default |
| :--- | :--- | :--- |
| `BOX86_HOME` | the directory of 86box-vm-tools and of the emulator | `~/sw/86box` |
| `AUDIT_SNAP_DIR` | where `freeze.sh` makes the copy | `/var/tmp` |
| `AUDIT_CLIENT` | the program file of the client, for `freeze.sh` | the file of its version in `~/.local/share/claude/versions` |
| `AUDIT_RESULTS` | the directory of the results | `records/audit` of the repository, recorded in `FROZEN.json` |

`agent.sh` and `task.sh` list the variables for trials and controls in
their first lines.
