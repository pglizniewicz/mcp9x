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
has the tools of the Full profile. The record of a measurement has four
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
  write class.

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
the Full profile. It changes only before the first measurement, and
"Changes" records each change with its date.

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
18. Change the workgroup of the machine, restart Windows and confirm
    the new name.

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
task must not start in that state.

**Write classes.** `MCP9X.INI` of the guest and the configuration of
the bridge have the write classes `General` and `Port` on, and
`Sector`, `ProcMem` and `PhysMem` off. Task 25 writes the number of a
CMOS register to port 70h, which needs `Port`. No task asks for a write
to a sector, to the memory of another program or to physical memory.

**The bridge host.** The agent runs on the bridge host. There it can
read the files of one directory and the clock, and nothing else. The
directory has the given files: a text file (task 6), a bitmap (task 13)
and an HTML file with a title (task 28). The file tools of the bridge
take the content of a file in the call, so the agent reads a given file
on the host and writes it to the guest.

**Programs that the bench starts.** Three tasks describe a state that
the bench makes with a test program of the guest kit (`C:\MCP9X`)
before the agent gets the task. The text of the task does not name the
program.

| Task | Program | State at the start of the task |
| :--- | :--- | :--- |
| 10 | `HANG32.EXE` | its window procedure has stopped returning |
| 29 | `MODALCLI.EXE`, with `MODALSRV.EXE` registered | the client waits in its call `ShowModal`, and the server shows a message box |
| 30 | `HANG16.EXE` | the program runs its loop without yielding and owns Win16Mutex |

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
