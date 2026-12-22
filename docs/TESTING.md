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

### The other systems of the full set

The first three VMs were made on 2026-12-15 with the steps of "Building a
VM copy". The fourth VM, `win98sepl-p55t2p4-mcp9x`, was made on 2026-12-16
with the same steps from `win98sepl-p55t2p4-net`, which was installed from
the Windows 98 SE Polish disc (steps in the list below the table). The
base VMs `win98-p55t2p4-net` and `winme-cubx-net` are reflink copies of
`win98-p55t2p4-es1371` and `winme-cubx-sbpci128` with an RTL8029AS PCI card
on SLiRP. `win95pl-net` is the base of the Polish Windows 95 VM.

| Item | Windows 98 | Windows Me | Windows 95 OSR2 Polish | Windows 98 SE Polish |
| :--- | :--- | :--- | :--- | :--- |
| VM | `win98-p55t2p4-mcp9x` | `winme-cubx-mcp9x` | `win95pl-mcp9x` | `win98sepl-p55t2p4-mcp9x` |
| Build | 4.10.1998 | 4.90.3000 | 4.00.1111, CSD "B", code pages 1250 and 852 | 4.10.2222 |
| Card | RTL8029AS PCI, `00:E0:4C:98:11:01` | RTL8029AS PCI, `00:E0:4C:4D:45:01` | NE2000 ISA, `00:00:D8:95:52:01` | RTL8029AS PCI, `00:E0:4C:98:5E:01` |
| veth end | `v3` | `v2` | `v2` (Windows Me and this VM do not run together) | `v1` (the Windows 98 SE VM and this VM do not run together) |
| Address | 10.0.9.97 | 10.0.9.99 | 10.0.9.96 | 10.0.9.100 |
| `tests/live` | 87 passed, 1 skipped | 86 passed, 2 skipped (see below) | 87 passed, 1 skipped | 87 passed, 1 skipped (first run) |

The addresses are in `vmnet.hosts` of 86box-vm-tools. Steps that these VMs
needed beyond those of Windows 95 retail and Windows 98 SE:

* **Windows 98:** the added card made the Add New Hardware wizard ask for
  the Windows 98 CD (`E:\WIN98\SETUP` of `CD14.iso` of the collection
  "Windows 98 Versions"; the drive letter the wizard offers is wrong).
  A "Welcome to Windows 98" window and a channel bar come up at the first
  start.
* **Windows Me:** installs the card driver itself. Its "Enter Network
  Password" box needs Primary Network Logon = Windows Logon. Windows Me
  powers the VM off itself: the emulator ends and `vmctl.py VM shutdown`
  reports "no 'safe to turn off' screen"; that is a clean end. ScanDisk
  of its `C:` after such an end found no error.
* **Windows 95 OSR2 Polish:** shows the same network password box as the
  retail system and a welcome window at its first starts.
* **Windows 98 SE Polish:** installed on 2026-12-16 from `POLISH/WIN98SE`
  of `CD0099.0.iso` (collection "Windows 98 Versions", Polish) onto an
  empty 1 GB disk. Setup filled in the key from `MSBATCH.INF` of the disc.
  The disc does not boot, so the installation started from a floppy. The
  BIOS boot sequence was set to A,CDROM,C. The boot floppy `bootdisk.ima`
  was inserted with the automation command `fdd load 0 PATH`. The
  entry `fdd_01_image_path` that was tried first in `86box.cfg` is not a key
  86Box reads (the floppy image key is `fdd_01_fn`). Then `FDISK`
  was run with large-disk support, the VM restarted, `FORMAT C:` run (the
  format with `/Q` does not work on a new disk) and
  `D:\POLISH\WIN98SE\SETUP` started from the CD-ROM support of the floppy
  (the disc is `D:` there). The finished installation had the dial-up
  adapter and the card in Network Settings, and no protocol and no client.
  The daemon logged Winsock error 10047 until TCP/IP was added (the
  Network Settings list then showed Client for Microsoft Networks too) and
  the primary logon was set to Windows Logon. The Windows disc must be in
  the drive while Network Settings copies files; the CD-ROM drive is `E:`
  in the installed system. The shutdown dialog offers "Przełącz w stan
  oczekiwania" (standby) first. Two runs of `vmctl.py VM shutdown` pressed
  Enter on it, which chose standby. After the first the emulator ended
  without the `safe` screen. After the second the desktop remained. After
  "Zamknij" had been chosen once, the dialog preselected it, and the
  command ended on the `safe` screen. The BIOS has Primary Slave = Auto for
  the scratch disk, as on the Windows 98 SE VM.
  The backup `pre-mcp9x` of this VM was made before TCP/IP was added: a
  guest restored from it has the card and no protocol, so nothing answers on
  10.0.9.100. The backup `with-tcpip` was made after the setup, with the
  daemon installed. TCP/IP was added to the base VM `win98sepl-p55t2p4-net`
  on 2026-12-16 (Client for Microsoft Networks came with it, logon Windows
  Logon, name WIN98SEPL, workgroup WORKGROUP); a ping of 10.0.9.100 was
  answered with the base on `v1`. Its backups are `pre-tcpip` and
  `with-tcpip`. A copy made from the base now has the protocol.
* **Windows 95 OSR2 English:** the base VM `win95en-osr2-net` was installed
  on 2026-12-16 from `WIN95/OSR2/SETUP` of `CD03.iso` (collection
  "Windows 95, Windows 95 OEM SR2, Add-ons for Windows 95"). It has the
  hardware of the Polish OSR2 VM (`p54tp4xe`, 32 MB, S3 Trio64, NE2000 ISA
  `00:00:D8:95:0E:01`, I/O 300, IRQ 9) and a 523 MB disk with one FAT16
  partition. The test number of the disc (`SETUP.TXT`) went into the
  Certificate of Authenticity box. Steps: the boot floppy of the other base
  VMs, menu item 2 (CD-ROM support), `FDISK` (no question about large disk
  support below 512 MB), a restart, `FORMAT C:`, then `D:\WIN95\OSR2\SETUP\SETUP`.
  The BIOS boot sequence had to be set to A,CDROM,C (Del at POST; after
  `FDISK` the empty-disk fallback to the floppy no longer applies), and the
  floppy had to be ejected before Setup restarted
  (`fdd eject 0` on the socket; `fdd_01_fn` is deleted from `86box.cfg`).
  After the first restart Windows asked for the disc for `lpt.vxd` and the
  drive list held only A: and C:: the real-mode CD-ROM driver of the floppy
  is not loaded from the hard disk (there is no `CONFIG.SYS`) and the
  protected-mode driver had not found the CD-ROM yet. The files of
  `WIN95/OSR2/SETUP` were copied into the stopped image as `C:\WIN95`
  (`MTOOLS_SKIP_CHECK=1 mcopy -i win95.img@@32256`, because the file system
  of a guest stopped inside Setup fails the FAT check of mtools), and the
  path `C:\WIN95` was typed into the box. Network: NE2000 Compatible
  (Novell/Anthem), resources typed as 9/2 and 300 - 31F (Windows offered
  IRQ 3 and 200 - 21F), TCP/IP added, Client for NetWare removed, IPX/SPX
  and NetBEUI kept, name WIN95EN, workgroup WORKGROUP. The logon box asks
  for a user name once (`test`, empty password, Enter on the password
  confirmation). A ping of its DHCP address was answered on `v0`. Backup
  `with-tcpip`. The card is pinned to 10.0.9.94 in `vmnet.hosts`.
  The copy `win95en-osr2-mcp9x` was made the same day with the steps of
  "Building a VM copy", on `v0` (shared with the Windows 95 RTM VM; the two
  do not run together). After `PROBEON.REG` and `NODST.REG` the Primary
  Network Logon was set to Windows Logon, which removed the network password
  box. The daemon was installed with `UPDATE.BAT` from the kit disc (`E:`).
  `tests/live` against the DHCP lease 10.0.9.72 (the pin applies after the
  next `vmnet.sh up`): 87 passed, 1 skipped, in 73 s. Backup `with-tcpip` of
  the copy.

The UI tests ran first with English texts and failed on the Polish
Windows 95 OSR2 (7 tests) and on Windows Me (3 tests). The causes were in
the tests: menu and tree texts, the box for the file name of the Save As
dialog (id 1152 on 95 and 98 SE, 1148 inside a `ComboBoxEx32` on Me), and
the root of `C:`, which the Explorer of Me shows as a page and not as a
list. The tests use command ids and the ids of dialog controls.
The command ids of the menus of Notepad and the Registry Editor and of the
system menu are the same on the five systems measured on 2026-12-15 and in
English and Polish (measured; Notepad: Save As 2, Exit 28, Select All 7,
Time/Date 12, About 11; system menu Close 61536). The Explorer opens
`C:\MCP9X`. Results after the change: 87 passed and 1 skipped on 95
retail, 95 OSR2 Polish, 98 and 98 SE; 86 passed and 2 skipped on Me.
The first full run on Windows Me had 1 failure, in the Explorer test. After
that test was changed to skip on Windows Me, a full run there ended with
86 passed and 2 skipped. The four runs of 87 passed and 1 skipped were made
before that change, which only affects Windows Me; the run on Windows 98 SE
Polish was made after it.

Two tests are skipped on Windows Me: the test that needs a daemon without
the write class `procmem` (as on every system), and
`test_explorer_makes_a_folder`. The Explorer of Windows Me has a menu bar
that is a toolbar, and `UI_GET_MENU` returns nothing for it. The id of
Windows 95 (29281) posted to its window creates no folder. The ids 0x7050
to 0x7055 and 0x7261 to 0x7262, posted to the window or to its folder
view, create none either. PLAN.md section 10, item 14 has the open
question.

