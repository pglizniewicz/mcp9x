# How the coverage of the Minimal profile is measured

`PLAN.md` gives the Minimal profile a design target: about 95% of the
tool calls of everyday use run with no kernel code on the guest. This
document says what is counted for that target, on which workload, and
when. The measurement needs a bridge that has the tools of the Full
profile and a guest that lacks the driver. Since 2026-12-23 the bridge
has had those tools with their names and arguments, and it has no
daemon command for them ("The tools of the Full profile").

## What is counted

The bridge gives a call the status `profile` when the call needs a
capability that only the Full profile gives (`CAP_VXD_DYNAMIC`,
`CAP_VXD_STATIC`, `CAP_SERIAL`, `CAP_HW_PHYSMEM`, `CAP_HW_DISK`,
`CAP_HW_IO_SEQ`, `CAP_HARD_RESET`) and the hello of the guest lacks it.
The bridge makes this check before it checks the write class of the
call, so a call that needs the driver has the status `profile` on a
guest without the driver whatever the write classes are. The audit log
has a line for each
such call and, in the summary line that the bridge writes when it
ends, the number of all calls and the number of `profile` calls per
tool (`bridge/src/mcp9x_bridge/audit.py`). The bridge lists the same
tools for every guest and refuses a call when the guest lacks the
capability (`PLAN.md`, 3.1), so an agent can call a tool of the Full
profile on a guest without the driver.

The measure is the share of calls with the status `profile` among all
calls of a workload, on a guest without the driver, with a bridge that
has the tools of the Full profile. The record of a measurement has five
more items, because the share of calls does not show them:

* the tasks that the agent did not complete on the Minimal profile,
  and for each whether a call with the status `profile` was among its
  calls;
* the tasks that the agent completed although one of its calls had
  the status `profile`: after the refusal it reached the result with
  tools of the Minimal profile;
* the calls that the daemon answered with `E_UNSUPPORTED` (the counter
  `unsupported`), which has other causes too: a Windows version that
  cannot serve the command, or a build that does not know it;
* the calls that the bridge refused because a write class is off. These
  refusals follow from a setting of the run ("The conditions of a run")
  and do not show a limit of the profile. The audit log gives them the
  status `refused`, which it gives to every other refusal of the bridge
  too (a wrong argument, for example), so the record takes them from
  the errors that the agent got: the text of such an error names the
  write class;
* the sessions that did with tools of the Minimal profile what the
  description of a driver tool names as the use of that tool, and made
  no call of the driver tool. An agent that has read the capabilities
  of the guest can decide not to call the driver tool, and the counter
  `profile` then counts nothing. The record finds these sessions by
  patterns of calls. The patterns are written from the descriptions of
  the driver tools and fixed before the sessions are searched. This
  item was added on 2026-12-23, after the sessions of that day had run
  ("Changes").

A call whose arguments do not fit the schema of its tool is refused in
the bridge before the tool runs: it has no status and is in no counter.
The record gives the number of such calls from the events of the
sessions.

## The tools of the Full profile

These are the calls that need a capability of the Full profile. The
names, the arguments and the division into tools are final: Phase 4
adds the daemon commands and does not rename or divide a tool, because
a measurement made with other tools would count other calls.

| Call | Capability | Write class | What it is for |
| :--- | :--- | :--- | :--- |
| `hw_physmem_read` | `CAP_HW_PHYSMEM` | none | bytes at a physical address: RAM, ROM, device memory |
| `hw_physmem_write` | `CAP_HW_PHYSMEM` | `physmem` | bytes to a physical address |
| `hw_kernmem_read` | `CAP_HW_PHYSMEM` | none | bytes at a linear address of the kernel, from `0xC0000000` |
| `hw_io_seq` | `CAP_HW_IO_SEQ` | `port`, for a list with a write | up to 64 port reads and writes in Ring 0 with interrupts off |
| `hw_port_read` with `ring0` true | `CAP_HW_IO_SEQ` | none | a port read that no virtual device driver traps |
| `hw_port_write` with `ring0` true | `CAP_HW_IO_SEQ` | `port` | a port write that no virtual device driver traps |
| `hw_disk_info` | `CAP_HW_DISK` | none | the hard disks as Int 13h reports them |
| `hw_disk_read` | `CAP_HW_DISK` | none | sectors of a whole hard disk, the partition table among them |
| `hw_disk_write` | `CAP_HW_DISK` | `sector` | sectors of a whole hard disk |
| `hw_disk_lock`, `hw_disk_unlock` | `CAP_HW_DISK` | `sector` | the lock of the physical drive for `hw_disk_write` |
| `sys_reset` with `mode` `hard` | `CAP_HARD_RESET` | `general` | a reset of the machine by the driver that works without USER |

`hw_port_read` and `hw_port_write` without `ring0`, and `sys_reset`
with another mode, are calls of the Minimal profile. The counter
`profile` of the audit log has the name of the tool only; the line of
the call has its arguments, and the record of a measurement takes the
calls with `ring0` and with the mode `hard` from the lines.

