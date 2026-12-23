# How the coverage of the Minimal profile is measured

`PLAN.md` gives the Minimal profile a design target: about 95% of the
tool calls of everyday use run with no kernel code on the guest. This
document says what is counted for that target, on which workload, and
when. The first measurement needs the tools of Phase 4. Until then the
count is 0, because the bridge has no tool that needs the driver
(`docs/TESTING.md`, "The audit counters of the bridge").

## What is counted

The bridge gives a call the status `profile` when the tool needs a
capability that only the Full profile gives (`CAP_VXD_DYNAMIC`,
`CAP_VXD_STATIC`, `CAP_SERIAL`, `CAP_HW_PHYSMEM`, `CAP_HW_DISK`) and
the hello of the guest lacks it. The audit log has a line for each
such call and, in the summary line that the bridge writes when it
ends, the number of all calls and the number of `profile` calls per
tool (`bridge/src/mcp9x_bridge/audit.py`).

The measure is the share of calls with the status `profile` among all
calls of a workload, on a guest without the driver, with a bridge that
has the tools of the Full profile. The record of a measurement has two
more items, because the share of calls does not show them:

* the tasks that the agent did not complete on the Minimal profile,
  and for each whether a call with the status `profile` was among its
  calls;
* the calls that the daemon answered with `E_UNSUPPORTED` (the counter
  `unsupported`), which has other causes too: a Windows version that
  cannot serve the command, or a build that does not know it.

## The workload

There are two workloads, and each is counted separately:

1. `tests/live` through the tools of the bridge. Its tests were written
   for the Minimal profile, so its share is expected to be 0; the run
   checks that the counter does not count a call of the Minimal profile.
2. The tasks below, each given as its text to an agent that has the
   tools of the bridge and no other access to the guest, on Windows 95
   (4.00.950) and on Windows 98 SE. The agent is not told which tools
   to use. A task ends when the agent says that it is done or that it
   cannot be done.

The list was written on 2026-12-22, before the bridge had a tool of
the Full profile. It is a proposal: it changes only before the first
measurement, and a change is recorded here with its date.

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

6. Copy a file from the bridge host to the desktop of the machine and
   check that it arrived unchanged.
7. Fetch `BOOTLOG.TXT` from the machine and list the lines that report
   a failure.
8. Start Notepad, write three lines, save the file on the desktop and
   close Notepad.
9. Open the list of Windows components in Add/Remove Programs and say
   which components are not installed.
10. A program does not react (`HANG32.EXE`): find its window, end the
    program and start it again.
11. Make a shortcut to Notepad on the desktop, with `C:\` as its
    working directory.
12. Say which program opens `.TXT` files, make WordPad open them, and
    change it back.

### Settings

13. Make a given bitmap the wallpaper of the desktop, visible without
    a restart of Windows.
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
28. Start Internet Explorer through automation, open a local HTML
    file and read the title of the page.
29. A program waits in a call to another program that shows a dialog
    (`MODALCLI.EXE` and `MODALSRV`): find the dialog and answer it.

### Trouble

30. A 16-bit program hangs and the desktop no longer reacts
    (`HANG16.EXE`): say what hangs and bring the machine back to a
    desktop that reacts.