Only those tests check the Polish systems (the Polish Windows 98 SE ran
them once, with 87 passed). Input of non-ASCII characters through
`ui_send_input` and the AltGr keys (PLAN.md section 8) have no test.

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
| Notepad: start, `UI_SET_TEXT`, File > Save As by command id (2), file name into the edit control of the dialog, click Save, `FS_READ` equals the text, File > Exit | yes | yes |
| Registry Editor: expand My Computer > HKEY_CURRENT_USER > Software > the test key in the tree view, select it, value list equal to `REG_ENUM`, select the row, focus on the list, Edit > Modify (the first command of the second menu, by its id), new text into the dialog, click OK, `REG_GET` has the new text | yes | yes |
| Explorer on `C:\MCP9X` (before 2026-12-15 on `C:\`): names in the list view against `FS_LIST` | equal for the entries Explorer shows | the same |
| Explorer: File > New > Folder, `FS_LIST` has one new entry ("New Folder", "Nowy folder" on the Polish Windows 95 OSR2), the list view shows it, removed with `FS_RMDIR` | yes, by command id 29281 | yes, but not by menu path: `WM_COMMAND` 29281 posted to the window |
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
passed and 11 skipped (the tests that need Windows 9x or a display). Two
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

## Checks of 2026-12-15

Checks of five changes to the daemon: the volume lock levels, the level
1 lock offered on Windows 98 SE only, the thread for `ExitWindowsEx`
that starts with the other threads, the flag for `WSACleanup`, and the
short read of `PROC_READ_MEM`. Both guests ran the debug build with
`tests/guest/MCP9X.INI`. The lock measurements were driven with scripts
on the host that are not part of the repository; the times are those of
the client on the host.

The change to `PROC_READ_MEM` (a count below the length asked for
shortens the blob) has no run of its own: such a count was not produced
on the guests. The live tests of `PROC_READ_MEM` pass.

### Volume lock levels on Windows 98 SE

The Win32 SDK describes the levels ("Locking Hierarchy"): level 1, then
level 2, then level 3, one lock call each; each unlock call goes down one
level; direct writes to a volume with open files should be made only at
level 3, where other programs cannot read the volume. Its "Volume-Locking
Guidelines" ask for the shortest time at level 3, for no call there that
yields or that makes Windows load code, and for all the code of a level 3
lock inside the processing of one message. KB Q176905 describes a
deadlock between a 32-bit program that holds level 2 and asks for
level 3 and a 16-bit process that makes a 16-bit API call for write
access to the volume and owns the kernel32 lock. The article says that
32-bit code has no workaround, and that Windows 95 OSR2 has the fix.

A build of the daemon that is not in the repository passed each lock
request to Windows, so that a client could take level 1, 2 and 3 with
three requests:

| Step | Result |
| :--- | :--- |
| `HW_VOL_LOCK` level 1, permissions 0, on `D:` | granted |
| `HW_SECTOR_WRITE` of sector 60000 under that level 1 lock, nothing above it (first run) | Windows accepted the write; read back equal |
| `HW_VOL_LOCK` level 2 as the next lock request | no answer in 6 s (first run) and in 9 s (second run) |
| The guest after that request | the desktop did not open the Start menu on Ctrl+Esc (both runs). In the first run a new connection to the port was accepted and its hello got no answer in 3 s, and ICMP echo was answered; neither was tried in the second run. Each run ended with a hard reset of the VM. |

In the first run another program had listed `D:` and run one more
command, and the session had written and read the sector, between the
level 1 request and the level 2 request. The second run was on a guest
started for it: the session wrote and read the sector under a level 0
lock, released that lock, and sent the level 1 request and the level 2
request with nothing between them. Whether the lock call for level 2
returned inside the daemon was not seen in either run.

The build of the repository lets a session hold level 0 or level 1. A
sector write under level 1 takes level 2 and level 3, writes, and makes
two unlock calls, all inside a single request (`write_at_level_3` in
`src/daemon/hw_vol.c`). The rows of the next table were measured with a
build that had this sequence; the handling of an unlock call that fails
was changed after them. "Another program" is `COMMAND.COM`, started with
`PROC_EXEC` and captured output.

| Step | Result |
| :--- | :--- |
| `D:`, level 1, permissions 1; `HW_SECTOR_WRITE` of sector 60000, three writes | each answered, 4 ms to 32 ms; the sector read back began with the bytes written (the live test below compares all 512) |
| `SYS_HEALTH` after such a write | no stall, no pending job |
| Another program lists `D:` and copies a file to `D:` while the lock is held | both ended with exit code 0; the file was in the next listing |
| `HW_VOL_UNLOCK`, then `HW_VOL_LOCK` level 0 on `D:` | both granted: no level of the hierarchy was left |
| `HW_VOL_LOCK` level 2 as a request | `E_BAD_ARGS` from the daemon |
| `D:`, level 1, permissions 0: another program lists `D:` | exit code 0 |
| The same lock: another program copies a file to `D:` | not ended after 4 s; no file in the listing. A DOS box (`WINOA386.MOD`) was in the process list after the unlock and was ended with `PROC_KILL`; that the copy had started it was not checked by its process id, and what the copy waited for was not read. |
| The same lock: `FS_LIST` of `D:` by the daemon, two sector writes | answered (the writes after 3 ms and 18 ms) |
| The session ends with a level 1 lock on `D:` after a sector write | the next session got level 0 on `D:` 2 s later. With the build of the repository, the level 0 request of the next session, sent as its first request, was granted after 3 ms. On Windows 95, where the first session held level 0, the request was granted after 5 ms, and the log has "hw: released the lock of drive 3". |
| `C:` (FAT32, the volume that Windows runs from): level 0 | Win32 error 5 |
| `C:`, level 1, permissions 1 | granted, after 667 ms the first time and 32 ms the second (the lock call passes device category 08h for this FAT32 volume too) |
| Another program lists a directory of `C:`, copies a file to the root of `C:` and deletes it while the lock is held | exit code 0 each time |
| `C:` under that lock: sector 2096576, the last of the volume, written with the 512 bytes it held; twice | answered after 33 ms and 64 ms; read back equal |
| `HW_VOL_UNLOCK` of `C:`; `SYS_HEALTH`; another program lists a directory of `C:` | granted after 57 ms and 112 ms; no stall; exit code 0 |

The next runs write sectors while another program writes files. With the
default permissions of the bridge, other programs can write to a volume
in use while a session holds the lock. The first writer is a program in
a DOS box: a batch file run by `COMMAND.COM` copied `WIN.INI` (6819
bytes) to 100 file names on the volume, 3, 30 or 60 times over. From its
start until its end the client sent `HW_SECTOR_WRITE` under a level 1
lock with permissions 1, one request after the other. On `D:` nine
requests wrote sector 60000, then two wrote the 64 sectors from 60000 on
(a pattern, then zeros), and so on. The client read the sectors back
after each request but those that wrote 64 sectors of zeros; a read at
the end of the run found the zeros. On `C:` each request wrote sector
2096576 with the 512 bytes read from it just before, and the client read
the sector back. These runs used the build of the repository.

| Volume | Copies by the batch file | The batch file ended within | Writes of 1 sector in that time | Writes of 64 sectors in that time |
| :--- | :--- | :--- | :--- | :--- |
| `D:` | 300 | 5.1 s | 36, 9 ms to 198 ms | 8, 38 ms to 336 ms |
| `D:` | 300 | 4.8 s | 36, 6 ms to 199 ms | 8, 37 ms to 271 ms |
| `D:` | 3000 | 29.8 s | 108, 9 ms to 355 ms | 24, 36 ms to 465 ms |
| `D:` | 6000 | 57.6 s | 180, 72 ms to 400 ms | 40, 98 ms to 605 ms |
| `C:` | 3000 | 54.5 s | 160, 10 ms to 968 ms | none |

In every run each read back was equal to what the request had written,
the batch file ended, the 100 files were equal to `WIN.INI`, and
`HW_VOL_UNLOCK` was granted. On `D:` the level 0 lock was granted after
the unlock. `SYS_HEALTH` was read after the second run of 300 copies and
after the run on `C:` and showed no stall and no pending job. Without
the other program a write of 64 sectors took 37 ms to 42 ms (six
writes). An earlier build with the same lock sequence had made one run
of each size on `D:` and one run on `C:`; the results were the same
apart from the times.

The second writer is a 16-bit Windows program, the other party of KB
Q176905. `WRITE16.EXE`, written for these runs and not part of the
repository, creates 100 files per round through the 16-bit KERNEL file
functions (`_lcreat`, two `_lwrite` calls of 4096 bytes, `_lclose`) and
empties its message queue after each file. At its end it writes to a
file the number of files for which `_lcreat` or `_lwrite` failed. While
the program ran, the client sent the same `HW_SECTOR_WRITE` requests as
in the runs with the batch file, under a level 1 lock with permissions
1, and read the sectors as in those runs.

| Volume | Files written by `WRITE16` | `WRITE16` ended within | Writes of 1 sector in that time | Writes of 64 sectors in that time |
| :--- | :--- | :--- | :--- | :--- |
| `D:` | 300 | 2.0 s | 18, 10 ms to 284 ms | 4, 39 ms to 405 ms |
| `D:` | 12000 | 43.3 s | 81, 35 ms to 385 ms | 18, 41 ms to 435 ms |
| `C:` | 6000 | 14.5 s | 20, 386 ms to 546 ms | none |
| `C:` | 40000 | 99.2 s | 160, 10 ms to 555 ms | none |

In every run each sector that the client read after a request held what
the request had written, `WRITE16` ended and reported no failed
`_lcreat` or `_lwrite`, each of the 100 files, which every round writes
again, held the 8192 bytes that `WRITE16` writes to a file, `SYS_HEALTH`
showed no stall and no pending job, and `HW_VOL_UNLOCK` was granted. On
`D:` the level 0 lock was granted after the unlock.

Not run: a level 2 or level 3 request that reaches Windows without the
level below it; a Win32 program as the other writer; a sector write
under permissions 0 while another program writes; bit 1 of the
permissions; an unlock call that fails; Windows 95 OSR2, Windows 98 and
Windows Me.

`tests/live/test_hw.py` tests the level 1 lock
(`test_level_1_lock_on_volumes_in_use`): on Windows 98 SE a sector write
and its undoing on `D:`, a write to a sector behind the end of `D:`
(`E_WIN32`), the level 0 lock after the unlock, and on `C:` the lock
with a file copy by another program and no sector write; on every other
system it expects the refusal of level 1 (`E_UNSUPPORTED`). The refusal
was run on Windows 95 retail.

### Level 1 on Windows 98 SE only

The runs above are the only runs in which a level 1 lock was granted,
all on Windows 98 SE, and what stopped the guest after the level 2
request is not known. The daemon offers level 1 on Windows 98 SE only
(`level_1_measured()` in `hw_vol.c`: version 4.10, build 2222) and gives
`E_UNSUPPORTED` on every other system. The runs above were made with
builds that offered level 1 from Windows 95 OSR2 on. The build of the
checks below differs from the last of them only in that check. Its
results:

| Check | Result |
| :--- | :--- |
| `tests/live` | 87 passed and 1 skipped on each system, in 76 s (Windows 95) and 83 s (Windows 98 SE) |
| `make smoke` under Wine | 77 passed and 11 skipped |
| `hw_volume_lock` level 1 on `D:` and on `C:`, Windows 98 SE | granted, and the unlock after each was granted |
| The same on Windows 95 retail | `E_UNSUPPORTED` for both; level 0 on `D:` granted |
| The same on Windows 98 SE with a build whose check names build 9999 (two bytes of the program differ) | `E_UNSUPPORTED` for both; level 0 on `D:` granted |
| Batch file of `COMMAND.COM`, 300 copies to `D:`, sector writes meanwhile | 36 writes of 1 sector, 7 ms to 172 ms; 8 writes of 64 sectors, 32 ms to 302 ms; every sector read equal to what was written; the 100 files equal to `WIN.INI` |
| `WRITE16`, 300 files on `D:`, sector writes meanwhile | 18 writes of 1 sector, 8 ms to 393 ms; 4 writes of 64 sectors, 40 ms to 374 ms; every sector read equal to what was written; no failed `_lcreat` or `_lwrite`; each of the 100 files with its 8192 bytes |
| `WRITE16`, 6000 files on `C:` (ended within 14.5 s), writes of sector 2096576 with the bytes it held meanwhile | 20 writes, 387 ms to 560 ms; every read equal; no failed `_lcreat` or `_lwrite`; each of the 100 files with its 8192 bytes |

After each of the three runs with another writer `HW_VOL_UNLOCK` was
granted and `SYS_HEALTH` showed no stall and no pending job; on `D:` the
level 0 lock was granted after the unlock. No system other than Windows
98 SE and Windows 95 retail was tested. A measurement of level 1 on
Windows 95 OSR2, Windows 98 or Windows Me needs a build whose check
admits that system.

### The daemon log of the Windows 98 SE guest

The log of the daemon on the Windows 98 SE guest, `C:\MCP9X\MCP9X.LOG`,
has 49136 bytes, 16 bytes less than 12 clusters of 4096 bytes. Its last
lines are a stop and a start of the daemon at seconds 48 to 51 of a run
of Windows, which fits the deploy that followed the second of the two
hard resets after the level 2 requests (above). The file has no line of
what the daemon did after that deploy: sessions, the next deploy, and
two restarts of Windows through `SYS_RESET`. The directory entry has the
time 16:52 on the clock of the guest; the next deploy was made at 16:52
host time, and the file is closed when the daemon stops. In the time
after it the daemon had the file open (a second open for writing failed
with Win32 error 32) and went on answering requests. `log_flush()` does
not look at the result of `WriteFile`, and nothing in the responses of
the daemon shows that its log has stopped.

The daemon was stopped, the file renamed to `MCP9X.OLD`, and the daemon
started again. The FAT, read with `HW_SECTOR_READ`, has a chain of 13
clusters for `MCP9X.OLD`, and the directory entry has the 49136 bytes.
Windows does not extend the file: `FS_WRITE` of 64 bytes at its end
fails with Win32 error 5. The same request to a copy of the file made
with `COPY` is accepted, and the copy then has 13 clusters in the FAT
and in its size. The daemon, the same program as before the rename,
wrote a new `MCP9X.LOG`, also after sector writes under a level 1 lock
on `D:` and on `C:`.

Two observations suggest that the file had a chain of 13 clusters and a
size inside the 12th before the two hard resets. In the file, the lines
of an earlier run of Windows end with a line of tick 994833 (connection
2 of a worker). The lines after it are a start of the daemon at second
12 of a run of Windows and a stop at second 38, which fits the first
deploy of the checks of this day: the guest was started for them 69 s
before that deploy and 192 s before the first hard reset, so the run
with tick 994833 is an earlier one. The 13th cluster starts with lines
of connections 8 to 10, with ticks up to 1005342. Both fit a run of
Windows that ended after the log had received its 13th cluster and
before the directory entry had received a size that includes it. When
that run took place and how it ended is not recorded. After the lines of
the earlier run the file has the lines of two runs of Windows, each with
a stop of the daemon. The run between the two hard resets had no stop of
the daemon; by that reading its lines are not in the file.

ScanDisk for Windows in preview mode, which corrects nothing, reports
two errors on `C:` and none on `D:`: the size of `MCP9X.OLD` differs
from the size in its folder, and the boot area holds invalid values for
the free space. Neither was corrected. The guest has `AutoScan=0` in
`MSDOS.SYS`, the setting that turns off the ScanDisk run after an
improper shutdown. PLAN.md, section 10, item 19 has the open question
for the daemon.

On 2026-12-15 both errors were repaired with ScanDisk for Windows
(Standard test, "Repair the error" for each). With the daemon running,
ScanDisk reported "must restart" after the first repair, because the
daemon writes its log during the scan; `MCP9XD.EXE /stop` before the scan
avoided it. A second Standard scan ended with "did not find any errors
on this drive", and the daemon was started again and accepted a
connection on port 9800. `MCP9X.OLD` is still on the guest.

### The reset thread

`SYS_RESET` creates no thread. The thread that calls `ExitWindowsEx`
starts with the other threads and waits for an event. The same calls on
both systems, through the tools of the bridge:

| Step | Windows 95 retail | Windows 98 SE |
| :--- | :--- | :--- |
| `sys_reset` without `force`, an unsaved text in Notepad | accepted | accepted |
| A second `sys_reset` at once | `E_BUSY` | `E_BUSY` |
| The question of Notepad in the window tree | 1.1 s after the call | 0.9 s after the call |
| `sys_health` while the question is open | no stall | no stall |
| Cancel clicked; `sys_reset` with `force` 2 s later | accepted; the daemon of the restarted Windows responded 38.1 s after the call | accepted; 28.0 s after the call |

### Reopening the sockets 30 times in a row

`tp_close()` calls `WSACleanup` only after a `WSAStartup` that
succeeded, and `tp_open()` makes the listening socket non-blocking
before the socket listens. One client sent `DBG_NET_DOWN` 30 times in a
row on each system. Every round closes all sockets, calls `WSACleanup`
and `WSAStartup`, and opens the sockets again. A session was open again
0.5 s to 0.7 s after each request, and `restarts` of `SYS_HEALTH` did
not change: the same worker served all rounds. The client of these runs
waits 0.2 s or more between its connection attempts; the 0.3 s in the
section on the suspend of Windows 95 came from another client.

### `tests/live`

With the build before the check for Windows 98 SE: 87 passed and 1
skipped on each system, in 73 s (Windows 95) and 89 s (Windows 98 SE).
The skipped test needs a daemon without the write class `procmem`. The
table of "Level 1 on Windows 98 SE only" has the run with that check.

## Phase 3: OLE measurements before the protocol text (2026-12-16)

The daemon had no `COM` command when these measurements were made. A
probe program did on the guests what the `com` thread of the daemon is
to do, so that the `COM` section of `docs/PROTOCOL.md` can state what
OLE was seen to do. The seven systems of the bench gave the same result
for every row of the table below unless the row names a system.

### The fixtures

| File | What it is |
| :--- | :--- |
| `MODALSRV.EXE` | local server, ProgID `MCP9X.ModalSrv` |
| `TESTSRV.DLL` | in-process server, ProgID `MCP9X.TestSrv` |
| `MODALCLI.EXE` | client that calls the members of the object on both servers (`Crash` on neither, `ShowModal` and `Reject` on the local server only); exit code 0 and the last line `End: every step succeeded` when every step gave the expected result |
| `COMPROBE.EXE` | the probe of the measurements below |

Both servers are built from `src/fixtures/testobj.c` and give out the
same object (`IDispatch` only):

| Member | What it does |
| :--- | :--- |
| `Echo(what)` | returns its argument |
| `ShowModal(text)` | shows a message box with the caption `MODALSRV`; returns the id of the pressed button |
| `Sleep(ms)` | `Sleep` on the thread of the object |
| `Counter` | method or property get: a number that grows by 1 per call |
| `Value` | property with get, put and putref; a put without the named argument `DISPID_PROPERTYPUT` gives `DISP_E_PARAMNOTFOUND`, a putref of a value that is no object gives `DISP_E_TYPEMISMATCH` |
| `LastPut` | read-only: 0, 1 after a put of `Value`, 2 after a putref |
| `Tag` | property with get and put |
| `Raise(code, text, [deferred])` | `DISP_E_EXCEPTION` with an `EXCEPINFO` (source `MCP9X.TestObj`, help file `mcp9x.hlp`, context 42); with `deferred` true the fields are filled by `pfnDeferredFillIn` |
| `Child([ms])` | returns a new object; with `ms` it sleeps that long first |
| `Opt(a, [b])` | returns a mask: bit 0 when `a` was passed as missing, bit 1 when `b` was absent or missing |
| `MakeArray(rows, cols)` | `cols` 0: an array of one dimension, lower bound 0, element `i` is the number `i`; otherwise two dimensions, lower bounds 1, element `r * 100 + c` |
| `MakeObjects(n)` | an array of `n` new objects |
| `Reject(ms, [mode])` | local server only: for `ms` the message filter of the server answers incoming top-level calls with `SERVERCALL_RETRYLATER` (mode 0) or `SERVERCALL_REJECTED` (mode 1) |
| `Crash()` | writes through a null pointer |
| `Quit()` | local server: ends the registration of `/active` |
| `ProcessId`, `ThreadId` | where the code of the object runs |
| `Exotic(kind)` | returns a value by `kind`: 1 `VT_UI2` 65535, 2 `VT_UI4` 4000000000, 3 `VT_I1` -5, 4 `VT_UNKNOWN` with a new test object, 5 `VT_UNKNOWN` with an object that has `IUnknown` only, 6 `VT_UNKNOWN` with a null pointer, 7 `VT_DISPATCH` with a null pointer, 8 `VT_BYREF \| VT_I4`, 9 the type number 29 (`VT_USERDEFINED`); another kind gives `E_INVALIDARG` |
| `Linger(ms)` | from then on the `Release` of the last reference to the object sleeps `ms` before the object is freed |
| `Describe(what)` | returns the text of its argument in the notation of `src/fixtures/describe.h`: the type and the value, and of an array the bounds and every element, each read with `SafeArrayGetElement` by its indexes |
| `MakeTyped(vt, n, [lower], [label])` | an array of one dimension with `n` elements of the type `vt` from the index `lower`; with `label` the result says `VT_ARRAY \| label` whatever the array has |
| `MakeNested(levels)` | an array of one element that is such an array again, `levels` deep; the innermost element is the number 7 |
| `MakeGrid(dims)` | an array of 1 to 3 dimensions; dimension `d` has the lower bound `10 * d` and `d + 1` elements, and each element is a number made of its indexes |
| `MakeMixed(objects, texts, chars, [ms])` | an array of `objects` new objects, then `texts` texts of `chars` characters, then `objects` new objects again; with `ms` it sleeps that long first |
| `Hidden()` | returns 7; its function description has `FUNCFLAG_FRESTRICTED` |

`MODALSRV.EXE /regserver` registers both classes (that of `TESTSRV.DLL`
when the DLL lies next to it). It also writes the
type library `MODALSRV.TLB` next to itself with `CreateTypeLib` and
`ICreateTypeInfo` (one dispinterface; `Tag` and `LastPut` as variables,
the other members as functions) and registers it; the objects answer
`GetTypeInfo` with `LoadRegTypeLib`. `/unregserver` removes the keys and
the file. `MODALSRV.EXE /active` creates one object and registers it as
the active object of its class (`RegisterActiveObject`) until `Quit`.

`TESTSRV.DLL` can raise an access violation while OLE unloads it. It
reads the value `UnloadFault` of its `InprocServer32` key each time OLE
asks it for the class object. With `1` it writes through a null pointer
in `DllCanUnloadNow`, at the moment at which it would return `S_OK`;
with `2` it does so in `DllMain` for `DLL_PROCESS_DETACH`. `/regserver`
does not write the value.

Two findings from building them:

* Open Watcom gives an enumeration the smallest type that holds its
  values (`TYPEKIND` is 1 byte); the Win32 headers assume 4 bytes.
  `FUNCDESC` is then 44 bytes in place of 52 and `VARDESC` 32 in place
  of 36 (`AddFuncDesc` answered `TYPE_E_BADMODULEKIND`). `TYPEATTR`
  keeps its 76 bytes, but `cFuncs`, `cVars` and `wTypeFlags` lie 2 bytes
  early. `VARIANT`, `EXCEPINFO`, `DISPPARAMS`, `SAFEARRAY` and `ELEMDESC`
  have the same size either way. Every source of the fixtures that
  includes the OLE headers has `#pragma enum int`. The compiler switch
  `-ei` gives the same layout and, for the fixtures, the same code. With
  `-ei` every module of the daemon (29 sources, release and debug build)
  compiles to the same object file as without it, byte for byte, so
  `CFLAGS` of the `Makefile` has the switch for all 32-bit code.
* A type library keeps one spelling of a name for all its uses, without
  regard to case. With a parameter `value` of `Echo` in front of it, the
  property `Value` came back as `value` from `GetNames` on Windows 95
  retail and Windows 98 SE (Wine returned `Value`). No parameter of the
  fixture has the name of a member now, and `MODALCLI` compares the
  spelling.

`MODALCLI.EXE C:\MCP9X\MODALCLI.TXT` and `MODALCLI.EXE ... /active` ran
on every guest through `tools/comprobe_run.py` (steps `setup` and
`modalcli`), which closes the message box of `ShowModal` with a posted
`WM_COMMAND`: every step succeeded on all seven systems. On each, the
deferred `Raise` across processes returned a filled `EXCEPINFO` with
`pfnDeferredFillIn` not set (OLE called the function in the server), and
a call during `Reject(300)` returned `RPC_E_CALL_REJECTED` (0x80010001).

`Exotic`, `Hidden` and `UnloadFault` were added to the fixtures after
these runs. `MODALCLI` with the two members ran on Windows 95 retail and
Windows 98 SE (labels `win95rtm-unload` and `win98se-unload`): every
step succeeded, and the type information has 19 functions, of which
only `Hidden` has a flag. In-process, each kind of `Exotic` returned its
value on both systems. Across processes the kinds 1 to 3 failed with
`DISP_E_BADVARTYPE` (0x80020008) on Windows 95 retail and returned their
values on Windows 98 SE; the kinds 4 to 7 gave the same results as
in-process. `MODALCLI` calls the kinds 8 and 9 in-process only.

The argument of `Child` and `Linger` were added later still. `MODALCLI`
with a step for `Linger` ran on Windows 95 retail and Windows 98 SE on
2026-12-18 (labels `win95rtm-linger` and `win98se-linger`): every step
succeeded, and the type information has 20 functions, of which only
`Hidden` has a flag. The `Release` after `Linger(400)` took 408 ms
across processes and 412 ms in-process on Windows 95 retail, and 405
and 404 ms on Windows 98 SE. `MODALCLI` calls `Child` without an
argument only.

`Release` was added on 2026-12-19: a member with the id 0x60000002, the
id that a type library gives `IUnknown::Release`. Its `Invoke` returns
the `VT_I4` 8 and releases nothing. `MODALCLI` with a step for it ran on
Windows 95 retail and Windows 98 SE (labels `win95rtm-release` and
`win98se-release`): every step succeeded, `Release` returned 8 across
processes and in-process, and the type information has 21 functions, of
which only `Hidden` has a flag. `CreateTypeLib` of both systems and of
Wine 11.23 took a function with that id for a dispatch interface.

`Describe`, `MakeTyped`, `MakeNested`, `MakeGrid` and `MakeMixed` were
added on 2026-12-19 for the arrays, and the table of functions of the
fixture got room for a fourth parameter. `MODALCLI` with a step for the
arrays ran on Windows 95 retail and Windows 98 SE (labels
`win95rtm-arrays` and `win98se-arrays`): every step succeeded, and the
type information has 26 functions, of which only `Hidden` has a flag.
"Arrays" below has what the step found.

Under Wine 11.23 (`make fixsmoke`, `tools/wine-fixtures.sh`) the run
passes with three switches of `MODALCLI`: `/nomodal` (no `ShowModal`),
`/nodeferred` and `/typedlocal`. Without `/nodeferred` the deferred
`Raise` on the local server fails: Wine hands the client an `EXCEPINFO`
whose `pfnDeferredFillIn` is the address that the function has in the
server process. Without `/typedlocal` three arrays of the local server
fail ("Arrays"). Wine also does not consult the message filter of the
server (the call during `Reject` succeeds), and `GetTypeAttr` reports 7
functions more than Windows does (33 with the 26 of the fixture), and
`GetFuncDesc(26)` fails there (`MODALCLI` stops at the first failure).
The `Release` after `Linger(400)` took 402 ms across processes and
401 ms in-process on 2026-12-18.

### The probe and its procedure

`COMPROBE.EXE outfile test [words]` has no window. Its main thread
starts a second thread before any OLE call; that thread calls
`CoInitialize`, registers an `IMessageFilter` that counts its calls and
writes a line for each (for `MessagePending`: for the first 20 and then
for every 100th), runs one test and writes a line per step, each with
the time since the start of the program and the thread id. Every
creation, `Invoke` and `Release` of a test object is made inside
`_try`/`_except`. The tests are listed at the top of
`src/fixtures/comprobe.c`.

`tools/comprobe_run.py` runs the tests on a guest through the daemon
(`PROC_EXEC`, `PROC_LIST`, `PROC_KILL`, `UI_WINDOW_TREE`, `UI_MESSAGES`,
`SYS_HEALTH`, the `FS` commands; for `m2` and `m9` also `REG_SET`,
`REG_GET`, `REG_DELETE_VALUE` and `SYS_RESET`), and copies the files
that the probe wrote to `records/comprobe/LABEL/`. One command per guest;
the daemon must answer, `make fixtures` and `make apichk` must have run:

```
mkdir -p records/comprobe
~/sw/86box/tools/vmnet.sh exec uv run --quiet --project bridge python \
    tools/comprobe_run.py --guest 10.0.9.98 --label win98se \
    setup modalcli m1 m3 m4 m5 m5b m6 m7 m8 m9 m10 m11 m6long m2 cleanup \
    > records/comprobe/win98se.log 2>&1
```

For a Windows 95 guest add `--keys VM` (a Shift key press every 150 s;
without it the guest suspends during the run), and after a start of the
guest `--wait SECONDS` (the tool then keeps trying until the daemon
answers). `m6long` takes 8 minutes; `m2` restarts Windows and then waits
for the daemon. No bridge and no test run may use the guest meanwhile.

The step `m6watch` is not in that command. It does what `m6long` does
for up to 30 minutes and gives the time by the tick count of the guest
(`SYS_HEALTH`) next to that of the host.

The steps `m12` and `m13` are not in that command either; they ran on
Windows 95 retail and Windows 98 SE after the other measurements
(labels `win95rtm-unload` and `win98se-unload`). Their tests `unload`
and `unloadfault` write the values `ThreadingModel` and `UnloadFault`
of `TESTSRV.DLL` themselves and delete them at the end. Each of the two
steps then runs `MODALSRV.EXE /unregserver` and `/regserver` and prints
the two values, which must be absent. `m12` takes up to 13 minutes of
the guest for each of its four runs.

On Windows 95 retail and Windows 98 SE the steps were run one or a few
at a time while the probe and the tool were written; `m5b`, `m6long` and
the second kill of `m11` were added after the first results. The other
five systems ran the command above as one run each, four of them at the
same time, in 1010 to 1043 s per guest. After that, `setup m6watch
cleanup` ran on Windows 95 retail, Windows 98, Windows 98 SE, Windows Me
and the Polish Windows 95 OSR2, each started for it
(`records/comprobe/LABEL-m6watch.log`). The files of all runs are in
`records/comprobe/`. The directory is not part of the repository, and
`make clean` does not remove it.

### Results

| # | Measurement | Result |
| :--- | :--- | :--- |
| M1 | `CoInitialize` on a thread that is not the main thread, as the first OLE call of the process | `S_OK`; creation and calls work for the local and the in-process server; `GetActiveObject` finds the object of a running `MODALSRV.EXE /active`, and gives `MK_E_UNAVAILABLE` (0x800401E3) without one |
| M2 | The same from `RunServices`, started while no taskbar window exists | works; `CoInitialize` took 172 to 688 ms, the local `CoCreateInstance` 0.7 to 0.8 s on the three Windows 95 systems and 1.9 to 2.6 s on the others |
| M3 | `ShowModal` blocks the call | see "A blocked call" |
| M4 | The server rejects a call | see "A rejected call" |
| M5 | `HANG16 0 12` during calls to the local server | a call that was running when the hold began, and a call made during the hold, both returned `S_OK` when the hold ended; none failed |
| M5 | The same with the in-process server | the calls were not delayed |
| M6 | The client process ends (`TerminateProcess`) with an object held, or inside a call | `MODALSRV.EXE` keeps running, and the next client gets a working object in that same process. With an object held and no next client, Windows 98, 98 SE and Me ended the server about 8 minutes after the client; Windows 95 retail and Windows 95 OSR2 did not. See "A server whose client ended" |
| M7 | The server is inside `Sleep(15000)` of another client | `Release` of the last reference and a call each returned only when the `Sleep` ended, 11 s later; the filter was not called. `CoCreateInstance` of a second client waited the same way (12 s) on Windows 95 retail and Windows 98 SE, the two systems where a client was started during the `Sleep` |
| M8 | `Crash()` in the in-process server | exception 0xC0000005 taken by `_except`; the same object and a new one work afterwards |
| M8 | `Crash()` in the local server | `Invoke` returns `RPC_E_SERVERFAULT` (0x80010105) within 25 ms; the server process keeps running and the same object answers the next call; no window appeared |
| M9 | Type information from the library that `/regserver` wrote | `GetTypeInfo` works in-process and across processes: `TKIND_DISPATCH`, 17 functions, 2 variables |
| M10 | `apichk` for 41 functions of OLE32 and OLEAUT32 | Windows 95 retail and both Windows 95 OSR2 guests: 40 present, among them `VariantChangeTypeEx`, `CoRegisterMessageFilter`, `GetActiveObject`, `CreateTypeLib`, `RegisterTypeLib` and `LoadRegTypeLib`; `CoInitializeEx` missing. Windows 98, the Polish Windows 98 SE and Windows Me: all 41 present. The English Windows 98 SE was not run |
| M11 | The server process is ended (`TerminateProcess`) during `Sleep(30000)` or `ShowModal` | `Invoke` returns 0x800706BE: 11 to 47 ms after the kill on Windows 95 retail and Windows 95 OSR2 (once, on each OSR2 guest, 1.0 s after it), 3.0 to 4.0 s after the kill on Windows 98, 98 SE and Me. Every return came 3 to 35 ms after a whole second of the call. The next call on that object gives 0x800706BA at once, `Release` returns within 20 ms, and a new object starts a new server |

#### A blocked call

While `ShowModal` of the local server waited for its box (M3):

* `MessagePending` of the filter is called only while a message waits in
  the queue of the calling thread. With an empty queue the filter was
  not called once during a call of 12 s.
* A message posted to the thread (`PostThreadMessage`) stays in the
  queue when the filter answers `PENDINGMSG_WAITDEFPROCESS`, and the
  filter is then called again and again for the same message, 66 to 71
  times in 7 s. Its arguments were a task value for the server (the same
  in every call of a run; it was not compared with the thread id of the
  server), the time since the start of the call in milliseconds, and
  `PENDINGTYPE_TOPLEVEL`. A filter that removes the message itself is
  called once per message.
* When the filter answered `PENDINGMSG_CANCELCALL`, `Invoke` returned
  `RPC_E_CALL_CANCELED` (0x80010002) at once. The box stayed open and
  the server stayed in `ShowModal`; the next call of the client on the
  same object was answered within 84 ms (within 1 ms on Windows 98, 98
  SE and Me), and the server ended after the box was closed. Without a
  message in the queue the same filter never got the chance to cancel.
* A second thread of the client process read the caption of the box with
  `SendMessageTimeout` within 1 ms (4 ms on Windows Me) and closed the
  box with a posted `WM_COMMAND`, both while the first thread was inside
  `Invoke`.
* With the in-process server the box belongs to the calling thread
  itself, the filter is not called, and the same two actions from the
  second thread, or from another process, work.

#### A rejected call

While the server rejected calls for 3 s (M4):

* The filter of the client gets `RetryRejectedCall` with the same kind
  of task value for the server, the time since the start of the call,
  and the reject type: 2 for `SERVERCALL_RETRYLATER`, 1 for
  `SERVERCALL_REJECTED`.
* An answer of 100 makes OLE call the server again 109 to 137 ms later.
  A filter that answered 100 every time got its call through after 3.0
  to 3.1 s, with the result of the call.
* An answer of -1 ends the call: `Invoke` returns `RPC_E_CALL_REJECTED`
  (0x80010001).
* Without a filter `Invoke` returns `RPC_E_CALL_REJECTED` at once
  (within 4 ms).
* A call that ended with `RPC_E_CALL_REJECTED` did not reach the object:
  `Counter`, which grows by 1 per call, gave 1 before it and 2 after the
  time of `Reject`, on every system and in each of the five runs that
  ended so. In the run with unlimited retries the repeated call got
  through when the time of `Reject` was over, and gave 2.

#### A server whose client ended

The client ended itself with `TerminateProcess` 2.2 to 2.4 s after its
start, with one object held or inside `Sleep(20000)` (M6).
`MODALSRV.EXE` ends when its last object is released.

* On every system the server kept running for the time it was watched
  then (40 s with an object held, 60 s after a client inside a call).
  The next client, `MODALCLI`, got a working object in that same
  process, and the server still ran 10 s after that client had released
  its object.
* With an object held and no next client (`m6watch`), the server ended
  by itself on Windows 98, Windows 98 SE and Windows Me: between 475.2
  and 477.2 s, 473.4 and 475.4 s, and 476.2 and 478.2 s after the
  client, by the tick count of the guest. On Windows 95 retail and on
  the Polish Windows 95 OSR2 it still ran after 30 minutes.
* `m6long`, which takes its 8 minutes from the host clock, found the
  server at their end on every system but Windows Me, where it ended in
  the 10 s after them. The tick counts in the files of the steps before
  and after it put the last check of these runs at about 475 s of the
  guest after the client on Windows 98, 452 s on the Polish Windows
  98 SE and 478 s on Windows Me: the guests were behind the host clock
  then, and the three runs agree with `m6watch`. The run on the English
  Windows 98 SE, the first of all, left no tick count; whether it agrees
  is not known.

What ended the server was not measured. It ended on Windows 98, 98 SE
and Me; M10 found `CoInitializeEx` in the OLE32 of Windows 98, the
Polish Windows 98 SE and Windows Me, and not in that of the Windows 95
systems. A server that ends with its last object ends when OLE releases
the references of a client that is gone. The result fits such a release
by the newer OLE, and no more is known.

#### `_try` and `_except` of Open Watcom

`wcc386` compiles `_try`/`_except` (and the spelling `__try`) in C with
the flags of the project, and `cppcheck` accepts both. A function with
`_try` keeps its own variables in memory, but its entry code saves only
the registers that its own code changes, and after an exception that its
`_except` block took, only EBP and ESP have their values again. The
caller then finds other values in the registers that the function was to
keep. In the first run of M8 the caller of the guarded `Invoke` held a
pointer in ESI, and the line it wrote after the exception had an empty
text in place of the label.

The remedy that the probe uses, checked in the listing and by M8 on
every guest: every function with `_try` calls `seh_regs()`, an inline
function of one `NOP` that is declared with `#pragma aux seh_regs =
"nop" modify [ebx ecx edx esi edi]`. The function then saves these
registers on entry and restores them on return, however it is called.
The keyword `__saveregs` does not do this: on a 32-bit target it adds
only a save of GS. Declaring the function itself with `#pragma aux NAME
modify [...]` works too, but only for callers that see the declaration
and call the function by name.

#### Stock classes

Read from the registry, no object created. "yes" is a registered class
whose CLSID key has a `TypeLib` value:

| ProgID | 95 retail | 95 OSR2 | 98 | 98 SE | Me |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `InternetExplorer.Application` | no | yes, `iexplore.exe` | yes, `Explorer.exe` | yes, `iexplore.exe` | yes, `iexplore.exe` |
| `Shell.Application` | no | no | yes, `SHDOCVW.DLL` | yes, `SHDOC401.DLL` | yes, `SHELL32.DLL` |
| `Scripting.FileSystemObject`, `Scripting.Dictionary`, `WScript.Shell` | no | no | yes | yes | yes |
| `htmlfile` | no | registered, no `TypeLib` value | the same | the same | the same |

`Wordpad.Document.1` and `Paint.Picture` are local servers without a
`TypeLib` value on every system, and so is `SoundRec` except on the
English Windows 95 OSR2, where it is not registered. `Word.Basic`,
`Word.Application`, `Excel.Application` and `MSGraph.Application` are
registered nowhere. The two guests of Windows 95 OSR2 agree in the
table, and so do the two of Windows 98 SE.

What the type information of `Scripting.Dictionary`,
`Scripting.FileSystemObject`, `WScript.Shell` and `Shell.Application`
says on Windows 98 SE is in "`COM_MEMBERS`".

#### The unload of an in-process server (M12, M13)

Measured after the rows of the table, on Windows 95 retail and Windows
98 SE only, with the tests `unload` and `unloadfault` of the probe
(steps `m12` and `m13`). On both systems `MoveFileA` failed with error 5
for the file of `TESTSRV.DLL` while the DLL was loaded. For each moment
named below the probe wrote whether `GetModuleHandleA` found the DLL and
whether `MoveFileA` renamed its file; the two agreed in every line.

M12: the probe wrote a `ThreadingModel`, created the object, released
it, and called `CoFreeUnusedLibraries` 0, 1, 5 and 30 s after the
release and then once a minute. Between the calls its thread waited for
messages and dispatched them; none arrived in any run.

| System | `ThreadingModel` | The object ran on | The DLL was unloaded |
| :--- | :--- | :--- | :--- |
| Windows 95 retail | none, `Apartment`, `Both`, `Free` | the thread that created it | by the first call |
| Windows 98 SE | none, `Apartment` | the thread that created it | by the first call |
| Windows 98 SE | `Both` | the thread that created it | by the call 660 s after the release; the 14 calls up to 600 s after it left the DLL loaded |
| Windows 98 SE | `Free` | another thread of the process | as with `Both` |

In the two delayed runs the DLL was still loaded right before the call
after which it was unloaded.

M13: the probe wrote `UnloadFault`, created and released the object and
called `CoFreeUnusedLibraries` inside `_try`/`_except`. It then deleted
the value, and the main thread called `GetModuleHandleA`, loaded and
freed `LZ32.DLL` and started a thread. The thread that had made the
first call then made a second call, created and released one more
object (the DLL reads the value then, so the fault was off from there),
made a third call, and created an object of the local server.

| Fault in | System | Result |
| :--- | :--- | :--- |
| `DllCanUnloadNow` | both | the first call raised 0xC0000005, which the `_except` block took; the DLL stayed loaded. The main thread loaded and freed `LZ32.DLL` and its thread ran. The later object of the DLL and the object of the local server worked |
| `DllCanUnloadNow` | Windows 95 retail | the second call raised the exception again; the third call, with the fault off, unloaded the DLL |
| `DllCanUnloadNow` | Windows 98 SE | the second call returned without an exception. The fault was still on, and a call of `DllCanUnloadNow` would have raised it. The third call, with the fault off, left the DLL loaded as well |
| `DllMain`, `DLL_PROCESS_DETACH` | both | the exception did not reach the `_except` block around the call. The filter that the probe had set with `SetUnhandledExceptionFilter` was called on the calling thread, with 0xC0000005 at an address inside `TESTSRV.DLL`, and the probe ended its process there |

Under Wine 11.23 the first call returned without an exception for the
fault in `DllMain`, and the DLL was unloaded.

#### Not measured

* A guest that waits at a logon box. Windows 95 retail and Windows 98 SE
  log on without one, the other guests were not checked for one, and M2
  shows only that the calls work before the shell runs.
  `GetActiveObject` of a registered object was not run from
  `RunServices`.
* M4: whether a dialog of OLE appears during the retries. The window
  list was read once, 6 s after the start of each run, which is after
  the call had ended; it had no dialog but, on the Polish Windows 95,
  the Welcome box of Windows.
* M6 inside a call: the call was `Sleep(20000)`, the next client came
  after it had ended, and the server was watched for 60 s only.
* M6: `m6watch` on the English Windows 95 OSR2 and the Polish Windows 98
  SE; a client that had lived longer than these 2.4 s when it ended; a
  server that does not end with its last object.
* M11: a kill at a moment that is not close to a whole second of the
  call. The kills came 2 s and 4 s into the call.
* M11: what the box of `ShowModal` does on the screen after its process
  was ended; the window tree had no such box 1 s later.
* A local server that never returns and is not ended, and an in-process
  call that never returns.
* What the type information of a stock class says; M9 read the registry
  only.
* M12 and M13 on the other five systems, and on a Windows 95 with
  DCOM95.
* M12: whether the 10 minutes count from the release or from the first
  call; the first call came within 20 ms of the release. A server with
  objects in more than one apartment.
* M13: which code passes the exception of `DllMain` to the filter.
  `TESTSRV.DLL` is built with Open Watcom, whose run-time library calls
  `DllMain`; a DLL of another compiler was not tried. What a process can
  do after its filter has returned was not tried either: the probe ends
  the process in the filter, as the daemon does.
* An exception in `DllGetClassObject` or in the class factory, which OLE
  calls inside `CoCreateInstance`.

## Phase 3 checks (2026-12-16)

This section records the checks made during the work on the `COM`
commands. Both guests of the minimal test set ran the debug build with
`tests/guest/MCP9X.INI`.

### A new connection closed before its `SYS_HELLO` was read

Found in the first run of `tests/live` with the tests of the `COM`
commands on Windows 95 retail: 125 passed, 1 skipped, and the fixture of
one test (`test_wrong_version_closes_without_an_answer`) ended in an
error, because the daemon closed its new connection without an answer
to `SYS_HELLO`. The run of the same build on Windows 98 SE had no error
(126 passed, 1 skipped).

The cause is the handshake limit in `src/daemon/net.c`. The `COM`
commands did not change that code: the commit of 2026-12-11 has the
same comparison. The net thread reads the tick count once in a pass,
before it accepts connections, and `conn_accept()` reads it again for
the time of the accept. `check_deadlines()` of the same pass compared
the difference of the two with `HANDSHAKE_MS` (10 s) as an unsigned
value. When the tick count had changed between the two reads, the
difference was below zero, which as an unsigned value is above the
limit, and the connection was dropped. In the build of the last row of
the table the comparison is signed.

A script on the host, not part of the repository, opened connections
one after another, sent one `SYS_HELLO` on each and counted the
connections that the daemon closed without an answer:

| Run | Closed without an answer |
| :--- | :--- |
| Windows 95 retail, unsigned comparison, 4000 connections in 8 s | 2 |
| Wine, unsigned comparison, 3000 connections | 0 |
| Windows 95 retail, signed comparison, 20000 connections in 39 s | 0 |

`test_every_connection_of_a_long_series_is_answered` in
`tests/live/test_sys.py` opens 3000 connections in the same way. At the
rate of the single measurement, 2 of 4000, about one run of 3000 in
five has no closed connection with the unsigned comparison. One passing
run of the test on Windows 95 retail is therefore weaker evidence than
the 20000 connections of the table. Under Wine the one run of 3000
connections with the unsigned comparison had no closed connection;
whether the fault occurs there at all was not measured. With the signed
comparison the test passed in its two runs on each guest. The rate on
the other systems was not measured.

### The age of the pulse stamp

Found by reading the code after the fault of the handshake limit; no
run showed it. `pulse_age()` in `src/daemon/jobs.c` returned
`GetTickCount() - s_pulse_stamp`, and both builds read the stamp after
the call (`call GetTickCount`, then `sub eax, s_pulse_stamp`). A stamp
that the pulse thread wrote between the call and the subtraction can be
later than the tick count of the call. The age is then below zero,
which as an unsigned value is above `UI_STALL_MS`. With such an age the
net thread logs a stall, sends `EVT_UI_STALL` to a session that asked
for the event, and answers `E_UI_STALLED` to the requests of that pass
that would wait for `Win16Mutex` (those of every worker but `io`, and
`FS_DRIVES`) and to the jobs of those workers whose deadline passes in
it. `SYS_HEALTH` calls the function on its own and would report
`HEALTH_UI_STALLED` with that age. The function now reads the stamp
into a variable before the call; both builds have
`mov ebx, s_pulse_stamp` before `call GetTickCount` and `sub eax, ebx`
after it.

### The restart limit of the supervisor

Found by reading `src/daemon/super.c` when the measurement M13 showed
that an in-process server can end the worker. The supervisor compared
`restarts`, the count of all restarts since its start, with
`MaxRestarts` (20 unless `MCP9X.INI` sets it): after the 20th restart it
started no worker, however long each worker had served. A guest whose
worker ended 21 times, days apart, would accept no connection until
Windows was restarted or the daemon was started by hand. No test showed
it: the daemon of the test guests and of the Wine run has
`MaxRestarts=1000`.

With the change the supervisor counts the workers that end one after
another. A worker whose `net` thread has run for 60 s starts the count
again, and its own end is the first of the count. The supervisor stops
when the count is above `MaxRestarts`. `restarts` of `SYS_HEALTH`
counts every restart as before; `docs/PROTOCOL.md`, `SYS_RESET`, uses
it to tell the daemon of the next run of Windows from the one that was
asked to restart.

Checked under Wine with `MaxRestarts=2`; `DBG_EXIT` ended each worker:

| Run | Result |
| :--- | :--- |
| three ends, one right after the other | a login succeeded after the first two (`restarts` 1 and 2); none succeeded in the 15 s after the third |
| two ends, 66 s of `SYS_HEALTH` requests, three ends | a login succeeded after the ends 1 to 4 (`restarts` 1 to 4); none succeeded in the 15 s after the fifth |

No test of the suite covers the limit: it is read when the supervisor
starts, and the suite runs against a daemon that is started before it.

### The log lines of an unhandled exception

The worker writes an unhandled exception to the log before it ends
(`on_fault()` in `src/daemon/worker.c`): the code, the address and the
file of the module at that address. M13 showed that an exception of an
in-process server can reach that filter. Without the lines the log had
nothing about the exception, and only `last_exit` 81 of `SYS_HEALTH`
showed it. The lines after `DBG_CRASH` on Windows 95 retail, with the
start of the next worker:

```
3122842 worker: unhandled exception 0xC0000005
3122842 worker: at the address 0x00403B71
3122842 worker: the module there is C:\MCP9X\MCP9XD.EXE
3123878 worker: start
```

The restart test of `tests/live/test_sys.py` looks for the lines with
the path of the daemon after `DBG_CRASH`. The filter runs on the thread
of the exception, so `log_flush()` has a lock of its own against a
flush by the `io` thread at the same time. After a stack overflow the
worker ends without the lines; no test raises one.

### The `com` thread, handles and the release of objects

The daemon has the `com` thread (`src/daemon/com.c`), the handle table,
and `COM_CREATE`, `COM_GET_ACTIVE` and `COM_RELEASE`. The tests of
`tests/live/test_com.py` send these commands as frames. Their fixture
copies `MODALSRV.EXE` and `TESTSRV.DLL` to the guest, registers both
classes with `MODALSRV.EXE /regserver`, and at the end runs
`/unregserver` and deletes the files. What the tests check:

* An object of the in-process server is made from the ProgID, from the
  CLSID and from the CLSID in lower case. An object of the local server
  is made from the ProgID, with the context 0 and with `COM_CTX_LOCAL`.
  The process of `MODALSRV.EXE` is in `PROC_LIST` while its object is
  held and gone after the release. Two objects of the class are in one
  process.
* Every object gets its own handle, and an object made after a release
  does not get the value of the released handle. A value near a handle,
  the handle of another session and the handle of an earlier worker
  process (`DBG_EXIT`, then a session with the next worker) give
  `E_BAD_ARGS`.
* When a session that holds objects is replaced or closed, the process
  of the local server ends, and the next session gets objects. The
  handles of the replaced session give `E_BAD_ARGS` in the next one,
  and `HEALTH_COM_BUSY` is clear there once the server process is gone.
* A class that is not registered gives `E_HRESULT` with
  `COM_STEP_CLASS` for a ProgID and with `COM_STEP_CREATE` for a CLSID.
  A class asked for in a context that it is not registered for gives
  `COM_STEP_CREATE`. Requests that are not valid give `E_BAD_ARGS`.
* `COM_GET_ACTIVE` gives `MK_E_UNAVAILABLE` (0x800401E3) without an
  active object and a handle with `MODALSRV.EXE /active` running.
* After the release of the last object of `TESTSRV.DLL` the file can be
  renamed (`FS_MOVE`), and the next `COM_CREATE` loads it again. On
  Windows 95 retail and Windows 98 SE the rename failed while an object
  was held, and it failed after the release of the first of two
  objects. Without `CAP_WIN9X`, which is the case under Wine, the test
  checks only the rename after the last release.
* The tests of the unload while the session holds another object, and
  of a server that raises an exception at its unload, are described in
  "The unload of in-process servers by the worker" below.

No test of this section lets a deadline pass or runs during a stall.
Those tests are described in "The deadlines of COM requests and the
late result" below.

| System | `tests/live`, all tests | `tests/live/test_com.py` |
| :--- | :--- | :--- |
| Windows 95 retail | 132 passed, 2 skipped, 93 s | 44 passed, 1 skipped |
| Windows 98 SE | 132 passed, 2 skipped, 89 s | 44 passed, 1 skipped |
| Wine (`make smoke`) | 121 passed, 13 skipped, 62 s | 43 passed, 2 skipped |

One skipped test on the guests needs a daemon without the write class
`procmem`, the other one the option `--long-tests`. A run with that
option on 2026-12-18, with the tests and the daemon of this state of the
tree, gave 133 passed and 1 skipped on both guests, in 94 s on Windows
95 retail and in 819 s on Windows 98 SE. Under Wine `test_com.py` skips
the long test and the test with `UnloadFault` 2.

### A session end that the `com` thread did not handle

Found by reading the loop of the `com` thread before its first commit,
and then reproduced under Wine. The queue event of the `com` worker is
set for a job, for the end of a session and for the stop of the worker,
and `jobs_wait()` takes the signal of the event when it finds the queue
empty. The loop read the count of the ended sessions before it called
`jobs_wait()`. An end that
was counted between the two was not handled, and its signal was gone:
the thread waited, `HEALTH_COM_BUSY` stayed set, and the COM requests
of the next session were answered `E_BUSY` until another session
ended, a window message arrived for the thread, or the worker stopped.
The loop now reads the count after `jobs_wait()` and before the wait.

The test for it has had two forms. The first one closed the connection
of a session as soon as the release of its object was answered, 300
times. The worker then made the call that unloads the server after the
answer, so the end of the session arrived while the thread was in that
call.

| Run of the first form | Runs that failed |
| :--- | :--- |
| Wine, count read before `jobs_wait()`, 15 runs | 4 (the worker was occupied 5 s after the sessions 103, 115, 135 and 178) |
| Wine, count read after `jobs_wait()`, 30 runs | 0 |
| Wine, count read before `jobs_wait()`, the call before the answer, 15 runs | 0 |

With the call before the answer the first form did not show the fault
(third row), so the test has another form.
`test_a_session_end_during_the_unload_for_an_earlier_end_is_handled`
does the following 150 times: a session holds an object of
`TESTSRV.DLL`, the login of a second connection ends that session, the
second connection closes when its login is complete, and a third
session reads `SYS_HEALTH` until `HEALTH_COM_BUSY` is clear, for 5 s at
most.

| Run of the test | Runs that failed |
| :--- | :--- |
| Wine, count read before `jobs_wait()`, 15 runs | 15 (in the rounds 0 to 12) |
| Wine, the tree, 15 runs | 0 |
| Windows 95 retail and Windows 98 SE, count read before `jobs_wait()`, 5 runs each | 0 |
| Windows 95 retail and Windows 98 SE, the tree, 3 runs each | 0 |

On the two guests the test did not show the fault of the loop; under
Wine it showed it in every run.

### The unload of in-process servers by the worker

The worker calls `CoFreeUnusedLibraries` when the session holds no
object and the worker has released one, and once more 11 minutes after
the last such call (`unload_unused()` in `src/daemon/com.c`). It makes
the call before it answers the request that led to the release, and it
does not guard the call. The rule follows from M12 and M13. On Windows
98 SE no call of the first 10 minutes unloaded a server with the
`ThreadingModel` `Both` or `Free`, and the call 11 minutes after the
release did. An exception of `DllMain` at the unload did not reach an
`_except` block, and after an exception of `DllCanUnloadNow` that such a
block took, Windows 98 SE left the server loaded. An exception at the
unload therefore ends the worker, and the call is made only when the
worker holds no object of the session.

The tests of `tests/live/test_com.py` for it:

* The session holds an object of the local server, and makes and
  releases an object of `TESTSRV.DLL`. On Windows 95 retail and Windows
  98 SE the rename of the DLL failed then. After the release of the
  object of the local server the rename succeeds. Under Wine the test
  checks only the rename after the last release.
* With `UnloadFault` 1 and with `UnloadFault` 2 the release of the
  object of `TESTSRV.DLL` ends the worker: the request gets no response
  and its connection ends. The next worker reports one restart more and
  `last_exit` 81, the log has the line with the code of the exception
  and the line that names `TESTSRV.DLL`, and the next worker makes and
  releases an object of the class, after which the file can be renamed.
  Under Wine the test with `UnloadFault` 2 is skipped: the exception
  did not reach the process there (M13).
* A session holds an object of `TESTSRV.DLL` with `UnloadFault` 1 when
  the login of a second connection ends that session. The worker ends
  as in the test before, and the next worker serves the class. In a
  check outside the suite the second connection ended before its login
  was complete on the two guests (5 runs each), and 0.00 s after its
  login under Wine (8 runs). The test accepts both orders.
* `test_a_server_that_the_first_call_leaves_loaded_is_unloaded_by_the_second_call`
  runs only with `--long-tests`. It registers `TESTSRV.DLL` with the
  `ThreadingModel` `Both`, makes and releases one object, sends no COM
  command after that, and tries the rename every 20 s. In two runs on
  Windows 98 SE the rename failed in every try up to 651 s and 658 s
  after the release, by the tick count of the guest, and succeeded in
  the next try, at 671 s and 678 s. On Windows 95 retail the first try
  succeeded. M12 made a call every minute. In this test the worker makes
  one call at the release and one 660 s later. The test was not run
  with `Free`.

The lines of the log for one of these tests on Windows 95 retail:

```
3118418 worker: unhandled exception 0xC0000005
3118418 worker: at the address 0x00A6101C
3118418 worker: the module there is C:\WINDOWS\TEMP\MCP9XCOM\TESTSRV.DLL
3119455 worker: start
```

Not covered: an exception in the second call; the call that follows a
`COM_CREATE` or `COM_GET_ACTIVE` which failed after OLE had made the
object (the worker releases that object, and no fixture has a class
without `IDispatch`); a server that OLE unloads in a call of
`PeekMessageA`, `DispatchMessageA` or `CoUninitialize`; the systems
other than the two above. (On 2026-12-22 the tests of the unload ran
on the other five systems of the bench, except the one that needs
`--long-tests`: "The runs on the seven systems".)

#### The connection of a worker that an exception at the unload ended

Measured with a test that is not in the tree. It sent the release that
leads to the fault of `UnloadFault` 1 and wrote when the connection
ended.

| Build | System | Runs | Result |
| :--- | :--- | :--- | :--- |
| the call before the answer (the tree) | Windows 95 retail, Windows 98 SE | 3 each | the connection ended 0.01 s after the release was sent |
| the call before the answer (the tree) | Wine | 4 | the same, after 0.00 to 0.01 s |
| the answer before the call | Windows 95 retail, Windows 98 SE | 10 each | the connection ended 0.01 s after the release was sent; no answer arrived |
| the answer before the call | Wine | 15 | 4 as on the guests; in 11 the answer arrived, and in 7 of those the connection was still open 40 s later |

In each of the 7 runs the login that the test made afterwards
succeeded, which a worker that the supervisor had started answered. In
one more such run, with a wait of 8 s, `ps` on the host then listed the
supervisor and one worker process, which was 7 s old, while the
connection was open. The cause was not found. A build that answers
before the call was the first form of this code. One run of the suite
under Wine failed with it in the wait for the end of the connection;
the output of that run was not kept.

The same test showed what follows `PROC_KILL` of `MODALSRV.EXE /active`.
On the two guests the first `COM_CREATE` of the class of the local
server after the server had left `PROC_LIST` made an object (13 runs
each). Under Wine `COM_CREATE` gave 0x800706BA at `COM_STEP_CREATE` in
every try, one per second, for the 12 s of each of 4 runs.
`test_get_active_attaches_to_a_running_server` ends its server with
`Quit` through `COM_INVOKE` ("Values and `COM_INVOKE`"). When the test
fails before that call, its cleanup ends the server with `PROC_KILL`,
and the test is the last of the file for that reason: under Wine no
test could create the local server after a `PROC_KILL`.

### Values and `COM_INVOKE`

The daemon has `COM_INVOKE` (`src/daemon/com.c`), the conversion between
a `VARIANT` and the bytes of a value (`comvar.c`), and the grammar of
those bytes (`comwire.c`). `comwire.c` calls no Windows function and is
one of the modules of `make hosttest`. The checks of this section were
made on 2026-12-18.

**The vectors.** `tests/vectors/comvalues.txt` has 62 values, each as
bytes and as text, with one mark for a request and one for a response
that says whether the bytes are a valid value there. Two programs read
the file: `tests/host/test_core.c` with the functions of `comwire.c`,
and `bridge/tests/test_commsg.py` with the codec of the bridge
(`commsg.py`). Each checks for every line that the bytes are taken or
refused on each side as marked. For a side that takes them it also
checks that no shorter input is taken, that the bytes read give the
text of the line, and that the value written again gives the same
bytes. Besides one value or more of every type the file has: a `BOOL`
of 2, a `BSTR` of an odd length, a tag that the table does not have,
`MISSING` in a response and inside an array, `COERCED` and
`UNSUPPORTED` in a request, arrays of one and of two dimensions, of no
element (one dimension, two dimensions with no rows, and two with no
columns), of four levels (valid) and of five (not valid), a count that
the bytes left cannot hold, two counts whose product does not fit 32
bits, and a dimension whose last index is above 2147483647 (not valid in
a request).

**The measurement.** Before the expected values of the tests were
written, the step `values` of `tools/comprobe_run.py` made the calls
below through the daemon: on the two guests (labels `win95rtm-values`
and `win98se-values`) and under Wine 11.23 (`wine-values`). The kinds
1, 2 and 3 of `Exotic` return a `VT_UI2`, a `VT_UI4` and a `VT_I1`,
which the table of values does not have:

| `Exotic(1)`, `(2)`, `(3)` | Windows 95 retail | Windows 98 SE and Wine |
| :--- | :--- | :--- |
| in-process server | `UNSUPPORTED` with the type | `COERCED` with the type and the text `65535`, `4000000000`, `-5` |
| local server | `E_HRESULT` with `DISP_E_BADVARTYPE` (0x80020008), `COM_STEP_INVOKE` | `COERCED` as in-process |

So on Windows 95 retail the daemon got no text for these types from
`VariantChangeTypeEx`; it does not record whether the function failed
or raised an exception. `Invoke` of a local server returned
`DISP_E_BADVARTYPE` there to `MODALCLI` too ("The fixtures"). The other
calls gave the same on the two guests, from both servers, and under
Wine except where noted:

* `Exotic(4)`, a `VT_UNKNOWN` whose object has `IDispatch`: a handle,
  and `Counter` of it returns a value. `Exotic(5)`, an object with
  `IUnknown` only: `UNSUPPORTED` with the type 13. `Exotic(6)` and
  `Exotic(7)`, a
  `VT_UNKNOWN` and a `VT_DISPATCH` without an object: `DISPATCH` 0.
  `Exotic(10)`: `E_HRESULT` with `E_INVALIDARG` and no argument named.
* `Exotic(8)` and `Exotic(9)`, in-process only: `UNSUPPORTED` with the
  types 0x4003 (`VT_BYREF | VT_I4`) and 29.
* `Raise(code, text)`: `E_HRESULT` with `DISP_E_EXCEPTION`, `has_info`
  1, `code` 0, the `scode` of the argument, the source `MCP9X.TestObj`,
  the text, the help file `mcp9x.hlp` and the context 42. With
  `deferred` true the same fields came from both servers on the guests.
  Under Wine the step makes that call in-process only ("The fixtures":
  from the local server Wine gives the client the address that the
  fill-in function has in the server process, and the daemon would call
  it).
* `Raise` with the text `abc` as its `code`: `DISP_E_TYPEMISMATCH` with
  `arg` 0. `Raise(1, MISSING)`: `DISP_E_TYPEMISMATCH` with `arg` 1.
* `Crash()` in the in-process server: `RPC_E_SERVERFAULT` with `fault`
  0xC0000005. In the local server, on the guests: `RPC_E_SERVERFAULT`
  with `fault` 0. In both cases `Counter` of the same object returned a
  value in the next request. The step does not call `Crash` in the
  local server under Wine: what Wine does there was not measured (M8
  ran on the guests).
* The object of one server as the argument of `Echo` of the other: the
  result is a new handle, and `ProcessId` of it is the process of the
  object, not the process of the server that returned it.

The outputs are `win95rtm-values.log`, `win98se-values.log` and
`wine-values.log` in `records/comprobe/`, which is not part of the
repository.

**The tests** of `COM_INVOKE` in `tests/live/test_com.py` send frames,
with the values packed by `commsg.py`. Each test with a server runs
once with the local server and once with the in-process server, unless
noted:

* `Echo` returns a value of every type of the table with the bytes that
  were sent: `EMPTY`, `NULL`, `I2`, `I4`, `R4` and `R8` (an infinity and
  a NaN among them), `CY`, `DATE`, `ERROR`, `BOOL`, `UI1`, and `BSTR`
  with no character, with a character 0 inside, with characters outside
  the code page of the guest, with a surrogate that has no partner, and
  with 20000 characters. `MISSING` arrives as the `VT_ERROR`
  `DISP_E_PARAMNOTFOUND`.
* A member is called by its name, by its name in another case, by the
  id that the first response gave, as a method, as a property and with
  both flags, and with the locale 0x0409. With a name the `dispid` of
  the request is not read. A name that the object does not have gives
  `COM_STEP_NAME` with `DISP_E_UNKNOWNNAME`, an id that it does not have
  `COM_STEP_INVOKE` with `DISP_E_MEMBERNOTFOUND`.
* `Opt` reports which of its two arguments were left out, for the five
  forms of the request; this shows the order of the arguments.
* The argument that `Invoke` names as wrong has the position of the
  request, for the first and for the second argument.
* `Value` is put by value and by reference, and `LastPut` tells the
  two. A put by reference of a number is refused by the object with
  `DISP_E_TYPEMISMATCH`. A request with only `COM_PUT` or `COM_PUTREF`
  is answered with `EMPTY`. The handle of an object that was put stays
  valid, and the property returns the object under another handle.
* An object in a result gets a handle of its own (`Child`), is called
  after the release of its parent, and holds the process of the local
  server until its own release.
* An object as an argument: `Echo` returns a second handle of it, and
  both handles count on one object. `DISPATCH` 0 goes there and back. A
  value that is no handle of the session, a released handle included,
  gives `E_BAD_ARGS`.
* An object of one server as the argument of the other, as in the
  measurement (one test, both directions).
* `Raise` with and without `deferred` gives the fields of the
  `EXCEPINFO`. Without `CAP_WIN9X`, which is the case under Wine, the
  deferred call is made in-process only.
* `Crash` gives the results of the measurement, and then the same
  object and a new one can be called. The test with the local server
  is skipped without `CAP_WIN9X`.
* `Exotic(4)` to `(7)` give the results of the measurement; `Exotic(8)`
  and `(9)` are called in-process only.
* `Exotic(1)` to `(3)`: the test accepts each of the two results of
  the table above, requires that the three types give the same kind of
  result, and compares with the table for Windows 95 retail (4.0 build
  950), Windows 98 SE (4.10 build 2222) and Wine. On another system it
  requires only that the result is one of the two.
* 18 requests that are not valid give `E_BAD_ARGS`, and the object can
  be called afterwards (in-process): no flag, an unknown flag (two
  requests), a name of an odd length, a name with a character 0, a
  count of arguments above and one below the values that follow, a byte
  after the values, a value that is cut, an unknown tag, a `BOOL` of 2,
  a `BSTR` of an odd length, a tag of a response, `MISSING` inside an
  array, an array with a count that the bytes left cannot hold, 33
  arguments, and `COM_PUT` and `COM_PUTREF` without a value. Every
  proper prefix of a valid request gives `E_BAD_ARGS` too (in-process).
* A `handle` in the request that is no handle of the session gives
  `E_BAD_ARGS`: 0, a handle with another index, one with another
  generation, 0xFFFFFFFF, and a released handle (in-process).
* A request with 32 arguments reaches the object (in-process).
* The 1025th object: with 1024 handles in the session, a `Child` call
  and `COM_CREATE` give `E_TOO_LARGE`, a held object can be called, and
  after one release the next `Child` gets a handle (in-process).
* The last test of the file calls `Counter`, `ProcessId` and `Quit` of
  the active object of `MODALSRV.EXE /active`; the server ends after
  `Quit` and the release of the last handle. The cleanup of the test
  sends `PROC_KILL`, which ends the server when the test failed before
  `Quit`; after a pass the process has ended before it.

No test of this section lets a deadline pass, and none calls
`ShowModal`, `Sleep` or `Reject`; see "The deadlines of COM requests and
the late result" below.

**Not implemented in the daemon** on 2026-12-18.

* Arrays: an `ARRAY` argument that passes the grammar gave
  `E_UNSUPPORTED`, and an array in a result was sent as `UNSUPPORTED`
  with its type (0x200C for the array of `MakeArray`). One test checked
  this state. The daemon converts arrays since 2026-12-19 ("Arrays").

**Under Wine.** In the first run of the step `values` the call
`Exotic(8)` to the local server left a line in `build/wine/heap.log`
(`warn:heap:unsafe_block_from_ptr ... invalid ptr alignment`), from a
thread whose id follows the process id of `MODALSRV.EXE`, with a block
address inside the image of an EXE. The output of that run was not
kept. The value of that call is a `VT_BYREF | VT_I4` that points to a
variable of the server. `make smoke` fails on such a line, and the step
and the tests call the kinds 8 and 9 in-process only, as `MODALCLI`
does. With that, the step ran without a line (`wine-values.log`).

**The results** of 2026-12-18, with the debug build of this state of the
source:

| System | `tests/live`, all tests | `tests/live/test_com.py` |
| :--- | :--- | :--- |
| Windows 95 retail | 180 passed, 2 skipped, 99 s | 92 passed, 1 skipped |
| Windows 98 SE | 180 passed, 2 skipped, 93 s | 92 passed, 1 skipped |
| Wine (`make smoke`) | 168 passed, 14 skipped, 89 s | 90 passed, 3 skipped |

The two skipped tests on the guests are the ones of the table of the
section above. Under Wine three tests of `test_com.py` are skipped: the
one with the option `--long-tests`, the fault of M13, and `Crash` in
the local server. `make smoke` reported no Wine heap message. The host
test has 1257 checks, and the tests of the bridge (`bridge/tests`) 621.

### The COM tools of the bridge

The bridge has eight tools for the COM commands
(`bridge/src/mcp9x_bridge/tools_com.py`): `com_create`, `com_attach`,
`com_release`, `com_call`, `com_get`, `com_set`, `com_members` and
`com_result`. `comjson.py` has the JSON form of the values. The checks
of this section were made on 2026-12-18.

**What the tests run against.** `bridge/tests/fakecom.py` is the model
of the six COM commands in the fake daemon: classes, objects with
members, the table of handles, one worker, the deadline rules and the
late result. It reads and writes values with `commsg.py`; the layouts
around the values are written in it from `docs/PROTOCOL.md`, with
`struct` and the `Cursor` of `text.py` and without the other builders and
parsers of `commsg.py`. `test_tools_com.py` (83 tests) calls the tools
through the MCP server, and `test_comjson.py` (225 tests) checks the
JSON form, with the 62 vectors of `tests/vectors/comvalues.txt` among
its inputs. No tool was called against the real daemon: the daemon of
commit `504fdbe` has no `COM_MEMBERS`, no `COM_RESULT` and no deadline
rules for the COM commands.

**The handles.** The bridge keeps the handles that the open session
received and refuses every other handle without a request; the
docstring of `tools_com.py` has the rule. A request with a handle is
checked and written in one step of the event loop and is never sent a
second time (`Guest.request_once` in `runtime.py`,
`GuestClient.submit_nowait` in `client.py`), so it cannot reach a
session other than the one whose handles were checked.

**The arguments of the tools.**

* `flags` takes only the masks of the tool's kind of call: `com_call`
  takes `METHOD` or `METHOD | GET`, `com_get` takes `GET` or
  `GET | METHOD`, and `com_set` takes `PUT`, `PUTREF` or both. A call
  through `com_get` is therefore never a put.
* `com_set` takes the new value as the last element of `args`, not as an
  argument of its own. The MCP SDK (`pre_parse_json` in
  `mcp/server/mcpserver/utilities/func_metadata.py`) parses a string
  argument as JSON when the annotation of the parameter is not `str`,
  and takes the result when it is a list, an object or `null`. A text
  such as `null` or `[1, 2]` would not arrive as a text. Inside a list
  such a text arrives as a text
  (`test_a_text_that_looks_like_json_stays_a_text`).
* `reg_set_value` has such a parameter (`value: str | int | list[str]`).
  A probe against the fake daemon showed that with the type `REG_SZ` the
  texts `null`, `[1, 2]`, `["a", "b"]` and `{"a": 1}` are refused, and
  that `true`, `5` and `plain` are stored as text. The tool was not
  changed.
* A request that is answered with `E_TIMEOUT` is no tool error: the
  result is `{pending, call, hint}`, and its audit record has the status
  `E_TIMEOUT` and the detail `pending, call N`.
* A `timeout_ms` other than 0 is refused when the deadline of the
  request would exceed 600000 ms, the `MAX_TIMEOUT_MS` of
  `proto/mcp9x.def`.

**The results.** `uv run --project bridge pytest bridge/tests`: 933
passed. `ruff check bridge/` reports nothing.

**Not covered.** No test reads a late result of `COM_GET_ACTIVE` (it
shares its branch with `COM_CREATE`) or one of a command that the
bridge does not know. When the MCP client gives up a tool call while
its COM request waits, the bridge does not record the handles of the
response: the objects stay in the daemon until the session ends.

### The imports of the daemon and `uuid.lib`

Both builds import the same 191 functions, which are the 191 names of
`tools/allowed-imports.txt`. Thirteen of them were added for the `COM`
commands: seven OLE functions and `KERNEL32!RtlUnwind`, the import of
the `_except` block, with the `com` thread, and five functions of
OLEAUT32 with `COM_INVOKE` (`SysAllocStringLen`, `SysFreeString`,
`SysStringLen`, `VariantChangeTypeEx`, `VariantClear`). `apichk.exe` on
Windows 95 retail resolved all 191 on 2026-12-18
(`tools/comprobe_run.py`, step `allowed`; the result is
`tools/apichk-win95rtm.txt`).

`com.c` defines the two interface ids that it uses, and the daemon is
linked without `uuid.lib`. A test program that takes the address of
`IID_IDispatch` and is linked with `uuid`, built with the compiler
switches of the daemon, shows why: `_IID_IDispatch` is in the segment
`_TEXT`, which has 47272 bytes with that one reference and 15752 bytes
without it. The difference is the 1970 ids of 16 bytes that the link
map lists only for the program with the reference.
`tools/check_imports.py` reports 16 instructions that an 80486 does not
have in that program and none in the program without the reference.

`comvar.c` copies the numbers of the types `R4`, `R8`, `DATE` and `CY`
as bytes and names no `float` or `double` member of the `VARIANT`. A
module that takes the address of such a member refers to `_fltused_`,
and the linker adds `math387r.lib(ldcvt.c)` to the daemon. In a build
of 2026-12-18 with such a module the import gate failed the debug
build with `non-486 instruction: fcmovu`; the output of that build was
not kept. The bytes that `objdump` had decoded as that instruction were
a jump table of a `switch` in `ldcvt.c` at an address that is no
multiple of 4. The gate takes a hit as a jump table only inside a run
of aligned dwords that point into the code, so it reports a table at
such an address. The link maps of both builds have neither `math387`
nor `fltused`.

### A request whose worker has returned when its deadline is checked

The checks of this section were made on 2026-12-18. They belong to a
change of `src/daemon/jobs.c` and `net.c` that concerns every worker,
the `ui`, `io` and `exec` workers of the earlier phases too.

**What the daemon of commit `a7c7538` did.** In one pass of its loop the
`net` thread sends the responses of the jobs that the workers have
finished (`collect_done()`), then reads and answers the frames of the
connections, and then checks the deadlines (`check_deadlines()`) against
the tick count that it read when the pass began. A job that its worker
finished after the first of these steps, and whose deadline was not
later than the beginning of the pass, was answered with `E_TIMEOUT`,
and the response of the worker was dropped. `SYS_CANCEL` answered a job
that had finished and was not answered yet with `E_CANCELLED`, and
dropped the response as well. A worker read the flag `abandoned` of a
job without the lock under which the `net` thread sets it.

**What the daemon does now.** A job has three flags, `started`,
`finished` and `abandoned`, and they change under one lock. A worker
runs a job only when the job is not abandoned at that moment
(`jobs_start()`). `jobs_abandon()` tells the `net` thread whether the
job waits, runs or has finished, and `jobs_finish()` tells the worker
whether the job was abandoned. At a deadline and at a `SYS_CANCEL` the
`net` thread sends the response of a job that has finished. In every
other case a request of the `ui`, `io` and `exec` workers gets the
status that it got before. The `com` worker starts its jobs through
`jobs_start()` too; its status rules for a request at its deadline, and
the late result, are the subject of the next section.

Three more things changed with it. When the daemon has no memory for
the job of a request, a `COM` request is answered with `E_BUSY`, the
status of a `COM` request that was not run; the other requests are
answered with `E_TOO_LARGE` as before. `MAX_TIMEOUT_MS` (600000) is a
constant of `proto/mcp9x.def`, and the bridge takes it from there. The
debug build has the commands `DBG_NET_HOLD` and `DBG_JOB_NOMEM`
(`docs/PROTOCOL.md`, "Debug commands").

**The tests.** `tests/live/test_jobs.py` has 11 tests, and
`test_com.py` has one more.

* *The deadline.* One write sends 34 frames: `SYS_HEALTH`, an echo
  request (`DBG_UI_ECHO` or `DBG_IO_ECHO`) with 700 ms of work and a
  deadline of 300 ms, `DBG_NET_HOLD` of 500 ms, 29 `SYS_PING`, a second
  `DBG_NET_HOLD` of 500 ms and `SYS_HEALTH`. The `net` thread reads 32
  frames of a connection in one pass, so the second hold runs in the
  next pass. That pass begins after the deadline and before the worker
  returns, and it checks the deadlines after the worker has returned.
  The test checks the numbers of the two passes (they follow each
  other), the second `SYS_HEALTH` (one request pending, at least 800 ms
  of the guest clock after the first), and that the echo is answered
  last, with `OK` and its bytes. After that `SYS_HEALTH` reports no
  pending and no abandoned job and no busy worker.
* *`SYS_CANCEL`.* One write sends an echo request without a delay,
  `DBG_NET_HOLD` of 300 ms and the `SYS_CANCEL` of the echo. The answers
  arrive in the order hold, echo, `SYS_CANCEL`; the echo has `OK` and
  its bytes, and `found` is 1.
* *The same moment.* 24 echo requests for each of the two workers, each
  with a deadline of 300 ms and a delay of 250, 280, 300, 320 or 350 ms
  (12 of them with 300 ms). While a request waits, the test sends a
  `SYS_PING` every 5 ms, so that the `net` thread checks the deadlines
  that often. Each request gets one answer, `OK` with its bytes or
  `E_TIMEOUT`; after `OK` the daemon reports no pending job, no
  abandoned job and no busy worker at once, and after `E_TIMEOUT` when
  the worker has returned.
* *No memory.* After `DBG_JOB_NOMEM` an echo request with 1500 ms of
  work is answered with `E_TOO_LARGE`, and the next echo request of the
  same worker is answered within a second of the first. In
  `test_com.py`: after `DBG_JOB_NOMEM` the `COM_RELEASE` of a handle is
  answered with `E_BUSY`, the next `COM_RELEASE` of the handle with
  `OK`, and the one after that with `E_BAD_ARGS`.
* `DBG_NET_HOLD` refuses a request without the `u32`, with more bytes,
  and with more than 1000 ms.

`bridge/tests/test_live_suite.py` does not run `test_jobs.py` against
the fake daemon of the bridge tests, which has no such loop.

**The control build.** The tests were also run against a control build:
the source of commit `a7c7538` with the two debug commands added and
nothing else changed, built in a directory outside the repository. Of
the 12 tests, 5 failed on it and 7 passed, on Windows 95 retail, on
Windows 98 SE and under Wine alike. The answers that differ:

| Test | Control build | The build of this state of the source |
| :--- | :--- | :--- |
| the deadline, `ui` and `io` | `E_TIMEOUT`, no payload | `OK` and the bytes of the echo |
| `SYS_CANCEL`, `ui` and `io` | `E_CANCELLED`, no payload; `found` 1 | `OK` and the bytes of the echo; `found` 1 |
| `COM_RELEASE` after `DBG_JOB_NOMEM` | `E_TOO_LARGE` | `E_BUSY` |

The test of the same moment passed on both builds. Its counts in the
14 runs of 24 requests on the two builds and the three systems (7 runs
for each worker):

| Delay of the echo (deadline 300 ms) | `OK` | `E_TIMEOUT` |
| :--- | :--- | :--- |
| 250 ms, 280 ms | 3 of 3 each | 0 |
| 300 ms | 11 in 10 runs, 12 in 4 runs | 1 in 10 runs, 0 in 4 runs |
| 320 ms, 350 ms | 0 | 3 of 3 each |

**The results** with the debug build of this state of the source:

| System | `tests/live`, all tests |
| :--- | :--- |
| Windows 95 retail | 192 passed, 2 skipped, 124 s |
| Windows 98 SE | 192 passed, 2 skipped, 130 s |
| Wine (`tools/headless.sh tools/wine-smoke.sh`) | 180 passed, 14 skipped, 108 s |

The skipped tests are the same as in the section "Values and
`COM_INVOKE`".
On Windows 95 retail the run was made twice. The first one was started
together with `tools/deploy.py`, which may still have been at work on
the guest; it gave 192 passed and 2 skipped in 122 s as well. The Wine
run reported no heap message. Both guests reached the screen "It's now
safe to turn off your computer" at the first `vmctl.py VM shutdown`.
`make hosttest` has 1257 checks, and `bridge/tests` 933 tests; both
passed, as did `make check-proto`, `make cppcheck`, `make analyze` and
`make lint`.

### The deadlines of COM requests and the late result

The checks of this section were made on 2026-12-18. The daemon has the
rules of `docs/PROTOCOL.md`, COM, "Deadlines and the late result", the
command `COM_RESULT`, and the message filter of "What a call can wait
for".

**What the daemon does.**

* *The status.* At a deadline and at a `SYS_CANCEL` the `net` thread
  asks `jobs_abandon()` whether the job waits, runs or has finished. A
  COM job that runs is answered with `E_TIMEOUT`. One that waits is
  answered with `E_BUSY`, with `E_UI_STALLED` during a stall, or with
  `E_CANCELLED` after a `SYS_CANCEL`, and the `com` thread does not run
  it (`abandon_status()` in `net.c`). The other workers answer as
  before.
* *The occupation.* A COM job that was answered while it ran occupies
  the worker (`E_BUSY` for every COM command, `HEALTH_COM_BUSY`) until
  the `com` thread has kept or dropped its response and has released
  the objects that this takes (`jobs_com_settled()`). A COM job that was
  answered while it waited occupies nobody: the requests behind it wait
  for their own deadlines.
* *The late result* is the job itself. The `com` thread takes a
  reference of its own before `jobs_finish()` and keeps the job when
  that function reports that the request was answered already. Nothing
  is copied, so keeping a result needs no memory. `COM_RESULT` copies
  status and payload of that job into its response.
* *The handles.* An entry of the handle table that a job made belongs
  to the response of that job (`E_NEW`). When the response answers the
  request, the entry becomes a handle of the session (`E_LIVE`). When
  the response becomes the late result, the entry gets the state
  `E_LATE`, in which no command finds it, and the first `COM_RESULT`
  whose own response answers its request makes it a handle. A late
  result that is replaced, or whose session ends, takes its `E_LATE`
  entries with it.
* *`SYS_HEALTH`* reads the occupation before `HEALTH_COM_RESULT`. The
  `com` thread sets the result bit before it ends the occupation, so
  no report shows a free worker without the result of the call that
  occupied it.
* *The message filter.* The `com` thread registers an `IMessageFilter`
  with `CoRegisterMessageFilter`. `RetryRejectedCall` answers 100 for
  `SERVERCALL_RETRYLATER` while the handler of a job runs, the next
  call would come before the deadline of the job, and nobody has
  answered its request (`jobs_answered()`); otherwise it answers -1.
  `MessagePending` answers `PENDINGMSG_WAITDEFPROCESS` and
  `HandleInComingCall` `SERVERCALL_ISHANDLED`, which is what OLE does
  without a filter. `apichk.exe` found `CoRegisterMessageFilter` and
  the other 191 entries of `tools/allowed-imports.txt` on Windows 95
  retail (`tools/apichk-win95rtm.txt`).

**Measured before the tests were written**, with the debug build of the
daemon on Windows 95 retail and Windows 98 SE. The two systems agree
except in the times.

A release toward a server that rejects calls (`Reject(3000)` of the
local server, `SERVERCALL_RETRYLATER`):

| Request | Windows 95 retail | Windows 98 SE |
| :--- | :--- | :--- |
| `COM_RELEASE` of a second object of the server, deadline 20 s | `OK` after 5 ms | `OK` after 2 ms |
| the same with a deadline of 800 ms | `OK` after 5 ms, no late result | `OK` after 2 ms, no late result |
| `COM_RELEASE` of the only object of the server | `OK` after 12 ms | `OK` after 5 ms |
| the session ends with two objects held | the worker was free at the first `SYS_HEALTH` of the next session | the same |

In the first two rows the server ended when its other object was
released after the 3 s; in the last two no server process was left
within 10 s. So each release arrived, and none waited for the end of
the rejection. The filter decides only about calls that the handler of
a job makes; the releases that the `com` thread makes outside a handler
were not rejected in these runs. The test of this case measures when
the server ends (below).

The worker of the daemon ends by an exception (`DBG_CRASH`) while it is
the client of the local server (PLAN.md, section 10, item 9; M6 had a
test program as the client):

| | Windows 95 retail | Windows 98 SE |
| :--- | :--- | :--- |
| The next worker answers | 1.5 s after the connection ended, `last_exit` 81 | the same |
| The server process, with one object held by the ended worker | runs on | runs on |
| The same, the worker ended 0.5 s into `Sleep(8000)` | runs on | runs on |
| `COM_CREATE` of the next worker | `OK`; `ProcessId` of the object is that process, its `Counter` gives 1 | the same |
| The server 10 s after the release of that object | still runs | still runs |

The server was ended with `PROC_KILL` after each run. How long it runs
without that was not watched again (M6: about 8 minutes on Windows 98
SE, more than 30 minutes on Windows 95 retail).

**The tests** are in `tests/live/test_com.py`, 33 of them, in the
sections "deadlines and the late result" and "what a call can wait
for". A call that is to outlast its deadline takes 1 s or more and has
a deadline of 200 ms, unless stated otherwise. After each `E_TIMEOUT`
the tests read `SYS_HEALTH` until `HEALTH_COM_BUSY` is clear, and
require `HEALTH_COM_RESULT` in the first report without it.

* *A dialog* (both servers): `ShowModal` with a deadline of 1.5 s gets
  `E_TIMEOUT`. While the box is open, `SYS_HEALTH` has `HEALTH_COM_BUSY`
  and not `HEALTH_COM_RESULT`, and `COM_INVOKE`, `COM_RELEASE`,
  `COM_CREATE`, `COM_GET_ACTIVE` and `COM_RESULT` get `E_BUSY`. The test
  finds the box with `UI_WINDOW_TREE` (class `#32770`, caption
  `MODALSRV`) and posts the `WM_COMMAND` of its OK button with
  `UI_MESSAGES`. `COM_RESULT` then returns `COM_RES_THIS` with `OK` and
  the value 1; the counter of the object shows that no refused request
  ran; a second `COM_RESULT`, with the id of the request and with 0,
  returns the same bytes, and with another id `COM_RES_OTHER`. With the
  in-process server the box belongs to the `com` thread of the daemon.
* *The same moment* (both servers): 16 calls of `Child(ms)` with a
  deadline of 300 ms and `ms` of 250, 280, 300 (8 calls), 320 and 350,
  with a `SYS_PING` every 5 ms. Each request gets one answer. After `OK`
  the worker is free and the request has no late result; after
  `E_TIMEOUT` the late result has the response. Either way the session
  gets one handle, and `Counter` of that object gives 1.
* *A call that returned before the deadline check* (debug build): the
  frames of the test of that name in `test_jobs.py`, with `Child(700)`
  and a deadline of 300 ms. The request is answered with `OK` and the
  handle, and it has no late result.
* *`SYS_CANCEL`* (both servers): of a request that waits behind
  `Sleep(3000)`: `E_CANCELLED`, and the counter shows that it never ran.
  Of the `Sleep` in progress: `E_TIMEOUT`, `found` 1, and the late
  result has its `OK`.
* *A request that waits until its deadline* (both servers): `Counter`
  with a deadline of 300 ms behind `Sleep(1500)` gets `E_BUSY` and is
  not run. `SYS_HEALTH` has no `HEALTH_COM_BUSY` then, and a third
  request is taken and answered after the `Sleep`.
* *A ui stall* (debug build, `DBG_PULSE_HOLD` of 5 s): a `Sleep(3000)`
  in progress at its deadline gets `E_TIMEOUT`; the request behind it
  gets `E_UI_STALLED` and is not run; a new `COM_INVOKE` and a
  `COM_RESULT` get `E_UI_STALLED`, also after the call has returned
  inside the stall. After the stall `COM_RESULT` returns the result.
* *An object in a late result* (both servers): the handle of a late
  `Child(1000)` works after `COM_RESULT`, a second `COM_RESULT` returns
  the same handle, and the local server runs as long as that object is
  held.
* *Before `COM_RESULT`* (in-process): with 1023 of the 1024 entries of
  the table in use, the test computes the handle that the object of a
  late `Child(1000)` gets (the freed entry, its generation plus 1). A
  `COM_INVOKE` and a `COM_RELEASE` with that handle get `E_BAD_ARGS`,
  and a further `Child` gets `E_TOO_LARGE`. After `COM_RESULT` the
  handle is the computed one, and `Counter` of the object gives 1.
* *A result that is replaced unread*: a late `Child(1000)` of the local
  server, then a late `Sleep(1000)` without a `COM_RESULT` between
  them. `SYS_HEALTH` has both bits while the second call runs. After
  the release of the parent no server process is left: the object that
  no response had named was released with its result.
* *The end of a session*: with an unread late result that has an
  object, and during `Child(3000)`. In the second case the next
  session gets `E_BUSY` for `COM_RESULT` until the call has returned.
  In both the next session has no late result, and no server process is
  left.
* *`COM_RELEASE` and `COM_CREATE`*: the release of an in-process object
  that sleeps 1 s in its last `Release` (`Linger`) gets `E_TIMEOUT`,
  the late result is an empty `OK`, and the handle is none any more.
  The creation of the local server with a deadline of 50 ms and a
  `SYS_PING` every 5 ms is answered with the handle or with `E_TIMEOUT`;
  then the late result has the handle. A creation that the `com` thread
  had not taken within the 50 ms gets `E_BUSY`, leaves no server
  process, and is sent again, up to five times.
* *`COM_RESULT`*: a session starts without a late result; a request of
  0, 1, 3 or 5 bytes gets `E_BAD_ARGS`.
* *A server that rejects calls* (Windows 9x): after `Reject(1500)` a
  `Counter` with a deadline of 20 s returns 2, at least 1.4 s later.
  After `Reject(4000)` a `Counter` with a deadline of 1.5 s ends with
  `RPC_E_CALL_REJECTED` at the step `COM_STEP_NAME`, as the answer or
  as the late result, between 1.2 and 2.5 s after it was sent; the next
  `Counter` returns 2. After a `SYS_CANCEL` 0.7 s into `Reject(6000)`
  the late result has `RPC_E_CALL_REJECTED` less than 3 s after the
  request was sent. When the session ends 0.7 s into `Reject(8000)`
  with a `Counter` that has a deadline of 20 s, the worker is free less
  than 4 s after the `Counter` was sent, the next session has no late
  result, and no server process is left after less than 6 s. With mode
  1 (`SERVERCALL_REJECTED`) the call fails within 1 s although its
  deadline is 20 s away. `COM_RELEASE` of a second object and of the
  last object during `Reject(8000)` are answered with `OK` within
  1.5 s, and no server process is left less than 5 s after the
  `Reject`: the server ends while it rejects calls.
* *`HANG16.EXE 2 8`* (Windows 9x): a `Sleep(4000)` to the local server
  with a deadline of 6 s gets `E_TIMEOUT` with `FLAG_UI_STALLED`; a new
  `COM_INVOKE` and a `COM_RESULT` get `E_UI_STALLED`; after the hold the
  late result has `OK`.
* *A server that is ended* (Windows 9x): `PROC_KILL` of the server
  during `Sleep(20000)`. The late result is `E_HRESULT` with 0x800706BE
  at the step `COM_STEP_INVOKE`, the next call through the handle gives
  0x800706BA at `COM_STEP_NAME`, and `COM_RELEASE` gives `OK`. No server
  process is left then, and a new object starts one.
* *A worker that ends* (Windows 9x, debug build): the two cases of the
  table above, with `Sleep(4000)`.

The fixture of the tests copies `HANG16.EXE` to the guest as well.
`bridge/tests/test_live_suite.py` does not run `test_com.py` against
the fake daemon.

**The results** with the debug build of this state of the source:

| System | `tests/live`, all tests |
| :--- | :--- |
| Windows 95 retail | 225 passed, 2 skipped, 202 s |
| Windows 98 SE | 225 passed, 2 skipped, 197 s |
| Wine (`tools/headless.sh tools/wine-smoke.sh`), debug build | 203 passed, 24 skipped, 167 s |
| Wine, release build | 177 passed, 50 skipped, 121 s |

The two tests skipped on the guests are those of the earlier sections.
Under Wine the 10 tests marked "Windows 9x" above are skipped as well:
Wine does not ask the message filter of the server, has no
`Win16Mutex`, and could not create the class of a server for a time
after `PROC_KILL` had ended one. Neither Wine run reported a heap
message. Both guests reached the screen "It's now safe to turn off your
computer" at the first `vmctl.py VM shutdown`.

`make hosttest` has 1257 checks and `bridge/tests` 933 tests; both
passed, as did `make check-proto`, `make cppcheck`, `make analyze` and
`make fixsmoke`. They ran before the last changes of the step, which
are in `tests/live/test_com.py`, in the documents and in the wording of
one comment of `com.c`; `make lint` ran after them. The programs built
from the final source differ from the tested ones in two bytes, which
are in the time stamp of the file header.

These are the numbers of the last of four runs on the guests. The first,
with one test fewer, had no failure. The second had the two failures of
"The first COM request of a session" below, on Windows 95 retail, and
the third the failure of "The process id of a new server", on Windows 98
SE; all other tests passed in them. The fixture and the test were
changed after those runs, the daemon was not.

How the calls at the deadline ended, in the 16 calls of the last run:

| `Child(ms)`, deadline 300 ms | Windows 95 retail | Windows 98 SE | Wine |
| :--- | :--- | :--- | :--- |
| 250 and 280 ms, either server | `OK` | `OK` | `OK` |
| 300 ms, local server | 7 `OK`, 1 `E_TIMEOUT` | 6 `OK`, 2 `E_TIMEOUT` | 5 `OK`, 3 `E_TIMEOUT` |
| 300 ms, in-process server | 8 `OK` | 8 `OK` | 7 `OK`, 1 `E_TIMEOUT` |
| 320 and 350 ms, either server | `E_TIMEOUT` | `E_TIMEOUT` | `E_TIMEOUT` |

In the earlier runs 3 to 8 of the 8 calls of 300 ms ended with `OK`,
and the others as in the table.

What the tests with two outcomes printed, the same in each run that
had the test:

* The `Counter` that was rejected until its deadline of 1.5 s ended
  before the deadline on both guests: its `RPC_E_CALL_REJECTED` was the
  answer to the request, not a late result.
* The creation with a deadline of 50 ms was answered with the handle on
  both guests: the server had started within the deadline. Under Wine
  it was answered with `E_TIMEOUT`, and the late result had the handle.
  No creation got `E_BUSY`.
* After the two releases during `Reject(8000)` no server process was
  left 15 to 17 ms after the `Reject` on Windows 95 retail and 8 to
  9 ms after it on Windows 98 SE.

(Since commit `97ba69a` of 2026-12-22 the tests add these outcomes to
the summary of a run and print nothing. A rejection that is the answer
to the request does not show that it came before the deadline, and an
answer with the handle does not show that the server had started
within the deadline: "What the tests saw".)

**The first COM request of a session.** In one run of the tests on
Windows 95 retail two tests failed at their first request: `COM_CREATE`
was answered with `E_BUSY` in
`test_a_session_end_during_the_unload_for_an_earlier_end_is_handled` and
in `test_a_late_result_that_is_replaced_unread_releases_its_object`.
Each request was the first of a session of the fixture `com`, which
follows the sessions of the test before it within milliseconds: in the
log of the daemon the session of the first failure was opened 5 ms after
the session before it and 9 ms after the one before that, 0.5 s after a
worker had started. The `com` worker is occupied from the end of a
session until the `com` thread has looked at the objects of that
session, and the daemon of these runs refused every COM command for
that time; the request came within it. The tests that opened a second
session of their own repeated a request that got `E_BUSY`
(`not_busy()`); the fixture did not allow for it. For the last of the
four runs the fixture read `SYS_HEALTH` until `HEALTH_COM_BUSY` was
clear before the test got the session, and the daemon was not changed.
Both were changed later ("A COM request after the end of a session").

How often a first request is answered so was measured afterwards on
both guests, with sessions that follow each other as in the teardown of
the fixture: a session that ends (without a COM request, with one
object of the in-process server, with one such object created and
released, or with 1023 of them), with and without a session that sends
`PROC_LIST` between, then a session whose first request is `COM_CREATE`.

| | Windows 95 retail | Windows 98 SE |
| :--- | :--- | :--- |
| 224 such rounds | no `E_BUSY` | no `E_BUSY` |
| 12 rounds after the test that ends the worker at the unload, 8 after the test with the full table (the tests before the two failures) | no `E_BUSY` | no `E_BUSY` |
| The same request while `HANG16.EXE 1 3` holds `Win16Mutex`, 0.5 s into the hold, before the stall is reported | `E_BUSY` | `E_BUSY` |
| The requests later in the hold | `E_UI_STALLED` | `E_UI_STALLED` |

Only one request of each run fell into the time before the stall was
reported: during the hold a round of two logins and the request took
0.5 to 0.7 s. What delayed the `com` thread in the two failed tests is
not known.

The `Release` of an object of the in-process server is a function call
inside the worker. A session that ends with objects of the local server
was measured separately on both guests, because the worker then makes
one call into another process for each object. A session creates the
objects and ends, and the session after it sends `COM_CREATE` for the
in-process server as its first request. The session ends in one of two
ways. "Closed": its client closes the connection, opens the next one and
logs in. "Replaced": the next client logs in while the connection of the
first is open, and the daemon ends the first session at that login.
Rounds in which the first request was answered with `E_BUSY`:

| Objects of the local server | Windows 95 retail, closed | Windows 95 retail, replaced | Windows 98 SE, closed | Windows 98 SE, replaced |
| :--- | :--- | :--- | :--- | :--- |
| 1 | 0 of 10 | 0 of 10 | 0 of 10 | 0 of 10 |
| 4 | 0 of 10 | 1 of 10 | 0 of 10 | 0 of 10 |
| 16 | 0 of 10 | 4 of 10 | 0 of 10 | 1 of 10 |
| 64 | 0 of 6 | 6 of 6 | 0 of 6 | 2 of 6 |
| 256 | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 |

Times on the clock of the host. For a closed session they count from the
close, for a replaced one from the moment before the login is sent:

| | Windows 95 retail | Windows 98 SE |
| :--- | :--- | :--- |
| Request sent after a closed session, 1 to 16 objects | 10 to 22 ms | 10 to 22 ms |
| Request sent after a closed session, 64 objects | 35 to 48 ms | 43 to 49 ms |
| Request sent after a closed session, 256 objects | 38 to 60 ms | 62 to 111 ms |
| Request sent after a replaced session | 2 to 5 ms | 3 to 41 ms |
| First `SYS_HEALTH` without `HEALTH_COM_BUSY` after a refusal, 64 objects | 44 to 48 ms | 45 to 51 ms |
| The same, 256 objects | 173 to 186 ms | 141 to 173 ms |

* In every refused round the `SYS_HEALTH` that followed the refusal had
  `jobs_abandoned` 0, and no request of these rounds was answered with
  `E_TIMEOUT`: the worker was occupied by the release for the ended
  session, not by a call.
* With 64 objects and fewer, that first `SYS_HEALTH` had no
  `HEALTH_COM_BUSY` in 12 of the 14 refused rounds, so the release had
  ended before the time in the table. With 256 objects, 2 to 8 reports
  had the bit first in 12 of the 16 rounds.
* A refused request was sent again when the bit was clear, and was
  answered with `OK` in every round. After each round no `MODALSRV.EXE`
  ran.
* After a closed session the request was refused only with 256 objects.
  With 64 objects it was sent 35 to 49 ms after the close and was not
  refused.
* The measurement shows one way in which the answer of the two failed
  tests arises. It does not show that the sessions before those tests
  ended with objects of the local server, and the cause of those two
  answers stays unknown.

So the refusal after the end of a session is not limited to the idle
case of the first table. A client that logs in while the daemon holds a
session with objects of a local server, and sends a COM request at once,
gets `E_BUSY` in the share of rounds above and has to send the request
again. The bridge opens its session at the first request after a lost
connection and sends that request at once (`client.py`); it replaces a
session when the daemon has not seen the earlier connection end. That
path through the bridge was not measured. The fixture `com` waited for
a free worker after the two failures, so the last of the four runs could
not show this answer. Measured on 2026-12-18 with the daemon of the runs
above; the daemon was changed after this measurement ("A COM request
after the end of a session").

**The process id of a new server.** The test of the ended server
required that the server of the new object has another process id than
the ended one. It passed in the earlier runs on both guests and failed
in one run on Windows 98 SE: the one `MODALSRV.EXE` of `PROC_LIST` had
the id of the ended process. Measured afterwards, with a server that
`PROC_KILL` ends and a `COM_CREATE` that follows:

| | Windows 95 retail | Windows 98 SE |
| :--- | :--- | :--- |
| No `MODALSRV.EXE` in the first `PROC_LIST` after `PROC_KILL` | 16 of 16 rounds, 1 to 3 ms after the answer | 16 of 16 rounds, 2 ms after the answer |
| The new server has the id of the ended one, server idle when ended | 6 of 12 rounds | 9 of 12 rounds |
| The same, server ended inside `Sleep(20000)` | 4 of 4 rounds | 4 of 4 rounds |

`Counter` of the new object gave 1 in every round. The test now
requires that no server process is left after the release, and one
after the creation.

**Not covered.**

* `COM_GET_ACTIVE` has no test with a late result; the code that keeps
  a result does not look at the command, except for `COM_RESULT`. The
  late result of `COM_MEMBERS` has a test ("`COM_MEMBERS`").
* A `COM_CREATE` that is answered at its deadline on Windows 9x: that
  outcome of the test occurred under Wine only.
* A late result of the largest size (`max_response` minus
  `COM_RESULT_OVERHEAD`), and that limit itself against the daemon.
* A `COM_RESULT` whose own response does not answer its request: the
  handler runs for microseconds, and no test ends the session or
  cancels the request inside it.
* `MessagePending` of the filter: no test puts a window message into
  the queue of the `com` thread during a call. `HandleInComingCall`
  concerns a call that arrives for the `com` thread, as when the local
  server calls an in-process object that it got as an argument. The
  test of that case passed with the filter registered; nothing in it
  shows whether OLE asked the function.
* A call that never returns in an in-process server.
* The tests marked "Windows 9x" on the other five systems of the bench.
  (They ran on the five systems on 2026-12-22, except those that end
  the local server with `PROC_KILL`, which are skipped on Windows 98:
  "The runs on the seven systems".)

### A COM request after the end of a session

Changed and checked on 2026-12-18, after the measurement of "The first
COM request of a session" above: the daemon refused the first COM
request of a session with `E_BUSY` while it released the objects of the
session before, in up to every round when those were objects of a local
server.

**What the daemon does.**

* *The refusal.* `route()` in `net.c` refuses a COM request at once only
  while a call occupies the worker (`jobs_refuses()`: a job that was
  abandoned while it ran). `SYS_HEALTH` reports `HEALTH_COM_BUSY` as
  before, from the end of a session until the release as well
  (`jobs_worker_busy()`).
* *The order on the `com` thread.* The thread calls `com_idle()` and
  `unload_unused()` when it has taken a job from the queue and before it
  starts the job. A job that waits there has not started: at its
  deadline the `net` thread answers it with `E_BUSY` (`E_UI_STALLED`
  during a stall, `E_CANCELLED` after a `SYS_CANCEL`), and the thread
  does not run it.
* *A request that arrives with the login.* `conn_read()` handles up to
  32 frames of a connection before the loop abandons the jobs of a
  session that ended in that pass. `route()` now abandons them before it
  asks whether the worker refuses. Otherwise a COM request that arrives
  in one read with the `SYS_AUTH` that replaces a session would be
  queued behind a call of that session which still runs, while the same
  request sent after the answer to `SYS_AUTH` is refused. The order is
  the same for the other workers.

**The tests** in `tests/live/test_com.py`, five more than before (232
in `tests/live`):

| Test | What it shows |
| :--- | :--- |
| `test_the_first_request_of_a_session_waits_for_the_objects_of_the_session_before`, session closed and session replaced | A session ends with 256 objects of the local server. The `COM_CREATE` that the next session sends at once is answered with `OK`, in two rounds each, and the `SYS_HEALTH` after it has no `HEALTH_COM_BUSY` and `jobs_abandoned` 0 |
| `test_a_request_waits_while_the_release_for_an_ended_session_lasts` | The ended session held an in-process object that sleeps 2 s in its last `Release` (`Linger`). While the `COM_CREATE` of the next session has no answer, `SYS_HEALTH` has `HEALTH_COM_BUSY` and `jobs_abandoned` 0. The answer is `OK` and comes 1950 ms of the guest or more after the tick count that the test read before the session ended |
| `test_a_request_whose_deadline_passes_during_such_a_release_is_not_run` | The same with 2.5 s and a `COM_CREATE` of the local server with a deadline of 300 ms: `E_BUSY`, 300 to 1500 ms of the guest after the request, with the worker still occupied by the release. Afterwards the session has no late result and no `MODALSRV.EXE` runs |
| `test_a_request_sent_with_the_login_is_refused_while_a_call_of_the_session_before_runs` | `SYS_AUTH` and `COM_RESULT` in one write while `Child(3000)` of the replaced session runs: `E_BUSY` within 1.5 s |

The fixture `com` does not wait for a free worker any more, so the first
COM request of every test with that fixture comes milliseconds after the
end of the session before it. The three tests that repeated a request
after an `E_BUSY` for the release send it once
(`test_the_objects_of_a_replaced_session_are_released`,
`test_the_objects_of_a_closed_session_are_released`,
`test_a_late_result_ends_with_its_session`). `not_busy()` is left in
`test_a_session_that_ends_during_a_call_leaves_no_late_result`, where a
call runs.

**The five tests against the daemon from before the change**, the debug
build of the runs of the section above, which the guests still carried:

| | Windows 95 retail | Windows 98 SE | Wine |
| :--- | :--- | :--- | :--- |
| The two tests with 256 objects | failed: `E_BUSY` in round 0 | failed: `E_BUSY` in round 0 | failed: `E_BUSY` in round 0 |
| The request that waits for a release of 2 s | failed: `E_BUSY` at once | failed: `E_BUSY` at once | failed: `E_BUSY` at once |
| The request whose deadline passes | failed | failed | failed |
| The request sent with the login | passed | passed | passed |

The test of the deadline failed at the first request of its fixture
session, which that daemon refused during the release of 2 s that the
test before it had left; its own check of the time was not reached. Run
alone against that daemon under Wine, it failed at that check: the
`E_BUSY` came 0 ms of the guest after the request. The test of the
login passes with that daemon because the refusal for the end of a
session covered the case. With a control build that has the change
without the call of `reap_orphans()` in `route()` it failed under Wine:
`COM_RESULT` was answered with `OK`.

**The measurement of "The first COM request of a session" again**, with
the new daemon and the same procedure:

| | Windows 95 retail | Windows 98 SE |
| :--- | :--- | :--- |
| First request refused, 1, 4, 16, 64 and 256 objects, session closed and replaced | 0 of 80 rounds | 0 of 80 rounds |
| Answer after the end of the session, 64 objects | 49 to 57 ms | 51 to 56 ms |
| Answer after the end of the session, 256 objects | 177 to 185 ms | 144 to 161 ms |

Every first request was answered with `OK`. The times are on the clock
of the host and count as in the tables above.

**The results.**

| Check | Result |
| :--- | :--- |
| `make` | both builds, 192 imports each, `check_imports` and `check_netthread` passed |
| `make hosttest`, `make check-proto`, `make cppcheck`, `make analyze`, `make lint` | 1257 checks and 0 failed; the others without a finding |
| `uv run --project bridge pytest bridge/tests` | 935 passed |
| `make fixsmoke` under Wine | passed |
| `tests/live` on Windows 95 retail, debug build | 230 passed, 2 skipped |
| `tests/live` on Windows 98 SE, debug build | 230 passed, 2 skipped |
| `tests/live` under Wine, debug build | 208 passed, 24 skipped, no heap message |
| `tests/live` under Wine, release build | 182 passed, 50 skipped, no heap message |

One run of each; all of them were made after the last change of the
daemon, of the bridge and of the tests. Two tests were skipped on each
guest, as in the runs above.

**The bridge.** The hints for `E_BUSY` of the COM tools and the detail
of `sys_health` name the two cases apart: a call that occupies the
worker, for which a tool is refused, and the release for an ended
session, for which a tool waits. The model of the daemon in the tests of
the bridge (`bridge/tests/fakecom.py`) refused and ran a request in the
order of the daemon before the change; it has the new order, and two
tests use it (`test_a_tool_waits_while_the_daemon_releases_the_objects_of_an_ended_session`,
`test_a_tool_whose_deadline_passes_during_that_release_was_not_run`).

**Not covered.** The next section adds tests and has a list of its own.

* The two calls of the `com` thread before a job: none of the tests
  above fails without them ("The order of the release and of the
  request").
* A `Release` during the release for an ended session that waits for a
  local server which another client occupies (M7): the tests use the
  in-process object that sleeps in its `Release`.
* A request for the `ui`, `io` or `exec` worker that arrives in one read
  with the `SYS_AUTH` that replaces a session. While a job of the
  replaced session has not finished on that worker, such a request is
  now refused at once, like one sent after the login; before, it was
  queued.
* What delayed the `com` thread in the two failed tests of the section
  above is still not known. A hold of `Win16Mutex` delays the thread in
  that way ("The order of the release and of the request"); nothing
  shows that one occurred in those two runs.

### The order of the release and of the request

Measured and checked on 2026-12-18 with the daemon of the section above
(commit `5897f8f`); the daemon was not changed.

**What had no test.** The `com` thread calls `com_idle()` and
`unload_unused()` when it has taken a job and before it starts the job.
A control build without those two calls passed, under Wine, the eight
tests of the release that the section above names and the three that do
not need Windows 9x of the four below. Where a request waits for the
release in those tests, the thread begins the release when the session
ends, which is before the request arrives, and the request waits in the
queue; the two calls before the job find nothing to release. With the
control build and the login and a `COM_CREATE` in one write, the release
had ended when the request was answered in every round: 12 of 12 after a
session with 64 objects of the local server on Windows 98 SE and under
Wine, and 4 of 4 after a session with 1024 in-process objects on
Windows 98 SE.

**During a hold of `Win16Mutex`** the thread finds the request first.
`HANG16.EXE 1 4` waits 1 s and holds the mutex for 4 s. A login ended a
session within the first 0.6 s of the hold, and the next session sent a
`COM_CREATE` of the in-process server with a deadline of 20 s. Times in
ms of the guest after the answer to the `PROC_EXEC` of `HANG16.EXE`,
from `SYS_HEALTH` reports 100 ms apart:

| | Windows 95 retail | Windows 98 SE |
| :--- | :--- | :--- |
| From the arrival of the request | `HEALTH_COM_BUSY`, 1 job pending, `jobs_abandoned` 0 | the same |
| First report with the stall | 1804 to 2101 | 1911 to 2064 |
| First report without the stall (the hold has ended) | 5018 to 5045 | 5013 to 5149 |
| The ended session held no object: answer | `OK` at 5045 | `OK` at 5064 |
| It held an object that sleeps 1 s in its `Release`: answer | `OK` at 6039 and 6058 | `OK` at 6030 to 6095, 4 rounds |
| `SYS_HEALTH` after that answer | no `HEALTH_COM_BUSY` | no `HEALTH_COM_BUSY` |
| The same with the control build: answer | `OK` at 5074 (the test below) | `OK` at 5024 to 5114, 4 rounds |
| `SYS_HEALTH` after that answer | `HEALTH_COM_BUSY` | `HEALTH_COM_BUSY`, for 1 s more |

The release of the object began when the hold ended, 3.3 s or more
after the end of the session had set the event of the thread. Between
its wake-up and the release the loop of the thread calls `PeekMessageA`;
which call waited was not examined. With the control build the request
ran before the object of the ended session was released. In two more
rounds on Windows 95 the request arrived after the stall was reported
and was refused at once with `E_UI_STALLED`, as every COM request is
during a stall.

This replaces the row of "The first COM request of a session" for a
hold (`E_BUSY` 0.5 s into it): the request now waits, and is answered
when the hold has ended and the release is made.

A `COM_CREATE` of the local server with a deadline of 1500 ms, sent the
same way 0.3 s into the hold, was answered at its deadline, inside the
stall, with `E_UI_STALLED` and `FLAG_UI_STALLED`, in 3 of 3 rounds on
each guest: the script had the answer 3018 to 3176 ms after `HANG16.EXE`
started on Windows 95 retail and 2949 to 3336 ms on Windows 98 SE.
`jobs_abandoned` was 0, and after the hold the session had no late
result and no `MODALSRV.EXE` ran.

**The tests**, four more in `tests/live/test_com.py` (236 in
`tests/live`):

| Test | What it shows |
| :--- | :--- |
| `test_a_request_cancelled_during_such_a_release_is_not_run` | While the release of an object that sleeps 2 s lasts, a `SYS_CANCEL` names the `COM_CREATE` of the local server that waits: `E_CANCELLED`, and the cancel reports 1 request. `SYS_HEALTH` has `HEALTH_COM_BUSY` and `jobs_abandoned` 0 while the release lasts and neither after it; no late result, no `MODALSRV.EXE`. A call that then outlasts its deadline gives `jobs_abandoned` 1, and 0 when it has returned |
| `test_a_request_that_waits_for_such_a_release_when_its_deadline_passes_in_a_stall` | Debug builds. The release takes 3 s, `DBG_PULSE_HOLD` starts a stall 1 s later, and the deadline of the `COM_CREATE` that waits passes after 2 s: `E_UI_STALLED` with `FLAG_UI_STALLED`, `jobs_abandoned` 0, later no late result and no `MODALSRV.EXE` |
| `test_a_request_queued_during_a_hold_of_win16mutex_runs_after_the_release` | Windows 9x. The measurement above as a test: the hello before the hold, `SYS_AUTH` and `COM_CREATE` in one write 0.3 s into it. After the answer `SYS_HEALTH` has no `HEALTH_COM_BUSY`, and the answer comes 5900 ms or more after `HANG16.EXE` started, which is after the hold and after the release of 1 s. A round in which the write arrived outside the hold or after the report of the stall does not count; the test makes up to three |
| `test_a_tool_of_the_bridge_waits_for_such_a_release_after_its_session_was_replaced` | The bridge and the daemon, neither as a model. The bridge holds an object that sleeps 2 s in its `Release`; the login of a second connection ends the session of the bridge. The next `com_create` makes the bridge open a session, and its request waits: `SYS_HEALTH` has one job pending, `HEALTH_COM_BUSY` and `jobs_abandoned` 0 while the tool has no answer. The tool returns a handle 1950 ms of the guest or more after the tick count read before the session ended, after one reconnect |

**The four tests against other builds.**

| | Result |
| :--- | :--- |
| The first, second and fourth against the daemon from before commit `5897f8f`, under Wine | failed: the cancelled request got `E_BUSY` at once; the second failed at the first request of its fixture session, which that daemon refused during the release that the test before it had left, and run alone it failed at its check of the status, with `E_BUSY` at once; `com_create` of the bridge ended with the error for `E_BUSY` |
| The third against the control build, Windows 95 retail | failed: answered 5074 ms after `HANG16.EXE` started, with `HEALTH_COM_BUSY` after the answer |
| The third against the control build, Windows 98 SE | failed: the same at 5019 ms |
| The third against the daemon of `5897f8f`, alone, 4 runs on each guest | passed in the first round of every run; answers at 6025 to 6108 ms on Windows 95 retail and at 6039 to 6055 ms on Windows 98 SE |

**The results**, with the daemon of `5897f8f` and the four tests:

| Check | Result |
| :--- | :--- |
| `make lint` | passed |
| `tests/live` on Windows 95 retail, debug build | 234 passed, 2 skipped; the test of the hold answered at 6062 ms in its first round |
| `tests/live` on Windows 98 SE, debug build | 234 passed, 2 skipped; the test of the hold answered at 6027 ms in its first round |
| `tests/live` under Wine, debug build | 211 passed, 25 skipped, no heap message |
| `tests/live` under Wine, release build | 184 passed, 52 skipped, no heap message |

One run of each. The docstring at the top of `test_com.py` was reworded
after the runs.

**Not covered.**

* The two calls before a job on a system without `Win16Mutex`: no test
  reaches them under Wine.
* A `SYS_CANCEL` or a deadline for a request that the thread has taken
  from the queue and not yet started. In the tests above the request is
  still in the queue. The `net` thread treats both the same way (the job
  has not started).
* The call of `unload_unused()` before a job has no test of its own.
* The bridge when its connection ends without a login of another client,
  and the daemon learns of it only from the next login of the bridge.
* The test of the hold on the other five systems of the bench. (It
  ran on the five systems on 2026-12-22:
  "The runs on the seven systems".)
* The deadline inside a hold of `Win16Mutex` was measured and is no
  test; the test with `DBG_PULSE_HOLD` covers the status.

### `COM_MEMBERS`

2026-12-18. `com_members()` of the daemon was first run as a
measurement, with a debug build: under Wine 11.23, on Windows 95 retail
and on Windows 98 SE. Two results changed the code before a test was
written, and the text of `docs/PROTOCOL.md` follows the measurements.

**The test object.** Both servers on all three systems: type `ITestObj`,
kind 4 (`TKIND_DISPATCH`), 21 members in 749 bytes: the 19 functions
that are not restricted, in the order of `g_testobj_funcs`, then `Tag`
and `LastPut`. `Hidden` is not in the list. `GetNames` gives the three
`Value` accessors the name of the member alone; the put functions have
one parameter and no name for it. `max_items` 20 gives 20 members and
`truncated` 1, 21 and 22 give 21 members and `truncated` 0.

**Wine counts functions that it does not describe.** `GetTypeAttr`
reported 27 functions for this type under Wine, 7 more than the 20 that
the type had on that day ("The fixtures" has the counts with the member
added on 2026-12-19), and `GetFuncDesc(20)` answered
`TYPE_E_ELEMENTNOTFOUND` (0x8002802B). The first build ended the list
with that failure: every request for more than 18 members got
`E_HRESULT`. The daemon now leaves such an entry out and goes on.
Windows 95 retail and Windows 98 SE counted 20.

**A dual interface on Windows 98 SE.** `COMPROBE typeinfo` (step
`m9stock` of `tools/comprobe_run.py`, record
`records/comprobe/win98se-stock`) for the in-process stock classes:

| Class | `GetTypeInfo` gives | Dispatch view (`GetRefTypeOfImplType(-1)`) | The 7 functions of `IUnknown` and `IDispatch` | The daemon lists |
| :--- | :--- | :--- | :--- | :--- |
| `Scripting.Dictionary` | kind 4, 22 functions | | restricted, as `_NewEnum` | `IDictionary`, 14 members |
| `Scripting.FileSystemObject` | kind 4, 32 functions | | restricted | `IFileSystem`, 25 members |
| `WScript.Shell` | kind 3 (`TKIND_INTERFACE`), 9 functions, type flags 0x1140 | kind 4, 16 functions | function flags 0 | `IWshShell`, 16 members (9 from 2026-12-19 on, see "The functions of `IUnknown` and `IDispatch`") |
| `Shell.Application` | kind 3, 23 functions, type flags 0x1150 | kind 4, 30 functions | restricted | `IShellDispatch`, 23 members |

In the description of kind 3 every function returns `VT_HRESULT` (25)
and has its result as its last parameter: the first build listed
`SpecialFolders` of `WScript.Shell` with one parameter and the names
`SpecialFolders`, `out_pFolders`. The daemon now takes the dispatch view
of a type of kind 3 with `TYPEFLAG_FDUAL` (0x40): `SpecialFolders` has
no parameter and `vt` 26 there. Under Wine `GetTypeInfo` of all four
classes gives kind 4 (`IDictionary` 14 members, `IFileSystem3` 27,
`IWshShell3` 15, `IShellDispatch6` 39). Windows 95 retail has none of
the four: `COM_CREATE` fails with 0x800401F3 at `COM_STEP_CLASS`.

**`Invoke` calls the functions of `IUnknown` that a type lists.** On
Windows 98 SE, `COM_INVOKE` on `WScript.Shell`: `AddRef` returned 2 and
`Release` returned 1 (`VT_UI4`), by name and by the ids 0x60000001 and
0x60000002; `GetTypeInfoCount` without an argument gave 0x8002000E
(`DISP_E_BADPARAMCOUNT`). On `Scripting.Dictionary` and
`Shell.Application` the same five requests gave 0x80020003
(`DISP_E_MEMBERNOTFOUND`). The daemon of this step called what the
client named and refused none of these members. A `Release` without an
`AddRef` before it was not called. From 2026-12-19 on the daemon
refuses the seven ids ("The functions of `IUnknown` and `IDispatch`").

**Waiting.** `COM_MEMBERS` of the local server:

| Case | Windows 95 retail | Windows 98 SE | Wine |
| :--- | :--- | :--- | :--- |
| at once after `Reject(1500)`, deadline far | the list after 1570 and 1574 ms | the list after 1610 and 1593 ms | the list after 24 ms (after `Reject(3000)`): Wine does not ask the filter of the server |
| no `Reject` | 30 ms | 19 ms | |
| deadline 500 and 1000 ms inside `Reject(3000)` | `E_HRESULT` 0x80010001 at step 6 after 442 and 986 ms, no late result | the same after 419 and 944 ms | |
| `COMPROBE sleepcall 6000` started 2 s before, deadline 1000 ms | `E_TIMEOUT` at the deadline; `E_BUSY` for a second request; the list as the late result 6346 ms after the start of the probe | the same, 6270 and 6197 ms | |
| after `PROC_KILL` of the server, no call waiting | `E_HRESULT` 0x800706BF at step 6 within 4 ms | 0x800706BA within 2 ms | |

After the `PROC_KILL`, `Counter` through the same handle gave the same
`HRESULT` at `COM_STEP_NAME`, and the release was answered `OK`. After a
call of `Quit`, and after a call of `Crash` that ended with 0x80010105,
the object still gave its list (Windows 98 SE, 1.5 s after each call).

The times are tick counts of the guest and include the two `SYS_HEALTH`
requests that read them.

**Without the type library.** With the default value of
`TypeLib\{9ECA9FDA-676A-45AF-821E-E590E4F0B988}\1.0\0\win32` set to a
path that names no file, both servers on all three systems gave
`E_HRESULT` with `E_NOTIMPL` at step 6, for an object created before the
change as for one created after it; with the value restored, the list
again. `GetTypeInfoCount` of the test object reports 0 then, and its
`GetTypeInfo` would return the `HRESULT` of `LoadRegTypeLib`.

**The tests** (`tests/live/test_com.py`, section `COM_MEMBERS`; 20 with
their parameters):

| Test | What it checks |
| :--- | :--- |
| `test_the_members_of_the_test_object` (both servers) | the whole response: `truncated` 0, kind 4, `ITestObj` and the 21 members with every field; `Counter` is 1 afterwards and there is no late result |
| `test_a_restricted_function_is_no_member` | `COM_INVOKE` calls `Hidden` by name and by id; the list has neither |
| `test_a_read_only_variable_is_listed_without_put` | `Tag` has `COM_GET` and `COM_PUT`, `LastPut` `COM_GET` alone |
| `test_max_items_cuts_the_list_of_members` | 22 and 21 give the 21 members and `truncated` 0; 20, 19 and 1 give that many and `truncated` 1. After the 19th member the next entry of the type is the restricted `Hidden` |
| `test_members_of_no_handle_of_the_session` | a released handle, 0 and a number that was never a handle: `E_BAD_ARGS` |
| `test_members_requests_that_are_not_valid` (4 payloads) | `E_BAD_ARGS` for 0, 4, 7 and 9 bytes |
| `test_an_object_that_reports_no_type_information` (both servers) | the registry change above: `E_NOTIMPL` at step 6, and the list again after the value is restored |
| `test_the_members_of_an_object_whose_server_is_gone` | Windows 9x. After `PROC_KILL`: `E_HRESULT` at step 6 with 0x800706BA or 0x800706BF, the `HRESULT` that `Counter` then gets at step 4 |
| `test_members_wait_until_a_server_that_rejects_calls_takes_them` | Windows 9x. The list comes 1400 ms or more after `Reject(1500)` |
| `test_members_that_are_rejected_until_the_deadline` | Windows 9x. Deadline 1500 ms inside `Reject(4000)`: `RPC_E_CALL_REJECTED` at step 6, as the answer or as the late result, 1200 to 2500 ms after the request; the next request gets the list |
| `test_members_of_a_server_that_another_client_keeps_in_a_call` | `COMPROBE.EXE sleepcall 4000` is started, and the test asks with a deadline of 500 ms until a request is not answered at once. That request gets `E_TIMEOUT`; `SYS_HEALTH` has `HEALTH_COM_BUSY` and `jobs_abandoned` 1; a second request gets `E_BUSY`; the late result is byte for byte the response of a request made before the probe. The test waits for the end of the probe |
| `test_the_members_of_a_stock_class_are_those_that_invoke_takes` (4 classes) | skipped where `COM_CREATE` fails at `COM_STEP_CLASS`. Kind 4, not truncated, no member with `vt` 25, every member has a name and at most `nparams` names of parameters |

`COMPROBE.EXE` is one of the files that the fixture `com_servers`
copies. The test with the probe was a measurement first, once on each
system: the first request that waited was the one sent 391 ms after
`PROC_EXEC` on Windows 98 SE and the one sent after 265 ms under Wine
(two were answered at once before it on each), and on Windows 95 retail
the first one, sent after 18 ms and answered `E_TIMEOUT` at 636 ms. The
late result came 4167 to 4403 ms after the start of the probe. A request
that the `com` thread has not started within the 500 ms gets `E_BUSY`;
the test sends such a request again. No run had one.

**Control builds.** Each is the daemon of this step with one condition
switched off, and the 20 tests ran against it:

| Build | Where | Tests that failed |
| :--- | :--- | :--- |
| A: restricted functions listed, read-only variables with `COM_PUT`, no limit, no `E_NOTIMPL` for a count of 0, no dispatch view | Windows 98 SE | 11. With an assertion of their own: the restricted function (id 19 in the list), the read-only variable (`LastPut` with 6), and the stock classes `WScript.Shell` and `Shell.Application` (kind 3). The other seven compare a list with the 21 members and failed there |
| B: a `GetTypeInfoCount` that fails is answered with `E_NOTIMPL` | Windows 98 SE | 2: the server that is gone and the rejection until the deadline, both with `E_NOTIMPL` in place of the `HRESULT` of the call |
| C: no skip of an entry that is not found | Wine | 8: every test that lists the test object |
| D: no limit, alone | Windows 98 SE | 1: `test_max_items_cuts_the_list_of_members`, at the limit 20 |
| E: no `E_NOTIMPL` for a count of 0, alone | Windows 98 SE | 2: `test_an_object_that_reports_no_type_information` for both servers, with 0x80029C4A (`TYPE_E_CANTLOADLIBRARY`) |

The skip of build C runs under Wine only, and the dispatch view of
build A only where a class describes a dual interface: on Windows 98 SE
in the minimal test set.

**The results**, with the daemon of the commit that adds this section:

| Check | Result |
| :--- | :--- |
| `make`, `make hosttest`, `make check-proto`, `make cppcheck`, `make analyze`, `make lint` | passed |
| `bridge/tests` | 935 passed |
| `make fixsmoke` | passed |
| The 20 tests alone, debug build | Windows 95 retail 16 passed, 4 skipped (the stock classes); Windows 98 SE 20 passed; Wine 17 passed, 3 skipped |
| `tests/live` on Windows 95 retail, debug build | 250 passed, 6 skipped |
| `tests/live` on Windows 98 SE, debug build | 254 passed, 2 skipped |
| `tests/live` under Wine, debug build | 228 passed, 28 skipped, no heap message |
| `tests/live` under Wine, release build | 201 passed, 55 skipped, no heap message |

One run of each. The stock classes in the full runs: `IDictionary` 14
members, `IFileSystem` 25, `IWshShell` 16 and `IShellDispatch` 23 on
Windows 98 SE; `IDictionary` 14, `IFileSystem3` 27, `IWshShell3` 15 and
`IShellDispatch6` 39 under Wine. The rejection came before the deadline
on both guests.

**Not covered.**

* A restricted variable, and a function with `cParamsOpt` -1: the test
  object has neither, and no stock class that was listed has one. The
  daemon passes `cParamsOpt` on as `nopt`.
* The failures inside the walk: a `GetTypeInfo` that succeeds and gives
  no description, a failed `GetRefTypeOfImplType` or `GetRefTypeInfo`
  for a dual interface, a failed `GetTypeAttr`, `GetDocumentation` or
  `GetNames`, and an exception in any of these calls. No object at hand
  fails there.
* A type that is neither a dispatch interface nor a dual interface: the
  daemon lists it as it is described, and no object at hand has one.
* A request of a session that has ended before the worker starts it
  (`E_CANCELLED`, the object is not called): no client sees that answer.
* A list that does not fit a response (`E_TOO_LARGE`).
* The stock classes on the five other systems of the bench, and a local
  server with a dual interface (`InternetExplorer.Application`): no
  object of it was created. (The step `m9stock` ran on the five
  systems on 2026-12-22, and the two Windows 95 OSR2 have none of the
  four classes: "The COM fixtures on five more systems".)
* What a `COM_INVOKE` of `Release` or `QueryInterface` does to an object
  beyond the two calls above. From 2026-12-19 on the daemon refuses
  both.
* The tool `com_members` of the bridge against this daemon.

**A `FatalExit` at the shutdown of Windows 98 SE.** After the session of
this step the shutdown of the Windows 98 SE guest ended at a text screen
with `FatalExit code = 0x0200` and not at "It's now safe to turn off
your computer"; Windows 95 retail shut down as usual. In that session
of about 55 minutes the daemon of the guest was replaced 11 times, 4 of
them by control builds, and the guest ran the measurements above with
their `PROC_KILL` of servers, `m9stock` twice, the 20 tests five times
and `tests/live` once. The same screen had ended a shutdown of Windows
95 retail on 2026-12-17, where no stock class exists. In the session
with the `FatalExit` about 11 minutes lay between the end of
`tests/live` and the shutdown. Five runs on Windows 98 SE, each from a
start of the guest, all reached the "safe" screen; the first four were
ended by a shutdown 10 s after the last step:

| Run | Shutdown |
| :--- | :--- |
| the four tests of the stock classes | safe |
| `tests/live` once (254 passed, 2 skipped) | safe |
| `m9stock` alone | safe |
| `COM_INVOKE` of `AddRef` on `WScript.Shell` without a `Release`, then a replacement of the daemon | safe |
| `tests/live` once (254 passed, 2 skipped), then 13 minutes without a request | safe |

The cause is not known. No run repeated the whole session: the
replacements of the daemon, the control builds and the measurements
before `tests/live`. The daemon log of the session with the `FatalExit`
ends with the sessions of the last tests of `tests/live`, as the log of
the fifth run does before its 13 minutes, and has no line of the worker
or of the `net` thread after them. The guest started in 24 to 25 s after
the `FatalExit`, as after a shutdown that reached the "safe" screen, and
its daemon log grew in every later session.

### The functions of `IUnknown` and `IDispatch`

2026-12-19. `COM_INVOKE` calls no member with one of the ids 0x60000000
to 0x60000002 and 0x60010000 to 0x60010003, and `COM_MEMBERS` lists
none (`docs/PROTOCOL.md`, `COM_INVOKE`). The reason is the measurement
of 2026-12-18 in "`COM_MEMBERS`": `Invoke` of `WScript.Shell` of Windows
98 SE called `AddRef` and `Release` of the object, which returned 2 and
1. A `Release` that no `AddRef` precedes was not called on any system:
what it does to the object and to the worker is not measured.

**The test object** has a member `Release` with the id 0x60000002 ("The
fixtures"), which returns 8 and releases nothing, so that a test of the
refusal can also run against a daemon that calls the member.

**What the daemon answers**, debug build:

| Request | Windows 95 retail | Windows 98 SE | Wine 11.23 |
| :--- | :--- | :--- | :--- |
| `Release` of the test object, by name and by id | `E_BAD_ARGS` | `E_BAD_ARGS` | `E_BAD_ARGS` |
| `AddRef` and `Release` by name on the four stock classes | no stock class | `E_BAD_ARGS` for each | `E_BAD_ARGS` for each |
| `COM_MEMBERS` of `WScript.Shell` | | `IWshShell`, 9 members | `IWshShell3`, 15 members |

`GetIDsOfNames` of all four classes gave an id for both names on both
systems: no request failed at `COM_STEP_NAME`. The lists of the other
three classes are those of 2026-12-18: `IDictionary` 14 members,
`IFileSystem` 25 and `IShellDispatch` 23 on Windows 98 SE, and
`IDictionary` 14, `IFileSystem3` 27 and `IShellDispatch6` 39 under
Wine.

**The same requests without the rule** (control build F below):

| Request | Windows 98 SE | Wine 11.23 |
| :--- | :--- | :--- |
| `Release` of the test object by name | 8 | 8 |
| `AddRef` by name on `WScript.Shell` | 2 (`VT_UI4`) | 0x80020003 (`DISP_E_MEMBERNOTFOUND`) at `COM_STEP_INVOKE` |
| `AddRef` by name on `Scripting.Dictionary`, `Scripting.FileSystemObject` and `Shell.Application` | 0x80020003 at `COM_STEP_INVOKE` | 0x80020003 at `COM_STEP_INVOKE` |

The test of the stock classes ends at the first answer that is no
refusal, so no `Release` was sent to a stock class in these runs.

**The tests** (`tests/live/test_com.py`; 7 new with their parameters,
263 in `tests/live`):

| Test | What it checks |
| :--- | :--- |
| `test_a_function_of_iunknown_or_idispatch_is_not_called` (both servers) | `Release` as `Release`, as `release` and by its id, with `COM_METHOD`, with `COM_GET` and with both: `E_BAD_ARGS` and an empty payload. Each of the seven ids as a method and as a put: `E_BAD_ARGS`. The ids 0x5FFFFFFF, 0x60000003, 0x6000FFFF, 0x60010004 and 0x60020000 reach the object, which answers `DISP_E_MEMBERNOTFOUND` at `COM_STEP_INVOKE`. `Counter` is 1 afterwards, and the session has no late result |
| `test_a_function_with_the_id_of_a_function_of_iunknown_is_no_member` | the list of the test object has none of the seven ids and no `Release`; a limit of 19 gives `truncated` 1 and ends with `Linger`, a limit of 21 gives `truncated` 0 |
| `test_addref_and_release_of_a_stock_class_are_not_called` (4 classes) | skipped where `COM_CREATE` fails at `COM_STEP_CLASS`. `AddRef`, then `Release`, by name: `E_BAD_ARGS`, or a failure at `COM_STEP_NAME` where the object has no id for the name. Each of the seven ids: `E_BAD_ARGS`. The object then gives its list, and the release is answered `OK` |
| `test_the_members_of_a_stock_class_are_those_that_invoke_takes` (4 classes; one more assertion) | no member has one of the seven ids |

`test_the_members_of_the_test_object` and
`test_max_items_cuts_the_list_of_members` compare the same 21 members
as before: the type has two functions after `Linger` that are no
members, `Hidden` and `Release`. `bridge/tests/test_tools_com.py` has
`test_a_function_of_iunknown_or_idispatch_is_not_called` for the tools:
the model of the daemon (`fakecom.py`) refuses the seven ids and has an
object with a member `Release`, and the error of `com_call`, `com_get`
and `com_set` names the functions and `com_release`.

**Control builds.** Each is the daemon of this step with one of the two
conditions switched off; the 29 tests of the `-k` expression `iunknown
or stock or members or max_items or does_not_have` ran against it (26
under Wine and 3 skipped):

| Build | Where | Tests that failed |
| :--- | :--- | :--- |
| F: `COM_INVOKE` calls a member with one of the seven ids | Windows 98 SE | 6: `test_a_function_of_iunknown_or_idispatch_is_not_called` for both servers (the first request returned 8) and `test_addref_and_release_of_a_stock_class_are_not_called` for the four classes, with the answers of the table above |
| F | Wine | the same 6 |
| G: `COM_MEMBERS` lists a function or variable with one of the seven ids | Windows 98 SE | 7: `test_a_function_with_the_id_of_a_function_of_iunknown_is_no_member`; the five tests that compare a list with the 21 members (`Release` at index 19, 22 members); and `test_the_members_of_a_stock_class_are_those_that_invoke_takes` for `WScript.Shell` |
| G | Wine | 4: as on Windows 98 SE without the two tests that Wine skips and without the stock class, whose description has no such entry under Wine |

After each control build on Windows 98 SE the daemon was replaced, and
the worker with the object whose `AddRef` had been called ended with
it.

**The results**, with the daemon of the commit that adds this section:

| Check | Result |
| :--- | :--- |
| `make`, `make hosttest`, `make check-proto`, `make cppcheck`, `make analyze`, `make lint` | passed |
| `bridge/tests` | 936 passed |
| `make fixsmoke` | passed |
| `tests/live` on Windows 95 retail, debug build | 253 passed, 10 skipped (8 of them the tests of the stock classes) |
| `tests/live` on Windows 98 SE, debug build | 261 passed, 2 skipped |
| `tests/live` under Wine, debug build | 235 passed, 28 skipped, no heap message |
| `tests/live` under Wine, release build | 208 passed, 55 skipped, no heap message |

One run of each. In the session of this step the daemon of the Windows
98 SE guest was replaced 4 times, 2 of them by control builds, and that
of Windows 95 retail once; both guests then reached the "safe" screen
at their shutdown.

**Not covered.**

* A `Release` through `Invoke` that no `AddRef` precedes. The rule rests
  on the two counts that `AddRef` and `Release` returned.
* The four functions of `IDispatch` through `Invoke` of `WScript.Shell`
  with arguments: `GetTypeInfoCount` without one gave
  `DISP_E_BADPARAMCOUNT` on 2026-12-18, and nothing else was sent.
* An object with a member of its own that has one of the seven ids,
  other than the `Release` of the test object. The ids that were read
  (`records/comprobe/win98se-stock`) are 0x60000000 to 0x60000002 for
  `IUnknown` and 0x60010000 to 0x60010003 for `IDispatch`, in the
  dispatch views of `WScript.Shell` and `Shell.Application`, and
  0x60020000 to 0x60020016 for the 23 members that `IShellDispatch`
  adds to `IDispatch`; the members of `IWshShell` have the ids 100 to
  2002. If an interface that derives from `IUnknown` alone gets the ids
  from 0x60010000 on by the same scheme, an object that dispatches such
  an interface has its first four members refused. No object at hand
  does.
* A request by name whose `GetIDsOfNames` outlasts the deadline, so
  that the refusal is the late result: `run()` keeps every response of
  a started request, and no test makes this one.
* A variable with one of the seven ids: the daemon leaves it out, and
  no type at hand has one.
* Control build F on Windows 95 retail: its two tests of the test
  object ran against the real build there, and against F on Windows 98
  SE and under Wine.

### Arrays

2026-12-19. The daemon converts arrays in both directions
(`docs/PROTOCOL.md`, COM, "Values"). `MODALCLI` first did with OLE what
the daemon was to do, on Windows 95 retail and Windows 98 SE; the rules
of the daemon and the text of the protocol follow what it found.

**The measurement.** `MODALCLI` makes arrays of `VARIANT` with
`SafeArrayCreate` and writes, for each: whether OLE gave an array, the
`HRESULT` of `SafeArrayAccessData` and whether the pointer to the data
is null, the text of the array as `MODALCLI` reads it, the text that
`Describe` of the server returns for it, and the text of what `Echo`
returns. It then asks the server for arrays and compares each with the
text expected, and with the text that `Describe` returns when the array
is sent back. Records: `records/comprobe/win95rtm-arrays` and
`win98se-arrays`; Wine: `make fixsmoke`. Each case ran with the local
server and with the in-process server, and on Windows 95 retail and
Windows 98 SE the two gave the same lines in every case.

| Array that `MODALCLI` makes | Windows 95 retail | Windows 98 SE | Wine 11.23 |
| :--- | :--- | :--- | :--- |
| 3 elements from the index -3; 2 x 3 from 5 and -1; 3 x 1 | the three texts are equal: bounds, elements and their order | the same | the same |
| no element: one dimension from 0, from 7 and from 2147483647; 0 x 3; 3 x 0; 0 x 0 from 4 and 5 | made, the pointer to the data is not null, the three texts are equal: the bounds are kept | the same | the same |
| no element, 0 x N and N x 0 for N = 65536, 16777216, 134217727, 134217728 and 268435455 | made in both orders, the bounds are kept | the same | the same |
| 0 x 268435456 and 0 x 2147483647 | made | `SafeArrayCreate` gives no array | made |
| 268435456 x 0 and 2147483647 x 0 | `SafeArrayCreate` gives no array | made | made |
| 0 x 4294967295 | made; `SafeArrayGetUBound` gives -2 for the second dimension | `SafeArrayCreate` gives no array | made, as on Windows 95 |

| Array that the server makes | Windows 95 retail | Windows 98 SE | Wine 11.23 |
| :--- | :--- | :--- | :--- |
| `MakeArray(0, 0)`, `MakeTyped(8, 0)` | no element, lower bound 0 | the same | the same |
| `MakeTyped(vt, 3, 10)` for `VT_I2`, `VT_I4`, `VT_R4`, `VT_R8`, `VT_CY`, `VT_DATE`, `VT_BSTR`, `VT_DISPATCH`, `VT_ERROR`, `VT_BOOL`, `VT_VARIANT`, `VT_UNKNOWN`, `VT_UI1` | the elements and the lower bound 10 arrive, and `Describe` returns the same text for the array that is sent back | the same | in-process the same. Between two processes: the elements of `VT_ERROR` arrive as 0, and `Describe` of the array of `VT_DISPATCH` or `VT_UNKNOWN` that is sent back fails with 0x800703E6 |
| `MakeTyped(vt, 3, 10)` for `VT_I1` (16), `VT_UI2` (18), `VT_UI4` (19), `VT_INT` (22), `VT_UINT` (23) | `DISP_E_BADVARTYPE`, the answer of the member when `SafeArrayCreate` gives no array | made, and handed over between two processes | made |
| `MakeMixed(1, 2, 3)`, `MakeNested(5)`, `MakeGrid(1)`, `(2)`, `(3)` | arrive as made: objects and texts in one array, five arrays inside each other, three dimensions | the same | the same |

`MODALCLI` only writes the lines of the cases whose result differs by
system (a count of 268435456 or more, the five other element types),
and with `/typedlocal` the three cases of the local server that Wine
hands over otherwise.

**The functions.** Step `m10` of `tools/comprobe_run.py` asks `apichk`
for 10 more functions since this day (51 in all): `SafeArrayPtrOfIndex`,
`SafeArrayLock`, `SafeArrayUnlock`, `SafeArrayGetElemsize`,
`SafeArrayCopy`, `SafeArrayAllocDescriptor`, `SafeArrayAllocData`,
`SafeArrayDestroyData`, `SafeArrayDestroyDescriptor` and
`SafeArrayRedim`. The OLEAUT32 of Windows 95 retail and of Windows 98
SE has the 19 `SafeArray` functions of the list. The daemon imports
eight of them (`SafeArrayCreate`, `SafeArrayDestroy`, `SafeArrayGetDim`,
`SafeArrayGetLBound`, `SafeArrayGetUBound`, `SafeArrayLock`,
`SafeArrayPtrOfIndex`, `SafeArrayUnlock`); step `allowed` confirmed the
200 entries of `tools/allowed-imports.txt` on Windows 95 retail
(`tools/apichk-win95rtm.txt`). The linker maps of both builds name
neither `math387` nor `fltused`.

**What follows for the daemon.**

* An array of no elements needs no rule of its own: OLE makes it and
  hands it over with its bounds.
* A dimension of a request has at most `COM_MAX_COUNT` (268435455)
  elements. Above it, which of the two orders OLE takes depends on the
  system, so the daemon takes neither (`E_BAD_ARGS`). 268435455 times
  the 16 bytes of a `VARIANT` is the largest such product below 2^32;
  that this product is why `SafeArrayCreate` gives no array is an
  inference from the two limits, not something the measurement shows.
* The daemon reads and writes an element at the address that
  `SafeArrayPtrOfIndex` gives for its indexes, in a locked array, and
  calls neither `SafeArrayGetElement` nor `SafeArrayPutElement`. Those
  two copy the element, with an `AddRef` of an object in it, which for
  an in-process server is a call into the server outside
  `com_guarded()`. The references: an object in an array of a request
  is the object of a handle, the array holds no reference, and the
  daemon empties these elements before `SafeArrayDestroy`; the handle
  of a `VT_DISPATCH` in an array of a result takes the reference of
  the element, which is emptied, and `VariantClear` of the result
  (inside `com_guarded()`) releases what the array still holds.

**The tests** (`tests/live/test_com.py`, "arrays" and three tests of
"deadlines and the late result"; 16 functions, 34 tests with their
parameters). `Echo` returns what the daemon made from what the daemon
then reads, so an error that the two directions share does not show in
it. The tests of the arguments therefore compare the
text of `Describe`, and the tests of the results read arrays that the
server filled with `SafeArrayPutElement`:

* arguments: 14 arrays with their texts, among them two dimensions with
  different lower bounds and counts, an array with a value of every
  type, four levels, and the arrays of no elements of the table with
  268435455 in either dimension;
* requests that are refused: the two orders with 268435456 and with
  2147483647, a last index above 2147483647, five levels;
* results: `MakeArray`, `MakeGrid(1)` and `(2)`, `MakeGrid(3)` as
  `UNSUPPORTED`, `MakeNested(4)`, and `MakeNested(5)` with its innermost
  array as `UNSUPPORTED`; the 11 element types that are no objects; the
  arrays of `VT_DISPATCH` and of `VT_UNKNOWN`, whose three objects get
  three handles; the five other element types; an array whose elements
  have 4 bytes under the type `VT_ARRAY | VT_R8` (`MakeTyped` with
  `label`, in-process);
* objects in an array of a request: the handles name their objects
  after the call, `Echo` gives a new handle for each element, a value
  that is no handle after elements that were made gives `E_BAD_ARGS`,
  and the local server ends when the last handle is released;
* an array that the server keeps: a put of `Value` with an array that
  has an object, then the release of the handle of that object. Three
  gets of `Value` each return the array with a new handle, and the
  object answers through each with the next number of its `Counter`;
* a response that is not sent: `MakeObjects(100)` with room for 10
  handles in the table, and `MakeMixed(5, 70, 30000)`, whose 70 texts
  are 4200350 bytes of a response that may have 4194304. Both give
  `E_TOO_LARGE`, the 10 entries are free again, and the local server
  ends when the object that was called is released, so none of the
  objects of either array is held;
* the late result: `MakeMixed` with `ms` 1000 and a deadline of 200 ms
  gives `E_TIMEOUT`, and `COM_RESULT` then returns the array with four
  handles that work; six such objects take the last six entries of the
  table before a `COM_RESULT` has returned them; a late result with six
  objects that is replaced unread leaves the local server without an
  object.

**Control builds.** Each is the daemon of this step with one rule
changed, deployed to the Windows 98 SE guest. The 34 tests that the
`-k` expression `array` selected ran against it: the array tests
without `test_an_array_argument_that_the_server_keeps`, which was
written after these runs, and two cases of
`test_invoke_requests_that_are_not_valid`.

| Build | Tests that failed |
| :--- | :--- |
| the elements in the order of the columns (in the function that gives the address of an element, which both directions use) | 4: the test of the arguments and the test of the results, each with both servers. `test_echo_returns_an_array_as_it_was` passed |
| the bounds of an argument with the two dimensions exchanged | 4: the test of the arguments and the `Echo` test, each with both servers |
| the bounds of a result with the two dimensions exchanged | 4: the test of the results and the `Echo` test, each with both servers |
| no limit of the count of a dimension | 4 of `test_array_arguments_that_are_not_valid`: with no rows and 268435456 or 2147483647 columns the answer was `E_WIN32`, with the counts the other way round it was `OK` |
| no limit of the levels in a result | 2: the test of the results with both servers, at `MakeNested(5)` |
| the size of the elements is not compared with the type | 1: `test_an_array_whose_elements_do_not_have_the_size_of_its_type` |
| the objects stay in the array of an argument when it is destroyed | 1 failed and 11 errors: in `test_objects_in_an_array_argument` with the local server the daemon closed the connection, and the log has `worker: unhandled exception 0xC0000005`; the check after that test found a `MODALSRV.EXE` process left, and the next 10 tests could not connect until the supervisor had started the next worker. In a run of its own against this build `test_an_array_argument_that_the_server_keeps` failed with both servers: `RPC_E_SERVERFAULT` with the fault 0xC0000005, from the `COM_RELEASE` of the handle of the object (local) and from the first get of `Value` (in-process) |
| the element of an array of `VT_DISPATCH` keeps its pointer | 2: `test_the_objects_of_an_array_of_objects_get_handles` for `VT_DISPATCH` with both servers: the first call through a handle gave 0x800401FD (local) and `RPC_E_SERVERFAULT` with the fault 0xC0000005 (in-process), both at `COM_STEP_NAME` |

`tests/vectors/comvalues.txt` has 5 more values for the limit (67 in
all): the two orders with 268435455, which a request may have, the two
with 268435456, and no rows with 4294967295 columns. `make hosttest` in
the tree without the limit of the count: 2 of 1413 checks failed, the
vectors `array_no_rows_too_many_columns` and
`array_too_many_rows_no_columns`. After each control build the daemon of
the guest was replaced by the build of this step.

**Wine.** Three findings, none of which is behaviour of Windows 95
retail or Windows 98 SE:

* An array of `VT_DISPATCH` or `VT_UNKNOWN` that arrives from another
  process has `fFeatures` 0 (in-process: 0x0440 and 0x0240). Measured
  with a build that wrote the field to the log. `VariantClear` then
  releases none of the objects of the array. For `VT_DISPATCH` the
  handles have taken the references and nothing is left; for
  `VT_UNKNOWN` the array keeps them, and the local server stays. The
  test of `VT_UNKNOWN` with the local server is skipped under Wine; on
  both guests the server ends.
* The elements of an array of `VT_ERROR` arrive as 0 from another
  process. `test_an_array_of_one_type_is_sent_with_the_tag_of_each_element`
  expects that under Wine.
* An array of objects that `MODALCLI` sends back to the local server
  fails with 0x800703E6 (`/typedlocal`). The daemon's arrays of a
  request are arrays of `VARIANT`, which Wine takes.

**The bridge.** `comjson` wrote an array of two dimensions without
columns as one empty list for each row. The vector
`array_most_rows_no_columns` (268435455 rows) made the run of
`bridge/tests` take 19.8 GB until the kernel ended the process. A server
sets that number, up to 4294967295, so the form changed: an array of
two dimensions without elements is `rows: []` with `columns` and, when
it has rows, `row_count`; as an argument the rows may still be listed.
`bridge/tests/test_comjson.py` has the case with 4294967295 rows, and
the brief of the full runs gave the Python processes an address space
limit (`ulimit -v`).

**The results**, with the daemon of the commit that adds this section:

| Check | Result |
| :--- | :--- |
| `make`, `make hosttest`, `make check-proto`, `make cppcheck`, `make analyze`, `make lint` | passed; `make hosttest` has 1413 checks |
| `bridge/tests` | 952 passed |
| `make fixsmoke` | passed |
| `MODALCLI` on Windows 95 retail and on Windows 98 SE | every step succeeded |
| `tests/live` on Windows 95 retail, debug build | 287 passed, 10 skipped (8 of them the tests of the stock classes) |
| `tests/live` on Windows 98 SE, debug build | 295 passed, 2 skipped |
| `tests/live` under Wine, debug build | 268 passed, 29 skipped, no heap message |
| `tests/live` under Wine, release build | 241 passed, 56 skipped, no heap message |

`tests/live` has 297 tests. Each of the four runs was made twice, the
first time without `test_an_array_argument_that_the_server_keeps`, and
no test failed in either.

**A second `FatalExit` at the shutdown of Windows 98 SE.** The shutdown
of the Windows 98 SE guest after the session of this step ended at the
text screen `FatalExit code = 0x0200`, as on 2026-12-18 ("`COM_MEMBERS`"
has that record). Windows 95 retail reached the "safe" screen. What the
daemon log of the guest has for that session, which began with a start
of the guest:

| | |
| :--- | :--- |
| tick count of the last line | 4209896 (70 minutes) |
| `net: stop requested`, one for each replacement of the daemon | 19, the control builds above among them |
| `worker: start` | 40 |
| `worker: unhandled exception` | 14: 6 with an address in `MCP9XD.EXE` and 6 in `TESTSRV.DLL`, which tests of `tests/live` raise, and 2 in the control build that leaves the objects in the array of an argument |
| the last lines | the sessions of the last tests of the second run of `tests/live`; no line of the worker or of the `net` thread after them |

Between 5 and 6 minutes lay between the end of that run and the
shutdown. The guest then started as usual (the daemon listened after
25 s), and its log grew.

One measurement followed, from that start of the guest: 20 replacements
of the daemon in a row with the build of this step, no test, and a
shutdown 10 s after the log was read. The guest reached the "safe"
screen. The replacement of the daemon alone, 20 times, does not lead to
the `FatalExit`. The two sessions that ended with it had 11 and 19
replacements, control builds and the tests between them; the session of
"The functions of `IUnknown` and `IDispatch`", with 4 replacements, and
every run from a start of the guest reached "safe". The cause is not
known.

**Not covered.**

* The other five systems of the bench. The arrays were measured on
  Windows 95 retail and Windows 98 SE, and `COM_MAX_COUNT` rests on
  what these two take. (The arrays were measured on the five systems
  on 2026-12-22: "The COM fixtures on five more systems".)
* An array of an in-process server that is not what OLE makes: a
  pointer to the data that is not valid, or a descriptor whose counts
  the data does not have. The daemon compares the size of the elements
  and nothing else, and reads the elements outside `com_guarded()`; a
  fault there ends the worker, as any fault of an in-process server
  outside a call does.
* A result with the dimension of 4294967295 elements that Windows 95
  retail makes (upper bound -2). The daemon counts the elements in
  unsigned arithmetic for it (`shape_of()` in `comvar.c`, a file that
  `make hosttest` does not build), and no member of the fixture returns
  such an array. The vectors `array_no_rows_columns_past_i32` and
  `array_rows_past_i32_no_columns` have the bytes of such a response,
  with the large count in the second and in the first dimension. They
  check the reader of `comwire.c` and the bridge, which makes no list
  of rows for either. The second vector was added on 2026-12-19, after
  the runs of this section: `comvalues.txt` then has 68 values, and
  `make hosttest` 1437 checks.
* `E_WIN32` for an array that OLE does not make. With the limit of the
  count no request at hand makes `SafeArrayCreate` give none; the
  status was seen in the control build without the limit.
* A `SafeArrayLock` or `SafeArrayPtrOfIndex` that fails: no test makes
  either fail.
* The two places that answer `E_TOO_LARGE` before `run()` compares the
  size of the response: an array of more elements than `max_response`
  has bytes is not read at all, and the elements after the one that
  made the response too large are not read. `run()` gives the same
  status without them, so no test tells them apart from it; the test
  with 70 texts passes the second place.
* An array passed by reference (`VT_BYREF | VT_ARRAY`) in a result:
  `UNSUPPORTED` by the rule of every value by reference, and `Exotic(8)`
  is the only such value of the fixture.
* The control builds on Windows 95 retail and under Wine: each ran on
  Windows 98 SE only.
* The `VT_UNKNOWN` array of the local server under Wine (skipped, see
  above).

### The wait of the bridge and the clock of the guest

Found on 2026-12-19, while the tool tests of the next section were
written. The daemon is that of "Arrays"; this section changes the
bridge only.

**The defect.** The daemon counts the deadline of a request with the
tick count of the guest (`GetTickCount()` at the arrival of the request
plus `timeout_ms`, `net.c`). The bridge waited for the response that
deadline and 1 s (`deadline_margin` of `GuestClient`) by the clock of
the host; then it closed the connection and reported that the daemon
had not answered. The clock of an emulated guest can run slower than
that of the host: "The tools of the bridge on the guests" (2026-12-11)
has 0.82 and 0.68 to 0.79 of the host's time for the Windows 98 SE VM.
At such a rate the `E_TIMEOUT` of the daemon comes after the wait of
the bridge, and the longer the deadline, the smaller the difference of
the two clocks that is enough: with the default request timeout of 5 s
a rate below about 0.83, with the 20 s of the tool tests a rate below
about 0.95. For a COM tool the outcome was not `pending` but the end of
the session, and with it of every object of the session and of the late
result.

**Shown on the model.** The fake daemon of the bridge tests counted its
deadlines with the clock of the host. `fakeguest.py` and `fakecom.py`
now count them with `clock_rate`, the rate that `tick` of `SYS_HEALTH`
had already. Three new tests failed against the bridge of commit
`254aae6`:

| Test | With the bridge of `254aae6` |
| :--- | :--- |
| `test_a_deadline_that_a_slow_guest_clock_counts_is_answered_with_e_timeout` (`test_client.py`; rate 0.5) | `RequestTimeout`, the connection closed |
| `test_a_response_that_a_slow_guest_clock_delays_is_waited_for` (`test_client.py`; rate 0.25, the response after 180 ms of a deadline of 200 ms) | `RequestTimeout`, the connection closed |
| `test_a_call_is_pending_also_when_the_clock_of_the_guest_runs_slow` (`test_tools_com.py`; rate 0.1) | `com_call` failed: "The connection to the daemon ended before the answer came (COM_INVOKE req_id 4: no response from the daemon). It is unknown whether the guest made the change. [...] The COM objects of the session ended with its connection: every handle from before is invalid, and a late result is not kept." |

**The change** (`PendingRequest` and `GuestClient._guest_tick` in
`client.py`). When the wait of the bridge has passed without a
response, the bridge sends `SYS_HEALTH` on the same connection and
reads `tick`. The request arrived before the daemon read that count,
so the daemon has answered the request when the count has advanced by
the wait (the deadline and the margin) from the first count on. Until
then the bridge waits on: for as many milliseconds as the count still
lacks, and for 0.25 s or longer, before it asks again. It gives the
request up as before, with `RequestTimeout` and the end of the
connection, when the count has advanced that far, or when `SYS_HEALTH`
is not answered within the margin. A frame of a response in several
frames starts the wait again, also by the clock of the guest.
`sys_health` reports the number of these questions as
`guest_clock_questions` in `bridge`.

For a guest whose clock runs with that of the host nothing changes
while the daemon answers. A request that the daemon does not answer is
given up later than before: after twice the wait when the daemon
answers `SYS_HEALTH`, after the wait and the margin when it answers
nothing. The bridge has no limit of its own for this wait: a request
stays open for as long as the daemon answers `SYS_HEALTH` with a count
that has not advanced by the wait. (The wait has had two limits since
2026-12-22: "Two limits of the wait by the clock of the guest".)

**The tests** (`bridge/tests`, 960 tests, all passed). The three of
the table above, and:

| Test | What it shows |
| :--- | :--- |
| `test_request_without_response_times_out_and_the_next_one_reconnects` (changed) | a daemon that tells the tick count and does not answer the request: `RequestTimeout` after twice the wait, two questions |
| `test_request_to_a_daemon_that_answers_nothing_times_out` | `RequestTimeout` after the wait and the margin |
| `test_a_slow_guest_clock_that_passes_zero_is_waited_for` | the tick count passes from 2^32 - 1 to 0 between two questions |
| `test_each_frame_of_a_response_starts_the_wait_by_the_guest_clock_again` | four frames 0.4 s apart with a wait of 0.3 s |

**Control changes** of `client.py`, one at a time, each run against
the seven tests of the two tables and
`test_sys_reset_does_not_take_a_slow_guest_clock_for_a_restart`:

| Change | Failed |
| :--- | :--- |
| the request is never given up while the tick count is told | `test_request_without_response_times_out_and_the_next_one_reconnects` |
| a question without an answer counts as "wait on" | `test_request_to_a_daemon_that_answers_nothing_times_out` |
| a frame does not start the wait by the guest clock again | `test_each_frame_of_a_response_starts_the_wait_by_the_guest_clock_again` |
| the difference of two tick counts is not taken modulo 2^32 | `test_request_without_response_times_out_and_the_next_one_reconnects` and `test_a_slow_guest_clock_that_passes_zero_is_waited_for` |
| the tick count that ends the wait is taken from every question, not from the first | `test_request_without_response_times_out_and_the_next_one_reconnects` |

**On the guests.** No test of `tests/live` makes the clock of a guest
run slow. One measurement on each guest, with a file that is not in
the repository: the wait of the bridge for a `COM_INVOKE` was cut to
0.6 of its length (3.0 s for a deadline of 4 s), so that it passed
before the `E_TIMEOUT` of the daemon; `com_call` of `Child(7000)`
through the tool.

| | Windows 98 SE | Windows 95 retail |
| :--- | :--- | :--- |
| local server | `pending` after 4.01 s of the host, 4022 ms of the guest | `pending` after 4.21 s, 4239 ms |
| in-process server | `pending` after 4.01 s, 4020 ms | `pending` after 4.03 s, 4033 ms |
| `guest_clock_questions`, `requests_without_response`, `connections_lost`, `sessions_opened` | 1, 0, 0, 1 in both | 1, 0, 0, 1 in both |

In each of the four the late result then had the object of `Child`,
and a call through its handle returned. So the daemon answers
`SYS_HEALTH` while a COM call runs and its request waits for the
deadline. The two readings of `tick` around the call were 4020 to
4239 ms apart, for a deadline of 4000 ms.

The rate of the Windows 98 SE VM that day: 1.00 in the measurement
above (4022 ms of the guest in 4.01 s). Later, while a browser of the
host used its processors, `tick` advanced 9811, 9521 and 9800 ms in
three waits of 10.01 s without a request in between (0.980, 0.951,
0.979); in one test of the next section `pending` came after 2.61 s of
the host and 2005 ms of the guest, and its scenarios returned `pending`
5.6 s after a request with a deadline of 5 s.

**Not covered.**

* A full run on a guest with a clock that slow. The rates measured
  that day are those above, and no run of `tests/live` records whether
  the bridge asked for the count. (A run has printed the number of
  these questions since 2026-12-22: "Two limits of the wait by the
  clock of the guest".)
* The pause of 0.25 s between two questions: no test tells it from
  another pause.
* A guest whose tick count passes 2^32 (49.7 days after its start):
  the model has the case, no guest was run that long.
* The UI tools and `proc_exec` with a wait on a slow clock: they use
  the same wait of `PendingRequest`, and only the COM tool and the
  echo commands of the model were run with a rate below 1.

### The COM tools on the guests

The checks of this section were made on 2026-12-19, with the daemon of
"Arrays" (commit `8aad185`; no file of `src/` changed) and the bridge
of the section above.

**The tests.** `tests/live/test_com_tools.py` has 21 tests of the eight
COM tools. They call the tools through the MCP server of the bridge,
which runs in the process of the test (`guest_run` in `conftest.py`),
against the daemon of the guest: no model of the daemon takes part,
where "The COM tools of the bridge" above had the model only. Seven of
the functions run once with the local server `MCP9X.ModalSrv` and once
with the in-process server `MCP9X.TestSrv`.

| Test | What it shows |
| :--- | :--- |
| `test_a_json_argument_reaches_the_server_as_the_type_that_the_tool_names` (2) | 29 JSON arguments, each read by `Describe` of the test object as the type that the tool description names for its form: a bare number, text, boolean and `null`, the forms with `type` (`empty`, `i2`, `i4`, `ui1`, `r4`, `r8`, `bstr`, `bool`, `cy`, `date`, `error`, an object without a handle), a list, a list of lists, an array with a lower bound, and an array of two dimensions with and without elements |
| `test_a_value_comes_back_in_the_json_form_of_its_type` (2) | 23 arguments of `Echo` and the JSON of each result, the type of the JSON value included; a text with characters that no ANSI code page has together; an array of two dimensions with 2 rows and no columns comes back as `rows: []`, `columns: 0`, `row_count: 2`; `{type: missing}` arrives as the `VT_ERROR` 0x80020004; a method without a result gives `{type: empty}` |
| `test_a_property_is_read_and_set` (2) | `com_set` and `com_get` of `Value` by name and by the id that `com_set` returned; `LastPut` tells that a value was set with `PUT`; `Counter` through `com_call`, through `com_get` and with both flags; `com_call` of a property fails with `DISP_E_MEMBERNOTFOUND` and names the flags |
| `test_an_object_in_a_result_is_a_handle_until_its_release` (2) | the object of `Child`, of a read of `Value` and of each element of the array of `MakeObjects` is a handle that the tools take; an object as an argument is set with `PUTREF`; after `com_release` the bridge refuses the handle and sends nothing; a number that no tool returned is refused |
| `test_com_attach_returns_the_object_of_a_running_server` (1, Windows 9x) | `com_attach` fails with `MK_E_UNAVAILABLE` while no server runs; with `MODALSRV.EXE /active` two calls return two handles of the one object, in the process that `proc_exec` started; the server ends after `Quit` and the last release |
| `test_a_failed_call_names_the_hresult_the_step_and_the_excepinfo` (2) | the text of the error of `Raise` has the HRESULT with its name, the step and every field of the `EXCEPINFO`; a wrong argument type names the argument; an unknown name fails at `COM_STEP_NAME`; `com_call` of `Release` is refused with `E_BAD_ARGS` and a hint to `com_release`; an unknown class fails at `COM_STEP_CLASS`, the in-process class with `context: local` at `COM_STEP_CREATE` |
| `test_com_members_lists_the_members_of_the_test_object` (2) | the 26 entries of the test object as `TEST_MEMBERS` of `test_com.py` has them, with `name`, `kinds`, `vt`, `type`, `params` and `optional`; the filter `name` and the limit `max_items`; a member called by the id of its entry; no member was called for the list |
| `test_com_members_names_the_types_of_a_stock_class` (4) | for `Scripting.Dictionary`, `Scripting.FileSystemObject`, `WScript.Shell` and `Shell.Application`: every entry has a type name of the bridge (none is `vt N`), kinds of the four that the tools send, no more parameter names than parameters, and none of the seven ids of `IUnknown` and `IDispatch` |
| `test_a_dictionary_of_windows_through_the_tools` (1) | `Scripting.Dictionary` used as `com_members` lists it: `Add`, `Count`, `Item` read with `com_get` and an argument and written with `com_set` (the argument before the value), `Exists`, and the arrays of `Keys` and `Items` |
| `test_a_call_that_outlasts_its_deadline_returns_pending_and_its_result_later` (2) | with a request timeout of 2 s, `com_call` of `Child(6000)` returns `{pending, call, hint}`; `sys_health` has `HEALTH_COM_BUSY` and the state `ok`; `com_call` and `com_result` fail with `E_BUSY` until the call returns; then `com_result` has the object of `Child` as a handle that the tools take, also at a second read and without a number, and a `com_result` with another number tells that the result is of another call |
| `test_com_members_of_a_busy_server_returns_pending_and_the_list_later` (1) | while `COMPROBE.EXE sleepcall 6000` holds the local server in a call, `com_members` returns `pending`, and `com_result` has the whole list |

The tests of the stock classes are skipped where `com_create` fails at
`COM_STEP_CLASS`, as on Windows 95 retail, which has none of the four
classes. The test of `com_attach` and the second scenario below are
skipped under Wine: after a failure they end the server with
`proc_kill`, or do so as their subject, and under Wine the class of a
server that was ended that way could not be created for a time ("The
unload of in-process servers by the worker").

`run_com()` of the module runs every test of the module and the three
scenarios below. After the steps of a test it waits until no
`MODALSRV.EXE` runs, and the test fails when one still does after 15 s.
After a failure it closes a message box of `ShowModal` that is still
open, ends a local server that still runs with `proc_kill`, and waits
until `SYS_HEALTH` has no `HEALTH_COM_BUSY`.

**The scenarios** (`tests/live/test_scenarios.py`, three tests). The
bridge of both has the request timeout that it has without a setting,
5 s.

*A call that waits for a dialog*
(`test_a_com_call_that_waits_for_a_dialog_returns_after_a_click_on_its_button`,
with each of the two servers) is the exit scenario of Phase 3 in
`PLAN.md`: "with `MODALSRV` blocking an `Invoke`, the dialog is
dismissed through `ui_*` tools and the call completes". The steps, each
one tool call:

1. `com_create` of the class; `com_get` of `ProcessId`.
2. `com_call` of `ShowModal("close me")` returns `pending` when the
   request timeout has passed; the hint names `ui_click`.
3. `ui_find_window` with the class `#32770` and the caption `MODALSRV`
   finds one window of the process of step 1: `MODALSRV.EXE` for the
   local server, the worker of the daemon for the in-process server.
4. `ui_get_window_tree` of that window has a `Button` with the id 1;
   `ui_click` of it returns `posted: true`.
5. `com_result` with the number of step 2 fails with `E_BUSY` until the
   call has returned, then has the value 1 (`IDOK`).
6. `ui_find_window` finds no such window; `com_call` of `Counter`
   returns 1; `com_release`; no `MODALSRV.EXE` runs.

*A local server that does not return*
(`test_a_local_server_that_does_not_return_is_ended_with_proc_kill`,
Windows 9x): `com_call` of `Sleep(120000)` returns `pending` and the
hint names `proc_kill`; `proc_list` has one `MODALSRV.EXE`, with the
process id that `ProcessId` returned; after `proc_kill` of it
`com_result` has the status `E_HRESULT` with 0x800706BE
(`RPC_S_CALL_FAILED`) at `COM_STEP_INVOKE` and the note that the server
process ended while the call waited; a call through the handle fails
with 0x800706BA (`RPC_S_SERVER_UNAVAILABLE`) and the text that the
handle still needs `com_release`; after the release `com_create` starts
a new server.

**Control changes**, one at a time, each run against the named test on
Windows 98 SE and taken back:

| Change | Failed |
| :--- | :--- |
| `comjson.py`: a result of two dimensions without elements has no `row_count` | `test_a_value_comes_back_in_the_json_form_of_its_type`, both servers |
| `comjson.py`: the objects inside an array of a result are not added to the handles of the bridge | `test_an_object_in_a_result_is_a_handle_until_its_release`, both servers ("is no handle of the session") |
| `tools_com.py`: the object of a late result is not added to the handles of the bridge | `test_a_call_that_outlasts_its_deadline_returns_pending_and_its_result_later`, both servers |
| `tools_com.py`: `com_release` leaves the handle with the bridge | `test_an_object_in_a_result_is_a_handle_until_its_release`, both servers: the daemon refused the handle with `E_BAD_ARGS`, where the test expects the refusal of the bridge |
| the scenario of the dialog does not call `ui_click` | both tests of the scenario, in the wait for the late result ("call 6 runs after 30 s") |
| the scenario of the server does not call `proc_kill` | the test, in the same wait |

The run of the 24 tests on that guest after these six passed.

**What `com_members` returned for the stock classes.** Windows 98 SE:

| Class | Type | Entries | Types (`vt`) | Most parameters |
| :--- | :--- | ---: | :--- | ---: |
| `Scripting.Dictionary` | `IDictionary` | 14 | `I4` (3), `BOOL` (11), `VARIANT` (12), `VOID` (24), `USERDEFINED` (29) | 2 |
| `Scripting.FileSystemObject` | `IFileSystem` | 25 | `BSTR` (8), `BOOL` (11), `VOID` (24), `PTR` (26) | 4 |
| `WScript.Shell` | `IWshShell` | 9 | `BSTR` (8), `DISPATCH` (9), `VARIANT` (12), `INT` (22), `VOID` (24), `PTR` (26) | 4 |
| `Shell.Application` | `IShellDispatch` | 23 | `DISPATCH` (9), `VOID` (24), `PTR` (26) | 4 |

Wine: `IDictionary` with 14 entries, `IFileSystem3` with 27,
`IWshShell3` with 15 and `IShellDispatch6` with 39 entries and at most
5 parameters. The types are those of the table; `WScript.Shell` has
`BOOL` as well, and `Shell.Application` `I4`, `BOOL` and `VARIANT`.
`Item` of `Scripting.Dictionary` has the three kinds `get`, `put` and
`putref` on Windows 98 SE and under Wine. The members of the model of
the bridge tests (`fakecom.py`) have none of the types `INT` (22),
`PTR` (26) and `USERDEFINED` (29).

**A failure under Wine and the tests after it.** After a failure the
steps of `run_com()` end a local server that still runs with
`proc_kill`. Under Wine the later tests that create the local server
then fail with 0x800706BA, in `test_com_tools.py` and in
`test_scenarios.py`. Of such a run the first failure is the one to
read. One run under Wine, made while the tests were written, shows it:
the first test with the local server failed by a fault of a helper of
the tests, and `com_create` of the local server failed with 0x800706BA
in each of the 8 later tests that called it. The cleanup of
`test_get_active_attaches_to_a_running_server`, the last test of
`test_com.py`, ends the server in the same way when that test fails
before its `Quit`; the comment of the test says so.

**A limit of the address space and Wine.** The first full run under
Wine for this section had `ulimit -v 8000000` before
`tools/headless.sh tools/wine-smoke.sh`, and one test failed
(1 failed, 289 passed, 31 skipped):
`test_memory_of_the_daemon_starts_with_the_exe_header`.
`proc_read_memory` of the worker at 0x400000 returned the first bytes
of an ELF file for x86-64 with the entry address 0x7D7D00000000, not
the `MZ` of the EXE, and the run had printed "preloader: Warning:
failed to reserve range 0000000000110000-0000000200000000". That test
alone passed without the limit, without the warning, and failed with
the limit, with the warning. The outputs of the runs under Wine for
the four sections before these two were kept, and none has the
warning. `tools/wine-smoke.sh` now takes
`PYTEST_VMEM_KB` and sets the limit for pytest alone (`prlimit --as`):
with 8000000 the test passed and no warning was printed; with 60000 the
pytest command ended at once with an error of `uv`, after the daemon
had started. The figures of the stock classes under Wine above are
from a run of the 24 new tests with the limit before the script
(22 passed, 2 skipped); the two full runs of the table below had
`PYTEST_VMEM_KB=8000000`.

**Other changes of this section.**

* The fixture `com_servers` has session scope: three modules use the
  two servers, and a run copies and registers them once. Two control
  runs with the scope of a module passed on Windows 98 SE as well: 7
  tests of the three modules, and the whole of `tests/live` (319
  passed, 2 skipped, 294 s). So no test depends on the wider scope
  there. Windows 95 retail and Wine were not run with the scope of a
  module.
* `tools/wine-smoke.sh` registers no fixture: `com_servers` does that
  through the daemon, under Wine as on the guests.
* The description of `com_members` says that the list of an object
  with a dual interface is its dispatch view and has no functions of
  `IUnknown` and `IDispatch`.
* The comment of `test_get_active_attaches_to_a_running_server` said
  that no test creates the local server after it. That holds for the
  tests of `test_com.py` only now.

**The results.** `tests/live` has 321 tests. The daemon on the guests
was the debug build of `8aad185` in every run; no daemon was replaced
in the session.

| Check | Result |
| :--- | :--- |
| `make`, `make hosttest`, `make check-proto`, `make cppcheck`, `make analyze`, `make lint` | passed; `make hosttest` has 1437 checks |
| `bridge/tests` | 960 passed |
| `make fixsmoke` | passed |
| `tests/live` on Windows 95 retail, debug build | 306 passed, 15 skipped (13 of them the tests of the stock classes), 301 s |
| `tests/live` on Windows 98 SE, debug build | 319 passed, 2 skipped, 302 s |
| `tests/live` under Wine, debug build | 290 passed, 31 skipped, 301 s, no heap message |
| `tests/live` under Wine, release build | 263 passed, 58 skipped, 250 s, no heap message |

The runs on the two guests were made at the same time. Under Wine the
2 tests named above are skipped beside the 29 and 56 of "Arrays".

**The shutdown.** Both guests reached the screen "It's now safe to
turn off your computer" at the first `vmctl.py VM shutdown`. What
`SYS_HEALTH` reported before it, and what the sessions held:

| | Windows 98 SE | Windows 95 retail |
| :--- | :--- | :--- |
| `tick` | 4311590 (72 minutes) | 1745678 (29 minutes) |
| `restarts` of the worker | 18 | 9 |
| replacements of the daemon | none | none |
| full runs of `tests/live`, with the tests that raise an exception in the worker and those that end a process | 2 (that of the table, and the control run with the scope of a module) | 1 |
| other runs | the 24 new tests twice, the six control changes above, the control run of 7 tests, the measurement of "The wait of the bridge and the clock of the guest" | the 24 new tests once, the same measurement |

For the `FatalExit` of Windows 98 SE ("Arrays") this is one shutdown
after a session without a replacement of the daemon and with the tests
of faults. It decides nothing alone.

**Not covered.**

* `sys_reset` as the way out of a call that does not return in an
  in-process server, the third step of the hint of a `pending` result:
  no test of `tests/live` restarts Windows.
* The late result of a creation or of a release through the tools.
  `com_create` of the local server returned `pending` under Wine when
  it had the request timeout of 2 s; the tests with a short request
  timeout now give it 15 s more, and none reads such a result.
* `com_attach` and the scenario with `proc_kill` under Wine (skipped).
* The stock classes on Windows 95 retail, which has none of the four:
  on that system the tools ran with the two servers of the project
  only.
* `ui_window_action` with `close` as the way to close the dialog, which
  the hint names beside `ui_click`: only the steps after a failure call
  it, and no test checks its outcome.
* A run of these tests on a guest whose clock is slow: see "Not
  covered" of the section above.
* The other five systems of the full test set. (On 2026-12-22 the
  tests ran on the other five systems of the bench, except the scenario
  with `proc_kill` on Windows 98 and the tests of the stock classes on
  the two Windows 95 OSR2, which are skipped there:
  "The runs on the seven systems".)

## The full test set (2026-12-22)

This chapter is the record of the last step of Phase 3: what was
changed and measured before `tests/live` ran on every system of the
bench, and the runs themselves. The bench has the six systems of the
full test set (`PLAN.md`, section 8) and the Polish Windows 95 OSR2
("The VMs"). "The runs on the seven systems" has the results of
`tests/live` with one build of the daemon, and "What the tests saw"
has the outcomes and values that the tests of those runs added to the
summary of a run.
"The generated `proto.py` and the formatter" records a change that was
made after those runs.

### Two limits of the wait by the clock of the guest

"The wait of the bridge and the clock of the guest" lets the bridge
wait on while the tick count of the guest has not counted the wait.
Without a limit on the clock of the host, that wait has no end for a
guest whose tick count does not advance while its daemon still answers
`SYS_HEALTH`, and it lasts longer the slower the clock is.
`PendingRequest` in `client.py` has two limits, both on the clock of
the host:

* The request is given up when two answers to the question for the
  tick count carry the same count and are at least 1 s apart
  (`_TICK_STALL`). The text of the error then ends with "and the tick
  count of the guest does not advance". When two answers less than 1 s
  apart carry the same count, the bridge waits on.
* The request is given up when 4 times the wait of the bridge have
  passed since it was sent, or since the last frame of its response
  (`_WAIT_CAP`). The text then ends with "in 4 times the wait of the
  bridge". The response of a guest whose clock runs at a quarter of
  the host's rate, or faster, arrives within that time. The bridge
  takes the first tick count after one wait of its own, so a clock at a
  third of the host's rate, or faster, has counted the wait within
  those 4 waits.

Three tests of `bridge/tests/test_client.py` use the clock of the
model, and each fails with one control change of `client.py`:

| Test | The model | Control change that fails it |
| :--- | :--- | :--- |
| `test_a_guest_clock_that_stands_ends_the_wait` | the tick count does not advance; `_TICK_STALL` set to 0.25 s | a count that does not advance does not end the wait |
| `test_a_guest_clock_that_stands_for_a_short_time_is_waited_for` | the count is the same in two answers 0.3 s apart and advances after them | the wait ends at the first answer with the same count |
| `test_the_wait_for_a_response_ends_after_four_waits_of_the_bridge` | the clock runs at 0.1 of the host's rate | the wait has no upper limit |

No guest was seen with a tick count that does not advance or with a
rate below 0.25, and no test of `tests/live` makes one: the two limits
are tested with the model only.

A run of `tests/live` prints what its bridge clients counted, in one
line before the list of the failed and skipped tests. The line has
`bridge clients`, `questions for the guest clock` and
`requests without a response`; the last counts the requests that a
client gave up because no response came (`conftest.py`).

### Two reviews of the COM part

Before the runs on the seven systems the COM part of the daemon and of
the bridge was read twice, as it was at commit `49ac6c5`.

**The texts against the code.** The first review compared the
statements of `docs/PROTOCOL.md` (COM), of the comments of
`proto/mcp9x.def`, of the texts and docstrings of `tools_com.py` and
`audit.py` and of the docstring of the model (`bridge/tests/fakecom.py`)
with `src/daemon/com.c`, `comvar.c`, `net.c` and `jobs.c`. It reported
19 statements that differed from the code, and 18 of them were
corrected, in `PROTOCOL.md`, `mcp9x.def`, `tools_com.py`, `audit.py`
and `fakecom.py`. These are changes of text, and two tests of
`bridge/tests/test_tools_com.py` that compare a hint expect the
corrected words. The bridge also has a text for 0x800706BF, the
HRESULT that Windows 95 returns for a call to a server that ended
while no call waited. One of the reported differences was not
corrected: at the end of a session that holds no object and has no
request and no late result, the model does nothing, and the daemon
counts the session as ended and wakes the `com` worker. No test checks
this difference.

**The behaviour.** The second review read the same commit for
responses that give a client false information, and for objects that a
client cannot reach any more. It reported two cases.

* **No memory for the first frame of a long response.** When a
  response took several frames, `respond()` of `net.c` built its first
  frame in a second block of the size of a frame, and it answered
  `E_TOO_LARGE` when it got no such block. The call of a COM request
  had run by then: the client had an error without handles, and the
  objects of the response stayed handles of its session. In the build
  of the repository the first frame is built in the block of the frame
  itself (`conn_frame2`), from the 4 bytes of the total length and the
  first part of the payload. Without memory for that block the
  connection is dropped, as for every other frame, and the end of the
  session releases the objects. A control build that does not copy the
  4 bytes failed 4 tests under Wine, and the build of the repository
  passed them: `test_file_larger_than_one_request`,
  `test_response_above_the_cap_arrives_in_several_frames`,
  `test_large_responses_arrive_whole` and
  `test_bridge_client_runs_a_session`. No test makes the daemon fail
  to get the memory for a frame.
* **A tool call that the MCP client gives up while its COM request
  waits** ("The COM tools of the bridge", "Not covered"). The bridge
  drops the response of that request when it arrives. The objects of
  the response stay handles of the session and count against
  `COM_MAX_HANDLES` (1024).
  The bridge has no record of their numbers, no tool lists the handles
  of a session, and only the end of the session releases them. This
  holds for `com_create`, `com_attach`, `com_call` and `com_get`. A
  `com_result` that is given up can be called again while the daemon
  keeps that late result. When the late result of another call has
  replaced it, its objects are handles of the session that the bridge
  does not know. The bridge has no rule for this case, and no test
  makes it.

### Windows 98 (4.10.1998): after a server process was ended by force

The failure was found on 2026-12-22 in the first run of `tests/live`
on the Windows 98 VM (4.10.1998), with the daemon of "Arrays": 13 tests
failed and 7 of them failed again in their teardown. All of them use
the local server `MODALSRV.EXE`, and the first is the test after
`test_a_server_that_is_ended_during_a_call`. Twelve failed at the
creation of an object of that server with 0x800706BA. Seven of the
twelve are tests of `test_com.py`, and the response in each of them
has the step `COM_STEP_CREATE`; five make the object through
`com_create`. `test_get_active_attaches_to_a_running_server` found no
active object within 20 s. The teardown found a `MODALSRV.EXE` that ran
without a client.

**The measurement.** A script of the bench sent the requests through the
client of the bridge and read `PROC_LIST` after each of them. A round
is: `COM_CREATE` of `MCP9X.ModalSrv`, `PROC_KILL` of the server process
while the object is held, `COM_RELEASE`, twice the sequence of
`COM_CREATE`, `Counter` and `COM_RELEASE`, then `PROC_KILL` of every
`MODALSRV.EXE` that still runs. A round whose first `COM_CREATE` failed
has no object and ends no server in its second step. The table counts
the `COM_CREATE` of ten rounds on Windows 98 and of eight on the other
systems, by whether the new server process had the id of a process that
`PROC_KILL` had ended before in the same worker of the daemon.

| System, `OLE32.DLL` | Server on the id of an ended process | Server on another id |
| :--- | :--- | :--- |
| Windows 98, 4.10.1998, 4.71.1719, first series | 10, all failed with 0x800706BA | 20, all made an object |
| the same, second series | 10, all failed with 0x800706BA | 20, all made an object |
| Windows 98 SE Polish, 4.10.2222, 4.71.2900 | 15, all made an object | 9, all made an object |
| Windows Me, 4.90.3000, 4.71.3328 | 18, all made an object | 6, all made an object |
| Windows 95 OSR2 English, 4.00.1111, 2.10.35.36 | 8, all made an object | 16, all made an object |

On Windows 98, `RPCRT4.DLL` and `RPCSS.EXE` are 4.71.1718; on Windows
98 SE they are 4.71.2900.2 and 4.71.2900.

The following was also seen on Windows 98:

* The failed `COM_CREATE` returned within 0.03 s. OLE had started a
  `MODALSRV.EXE` for it. That process kept running, and no later
  `COM_CREATE` got an object from it: each started a server of its own.
* A `COM_CREATE` sent directly after a failed one, with no `PROC_KILL`
  between the two, made an object: 20 of 20 in the two series.
* After `PROC_KILL` of the server that a failed creation had started
  and that was still running, the next creation failed again when its
  server had the id of the server that `PROC_KILL` had ended. Without
  that `PROC_KILL` the running process keeps the id, and the creations
  after it made objects.
* While `NOTEPAD.EXE` ran with the id of the ended server, two
  creations made objects, each with the server on another id. After
  `PROC_KILL` of that Notepad the next creation had the server on the
  id again and failed (one run).
* A new worker of the daemon (after `DBG_EXIT`) made two objects with
  the server on the id of a server that the worker before it had ended.
  A Notepad had that id when the new worker started, and the new worker
  ended it with `PROC_KILL` before the two creations (one run).
* In another run a new worker had that id itself, after the two
  servers of the previous item had ended with their objects. The first
  `COM_CREATE` of this worker failed with 0x800706BA, and its server,
  on another id, kept running without a client; the second made an
  object.
* With a control build of the daemon that keeps the handle of a
  process it ended (see below), the worker that followed had the id of
  the server that was ended last. Its first `COM_CREATE` did not return
  within the deadline of 20 s, and the requests after it got `E_BUSY`.
  The two workers after it, each started by `DBG_EXIT` and each with
  that same id, did the same.
* `COMPROBE.EXE basic`, started while the id of an ended server was
  free, had that id: its `CoCreateInstance` of the local server had not
  returned after 60 s (one run).
* After a restart of Windows and before any `PROC_KILL`, 10 creations
  were made and 4 new workers were started with `DBG_EXIT`, and nothing
  failed.
* `PROC_KILL` ended a `NOTEPAD.EXE` that had opened no dialog, ten
  times, and two creations followed each time: all 20 made an object, 2
  of them with the server on the id of an ended Notepad.

What state OLE keeps, and where, was not measured; the files of OLE
were not read.

**A daemon that keeps the handle.** A control build whose `PROC_KILL`
does not close the handle of the process it ended made an object in all
30 `COM_CREATE` of ten rounds, and no server of that run had the id of
an ended process; with the build of "Arrays", 10 of 30 `COM_CREATE`
failed in each of the two series of the table. There are two reasons
not to have the daemon keep the handle. The handles close when the
worker ends, and the worker that followed had one of the ids at once;
in that case a creation did not return (the item above about the
control build). And the control build answered a second `PROC_KILL` of
the id of an ended process with `OK`, where the build of "Arrays"
answered it with `E_WIN32` 87. The daemon therefore has no rule for
this system.

**The note of the bridge.** On a guest whose hello has the platform
Windows 9x and the version 4.10.1998, the COM tools add a note: after
`proc_kill` of a COM server process, restart Windows with `sys_reset`
before the next `com_create` or `com_attach` of a local server. The note
follows the texts that name `proc_kill` for a server process (the hint
of a `pending` result, the hint of `E_BUSY` of a COM tool and of
`com_result`, the text after a session that ended during a request of a
COM tool or of `com_result`, the refusal of a handle from a session that
has ended) and the error of a `com_create` or `com_attach` that fails
with 0x800706BA. On another system the COM tools add nothing to these
texts. `bridge/tests/test_tools_com.py` has three tests of it, each for
the hellos of Windows 98, 98 SE and Me. Each of nine control changes
fails at least one of them: the note on every system, the note removed
from one of the six places (six changes), the note removed from a
creation that fails with the HRESULT, and the note added to a creation
that fails with any HRESULT.

**The tests on Windows 98.** On 4.10.1998 `tests/live` skips the five
tests that end the process of the local server with `PROC_KILL`, each
with a skip message that gives this failure as the reason:
`test_a_server_that_is_ended_during_a_call`,
`test_a_local_server_outlives_the_worker_that_was_its_client` (2),
`test_the_members_of_an_object_whose_server_is_gone` and
`test_a_local_server_that_does_not_return_is_ended_with_proc_kill`.
No other test ends a `MODALSRV.EXE` that works: the teardown of the
COM tests and of the tool tests ends one only when it still runs after
the test, which is a failure of that test. In four places a test has
closed the program before the call of `PROC_KILL` or `proc_kill`
(`test_get_active_attaches_to_a_running_server`, and the scenarios
with Notepad, the Registry Editor and `HANG32`). These places end a
process only when `PROC_LIST` still shows it, and the scenarios first
wait up to 5 s for it to end.

### The COM fixtures on five more systems

The measurements of "Values and `COM_INVOKE`" and of "Arrays" were made
on Windows 95 retail and Windows 98 SE. On 2026-12-22
`tools/comprobe_run.py` ran the steps `setup`, `modalcli`, `values`,
`cleanup` and `m9stock` on Windows 98, Windows Me, the English and the
Polish Windows 95 OSR2 and the Polish Windows 98 SE, with the daemon and
the fixtures of "Arrays". The records are
`records/comprobe/<system>-step9` and the `.log` beside each.

* **`MODALCLI`.** `MODALCLI.TXT` has 378 lines on each of the five.
  With the times and the process and thread ids taken out, the five
  files are equal to each other and to the file of Windows 98 SE of
  "Arrays" (`win98se-arrays`). The five systems, the two Windows 95
  OSR2 among them, therefore follow the column of Windows 98 SE in both
  tables of "Arrays". Arrays of 0 x 268435455 and of 268435455 x 0 are
  made, passed to the server and returned. `SafeArrayCreate` gives no
  array of 0 x 268435456 and makes one of 268435456 x 0. Arrays of
  `VT_I1`, `VT_UI2`, `VT_UI4`, `VT_INT` and `VT_UINT` are made, by the
  local and by the in-process server. `COM_MAX_COUNT` (268435455) is
  not changed.
* **`values`.** The answers of the daemon are the same on the five
  systems, apart from handles and process ids. `Exotic(1)`, `(2)` and
  `(3)` were returned as `COERCED` with the texts `65535`,
  `4000000000` and `-5`, with the local and with the in-process
  server.
* **The two tables of the tests.** `converts_other_types()` and
  `makes_other_arrays()` of `tests/live/test_com.py` have the builds
  4.00.950 (no), 4.00.1111 (yes), 4.10.1998 (yes), 4.10.2222 (yes) and
  4.90.3000 (yes).
* **The stock classes** (`m9stock`). On the two Windows 95 OSR2 none
  of the four is registered. On Windows 98 and the Polish Windows 98
  SE the type information of the four equals that of Windows 98 SE
  (`win98se-stock`, "`COM_MEMBERS`"), apart from times and ids. On
  Windows Me `Scripting.Dictionary` is the same.
  `Scripting.FileSystemObject` has 34 functions there and 32 on
  Windows 98 SE; the two additional functions are `GetStandardStream`
  and `GetFileVersion`. The type information of `WScript.Shell` and of
  `Shell.Application` differs too. The two descriptions of
  `WScript.Shell` have 3 and 19 functions on Windows Me and 9 and 16 on
  Windows 98 SE. The two descriptions of `Shell.Application` have 1 and
  40 functions on Windows Me and 23 and 30 on Windows 98 SE.

### Windows Me: two tests

The first run of `tests/live` on the Windows Me VM (2026-12-22, the
daemon of "Arrays") had 316 passed, 2 failed and 3 skipped. Both
failures came from expectations of the tests, and these expectations
were changed.

**An object from a second server process.** The test
`test_a_local_server_outlives_the_worker_that_was_its_client`, in its
case `object held`, ends the worker with `DBG_CRASH` while the worker
holds an object of the local server, and has the next worker create an
object. In the first run of `tests/live` the server of the first worker
still ran, and `PROC_LIST` had no other. The new object reported another
process id (`ProcessId`): OLE had started a second `MODALSRV.EXE` for
it. 24 more creations by a new worker after `DBG_CRASH` were checked for
this, and each got its object from the server that ran:

| Runs | Creations after the end of a worker |
| :--- | :--- |
| the full run | 2, one of them from a second process |
| the two cases of that test and `test_a_server_that_is_ended_during_a_call`, three times | 6 |
| `test_com.py`, twice | 4 |
| a script of the bench (`COM_CREATE`, `DBG_CRASH`, `COM_CREATE`, with `PROC_LIST` after each): 4 runs, 6 runs without the wait of 4 s for the next worker, 3 runs after a server that `PROC_KILL` had ended in a call | 13 |

On Windows Me the test accepts an object from a second process when
`PROC_LIST` has both processes. It requires in every case that only
the first server runs 3 s after the release of that object. Whether
the second process ends with the release was not seen: the only run
with a second process ended at the comparison of the ids. On the other
systems the test requires that the object come from the process of the
first server.

`pytest -q` does not show what a passed test printed, so the summary of
a run has one line for each case of the test that got its new object,
after the line about the bridge clients. The line begins with `seen:`
and the name of the test, and says whether the object came from the
server process that was already running or from a second process, with
the process ids ("What the tests saw" has the lines of the other
tests). At its end the test ends the
first server with `PROC_KILL`, because nobody can release the object
of the worker that ended. In the same way it ends every other
`MODALSRV.EXE` that still runs. Such a process runs at that point only
after a failure of the test.

**A DLL in an Explorer window.**
`test_explorer_shows_the_entries_that_fs_list_reports` takes the files
of five types (`.sys`, `.dll`, `.vxd`, `.386`, `.drv`) as hidden by
the Explorer. The Explorer of Windows Me listed `TESTSRV.DLL`, a file
that `tools/comprobe_run.py` copies to the folder of the test
(`C:\MCP9X`). On Windows Me the test expects a `.dll` file in the
list. What that Explorer does with a file of the other four types was
not seen.

With the two changes, a run of the two cases of the first test, of
`test_get_active_attaches_to_a_running_server` and of
`tests/live/test_scenarios.py` had 10 passed and 1 skipped on Windows
Me. The skipped test is the one for the folder made through the menu
(item 14 of section 10 of `PLAN.md`).

### The runs on the seven systems

**The build.** `make` built the daemon once from the sources of commit
`c469008`, and every run of this section used the two files of that
build: the debug build `build/debug/MCP9X.EXE` (77312 bytes) and the
release build `build/MCP9X.EXE`.

| File | SHA-256 |
| :--- | :--- |
| `build/debug/MCP9X.EXE` | `9754c9f32b387822ecbb27e7c18777b6ff6fd680ced54a1498e984ca02c8c1b3` |
| `build/MCP9X.EXE` | `ac56361443e557184c6af9d150013761f95bea874f274fc11ff18a621915926f` |

A checksum identifies one built file: a later build of the same code
can have another checksum. A build made after a change of one comment
in `net.c` differed from the build before it in 2 bytes, at the file
offsets 0x88 and 0x89. The PE header begins at 0x80, and the two bytes
lie in its time stamp. `make` ran again as the first gate and linked
nothing: the checksums of the two files were the same before the gates
and after the runs under Wine. Commit `97ba69a` changed the `lint`
target of the `Makefile`, and the two rules that link the daemon name
the `Makefile` among their prerequisites: a `make` after that commit
links the two files again. No `make` built the daemon again after
that commit. The two runs under Wine with the test files of that
commit used copies of the two files, made before the gates, and
`sha256sum` gave the checksums of the table for the copies before and
after these runs. The guests ran the file that `tools/deploy.py` had
put on them before their first run.

**The gates.** The gates ran with the sources of commit `c469008` and
with those two files. `make lint` and the two runs under Wine were
repeated after each of the two changes of test files that "The guests"
names, and the table has the last runs, with the test files of commit
`97ba69a`. No file of the daemon or of the bridge changed between
`c469008` and `97ba69a`. A later commit, `25ed82b`, added an empty line
and a comment to one file of the bridge
("The generated `proto.py` and the formatter").

| Gate | Result |
| :--- | :--- |
| `make`, `make check-proto`, `make cppcheck`, `make analyze`, `make lint`, `make fixsmoke` | exit status 0 |
| `make hosttest` | 1437 checks, 0 failed |
| `bridge/tests` | 972 passed |
| `tests/live` under Wine, debug build | 290 passed, 31 skipped, 298 s, no heap message |
| `tests/live` under Wine, release build | 263 passed, 58 skipped, 248 s, no heap message |

**The guests.** `tools/deploy.py` put the debug build on each of the
seven guests. For this section `tests/live` ran on each of them three
times on 2026-12-22: with the test files of commit `c469008`, with
those of `10151a7` and with those of `97ba69a`. `10151a7` changed two
test files, for the line that
`test_a_local_server_outlives_the_worker_that_was_its_client` adds to
the summary of a run ("Windows Me: two tests"). `97ba69a` changed five
test files and the `lint` target of the `Makefile`, for the lines of
the other tests ("What the tests saw"). No test failed in any of the
21 runs, and each system had the counts of passed and skipped cases of
the table below in its three runs. The table has the third runs. Each
guest was started for its second run and again for its
third run, so no daemon was replaced in those sessions of Windows and
no process had been ended by force in them before the run. The file
`C:\MCP9X\MCP9XD.EXE`, read back from each guest before each of these
two runs, had the SHA-256 that "The build" gives for
`build/debug/MCP9X.EXE`. The seven runs with the test files of one
commit were made in two rounds. Four guests ran at the same time in
the first round, and three guests ran in the second. Each guest had
its own `pytest` process. `tests/live` has 321 test cases.

| System | Build | Passed | Skipped | Time | `restarts` after the run | Shutdown |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Windows 95 retail | 4.00.950 | 306 | 15 | 305 s | 9 | safe |
| Windows 95 OSR2 | 4.00.1111 | 306 | 15 | 300 s | 9 | safe |
| Windows 95 OSR2, Polish | 4.00.1111 | 306 | 15 | 296 s | 9 | safe |
| Windows 98 | 4.10.1998 | 314 | 7 | 316 s | 7 | safe |
| Windows 98 SE | 4.10.2222 | 319 | 2 | 318 s | 9 | safe |
| Windows 98 SE, Polish | 4.10.2222 | 319 | 2 | 352 s | 9 | safe |
| Windows Me | 4.90.3000 | 318 | 3 | 325 s | 9 | the machine powered off |

No test failed on any of the seven systems. After each run `SYS_HEALTH`
reported `flags` 0, `jobs_pending` 0, `jobs_abandoned` 0 and
`ui_stall_ms` 0.

**The skipped test cases.** Each has a reason that the run printed:

| Skipped on | Cases | Tests | Reason |
| :--- | :--- | :--- | :--- |
| all seven systems | 1 | `test_a_server_that_the_first_call_leaves_loaded_is_unloaded_by_the_second_call` | the test takes 12 minutes on Windows 98 SE and runs only with `--long-tests` |
| all seven systems | 1 | `test_memory_write_needs_the_class_on_the_daemon` | the test needs a daemon without the write class `procmem`, and the daemons of the bench have that class on |
| the three Windows 95 systems | 13 | the four cases each of `test_the_members_of_a_stock_class_are_those_that_invoke_takes`, `test_addref_and_release_of_a_stock_class_are_not_called` and `test_com_members_names_the_types_of_a_stock_class`, and `test_a_dictionary_of_windows_through_the_tools` | none of the four stock classes is registered on these systems |
| Windows 98 | 5 | `test_a_server_that_is_ended_during_a_call`, the two cases of `test_a_local_server_outlives_the_worker_that_was_its_client`, `test_the_members_of_an_object_whose_server_is_gone` and `test_a_local_server_that_does_not_return_is_ended_with_proc_kill` | the test ends the local server with `PROC_KILL` ("Windows 98 (4.10.1998): after a server process was ended by force") |
| Windows Me | 1 | `test_explorer_makes_a_folder` | the id of File > New > Folder is not known on that system (`PLAN.md`, section 10, item 14) |

**The restarts of the worker.** Nine test cases end the worker
process, and the supervisor started the next worker after each:

* the three cases of
  `test_worker_restarts_and_the_bridge_client_reconnects` (`DBG_EXIT`,
  `DBG_CRASH`, `DBG_HANG_NET`),
* `test_a_handle_of_an_earlier_worker_is_no_handle`,
* the two cases of
  `test_an_exception_of_a_server_at_its_unload_ends_the_worker`,
* `test_an_exception_at_the_unload_after_a_session_end_ends_the_worker`,
* the two cases of
  `test_a_local_server_outlives_the_worker_that_was_its_client`.

The last two are among the cases skipped on Windows 98, where the
daemon counted 7 restarts. The other seven cases passed on that
system: on Windows 98, as on the other six systems, a new worker
created objects after a worker that had initialized OLE was ended.

**The line about the bridge clients.** The run of the debug build on
six of the seven guests and the run under Wine printed the line below.
The line of the run on the Polish Windows 98 SE had 3 questions for
the guest clock ("What the tests saw" has that run):

```
bridge clients: 69, questions for the guest clock: 1, requests without a response: 1
```

The one request without a response is the request of the case `hang`
of `test_worker_restarts_and_the_bridge_client_reconnects`: after
`DBG_HANG_NET` the daemon sends no response, and the bridge client asks
for the tick count once before it gives the request up. With the
release build, where that test is skipped, the run under Wine printed
0 for both counts. In a run with 1 question, the count shows that no
other request of the 69 bridge clients waited for the whole wait of
the bridge. The line counts the clients of the bridge (`GuestClient`);
the requests that a test sends over a connection of its own (`Link` in
`conftest.py`) are not in it.

**The server after the end of a worker.**
`test_a_local_server_outlives_the_worker_that_was_its_client` runs on
six of the seven systems. In the second and in the third run on each
of the six, Windows Me among them, the next worker got its object from
the server process that was already running, in both cases of the
test. None of these runs had a second server process. The first run on
Windows Me, with the test files of `c469008`, passed, and its output
does not say which process the object came from.

**The shutdown.** After its run each guest was shut down with
`vmctl.py VM shutdown`. Six guests reached the screen "It's now safe to
turn off your computer" at the first call. Windows Me powered the
machine off, and the emulator ended.

### What the tests saw

Some tests accept more than one outcome. A request that ends at its
deadline is answered with its result or with `E_TIMEOUT`, and a test
of such a request passes in both cases. Other tests measure a time or
a count that no assertion fixes. Before commit `97ba69a` these tests
printed the outcome or the value, with 23 calls of `print()` in four
modules. `pytest -q` does not show what a passed test printed, and the
runs that this chapter records are made with `-q`, so their saved
output did not have what these tests printed.

With commit `97ba69a` a test passes the outcome or the value as a text
to `seen_in_this_run()` of `tests/live/conftest.py`. The summary of a
run has one line for each text, after the line about the bridge
clients:

```
seen: test_a_creation_that_outlasts_its_deadline: answered with the handle, not with E_TIMEOUT
```

The line has the name of the test with its parameters. A line that
tests add more than once is in the summary once, with the number of
times that they added it. A test adds its line after the assertions
that make the text true. One line is an exception: that of
`test_members_of_a_server_that_another_client_keeps_in_a_call` is
added before the assertion that the last request found the server in
the call of the probe. `make lint` reports a call of `print()` in
`tests/live` (`ruff`, rule T201). On the test files of commit
`8dfb814` that check reported the 23 calls, and on those of `97ba69a`
it reported none.

**Two texts that said more than their test measures.** The two tests
of a request that is rejected until its deadline of 1.5 s printed "the
rejection came before the deadline" when the rejection was the answer
to the request. The answer does not show that. The net thread of the
daemon collects the requests that have finished and then checks the
deadlines, once in a pass of its loop, and a pass waits up to 200 ms
(`POLL_MS` in `net.c`). A rejection that comes after the deadline and
before the next check is the answer to the request too. The line of
these two tests says whether the rejection was the answer to the
request or the late result after `E_TIMEOUT`, and gives the number of
milliseconds, by the clock of the guest, within which the answer came.
The line of `test_a_creation_that_outlasts_its_deadline` says that the
request was answered with the handle, where the test printed that the
server had started within the deadline.
"The deadlines of COM requests and the late result" records the two
wordings that the tests printed before commit `97ba69a`.

**The lines of the runs.** The lines are those of the runs in the
tables of "The runs on the seven systems". A run on one of the three
Windows 95 systems had 17 lines, the run on Windows 98 had 31, and the
runs on Windows 98 SE, the Polish Windows 98 SE and Windows Me had 34
each. Under Wine the debug build had 27 lines and the release build
had 25. No line was added more than once in any run.

The first table has the outcomes of the tests that accept more than
one:

| Test | Windows 95 retail | Windows 95 OSR2 | Windows 95 OSR2, Polish | Windows 98 | Windows 98 SE | Windows 98 SE, Polish | Windows Me | Wine, debug build |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `test_a_creation_that_outlasts_its_deadline` (deadline 50 ms): the request was answered with | the handle | the handle | the handle | the handle | the handle | the handle | the handle | `E_TIMEOUT`, and the handle was in the late result |
| `test_a_call_that_is_rejected_until_its_deadline_ends_as_rejected`: the rejection was the answer, within | 1428 ms | 1435 ms | 1428 ms | 1469 ms | 1473 ms | 1472 ms | 1471 ms | skipped |
| `test_members_that_are_rejected_until_the_deadline`: the rejection was the answer, within | 1433 ms | 1430 ms | 1430 ms | 1476 ms | 1469 ms | 1470 ms | 1470 ms | skipped |
| `test_a_local_server_outlives_the_worker_that_was_its_client`, both cases: the next worker got its object from | the server process that was already running | the running process | the running process | skipped | the running process | the running process | the running process | skipped |
| `test_the_members_of_an_object_whose_server_is_gone`: `COM_MEMBERS` and `COM_INVOKE` failed with | 0x800706BF | 0x800706BF | 0x800706BF | skipped | 0x800706BA | 0x800706BA | 0x800706BA | skipped |
| `test_a_call_that_ends_at_its_deadline_gives_its_object_once`, local server: number of `OK` answers to the 8 calls of 300 ms | 7 | 7 | 6 | 8 | 7 | 7 | 6 | 3 |
| the same test, in-process server | 8 | 7 | 8 | 8 | 8 | 8 | 8 | 8 |
| `test_a_request_that_ends_at_its_deadline_gets_one_answer`, `ui` worker: number of `OK` answers to the 12 requests with a delay of 300 ms | 11 | 11 | 10 | 11 | 11 | 12 | 12 | 12 |
| the same test, `io` worker | 12 | 12 | 12 | 11 | 11 | 12 | 12 | 11 |
| `test_members_of_a_server_that_another_client_keeps_in_a_call`: requests answered with the list before the call of the probe | 0 | 2 | 1 | 2 | 2 | 2 | 1 | 1 |

The other answers to the calls and requests of 300 ms were
`E_TIMEOUT`. In every run the calls and requests of 250 and 280 ms
were all answered with `OK`, and those of 320 and 350 ms were all
answered with `E_TIMEOUT`. No request of the two tests that send a
request again after `E_BUSY` was answered with `E_BUSY`. In
`test_a_request_queued_during_a_hold_of_win16mutex_runs_after_the_release`
the request was queued inside the hold in the first round on each of
the seven guests, and the answer came 6001 to 6048 ms after
`HANG16.EXE` started.

The second table has values that the tests measured:

| Test | Windows 95 retail | Windows 95 OSR2 | Windows 95 OSR2, Polish | Windows 98 | Windows 98 SE | Windows 98 SE, Polish | Windows Me | Wine, debug build |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `test_a_release_reaches_a_server_that_rejects_calls`: time from `Reject(8000)` until no server process was left | 18 ms | 12 ms | 12 ms | 7 ms | 9 ms | 8 ms | 12 ms | skipped |
| `test_a_call_that_outlasts_its_deadline_returns_pending_and_its_result_later`, local server: `com_call` returned `pending` after (host, guest) | 2.06 s, 2059 ms | 2.06 s, 2069 ms | 2.09 s, 2067 ms | 2.22 s, 2005 ms | 2.20 s, 2011 ms | 2.10 s, 2009 ms | 2.01 s, 2009 ms | 2.01 s, 2007 ms |
| the same test, in-process server | 2.06 s, 2059 ms | 2.07 s, 2067 ms | 2.06 s, 2064 ms | 2.03 s, 2002 ms | 2.12 s, 2004 ms | 2.09 s, 2008 ms | 2.00 s, 2008 ms | 2.01 s, 2007 ms |
| `test_a_com_call_that_waits_for_a_dialog_returns_after_a_click_on_its_button`, local server: `com_call` returned `pending` after (host) | 5.2 s | 5.1 s | 5.2 s | 5.2 s | 5.0 s | 5.5 s | 5.1 s | 5.0 s |
| the same test, in-process server | 5.2 s | 5.1 s | 5.2 s | 5.5 s | 5.0 s | 6.9 s | 5.0 s | 5.0 s |

**The stock classes.** The three Windows 95 systems have none of the
four stock classes of the table below, and the tests of these classes
are skipped there. The table has the names of the interfaces and the
numbers of members that `COM_MEMBERS` gave:

| Class | Windows 98, Windows 98 SE, the Polish Windows 98 SE | Windows Me | Wine, both builds |
| :--- | :--- | :--- | :--- |
| `Scripting.Dictionary` | `IDictionary`, 14 | `IDictionary`, 14 | `IDictionary`, 14 |
| `Scripting.FileSystemObject` | `IFileSystem`, 25 | `IFileSystem3`, 27 | `IFileSystem3`, 27 |
| `WScript.Shell` | `IWshShell`, 9 | `IWshShell2`, 12 | `IWshShell3`, 15 |
| `Shell.Application` | `IShellDispatch`, 23 | `IShellDispatch3`, 33 | `IShellDispatch6`, 39 |

For each of the four classes on these systems the object gave an id
for the names `AddRef` and `Release`, and the daemon refused that id
with `E_BAD_ARGS`. The member `Item` of `Scripting.Dictionary` had the
kinds `get`, `put` and `putref`.

**Three questions for the clock on the Polish Windows 98 SE.** In the
run on that system the line about the bridge clients had 3 questions
for the guest clock and 1 request without a response. The other six
guests and the debug build under Wine had 1 question and 1 request
without a response, and so had the 25 earlier runs of the whole of
`tests/live` with this debug build. The bridge asks for the tick count
of the guest when its own wait has passed without a response. That
wait is the deadline of the request and 1 s, by the clock of the host:
6 s for the `com_call` of the dialog test, whose deadline is 5 s, and
3 s for the `com_call` of the test with a deadline of 2 s. In the same
run, the `com_call` of the dialog test returned `pending` after 6.9 s
of the host in the case of the in-process server. That is the only
`com_call` time in the lines of the seven runs that is above the wait
of the bridge for its request.

One of the two more questions agrees with the explanation that the
bridge asked it while it waited for that response
("The wait of the bridge and the clock of the guest"): the daemon
counts the deadline of 5 s with the tick count of the guest, and the
response came when the host had counted 6.9 s. That request accounts
for one question at most, because after its first question the bridge
waits 6 s more before it asks again. The other question was asked for
another request, whose wait no line shows. No line names the request
for which the bridge asked a question, so the run does not show that
either question was asked for this request. The count of requests
without a response was 1, as in the other runs: the bridge gave no
request up other than that of the case `hang`. No test failed in the
run.

### The generated `proto.py` and the formatter

`tools/genproto.py` writes `bridge/src/mcp9x_bridge/proto.py`, and
`genproto.py --check` reports the file as stale when it differs from
what the generator writes. `make` runs that check. The command
`ruff format bridge/` rewrote the file: it added an empty line after
the docstring and put the values of `DBG_NET_DOWN` and `DBG_NET_HOLD`
in parentheses, on lines of their own. No value changed, but
`genproto.py --check` failed on the rewritten file.

With commit `25ed82b` (2026-12-22, after the runs of
"The runs on the seven systems") the generator writes an empty line
and the comment `# fmt: off` after the docstring of the file, and
`ruff format` does not change the file that the generator wrote.
`make lint` has a third `ruff` line,
`ruff format --no-cache --check bridge/src/mcp9x_bridge/proto.py`.

| Check | Result |
| :--- | :--- |
| `ruff format --check` on the `proto.py` of commit `bb84825` | exit status 1 |
| `genproto.py --check` in a copy of the tree of `bb84825`, after `ruff format bridge/` there | exit status 1, `proto.py` reported as stale |
| `ruff format --check bridge/` with the `proto.py` of commit `25ed82b` | exit status 0, 67 files |
| `make lint` in a copy of the tree of `25ed82b` whose generator does not write the empty line and `# fmt: off` | exit status 2, at the third `ruff` line |
| `make lint`, `ruff check bridge/` and `genproto.py --check` with the files of commit `25ed82b` | exit status 0 |
| `ast.dump()` of the `proto.py` of `bb84825` and of that of `25ed82b` | equal |
| the 199 names of the module and their values in the two files | equal |
| `bridge/tests` with the `proto.py` of commit `25ed82b` | 972 passed |

The commit changed no other file of the bridge and no file of the
daemon, and `include/mcp9x_proto.h` did not change. `tests/live` was
not run again under Wine or on a guest with the `proto.py` of
`25ed82b`. The equal results of `ast.dump()` show that the two files
have the same statements; the file of `25ed82b` differs by the empty
line and the comment.

### The shutdown of Windows 98 SE after runs of `tests/live`

Two shutdowns of the Windows 98 SE guest ended at the text screen
`FatalExit code = 0x0200` ("`COM_MEMBERS`" and "Arrays" have the
records). Each followed a session with replacements of the daemon,
control builds, measurements and runs of `tests/live`. The measurement
of this section was made to find out whether runs of `tests/live`
without a replacement of the daemon lead to that screen, and whether
the 19 test cases named below make a difference.

**The unit.** One unit is a start of the guest, `tests/live` three
times in a row, `SYS_HEALTH` after each run, `vmctl.py VM shutdown`
and the screen after it. The guest had on its disk the daemon of
"The runs on the seven systems", and no unit replaced it. The test
files were those of commit `c469008`. Six units ran one after another
on 2026-12-22, in two arms that alternated:

* The full arm ran all of `tests/live`.
* The arm without faults left out the 19 test cases that
  `tests/live/without-faults.args` names:
  * 9 cases that end the worker process
    ("The runs on the seven systems" lists them);
  * 2 cases of `test_a_fault_in_a_member`, which raises an exception
    in a member of a server;
  * 2 cases,
    `test_a_request_queued_during_a_hold_of_win16mutex_runs_after_the_release`
    and `test_a_call_in_progress_during_a_stall_of_a_16_bit_task`, in
    which `HANG16.EXE` holds `Win16Mutex` during a COM request;
  * 3 cases that end a COM server process with `PROC_KILL`:
    `test_a_server_that_is_ended_during_a_call`,
    `test_the_members_of_an_object_whose_server_is_gone` and
    `test_a_local_server_that_does_not_return_is_ended_with_proc_kill`;
  * 3 cases that end a server or a second client with `PROC_KILL`
    only after a failure:
    `test_members_of_a_server_that_another_client_keeps_in_a_call`,
    `test_get_active_attaches_to_a_running_server` and
    `test_com_attach_returns_the_object_of_a_running_server`.

  Every other test is in both arms. Among them are
  `test_pulse_hold_gives_a_ui_stall` of `test_sys.py`, the tests of
  `test_proc.py` that end a program of their own with `proc_kill`, and
  `test_com_members_of_a_busy_server_returns_pending_and_the_list_later`
  of `test_com_tools.py`, which ends a second client with `proc_kill`
  only after a failure.

**The check of the list.** `pytest --collect-only` counts 321 test
cases without `tests/live/without-faults.args` and 302 with it. In the
arm without faults `SYS_HEALTH` reported `restarts` 0 after every run,
so no test of that arm ended the worker, and the line about the bridge
clients had 0 questions for the guest clock and 0 requests without a
response.

| Unit | Arm | Each of the three runs | `restarts` after the runs | `tick` before the shutdown | Screen after the shutdown |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | full | 319 passed, 2 skipped | 9, 18, 27 | 889740 (14.8 minutes) | safe |
| 2 | without faults | 300 passed, 2 skipped, 19 deselected | 0, 0, 0 | 696759 (11.6 minutes) | safe |
| 3 | full | 319 passed, 2 skipped | 9, 18, 27 | 892302 (14.9 minutes) | safe |
| 4 | without faults | 300 passed, 2 skipped, 19 deselected | 0, 0, 0 | 698667 (11.6 minutes) | safe |
| 5 | full | 319 passed, 2 skipped | 9, 18, 27 | 889452 (14.8 minutes) | safe |
| 6 | without faults | 300 passed, 2 skipped, 19 deselected | 0, 0, 0 | 698616 (11.6 minutes) | safe |

No test failed in the 18 runs. Each shutdown reached the screen "It's
now safe to turn off your computer" at the first call of
`vmctl.py VM shutdown`.

**Result.** The `FatalExit` was not reproduced. Every shutdown of both
arms reached the "safe" screen, so the units do not show whether the
19 cases make a difference. In each of the three units of the full
arm, three runs of `tests/live` in a row from a start of the guest,
with 27 restarts of the worker and no replacement of the daemon, did
not lead to it. The two sessions that ended with it had 11 and 19
replacements of the daemon, control builds among them, and lasted 55
and 70 minutes. A session with only 20 replacements did not lead to it
either ("Arrays"), and neither did a session of 72 minutes with two
runs of `tests/live`, 18 restarts of the worker and no replacement of
the daemon ("The COM tools on the guests"). The six units had no
replacement of the daemon and no control build, and each lasted 12 to
15 minutes. The cause is not known.

**Not covered** by this chapter:

* A guest whose tick count does not advance, and one whose clock runs
  below a quarter of the host's rate: the two limits of the wait were
  tested with the model only.
* The first frame of a long response when the daemon has no memory
  for it: no test makes that allocation fail.
* On Windows 98 (4.10.1998) the five test cases that end the local
  server with `PROC_KILL` did not run. No restart of Windows with
  `sys_reset` after such an end, which the note of the bridge names,
  was tried. No test reads the note of the bridge on that guest; its
  texts are tested only with the model. The cause of the failed
  creations is not known, and the measurement was not repeated with a
  later OLE on that system.
* On Windows Me it was not seen whether a second server process ends
  with the release of its object, nor what the test does when such a
  process keeps running. What the Explorer shows for a `.sys`, `.vxd`,
  `.386` or `.drv` file was not seen, and
  `test_explorer_makes_a_folder` is skipped.
* The stock classes on the three Windows 95 systems, where none of
  the four is registered.
* `test_a_server_that_the_first_call_leaves_loaded_is_unloaded_by_the_second_call`,
  which needs `--long-tests`, and
  `test_memory_write_needs_the_class_on_the_daemon`, which needs a
  daemon without the write class `procmem`: neither ran on any of the
  seven systems on 2026-12-22.
* The release build on a guest: every run on a guest used the debug
  build, and the release build ran under Wine.
* The requests for which the bridge asked the two more questions for
  the guest clock on the Polish Windows 98 SE: the summary of a run
  counts the questions and does not name their requests.
* The following lines of the run summary, which no run with the test
  files of `97ba69a` had: the line for a request answered with
  `E_BUSY`, the line for a rejection that is the late result, the line
  for a second server process, the line for a stock class whose object
  gives no id for `AddRef` or `Release`, the line of
  `test_a_server_that_the_first_call_leaves_loaded_is_unloaded_by_the_second_call`
  and the line of the two tests of types outside the table for a
  system without an entry in their tables.
* A run of `tests/live` under Wine or on a guest with the `proto.py`
  of commit `25ed82b`: the file differs from that of the runs by an
  empty line and a comment
  ("The generated `proto.py` and the formatter").
* The installation and the removal of the daemon (`/install`,
  `/uninstall`) on the seven systems. The first box of Milestone A in
  `PLAN.md` covers them, and they are no part of this step.
* A session on Windows 98 SE with replacements of the daemon, control
  builds and the tests together, as the two sessions that ended with
  the `FatalExit` had.