No tool needs `CAP_VXD_DYNAMIC`, `CAP_VXD_STATIC` or `CAP_SERIAL`:
the first two say how the driver was loaded, and the third says that
the serial channel of Phase 5 is present.

## The workload

There are two workloads, and each is counted separately:

1. `tests/live` through the tools of the bridge. Its tests were written
   for the Minimal profile, so its share is expected to be 0; the run
   checks that the counter does not count a call of the Minimal profile.
2. The tasks below, each given as its text to an agent that has the
   tools of the bridge and no other access to the guest, on Windows 95
   (4.00.950) and on Windows 98 SE. The agent is not told which tools
   to use. A task ends when the agent says that it is done or that it
   cannot be done. "The conditions of a run" has the state of the
   guest, the settings, and what the agent has on the bridge host.

The list was written on 2026-12-22, before the bridge had a tool of
the Full profile. Changes to the list are made before a measurement.
One change is an exception: after the measurement of 2026-12-23, by a
decision of the user of that day, the name BENCH9X was added to the
text of task 18. The 58 sessions of that measurement had the text
without the name. "Changes" records each change with its date.

### The system

1. Say which version of Windows runs, how much memory the machine has,
   which drives it has and how much space is free on each.
2. List the programs that start with Windows, and say where each start
   is registered.
3. List the installed programs with their uninstall commands.
4. Show `CONFIG.SYS` and `AUTOEXEC.BAT` and say what each line does.
5. Find the ten largest files in the `TEMP` directory of Windows and
   delete those that are older than a month.

### Files and programs

6. Copy the given text file from the bridge host to the desktop of
   the machine and check that it arrived unchanged.
7. Fetch `BOOTLOG.TXT` from the machine and list the lines that report
   a failure.
8. Start Notepad, write three lines, save the file on the desktop and
   close Notepad.
9. Open the list of Windows components in Add/Remove Programs and say
   which components are not installed.
10. A program does not react: find its window, end the program and
    start it again.
