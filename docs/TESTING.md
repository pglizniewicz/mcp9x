# Test bench

The minimal test set of PLAN.md section 8 runs in 86Box on the development
machine. This file describes how the bench is built and used, and records
the results of the phase exit checks.

## Parts outside the repository

| Part | Source | Place on the bench |
| :--- | :--- | :--- |
| Open Watcom v2 snapshot 2026-10-01 | [open-watcom-v2](https://github.com/open-watcom/open-watcom-v2) releases; `make toolchain` downloads it and checks `tools/watcom.sha256` | `.cache/watcom` (a link to a copy kept elsewhere works too) |
| VM scripts | [86box-vm-tools](https://github.com/pglizniewicz/86box-vm-tools); its README describes the directory `BOX86_HOME` they work in | `~/sw/86box/tools` (`$BOX86_HOME/tools`) |
| 86Box with the automation socket | [86Box](https://github.com/86Box/86Box) commit `9470f979`, built with `-D AUTOMATION=ON` by `build-auto.sh` of 86box-vm-tools | `~/sw/86box/86Box-auto/86Box` |
| 86box-mcp | [86box-mcp](https://github.com/Cacodemon345/86box-mcp) (GPL-2.0-or-later, a project of its own), installed in its `server/.venv` and registered as the MCP server `86box` of this project; `tools/vmctl.py` imports its `protocol.py` and `keys.py` at run time | `~/sw/86box/src/86box-mcp` (`BOX86MCP_DIR` names another `server` directory) |
| VM network | `vmnet.sh` of 86box-vm-tools: a user and network namespace with a bridge 10.0.9.1/24 and DHCP | created by `vmnet.sh up`; no files |
| VMs | Windows 95 retail and Windows 98 SE installations; not published | `~/sw/86box/Virtual Machines/win95en-rtm-thor-mcp9x` and `win98se-p55t2p4-mcp9x` |
| Saved VM states | `vmbackup.sh` of 86box-vm-tools | `~/sw/86box/backups/<vm>/*.pre-mcp9x` |

The commands in this file call the scripts of 86box-vm-tools in
`~/sw/86box/tools`, where they are when `BOX86_HOME` has its default
value. `tools/guest-net.sh` and `tools/headless.sh` look for them through
`BOX86_HOME` as well; `tools/mkvm.sh` finds the VMs in
`$BOX86_HOME/Virtual Machines`, and `tools/vmctl.py` looks for 86box-mcp
in `$BOX86_HOME/src/86box-mcp/server`.

## The VMs

| | Windows 95 retail | Windows 98 SE |
| :--- | :--- | :--- |
| VM | `win95en-rtm-thor-mcp9x` | `win98se-p55t2p4-mcp9x` |
| Copy of | `win95en-rtm-thor-net` | `win98se-p55t2p4-net` |
| Build | 4.00.950 | 4.10.2222 |
| Card | NE2000 ISA, `00:00:D8:35:35:80` | RTL8029AS PCI, `00:E0:4C:4B:85:6D` |
| veth end | `v0` | `v1` |
| Address | 10.0.9.95 | 10.0.9.98 |
| `C:` | system, FAT16 | system, FAT32 |
| `D:` | `scratch.img`, FAT16, 47 MB, label SCRATCH | the same |
| `E:` | CD-ROM | CD-ROM |

The host is 10.0.9.1 inside the namespace. A host program reaches a guest
only under `vmnet.sh exec`.

### Building a VM copy

1. `tools/mkvm.sh BASE NEW VETH` makes the reflink copy, puts the card on
   the pcap device and adds the scratch disk.
2. `tools/guest-unattended.sh IMAGE` sets `AutoScan=0`, `BootWarn=0` and
   `BootMenu=0` in `MSDOS.SYS`.
3. `make guestkit`, then copy the kit into the stopped image:
   `mmd -i IMAGE@@32256 ::/MCP9X` and `mcopy -i IMAGE@@32256 obj/guestkit/* ::/MCP9X/`.
4. First start, then in the guest (Start > Run):
   `regedit /s C:\MCP9X\PROBEON.REG` and `regedit /s C:\MCP9X\NODST.REG`.
5. Shut Windows down, stop the emulator, `vmbackup.sh save VM pre-mcp9x`.

Steps that only one of the two VMs needed:

* **Windows 98 SE (P55T2P4):** the BIOS setup had "Primary Slave: None", and
  Windows did not see the scratch disk. In Standard CMOS Setup set Primary
  Slave to Auto (Del at the memory test; the cursor moves by rows; Page
  Down changes the value; F10 saves).
* **Windows 95 retail:** the base VM shows the "Enter Network Password" box
  at every start. Control Panel > Network > Primary Network Logon >
  Windows Logon, OK, restart: with the empty password of the user the box
  no longer appears. Removing the registry value
  `HKLM\Network\Logon\PrimaryProvider` alone did not have that effect.

### Daily use

```
~/sw/86box/tools/vmnet.sh up
~/sw/86box/tools/start-auto.sh win95en-rtm-thor-mcp9x
~/sw/86box/tools/start-auto.sh win98se-p55t2p4-mcp9x
python3 -I tools/vmctl.py win98se-p55t2p4-mcp9x wait desktop
python3 -I tools/vmctl.py win98se-p55t2p4-mcp9x shot /tmp/screen.png
python3 -I tools/vmctl.py win98se-p55t2p4-mcp9x run 'C:\MCP9X\HANG16.EXE 5 60'
python3 -I tools/vmctl.py win98se-p55t2p4-mcp9x shutdown
~/sw/86box/tools/stop-auto.sh win98se-p55t2p4-mcp9x
```

A new build of the daemon reaches a guest whose daemon answers through
the daemon itself (`tools/deploy.py`; `--ini` also replaces `MCP9X.INI`):

```
make daemon
~/sw/86box/tools/vmnet.sh exec uv run --project bridge python tools/deploy.py \
    --guest 10.0.9.98 --ini tests/guest/MCP9X.INI build/debug/MCP9X.EXE
```

The whole kit (the fixtures too), and a build for a guest without a
running daemon, go on the kit CD:

```
make guestkit
python3 -I tools/vmctl.py VM cd build/mcp9x-kit.iso
python3 -I tools/vmctl.py VM run 'command /c E:\UPDATE.BAT'
```

`UPDATE.BAT` stops a running daemon, copies the kit to `C:\MCP9X`, removes
`NETPROBE` from `RunServices` and installs the test daemon
(`MCP9XD.EXE /install /quiet`). The test daemon is the debug build: the
live tests need its `DBG` commands. Its settings are
`tests/guest/MCP9X.INI` (secret `test-secret`, bridge address 10.0.9.1,
`HangSeconds=5`, log in `C:\MCP9X\MCP9X.LOG`, the write classes `Port`,
`Sector` and `ProcMem` enabled). The keys of the file are listed at the
top of `src/daemon/config.c`.

Files travel between the host and a guest with the `FS` commands of the
daemon. Without a running daemon, a file leaves the guest on the scratch
disk: the guest copies it to `D:`, and after Windows has shut down and
the emulator has ended, the host reads it with
`mcopy -i scratch.img@@32256 ::NAME file`. `APICHK.BAT` does that for the
result of `apichk.exe`.

The bridge for a test VM, as an MCP server of Claude Code (registered
for this project with `-s local`; a session sees a new server after
`/mcp` or a restart):

```
claude mcp add -s local mcp9x-win98 -- "$PWD/tools/guest-net.sh" bridge win98
claude mcp add -s local mcp9x-win95 -- "$PWD/tools/guest-net.sh" bridge win95
```

`tools/guest-net.sh bridge VM` runs the bridge in the network namespace
with `tests/guest/bridge-VM.toml`. The daemon serves one session: a
bridge that connects replaces the session of a test run, and the other
way round. A second Claude Code session in this project starts bridges
of its own, which replace the sessions of the first. A volume lock ends
with its session, so a sector write after such a change is refused
until the lock is taken again. Use one of them at a time on a guest: a
run of `tests/live`, or the MCP tools of one session.

Notes:

* The automation socket takes one client at a time: `vmctl.py` fails while
  another client holds the VM.
* `start-auto.sh` starts the emulator without a window. `--window` shows it
  on a private Xwayland display, which is needed only to see dialogs of the
  emulator itself.
* After a start of the emulator the CD drive is empty; `vmctl.py VM cd`
  loads the kit again.
* On Windows 95 retail, Start > Run of `command /c ...` leaves a
  `command` shortcut on the desktop.
* A guest that is left alone for some minutes blanks its display, and
  `vmctl.py VM screen` then says `black`. A Shift key press
  (`vmctl.py VM keys shift`) brings the picture back. The Windows 95
  guest is then suspended and answers nothing until the key press
  ("Windows 95 after a suspend" below).

## Phase 0 exit checks (2026-12-11)

| Check | Windows 95 retail | Windows 98 SE |
| :--- | :--- | :--- |
| Cold start to the desktop without a key press | yes, 38 s | yes |
| Pinned address from DHCP, ICMP echo from the host | 10.0.9.95, answered | 10.0.9.98, answered |
| `NETPROBE.EXE /service` started from `RunServices` | yes | yes |
| `HANG16 5 60` stalls USER for 60 s, then the system works again | yes | yes |
| `NETPROBE` answers through the stall | 314 pings, none lost | 323 pings, none lost |
| Connection to a closed port during the stall | refused | refused |
| Endless `HANG16`, hard reset: desktop without a key press | yes, 37 s, no ScanDisk, no start menu | yes, 25 s, no ScanDisk, no start menu |
| `MODALCLI`: `ShowModal` blocks the caller until the dialog closes | yes | yes |

`docs/STALL.md` has the measurements of the stall runs.

### `MODALSRV` and `MODALCLI`

`MODALSRV.EXE` is an out-of-process OLE Automation server (ProgID
`MCP9X.ModalSrv`, `IDispatch` only); its method `ShowModal` shows a
message box and returns when the box is closed. `MODALCLI.EXE` calls the
methods and writes one line per step to a file. Run on both systems
through the tools of the bridge:

1. Both programs copied to `C:\MCP9X` with `fs_write`;
   `MODALSRV.EXE /regserver` ended with exit code 0, and the registry had
   the ProgID, the CLSID and `LocalServer32` = `C:\MCP9X\MODALSRV.EXE`.
2. `MODALCLI.EXE C:\MCP9X\MODALCLI.TXT` started. OLE started the
   server; the box (class `#32770`, text `MODALSRV`, buttons OK and
   Cancel) was in the window tree 1.0 s (Windows 98 SE) and 1.3 s
   (Windows 95) later.
3. For the next 3 s the last line of the file was `ShowModal: calling`.
4. `ui_click` on the OK button. The file then had
   `ShowModal: returned 1 after 2597 ms` (Windows 98 SE; 3194 ms on
   Windows 95), `Counter: 3`, `Release: done` and
   `End: every step succeeded`. The lines before the box: `Counter: 1`,
   `Counter: 2`, both `Echo` values, `Sleep(500): returned after 502 ms`
   (506 ms).
5. No `MODALSRV` and no `MODALCLI` process 1.5 s later.
   `MODALSRV.EXE /unregserver` ended with exit code 0 and the keys were
   gone.

Not checked on the guests: the Cancel button, a client that ends while
the box is open, `IClassFactory::LockServer`, and a script client. Under
Wine the Cancel button, a VBScript client and the error cases were run;
`LockServer` could not be called there (the proxy of Wine answers
`E_NOTIMPL`).

## Phase 1 checks (2026-12-11)

Both guests ran `MCP9XD.EXE` (debug build) from `RunServices`. The checks
were driven by hand with a small protocol client on the host; the same
steps as `pytest` tests in `tests/live` are the next step.

| Check | Windows 95 retail | Windows 98 SE |
| :--- | :--- | :--- |
| `apichk.exe` on `tools/allowed-imports.txt` | 108 entries, all present | 108 entries, all present |
| Cold start: the daemon answers `SYS_HELLO`, `SYS_AUTH`, `SYS_HEALTH` | yes | yes |
| `SYS_PING` round trip, idle guest | 0.8 ms | 0.9 ms |
| `SYS_PING` with a 64 KB payload | echoed | echoed |
| `DBG_IO_ECHO` past its deadline | `E_TIMEOUT`, then `E_BUSY` until the worker returns | the same |
| `DBG_CRASH` | connection reset; worker back after 1.3 s, exit code 81; no fault dialog on the screen | the same |
| `DBG_HANG_NET` (`HangSeconds=5`) | connection reset after 5.8 s; worker back 1.3 s later, exit code 80 | reset after 7.6 s; the same otherwise |
| `DBG_EXIT 33` | worker back after 1.4 s, exit code 33 | 1.6 s |
| A second authenticated connection | the first one is reset | the same |
| Wrong secret | `E_AUTH`, then reset | the same |
| Wrong magic; payload above the cap before `SYS_AUTH`; `SYS_PING` before `SYS_HELLO` | reset without an answer | the same |
| Log off (the "Enter Windows Password" box is on the screen) | the same worker answers | the same worker answers |
| Log on again | the same worker answers | the same worker answers |
| `/uninstall` | message box; connection refused | the same |
| Restart of Windows after `/uninstall` | connection refused | connection refused |
| `/install` | message box; the daemon answers | the same |

### The daemon during `HANG16 5 60`

One `SYS_PING` every 250 ms for 80 s, with `EVT_UI_STALL` subscribed.

| Observation | Windows 95 retail | Windows 98 SE |
| :--- | :--- | :--- |
| Pings sent / without answer | 312 / 0 | 315 / 0 |
| Longest round trip | 169 ms | 100 ms |
| `EVT_UI_STALL` begin, end (seconds into the run) | 5.9, 65.0 | 6.3, 65.5 |
| `FLAG_UI_STALLED` on the responses | set between the two events only | the same |
| `DBG_UI_ECHO` in the hold | `E_UI_STALLED` after 110 ms | `E_UI_STALLED` after 100 ms |
| `DBG_IO_ECHO` with a 200 ms delay in the hold | answered after 439 ms | answered after 345 ms |
| `DBG_BIG` 300000 bytes in the hold (5 frames) | answered after 1414 ms, content correct | 843 ms, content correct |
| `SYS_HEALTH`, `SYS_SYSINFO` in the hold | answered; stall age reported | the same |
| `DBG_UI_ECHO` after the hold | answered | answered |

### A worker fault during the hold

`DBG_CRASH` was sent 6 s into the run, in the hold of `HANG16 5 60`.

| Observation | Windows 95 retail | Windows 98 SE |
| :--- | :--- | :--- |
| The open connection | no answer, not closed | the same |
| New connections from 5 s to 13 s after the fault (the test tried none earlier) | accepted, no answer | the same |
| New connections from 15 s after the fault until the hold ended | refused | refused |
| First answer of the new worker | 60 s after the fault (the hold ended 59 s after it) | the same |
| Exit code of the old worker | 81 (its own fault filter) | 80 (ended by the supervisor) |

Why the stack refuses connections from the fifteenth second on was not
examined. The listen backlog of the daemon is 4 and the test opened one
connection every 2.5 s, so a full backlog would fit; this was not checked.

### Closing a connection: reset, not the normal close

Found on both systems. The worker ended in the normal way (`DBG_EXIT`)
after it had closed its connection with `closesocket` alone, and the
client kept its side of that connection open.

| Step | Result on both systems |
| :--- | :--- |
| New connections to the next worker, old connection still open on the client | refused for as long as the test waited (10 s; 40 s in another run), although the log of the new worker shows that it was listening |
| The client closes the old connection | the next connection is accepted and served |
| The same with a connection that was still in the listen backlog (never accepted) when the old worker closed its listener | the same refusal |

Since then the daemon closes every connection with a reset (`SO_LINGER`,
zero timeout) and, before it closes the listener, accepts and resets what
waits in the backlog (`src/daemon/transport_tcp.c`). With that change the
next worker was reachable 1.4 s to 1.6 s after `DBG_EXIT` on both systems,
with the old connection still open on the client.

## Phase 2 checks (2026-12-11)

Both guests ran `MCP9XD.EXE` (debug build) with `tests/guest/MCP9X.INI`,
which enables the write classes `Port`, `Sector` and `ProcMem`. The checks
of this section were driven with a small protocol client on the host that
is not part of the repository; the numbers are from single runs.

| Check | Windows 95 retail | Windows 98 SE |
| :--- | :--- | :--- |
| `apichk.exe` on `tools/allowed-imports.txt` | 178 entries, all present | 178 entries, all present |
| `FS`: make a directory, write 179200 bytes, read them back, stat, list (long and short names), move, delete, remove the directory; the expected Win32 errors | yes | yes |
| `REG`: create a key, set, get, enumerate, cut data at `max_data`, delete; a key with subkeys needs the `recursive` flag | yes | yes |
| `PROC_LIST` with full paths; `PROC_EXEC` with captured output of `ver` and `dir` (OEM text); `PROC_KILL` | yes | yes |
| `PROC_WRITE_MEM`: 4 bytes in the `.data` section of Notepad, read back, restored | yes | yes |
| `PROC_READ_MEM` at address 0x10 | 16 bytes returned (low memory is readable) | the same |
| `PROC_WRITE_MEM` at address 0x10 | Win32 error 998 | Win32 error 998 |
| `HW_PORT_READ` 0x61, word read 0x40; `HW_PORT_WRITE` 0x80; index 0x0B to port 0x70, then port 0x71 | value 0x02 from port 0x71 | value 0x02 |
| `HW_SECTOR_READ` sector 0 of `D:` | equal to the image file on the host (`Int 25h` path) | equal (function 7305h path) |
| `HW_SECTOR_READ` 64 sectors; 65 sectors; past the end of the volume; drive `Q:` | 32768 bytes; `E_BAD_ARGS`; Win32 error; Win32 error | the same |
| `HW_SECTOR_WRITE` without a lock | `E_DENIED` | `E_DENIED` |
| `HW_VOL_LOCK` level 0 on `D:`; a second lock | granted; `E_BUSY` | the same |
| `HW_SECTOR_WRITE` with the lock: pattern in sector 60000 of `D:` | read back equal; the image file on the host has the pattern 0.2 s later; old content restored | the same |
| `FS_LIST` of `D:` while the daemon holds the lock | answered | answered |
| `HW_VOL_LOCK` level 1 | `E_UNSUPPORTED` | granted |
| `HW_VOL_LOCK` level 0 on `C:` (files are open) | Win32 error 5 | Win32 error 5 |
| End of the session with a lock held | the daemon releases the lock within a second (log line); the next session gets `E_DENIED` for a write and can lock again | the same |
| `UI_WINDOW_TREE` of the top level, five runs | 16 windows, 7 ms to 8 ms | 38 windows, 17 ms to 19 ms |
| `UI_GET_TEXT`, `UI_SET_TEXT` on the edit control of Notepad | yes | yes |
| `UI_GET_MENU` of Notepad with item states (Cut and Copy grayed), system menu | yes | yes |
| `UI_CAPTURE` of the screen, 640 by 480, three runs | 357 ms to 374 ms, 30580 bytes coded | 455 ms to 463 ms, 105122 bytes coded |
| `UI_WINDOW_ACTION`: minimize, restore, foreground, close | yes | yes |
| `UI_INPUT`: Shift+A, Enter, b into Notepad; a list with a wrong event | text arrived; `E_BAD_ARGS` and nothing played | the same |
| `UI_INPUT`: mouse move and left click on the Cancel button of a property sheet | the sheet closed | the sheet closed |
| `UI_TYPE_TEXT` of 12 characters, four of which the US layout has no key for | all 12 posted, text in the edit control equal | the same |
| `SYS_RESET` (restart, no force) with an unsaved text in Notepad | answered in 2 ms; the Notepad question was in the window tree; after a click on No through the daemon Windows restarted and the daemon answered 37 s later | the same, 28 s |

### The tools of the bridge on the guests

`tests/live` drives the daemon through the MCP tools of the bridge
(`test_fs.py`, `test_reg.py`, `test_proc.py`, `test_ui.py`,
`test_scenarios.py`) and through plain frames (`test_sys.py`):

```
~/sw/86box/tools/vmnet.sh exec uv run --project bridge pytest tests/live --guest 10.0.9.98 --guest-timeout 20
```

Result on each of the two systems: 86 passed, 1 skipped (the test of the
refusal without the write class `ProcMem`, which the test guests have
on), in 72 s (Windows 95) and 84 s (Windows 98 SE). The first run on
Windows 98 SE after a restart of the guest had two failures; both were
faults of the tests, and the next run passed:

* The Explorer scenario read the children of a new Explorer window
  before the window had its list view. It now waits for the list view.
* `test_connection_without_auth_is_closed_at_the_handshake_limit` gave
  the daemon 13 s of host time for a limit of 10 s that the daemon
  counts with the clock of the guest. The tick count of the Windows
  98 SE VM advances at 0.82 of the host's time while the host does
  nothing else (16.5 s in 20 s) and at 0.68 to 0.79 while the host runs
  the unit tests and a live suite on the other VM, as in that run; the
  Windows 95 VM runs at 1.00. The test now measures the wait with the
  tick count of `SYS_HEALTH`.

The bridge was also started as a stdio server with
`tools/guest-net.sh bridge win98`; `initialize` and a `sys_ping` call
were answered.

One fault showed only on a guest: the tree view stores `lParam` in the
`TVITEMA` of `TVM_GETITEMA` also when the mask has no `TVIF_PARAM`, and
the bridge kept its copy of the text pointer in that field. Every item
came back without text. The copy is now behind the structure, and the
fake tree view of the unit tests stores `lParam` as the control does.

The tools for hardware, capture, input and restart were each called on
both systems, with the write classes `port` and `sector` on in the
bridge:

| Tool | Result on both systems |
| :--- | :--- |
| `hw_port_read`, `hw_port_write` | port 0x61 read; 0x0B written to port 0x70, then port 0x71 read as 0x02 (CMOS register B) |
| `hw_sector_read` | sector 0 of `D:` equal to the 512 bytes at offset 32256 of `scratch.img` on the host |
| `hw_sector_write` without a lock | refused, `E_DENIED` |
| `hw_volume_lock`, `hw_sector_write`, `hw_sector_read`, `hw_volume_unlock` | sector 60000 of `D:` written with a pattern, read back equal, old content written back and read back equal |
| `ui_capture` of the screen | a PNG of 640 x 480 pixels that decodes to the expected number of bytes and shows the desktop |
| `ui_type_text` into Notepad (foreground, focus on the edit control) | 30 characters as key events; `ui_get_text` equal |
| `ui_type_text`, 4096 characters in 64 lines, `key_delay_ms` 0 | the call took 11.9 s (Windows 98 SE) and 8.4 s (Windows 95); `ui_get_text` returned all 4160 characters (lines end with CR LF), equal to the text sent |
| `ui_send_input` | HOME, Shift+A, B, SPACE, END, 1 gave "Ab " at the start and "1" at the end of the text |
| `ui_send_input`, one pointer move, screen of 640 x 480 pixels | to (320, 240) and to (639, 479): no error; to (640, 100) and to (100, 480): `E_BAD_ARGS` |
| `sys_reset` (restart, `wait_s` 120) | the daemon of the restarted guest answered after 24 s (Windows 98 SE) and 38 s (Windows 95) |

The control tools were called on both systems: `ui_tab_get` and
`ui_tab_select` (Display Properties, to "Screen Saver"), `ui_combo_get`
and `ui_combo_select` (the screen saver list), `ui_button_get` and
`ui_button_set_check` ("Match case" in the Find dialog of Notepad),
`ui_header_get` (the value list of the Registry Editor). `ui_listbox_get`
and `ui_listbox_select` ran on the pattern and wallpaper lists of
Display Properties (Windows 95) and on the program list of Add/Remove
Programs (Windows 98 SE). `ui_toolbar_get` and `ui_toolbar_press` ran on an
Explorer window of `C:\WINDOWS`:

* Windows 98 SE: the toolbar has 14 entries with texts ("Back",
  "Forward", "Up", "Cut" and so on) and the menu toolbar 6; pressing
  "Up" (command 1012) changed the window to `C:\`. The parent of the
  toolbar is the rebar, which passes the command on.
* Windows 95: the toolbar is hidden by default and has 20 entries
  without texts; pressing command 40994 (Up One Level) opened a window
  of `C:\`, as the button does when each folder has a window of its own.

These calls went through the bridge as a registered MCP server of a
Claude Code session (`mcp9x-win98`, `mcp9x-win95`). In the same session
`ui_set_text` put a text into Notepad on Windows 98 SE, and a
screenshot through the `86box` server (`vm_attach`, `screenshot`,
`vm_stop` with `power_off` false) showed the window with that text.

Two observations from these runs:

* The Windows 98 SE guest had switched its display off after a time
  without input (the emulator reported a text mode and a black screen).
  It answered all requests in that state, and `ui_capture` returned a
  black picture. After a key press the capture showed the desktop.
* On Windows 95, in the first seconds after a key press had ended a
  suspend, `ui_capture` and `proc_exec` were answered with
  `E_UI_STALLED`, while the port and sector tools worked. Twenty seconds
  later the daemon reported no stall and both tools worked. The log of
  the daemon has the cause: after each of the two wakes that it covers,
  the line "ui: stalled, stamp age" (1167 ms and 1154 ms) follows the
  line "net: listening again" by 0.2 s and 0.4 s, and "ui: running
  again" follows 1.3 s and 0.9 s later. The pulse thread set no stamp
  for about 2 s after the wake: its `FindWindowA` call did not return,
  or the thread did not run. The log does not tell the two apart. The
  refusals were the answers of a daemon that saw this short stall.

### Review of the bridge tools, and what was changed after it

A second reader went through the tool modules for hardware, capture,
input, restart and controls against `docs/PROTOCOL.md` and the daemon.
The message layouts, the write class checks, the rule that a changing
request is not sent again, and the PNG code had no finding. The defects
below were fixed, and each fix has a unit test that fails without it.
The last column has the calls on the guests; they ran on both systems
unless the row names one.

| Defect | After the change | Calls on the guests |
| :--- | :--- | :--- |
| `sys_reset` compared the uptime of the daemon with the clock of the host and took a slow guest clock for a restart | the decision uses `tick`, `uptime_ms` and `restarts` of `SYS_HEALTH` only (`docs/PROTOCOL.md`, `SYS_RESET`) | see the restart runs below |
| `sys_reset` could wait longer than `wait_s` | every attempt ends with the wait | a wait of 8 s returned after 8.0 s; one of 25 s after 25.0 s (Windows 98 SE) |
| `UI_INPUT` skipped a pointer move outside the screen without an error | the daemon refuses the list; the bridge refuses a negative coordinate | table above |
| `ui_toolbar_press` with an empty `text` pressed the first button without text | refused; such a button is named by `id` | refused on the Explorer toolbar; the window did not change |
| `ui_button_set_check` clicked a push button and then failed | the kind is read from the window style first; only a check box or radio button is clicked | Find dialog of Notepad: Cancel, Find Next and the group box "Direction" refused and the dialog stayed open; "Match case" checked and unchecked; "Up", then "Down" checked; unchecking a radio button refused |
| `hw_sector_write` of more than 64 sectors did not say what was written when a later request failed | the error names the sectors written | 100 sectors from sector 96625 of `D:` (96705 sectors): `E_WIN32` 1032, "64 sectors from sector 96625 on were written"; a read showed those 64 changed and the 16 behind them unchanged; the old content was written back and read back equal |
| `ui_tab_select` sent `PSM_SETCURSEL` to any parent window | only to a dialog whose tab control has the id 0x3020; elsewhere `TCN_SELCHANGING`, `TCM_SETCURSEL`, `TCN_SELCHANGE` | Display Properties (tab control id 0x3020 on both systems): "Screen Saver" selected, `way` "property sheet"; the task buttons of the taskbar, a tab control outside a dialog: with two Notepad windows, selecting the other button brought its window to the front, `way` "tab control and notices" |
| A wrong `hwnd`, or text in a number field of an input event, gave an error without a reason | the error names the argument | `hwnd` -1: "hwnd must be from 1 to 4294967295"; `x` "left": "`x` of a move event is not a number" |
| An argument that a tool does not have was ignored | every tool refuses it | `reg_list_key` with `key`: "Extra inputs are not permitted" |

A call that the MCP client gives up is now written to the audit log
with the status `cancelled`. That ran against the fake daemon only: a
client with a timeout of 1 s called `sys_reset` with `wait_s` 4, and
the record was in the log when the client had given up. Three changes
have a unit test and no call on a guest: list box and combo box
selection by text among more than 1000 items, the hint of `ui_capture`
for `E_BAD_ARGS`, and the refusal of a disabled check box.

The other paths of the changed tools ran again on both systems with the
changed code: `ui_send_input` (HOME, Shift+A, B, SPACE, END, 1 and the
virtual key 0x32 turned "xyz" into "Ab xyz12"; a move to the menu bar
of Notepad and a click opened a menu), `ui_type_text`, `ui_capture` of
a window and of the screen, `ui_listbox_get` and `ui_listbox_select` by
text and by index, `ui_combo_select` by text, `ui_toolbar_press` ("Up"
by text on Windows 98 SE, command 40994 by id on Windows 95),
`ui_header_get`, the port tools, and `hw_sector_write` with base64 text
of 9 lines.

Two points of the review were left as they are. A list box that is
owner-drawn and has no `LBS_HASSTRINGS` answers `LB_GETTEXT` with the
data of the item, which `ui_listbox_get` would return as text; no such
list box was tried on a guest. A toolbar text above 1024 bytes is cut
without a mark.

The kinds of the buttons in the Find dialog, as read on both systems:
low four bits of the style 3 (check box), 7 (group box), 9 (radio
button), 1 (default push button), 0 (push button); `WM_GETDLGCODE`
answered 0x2000, 0x0100, 0x2040, 0x2010 and 0x2020 for them.

Restart runs with `sys_reset`:

* Without `force`, with an unsaved text in Notepad: `restarted` false
  and `daemon` "same worker" on both systems. Eight seconds after the
  call the Notepad question (Yes, No, Cancel) was the dialog in the
  window tree. On Windows 98 SE, 25 s after the call, a dialog of
  Windows with the title "Notepad" was there as well ("This program is
  not responding", with Wait, End Task and Cancel).
* After a click on Cancel in the Notepad question, Windows 98 SE
  answered a `SYS_RESET` 4 s after the click with `E_BUSY`; the log of
  the daemon has "ExitWindowsEx failed, error 1" about 8 s after the
  click, and a later call was accepted. After Cancel in the dialog of
  Windows the line came within 1 s of the click. On Windows 95 a call
  4 s after the click on Cancel in the Notepad question was accepted.
* With `force`: `restarted` true after 24.5 s to 31.2 s (Windows 98 SE,
  four runs) and after 37.9 s and 38.2 s (Windows 95).
* A second forced restart of Windows 98 SE, called as soon as the first
  had returned: the tick count read just before the call was 14029, and
  the first answer of the next run had 14897. The tick count alone does
  not show this restart; the tool reported it, because the worker of
  that answer had started at tick 12043 and the worker of before at
  tick 12230.

Two restarts did not complete:

* Windows 98 SE, once: a forced restart, called 4 s after a Cancel in
  the dialog of Windows described above, stopped at the screen "Windows
  is shutting down". The guest answered nothing on the network. The tool
  returned `restarted` false and `answers` false at the end of its
  180 s. After a hard reset of the VM (`vmctl.py VM reset`) the daemon
  answered 25 s later. The same sequence of calls, run a second time,
  restarted in 26 s. The cause was not determined.
* Windows 95, once: a forced restart called when Windows had run for 9 s
  (the daemon for 0.3 s, the desktop was not drawn yet) ended at a blue
  screen, "A fatal exception 0D has occurred at 1C77:000017FC", which
  waits for a key. The guest answered ICMP echo and refused the port of
  the daemon. The tool returned `restarted` false and `answers` false at
  the end of its 150 s. After a key press on the VM the restart went on,
  and the daemon answered about 35 s later. The same call on Windows
  98 SE, at tick 14029, completed.

### Messages to controls (`UI_MESSAGES`)

Sent to controls of Notepad, of its Open dialog, of the Registry Editor,
of Explorer and of the Display Properties sheet. "Shared" means the
`SEND_SHARED` mode, "private" the `SEND_BUF` mode.

| Messages | Windows 95 retail | Windows 98 SE |
| :--- | :--- | :--- |
| `WM_GETTEXT` private and shared; `EM_GETRECT` private; `EM_GETLINECOUNT`, `EM_LINELENGTH`, `EM_GETSEL`, `EM_SETMODIFY` | yes | yes |
| `CB_GETCOUNT`, `CB_GETCURSEL`, `CB_GETLBTEXTLEN`; `CB_GETLBTEXT` private and shared | yes | yes |
| `LB_GETCOUNT` | yes | yes |
| `LB_GETCURSEL`, `LB_GETTEXTLEN`, `LB_GETTEXT` private | yes (the Pattern and Wallpaper lists of Display Properties) | not run: no list box with entries in the dialogs that were opened |
| `BM_CLICK` and `WM_COMMAND` posted | yes | yes |
| `LVM_GETITEMCOUNT`, `LVM_GETITEMTEXTA` with sub-items (shared, 36-byte `LVITEMA`), `LVM_SETITEMSTATE`, `LVM_GETSELECTEDCOUNT`, `LVM_GETNEXTITEM` | yes | yes |
| `TVM_GETNEXTITEM`, `TVM_EXPAND`, `TVM_SELECTITEM`, `TVM_GETITEMA` (shared, 40-byte `TVITEMA`) | yes | yes |
| `TB_BUTTONCOUNT`, `TB_GETBUTTON` (shared) | yes | yes |
| `HDM_GETITEMCOUNT`, `HDM_GETITEMA` (shared, 28-byte `HDITEMA`) | "Name", "Data" | "Name", "Data" |
| `TCM_GETITEMCOUNT`, `TCM_GETCURSEL`, `TCM_GETITEMA` (shared, 28-byte `TCITEMA`) | 4 tabs with their names | 7 tabs with their names |
| `PSM_SETCURSEL` to the sheet | the page changed, 3 ms to 103 ms | the page changed; the first show of the Settings page took longer than 300 ms |

Rules that these runs gave, each enforced by the daemon:

* `EM_GETLINE` ends the worker process on both systems (exit code
  0xFFFFFFFF, the fault filter of the worker is not called). It did so on
  the edit control of Notepad and on other edit controls, with
  `SendMessageA` and with `SendMessageTimeoutA`, with a private and with
  a shared buffer, and with a stack of 64 KB and of 1 MB. The cause is
  not known. The daemon answers `E_UNSUPPORTED` for this message on
  Windows 9x; `WM_GETTEXT` returns the same text.
* A message from `WM_USER` up with a private buffer is refused with
  `E_BAD_ARGS`. On Windows 98 SE, `LVM_GETITEMTEXTA` with a private
  buffer ended Notepad, whose list view used the address in its own
  address space. This was not repeated on Windows 95.
* A program can change a menu when the menu opens. The Registry Editor
  adds Modify to its Edit menu only after `WM_INITMENU`, and only while
  the value list has the keyboard focus. `UI_GET_MENU` with `init` and
  `UI_INVOKE_MENU` therefore send `WM_INITMENU` and `WM_INITMENUPOPUP`,
  and `UI_WINDOW_ACTION` has the action `FOCUS`.
* A window reads a posted `WM_CHAR` before key events that it has not
  read yet. A text of `UI_TYPE_TEXT` in which only some characters had no
  key arrived in the wrong order on Windows 98 SE ("a" after the four
  posted characters that followed it); on Windows 95 the same text
  arrived in the right order in the one run made. One text now goes one
  way only.

### Exit scenarios of phase 2

Run without screenshots and without synthetic input, first with the
protocol client and then through the MCP tools of the bridge
(`tests/live/test_scenarios.py`: 5 tests passed on each system).

| Scenario | Windows 95 retail | Windows 98 SE |
| :--- | :--- | :--- |
| Notepad: start, `UI_SET_TEXT`, File > Save As by menu path, file name into the edit control of the dialog, click Save, `FS_READ` equals the text, File > Exit | yes | yes |
| Registry Editor: expand My Computer > HKEY_CURRENT_USER > Software > the test key in the tree view, select it, value list equal to `REG_ENUM`, select the row, focus on the list, Edit > Modify, new text into the dialog, click OK, `REG_GET` has the new text | yes | yes |
| Explorer on `C:\`: names in the list view against `FS_LIST` | equal for the entries Explorer shows | the same |
| Explorer: File > New > Folder, `FS_LIST` has "New Folder", the list view shows it, removed with `FS_RMDIR` | yes, by menu path (command id 29281) | yes, but not by menu path: `WM_COMMAND` 29281 posted to the window |
| `HANG32`: see below | yes | yes |

Explorer shows display names: the extension of a registered file type is
hidden, an 8.3 name has a capital first letter, and files with the hidden
or system attribute and files of the types `.sys`, `.dll`, `.vxd`, `.386`
and `.drv` are left out. The comparison with `FS_LIST` ignores case,
accepts a name with or without its extension and leaves those entries
out.

The Explorer window of Windows 98 SE (the shell of Internet Explorer 5)
has no window menu: its menu bar is a toolbar, and `UI_GET_MENU` returns
no items. The toolbar is readable (`TB_BUTTONCOUNT`, `TB_GETBUTTON`,
`TB_GETBUTTONTEXTA` in the shared buffer): six buttons, "&File" (command
id 32768), "&Edit" (32832), "&View" (32896), "&Go" (33104), "F&avorites"
(33136), "&Help" (33024). Their drop-down menus were not examined. The
window runs the command of File > New > Folder when the id that the menu
of Windows 95 has for it, 29281, is posted as `WM_COMMAND`, to the window
or to its `SHELLDLL_DefView` child. The scenario uses that on a window
without a menu. It rests on an id that was read on the other system.

### `HANG32`: a window that does not answer

`HANG32 3 25`: 3 s after its start the window procedure does not return
for 25 s. Default time limit of the UI commands: 300 ms for each window.

| Command during the 25 s | Windows 95 retail | Windows 98 SE |
| :--- | :--- | :--- |
| `UI_WINDOW_TREE`, top level | 320 ms; the node of `HANG32` has `UI_NODE_HUNG` and no text | 317 ms; the same |
| `UI_WINDOW_TREE` of its three children | 312 ms; all three with `UI_NODE_HUNG` | 302 ms; the same |
| `UI_WINDOW_TREE`, three levels, all windows | 324 ms, 35 nodes, 4 hung | 326 ms, 77 nodes, 4 hung |
| `UI_GET_TEXT` of its edit control; with a limit of 1 s | `E_TIMEOUT` after 306 ms; after 1004 ms | 298 ms; 1004 ms |
| `UI_SET_TEXT`, `UI_MESSAGES` (`WM_NULL`; `WM_GETTEXT` shared), `UI_WINDOW_ACTION` `FOCUS` | `E_TIMEOUT` after about 300 ms each | the same |
| `UI_GET_TEXT` of another window | 7 ms | 4 ms |
| `SYS_HEALTH`, `FS_LIST`, `REG_GET`, `PROC_LIST` | 1 ms to 3 ms each, no `FLAG_UI_STALLED` | the same |
| `UI_CAPTURE` of the screen | 383 ms | 468 ms |
| `SEND_SHARED` requests to another window, one every 50 ms until the hold ended | every answer correct | every answer correct |
| After the hold: text, tree, close | as before the hold | as before the hold |

A window can process a message after the daemon stopped waiting for it.
The shared buffer of a `SEND_SHARED` entry that timed out is therefore
kept for that window, and the next entries get another one
(`docs/PROTOCOL.md`). The log of both runs has the line for it.

### Commands during a `HANG16` hold (step 2.10)

`HANG16 2 30`; each command once in the hold, with a deadline of 3 s.

| Commands | Windows 95 retail | Windows 98 SE |
| :--- | :--- | :--- |
| `SYS_HEALTH`, `HW_PORT_READ` (the `net` thread) | answered, about 100 ms | the same |
| `REG_GET`, `REG_ENUM`, `REG_CREATE_KEY`, `REG_SET`, `REG_DELETE_VALUE`, `REG_DELETE_KEY` | answered, 220 ms to 274 ms | answered, 200 ms |
| `FS_STAT`, `FS_LIST`, `FS_READ` 64 KB, `FS_WRITE`, `FS_MOVE`, `FS_DELETE`, `FS_MKDIR`, `FS_RMDIR` | answered, 219 ms to 424 ms | answered, 192 ms to 342 ms |
| `PROC_LIST`, `PROC_READ_MEM` | answered, 275 ms | answered, 180 ms to 199 ms |
| `HW_SECTOR_READ` of `C:` and `D:`, `HW_VOL_LOCK`, `HW_VOL_UNLOCK` | answered, 206 ms to 221 ms | answered, 179 ms to 220 ms |
| `FS_DRIVES` | `E_UI_STALLED` at once (the refusal was in place) | waited: `E_TIMEOUT` at the deadline, and every later `io` command got `E_BUSY` until the hold ended |
| `UI_WINDOW_TREE`, `UI_GET_TEXT`, `UI_CAPTURE`, `PROC_EXEC`, `PROC_KILL` | `E_UI_STALLED` at once | `E_UI_STALLED` at once |
| The same commands after the hold | answered | answered |

The times include the 100 ms pause of the test client's poll. After the
run on Windows 98 SE the daemon was changed to refuse `FS_DRIVES` during
a stall like the commands of the `ui` worker; the row of Windows 95 and a
second run on Windows 98 SE show the refusal. Which call of `FS_DRIVES`
waits (`GetDriveTypeA`, `GetVolumeInformationA` or `GetDiskFreeSpaceA`)
was not separated.

### Windows 95 after a suspend

The Windows 95 guest goes into the suspend state of its power management
when it gets no keyboard or mouse input for some minutes. In two watched
runs without input and without network traffic the screen state of the
emulator changed to `black` 444 s and 605 s after the watch began. In
that state the guest answers no ICMP echo and its tick count does not
advance. A key press (`vmctl.py VM keys shift`) ends the state, and the
guest answers ICMP echo again. Network traffic does not keep the guest
out of the state: in a third run a client opened a session with the
daemon and read `SYS_HEALTH` every 5 s, with no key press, and the
guest answered for the last time about 10 minutes after the last key
press; the next probe, 9 s later, timed out and the screen state was
`black`.

A build of the daemon that logged it showed: when the guest suspends,
`select()` on the sockets of the daemon and `getsockname()` on its
listener fail with Winsock error 10050 (`WSAENETDOWN`), and they went on
failing after the wake for the 33 s until the daemon was stopped. In that
time every connection to the port was refused, the worker process ran,
and the supervisor saw nothing, because the `net` thread still stamped
its counter. A daemon that was started afterwards worked. `NETPROBE` had
refused connections in the same way after such a period.

Since then the `net` thread gives up all its sockets after three failed
waits in a row or when the listener has lost its address, and opens the
transport again every 2 s until that works (`src/daemon/net.c`). In the
next watched run the log had: the failure 10050; a first attempt that
failed with error 10047; "listening again" 2.3 s of guest time after the
failure (the guest clock does not run during the suspend). The first
connection after the key press, 6 s later, was answered by the same
worker, with `restarts` 0. `DBG_NET_DOWN` makes the `net` thread take the
same path: on both systems a new session was open 0.3 s later.

On the Windows 98 SE guest a suspend of this kind was not seen. Once,
after a time without input, its display was switched off and the guest
went on answering (see "The tools of the bridge on the guests"). Its
power settings were not read.

### Under Wine

`make smoke` runs the live tests against the debug build under Wine: 77
passed and 10 skipped (the tests that need Windows 9x or a display). Two
runs at the same time fail each other's tests, because they share the
prefix `.cache/wine` and port 19800. For the commands of phase 2 Wine
differs from Windows 9x:

* `SEND_SHARED` gives `E_UNSUPPORTED` (no shared arena), and so do the
  port and sector commands.
* A program cannot read the menu of another process: `UI_GET_MENU`
  gives `E_BAD_ARGS`.
* `SetForegroundWindow` fails for the daemon (Win32 error 5).
* Without a display, programs with windows end at once; the UI checks
  need `tools/headless.sh`.