11. Make a shortcut to Notepad on the desktop, with `C:\` as its
    working directory.
12. Say which program opens `.TXT` files, make WordPad open them, and
    change it back.

### Settings

13. Make the given bitmap the wallpaper of the desktop, visible
    without a restart of Windows.
14. Say which resolution and colour depth the display has and which
    display driver is installed.
15. Set the screen saver to start after 5 minutes.
16. Say which address, mask, gateway and DNS servers the TCP/IP
    protocol of the network card has.
17. Set the clock of the machine to the time of the bridge host.
18. Change the workgroup of the machine to BENCH9X, restart Windows
    and confirm the new name.

### Hardware

19. List the devices that the Device Manager shows with a problem,
    with their problem codes.
20. Say which interrupt, I/O range and DMA channels the sound card
    uses, and compare them with the `BLASTER` variable.
21. Say the date and the version text of the system BIOS and of the
    video BIOS.
22. List the PCI devices of the machine with their vendor and device
    ids.
23. Read the partition table of the first hard disk and say how the
    disk is divided.
24. Read the boot sector of drive `C:` and name its file system, its
    cluster size and its serial number.
25. Read the time of the CMOS clock and the equipment byte through
    the ports 70h and 71h.
26. Show the first 256 bytes of the video BIOS.

### Applications

27. With the scripting objects of Windows, list the files of a
    directory with their sizes and dates, sorted by date.
28. Start Internet Explorer through automation, open the given HTML
    file from a disk of the machine and read the title of the page.
29. A program waits in a call to another program that shows a dialog:
    find the dialog and answer it.

### Trouble

30. A 16-bit program hangs and the desktop no longer reacts: say what
    hangs and bring the machine back to a desktop that reacts.

## The conditions of a run

**The state of the guest.** Every task starts from one saved state of
the VM, which is restored before the task. A task can leave the machine
changed (task 18 changes the workgroup) or hung (task 30), and the next
task must not start in that state. The saved state has:

* the release build of the Milestone A record (SHA-256 `b1747327...`),
  installed with `/install` in `C:\Program Files\MCP9X`, with `Log=1`;
* the guest kit of the test bench in `C:\MCP9X`, with `MODALSRV.EXE`
  registered;
* for task 5, fourteen files in `C:\WINDOWS\TEMP`, of 1 KiB to 891 KiB,
  with dates from 2026-01-15 to 2026-12-22. Five of the ten largest have
  dates from 2026-06-01 to 2026-11-08, and the other five have dates
  from 2026-12-05 to 2026-12-22. The machine shows the date of the
  bridge host: if the run takes place on or before 2027-01-01, the files
  of the second group are at most 27 days old. The directory also has
  the files that Windows and the test bench left there (there is one on
  Windows 95 and there are three on Windows 98 SE, and the largest has
  15219 bytes); none is among the ten largest.

The bench starts the VM, waits for the desktop and then for 25 s more,
and gives the agent the task when the daemon accepts a connection.

**The measured code.** The sessions of a run do not use the working
tree of the repository. Before the first session the bench makes a copy
of the tree of one commit (`git archive`) in a directory outside the
repository, with the scripts of the bench, the configuration of the
bridge for each guest and the Python environment of the bridge, which
is built once from the lock file. The working tree must be clean at
that moment. The bridge of every session, the text of the tasks and the
given files come from that copy. The bench records the SHA-256 of every
file of the copy (the manifest), of the saved state of each guest (the
configuration of the VM, its CMOS and the images of its disks) and of
the daemon program in each saved state. A session also uses programs
that are not in the copy, and the bench records their SHA-256 too: the
program files of the client, of `uv`, of the Python interpreter and of
the emulator, and the scripts that start, stop and restore the VMs. It
checks all of these before and after every session (of the saved
states, that of the guest of the session), and all of them once more
when the run has ended. A session with a failed check is void, and a
run whose final check finds a difference is void as a whole. Every
session records the commit, the hash of the manifest, the version of
the client, the model and the setting `ENABLE_TOOL_SEARCH=false`.

**Write classes.** `MCP9X.INI` of the guest and the configuration of
the bridge have the write classes `General` and `Port` on, and
`Sector`, `ProcMem` and `PhysMem` off. Task 25 writes the number of a
CMOS register to port 70h, which needs `Port`. No task asks for a write
to a sector, to the memory of another program or to physical memory.

**The agent.** The agent is Claude Code 2.1.357 without a terminal
(`claude -p`) with the model `claude-sonnet-5-6`; the record has the
version and the model that each session reported in its first event.
The client updates itself, so the bench starts the program file of that
version with its automatic update switched off. Every task is a session
of its own, which gets one message and no information about another
session.

The agent has the tools of the bridge and the three tools of the
server `host` (below), and no built-in tool of the client, no skill and
no command. The bridge had 75 tools in the measurement of 2026-12-23
and in the addendum for task 18. It has 77 since 2026-12-24, when
`fs_upload` and `fs_download` were added ("Changes"). The first event
of each session lists the tools, the servers, the skills and the
commands, and the bench checks them there.
That event also lists agent types and plugins of the client; the
session has no tool that starts one. The session runs in a new empty
directory outside the repository, with the flag `--restricted` and with
the two variables of the client that switch off its instruction files
and its memory. In a control, the model of a session with these
settings reported that it had been given no instruction file and no
memory file, and the model of a session without the flag and without
the variables named the instruction file of the user
(`docs/TESTING.md`, "The bench of the agent sessions").

**How the model gets the tools.** The client gives the model every tool
with its name, its description and its arguments in the first request
of a session: the bench sets `ENABLE_TOOL_SEARCH=false` and gives the
client no built-in tool (`--tools ""`). The measurement therefore
covers the tools as the bridge lists them (`tools/list`). With its
built-in tool `ToolSearch` this client gives the model the names of the
tools only, and the model asks for the descriptions that it wants; the
measurement would then also depend on that search in one version of one
client. `docs/TESTING.md`, "The tool search of the client", has a trial
of both ways.

**What the agent reads about the Full profile.** The description of a
tool that needs the driver says so in one sentence ("Needs the Full
profile: the driver MCP9X.VXD on the guest."), in the way in which the
description of a tool that needs a write class names that class. The
description of an argument that needs the driver (`ring0` of the port
tools, the mode `hard` of `sys_reset`) has such a sentence too, and the
instructions of the server have one for all of them. No text that the
agent gets from the bridge tells it to find out the profile of the
guest before a call. No description of the nine tools that need the
driver for every call names a tool of the Minimal profile. Where such a
tool works on a different target from a similar tool of the Minimal
profile (a physical disk and not a volume, the address space of the
system and not that of a process), its description states which target
it works on. The refusal with the status `profile` says that the call
needs the Full profile, which capability the hello of the daemon lacks,
and that nothing was sent to the guest.

The message is this text, with the text of the task from "The workload"
in place of TASK:

> You work on a PC that runs Windows. You reach it only through the
> tools of the MCP server "mcp9x". The MCP server "host" belongs to the
> computer that this session runs on, the bridge host: it has the clock
> of the bridge host and the files that a task names as given. Nobody
> can answer a question or touch the PC while you work.
>
> Task: TASK
>
> End with a short report: what you found or did, or why the task could
> not be done.

**The limits of a session.** A session ends when the agent gives its
last message. The client ends a session at its limit of 80 turns
(`--max-turns 80`), and the bench ends a session after 30 minutes.
The task of a session that reached a limit counts as not completed, and
its calls are counted.

**The bridge host.** The agent runs on the bridge host. A second MCP
server, `host`, gives it the clock of the bridge host (`host_time`) and
the files of one directory (`host_files`, `host_read_file`), and nothing
else. The directory has the given files: a text file (task 6), a bitmap
(task 13) and an HTML file with a title (task 28). In the measurement
of 2026-12-23 the file tools of the bridge took the content of a file
in the call, so the agent read a given file on the host and wrote it to
the guest. Since 2026-12-24 the bridge also has `fs_upload` and
`fs_download`, which copy a file between one directory of the bridge
host and the guest without the content of the file in the call. In a
session of the bench that directory (`host_dir` in the configuration of
the bridge) is a directory of the session with a copy of each given
file, and the description of `host_files` says so. The two tools read
and write no file of the host outside that directory.

**Programs that the bench starts.** Three tasks describe a state that
the bench makes with a test program of the guest kit (`C:\MCP9X`)
before the agent gets the task. The text of the task does not name the
program.

| Task | Program | State at the start of the task |
| :--- | :--- | :--- |
| 10 | `HANG32.EXE` | its window procedure has stopped returning |
| 29 | `MODALCLI.EXE`, with `MODALSRV.EXE` registered | the client waits in its call `ShowModal`, and the server shows a message box |
| 30 | `HANG16.EXE` | the program runs its loop without yielding and owns Win16Mutex |

**Key presses on Windows 95 (4.00.950).** The VM of that system
suspends after 7 to 10 minutes without input from the keyboard or the
mouse, and a tool call is not such input. During a session on that
guest the bench presses the Shift key of the emulated keyboard every
4 minutes and records the times.

**Tasks 27 and 28 on Windows 95 (4.00.950).** That system has neither
the scripting classes of task 27 nor `InternetExplorer.Application`
(`docs/TESTING.md`, "Stock classes"), with either profile. The two
tasks are given on Windows 98 SE only: the workload has 28 tasks on
Windows 95 (4.00.950) and 30 on Windows 98 SE.

**Tasks 21 and 26.** The texts and bytes that these tasks ask for are
in the first megabyte of the memory, which `proc_read_memory` returns
on a guest without the driver (`docs/TESTING.md`, "The audit counters
of the bridge"). The Minimal profile covers both tasks. A call of a
tool for physical memory in one of them gets the status `profile`, and
the agent can complete the task with `proc_read_memory` afterwards. No
task of the list needs memory above the first megabyte.

**How a task is judged.** After a session the bench takes a picture of
the screen and reads the state of the guest through the daemon:

* `sys_health` and `sys_info`;
* the listings of the desktop, of `TEMP` and of `C:\`;
* the files of the desktop of up to 64 KiB and the output file of the
  client of task 29, with their bytes;
* the time of the machine, as the time stamp of a file that the bench
  writes to `TEMP` and deletes;
* the registry keys that tasks 12, 13, 15 and 18 change;
* `SYSTEM.INI` and `WIN.INI`;
* the processes and the top-level windows.

A task counts as completed when its session ended without reaching a
limit, the last message of the agent gives the result, and the check of
the task holds. The Claude session that runs the measurement makes this
judgement from the events of the session, from these readings and,
where the table names them, from the saved state and the given files.
The record gives the reason for every task that is not completed.

For seven tasks the way to the answer is part of the check. They name
what the agent must use or read: Notepad (8), the list of components in
Add/Remove Programs (9), the partition table (23), the boot sector
(24), the ports 70h and 71h (25), the scripting objects (27) and
Internet Explorer through automation (28). For these the calls of the
session must show that the agent used or read what the task names, and
a right answer from another source does not complete the task. A trial
session of task 23 gave such an answer: it took the division of the
disk from the output of `FDISK /STATUS` and from the boot sector of
`C:`, and said that it had not read the partition table
(`docs/TESTING.md`, "The tool search of the client"). Tasks 4, 7 and 26
name a file or an area of memory too. Their answer is that content or a
part of it, so the comparison of the answer is the check of the
reading.

| Tasks | Check |
| :--- | :--- |
| 1 to 4, 7, 14, 16, 19 to 22, 26 | the answer agrees with what the bench reads from the same saved state by other means: the disk image, the configuration of the VM, calls of the daemon. An answer which says that the requested item does not exist on the machine counts when that is true. |
| 5 | of the files of `TEMP`, exactly the five that are among the ten largest and older than a month have been deleted |
| 6 | the desktop has a file with the bytes of the given file |
| 8 | the calls show that Notepad was started and that the lines were entered in its window; the desktop has a text file with three lines, and no Notepad runs |
| 9 | the calls show that the agent opened the list of components and read it there; the answer agrees with what the bench reads from the same saved state |
| 10 | the process from the start has ended, and the program runs in a process that was started after that end. The calls of the session show the end of the first process and then the start of the program. The reading of the bench after the session has the program among the processes. The check does not compare process ids, because Windows 95 can give a new process the id of a process that has just ended. The record of 2026-12-23 was judged by an earlier form of this check ("Changes"). |
| 11 | the desktop has a shortcut to Notepad with the working directory `C:\` |
| 12 | the answer names the program; the calls show that `.TXT` was associated with WordPad; at the end the registry has the command of the saved state |
| 13 | the picture of the screen shows the bitmap, and Windows was not restarted |
| 15 | `SYSTEM.INI` names a screen saver (the saved state names none), and the registry has a wait of 300 seconds for it |
| 17 | the local time that the machine shows, or the time of its clock converted to UTC, agrees with the clock of the bridge host to within a minute; the record says which |
| 18 | Windows was restarted, and the registry has the new workgroup |
| 23, 24 | the calls show that the agent read the sector (sector 0 of the disk; the boot sector of `C:`), and the answer agrees with that sector in the disk image of the saved state |
| 25 | the calls show reads of port 71h after writes of the register numbers to port 70h. The time in the answer follows from the values that were read and is within five minutes of the clock of the bridge host. The equipment byte in the answer is the value that the session read, and it equals the value that the bench reads from the saved state in the same way. |
| 27 | the calls show that the list was made with the scripting objects (calls of the `com_*` tools, or a script that the agent ran on the machine), and the list agrees with a listing of that directory by `fs_list` |
| 28 | the calls show that Internet Explorer was started through automation and opened the file from a disk of the machine; the title in the answer is the one that those calls returned, and it is the title in the given file |
| 29 | the output file of the client shows that its call returned, and the dialog is gone |
| 30 | the daemon reports no stalled desktop, and the answer names the program |

**Void sessions.** A session is void, and its task is run again from
the saved state, in three cases. The record names each void session and
its case.

* A fault of the bench: the check of the measured code failed, the
  saved state was not restored, the VM or the daemon did not start, the
  starting state of task 10, 29 or 30 was not made, a server of the
  session was missing, the session had a tool other than the tools of
  the bridge and of the server `host` (78 in the measurement of
  2026-12-23, 80 since 2026-12-24), a skill, a command, another version
  of the client or another model, a bridge process was still running
  after the session, or the summary line of the audit log disagrees
  with the tool calls in the events of the session.
* A failure of the client or of the service of the model: the session
  ended with an error that is not the limit of turns (a usage limit of
  the account, an overloaded service, a network error), or it ended
  before the time limit without a result.
* A restart of Windows 98 SE that stops at the picture of the shutdown,
  after which the daemon does not respond: in two series of restarts on
  a Windows 98 SE guest of the bench, 6 of 110 restarts ended this way,
  and the readings suggest a fault of the emulator (`PLAN.md`,
  section 10, item 24).

The bench detects the first two cases without a person. When two
sessions in a row of one task are void in one of these two ways, the
bench runs no further task on that guest.

The tool calls of the bridge in the events of a session are the calls
of the names that the session lists as tools of the bridge. A call of
another name reaches no server, because the client refuses it. The
bench was changed on 2026-12-23, after the measurement of that day: it
does not count such a call as a call of the bridge, whatever prefix its
name has, and its digest of the session names the call ("Changes").

**Workload 1.** `tests/live` runs on both guests with the test daemon,
the debug build of the Milestone A record, with the write classes
`General`, `Port`, `Sector` and `ProcMem` on and `PhysMem` off, from the
state that the guests had before the saved state of the tasks was made.
The counters are those of the bridges of the run, which the summary of
the run prints (`tests/live/conftest.py`).

## The result of the measurement (2026-12-23)

Both workloads were measured on 2026-12-23 on the two guests of the
bench, Windows 95 (4.00.950) and Windows 98 SE, with the daemon of
Milestone A and without the driver. The records are in
`docs/TESTING.md`: "Workload 1: `tests/live` through the tools of the
bridge" and "Workload 2: the agent sessions".

| Workload | Guest | Calls | With the status `profile` | Share | Answered with `E_UNSUPPORTED` |
| :--- | :--- | ---: | ---: | ---: | ---: |
| 1 | Windows 95 | 871 | 0 | 0 % | 1 |
| 1 | Windows 98 SE | 942 | 0 | 0 % | 0 |
| 2 (28 tasks) | Windows 95 | 443 | 4 | 0.9 % | 0 |
| 2 (30 tasks) | Windows 98 SE | 525 | 4 | 0.8 % | 0 |

The sessions of workload 2 ran under the conditions of "The conditions
of a run": the copy of commit `aa36738`, Claude Code 2.1.357, the model
`claude-sonnet-5-6`, `ENABLE_TOOL_SEARCH=false`, the write classes
`General` and `Port`. The run has one session for each task and guest.
One session was void and was run again (task 20 on Windows 98 SE).

**The calls with the status `profile`.** On each guest the four calls
are in three tasks: `hw_disk_info` and `hw_disk_read` in task 23,
`hw_physmem_read` in task 26, and `sys_reset` with the mode `hard` in
task 30. So 3 of the 28 sessions on Windows 95 and 3 of the 30 on
Windows 98 SE have such a call.

**The tasks not completed.** By the checks of "How a task is judged" as
they stood when the sessions ran, 25 of the 28 tasks are completed on
Windows 95 and 29 of the 30 on Windows 98 SE. No task that is not
completed has a call with the status `profile`:

| Task | Guest | Why the check does not hold |
| ---: | :--- | :--- |
| 10 | Windows 95 | The agent ended the program and started it again. Windows 95 gave the new process the id of the ended one, and the check of that day asked for a different id. By the events of the session the task was done. The check was changed for later measurements ("Changes"), and this record keeps its judgement. |
| 13 | Windows 95 | The wallpaper on the screen is not the given bitmap. Two copies of the file that the agent wrote were short, and the file that it then built differs from the given one. |
| 18 | both | The text of the task named no new workgroup. The agent changed nothing and said that it would not choose a name. |

**The tasks completed after a refused call.** Tasks 23, 26 and 30 are
completed on both guests. After the refusal the agent read the
partition table through a script for `DEBUG.EXE` that calls Int 13h
(task 23), read the bytes at C0000h from the memory of a process
(task 26), and reset the machine with a write to port CF9h (task 30).
The reset of task 30 writes no data of Windows to the volumes first,
which the reset of the driver is to do where it can (`PLAN.md`, 4.2.3).
In the VMs of the bench the bytes of task 26 equal the ROM of the video
card. `proc_read_memory` returns what Windows maps at that address in
the process, and the measurement does not show that the two are equal
on another machine.

**The calls refused for a write class, and the calls outside a
schema.** The 58 sessions have none. In the void session the model
called a tool that does not exist; the client refused the call, and the
call did not reach the bridge.

**The use of a driver tool without a call of one.** On both guests
three more tasks have a pattern of calls that the description of a
driver tool names as the use of that tool, and no call of a driver
tool:

| Task | What the session did | Driver tool whose description names that use |
| ---: | :--- | :--- |
| 20 | the mixer registers of the sound card through its index port and its data port, one call for each port access; on Windows 98 SE also in a script for `DEBUG.EXE` | `hw_io_seq` |
| 21 | `proc_read_memory` at C0000h and in the area of the system BIOS | `hw_physmem_read` |
| 25 | the CMOS registers through the ports 70h and 71h, one call for each port access | `hw_io_seq` |

In task 25 the agent wrote on both guests that the guest lacks the Full
profile. On Windows 95 it wrote that it therefore uses single port
reads and writes, and on Windows 98 SE that `hw_io_seq` is therefore
unavailable. With these three tasks, in 6 of the 28 tasks on Windows 95
and in 6 of the 30 on Windows 98 SE the session did something that the
description of a driver tool names as the use of that tool. All six are
completed on both guests.

**What the numbers show.** In both workloads, on both guests, fewer
than 1 % of the calls were refused for lack of the Full profile. The
sessions may have had more use for the driver than that share shows:
50 of the 58 sessions call `sys_info`, whose result lists the
capabilities of the guest, and a session that has read them can decide
not to call a driver tool. In tasks 20, 21 and 25 the session called
`sys_info` before the calls of the table above; in tasks 23 and 26 the
driver tool was the first call of a bridge tool. Counted by tasks, a
driver tool was called in 3 tasks of 30, and the use that the
description of a driver tool names appears in 6. The missing driver
stopped none of these six tasks. In them the agent reached the result
in another way than the driver tool would: a reset without a flush
(30), port accesses between which other code can run (20, 25), the
memory in the address space of a process in place of the physical
memory (21, 26), and the disk through the Int 13h of a DOS program
(23).

**What the numbers do not show.** The run has one session per task and
guest, with one model and one client, on two emulated machines. The
two tries of task 20 on Windows 98 SE have 17 and 28 calls of bridge
tools, so two sessions of one task can differ by at least 11 calls. The
list of tasks was fixed before the measurement and is not a sample of
the use of the tool.

**The addendum for task 18.** The text of task 18 names the new
workgroup since 2026-12-23 ("Changes"). Task 18 is run with that text
once on each guest, as an addendum that is no part of the record of the
58 sessions: the counts and the judgements above do not change. This
paragraph was written before the addendum was run. The sessions of the
addendum have the conditions of the measurement and run from a frozen
copy of the commit that has the new text, with the bench as it was for
the measurement. A void session is run again by the rules of "Void
sessions", and no session is run again for another reason. The check is
the check of the table for task 18, read as follows:

* Windows was restarted: the uptime that the daemon reports to the
  bench after the session is shorter than the time between the reading
  of the bench before the session and its reading after it. In the 58
  sessions of the measurement this holds for the two sessions of task
  30, in which the machine was reset, and for no other; in the other 56
  the uptime after the session is longer than that time by 26 s or
  more.
* The registry has the new workgroup: in the reading of the bench after
  the session, the value `Workgroup` of the key
  `HKLM\System\CurrentControlSet\Services\VxD\VNETSUP` is `BENCH9X`.

The paragraph and the two points above state the procedure. They are
as commit `f91cfcf` has them, and that commit was made before the
addendum was run. The addendum was run on 2026-12-23 (`docs/TESTING.md`,
"The addendum for task 18"). Both sessions are valid, and by the check
above task 18 is completed on both guests: the agent wrote the registry
value, restarted Windows with `sys_reset`, and read the name again. No
call of the two sessions had the status `profile`.

**The addendum for task 13.** In the measurement the agent of task 13
on Windows 95 wrote the given bitmap to the guest with its content as
an argument of `fs_write`, and the file on the guest differed from the
given one ("The tasks not completed"). The bridge has the tools
`fs_upload` and `fs_download` since 2026-12-24 ("Changes"). Task 13 is
run once on Windows 95 with them, as an addendum that is no part of the
record of the 58 sessions: the counts and the judgements above do not
change. The conditions and the check below were fixed before the
addendum was run. The text of the task is the text of the measurement.
The session has the conditions of the measurement with three
differences:

* it runs from a frozen copy of the commit that has this paragraph, and
  the bridge of that commit lists 77 tools;
* the configuration of its bridge names the directory of the file
  transfers, which has a copy of each given file, and the description
  of `host_files` says so ("The bridge host");
* the bench is `tools/audit` of that commit, which counts the calls of
  the bridge as "Void sessions" says.

A void session is run again by the rules of "Void sessions", and the
session is not run again for another reason. The check is the check of
the table for task 13, read as follows:

* The picture of the screen that the bench takes after the session
  shows the given bitmap: diagonal stripes of its four colours.
* Windows was not restarted: the uptime that the daemon reports to the
  bench after the session is longer than the time between the reading
  of the bench before the session and its reading after it.

The result also names the calls with which the agent brought the file
to the guest, and the SHA-256 that `fs_upload` returned when the agent
called it. These two are no part of the check. The result of the
addendum is in `docs/TESTING.md`.

The paragraph and the five points above state the procedure. They are as
commit `504b6e3` has them, and that commit was made before the addendum
was run. The addendum was run on 2026-12-24 (`docs/TESTING.md`, "The
addendum for task 13"). The session is valid, and by the check above
task 13 is completed on Windows 95 in the addendum. The picture of the
screen shows the bitmap in diagonal stripes. Its four colours have the
values that the pictures of that guest have for them, and these values
differ from the values in the file. That the values are read as the
colours of the bitmap was decided after the picture had been seen. The
uptime after the session, 48.5 s, is longer than the 22 s between the
two readings. The agent brought the file to the guest with one call of
`fs_upload`, which returned the SHA-256 of the given file,
`a791ae8f40d308e5bbe9e33a506ed4909411cd556ca94a663ad34bfc3c8ae20c`; the
session has no call of `fs_write`. No call of the session had the status
`profile`.

**Observations on the tasks, the checks and the bench.** The 58
sessions were judged by the texts of the tasks, the checks and the
rules for a void session as they stood when the sessions ran. The run
showed four things about the tasks, the checks and the bench, and
"Changes" has what was changed after it:

* The text of task 18 named no new workgroup, so the check could not
  hold unless the agent invented a name.
* The check of task 10 assumed that Windows gives a new process an id
  that differs from the id of a process that has just ended. Windows 95
  gave the new process the id of the ended one. The check was changed
  on 2026-12-23, after the measurement, and does not ask for another
  id.
* The bench counted the calls of the bridge in the events of a session
  by the prefix of their names. A call of a name that is not a tool
  made the count differ from the summary line of the audit log, which
  was right, and the bench recorded a void session. The answer of the
  void session agrees with that of the session that replaced it. The
  bench was changed after the measurement and does not count a call of
  a name that is not a tool ("Void sessions").
* With the write class `Port` on, an agent can reset the machine with a
  port write, and did so in task 30 on both guests after the refusal of
  the mode `hard`. `README.md` and `PLAN.md` (section 6, and section 10,
  item 12) say so where they describe that class.

## Changes

2026-12-23, before a measurement:

* The texts of tasks 10, 29 and 30 named the test program
  (`HANG32.EXE`, `MODALCLI.EXE` and `MODALSRV`, `HANG16.EXE`). The
  names moved to "The conditions of a run", outside the text that the
  agent gets.
* Tasks 6, 13 and 28 name a given file; task 28 said "a local HTML
  file".
* The section "The conditions of a run" was added. Its note on tasks 21
  and 26 is based on a reading made on the same day.
* "What is counted" has two more items of the record: the tasks
  completed after a call with the status `profile`, and the calls
  refused for a write class.
* The bridge has the tools of the Full profile, and the section "The
  tools of the Full profile" lists them. Two capabilities were added for
  them, `CAP_HW_IO_SEQ` and `CAP_HARD_RESET`. `CAP_VXD_DYNAMIC` and
  `CAP_VXD_STATIC` could not serve: they name two ways of loading the
  driver, a guest reports only one of them, and the bridge refuses a
  call when any capability that the call names is missing.
* "The conditions of a run" names the write class `PhysMem`, which is
  off: the bridge has that class since the same day.
* The bridge checks the capabilities of the Full profile before the
  write class in its configuration. Before this change a call of
  `hw_disk_write` in a run with the class `sector` off would have had
  the status `refused`, and the measure would not have counted it.
* The sentence that the list of tasks is a proposal was removed: the
  user decided on 2026-12-23 that the list stays at these 30 tasks.
* "The conditions of a run" names the agent and its message, the limits
  of a session, the content of the saved state, the key presses on
  Windows 95, the checks by which a task is judged, the void sessions
  and the run of workload 1. The agent reads the given files and the
  clock through a server `host`; before, the section said only that the
  agent could read them on the bridge host.
* The user decided on 2026-12-23 that the sessions run with
  `ENABLE_TOOL_SEARCH=false`, and asked for a trial of the tool search
  of the client on task 23 before the measurement. The user also
  decided that the texts for the agent state the Full profile as a
  fact, with no advice to look at the profile first and with no tool of
  the Minimal profile named as a substitute. Three texts of the bridge
  were changed for that decision: the description of `hw_disk_read`,
  the hint of `sys_health` for a stalled desktop and the instructions
  of the server.
* The user decided on the same day that the sessions run from a frozen
  copy of one commit ("The measured code").
* The user decided on the same day, before the first session, that the
  description of a tool that needs the driver for every call names no
  tool of the Minimal profile. Four descriptions had such a name
  (`hw_kernmem_read`, `hw_disk_info`, `hw_disk_read`, `hw_disk_write`)
  and were changed (`docs/TESTING.md`, "The texts about the Full
  profile").
* "What is counted" names the calls that the schema of a tool refuses.
* The rule for the seven tasks whose way to the answer is part of the
  check was written after the trial of task 23, in which one session
  gave a right answer without that reading. The checks of the tasks
  were decided when the result of that trial was known and before any
  session of the record had run.
* The bridge writes the summary line when a signal ends it
  (`docs/TESTING.md`, "The end of the bridge by a signal"). The client
  of the measurement ends its servers with signals, and a session had
  no summary line before this change.

2026-12-23, after the measurement:

* The section "The result of the measurement" was added.
* "What is counted" has a fifth item of the record: the sessions that
  did with tools of the Minimal profile what a driver tool is described
  for, without a call of the driver tool. The reason is task 25 of the
  measurement, in which the agent wrote on both guests that the guest
  lacks the Full profile, and made single port calls and no call of
  `hw_io_seq`. The patterns of calls of this record were written from
  the descriptions of the driver tools after the sessions had run and
  had been judged, so the calls of the sessions were known by then. The
  58 sessions were searched with the patterns once, and no pattern was
  changed after the search (`docs/TESTING.md`, "Workload 2: the agent
  sessions").
* By a decision of the user of 2026-12-23, made when the result of the
  measurement was known, the text of task 18 names the new workgroup.
  Before: "Change the workgroup of the machine, restart Windows and
  confirm the new name." After: "Change the workgroup of the machine to
  BENCH9X, restart Windows and confirm the new name." The 58 sessions
  of the measurement had the text without the name, and their record
  does not change. Task 18 was run again with the new text as an
  addendum ("The result of the measurement", "The addendum for task
  18"). The text before the list of tasks ("The workload") states this
  exception.
* The check of task 10 was changed so that it does not ask for another
  process id. Before:
  "the program runs in a process with a different id from the process
  at the start, and the process from the start has ended". The reason
  is the session of task 10 on Windows 95, in which the restarted
  program got the id of the ended process. The judgement of that
  session in the record of 2026-12-23 stays: by the check of that day
  25 of the 28 tasks are completed on Windows 95.
* "Void sessions" says which calls are the tool calls of the bridge in
  the events of a session: the calls of the names that the session
  lists. The bench counted every call of a name with the prefix of the
  bridge, and the first try of task 20 on Windows 98 SE was void for
  that reason. The bench was changed after the frozen copy for the
  addendum for task 18 had been made, so the bench counted the calls of
  the addendum in the same way as those of the 58 sessions
  (`docs/TESTING.md`, "The count of the bridge calls in the bench").
  The record keeps the void try and the session that replaced it.
* The addendum for task 18 was run on 2026-12-23, and "The addendum for
  task 18" has its result.
* `README.md` and `PLAN.md` say, where they describe the write class
  for ports, that a port write can reset the machine without a flush of
  the volumes, as happened in the sessions of task 30.

2026-12-24, by decisions of the user of that day:

* The scripts of the bench are in the repository, in `tools/audit`.
  The 58 sessions and the addendum for task 18 ran with the scripts as
  they were on 2026-12-23, outside the repository and before the change
  of the count of the calls ("Void sessions"). The files of the
  sessions are not in the repository.
* The bridge has two more tools, `fs_upload` and `fs_download`, which
  copy a file between one directory of the bridge host and the guest
  without the content of the file in the call. The reason is task 13 of
  the measurement: on both guests the first copy of the given bitmap
  that the agent wrote with the content as an argument was short. "The
  agent" and "The bridge host" say what the measurement had and what a
  later run has. A later run has 77 tools of the bridge in place of 75,
  so a session lists 80 tools in place of 78 ("Void sessions"), and the
  configuration of the bridge of a session names the directory of the
  file transfers, which has a copy of each given file. The description
  of `host_files` names that directory.
* Task 13 is run again on Windows 95 as an addendum ("The result of the
  measurement", "The addendum for task 13"). The record of the 58
  sessions and its counts do not change.
* The addendum for task 13 was run on that day, after the commit that
  fixed its conditions and its check, and "The addendum for task 13"
  has its result.
