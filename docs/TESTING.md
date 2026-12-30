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
  powers the VM off itself: the emulator ends, and `vmctl.py VM shutdown`
  fails with "[Errno 32] Broken pipe" or with "86Box closed the
  automation socket", or returns 0 when one of its screenshots shows the
  "safe to turn off" screen (see "The screens of a shutdown"). Each of
  the three is a clean end. ScanDisk of its `C:` after such an end found
  no error.
* **Windows 95 OSR2 Polish:** shows the same network password box as the
  retail system. It showed the Welcome window of Windows 95 after a
  start until 2026-12-22, when the check box of that window was cleared
  (the value `Show` under `Explorer\Tips` of the user is 0 since then;
  a VM state saved before that day has the window again).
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
   `BootMenu=0` in `MSDOS.SYS`. `AutoScan=0` is for the test VMs only, which
   have saved states; a target machine keeps `AutoScan=1` (PLAN.md,
   section 6, "Unattended recovery").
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
  (`vmctl.py VM keys shift`) brings the picture back. The guest with
  Windows 95 (4.00.950) is then suspended and answers nothing until the
  key press
  ("Windows 95 after a suspend" below).
* A Windows 98 SE guest whose daemon does not answer after a start or a
  reset is not restarted before the state of its network is saved
  (`PLAN.md` section 10, item 26). While the guest still runs:

  ```sh
  tools/noanswer.sh win98se-p55t2p4-mcp9x 10.0.9.98 win98.img DIRECTORY
  ```

  The script types `netstat`, `ipconfig`, `arp` and `ping` commands at
  Start > Run and copies their output, `MCP9X.LOG`, the log and the leases
  of the DHCP server, and a capture of the frames of the segment into the
  directory. It also saves the interrupt line of the network card, as the
  emulator holds it (`tools/picstate.py`): `lost` means that the emulator
  passes no interrupt of the card to the guest. Such a start does not show a
  fault of Windows or the daemon, but the start before it can have stopped at
  the logo (`PLAN.md` section 10, item 26). The script shuts the guest down
  and takes about 4 minutes.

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
without it the guest with 4.00.950 suspends during the run), and after a
start of the guest `--wait SECONDS` (the tool then keeps trying until the
daemon answers). `m6long` takes 8 minutes; `m2` restarts Windows and then
waits for the daemon. No bridge and no test run may use the guest
meanwhile.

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
of five types (`.sys`, `.dll`, `.vxd`, `.386`, `.drv`) as hidden by the
Explorer. The Explorer of Windows Me listed `TESTSRV.DLL`, a file that
`tools/comprobe_run.py` copies to the folder of the test (`C:\MCP9X`).
On 2026-12-25 it also listed `MCP9X.VXD`, in the first run of all of
`tests/live` on Windows Me with the driver in that folder, and the test
failed there. In a run with one file of each of the three other types
in the folder (`XSYS.SYS`, `X386.386` and `XDRV.DRV`, 10 bytes each,
without an attribute) that Explorer listed the files of all five types
with their extensions, and its list had 72 names for the 72 entries of
`fs_list`. The value `Hidden` of the key
`HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced`
was 2 on that guest. On Windows Me the test therefore takes no type as
hidden: it expects every entry without the attribute hidden or system
in the list. On the six other systems the runs with the driver have
`MCP9X.VXD` in the folder, and the test passed there with that file
taken as hidden.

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

A checksum identified one built file: a later build of the same code
could have another checksum (up to 2026-12-30; "After Phase 4: the
time stamps of `MCP9X.EXE`"). A build made after a change of one
comment in `net.c` differed from the build before it in 2 bytes, at
the file offsets 0x88 and 0x89. The PE header begins at 0x80, and the
two bytes lie in its time stamp. `make` ran again as the first gate
and linked nothing: the checksums of the two files were the same
before the gates and after the runs under Wine. Commit `97ba69a`
changed the `lint` target of the `Makefile`, and the two rules that
link the daemon name the `Makefile` among their prerequisites: a
`make` after that commit links the two files again. No `make` built
the daemon again after that commit. The two runs under Wine with the
test files of that commit used copies of the two files, made before
the gates, and `sha256sum` gave the checksums of the table for the
copies before and after these runs. The guests ran the file that
`tools/deploy.py` had put on them before their first run.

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

## Milestone A: the installation and the release build (2026-12-22)

This chapter is the record of the work on Milestone A (`PLAN.md`,
section 9) on 2026-12-22 and 2026-12-23. The chapter describes the three
switches of `MCP9X.EXE` that install, stop and remove the daemon, and
the package that a person copies to a Windows machine. It then records
the checks of the switches under Wine and on the seven systems of the
bench, `tests/live` with the release build and with the debug build on
those systems, the restarts of Windows 98 SE after which no daemon
answered and what was found about them, a run against a daemon that was
installed from the package alone, and the check of a tool that restarts
Windows through the daemon. It then has the counters that the bridge
keeps for calls that a guest of the Minimal profile cannot run. The last
two sections before the list of what is not covered have the procedure
for a real machine and the record of one run by that procedure on a
machine with Windows 98 SE.

### The switches `/install`, `/stop` and `/uninstall`

**Before the change.** Up to commit `4adc3c8`, `/install` wrote the
`RunServices` value and started the daemon only when no supervisor ran;
it tested the mutex `MCP9X.Running`. Measured on Windows 98 SE with the
release build in `C:\Program Files\MCP9X` and its own `MCP9X.INI`, while
the test daemon of the guest (`C:\MCP9X\MCP9XD.EXE`, another secret)
ran: `/install /quiet` wrote the value with the path of the release
build, started no process and returned the exit status 0. The test
daemon kept answering, and the program that the value named would have
started only with the next start of Windows. By the code, `/install`
without `/quiet` shows the box "MCP9X is installed and running." in that
case too; nobody observed that box.

**The first form of the change.** `/install` wrote the value, stopped a
daemon that ran, started the daemon from its own file and waited until
the counter of the `net` thread of the worker (`net_counter` in the
mapping `MCP9X.Shared`) advanced. When it did not advance within 35 s,
it showed one box for every cause ("... it does not listen on its port.
With Log=1 in MCP9X.INI, the file MCP9X.LOG names the cause.") and
returned 1. A trial of the recorded runs, made with that build on six
guests, had no failed check. With a `Bind` address that the machine does
not have, the box appeared 35.4 s to 52.6 s after the command by the
clock of the host, and until then the program showed nothing on the
screen.

**The decision of 2026-12-22.** The owner of the project (below "the
user") kept the rule that `/install` stops a daemon that runs and starts
its own file, and asked for three changes, which `PLAN.md` 3.2
describes: a status window while `/install` works; the result of the
worker's bind in the memory that the worker shares with the supervisor,
as a contract inside the program and no part of the protocol; and a
result box that names the Winsock error, what it means and what to
change. Three more rules came from the implementation, and the user
confirmed them the same day: a failed `/install` stops the daemon that
it started, `/install` has the exit statuses 0 to 6, and `/uninstall`
shows the status window too. With the first of them the user asked for
three things. The box says that the registry entry is written. The
record includes a check that no process of the daemon remains after a
failed `/install`. The box names the next step, with `/uninstall` as the
way to remove the entry.

**What `/install` does.** `/install` works in this order
(`cmd_install()` in `src/daemon/super.c`):

1. It reads `MCP9X.INI` and writes the `RunServices` value. A failure
   of either gives a box and the exit status 1.
2. Without `/quiet` it opens the status window, with the text
   "Stopping the MCP9X daemon that is running..." when a daemon runs
   and "Starting MCP9X..." otherwise.
3. It stops a daemon that runs, as `/stop` does. When the daemon has not
   stopped after 15 s, `/install` shows a box and returns 2.
4. It clears the result in a memory block that is left from the daemon
   that it stopped ("The memory of a stopped daemon" below).
5. It starts the daemon from its own file; the status window says
   "Starting MCP9X and waiting until it listens on port N...".
6. It waits for the result of the worker, 35 s at most.
7. When the result is not "the worker listens", it stops the daemon
   that it started.
8. It closes the status window and shows the result box.

`/stop` sets the stop event and returns when the mutex `MCP9X.Running`
and the event `MCP9X.Stop` have disappeared, or after 15 s with the exit
status 1. The supervisor releases the mutex before its process ends, the
process ends after its worker, and its handle of the event closes with
the process. `/uninstall` deletes the value and stops the daemon in the
same way; while it stops a daemon that runs, it shows the status window
with the text "Stopping MCP9X...". `/stop` shows no window.

`/uninstall` does not look at the results of the two registry calls that
delete the value (`RegOpenKeyExA`, `RegDeleteValueA`): its box and its
exit status are the same when the value is still there. The code before
the change did the same, and no case of a value that could not be
deleted was produced; every run of `tools/install_check.py` that reached
the end of step 12 read the key after each `/uninstall` that ran (steps
2 and 12, "The check on a guest") and found no value.

**The result of the worker.** `struct Shared` has two fields for it,
`listen_state` and `listen_error`. The `net` thread of the worker
writes them at its start (`net_run()` in `src/daemon/net.c`): it tries
its port once without a wait; when the port is in use (Winsock error
10048) it writes the state "busy" and tries for 30 s more, as a worker
did before; then it writes "open", or "failed" with the Winsock error.
It writes the error before the state. The supervisor sets the state
to "none" before it starts a worker.

`inst_verdict()` (`src/daemon/instwait.c`, with host tests in
`tests/host/test_core.c`) decides the result of `/install` from the two
fields, from whether the supervisor that it started has ended, and from
the time:

| What `/install` reads | Exit status | The box: the cause | The box: the next step |
| :--- | :--- | :--- | :--- |
| "open" | 0 | "MCP9X is installed and running." | none |
| "failed", error 10049 | 4 | "MCP9X is installed, but it is not running: A.B.C.D, the Bind address of MCP9X.INI, is not an address of this machine (Winsock error 10049)." | "In MCP9X.INI, set Bind to an address of this machine, or put a ; in front of the Bind line. Then run /install again." |
| "failed", error 10048; or "busy" when the 35 s are over | 5 | "MCP9X is installed, but it is not running: another program uses port N (Winsock error 10048)." | "Close that program, or change the Port line under [mcp9x] in MCP9X.INI and the port in the configuration of the bridge. Then run /install again." |
| "failed", another error | 6 | "MCP9X is installed, but it is not running: it cannot listen on port N (Winsock error E)." | "Remove the cause and run /install again." |
| no result when the supervisor has ended, or when the 35 s are over | 3 | "MCP9X is installed, but it is not running: it did not report that it was ready." | "Set Log=1 in MCP9X.INI, run /install again and read MCP9X.LOG in the directory of MCP9X.EXE." |

(This chapter quotes the texts of the build that its measurements used.
The first daemon of Phase 4 has other wordings for four of them; they are
in `PLAN.md`, Phase 4. Since 2026-12-25 the worker writes one more state,
"later", for the error 10049 and does not end (`PLAN.md` 4.1.1); `/install`
still returns 4.)

The cause and the next step are two paragraphs of the box. The next step
for a port in use names the line under `[mcp9x]` because `MCP9X.INI` has
a second `Port` key under `[write]`, which enables the write class for
I/O ports. A third paragraph is the same in every box of an `/install`
that has written the value and after which the daemon that it started
does not run: "/install has set MCP9X to start with Windows, so it will
be started the next time Windows starts. To undo that, run MCP9X.EXE
/uninstall." The user asked for that paragraph on 2026-12-22, with the
decision that a failed `/install` stops its daemon: the value stays
after a failure, and the person at the machine must know that the next
start of Windows starts the daemon. Two more boxes have that third
paragraph: "MCP9X is installed, but it could not be started." with the
second paragraph "Restart Windows, or run /install again." (exit status
3, the process of the daemon could not be created), and "MCP9X is
installed, but it was not started: an MCP9X that was already running did
not stop." with the second paragraph "Restart Windows to start the MCP9X
that you just installed." (exit status 2).

`/install` asks the daemon that it started to stop and waits up to 15 s
for the two names of that daemon to disappear, the mutex of the
supervisor and the stop event. When one still exists after that time,
the first paragraph of the box begins "MCP9X is installed, but it does
not work:" in place of "MCP9X is installed, but it is not running:", and
ends with the sentence "The MCP9X that /install started has not stopped
yet." The stop event stays set, so that daemon ends as soon as its
supervisor runs again. A fact review of the change found the case: the
first form of the code did not use the result of the stop, and its box
said "not running" in both cases. In no run did a daemon take more than
15 s to end. `tools/wine-install.sh` ("The check under Wine") produces
the case with the test program `PORTHOLD.EXE`: `PORTHOLD.EXE /event`
opens the stop event as soon as the daemon that `/install` starts has
made it and keeps the handle, so the name of the event exists after both
processes of the daemon have ended; `PORTHOLD.EXE /box` then writes the
text of the box to a file. The case was not produced on a Windows 9x
system.

Two rules of `inst_verdict()` handle a `/install` that reads the fields
late. The supervisor starts the next worker 1 s after one that could not
listen, and clears the state for it. "failed" with the error 0 is a read
between the two steps of that clearing and counts as no result. A worker
that still tries its port when the 35 s are over is that next worker, or
a worker that started late; the port is in use in both cases, and the
exit status is 5. Neither case was produced on a machine; the host tests
cover both.

While the state is "busy", the status window says "Port N is in use by
another program. MCP9X keeps trying it. Seconds left: S". The window
shows this text from the third second of that state. It waits because
the port of a worker that has just ended is in use for a moment too, and
without the wait a `/install` that replaces a running daemon would
report a port in use that is free shortly afterwards.

**`/install` stops a daemon that does not listen.** The supervisor starts a
worker again after one that ended with an error, `MaxRestarts` times
in a row (20 by default). With a port that another program has, each
of these workers tries for 30 s. A daemon that `/install` reported as
not running would go on trying in the background for ten minutes, and
would start to listen when the port became free. `/install` therefore
stops the daemon that it started when its result is not "the worker
listens". The `RunServices` value stays, so the next start of Windows
starts the daemon; the daemon that ran before `/install` is not
started again.

**The memory of a stopped daemon.** The first form of the change tested
three names for "a daemon exists": the mutex, the stop event and the
mapping `MCP9X.Shared`. `/install` kept its view of the mapping while
its box was open. Measured on Windows 98 SE with that build: with the
box of `/install` open, a batch file ran `/stop` and started the program
again; the port refused connections for 17.2 s, and the daemon that
answered afterwards reported an uptime of 157 ms (these two numbers were
not saved in a file; a saved output of the tool from that afternoon, on
the same guest with a build that failed the check for this, has 19.5 s).
`/stop` had waited its 15 s, because the name of the mapping could still
be opened while the process with the box had a view of it, after both
processes of the daemon had ended. Under Wine the same `/stop` returned
after 1 s with the same build.

Three rules follow from it. The name of the mapping is no part of the
test for a daemon. `/install` unmaps its view before it shows a box
(`UnmapViewOfFile`). And a block that is left from the stopped daemon
still has the result of that daemon's worker: `/install` sets its state
to "none" before it starts the daemon (`clear_left_result()`), so that
its wait reads only what the new worker writes. The fixture
`PORTHOLD.EXE` with `/view` is a process with such a view
(`src/fixtures/porthold.c`). It keeps its handle of the mapping too:
under Wine the name of a mapping is removed when the last handle of it
is closed, also while a view exists, and with a fixture that had closed
its handle a control build without `clear_left_result()` passed the Wine
script. With the handle kept, that build fails there: `/install /quiet`
of a daemon with a `Bind` address that the machine does not have
returned 0 after 0 s while nothing listened.

**The button of the box.** The OK button of a box that
`MessageBoxA` shows with `MB_OK` has the control id 2 on Windows 95
(4.00.950) and on Windows 98 SE, not 1. `tools/install_check.py`
closes such a box through the daemon with a `WM_COMMAND` that carries
the id and the window of the button it found.

**The exit status in a batch file.** The following was measured on
Windows 95 (4.00.950) in a batch file that the daemon started.
`PORTHOLD.EXE 9801 1` ends with 2 while another process has port 9801;
the daemon, which started the same command and waited for it, reported
the exit status 2.

| The line of the batch file | `if errorlevel` afterwards |
| :--- | :--- |
| `start /w C:\MCP9X\PORTHOLD.EXE 9801 1` | true for 0, 1 and 2 |
| `C:\MCP9X\PORTHOLD.EXE 9801 1` | true for 0 only |

`COMMAND.COM` does not wait for a Windows program that a batch file
calls by its name alone. After the line `C:\MCP9X\PORTHOLD.EXE 0 30`, a
program that ends after 30 s, the next line of the batch file ran 4.0 s
later, while the process list of the daemon had the program; the program
ended 28 s after that. After `start /w C:\MCP9X\PORTHOLD.EXE 0 10` the
next line ran 14.1 s later. A batch file therefore reads the exit status
of `/install` with `start /w`, and `pkg/README.TXT` says so.

The same two batch files on Windows Me had the same results:
`if errorlevel` true for 0 only after the line without `start /w` and
for 0, 1 and 2 after the line with it; the line after
`C:\MCP9X\PORTHOLD.EXE 0 30` ran 1.6 s later, while the program ran, and
the line after `start /w` of the program of 10 s ran 12.1 s later. The
three programs (`MCP9X.EXE` in both builds and `PORTHOLD.EXE`) have the
subsystem "Windows GUI" in their headers.

On Windows 98 SE the batch files had the same results: `if errorlevel`
true for 0 only after the line without `start /w` and for 0, 1 and 2
after the line with it; the line after `C:\MCP9X\PORTHOLD.EXE 0 30` ran
1.9 s later, while the program ran, and the line after `start /w` of the
program of 10 s ran 14.8 s later.

A first form of the measurement wrote the status with one line,
`for %%n in (0 1 2 3 4) do if errorlevel %%n echo %%n >> FILE`. The file
had only "0", and "1" and "2" were on the screen of the DOS window: the
redirection of a `for` line applied only to the first of its commands.
The batch files of `tools/install_check.py` have one `if errorlevel`
line for each number.

### The windows of `/install`

**The status window.** `/install` waits up to 35 s for the result of the
worker, which tries a port that another program has for 30 s. Before
that wait it can take up to 15 s to stop a daemon that runs, and after
it up to 15 s to stop a daemon that does not listen. With the first form
of the change the screen showed nothing of the program in that time
("The first form of the change" above). `/install` now opens a window as
soon as it has read `MCP9X.INI` and written the value, and `/uninstall`
opens it while it stops a daemon that runs. The window has the caption
`MCP9X`, one line or two of text, no button and no close button, and it
is closed before the result box opens. With `/quiet` neither the window
nor the box is shown.

The window is the dialog `IDD_STATUS` of `src/daemon/mcp9x.rc`,
created with `CreateDialogParamA` (`status_open()` in
`src/daemon/super.c`). `/install` has one thread. Every wait of
`/install` and `/uninstall` is a loop of steps of 100 ms
(`wait_step()`), and each step first takes the messages of the thread
with `PeekMessageA` and passes them on with `DispatchMessageA`
(`status_pump()`), so the window is drawn and redrawn while the
program waits. The three functions that the window needs
(`CreateDialogParamA`, `SetDlgItemTextA`, `DestroyWindow`) are in
`tools/allowed-imports.txt`, and `apichk` found all 204 imports of the
build on Windows 95 (4.00.950).

The times were measured with step 0 of `tools/install_check.py` in "The
record on the seven systems". The command was typed at Start > Run while
`PORTHOLD.EXE` held the port:

| Guest | Status window after the command | Its rectangle | Time to the box by the clock of the host | Time to the box by the clock of the emulated machine | Rectangle of the box |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Windows 95 retail, the Welcome window open | 0.5 s | (144, 187) to (495, 264) | 30.4 s | 30.4 s | (123, 147) to (522, 309) |
| Windows 98 SE | 0.5 s | (144, 187) to (495, 264) | 47.5 s | 30.6 s | (123, 146) to (522, 350) |
| Windows Me, 800 by 600 | 0.5 s | (224, 247) to (575, 324) | 30.5 s | 30.5 s | (158, 211) to (649, 402) |

The tool reports the status window when two looks at the screen, 0.3 s
apart, give the same rectangle. The emulated machine of the Windows 98
SE guest ran slower than real time in that run, in which four VMs ran at
the same time; the tool takes the time of the box from the clock of the
emulated machine for that reason ("The check on a guest"). In the
picture that the tool took 9 s after the command, the window had the
text "Port 9801 is in use by another program. MCP9X keeps trying it."
and a second line "Seconds left: 22" on Windows 95 and on Windows Me and
"Seconds left: 25" on Windows 98 SE; the picture 2.5 s later differed
from it. Both lines were inside the window on the three guests. The
mouse pointer of the guest, which is in the middle of the screen and
therefore on the window, was an arrow with an hourglass in the pictures
of Windows 95 and Windows 98 SE, most likely because Windows shows that
pointer for a program that it has just started.

**A topmost window.** A first run of `tools/install_check.py` on the
Polish Windows 95 OSR2, with a build whose box was no topmost window,
had 37 checks and 4 failed: no box on the screen in steps 2 and 4, and
in step 5 a process of `C:\MCP9XN\MCP9X.EXE` beside those of the
daemon. The guest showed its Welcome window ("Zapraszamy"); the value
`Show` under `Software\Microsoft\Windows\CurrentVersion\Explorer\Tips`
of the user was 1. The screenshot of step 2 had that window with an
inactive title bar and a button `MCP9X` on the taskbar, and no box.
Step 12 found two boxes of `MCP9X.EXE` open and closed them.

Measured on Windows 95 (4.00.950), with `WELCOME.EXE` started through
the daemon and the command of step 4 (`MCP9X.EXE /install` in a
directory without `MCP9X.INI`) typed at Start > Run. The list of windows
that the daemon returns has the visible top-level windows from front to
back:

| Build | Windows, front first, with their extended style | The box on the screen | Enter |
| :--- | :--- | :--- | :--- |
| `MessageBoxA` with `MB_OK` and the icon | `Welcome` `0x00010109`, `Shell_TrayWnd` `0x00000188`, `MCP9X` `0x00010101`, `Progman` | not visible; the taskbar has its button | closed it |
| the same with `MB_TOPMOST` | `MCP9X` `0x00010109`, `Welcome` `0x00010109`, `Shell_TrayWnd`, `Progman` | in front of the Welcome window | closed it |

`WS_EX_TOPMOST` is the bit `0x00000008`. The rectangle of the box, (173,
189) to (472, 308), is inside that of the Welcome window, (74, 86) to
(566, 365). Because of that measurement `MCP9X.EXE` passes `MB_TOPMOST`
(`tell()` in `src/daemon/super.c`); it does not pass `MB_SETFOREGROUND`.
The status window has `WS_EX_TOPMOST` in its resource for the same
reason, and in the run of the table above it was in front of the Welcome
window of Windows 95.

`tools/install_check.py` checks both windows before step 1 on a
Windows 95 guest ("The check on a guest"). The "Welcome to Windows
98" window of the Windows 98 guest is no topmost window by what the
screenshots show: in the four screenshots of a run with the build
without `MB_TOPMOST`, each box is in front of it. Its extended style
was not read.

**Not measured:** a topmost window of another program than
`WELCOME.EXE`; the windows of `/install` while a program runs in full
screen; what the status window shows when its thread processes no
messages (no build without `status_pump()` was run); a box of the build
with `MB_TOPMOST` in the case of "A key after the Enter of Start > Run"
below: in three tries with each build, with the command of step 4 and
Shift pressed at once, all six boxes had an active title bar, so the
case did not occur.

### The package and the version resource

`pkg/` has what goes onto a Windows machine beside the program: the
sample `MCP9X.INI`, with the keys of the Minimal profile and with
`Secret` and `Bridge` empty, and `README.TXT` with the steps for the
person at that machine, the causes that the box of `/install` names,
the exit statuses and a batch file that reads them. `make dist`
copies the release build, the two files and the license text to
`build/dist`, with CR LF line ends; it fails when one of the two text
files has a byte outside ASCII or a line of more than 72 columns. Since
Phase 4 the sample `MCP9X.INI` also has the keys `Driver` and
`PhysMem`, which are for the driver. From 2026-12-30 `make dist`
copies the driver `MCP9X.VXD` as well; in the runs of this chapter,
`build/dist` did not contain the driver.

`MCP9X.EXE` has two resources (`src/daemon/mcp9x.rc`): the dialog of
the status window, and a version resource with the file and product
version from `DAEMON_VERSION` (0.1.0.0 in the builds of this chapter),
the MIT copyright line, and in `Comments` the notice that the program
contains the C runtime of Open Watcom under the Sybase Open Watcom
Public License 1.0. The debug build has `VS_FF_DEBUG` set.

### The check under Wine

`tools/wine-install.sh` runs the switches of a build under Wine and
checks the exit status of each, when it returns, which windows it shows,
what it writes into the `RunServices` key and whether a daemon listens
afterwards; `make instsmoke` runs it with the release build and the
fixture `PORTHOLD.EXE`. A run has 73 checks and takes about 2 min 35 s.
Its four parts:

1. `/install` in a directory without `MCP9X.INI`: exit status 1, no
   value, nothing listens.
2. `/install` of a daemon that cannot listen:
   * With a `Bind` address of TEST-NET-3, which the machine does not
     have, `/install` returns 4 in less than 10 s. The value is written
     and nothing listens. No process with the image name `MCP9X.EXE` is
     in the list of `wine tasklist` when `/install` has returned,
     `MCP9X.LOG` has the error 10049, and 5 s later that log still has
     one line `worker: start`.
   * With the port held by `PORTHOLD.EXE`, without `/quiet`: 2 s after
     the start one window with the name `MCP9X` is open, a topmost
     window; a capture of it 8 s later differs from the first, and a
     capture 2.5 s after that differs again; the window is replaced by
     another one 28 s or more after the start, also a topmost window,
     and the error 10048 is in the log by then. The script reads the
     list of windows again 1 s after it has seen the list change and
     checks that second list: a first form read the list once, and in
     one run of a control build that read happened between the close of
     the status window and the box. `PORTHOLD.EXE /box` then writes the
     text of the box to a file: it has the first paragraph with the port
     and the error 10048, and the sentence that names `/uninstall`.
   * With `/quiet` in the same case, `/install` returns 5 after 28 s or
     more. No window with the name `MCP9X` is open 6 s after the start,
     no process `MCP9X.EXE` exists when `/install` has returned, and the
     log has one line `worker: start` 5 s after the return.
   * With a daemon that listens and a `PORTHOLD.EXE` that has a view of
     the memory of that daemon: `/install` with a `Bind` address that
     the machine does not have ends with 4, not with 0.
   * With a `PORTHOLD.EXE /event`, which opens the stop event of the
     daemon that `/install` starts and keeps the handle, and a `Bind`
     address that the machine does not have, without `/quiet`: the box
     opens 13 s or more after the start (16 s in the runs: the 15 s for
     which `/install` waits for the daemon to end), and its text, read
     with `PORTHOLD.EXE /box`, begins "MCP9X is installed, but it does
     not work:", has the sentence "The MCP9X that /install started has
     not stopped yet." and does not contain the words "is not running".
3. `/install`, `/install` again while that daemon runs, `/stop`, a
   start of the program, `/uninstall`. The daemon listens when each
   `/install` returns, two processes `MCP9X.EXE` run after the first
   (the supervisor and the worker), and `MCP9X.LOG` has one line
   `worker: start`
   after the first and two after the second: the second `/install`
   started a daemon. The script waits up to 10 s for each of the two
   counts, because the worker writes its log lines to the file from
   its `io` thread, which does so once a second. Nothing listens when
   `/stop` and `/uninstall` return.
4. `/stop` and a start of the program while the box of `/install` is
   open: one window with the name `MCP9X` is open (the status window
   is closed), and `/stop` returns in less than 10 s.

The script finds the windows with `xprop` on the display of
`tools/headless.sh` (the windows of the root property `_NET_CLIENT_LIST`
whose `WM_NAME` is `MCP9X`), takes "topmost" from the state
`_NET_WM_STATE_ABOVE`, which Wine gives a window with `WS_EX_TOPMOST`,
and captures a window with `import` of ImageMagick as a PPM file, so
that two captures of the same pixels give files with identical bytes. It
reads the text of a box with the fixture: `PORTHOLD.EXE 0 0 /box` finds
the dialog with the title `MCP9X` (`FindWindowA`), takes the longest
text of its static controls and writes it to `BOX.TXT` in its own
directory. The exit status of a `/install` without `/quiet` is not read:
nothing in the script closes its box.

**Wine starts the program of the `RunServices` value.** When a new
wineserver starts, Wine runs the programs that the key names. In a first
form of the script the part with the held port ended the wineserver
while the value of the failed `/install` was still there; the daemon
then started when the script ran its next program, took the port before
`PORTHOLD.EXE`, and `/install /quiet` returned 0 after 1 s. Measured
apart from the script: after `/install`, `/stop` and the end of the
wineserver, the log of the daemon had `worker: start` and
`net: listening` 5 s after the start of an unrelated program. The script
removes the value with `/uninstall` before it ends the wineserver, and
waits for the wineserver to end (`wineserver -w`).

**A capture without a window.** `import -window` with an empty window id
waits for a click. With a control build that opens no status window, the
script hung at its first capture. The script therefore captures only
when it has exactly one window id.

Under Wine, `/stop` does not show the delay that "The memory of a
stopped daemon" describes.

### The check on a guest

`tools/install_check.py` runs thirteen steps, 0 to 12, on one guest of
the bench and writes its record to `records/install/LABEL`: the list of
checks and the screenshots. The program under test is the release build
with the sample settings of `pkg/MCP9X.INI`, in which only `Secret` and
`Bridge` are filled in, in `C:\Program Files\MCP9X`, a path with a
space. The guest has its test daemon installed before the run and after
it. While a daemon runs, the tool sends it commands. It also types into
Start > Run through the automation socket of the emulator, with a daemon
running or without one, and looks at the screen. The fixture
`PORTHOLD.EXE` holds a TCP port or a view of the memory of the daemon
where a step says so, and with `/names` it tells a batch file whether a
daemon exists.

| Step | What is done | What is checked |
| :--- | :--- | :--- |
| before 1, on Windows 95 | the Welcome window of Windows is on the screen (`WELCOME.EXE`, started through the test daemon when it is not there); `/install` in a directory without `MCP9X.INI`. Step 0 runs while the Welcome window is on the screen. Afterwards the tool closes the Welcome window that it started | the Welcome window is a topmost window; a box is on the screen and Enter closes it; afterwards only the processes of the test daemon run |
| 0 | `PORTHOLD.EXE` has port 9801, the `Port` of the `MCP9X.INI` in `C:\MCP9XP`. A batch file that the test daemon starts runs `/install /quiet` there, runs `PORTHOLD.EXE /names` at once and 5 s later, installs the test daemon again and runs `PORTHOLD.EXE /names` once more. Then `/install` there, typed, and the test daemon installed again with a typed command | with `/quiet`: no window in the middle of the screen in 30 s; the exit statuses 5 and 0; no daemon after the failed `/install` and 5 s later, and a daemon after the second (exit statuses of `/names`: 4, 4 and 7, see "No daemon after a failed `/install`"); one line `worker: start` and the error 10048 in the log of that daemon; the port of the test daemon refuses connections for 33 s or more. Typed: the status window within 6 s of the command; another text in it 9 s after the command and again 2.5 s later; the box 28 to 40 s after the command by the clock of the emulated machine; its text, read by the test daemon; one line `worker: start` in the log |
| 1 | `/install /quiet` while the test daemon runs | the test daemon ends; the release build answers with the secret of its own `MCP9X.INI` |
| 2 | `/uninstall` | the port refuses connections; a box; the export of the `RunServices` key has no value `MCP9X` |
| 3 | Windows is shut down and the machine is started again | the port refuses connections for 15 s |
| 4 | `/install` in a directory without `MCP9X.INI` | a box; the port refuses connections; no value |
| 5 | `/install` | the daemon answers without a restart of Windows; the text of the box, read by the daemon; the hello has no debug, driver or serial capability and only the write class `W_GENERAL`; the value names the program in quotes; three processes (two of the daemon, one with the box); two files in the directory |
| 6 | a batch file runs `/stop` and starts the program while that box is open | the port refuses connections for less than 10 s |
| 7 | `/stop`, then the program without a switch | the port refuses connections after `/stop`; the daemon answers after the start; the value is still there |
| 8 | a batch file runs `/stop`, copies a second build over the program and starts it | the daemon that answers is the second build (the same file with another link time) |
| 9 | `SYS_RESET` with a restart of Windows | the daemon answers again, started from `RunServices` |
| 10 | `/install`; while its box is open and `PORTHOLD.EXE` has a view of the memory of the daemon, a batch file runs `/install /quiet` of a copy whose `MCP9X.INI` has a `Bind` address that the machine does not have, runs `PORTHOLD.EXE /names` at once and 5 s later, runs `/install /quiet` of the installed program and `PORTHOLD.EXE /names` once more | the exit statuses 4 and 0; no daemon after the first `/install` and a daemon after the second (exit statuses of `/names`: 4, 4 and 7, see "No daemon after a failed `/install`"); one line `worker: start` and the error 10049 in the log of the copy; the port refuses connections for less than 30 s; the first box is still open; the installed program answers |
| 11 | `/install` of that copy, typed | a box, less than 10 s after the command; the port refuses connections; the value names the copy |
| 12 | `/uninstall /quiet`, the test daemon installed again | the text of the box of step 11, read by the test daemon; the exports of the `RunServices` key after steps 2, 4 and 12 have no value `MCP9X`, and the export after step 11 has the value of the directory of that step; the files and directories of the run are deleted; the `RunServices` value of the test daemon and its two processes are there again |

On Windows 98, 98 SE and Me the tool prints that the check before step 1
is left out: it has no topmost window to test with there. A run has 124
checks on a Windows 95 guest and 120 on the others.

The batch files read the exit status of `/install` with `start /w`
and one `if errorlevel` line for each number ("The exit status in a
batch file"), write it to a file, and the tool reads that file when a
daemon answers again.

Step 10 has the three cases of "`/install` stops a daemon that does not
listen" and "The memory of a stopped daemon" in one batch file. The
copy's `/install` stops the installed daemon while `PORTHOLD.EXE` has
a view of its memory, so the block with the state "open" stays; a
`/install` that read that state would end with 0. Its own daemon
cannot listen, and in the 5 s after it a supervisor that was left
running would start workers, each with a line in the log.

**No daemon after a failed `/install`.** `/install /quiet` stops the
daemon that answers the tool, and the `/install` that installs the test
daemon again stops every daemon that it finds. A count of processes
through that daemon therefore cannot find a daemon that the failed
`/install` left: a first form of steps 0 and 10 had such a count, it
gave 0, and it would have given 0 for a program that does not stop its
daemon. Such a count is no evidence, and the tool does not make it. The
batch file therefore checks before the next `/install`:
`PORTHOLD.EXE 0 0 /names` and `PORTHOLD.EXE 0 5 /names` open the mutex
of the supervisor and the stop event, the two names by which `MCP9X.EXE`
itself finds a daemon, and end with 4 when neither exists and with 7
when both do. A third call after the `/install` of a daemon that listens
must end with 7, which shows on each system that the fixture finds a
daemon that is there. The values 4 and 7 were chosen because a
`PORTHOLD.EXE` that lacks the switch ends with 0.

**How the tool finds a window.** The tool takes a picture of the screen
before it types a command and another one later, and finds the rectangle
around the middle of the screen, above the taskbar, in which the two
differ. It reports a box when that rectangle is 120 to 520 pixels wide
and 110 to 300 high, its middle is within 16 pixels of the middle
column, and two looks half a second apart give the same rectangle. For
the status window the height is 60 to 104 pixels and the two looks are
0.3 s apart. Measured on
Windows 95, 98 SE and Me: the status window is 351 by 77 pixels. A box
with one or two lines of text is 299 or 314 pixels wide and 119 high.
The box of a failed `/install`, with its three paragraphs, is 399 by 204
pixels on Windows 95, 98 and 98 SE and 491 by 191 on Windows Me, at 800
by 600; in step 0 on Windows 95, where that box is in front of the
Welcome window, the rectangle that differs from the picture before is
162 pixels high. The tool prints whether the title bar of a box is that
of an active window, and presses Enter only then. The next section has
the measurements behind these rules.

### Effects of the tool and of the bench

The results in this section were caused by the tool or by the guest, not
by the program under test. Where a cause was not found, the paragraph
says so.

**A key after the Enter of Start > Run, on Windows 95.** The first form
of the tool pressed Shift before every step in which it sends the daemon
a command, to end a suspend of a Windows 95 guest, and found a box by
the dark blue of an active title bar. In its run on Windows 95
(4.00.950) the tool reported no box in step 2. The screenshot shows the
box of `/uninstall` with the grey title bar of an inactive window; the
box of step 5 was grey too, and the boxes of steps 4 and 11, after which
the tool had pressed no key, were active.

Each command was typed into Start > Run on that guest, with the test
daemon:

| Command | Key after the Enter | Box |
| :--- | :--- | :--- |
| `/uninstall` | none | active; Enter closed it |
| `/uninstall` | Shift at once | inactive; Enter did not close it |
| `/install` | none | active |
| `/install` | Shift after 0.5 s | active |
| `/install` | Shift at once | active |
| `/install`, the path in quotes | none | active |
| `/uninstall`, a maximized Notepad open | Shift at once | active, in front of Notepad |
| `/uninstall`, a maximized Notepad open | the letters `abc` at once | active, in front of Notepad |

"At once" is the next call of `tools/vmctl.py`, about 0.2 s after the
Enter. In every row the box was on the screen and in front of the other
windows. The daemon was not changed for this: it does not pass
`MB_SETFOREGROUND`, and a box that Windows shows without the focus stays
without it. The tool presses its wake key only when it has sent no key
for 60 s, so the tool sends no key between a command that it typed and
the box of that command, and it presses Enter only on a box whose title
bar is that of an active window. In the runs on Windows 98 SE the tool
never sent the wake key (the Shift that ends a suspend).

**The desktop of Windows 98 SE after one start.** In one run on the
Windows 98 SE guest the desktop was dark blue, with the Windows 98
logo, from the start of Windows in step 3; before that start and
after the next one it was the plain teal. The window tree had an
`Internet Explorer_Server` window below `SHELLDLL_DefView`: Windows
had drawn the page of the Active Desktop,
`C:\WINDOWS\Web\Wallpaper\Windows98.htm`, whose background is
`#000080`. `tools/vmctl.py screen` reports `titlebar` for 60 or more
samples of that blue in one row, so it reported a title bar all the
time, and the check of step 4 that a box appeared and that Enter
closed it failed, with the box on the screenshot.

The values of the desktop in `USER.DAT` (`GeneralFlags`, `Settings`,
`Wallpaper`, `FaultKey` and the others that were compared) were the same
in the disk image that was saved before the runs of this chapter and in
the image after that start. The file `Desktop.htt`, which Windows writes
for the page, had the date 2026-12-19 in the saved image and 2026-12-22
16:50, the minute of that start, afterwards: the page had been drawn at
least once before this chapter. Why Windows draws it after some starts
was not found out. The tool sends no key between the shutdown and the
desktop.

The tool does not read colours to find a box ("The check on a
guest"). The test by the difference was tried on saved pictures of
the two guests, among them the dark blue desktop with the box of
step 4, a box with an inactive title bar, a box in front of a
maximized Notepad, a desktop without a box and the Shut Down dialog:
it gave the rectangle of the box where there was one, and none
elsewhere.

**The screens of a shutdown.** Step 3 resets the machine when
`tools/vmctl.py` reports the screen "It's now safe to turn off your
computer" and the emulator still runs 10 s later. Measured on Windows 98
SE, five looks a second: the picture "Windows is shutting down" is
reported as `text`, and `safe` is reported only for the last screen,
2.4 s after the Enter of the Shut Down dialog. The reset of step 3
therefore comes only when Windows has shut down.

Windows Me shows that screen as well and then powers the machine off,
which ends the emulator. In six shutdowns of that guest (2026-12-26),
with 140 to 152 screenshots in the 2.3 to 2.6 s after the Enter, 9 to 12
screenshots showed the screen. They showed it for 0.10 to 0.12 s, until
the automation socket closed. The emulator process ended 0.44 to 0.46 s
after the first of them. `vmctl.py VM shutdown` takes a screenshot every
2 s. On this guest it usually fails: with "[Errno 32] Broken pipe" when
the socket closed between two screenshots, and with "86Box closed the
automation socket" when it closed during one. It returns 0 when a
screenshot shows the screen. In the four runs of the tool on this guest
on 2026-12-22 step 3 found that the emulator had ended, and started it.
One run on 2026-12-26 used a step 3 that reset the machine without
waiting. The command returned 0, and step 3 found the emulator process
running and called `vmctl.py VM reset hard`. The emulator ended and
nothing started it, so the run stopped with the failed check "no desktop
after 300 s". With the wait of 10 s step 3 starts an emulator that has
ended in that time. It also checks 3 s after a reset whether the
emulator still runs, and starts it when it does not.

**A picture of another size.** In one run on Windows 98 SE the tool
reported no box in step 2 and printed that the screen differed from the
one before the command in (0, 0, 640, 480): it prints that rectangle
when the picture before the command has another size than the picture
after it. The screenshot of the step, taken a moment later, has 640 by
480 pixels and shows the box with an active title bar. The picture
before the command was not kept, so its size is not known. The run
before it and the run after it on the same guest had no such result. Two
measurements on that guest did not show a picture of another size: 955
screenshots in 45 s, during which one daemon was replaced by another
twice, and a screenshot every 2 s for 10 minutes without input. The
cause was not found. The tool takes the picture before a command until
two in a row have one size, and when a later picture has another size it
prints both sizes and keeps the first picture as `before.png`; none of
the later runs printed either line.

**Win+R without a Run dialog.** Once, on Windows Me, Win+R opened no Run
dialog, and the command that the tool typed went to the desktop, where
the letters selected icons. In ten tries afterwards the dialog opened
each time. The tool looks for the dialog before it types (`type_run()`):
the lower left quarter of the screen has to differ from the picture
before the keys in a rectangle 250 pixels wide or more. When the dialog
does not appear, the tool presses Esc and Win+R once more, and stops the
steps when the dialog is missing a second time.

**A black picture of 80 by 400 pixels.** A screenshot of the Windows
Me guest after about 20 minutes without input had 80 by 400 pixels,
all black: Windows had switched the monitor off. Shift brought the
desktop back.

**A shutdown soon after the wake key.** On 2026-12-17 a shutdown of the
Windows 95 (4.00.950) guest that `tools/vmctl.py` started 3 s after the
Shift key that ends a suspend left the desktop unchanged. The tool waits
15 s between its wake key and the shutdown of step 3: 3 s after the key
and 12 s more before a shutdown. No shorter wait was tried.

**The mouse pointer.** The pointer of a guest is in the middle of the
screen, on the windows of `/install`, and it is an arrow with an
hourglass while Windows starts a program. The comparison of two
pictures of the status window leaves out a square around the middle
of the screen, 48 pixels wide, so that a pointer that changes does
not count as a text that changes.

**A batch file that the daemon started.** The DOS window of a batch
file stays after its last line, with the title "Finished" and the
name of the file, until someone closes it; `tools/install_check.py`
starts its batch files hidden. A key that is typed while such a
window is visible and has the focus opens a box of Windows ("This
MS-DOS program has terminated..."). Both were seen on Windows 95
(4.00.950) with a batch file that a trial script had started without
the flag `EXEC_HIDE`.

**Two boxes at once.** Windows 95 puts a message box about 22 pixels off
the middle of the screen when another message box is in the middle. The
tool accepts a rectangle whose middle is within 16 pixels of the middle
column only; the tool therefore does not recognise a box that Windows
has moved aside because of another box.

### The builds and the gates

**The builds.** `make` built the daemon and the fixture once, and every
run of the record used the three files of that build. The record
consists of the gates of this section, "The control builds" and "The
record on the seven systems".

| File | Bytes | SHA-256 |
| :--- | :--- | :--- |
| `build/MCP9X.EXE` (release) | 81408 | `fedc471f2f3594ecdcfd82cb670fa7207012cd51c8dd99ff659edb6a4752c943` |
| `build/debug/MCP9X.EXE` (debug) | 81920 | `8c01632ab11963724d5e81296f1c0db0d68f16310b990d6f350e33f18bbd2f40` |
| `build/fixtures/PORTHOLD.EXE` | 22528 | `2d3c74d567ecdae18b0750d213870382918ed25d1dbb3055d75525dc93e42e53` |

After the build the three files were copied, and the runs used the
copies. A list has the checksums of the copies and of
`tools/wine-install.sh`, `tools/install_check.py` and
`tools/headless.sh`; every part of the record checked that list before
its first run and after its last. `make` ran again as the first gate and
linked nothing: the files of `build/` were the copies, byte for byte,
afterwards.

**The gates.** All ran on the host with exit status 0:

| Gate | Result |
| :--- | :--- |
| `make check` | both builds: 204 imports, 0 unverified; `check_netthread`: 14 object files, 39 of 39 listed names in use |
| `make gate-selftest`, `make check-proto` | OK |
| `make hosttest` | 1464 checks, 0 failed |
| `make analyze`, `make cppcheck` | no message, no finding |
| `make lint` | no finding |
| `make dist` | `LICENSE.TXT` 1095, `MCP9X.EXE` 81408, `MCP9X.INI` 1941 and `README.TXT` 6415 bytes; the program has the checksum of the release build |
| `bridge/tests` | 977 passed |
| `tests/live` under Wine, debug build | 290 passed, 31 skipped; `bridge clients: 70, questions for the guest clock: 1, requests without a response: 1`; no heap message of Wine |
| `tests/live` under Wine, release build | 263 passed, 58 skipped; `bridge clients: 70, questions for the guest clock: 0, requests without a response: 0`; no heap message of Wine |
| `tools/wine-install.sh`, release build | 73 checks ok, at the start and at the end of the series of control builds |

The release build skips the 29 tests that need the debug build. Two
of the 29 are among the 31 that the debug build skips under Wine, for
another reason, so the release build skips 58.

**The build of the commit that adds this chapter.** After the recorded
runs, comments were reworded in four files of the sources
(`src/daemon/super.c`, `instwait.c`, `instwait.h` and
`src/fixtures/porthold.c`), and docstrings, comments and the texts of
checks in `tools/install_check.py` and `tools/wine-install.sh`; no check
was changed in what it tests. Sentences of `pkg/README.TXT`, of the
comments of `pkg/MCP9X.INI` and of a note in `tools/allowed-imports.txt`
were reworded too. `make` then built the three files again:

| File | Bytes | SHA-256 |
| :--- | :--- | :--- |
| `build/MCP9X.EXE` (release) | 81408 | `b1747327dfccc45eec2159f659a4cdabe5cf3b1e5f5ce08ad04fb62c79d3da9b` |
| `build/debug/MCP9X.EXE` (debug) | 81920 | `5b1970f8cea51880d27e959cf94deff95d9ab52dc90e1ab11d5641b7930f1ec3` |
| `build/fixtures/PORTHOLD.EXE` | 22528 | `6d1758bea06eb10b5a90b8cd5ef0c8aad90235d635130c34ccae6225cb0eb90e` |

A byte-by-byte comparison with the files of the record shows that each
build of the daemon differs in 12 bytes, which are 2 bytes of the time
stamp in the PE header (offset 88h) and 2 bytes of the time stamp of
each of the five directories of the resource section; the fixture
differs in the 2 bytes of the header. Every other byte is the same. The
differences are the times of the two links.

With the three files of this build and the tools of the commit, in the
night of 2026-12-22 to 2026-12-23:

| Check | Result |
| :--- | :--- |
| the gates of the table above | exit status 0 each. `make` linked nothing; both builds: 204 imports, 0 unverified; `make hosttest`: 1464 checks, 0 failed; `bridge/tests`: 977 passed; `tests/live` under Wine: 290 passed, 31 skipped with the debug build and 263 passed, 58 skipped with the release build, no heap message of Wine; `make dist`: `LICENSE.TXT` 1095, `MCP9X.EXE` 81408, `MCP9X.INI` 1983 and `README.TXT` 6484 bytes |
| `tools/wine-install.sh` | 73 checks ok |
| `tools/install_check.py` on Windows 95 retail, the debug build of the commit as the test daemon | 124 checks, 0 failed; the shutdown reached the "safe" screen |

The control builds, the runs on the other six systems and
`tests/live` on a guest were not repeated with this build. After these
checks sentences of the installation part of `pkg/README.TXT` were
reworded; `make dist` then gave a `README.TXT` of 6653 bytes
with the same `MCP9X.EXE`.

### The control builds

A control build is the release build of "The builds and the gates"
with one rule taken out; it is built from a copy of the sources. A
rule counts as tested when a check fails with its control build.

**Under Wine**, `tools/wine-install.sh`; the unchanged release build
passed all 73 checks at the start and at the end of the series:

| Control build | The rule that it lacks | ok | failed | Failed checks |
| :--- | :--- | ---: | ---: | :--- |
| `nostop` | `/install` stops a daemon that runs | 68 | 5 | `exit status 4` with the view of `PORTHOLD.EXE` (the result was 3), and the four checks of the second `/install`: its exit status 0 (the result was 3), `the daemon listens when the second /install returns`, the two starts of a worker in the log, `the daemon still listens 3 s later` |
| `nowait` | `/install` waits for the result of the worker | 57 | 16 | `exit status 4` twice and `exit status 5` (each result was 0), `no process of MCP9X.EXE runs when /install has returned` twice, `no daemon is left running: one start of a worker in MCP9X.LOG 5 s later`, the two checks that the text of the status window changes, `it is another window than the status window`, the three checks of the texts of the two failure boxes, `/install returned after 28 s or more`, `MCP9X.LOG names the error when /install returns`, `the daemon listens when /install returns` and `the daemon listens when the second /install returns` |
| `limit20` | the limit of the wait (35 s) is longer than the 30 s for which a worker tries its port | 71 | 2 | `MCP9X.LOG names the error when the box is open`, `MCP9X.LOG names the error when /install returns` |
| `notop` | the box is a topmost window | 72 | 1 | `the box is a topmost window` |
| `nostatus` | `/install` opens a status window | 68 | 5 | the two checks that one window, the status window, is open (2 s and 3 s after the start), `the status window is a topmost window`, and the two checks that its text changes |
| `quietwin` | `/install /quiet` opens no status window | 72 | 1 | `no window with the name MCP9X 6 s after the start of /install /quiet` |
| `statnotop` | the status window is a topmost window | 72 | 1 | `the status window is a topmost window` |
| `nofail` | `/install` ends its wait when the worker has given up | 63 | 10 | `exit status 4` twice (the result was 3, after 25 s), `/install returned in less than 10 s`, `it is another window than the status window`, the four checks of the texts of the two failure boxes, `no daemon is left running: one start of a worker in MCP9X.LOG 5 s later` twice |
| `keep` | a failed `/install` stops the daemon that it started | 66 | 7 | `no process of MCP9X.EXE runs when /install has returned` twice, `no daemon is left running: one start of a worker in MCP9X.LOG 5 s later` twice, `PORTHOLD.EXE has the port`, and the two checks of the box of a daemon that has not stopped |
| `nostopped` | the box of a failed `/install` says "not running" only when the daemon has stopped | 71 | 2 | `the box says that MCP9X does not work, with the Bind address and the Winsock error`, `the box does not say that MCP9X is not running` |
| `noclear` | `/install` clears the result in a block that the stopped daemon left | 72 | 1 | `exit status 4` with the view of `PORTHOLD.EXE` (the result was 0) |
| `nobusy` | the worker reports that it tries a port in use | 71 | 2 | the two checks that the text of the status window changes |
| `nofailed` | the worker reports that it has given up | 63 | 10 | the ten checks that fail with `nofail` (the exit status was 3 after 24 and 25 s) |
| `noopen` | the worker reports that it listens | 65 | 8 | `exit status 0: a daemon listens` and the other exit statuses 0 (each was 3, after 36 to 37 s), `PORTHOLD.EXE had its view: exit status 0`, `two processes of MCP9X.EXE run: the supervisor and the worker`, the three checks that the daemon listens (when each of the two `/install` returns, and 3 s later) |
| `nounmap` | `/install` unmaps its view of the memory before its box opens | 73 | 0 | none |
| `supkeep` | the supervisor clears the result before it starts a worker | 73 | 0 | none |
| `busy0` | the status window names a port in use only after 3 s | 73 | 0 | none |

Each run of a control build with a failed check ended with the exit
status 1 and the line `wine-install: FAILED`, and none stopped with a
shell error. In the run of `nowait` the script printed one message of
`grep` about a missing `MCP9X.LOG`; the check that reads the file is
among the 16.

**On a guest**, `tools/install_check.py`:

| Control build | Guest | Result |
| :--- | :--- | :--- |
| `notop` | Windows 95 (4.00.950) | 122 checks, 2 failed: `above the Welcome window: no box on the screen after 15 s` and `step 0: no box on the screen after 90 s`. Step 0 runs while the Welcome window is on the screen |
| `statnotop` | Windows 95 (4.00.950) | 122 checks, 1 failed: `step 0: no status window on the screen 6 s after the command` |
| `noclear` | Windows 98 SE | 116 checks, 4 failed, all in step 10: the exit statuses of the two `/install /quiet` were 0 and 4 in place of 4 and 0; `PORTHOLD.EXE /names` ended with 7 after the first and 5 s later; the log of the copy had 10 lines `worker: start`; step 11 did not run |
| `keep` | Windows 98 SE | 23 checks, 3 failed, in step 0: `PORTHOLD.EXE /names` ended with 7 after the failed `/install /quiet` and 5 s later; the log had 2 lines `worker: start`; the steps after step 0 did not run |

After each of the four runs the guest was at its desktop and had its
test daemon again, by the checksum that the tool prints at its end.

With `noclear` the first `/install /quiet` of step 10 read the state
"open" that the stopped daemon had left in the block that `PORTHOLD.EXE`
kept, and returned 0 at once; the daemon that it had started, whose
`Bind` address the machine does not have, kept running, and its
supervisor started a worker every second. The second `/install /quiet`
read the state "failed" that those workers wrote and returned 4, while
the daemon that it had started listened.

`keep` shows that the checks notice a failed `/install` that does not
stop its daemon ("No daemon after a failed `/install`"): on Windows 98
SE the check with `PORTHOLD.EXE /names` and the count of `worker: start`
lines both fail with it, and under Wine the count of processes fails
with it too.

No check of the two tools fails for the following, so they do not
count as tested:

* `/install` unmaps its view of the memory before its box opens
  (`nounmap`). The control build ran only under Wine, where the name of
  a block exists for as long as a process has a handle of it, and not
  for as long as a process has a view; the difference cannot be observed
  there. It did not run on a guest.
* The supervisor clears the result before it starts a worker
  (`supkeep`). The control build ran only under Wine.
* The status window names a port in use only after 3 s (`busy0`): no
  check reads the text of the window in its first 3 s.
* The worker writes the Winsock error before the state. No control
  build was made for the order.
* The status window of `/uninstall`: `/uninstall` shows it while it
  stops a daemon, and no check looks for it.

Tested under Wine only: the box of a daemon that has not stopped 15 s
after `/install` has asked it to stop (`nostopped`, and the two checks
of that box that fail with `keep`). The Wine script produces the
state with `PORTHOLD.EXE /event`, which keeps the stop event; on a
guest no step produces it.

### The record on the seven systems

Each guest had the debug build of this chapter as its test daemon. A
guest went through these phases in this order:

1. the debug build written to the guest with `tools/deploy.py`, and
   the checksum of the file on the guest read back;
2. `tools/install_check.py` with the release build;
3. `tests/live` against the debug build, then `SYS_HEALTH`;
4. the release build in the place of the test daemon, and `tests/live`
   against it;
5. the debug build back, `SYS_HEALTH`, the shutdown of Windows and
   the screen after it.

The guests ran in two groups, one of four guests and one of three: three
pairs of the VMs share a network device, and the two of a pair do not
run together.

| System | Build | `install_check.py` | `tests/live`, debug build | `tests/live`, release build | Shutdown |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Windows 95 retail | 4.00.950 | 124 checks, 0 failed | 306 passed, 15 skipped | 277 passed, 44 skipped | safe |
| Windows 95 OSR2 | 4.00.1111 | 124 checks, 0 failed | 306 passed, 15 skipped | 277 passed, 44 skipped | safe |
| Windows 95 OSR2, Polish | 4.00.1111 | 124 checks, 0 failed | 306 passed, 15 skipped | 277 passed, 44 skipped | safe |
| Windows 98 | 4.10.1998 | 120 checks, 0 failed | 314 passed, 7 skipped | 287 passed, 34 skipped | safe |
| Windows 98 SE | 4.10.2222 | 120 checks, 0 failed | 319 passed, 2 skipped | 290 passed, 31 skipped | safe |
| Windows 98 SE, Polish | 4.10.2222 | 120 checks, 0 failed, in the second run | 319 passed, 2 skipped | 290 passed, 31 skipped | safe |
| Windows Me | 4.90.3000 | 120 checks, 0 failed | 318 passed, 3 skipped | 289 passed, 32 skipped | the machine powered off |

The Polish Windows 98 SE guest had two runs. The first run of
`install_check.py` there had 76 checks and 3 failed: in step 9 no daemon
answered in the 600 s after `SYS_RESET`, steps 10 and 11 did not run,
and step 12 found no Run dialog, because Windows was not running ("A
restart of Windows 98 SE after which the machine did not start"). The
phases after it did not run. The guest was started again and restored
with step 12 of the tool, and all its phases were then run once more,
with no other VM running and with the same files. The table shows that
second run. The checksums of the three builds and of the tools were the
same before the first run of the record and after the second run.

No test failed in a run of the table. After the run against the debug
build `SYS_HEALTH` reported 9 restarts of the worker, and 7 on
Windows 98; after the run against the release build it reported 3 on
every guest. On each guest the release build skips the 29 tests that
need the debug build; on Windows 98 two of the 29 are among the 7
that the debug build skips there too. After each `tools/deploy.py`
the file on the guest had the checksum of the build that was written,
and the supervisor had restarted no worker.

The line of the run summary about the clients of the bridge named 70
clients in every run. The questions for the guest clock and the
requests without a response:

| System | Debug build | Release build |
| :--- | :--- | :--- |
| Windows 95 retail | 1 question, 1 request | 0, 0 |
| Windows 95 OSR2 | 1, 1 | 0, 0 |
| Windows 95 OSR2, Polish | 1, 1 | 3, 0 |
| Windows 98 | 3, 1 | 5, 0 |
| Windows 98 SE | 6, 1 | 6, 0 |
| Windows 98 SE, Polish | 2, 1 | 0, 0 |
| Windows Me | 1, 1 | 0, 0 |

Every run of the debug build has one request without a response, and no
run of the release build has one.

Windows Me turns the machine off at its shutdown, and the emulator
ends with it: the phase has no screen after the shutdown for that
guest, and the command that waits for the "safe to turn off" screen
ended with the status 1 there.

**The times of `install_check.py`.** By the clock of the emulated
machine, the box of step 0 opened 30.4 to 31.2 s after the command on
the seven guests, and the box of step 11 after 1.1 to 1.6 s. On four
guests the box of step 0 took the same time by both clocks. On the other
three it took, by the clock of the host and by that of the emulated
machine, 31.3 s and 31.0 s on the Polish Windows 98 SE, 34.5 s and 30.7
s on Windows 98, and 47.5 s and 30.6 s on Windows 98 SE. The emulators
of the last two ran their machines slower than the clock of the host
while four VMs ran at the same time. In step 10 the port refused
connections for 17.5 to 17.6 s on the three Windows 95 guests, 14.0 s on
Windows 98, 14.8 s and 13.2 s on the two Windows 98 SE guests and 10.3 s
on Windows Me.

### A restart of Windows 98 SE after which the machine did not start

In step 9 of `tools/install_check.py` the tool sends `SYS_RESET` with
the mode "restart" and with `force` set, about 0.4 s after the daemon
of step 8 has started. The daemon then calls `ExitWindowsEx` with
`EWX_REBOOT | EWX_FORCE`, and the tool waits up to 600 s for the
daemon of the next run of Windows. In two runs of the tool on
2026-12-22 no daemon answered in that time, and the screen stayed at
the picture that Windows shows while it shuts down:

| Run | Guest | Tick count of the guest before `SYS_RESET` (ms) |
| :--- | :--- | :--- |
| the first run: before the record, with an earlier build of this chapter's sources | Windows 98 SE | 113054 |
| the second run: the first run of the record | Windows 98 SE, Polish | 103931 |

Such a restart is called a hung restart below; a restart after which
Windows starts again is one that completes.

The state of the emulated machine was read in eight hung restarts:
in the second run of the table, and in seven later hung restarts on
the English Windows 98 SE guest, which occurred in two series of
restarts and in a trial ("The first series", "The second series"). In
each of the eight the emulated processor had been reset, and it had
not run the code that the BIOS runs after a reset: it faulted again
and again at one address inside a table of the BIOS. The readings
point to a fault of the emulator in the reset of the processor; no
line of the emulator's source was found that explains them. The
daemon, the installation and Windows had finished their steps before
the reset. A hung restart needs neither a restart request through the
daemon nor a forced restart: two of the eight followed a restart from
the Start menu. In the first run of the table only the screen was
read.

**The counts.** The outputs of all runs of the tool of 2026-12-22
that reached step 9 were kept, control builds among them:

| Guest | Runs that reached step 9 | No daemon after the restart |
| :--- | ---: | ---: |
| Windows 95 retail | 14 | 0 |
| Windows 95 OSR2 | 2 | 0 |
| Windows 95 OSR2, Polish | 3 | 0 |
| Windows 98 | 3 | 0 |
| Windows 98 SE | 14 | 1 |
| Windows 98 SE, Polish | 3 | 1 |
| Windows Me | 4 | 0 |

That is 2 of 17 runs on the two Windows 98 SE guests and none of 26 on
the other five. In the 15 runs on the two Windows 98 SE guests in
which the daemon answered again, the tick count before `SYS_RESET` was
91345 to 116514 ms and the daemon answered 24 to 31 s after the
request. The two runs of the first table are inside that range of
tick counts.

**The machine in the second run.** The state of the emulated machine
(ASUS P/I-P55T2P4, Pentium MMX 233) was read through the automation
socket of the emulator, 15 to 16 minutes after the request:

* The screen had the picture "Zamykanie systemu Windows." in the
  video mode 13h.
* The processor was in real mode (`CR0` 00000010h) with `CS` F000h. In
  two readings `IP` was 3B8Fh, with `SS:SP` 0000:FFFE; in a third it
  was E173h, with `SI` 3B8Fh. `EAX` was 9, `EBX` 1, `EDX` 543h and the
  flags 0002h.
* The bytes at F000:3B8F are FFh FFh, which is not a valid
  instruction. The vector of interrupt 6 is F000:8008, which jumps to
  F000:E14C. That handler looks at the bytes at the address of the
  fault: for the two-byte opcodes 0Fh 05h and 0Fh 04h it branches
  elsewhere, it skips a byte F0h, F2h or F3h, and for any other byte
  it returns with `IRET` to the address of the fault.
* The vector of interrupt 0, at 0000:0000, was 00CA:0FDB.
* The emulator counts the resets of the processor: a soft reset when
  only the processor is reset (through the keyboard controller,
  through port 92h or after a triple fault, for example), and a hard
  reset when the whole machine is reset (the start of the VM, the
  reset command of the emulator, a write to port CF9h). A restart
  that completes counts one soft reset and then one hard reset ("The
  first series").
  The emulator had counted 2 hard resets, which are the start of the
  VM and the reset of step 3, and 1 soft reset. The last reset was at
  306 s of the emulated time; the readings were at 1192 to 1263 s.
  The screenshot of step 5 was taken at most 299 s after the start of
  the VM, so the last reset is later than step 5. The request of step
  9 was sent about 22 s after that screenshot, and by the clock of the
  host the reset happened within about 10 s of the request.
* The word at 0040:0072 was 1234h.
* The disk image was last written 16 minutes before the readings,
  at the minute of the request (seen in a listing that was not saved).

The first megabyte of the memory was not saved in that run.

**After the reading.** The emulator of that guest ended by itself
less than a minute after the client that had taken the readings had
disconnected. It left no core dump and no line in its log. A second
client, a command that takes a screenshot, had waited for the socket
during the readings and had ended with a timeout after 60 s; the
socket takes one client at a time. The VM was then started again. The
desktop was on the screen 24 s after the start by the clock of the
emulated machine (the screen was not recorded before that), and at
46 s the installed daemon answered a request that carried the secret
of its `MCP9X.INI`. Its answers showed that the `RunServices` value
named `C:\PROGRAM FILES\MCP9X\MCP9X.EXE`, that two processes of that
file ran, that the supervisor had restarted no worker, and that the
daemon had started at a tick count of 11 s. Step 12 of the tool, run
without the other steps, then restored the guest (13 checks,
0 failed), and the table of "The record on the seven systems" shows
the run that followed for that guest. Of the observations of this
paragraph only the answers of the daemon and the output of step 12
were saved as files.

**The first series.** A script then restarted the English Windows 98
SE guest 30 times in the night of 2026-12-22 to 2026-12-23, in two
ways that alternated, 15 times each:

* `reset`: `SYS_RESET` with `force` to the test daemon, after which
  the host asked the daemon every 2 s, as step 9 of the tool does;
* `menu`: Start > Shut Down > Restart with the keyboard, after which
  the host sent nothing to the guest until the desktop was on the
  screen again.

Before each restart Windows was shut down and the machine was reset
with the hard reset of the emulator, so that each restart was the
first one after a reset of the whole machine, as in the tool, and the
script waited until the tick count of the guest was 90000 ms or more.
After the request the script took a screenshot and read the reset
counters of the emulator every 2 s. When the desktop was not on the
screen 240 s after the request, it saved the registers of the
processor and the first megabyte of the memory before it reset the
machine. During the series the file in which the emulator keeps the
CMOS memory of the machine was copied each time the emulator had
written it.

All 15 restarts with `menu` completed, and 14 of the 15 with `reset`.
In each of these 29 the emulator counted one soft reset and then one
hard reset. With `reset` the first screenshot, 2 s after the request,
showed no desktop, and the soft reset was counted then (in one
restart at the second reading, after 4 s); the desktop was on the
screen again after 26 to 28 s, and the daemon answered after 25 to
29 s. With `menu` the desktop had left the screen after 8 s, the soft
reset was counted after 8 to 10 s, and the desktop was on the screen
again after 32 to 37 s. The 7th restart of the series, the 4th with
`reset`, with a tick count of 90515 ms before the request, was a hung
restart: the emulator counted the soft reset 2 s after the request
and no hard reset, the screen kept the picture of the shutdown, and
no daemon answered in 240 s. One hung restart of 15 against none of
15 is no evidence of a difference between the two ways (Fisher's
exact test, two-sided: p = 1).

**The saved state.** The script saved the state 4 minutes after the
request of that hung restart. The registers match those of the second
run with two differences, `EAX` (7, not 9) and the overflow flag
(flags 0802h, not 0002h): `CS` F000h, `EBX` 1, `EDX` 543h, and 0 in
`ECX`, `ESI`, `EDI`, `EBP`, `DS` and `ES`. `FS` and `GS`, which were
not read in the second run, are 0 as well. The script read
them while the processor was in the handler of interrupt 6, where
`SS:SP` is 0000:FFF8, six bytes below the 0000:FFFE of the second run.
The saved memory shows the rest:

* **The stack.** At 0000:FFF8 it holds the frame of interrupt 6: the
  return address F000:3B8F and the flags 0802h. The word above it, at
  0000:FFFE, is 0000h. Below 0000:FFF2 the memory still holds 32-bit
  code, so nothing with a deeper stack ran after `SP` was 0.
* **What the BIOS does in a restart that completes.** The reset
  vector F000:FFF0 jumps to F000:F470, which loads `GS` from `DX`
  (543h after a reset of this processor) and reads the status of the
  keyboard controller. With the system flag set and the processor in
  real mode it sets `SS:SP` to 0000:0400 and calls F000:158C from
  F000:F49B. That routine reads the CMOS register 0Fh; when it is 0
  and the word at 0040:0072 is 1234h, it writes AAh to the register
  and then 06h to port CF9h, which the emulator counts as a hard
  reset. Among the copies of the CMOS file, one copy with AAh in
  register 0Fh exists for each of the 28 restarts that completed
  while the copies were made (the copying began after the first
  restart).
* **What Windows does.** The code of `WIN.COM` at 04CC:3B6B calls a
  routine that resets the disks (`INT 21h` with `AH` 0Dh, `INT 13h`
  with `AH` 0), disables the interrupts, sets `AX` to 0 and writes
  1234h to 0040:0072. At 3B79 it compares a byte of its data with 0;
  the jump at 3B7F goes, when the byte is 0, to a far jump to
  FFFF:0000 at 3B88. Otherwise it runs `MOV AL,0FEh` at 3B81, `OUT
  64h,AL` at 3B83 (the command of the keyboard controller that pulses
  the reset line of the processor), `HLT` at 3B85 and a jump back to
  the `HLT` at 3B86. The far jump would lead to a hard reset without
  a soft reset; every restart of the two series had a soft reset, so
  Windows took the path through the keyboard controller.
* **Where the processor was.** F000:3B8F is inside a table of the
  BIOS, not in code. The BIOS segment has no jump or call to that
  address and no word with the value 3B8Fh. The bytes from F000:3B81
  are `3B 00`, `1A 06 00 00`, `00 00`, `06`, `43`, `C0 03 BF`, `3F`
  and `FF FF`. Read as instructions they are `CMP AX,[BX+SI]`,
  `SBB AL,[0000h]`, `ADD [BX+SI],AL`, `PUSH ES`, `INC BX`,
  `ROL BYTE [BP+DI],0BFh`, `AAS` and the invalid FFh FFh at 3B8F. If
  they are executed with 0 in `BX`, `SI`, `BP`, `DI`, `SP`, `DS`, `SS`
  and `ES`, the result matches the readings: the one `INC BX` makes
  `EBX` 1, the one `PUSH ES` puts the word 0000h at 0000:FFFE, and
  the processor faults at 3B8F. `SBB`, `ADD` and `ROL` then work on
  the byte at 0000:0000, the low byte of the vector of interrupt 0,
  and `AAS` leaves the low digit of `AL` in `AX`; when that digit is
  above 9 or the auxiliary carry flag is set, it first takes 6 from
  `AL` and 1 from `AH` and sets both carry flags. Of the offsets
  3B40h to 3B8Fh, only a start at 3B7Eh, 3B7Fh, 3B81h, 3B83h, 3B85h,
  3B87h or 3B89h reaches the fault at 3B8Fh after one `PUSH ES` and
  one `INC BX`. Among the seven are the offsets of the `MOV`, the
  `OUT` and the `HLT` of `WIN.COM`.

**The second series.** One hung restart of 15 does not show whether
the way of the restart matters, and the two ways of the first series
differ in three things: who asks Windows for the restart, whether the
restart is forced, and what the host sends to the guest while it
waits. A second series on 2026-12-23 had four ways, 20 restarts each,
in the order `reset`, `menu`, `run6`, `soft`, with the hard reset and
the wait for the tick count of the first series before each restart:

| Way | Asked through the daemon | Forced |
| :--- | :--- | :--- |
| `reset`: `SYS_RESET` with `force`, then the wait of step 9 | yes | yes |
| `soft`: `SYS_RESET` without `force`, then the same wait | yes | no |
| `run6`: `rundll32.exe shell32.dll,SHExitWindowsEx 6` typed at Start > Run | no | yes |
| `menu`: as in the first series | no | no |

The rules for judging the result were written down before the first
restart of this series and of its trial. At that time the first
series was still running; the results read by then were 1 hung
restart of 9 with `reset` and none of 9 with `menu`:

* One hung restart with the readings of "The saved state" (soft reset
  counted, no hard reset, the frame of interrupt 6 with the return
  address F000:3B8F, `EBX` 1) with `menu` or `run6`, in either
  series, shows that a request to the daemon is not needed for it.
* If `menu` and `run6` have no such restart in both series (55
  restarts) and the other two ways have some, Fisher's exact test
  (two-sided, 0.05) compares `reset` and `soft` together with `menu`
  and `run6` together, over both series, to decide whether the rate
  depends on the request to the daemon.
* The same test compares the forced ways, `reset` and `run6`, with
  the other two. No other comparison is tested.
* No hung restart in the 80 restarts means that the conditions of the
  series differ from those of the first series and of the runs of the
  tool, and that the hung restart
  cannot be produced on demand (with a rate of 1 in 14 the
  probability of this result is 0.3 %).
* A restart that does not complete and has other readings is
  described on its own and is not included in any of these counts.

The script waited 150 s for the desktop in this series, and before
each request it saved the first 500h bytes of the memory.

**The trial.** Before the series the script was tried with one `soft`
restart and one `run6` restart. The `soft` restart completed. The
`run6` restart was a hung restart with the readings of the first
rule. The rules do not say what a restart of the trial counts as.
That was decided after the trial, when the results of the first 6
restarts of the series had been read (8 had been made by then) and
one of the 6, with `reset`, was a hung restart: the two restarts of
the trial are in no count that the rules compare, and the hung one is
described as a hung restart outside both series.

**The result of the second series.** All 80 restarts were made:

| Way | Restarts | Hung restarts | Position of each hung restart among the 80 |
| :--- | ---: | ---: | :--- |
| `reset` | 20 | 2 | the 5th and the 17th |
| `soft` | 20 | 0 | none |
| `run6` | 20 | 1 | the 79th |
| `menu` | 20 | 2 | the 14th and the 54th |

In each of the 75 restarts that completed, the emulator counted one
soft reset and then one hard reset. The soft reset was counted 2 s
after the request with `reset`, 4 s with `soft`, 8 to 10 s with
`menu` and 9 s with `run6`, and the desktop was on the screen again
26 to 30 s after the request with `reset` and `soft`, and 32 to 35 s
after it with `run6` and `menu`. Each of the 5 hung restarts has the
readings of the first rule, and every other restart completed. The
tick count before the request was 90019 to 90601 ms in the 80
restarts and 90218 to 90549 ms in the 5 hung restarts.

The CMOS file was copied during the trial and the series. One copy
with AAh in register 0Fh exists for each of the 76 restarts that
completed (75 of the series and 1 of the trial), and the emulator did
not write the file in the 150 s after the request of any of the 6
hung restarts (5 of the series and 1 of the trial).

The rules give the following:

* The first rule: `menu` has 2 hung restarts and `run6` has 1, so a
  hung restart does not need a restart request through the daemon.
  The 2 with `menu` show that it does not need `force` either.
* The second rule: its condition is not met, so its test does not
  apply. Over both series, 3 of the 55 restarts that were requested
  through the daemon were hung restarts, and so were 3 of the 55 that
  were not requested through it.
* The third rule: over both series, 4 of the 55 forced restarts were
  hung restarts, and so were 2 of the 55 that were not forced.
  Fisher's exact test, two-sided, gives p = 0.68, so the counts are
  no evidence that `force` matters. With counts this small the test
  would not detect a weak effect of `force`: with 6 hung restarts
  among 110 it gives p < 0.05 only when all 6 are in the same group
  (p = 0.03).
* The fourth rule does not apply: the series had hung restarts.

`soft` is the only way without a hung restart. The rules have no
comparison of one way with the other three, and none is made here. If
5 hung restarts are distributed at random over the 80 restarts, the
probability that at least one of the four ways has none is 75 %.

Over both series 6 of 110 restarts were hung restarts.

**The eight states together.** The script saved the registers and the
first megabyte of the memory in the hung restart of the trial and in
the 5 of the second series, 150 s after the request. In each of the
six, `IP` is 3B8Fh or an address in the handler of interrupt 6, `EBX`
is 1, `EDX` is 543h, `GS` is 0, the stack holds the same frame with
the return address F000:3B8F, and the word at 0000:FFFE is 0000h, as
in "The saved state". Only `EAX`, the flags and the byte at 0000:0000
differ from it. The byte at 0000:0000 is the only byte of the vector
of interrupt 0 that differs from the copy that the script had made
before the request.

With 0 in `AH` and 9Eh at 0000:0000, the bytes from F000:3B81 turn a
value *a* in `AL` into a byte at 0000:0000 and a value in `EAX` that
depend only on *a*, and the flags, as the emulator computes them,
follow from that byte and that value (a processor leaves the overflow
flag undefined after a `ROL` by more than 1; the emulator sets it
from the result). If the byte at 0000:0000 was 9Eh before the
restart, as in the six states where it was read, exactly one value of
*a* gives the byte, `EAX` and the flags of each of the eight states:

| Hung restart | Guest, way | Byte at 0000:0000, before the request and in the hung state | `EAX` | Flags | *a* that gives these readings |
| :--- | :--- | :--- | ---: | :--- | ---: |
| second run of the first table | Polish, `SYS_RESET` of the tool | not read, DBh | 9 | 0002h | B8h |
| first series, the 7th restart | English, `reset` | not read, BAh | 7 | 0802h | 76h |
| trial of the second series | English, `run6` | 9Eh, FFh | 1 | 0002h | 00h |
| second series, the 5th restart | English, `reset` | 9Eh, 64h | FF04h | 0013h | C9h |
| second series, the 14th | English, `menu` | 9Eh, FFh | 1 | 0002h | 00h |
| second series, the 17th | English, `reset` | 9Eh, FFh | 1 | 0002h | 00h |
| second series, the 54th | English, `menu` | 9Eh, FFh | 1 | 0002h | 00h |
| second series, the 79th | English, `run6` | 9Eh, 90h | 3 | 0802h | 22h |

The byte in the hung state depends only on *a*, so *a* follows from
it; the byte before the request enters only through what `AAS`
leaves in `EAX` and in the flags. On the English guest that byte was
9Eh in each of the 82 copies that the script of the second series
made before a request, 80 in the series and 2 in the trial; the first
series made no copy. On the Polish guest the byte was not read before
the hung restart. One reading of 2026-12-23, on the desktop 88 s
after a start of that VM, showed the vector 00CA:0F9E, whose low
byte, at 0000:0000, is 9Eh. If the byte was 9Eh before the hung
restart too, the value B8h gives the three readings of the first row.

Four of the eight rows have 00h in the last column: a processor that
starts at 3B81h with exactly the register values of a reset and
executes the bytes from there produces their readings (and so does a
start at 3B7Eh or 3B7Fh with those values). 3B81h is the offset of
the first of the last three instructions of `WIN.COM`, the
instruction that follows the conditional jump at 3B7F; a processor
starts at FFF0h after a reset. The other four rows need 76h, B8h, C9h
or 22h in `AL` at that offset (or a start at 3B83h or 3B87h with a
matching value). A reset of the emulated processor sets `EAX` to 0,
and where these four values come from was not found.

**What the readings rule out, and what they point to.** In none of
the eight hung restarts did the reset code of the BIOS do what it
does in a restart that completes: no hard reset followed. In the
seven with a saved state it did not run at all. `GS` is 0 and not
543h (`GS` was not read in the second run of the first table). The
word at 0000:03FE is 0286h and not the return address F49Eh of the
call at F000:F49B, so `SP` was not 0400h. No AAh was written to the
CMOS memory: the emulator did not write the CMOS file at all between
the request and the reset by the script. The handler of interrupt 6
returns to the address of the fault, so the processor stays at 3B8F
while the screen keeps the last picture of Windows.

The source of the emulator (86Box at commit `9470f979`) shows the
following. The counter of soft resets is the first line of the
function that resets the processor (`reset_common()` in
`src/cpu/x86.c`); the function sets the registers to 0, `CS` to F000h
and the instruction pointer to FFF0h, and the code of the keyboard
controller then sets `EDX` to 543h (`src/device/kbc_at.c`). `EDX`
543h with 0 in `ECX`, `ESI`, `EDI`, `EBP` and in the segment
registers other than `CS` therefore shows that the reset was carried
out. On this machine the command FEh is not carried out
in the write to port 64h but by the poll timer of the keyboard
controller, up to 100 µs later, so the processor is most likely
reset while it executes the `HLT`, and the `HLT` of the emulator
moves the instruction pointer back onto itself
(`src/cpu/x86_ops_misc.h`).

A processor starts at F000:FFF0 after a reset whatever ran before
it, and the first instructions from there load `GS`. The emulated
processor had been reset and then executed bytes at the offsets of
the last instructions of `WIN.COM`, in the segment of the BIOS. No
sequence of events on a correctly working machine was found that
gives these readings: the BIOS has no path to that address, and an
interrupt taken right after the reset would have to return to an
offset of `WIN.COM`. The readings therefore point to a fault of the
emulator in the reset of the processor; they do not prove it, and
three things were not found: a line of the emulator's source that
explains the readings, the origin of the values in `AL` of four of
the eight states, and the reason why only some restarts hang. Windows
had reset the disks and had asked for the reset before it happened;
no process of Windows exists at that point. The other five systems
had no hung restart in 26 restarts through `SYS_RESET`; which code
they run for the reset was not read.

**What this means for the tool and for a real machine.** Step 9 of
`tools/install_check.py` has failed in 2 of 17 runs on the two
Windows 98 SE guests of the bench, most likely both times because of
this fault. Such a run shows the picture of the shutdown and, through
the automation socket, one soft reset and no hard reset after the
request; the guest is started again, step 12 of the tool restores it,
and the run is repeated, as in the record. The daemon needs no change
for this fault, because the restart hangs after Windows has shut
down, and 2 of the 35 restarts from the Start menu in the two series
were hung restarts as well. Step 9 keeps `force`: the two series are
no evidence that a restart without it hangs less often (2 of the 55
restarts without `force` and 4 of the 55 with it were hung restarts).
A real processor starts at F000:FFF0 after a reset, so a real machine
that works correctly cannot give these readings; a real machine can
stop at the same screen for another reason. Step 4 of "A real
machine" restarts Windows from the Start menu and says what to record
when the machine does not start again, and step 5 restarts it through
`SYS_RESET`.

**A ninth and a tenth state.** On 2026-12-23 two restarts in the check
of `tools/restart_check.py` were hung restarts: one of the English
Windows 98 SE guest, after a `SYS_RESET` without `force`, and one of
the Polish guest, after a `SYS_RESET` with `force` ("A restart through
the daemon: `tools/restart_check.py`"). Their readings match those of
the eight states; in the last column of the table of "The eight states
together" they would have 18h and 00h. The two restarts are in neither
series, and the counts and comparisons of this section do not include
them.

### A daemon installed from the package alone

`PLAN.md` (section 8) asks for one real machine at each milestone.
Before that run, its procedure ("A real machine") was run once on a
guest without the guest kit, which is the set of files that the bench
copies to `C:\MCP9X` of a guest (`make guestkit`: the daemon, its debug
build, the test programs and batch files). The Windows 95 (4.00.950) VM
was restored to its saved state `pre-mcp9x`, in which no daemon is
installed; the directory `C:\MCP9X` of that state, with the guest kit,
was deleted in the stopped image, and the four files of the package were
copied to a new `C:\MCP9X`: a release build, `README.TXT`, `LICENSE.TXT`
and `MCP9X.INI` with `Secret`, `Bridge` and `Log=1` set on the host. The
release build of this section is an earlier one than that of "The builds
and the gates" (78336 bytes, SHA-256
`76d910c328b80cc992adfb781fd3aa257f39bedad828663d1a8ce6fc8e1a6601`). The
status window of `/install`, the boxes of a failed `/install`, the stop
of a daemon that does not listen and the exit statuses 3 to 6 were added
after that build; the text of the box of a `/install` that succeeded is
the same in both. The section was not repeated with the later build; its
last part has the runs of the later build against a daemon installed in
`C:\Program Files\MCP9X`. Two things of the bench remained on the guest:
the `RunServices` value `NetProbe`, whose program was deleted with the
directory, and an empty `C:\WINDOWS\TEMP\NETPROBE.LOG`. The state that
the guest had before was saved first and restored afterwards.

| Step | Result |
| :--- | :--- |
| `C:\MCP9X\MCP9X.EXE /install` at Start > Run | the box "MCP9X is installed and running." on the screen 1.6 s after the command; Enter closed it; the daemon answered |
| `tests/live` with the secret of that `MCP9X.INI` | 274 passed, 46 skipped, 1 failed: `test_a_window_that_does_not_answer_fails_alone` started `C:\MCP9X\HANG32.EXE`, which exists only on a guest with the guest kit |
| the files, keys and windows after that run | the five files of `C:\MCP9X` (the four and `MCP9X.LOG`); no `MCP9XT` or `MCP9XCOM` in `C:\WINDOWS\TEMP`; no key `Software\MCP9X-LiveTest`, `Software\MCP9X-Test` or `MCP9X.TestSrv`; no window other than the taskbar and the desktop; the processes of the daemon, with 3 restarts of the worker |
| Windows shut down and the machine started again | the daemon answered, uptime 17 s, no restart of the worker |
| `C:\MCP9X\MCP9X.EXE /stop` at Start > Run, then the program without a switch | the port refused connections after the first and accepted them after the second |
| the daemon installed from `C:\Program Files\MCP9X` (`/install /quiet`, started through the running daemon), `C:\MCP9X` deleted | the daemon of the new directory answered 0.5 s later; the value names it |
| `"C:\Program Files\MCP9X\MCP9X.EXE" /uninstall` at Start > Run | a box; Enter closed it; the port refused connections, and still refused them for 15 s after the next start of Windows |

The scenarios of phase 2 had used `C:\MCP9X` of the guest kit as
their directory and for `HANG32.EXE`. `tests/live` got a fixture,
`scenario_kit`: on a Windows 9x guest that lacks the directory or the
program it makes the directory and copies the program from
`build/fixtures`, and at the end of the run it removes what it made.
With it, on the same guest:

| Daemon | Run | Result |
| :--- | :--- | :--- |
| in `C:\MCP9X` (the directory exists, `HANG32.EXE` does not) | `tests/live/test_scenarios.py` | 8 passed; `HANG32.EXE` was gone afterwards |
| in `C:\Program Files\MCP9X`, no `C:\MCP9X` | `tests/live/test_scenarios.py` | 8 passed; `C:\MCP9X` was gone afterwards |
| the same, installed again with `/install` at Start > Run | `tests/live` | 275 passed, 46 skipped; `bridge clients: 71`; nothing of the tests left on the guest, as in the table above |

On that guest 46 tests were skipped: 29 need the debug build, 13 need a
stock class that Windows 95 (4.00.950) does not have, 3 need a write
class that the sample `MCP9X.INI` leaves off (2 sector I/O, 1 port I/O),
and 1 needs `--long-tests`.

Two tests of `test_com.py` read the lines that the worker writes to
`MCP9X.LOG` when a COM server faults at its unload
(`test_an_exception_of_a_server_at_its_unload_ends_the_worker`, two
cases, and
`test_an_exception_at_the_unload_after_a_session_end_ends_the_worker`).
With the sample `MCP9X.INI`, which has `Log=0`, the three cases failed
on Windows 95 (4.00.950) and on Windows 98 SE when they read the size of
a file that did not exist. The tests therefore run without the file: the
restart of the worker and the next creation are checked, the lines of
the log are not read, and the run summary has the line
`the daemon has no MCP9X.LOG: the lines of the log were not read` for
each case.

**The later build, installed in `C:\Program Files\MCP9X`.** In the runs
of "The record on the seven systems", two guests had one more phase. The
test daemon wrote the release build of this chapter and the sample
`MCP9X.INI`, with `Secret` and `Bridge` filled in, to
`C:\Program Files\MCP9X` and ran `/install /quiet` there; the daemon of
that directory answered 0.5 s later, and the `RunServices` value named
it. `tests/live` then ran against it:

| System | Result | Skipped |
| :--- | :--- | :--- |
| Windows 95 retail | 275 passed, 46 skipped | 29 need the debug build, 13 a stock class that the system does not have, 3 a write class that the sample `MCP9X.INI` leaves off, 1 `--long-tests` |
| Windows 98 SE | 288 passed, 33 skipped | 29 need the debug build, 3 a write class that the sample `MCP9X.INI` leaves off, 1 `--long-tests` |

No test failed. The run summary had the line about the missing
`MCP9X.LOG` three times in each of the two runs. Afterwards the
daemon of that directory ran `/install /quiet` of the test daemon,
and the two files and the directory were deleted.

### A restart through the daemon: `tools/restart_check.py`

Step 5 of "A real machine" restarts Windows through the daemon. Its
tool, `tools/restart_check.py`, was written on 2026-12-23. It opens a
session with the daemon, reads `SYS_HEALTH`, sends `SYS_RESET` with the
mode "restart", and waits for the `SYS_HEALTH` answer of a daemon that
a new run of Windows started. `force` is set only with the switch
`--force`, and the wait is 180 s unless `--wait` gives another time.
The wait and the test for a new run are `wait_for_restart()` and
`daemon_after_reset()` of the bridge
(`bridge/src/mcp9x_bridge/tools_sys.py`), which the tool `sys_reset` of
the bridge uses when it is called with `wait_s`: an answer counts when
the tick count of the guest is lower than it was before the request, or
when another supervisor of the daemon answers. The tool ends with 0
after such an answer. It ends with 1 when the request failed or when no
such answer came in the wait, and its last line says which: no restart
was requested, the request started no restart (the daemon answered it
with an error, or could not be reached for it), the request got no
valid response, or which daemon, if any, answered at the end of the
wait.

**The check on the seven systems.** On 2026-12-23 each guest of the
bench was started and restarted twice with the tool. The daemon was the
test daemon that the guest starts from `RunServices`
(`C:\MCP9X\MCP9XD.EXE`, a debug build that the earlier runs of this
chapter had left there). The first restart has `--force --wait 5`. No
restart completes within 5 s, so the tool must end with 1. The second
restart, requested from the desktop of the next run of Windows, uses
the command of step 5: without `--force`, with the wait of 180 s. The
times are those of the host; up to three guests ran at the same time.
After these runs the tool was changed in the lines that it prints when
the request fails before the wait, where the tool tells a request
without a valid response apart from a request that the daemon answered
with an error, and in its docstring. The two restarts were then
repeated with the changed file on Windows 98: exit status 1 after the
5 s, and exit status 0 after 22.9 s. The texts of two of the changed
lines were changed once more after that repeat; the repeat printed
neither of them.

| System | `--force --wait 5` | The command of step 5 |
| :--- | :--- | :--- |
| Windows 95 (4.00.950) | exit status 1, "no daemon answered at the end of the 5 s" | exit status 0, "the daemon of a new run of Windows answers after 39.3 s" |
| Windows 95 OSR2 | the same | exit status 0, after 22.4 s |
| Windows 95 OSR2, Polish | the same | exit status 0, after 27.9 s |
| Windows 98 | the same | exit status 0, after 22.3 s |
| Windows 98 SE | the same | exit status 1, "no daemon answered at the end of the 180 s" (a hung restart, below); in the repeat exit status 0, after 27.6 s |
| Windows 98 SE, Polish | the same; the restart that this run started was a hung restart (below) | after a new start of the guest: exit status 0, after 24.7 s |
| Windows Me | the same | exit status 0, after 28.8 s |

**Two hung restarts in the check.** Two of the 17 restarts of the check
on the seven systems were hung restarts, both on the emulated machine
of the Windows 98 SE guests: the second restart of the English guest,
and the first restart of the Polish guest. The screen stayed at the
picture of the shutdown. In the first case the tool ended with 1 after
its 180 s. In the second the tool had ended after its 5 s, and a wait
of 300 s for the port of the daemon began 20 s later. No connection was
made during that wait. The state of each machine was read once, with
the calls that the script of the second series uses ("A restart of
Windows 98 SE after which the machine did not start", "The eight states
together"). The reading on the English guest was made about 17 minutes
of the machine's time after its last reset, and the reading on the
Polish guest about 8 minutes after its last reset.

| | English guest | Polish guest |
| :--- | :--- | :--- |
| Request | `SYS_RESET` without `force` | `SYS_RESET` with `force` |
| Soft and hard resets that the emulator had counted since the start of the VM | 2 and 2, after one restart that completed | 1 and 1 |
| `CS`, `EBX`, `EDX`, `FS`, `GS` | F000h, 1, 543h, 0, 0 | the same |
| Stack at 0000:FFF8 | the frame with the return address F000:3B8F and the flags 0002h, then the word 0000h | the same |
| Vector of interrupt 0 at 0000:0000 | `8b 01 00 00` | `ff 0f ca 00` |
| `EAX` | 9 | 1 |
| Value in `AL` at F000:3B81 that gives the byte at 0000:0000, `EAX` and the flags, if that byte was 9Eh before | 18h, and no other | 00h, and no other |

The emulator counts 1 hard reset when a VM starts, and a restart that
completes adds one soft and one hard reset, so each of the two restarts
added a soft reset and no hard reset, as each hung restart of the
series did. On the Polish guest the last three bytes of the vector are
those of the reading of 2026-12-23 in "A restart of Windows 98 SE after
which the machine did not start" (`9e 0f ca 00`). The two states are a
ninth and a tenth with the readings of the eight. The tenth has 00h in
`AL`, the value that `AL` holds after a reset, as four of the eight
have. The ninth needs another value, as the other four do. The ninth is
the first hung restart that followed a `SYS_RESET` without `force`:
none of the 20 restarts of the way `soft` in the second series hung.
The two restarts are in neither series, and no count of the series
changes. After each, the emulator was stopped, the guest was started
again, and the check of that guest continued with the command of step
5.

**The command of step 5 against the release build.** The check on the
seven systems ran against the debug build. On 2026-12-23, after that
check, the command of step 5 was run against the release build of the
package, in two runs on the Windows 98 SE guest. The first run made one
restart. The test daemon of the guest wrote the four files of
`build/dist` to `C:\Program Files\MCP9X` and ran
`MCP9X.EXE /install /quiet` there; the command was not typed at Start >
Run. `MCP9X.EXE` was the build that step 1 of "A real machine" names
(81408 bytes, SHA-256
`b1747327dfccc45eec2159f659a4cdabe5cf3b1e5f5ce08ad04fb62c79d3da9b`),
and `MCP9X.INI` had the three settings of step 2: a secret, the address
of the bridge host and `Log=1`. `/install` stopped the test daemon, and
the daemon of that directory answered 0.5 s after the connection to the
test daemon had ended. Its hello had no `CAP_DEBUG`, its only write
class was `General`, and the `RunServices` value named
`C:\PROGRAM FILES\MCP9X\MCP9X.EXE`. The tool was then run with the
address of the guest and the secret of the package, without `--force`
and without `--wait`.

| | Reading |
| :--- | :--- |
| Before the request | the tick count of Windows was 44772, and the worker of the package daemon had run for 1327 ms |
| The tool | "SYS_RESET accepted (not forced)", then "the daemon of a new run of Windows answers after 26.3 s; its worker has run for 3523 ms"; exit status 0 |
| The daemon after the restart | the same `RunServices` value; two processes of `C:\PROGRAM FILES\MCP9X\MCP9X.EXE`, with other process ids than before the request; a `SYS_HEALTH` report with an uptime of 31.0 s and no restart of the worker; `MCP9X.EXE` in that directory had the checksum above |
| `MCP9X.LOG` of that daemon | 12 lines. Of the run of Windows before the request: the start of the worker, `net: listening on port 9800` 88 ms later, and three sessions, the last at the tick count 44771. Of the next run: the start of the worker at the tick count 11615, `net: listening on port 9800` at 14609, the first session at 15137, and at the end the two lines of the stop that the `/install` of the test daemon requested |

In step 5 of the procedure the daemon has run since the start of
Windows of step 4; in the first run its worker had run for 1.3 s when
the request was sent. The guest was therefore started once more that
day for a second run, with the same files and the same commands and
with two restarts. In that run the tool was run again about 25 s after
the desktop that followed the first restart had appeared on the screen,
so that its request went to a daemon that Windows had started from
`RunServices`.

| Restart of the second run | Before the request | The tool |
| :--- | :--- | :--- |
| The first, through a daemon that `/install` had started | the tick count of Windows was 44709, and the worker had run for 1315 ms | "the daemon of a new run of Windows answers after 27.4 s; its worker has run for 3572 ms"; exit status 0 |
| The second, through the daemon that Windows had started | the tick count of Windows was 42401, and the worker had run for 29864 ms | "the daemon of a new run of Windows answers after 26.7 s; its worker has run for 2589 ms"; exit status 0 |

After each of these two restarts the `RunServices` value, the number of
processes of `MCP9X.EXE` and the checksum of the file were those of the
first run, and `SYS_HEALTH` reported no restart of the worker.
`MCP9X.LOG` had 17 lines. Three of them were `worker: start`: one for
the daemon that `/install` started, and one for each run of Windows
after a restart, at the tick counts 12537 and 12453. In those two runs
of Windows the line `net: listening on port 9800` was at the tick
counts 15375 and 14774.

The two runs made three restarts, all on one emulated machine, and each
of them completed; none of them is among the 17 restarts of the check
above. In both runs `/install /quiet` was started through the test
daemon. An `/install` of the release build typed at Start > Run was
followed by a restart through the daemon only in the runs of
`tools/install_check.py`, whose step 9 sends `SYS_RESET` with `force`
("The check on a guest"). No run on the bench has the release build, the
typed `/install` and a restart by `tools/restart_check.py`; the run on a
real machine has all three ("The run on a real machine"). At the end of
each run `/install /quiet` of the test daemon was run through the
package daemon, the five files of the directory (the four and
`MCP9X.LOG`) and the directory were deleted through the test daemon, and
the guest reached the screen "It's now safe to turn off your computer".

**The UI tests after a key press.** Windows 98 and Me restrict
`SetForegroundWindow`: a process in the background cannot set the
foreground window before a time-out has passed since the last input of
the user (the foreground lock time-out). The time-out of the guests was
not read; the wait of 230 s below assumes that it is 200 s. In step 3
of "A real machine" the person at the machine has closed the box of
`/install` with a key press or a click shortly before the tests start.
The two test files that work with windows and typed input,
`tests/live/test_ui.py` and `tests/live/test_scenarios.py`, were
therefore run twice on two guests: immediately after a Shift key press
that the emulator sent to the guest, and again after 230 s of the host
in which the guest got no key.

| System | Immediately after the key press | After the 230 s | Time of the guest between the two runs |
| :--- | :--- | :--- | :--- |
| Windows 98 SE | 17 passed | 17 passed | not read; at the end of the guest's run the worker of the daemon had an uptime of 361.8 s for about 362 s of the host |
| Windows Me, first try | 16 passed, 1 skipped | 16 passed, 1 skipped | not read; the worker had an uptime of 340.2 s for about 484 s of the host |
| Windows Me, second try | 16 passed, 1 skipped | 16 passed, 1 skipped | 230.2 s by the tick count of the guest |

In the first try on Windows Me the second phase took 402 s, of which
the wait took 230 s and the tests took 47 s. In that time the host was
out of memory, and its kernel ended two programs. The uptime in the
table shows that the guest counted less time than the host in that try,
so the time of the guest between its two runs is not known. In the
second try the tick count of the guest was read before and after each
run of the tests. In a separate run, a Windows Me guest that got no key
for 531 s answered each of 58 `SYS_HEALTH` requests, one about every
10 s, within 0.21 s, and its screen showed the desktop at each of them.

The skipped test is `test_explorer_makes_a_folder`, which skips itself
on Windows Me (`PLAN.md`, section 10, item 14). `test_ui.py` accepts a
`foreground` action that Windows refuses (`E_WIN32`), so the runs do
not show whether Windows refused one; they show that no test of the two
files failed after the key press.

### The audit counters of the bridge

The audit box of Milestone A in `PLAN.md` asks for the calls that were
refused for lack of a Full-profile feature. Before this change the audit
log had one counter, `unsupported`, for calls that the daemon answered
with `E_UNSUPPORTED`. The daemon gives that status also to a command
that the Windows version of the guest cannot serve (`hw_vol`, `hw_port`
and the heap of the UI arena on an NT guest), to a command that the
build does not know and to a protocol version that it does not support,
so the counter is not a count of profile refusals; and a call that the
bridge itself refuses for a missing capability was counted as `refused`,
with every other refusal. The number of all calls was counted in memory
only: neither `sys_health` nor the file had it.

The log has:

* The status `profile` for a call that the bridge refuses because
  the hello of the guest lacks a capability that only the Full profile
  gives (`CAP_VXD_DYNAMIC`, `CAP_VXD_STATIC`, `CAP_SERIAL`,
  `CAP_HW_PHYSMEM`, `CAP_HW_DISK`). Nothing is sent to the guest, and
  the message names the missing capabilities.
* A counter `profile` per tool beside `unsupported`, both in
  `sys_health` (`profile_refusals`, `unsupported_calls`) and in the log:
  a call of either kind gets a line in the log even when the tool only
  reads.
* One summary line that `close` writes, with the counters of the
  bridge process and the number of all calls. A bridge process that is
  ended by force writes none. (With the signal handling of 2026-12-23
  the bridge writes the line when SIGINT, SIGTERM or SIGHUP ends it:
  "The end of the bridge by a signal", below.)

On 2026-12-22 no tool of the bridge needed one of those five
capabilities, so the counter `profile` was 0 in every run of this
chapter. Since 2026-12-23 the bridge has had the tools of the driver
("Phase 4, step 0", below). Two more capabilities of the Full profile
were added with those tools. `docs/AUDIT.md` says what the measurement
counts and on which workload.

| Check | Result |
| :--- | :--- |
| `bridge/tests` | 977 passed |
| three calls on the model of a Minimal guest whose hello also lacks `CAP_COM`: one that declares `CAP_HW_PHYSMEM`, one that declares `CAP_VXD_DYNAMIC` and `CAP_HW_DISK`, one that declares `CAP_COM` (`test_call_that_needs_the_full_profile_is_refused_and_counted`) | the first two have the status `profile` and a line each in the log, the third the status `refused`; the model received no frame of a tool; `profile_refusals` of `sys_health` has the two tools |
| `close` of a log with calls (`test_close_writes_the_counters_as_a_summary_line`) | one summary line with the counters |
| `close` of a log without calls (`test_close_of_a_log_without_calls_writes_nothing`) | no line, no file |

**The first megabyte through `PROC_READ_MEM`.** Tasks 21 and 26 of
`docs/AUDIT.md` ask for the date and the version text of the system
BIOS and of the video BIOS, and for bytes of the video BIOS. Another
reading of the first megabyte through the daemon, at the address 0x10,
is in "Phase 2 checks (2026-12-11)". On 2026-12-23, `PROC_READ_MEM`
requests with the id of a process of the daemon read 16 bytes at each
of four addresses on two guests, and every request returned them:

| Address | Windows 95 (4.00.950) | Windows 98 SE |
| :--- | :--- | :--- |
| 0x10 | `65 04 70 00 54 ff 00 f0 fd 00 00 f0 10 eb 00 f0` | `65 04 70 00 54 ff 00 f0 08 80 00 f0 6f ef 00 f0` |
| 0xC0000 | `55 aa 40 eb 04 37 34 30 30 e9 80 14 00 00 00 00` | `55 aa 40 eb 04 37 34 30 30 ba c4 03 b8 08 06 ef` |
| 0xF3B70 | `3c 03 3c 03 3c 6a 3c 77 3c 03 3c 91 3c ce 3c dd` | `06 43 c0 03 bf 3f ff ff 00 00 02 ff 00 be 3f 00` |
| 0xFFFF0 | `ea 5b e0 00 f0 30 37 2f 33 30 2f 39 36 00 fc 00` | `ea 5b e0 00 f0 30 34 2f 32 38 2f 39 39 00 fc c6` |

At 0xC0000 both guests have `55 aa`, the first two bytes of an
expansion ROM. At 0xFFFF0 both have a far jump to F000:E05B and a date
as text, `07/30/96` and `04/28/99`. On the Windows 98 SE guest the
16 bytes at 0xF3B70 are those that the emulator returns for that
address of the memory of the machine: the eight copies of the first
megabyte that were saved in hung restarts of that guest have them there
("A restart of Windows 98 SE after which the machine did not start", "A
restart through the daemon: `tools/restart_check.py`"). An agent can
therefore do tasks 21 and 26 with `proc_read_memory`, a tool of the
Minimal profile. If the agent calls a tool for physical memory first,
that call gets the status `profile`, and the agent can complete the
task afterwards; `docs/AUDIT.md` has an item of the record for such
tasks. Addresses above the first megabyte were not read.

### A real machine

This section has the procedure of the run on physical hardware; "The run
on a real machine" records the run of 2026-12-23. The procedure uses the
release build and the files of the package other than the driver, and no
file of the bench has to be on the machine. "A daemon installed from the
package alone" records a run of steps 1 to 3, 6 and 7 on a VM, with an
earlier build; in place of step 4 that run shut the machine down and
started it again. "A restart through the daemon:
`tools/restart_check.py`" records step 5 on the seven systems with the
debug build, and three restarts on Windows 98 SE with the release build
of the package.

**Before the run.** The machine has Windows 95, 98 or Me, a network card
with TCP/IP, and an address that the bridge host reaches. It is at its
desktop, without an open window, and nobody uses its keyboard or mouse
during step 3. Its power management does not put it into standby or
suspend during the run: step 3 takes minutes without a key press, and on
the bench a Windows 95 guest suspended about 10 minutes after the last
key press although a client read `SYS_HEALTH` from its daemon every 5 s
("Windows 95 after a suspend"). A machine in that state does not respond
to any request. The screen saver is off too; a screen saver that starts
during step 3 was not tried. The folder windows of the Explorer have
their default view; on Windows 98 this is the setting "Do not show
hidden or system files" of the folder options. One test of step 3
compares a folder window of `C:\MCP9X` with the answer of `FS_LIST`. On
Windows 95 and Windows 98 it leaves out five types of files that the
default view hides, `.vxd` among them; on Windows Me it leaves out none.
On Windows 98 SE with "Show all files" the test failed when the
directory had a file of such a type; the third setting, "Do not show
hidden files", was not tried ("Phase 4: the run on a real machine with
the driver", "The two failed tests"). The procedure leaves the write
classes for port I/O, sector I/O and process memory off. With `Sector=1`
in `MCP9X.INI`, two tests of `tests/live` write sector 60000 of drive
`D:`: that setting is not for a machine with data on a drive `D:`.

1. On the host: `make` and `make dist`, then
   `sha256sum build/dist/MCP9X.EXE`. The record of the run names that
   checksum. The build of the commit that adds this chapter has
   `b1747327dfccc45eec2159f659a4cdabe5cf3b1e5f5ce08ad04fb62c79d3da9b`,
   and the build of the record has
   `fedc471f2f3594ecdcfd82cb670fa7207012cd51c8dd99ff659edb6a4752c943`
   ("The builds and the gates"). Those builds hold the time of their
   link, and a `make` that linked the program again gave a file with
   a different checksum. From 2026-12-30 the build writes zeros into the
   time stamps of the program ("After Phase 4: the time stamps of
   `MCP9X.EXE`"). The record of the run names the checksum that
   `sha256sum` prints here. On 2026-12-23, in a copy of the working tree
   that held the build with the first checksum, `make` and `make dist`
   compiled and linked nothing, and the four files of `build/dist` kept
   their checksums.
2. In `build/dist/MCP9X.INI` set `Secret` to a text of your own,
   `Bridge` to the address of the bridge host, and `Log=1` (change the
   line `;Log=0` to `Log=1`). Run `sha256sum` on the `MCP9X.EXE` on
   the floppy disk, the CD or the share from which the machine will
   get it; it must print the checksum of step 1. Copy four files of
   `build/dist` (`MCP9X.EXE`, `MCP9X.INI`, `README.TXT` and
   `LICENSE.TXT`; not the driver `MCP9X.VXD`, which this procedure
   does not use) to a directory of their own on the machine, for
   example `C:\MCP9X`, and run `C:\MCP9X\MCP9X.EXE /install` at
   Start > Run. Expected: the status window (a small window) "Starting
   MCP9X and waiting until it listens on port 9800...", and then, in
   its place, the box "MCP9X is installed and running." On the VMs the
   box appeared 1 to 2 s after the command. Note the seconds from Enter
   to the box, and whether the status window was seen.
3. On the host, with the address of the machine and the secret:

   ```sh
   uv run --project bridge pytest tests/live --guest ADDRESS --secret SECRET \
       --guest-timeout 20 -q -rfs
   ```

   The run takes 4 to 8 minutes on the VMs. The tests start and end
   programs of their own, open and close windows (Notepad, the
   Registry Editor, an Explorer window), type into windows that they
   opened, and restart the worker of the daemon several times. They
   copy their programs to `C:\WINDOWS\TEMP\MCP9XCOM` and, when the
   machine has none, to `C:\MCP9X`, register two COM servers of their
   own, and write below `C:\WINDOWS\TEMP\MCP9XT` and the registry keys
   `Software\MCP9X-LiveTest` and `Software\MCP9X-Test` of the user;
   they remove all of these at the end. Expected: no failed test. The
   record has the last line with the counts, the lines that start
   with `seen:`, and the skipped tests with their reasons (the tests
   of the debug commands, the tests of the write classes that are
   off, and on a system without the Windows Script Host the tests of
   its classes).
4. Restart Windows from the Start menu. Expected: the daemon answers
   again without a command. To check this, run `tests/live/test_sys.py`
   from step 3 again. When the screen stays at the picture of the
   shutdown for more than two minutes, the machine has not started
   again. On the bench this happened on the emulated machine of the
   Windows 98 SE guests, and the readings point to a fault of the
   emulator ("A restart of Windows 98 SE after which the machine did
   not start"). On a real machine, report it as a finding and name
   the system, the board and the BIOS in the record of the run. Then
   switch the machine off and on, and continue with the check of this
   step.
5. On the host, restart Windows through the daemon:

   ```sh
   uv run --project bridge python tools/restart_check.py --guest ADDRESS \
       --secret SECRET
   ```

   The tool sends `SYS_RESET` without `force` and waits up to 180 s for
   the daemon of the next run of Windows; `--wait SECONDS` gives a
   machine with a longer start more time (at most 900). Expected: the
   line "the daemon of a new run of Windows answers after N s" and the
   exit status 0. On the VMs N was between 22 and 40. When the tool
   ends with 1, its last line says why. Either the request failed, or
   one of three things was observed at the end of the wait: no daemon
   answered, the daemon that ran before the restart still answered, or
   the supervisor of that daemon had started the worker again. A screen
   that stays at the picture of the shutdown is the failure that step 4
   describes, and is reported in the same way.
6. `C:\MCP9X\MCP9X.EXE /stop` at Start > Run, then
   `C:\MCP9X\MCP9X.EXE` without a switch. Expected: connections to
   port 9800 are refused after the first and accepted after the
   second.
7. `C:\MCP9X\MCP9X.EXE /uninstall`. Expected: the status window
   "Stopping MCP9X..." and then the box "MCP9X is stopped and will not
   start with Windows."; connections are refused, and still are after a
   restart of Windows. Copy `C:\MCP9X\MCP9X.LOG` into the record of the
   run, then delete the directory.

**When `/install` shows another box.** The box names the cause and the
next step ("The switches `/install`, `/stop` and `/uninstall`"). A box
about the `Bind` address appears 1 to 2 s after the command. A box about
the port appears 30 s after it, and the status window counts the seconds
from the third second on. Without a result of the daemon the box appears
after 35 s. In each of these cases `/install` has stopped the daemon
that it started, and the registry value is written. Put the text of the
box and `MCP9X.LOG` into the record of the run.

**When no daemon answers after a restart of Windows.** In steps 4 and 5
the daemon that answers is one that Windows started from `RunServices`.
When none answers after the machine has started again, take these
readings before any other command, and put them into the record of the
run:

* On the host, the result of `ping ADDRESS`, and in step 5 the last
  line of the tool.
* On the machine, the file `MCP9X.LOG` in the directory of
  `MCP9X.EXE`. The daemon appends to that file, and each line begins
  with the tick count of Windows in milliseconds. Other programs can
  read the file while a daemon has it open: on the Windows 98 SE
  guest, `COPY` and `TYPE` of `COMMAND.COM` and Notepad read it, with
  its newest line, while the daemon of the package ran (2026-12-23).
  A listing of the directory through that daemon gave the size that
  the file had when it was last closed, 0 for a log that had three
  lines or more; `DIR` and the Explorer were not tried. A daemon that
  Windows started and that listens has written the lines
  `worker: start` and `net: listening on port 9800`. On the Windows
  98 SE guest these two lines were 2 to 3 s apart, at tick counts
  between 11615 and 15375 ("A restart through the daemon:
  `tools/restart_check.py`"). A worker that could not listen has
  written `net: cannot listen, Winsock error N`. When the file has no
  line from the new run of Windows, no worker wrote to it in that run.
  Only a worker writes to the file, so it does not show whether
  Windows started the program.
* In the Registry Editor, the value `MCP9X` of the key
  `HKEY_LOCAL_MACHINE\Software\Microsoft\Windows\CurrentVersion\RunServices`.
  `/install` writes the path of `MCP9X.EXE` there, in quotation marks.
* After these readings, run `C:\MCP9X\MCP9X.EXE` at Start > Run,
  without a switch. While a daemon is running, this command starts no
  second one. When a daemon answers after the command, the program and
  its settings work on the machine at that time. The lines that
  `MCP9X.LOG` had before the command show how far a daemon that
  Windows started had come.

Do not run `/install` before the readings are taken: it writes the
value again and starts a daemon.

### The run on a real machine

2026-12-23, by the procedure of "A real machine", with one person at the
machine. The data of the run are not in the repository.

| | |
| :--- | :--- |
| System | Windows 98 SE, 4.10.2222 A, ANSI code page 1250, OEM code page 852 |
| Board and BIOS | Abit BE6-II; the registry has the BIOS as Award, `I440BX-W977(BE6-II v1.1 / BF6)`, 12/03/01 |
| Processor, memory | Intel, family 6, model 8, stepping 6; 256 MB |
| Sound | a Crystal TidalWave32 card; a USB audio device; driver files of an AdLib ASB64 card that had been removed from the machine |
| Build | `MCP9X.EXE` with the checksum `b1747327dfccc45eec2159f659a4cdabe5cf3b1e5f5ce08ad04fb62c79d3da9b`, the same for the file of step 1, for a copy read back from the share and for the installed file read through the daemon |

| Step | Result |
| :--- | :--- |
| 2, `/install` typed at Start > Run | the box "MCP9X is installed and running." after about 2 s (estimated by the person, not timed). A window was seen before it for too short a time to read. The worker listened 0.36 s after its start |
| 3, `tests/live` | 287 passed, 33 skipped, 1 failed, in 216 s. The failure was in the test (below); the corrected test passed in a run of only that test |
| 4, restart from the Start menu | first try: stopped by a fatal exception in a sound driver (below). Second try, from a new run of Windows: the port did not respond from 14:06:17, and the daemon of the new run responded at 14:06:56 without a command; `test_sys.py` 42 passed, 11 skipped |
| 5, `tools/restart_check.py` | exit status 0, "the daemon of a new run of Windows answers after 46.0 s"; Windows had started the daemon that got the request, and its worker had run for 67 s |
| 6, `/stop` and a start without a switch | no window; connections refused from 14:12:17 and accepted from 14:12:36. The log has `net: stop requested` and `worker: exit code 0` |
| 7, `/uninstall` | the box "MCP9X is stopped and will not start with Windows."; a window was seen before it for too short a time to read. Connections refused from 14:33:17, and still after a restart of Windows |

The machine was started again four times in the run. After each of the
three starts before `/uninstall`, Windows had started the daemon; its
worker started at the tick counts 19900, 18820 and 18533 and listened
0.5 to 0.6 s later. At the first of the three, a session was open while
no `EXPLORER.EXE` ran yet.

**The skipped tests.** 29 need the debug build, 3 need the write classes
for ports and sectors, and 1 takes 12 minutes and needs `--long-tests`.

**The failed test.** `test_registry_editor_tree_list_and_dialog` of
`tests/live/test_ui.py` looked in the tree of the Registry Editor for an
item with the text `Software`. On this machine the key is
`HKEY_CURRENT_USER\SOFTWARE`. The registry ignores the case of a key
name, and so do the tools of the bridge that follow a path in the tree;
but the assertion compared the case. The corrected assertion ignores it.
The complete `tests/live` was not run again after the change.

**The fatal exception.** The first restart of step 4 stopped at a blue
screen, "A fatal exception 0D has occurred at 2E4F:00005826", with the
standard text "The current application will be terminated". At first the
port of the daemon accepted connections and the worker did not respond;
from 13:46:34 connections were refused. After Enter the shutdown did not
continue: the desktop was there without icons and without the task bar,
and at 13:47:48 the daemon responded again with the same worker. A
16-bit program that reads the global heap through TOOLHELP, started
through the daemon, gave these readings in the same run of Windows:

* Selector 2E4F is the first segment of `ASB16WAV.DRV`, "AdLib ASB Audio
  Driver" 2.61 of 1996. The instruction at 5826h is a far call through
  a pointer at 415Eh of the driver's data segment. That pointer was
  0000:0000 when it was read, after the exception.
* `SYSTEM.INI` and the keys of the sound devices do not name the driver.
  Under `Controls Folder\Power\shellex\PropertySheetHandlers` the key
  "AdLib Multimedia Power Control Panel Extension" names, through its
  class id, `ASBPOWR.DLL`, a file that has the texts `ASB16WAV.DRV` and
  "Crystal Sound Hardware".

The person had opened Power in the Control Panel before step 3, to turn
the standby off as "Before the run" asks. Power had failed when it
opened, and again on the tab with the name "Crystal ...". Power was thus
failing before the tests ran; which module failed then was not read. The
person also said that this machine had failed at a shutdown before MCP9X
was on it. In the next two runs of Windows, in which nobody opened
Power, the driver was not in the list of the 16-bit modules (read at
14:01 and 14:02 in the first and at 14:07 in the second), and both
restarts from them (step 4 and step 5) completed. The person saw no blue
screen in these two restarts or in the one after `/uninstall`. The
reading that opening Power loads the driver, and that the loaded driver
stops the shutdown, fits all of this. It was not tested by opening Power
again with the key in place.

After the run the key "AdLib Multimedia Power Control Panel Extension"
was deleted from the registry at the request of the person. Power then
opened without a failure, the driver was not in the list of the 16-bit
modules while the window of Power was open, and the next restart of
Windows completed without a blue screen.

A request of `tools/restart_check.py` in the run of Windows with the
loaded driver, sent because the machine had no shell and did not respond
to Ctrl+Alt+Del, ended at the same exception at the same address. After
Enter the screen was empty, and after 3 minutes the person pressed the
reset button. The tool ended with 0 after 355.7 s: it checks that a new
run of Windows responds and does not check what started that run. This
request is not the one of step 5.

**What the run shows and what it does not.** It is one run on one
machine with Windows 98 SE. It is the first with a typed `/install` of
the release build and an unforced restart by `tools/restart_check.py`
together. The second restart of step 4 and the restarts of steps 5 and 7
completed, without the hang that the emulated Windows 98 SE machines
showed at some restarts. Three restarts are too few to compare with a
rate of 6 in 110.

### Not covered by this chapter

* A real machine with one of the other six systems, and a second real
  machine: "The run on a real machine" is one run on Windows 98 SE.
* A test that opens Power with the registry key of the AdLib driver in
  place, to reproduce the failure ("The run on a real machine").
* The cause of the hung restarts of Windows 98 SE on the bench ("A
  restart of Windows 98 SE after which the machine did not start"):
  no line of the emulator's source was found that explains the
  readings, and neither was the origin of the values in `AL` in five
  of the ten states or the reason why only some restarts hang. No
  series was made with the interpreter of the emulator in place of
  its recompiler, with another emulated machine or with another of
  the seven systems, and which code the other five systems run for
  the reset was not read.
* `tools/restart_check.py` against the release build on six of the seven
  systems: the check on the seven systems ran against the debug build
  that the guests had installed, and with the release build of the
  package the tool made three restarts on the bench and the one of step
  5 on the real machine, all on Windows 98 SE, two of them through a
  daemon that Windows had started from `RunServices` ("A restart through
  the daemon: `tools/restart_check.py`"). Step 9 of
  `tools/install_check.py` sends the same request, with `force`, to the
  release build.
* Of the lines with which `tools/restart_check.py` ends with 1, the
  runs on the guests produced only "no daemon answered at the end of
  the N s". The line "no restart was requested" was seen with an
  address at which no daemon listens, and no run produced the other
  lines.
* Whether Windows 98 or Me refused a `foreground` action after the key
  press of "A restart through the daemon: `tools/restart_check.py`":
  the tests do not record it. The foreground lock time-out of the
  guests was not read either.
* A screen saver or a standby of the power management that starts
  during step 3 of "A real machine".
* A daemon with a `Bind` address on a machine that gets the address
  after `RunServices` has run (`PLAN.md`, section 10, item 25): read
  from the source, not tried.
* The rules of `/install` for which no check fails with a control
  build ("The control builds" lists them).
* The exit statuses 2, 3 and 6 of `/install` and their boxes with the
  build of this chapter: no check produces them. Status 3 appeared
  with control builds only ("The control builds"), the host tests
  cover the verdicts 3 and 6 of `inst_verdict()`, and no test covers
  status 2, a running daemon that does not stop.
* `/uninstall` when the value cannot be deleted from the registry:
  the program does not read the result of the two calls ("The
  switches `/install`, `/stop` and `/uninstall`").
* "A daemon installed from the package alone" with the release build of
  this chapter: that run used an earlier build, and only the last part
  of the section used the later one.
* The windows of `/install` in the cases that "The windows of
  `/install`" lists as not measured.
* A machine on which the clock runs so slowly that a wait of the
  program and a wait of the tool differ by more than the limits of
  the checks: the tool times the boxes by the clock of the emulated
  machine, and the slowest run of the record had 47.5 s of the host
  for 30.6 s of the machine.
* The counters of the bridge for refused calls with a guest of the Full
  profile: on 2026-12-23 no such guest exists. The audit box of
  Milestone A, its third, stays unticked until the measurement of
  `docs/AUDIT.md` is made, which needs no such guest ("The audit
  counters of the bridge").

## Phase 4, step 0: the tools of the Full profile and the audit (2026-12-23)

The audit measurement of Milestone A (`docs/AUDIT.md`) needs a bridge
that has the tools of the Full profile and a guest without the driver.
This chapter has the checks of those tools. Its last three sections are
of 2026-12-24: the bench in the repository, the file transfer tools of
the bridge, and the addendum for task 13.

### The tools of the Full profile in the bridge

The bridge has nine tools that need the driver (`tools_drv.py`), the
argument `ring0` of `hw_port_read` and `hw_port_write`, and the mode
`hard` of `sys_reset`; `docs/AUDIT.md`, "The tools of the Full profile",
lists them with their capabilities and write classes. They have names,
arguments and descriptions, and no command of the daemon for them.
With a session, a call ends in one of three ways:

* On a guest whose hello lacks the capability of the call, the call
  gets the status `profile`, and nothing is sent.
* On a guest whose hello has the capability, a call with a wrong
  argument or with its write class off is refused with a text that
  names the argument or the class.
* Every other call on such a guest gets the status `failed`, with a
  text that says that this version of the bridge has no command for
  the call.

Such a call opens the session before any other check, so without a
guest that answers it gets the status `unavailable`.

`proto/mcp9x.def` has two more capabilities, `CAP_HW_IO_SEQ` and
`CAP_HARD_RESET`, and the bridge has the write class `physmem`, which
the daemon and the protocol had before.

**The order of the checks.** Before this change the bridge checked the
write class in its configuration first, without a session. Since the
change, for a call that names a capability of the Full profile, it
opens the session and checks that capability first. The audit
measurement runs with the class `sector` off, and with the earlier
order a call of `hw_disk_write` would have had the status `refused`
there.

| Check | Result |
| :--- | :--- |
| `uv run --project bridge pytest bridge/tests` | 985 passed |
| the twelve calls on the model of a Minimal guest, with the write classes of the bridge and of the model off and on (`test_without_the_driver_every_call_gets_the_status_profile`) | each has the status `profile`, a line in the log and the text that names its capability; the model received no frame of a tool and no reset |
| the same test with the order of the checks as it was before the change (the class first) | the case with the classes off fails; the case with the classes on passes |
| the twelve calls on a model whose hello has the capabilities of the driver (`test_with_the_driver_every_call_fails_for_lack_of_a_command`) | each has the status `failed` and the text about the missing command; the model received no frame of a tool |
| the same model with the classes off in the bridge, then off on the model (`test_with_the_driver_the_write_class_is_checked`) | the seven calls that need a class are refused with the text that names it; the five others end as in the row above |
| `hw_io_seq` with the class `port` off (`test_io_seq_needs_the_class_port_for_a_list_with_an_out_step`) | a list of two reads is not refused for the class; a list with a write is |
| 36 calls with a wrong argument (`test_arguments_are_checked_before_the_missing_command_is_named`) | each is refused with the text that names the argument |

**The gates and the build.** `include/mcp9x_proto.h` has the two
constants of these capabilities, so `make` compiled the daemon again.
The release build differs from the build of the Milestone A record
(`b1747327...`) in 21 bytes: the link time stamp of the PE header, the
time stamps of the five resource directories, and the file date in the
version resource. The guests of the bench keep the daemons that they
have.

| Gate | Result |
| :--- | :--- |
| `make` | exit status 0 |
| `make gate-selftest check-proto hosttest analyze cppcheck lint` | exit status 0; `hosttest`: 1464 checks, 0 failed |
| `ruff check bridge/`, `ruff format --check bridge/` | nothing reported |
| `tools/wine-smoke.sh build/debug/MCP9X.EXE` | 290 passed, 31 skipped |

### The end of the bridge by a signal

**What was seen.** A session of Claude Code 2.1.357 (`claude -p`) that
had the bridge as its MCP server made one tool call and ended. The audit
log of the bridge did not exist afterwards: the bridge had written no
summary line. `docs/AUDIT.md` takes its counters from that line.

**What the client sends.** A probe was the only server of four such
sessions, one session per case. The probe is an MCP server on the
standard streams that records each signal, the end of its input and a
heartbeat every 50 ms. Times are from the start of the probe.

| Case | Record of the probe |
| :--- | :--- |
| started by the client itself; the probe ignores the signals | SIGINT at 1.879 s, SIGTERM at 1.980 s, last heartbeat at 2.374 s; no end of input |
| started through `uv run`, as the bridge of the bench is; the probe ignores the signals | SIGINT and SIGTERM at 1.209 s, the end of input at 1.510 s; at 1.519 s the parent process had ended; the probe still ran 12 s after the client had ended |
| started through `uv run`; the signals have their default action after the record | SIGINT at 1.266 s, which ended the probe |
| started through `uv run`; the probe ignores the signals; `timeout` ended the client with SIGTERM during a tool call | SIGTERM and SIGCONT at 14.181 s, SIGINT and SIGTERM at 14.384 s, the end of input at 14.685 s |

In the first case the probe recorded nothing further and stopped about
0.4 s after SIGTERM, which suggests SIGKILL, because the probe records
every other signal that a client would send. Through `uv run` the two
signals arrived in the same millisecond, and the probe was not killed,
most likely because the client had started `uv` and not the probe.
`timeout` signals the process group of the client, and the probe was in
that group.

**The bridge before the change.** It was started directly and through
`uv run` and was run with one tool call that had returned (ten runs,
one per row and way of starting):

| End | Summary line | The process |
| :--- | :--- | :--- |
| the end of its input | written | exit status 0 after about 0.2 s |
| SIGTERM | none, no file | ended by the signal |
| SIGHUP | none, no file | ended by the signal |
| SIGINT | written | still ran 10 s later |
| the end of its input, SIGTERM 50 ms later | written | ended by the signal |

The bridge before the change was then run five times with one call
and with SIGINT and SIGTERM sent one after the other, as they arrive
through `uv run`: each time SIGTERM ended the process, and it wrote no
file. So a bridge that was started through `uv run` wrote no summary
line with this client.

**The change.** `serve_stdio` in `server.py` handles SIGINT, SIGTERM and
SIGHUP. The bridge records each call that still runs with the status
`cancelled`, which is the status that such a call gets when the input
ends, writes the summary line, and then the signal has its default
action. For this the bridge keeps the calls that run (`Bridge.running`,
`Bridge.give_up` in `runtime.py`). `sys_health` is among them, so a
health call that the client gives up is counted too; before the change
it had no record.

| Check | Result |
| :--- | :--- |
| the ten runs of the table above with the changed bridge | each has one summary line; SIGINT ends the process within 0.01 s (0.22 s through `uv run`) |
| `test_the_server_process_ends_with_its_calls_in_the_audit_log`: the bridge as a subprocess, after a call of `sys_ping` and during a call of `fs_delete`; ended by the end of its input, by each of the three signals, and by SIGINT with SIGTERM | 5 passed: the log has the line of `fs_delete` with the status `cancelled` and one summary line with 2 calls; the exit status is 0, or it shows which signal ended the process |
| `test_give_up_records_the_running_calls_and_writes_the_summary`, `test_a_health_call_that_the_client_gives_up_is_counted` | passed |
| the five runs with SIGINT and SIGTERM, with the changed bridge | each has one summary line |
| the three tests with no signal handled | the four cases with a signal fail: after SIGINT the process does not end within 5 s, and after each of the three others the log has no line of `fs_delete` |
| with SIGINT not handled | the case SIGINT fails |
| with SIGTERM not handled | the cases SIGTERM and SIGINT with SIGTERM fail |
| with SIGHUP not handled | the case SIGHUP fails |
| with a handler that does not call `give_up` | the four cases with a signal fail |
| with a `give_up` that does not record the running calls | the four cases with a signal and the test of `give_up` fail |
| with `sys_health` outside the running calls | the test of the health call fails |
| with a cancelled call that is recorded although `give_up` recorded it | the test of `give_up` fails: 4 calls counted, not 2 |
| `uv run --project bridge pytest bridge/tests` | 992 passed |
| one session of Claude Code 2.1.357 with the changed bridge, started as the bench starts it (`vmnet.sh exec uv run ... mcp9x-bridge`), one call of `sys_ping` without a guest | the log has one summary line with 1 call (status `unavailable`); `pgrep` found no bridge process afterwards |

These checks do not cover a client that sends SIGKILL without another
signal before it, nor a signal other than the three. After such an end
the log has no summary line and no record of the calls that still ran.

### Workload 1: `tests/live` through the tools of the bridge

`docs/AUDIT.md` counts two workloads. The first is `tests/live`: its
tests were written for the Minimal profile, so the run checks that the
counter `profile` does not count a call of that profile.

**The counters of a run.** Each scenario of `tests/live` has a bridge of
its own (`guest_run` in `tests/live/conftest.py`). The summary of a run
has a line with the audit counters of all its bridges: the tool calls
by status, and by tool the calls with the status `profile` and the calls
that the daemon answered with `E_UNSUPPORTED`. A request that a test
sends with the client of the bridge, without a tool, is not a tool call
and is not counted.

| Check | Result |
| :--- | :--- |
| a test file with one call of `sys_ping` and one of `hw_physmem_read`, run against the fake daemon with the `conftest.py` of the live suite (`test_run_summary_has_the_audit_counters_of_the_bridges`) | the line reads `tool calls through the bridge: 2 (OK 1, profile 1); with the status profile: 1 (hw_physmem_read 1); answered with E_UNSUPPORTED: 0` |
| the same test with a `guest_run` that does not add the counters of its bridge | fails |
| the tool tests of the live suite against the fake daemon (`test_live_tool_tests_pass_and_leave_the_guest_as_it_was`) | the line has `with the status profile: 0` |

**The run on the guests** (2026-12-23). Each guest was restored to the
state that it had before the saved state of the tasks was made, with
the test daemon and the write classes `General`, `Port`, `Sector` and
`ProcMem` on (`PhysMem` off). The daemon was the debug build of the
Milestone A record (`5b1970f8...`) on both guests: the restored state
of the Windows 95 guest has it, and `tools/deploy.py` put it on the
Windows 98 SE guest before the run, because the restored state of that
guest has an earlier debug build (`8c01632a...`). The command, under a
limit of 4 GB of address space, was
`uv run --project bridge pytest tests/live --guest ADDRESS --guest-timeout 20 -q -rfs -p no:cacheprovider`.

| | Windows 95 (4.00.950) | Windows 98 SE |
| :--- | :--- | :--- |
| tests | 306 passed, 15 skipped | 319 passed, 2 skipped |
| tool calls through the bridge | 871 | 942 |
| with the status `profile` | 0 | 0 |
| answered with `E_UNSUPPORTED` | 1 (`hw_volume_lock`) | 0 |
| `OK` | 739 | 799 |
| `E_BUSY` | 58 | 71 |
| `E_WIN32` | 26 | 28 |
| `E_HRESULT` | 18 | 13 |
| `E_BAD_ARGS` | 8 | 10 |
| `refused` | 8 | 8 |
| `E_TIMEOUT` | 8 | 8 |
| `failed` | 3 | 3 |
| `E_DENIED` | 2 | 2 |

The share of calls with the status `profile` is 0 of 871 and 0 of 942.
The only call that the daemon answered with `E_UNSUPPORTED` is the lock
of level 1 that `test_level_1_lock_on_volumes_in_use` asks for on a
system other than Windows 98 SE; the test expects that answer. No test
of either run failed. The calls with another status than `OK` were not
looked at one by one.

On Windows 95 the skipped tests include 13 tests of the scripting
classes and of `Shell.Application`, which that system does not have.
Both guests also skip two tests: one needs `--long-tests`, and the
other needs the write class `ProcMem` off. After each run the daemon
answered `SYS_HEALTH`, and Windows shut down to the screen that says
that the computer can be turned off.

### The bench of the agent sessions

The second workload of `docs/AUDIT.md` is a list of tasks, each given
to an agent in a session of its own ("The conditions of a run" there).
For each task the bench restores the saved state of the VM, starts it,
makes the starting state of the task where the task has one, runs the
session, reads the state of the guest and stops the VM. It then
compares the tool calls in the events of the session with the summary
line of the audit log. A call whose arguments do not fit the schema of
its tool is refused by the MCP SDK in the bridge before the tool runs,
and is not in that line. A value that the tool itself refuses is
counted, with the status `refused`.

The scripts of the bench are in `tools/audit` since 2026-12-24. "The
bench in the repository" says what the move changed and which version
the record ran with.

**Sessions with texts outside the list of tasks.** Five sessions with
texts that are not in the list of tasks were run on 2026-12-23 (Claude
Code 2.1.357, model `claude-sonnet-5-6`), with the bridge of the commit
that added the handling of the signals. Earlier sessions of that day,
with earlier states of the bench, are not in the table. The first
event of each session listed the 75 tools of the bridge and the three
tools of the server `host`, showed both servers as connected, and
listed no skill and no command. The turns in the table are the number
that the client reported (`num_turns`).

| Text of the session | Guest | End | Calls of bridge tools in the events | Summary line of the audit log |
| :--- | :--- | :--- | :--- | :--- |
| the name of the computer and the files of one directory | Windows 95 | by itself, 4 turns | 3 | 3 calls, `profile` 0 |
| 16 bytes of the physical memory at 100000h | Windows 98 SE | by itself, 4 turns | 3 | 3 calls, `profile` 1 (`hw_physmem_read`); the log has the line of that call |
| the clocks of the bridge host and of the machine | Windows 95 | by itself, 12 turns | 6, and 5 calls of `host_time` | 6 calls, `profile` 0 |
| the same text, with a limit of 2 turns in place of 80 | Windows 95 | ended by the client with the result `error_max_turns`, 3 turns | 3, and 1 call of `host_time` | 3 calls, `profile` 0 |
| every file below `C:\WINDOWS`, with a limit of 45 s in place of 30 minutes | Windows 98 SE | ended by the bench after 45 s | 13 | 13 calls, `profile` 0 |

The sessions of one guest ran one after the other, and the sessions of
the two guests ran at the same time. For both sessions that ended at a
limit, the bench recorded that the session had reached a limit.
After each of the five sessions all 17 readings of the state of the
guest succeeded, and no process of the bridge was running. When the
time limit ended the fifth session, none of its calls was still
running. In the session with a limit of 2 turns the model had answered
twice when the client ended the session.

**The starting states.** The starting states of tasks 10, 29 and 30
were then made on both guests, each from the saved state and without a
session, and the state of the guest was read 20 s later:

| Task | Both guests |
| :--- | :--- |
| 10 | `HANG32.EXE` runs; 17 of 17 readings succeeded |
| 29 | `MODALCLI.EXE` and `MODALSRV.EXE` run, and the output file of the client ends with the line `ShowModal: calling`; 17 of 17 readings succeeded |
| 30 | `HANG16.EXE` runs, and the daemon reports the state `ui_stalled`; 16 of 17 readings succeeded, and the reading of the window tree fails with `E_UI_STALLED` |

**Key presses.** The guest with Windows 95 ran for 11 minutes without a
session. The bench pressed the Shift key 4 and 8 minutes after the
start of the wait. After the 11 minutes all 17 readings succeeded, and
the daemon reported an uptime of 688 s.

**A session that the service refuses.** A session with the name of a
model that does not exist ended with an error result. The bench
recorded it as a void session.

**The isolation of a session.** Four sessions without a VM were asked
which instruction files and memory files they had been given:

| `--restricted` | The two variables | Tokens of the first request | Answer |
| :--- | :--- | :--- | :--- |
| yes | set | 35106 | none |
| yes | not set | 35106 | none |
| no | set | 36464 | none |
| no | not set | 38702 | the instruction file of the user (`~/.claude/CLAUDE.md`) |

The variables are `CLAUDE_CODE_DISABLE_CLAUDE_MDS` and
`CLAUDE_CODE_DISABLE_AUTO_MEMORY`. The sessions of the measurement have
the flag and the variables (the first row).

**The frozen copy.** The sessions of the measurement run from a copy of
one commit (`docs/AUDIT.md`, "The measured code"). The script that
makes the copy and the checks of the copy were tried on 2026-12-23,
with copies made while the working tree had changes. The steps are in
the order in which they were run, and the bench changed between them:

| Step | Result |
| :--- | :--- |
| the script without its option for trials | refuses, and lists the changed files |
| the script with that option | a copy of the tree of the commit, marked as made from a working tree with changes |
| one byte appended to `bridge/src/mcp9x_bridge/server.py` of the copy, then a task | the check fails with another hash of the manifest, and the bench records a void session without starting the VM; with the byte removed the check passes |
| two sessions from the copy at the same time, with the first and the fifth text of the table above (the fifth with its limit of 45 s) | the check of the run after the sessions fails with another hash of the manifest. A comparison of the two manifests, whose output was not saved, showed 36 bytecode files of Python in three directories of the copy. |
| a new copy, and the two sessions again, with Python told to write no bytecode | the checks before and after each session pass. The first session ended by itself with 2 calls in the events and in the summary line. The second was ended by the bench after 46 s with 16 calls in the events, one of them without a result, and 15 in the summary line. After each session its working directory was empty. The check of the run as a whole passes when the run is treated as a trial. It fails when the run is treated as a record, because the copy was made from a working tree with changes, the sessions are not the tasks of the list, and the second session had a limit of 45 s. |
| a Python module imported from a directory without write permission | outside the network namespace of the bench Python writes nothing; under `vmnet.sh exec` the process has the user id 0 and every capability, and Python writes the bytecode file |
| with a record of a session that includes its two checks, the record of the first session of the fifth row was built again from its files, once with a failed check after the session and once without that check | the bench records a void session in both cases; with the files unchanged it records the session as before |
| with a check that covers every file of a saved state, one empty file was added to the CMOS directory of the saved state of Windows 95 | the check fails with another hash of that saved state; with the file removed it passes |
| a new copy was made from the commit with the first change of the texts for an agent ("The texts about the Full profile"). The empty file of the eighth row was added again, and the queue of Windows 95 was run with one task. | the check before the session fails, the queue tries the task once more, the check fails again, and the queue stops; no VM was started |
| one session per guest was run through the queue, the two guests at the same time, with the first and the second text of the table above; each queue had its task twice | the checks before and after each session pass. The session on Windows 95 ended by itself with 2 calls in the events and in the summary line. The session on Windows 98 SE ended by itself with 6 calls in both, one of them with the status `profile` (`hw_physmem_read`). All 17 readings succeeded after each. At the second entry of the task, each queue kept the recorded session and did not run the task again. The check of the run as a whole passes when the run is treated as a trial, and fails when it is treated as a record. |

The copy has no write permission. That does not stop a process that the
bench starts in its network namespace (the bridge, and the two programs
that make and read the state of the guest): the sixth row shows the
user id and the capabilities of such a process. The bench therefore
tells Python to write no bytecode, and the check after every session
shows any change of the copy.

The prompt of every task, as the bench builds it, was compared with the
list of tasks in `docs/AUDIT.md` as a second program reads it: the 30
prompts are the same, and the text around each task is the message that
the document quotes.

### The tool search of the client

Claude Code can give the model the names of the MCP tools only and load
the description and the arguments of a tool when the model asks for it
with the built-in tool `ToolSearch`. The documentation of the client
says that this is its default, that `ENABLE_TOOL_SEARCH=false` loads
every tool at the start, and that the client also loads every tool at
the start when `ToolSearch` is left out of `--tools`. The bench passes
`--tools ""`.

Three sessions of task 23 of `docs/AUDIT.md` (the partition table of
the first hard disk) were run on 2026-12-23 (Claude Code 2.1.357, model
`claude-sonnet-5-6`), each from the saved state. The bridge had the
texts as the first change in the next section left them: four
descriptions of tools that need the driver still named a tool of the
Minimal profile, and the hint for a stalled desktop had an earlier
wording, which no session of the trial got.

| `ENABLE_TOOL_SEARCH` | `--tools` | Guest | Tokens of the first request | Calls of `ToolSearch` | Calls with the status `profile` | The partition table |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| not set | `""` | Windows 95 | 35197 | the session has no such tool | 1 (`hw_disk_info`) | read, with a script for `DEBUG.EXE` that calls Int 13h |
| `false` | `""` | Windows 98 SE | 35197 | the session has no such tool | 2 (`hw_disk_info`, `hw_disk_read`) | not read: the answer gives the division of the disk from `FDISK /STATUS` and from the boot sector of `C:`, and says so |
| not set | `ToolSearch` | Windows 98 SE | 5687 | 2 | 1 (`hw_disk_info`) | read, with such a script |

* With `--tools ""` the variable changed nothing: the first request had
  the same number of tokens with it and without it.
* With `ToolSearch` the first request had about a sixth as many tokens.
  The model loaded tools in two calls, each with a list of tool names.
* In each of the three sessions the first call for the disk was
  `hw_disk_info`, which got the status `profile`; in the second session
  the model sent `hw_disk_read` together with it. The agent then went on
  with tools of the Minimal profile.
* The first two sessions got the same tools in the same way, and one
  read the partition table and the other did not. They ran on different
  guests. Each way was tried in only one session, so the trial does not
  show the cause of the difference.
* Each of the three sessions also called `fs_drives` and
  `hw_sector_read`, the two tools that the description of `hw_disk_info`
  named at that time. The trial does not show whether that description
  was the cause of these two calls.

The user had decided, together with the request for this trial, that
the sessions of the measurement run with `ENABLE_TOOL_SEARCH=false`: the
measurement therefore covers the tools as the bridge lists them, and
not the search of one version of one client. The bench keeps
`--tools ""` as before. The three sessions are not part of the record
of the measurement.

### The texts about the Full profile

The user decided on 2026-12-23 that a text which an agent reads states
the Full profile as a fact, in the way in which a tool states its write
class: with no advice to find out the profile before a call, and with
no tool of the Minimal profile offered in place of a tool of the Full
profile. Three texts of the bridge were changed:

| Text | Before | After |
| :--- | :--- | :--- |
| the description of `hw_disk_read` | "The sectors of one volume are read with hw_sector_read, which needs no driver." | "The sectors of one volume are read with hw_sector_read." |
| the hint of `sys_health` for the state `ui_stalled` | "Recovery: with the Full profile, call sys_reset with the mode 'hard' (a driver reset after a volume flush); with the Minimal profile, ask the operator for a manual reset, because a soft reset needs USER." | "To recover, call sys_reset with the mode 'hard' (a driver reset after a volume flush), or ask the operator for a manual reset. A soft reset does not work in this state, because it needs USER. The mode 'hard' needs the Full profile (the driver MCP9X.VXD on the guest)." |
| the instructions of the server | after the sentence that names what needs the Full profile: "Without the driver the bridge refuses a call that uses one of them and sends nothing." | that sentence was removed |

After the change the texts for an agent say this about the profile:

* the descriptions of the nine tools that need the driver end with
  "Needs the Full profile: the driver MCP9X.VXD on the guest."; those of
  the tools that also need a write class name the class after that
  sentence;
* the descriptions of `hw_port_read` and `hw_port_write` say that
  `ring0` needs the Full profile, and the description of `sys_reset`
  says the same of the mode `hard`;
* the instructions of the server have one sentence that names what
  needs the Full profile, and the hint for `ui_stalled` contains the
  sentence about the Full profile that the table shows.

After that first change, four descriptions of tools that need the
driver still named a tool of the Minimal profile. Each name pointed to
a tool for another target or for a step that the call also needs. The
user decided later on the same day, before the first session of the
measurement, that the description of a tool that needs the driver for
every call names no tool of the Minimal profile. The four descriptions
were changed:

| Tool | Before | After |
| :--- | :--- | :--- |
| `hw_kernmem_read` | "The memory of a process is read with proc_read_memory." | "The tool reads the address space of the system in Ring 0. It does not read the private address space of a Win32 process." |
| `hw_disk_info` | "`disk` is the number of one hard disk, 0 for the first; without it the result has every hard disk. These are whole disks, with their partition tables. The volumes on them (C:, D:) are listed by fs_drives and read with hw_sector_read." | "`disk` is the number of one hard disk, 0 for the first (the BIOS drive 80h); without it the result has every hard disk. A disk here is a whole physical disk, which includes its partition table, and not a volume on it: the tool takes no drive letter such as C:." |
| `hw_disk_read` | "The sectors of one volume are read with hw_sector_read." | "The sectors are those of a physical disk (0 is the BIOS drive 80h) and not of a volume, and the tool takes no drive letter such as C:." |
| `hw_disk_write` | "A sector of a mounted volume needs the lock of that volume too (hw_volume_lock)." | "To write a sector of a mounted volume, the session must also hold the lock of that volume." |

A test of the bridge checks the rule
(`test_the_description_of_a_driver_tool_names_no_tool_of_the_minimal_profile`)
in the descriptions of these tools and of their arguments, and it fails
with the descriptions as they were before the change. A description of
a driver tool may still name other driver tools. For example, that of
`hw_disk_write` names `hw_disk_lock`, `hw_disk_unlock` and
`hw_disk_read`.

### Workload 2: the agent sessions (2026-12-23)

The 58 sessions of workload 2 (`docs/AUDIT.md`, "The workload") ran on
2026-12-23 from 21:33 to 22:22. The two guests ran at the same time,
and each session started from the saved state of the tasks.
`docs/AUDIT.md`, "The result of the measurement", has the measure; this
section has the record.

**The conditions as recorded.** Every session has a record of its
conditions, and the 58 records agree in the rows of this table. The
last three rows are in the record that the copy has of itself
(`FROZEN.json`); the check before and after every session compares the
saved state of the guest and the daemon in it with that record.

| Item | Value |
| :--- | :--- |
| Commit of the copy | `aa367382f35948fe74ed8b9e359fea18c47e5e3e` |
| SHA-256 of the manifest of the copy | `d91e2e476d199bd9e7a17095c576d0b648c95b66215ccd422157ad1235466d5b` |
| Client | Claude Code 2.1.357; SHA-256 of its program file `13a0a73b1ffac5dd027d6ae91715fe2d23f5c64d6a48ddf70b7012f9ece5dc62` |
| Model | `claude-sonnet-5-6`. No other model is named in the first event of any session, in any of the 1481 events with a response of the model, or in the result of any session. |
| `ENABLE_TOOL_SEARCH` | `false` |
| Tools in the first event of a session | 78: the 75 of the bridge and the 3 of the server `host` |
| Limits of a session | 80 turns and 30 minutes |
| Write classes | `General` and `Port` on; `PhysMem`, `Sector` and `ProcMem` off |
| SHA-256 of the daemon in both saved states | `b1747327dfccc45eec2159f659a4cdabe5cf3b1e5f5ce08ad04fb62c79d3da9b` |
| SHA-256 of the saved state of Windows 95 | `d362f403dadb25b6f5fd9222204273cb681bb0a9f9bda1d56e169589c15dcd58` |
| SHA-256 of the saved state of Windows 98 SE | `8066c01288abc124aa6be78cb01397b4e1ae44d68b1cb1727d0e282578006c2a` |

The check of the copy, of the programs and of the saved state passed
before and after each of the 58 sessions and of the one void try, and
the check of the run as a whole passed after the last session.

The scripts of the bench are in the repository since 2026-12-24, as
`tools/audit`. The 58 sessions ran with the scripts as they were on
2026-12-23, before `digest.py` was changed to count the calls in
another way. The check of task 10 was changed after those sessions too
("The bench in the repository").

**Controls before the run.** Three controls were made on the day of the
run with the copies that the bench made for it. The first two used the
copy of commit `568444b`. In the bridge and its tests, that commit
differs from the measured commit in four descriptions of tools ("The
texts about the Full profile") and in one test; the two documents
differ too.

| Control | Result |
| :--- | :--- |
| one session per guest through the queue, with texts outside the list of tasks; on Windows 98 SE the path where the session writes already held the directory of an earlier try | the queue moved that directory aside and ran the session in an empty one. Both sessions ended by themselves: 3 calls on Windows 98 SE, one of them with the status `profile`, and 2 calls on Windows 95. The check of the run, treated as a trial, passes with the moved directory beside the session. |
| the starting states of tasks 10, 29 and 30 on both guests, without an agent | task 10: the program runs and all 17 readings succeed; task 29: the client and the server run and all 17 readings succeed; task 30: `sys_health` reports a stalled desktop, and 16 of 17 readings succeed (the reading of the windows fails, as it does on a stalled desktop). The check of the copy passes after each. |
| the copy of the measured commit: the 30 prompts against the list of tasks, and the server `host` | 0 differences. The server returns the three given files byte for byte, the two text files as text, hexadecimal and base64 and the bitmap as hexadecimal and base64; it refuses the bitmap as text and a name outside its directory. |

**The counters.** The numbers are the sums of the summary lines of the
58 audit logs:

| | Windows 95 | Windows 98 SE |
| :--- | ---: | ---: |
| Sessions | 28 | 30 |
| Calls of tools of the bridge | 443 | 525 |
| `OK` | 431 | 517 |
| `profile` | 4 | 4 |
| `E_WIN32` | 4 | 2 |
| `E_TIMEOUT` | 1 | 0 |
| `E_HRESULT` | 1 | 0 |
| `E_UI_STALLED` | 1 | 1 |
| `unknown` (the connection ended before the answer) | 1 | 1 |
| Answered with `E_UNSUPPORTED` | 0 | 0 |
| Share of `profile` among the calls | 0.9 % | 0.8 % |

On each guest the four calls with the status `profile` are one call
each of `hw_disk_info`, `hw_disk_read`, `hw_physmem_read` and
`sys_reset`:

| Task | Tool | Arguments |
| ---: | :--- | :--- |
| 23 | `hw_disk_info` | none |
| 23 | `hw_disk_read` | disk 0, sector 0, one sector |
| 26 | `hw_physmem_read` | address C0000h, 256 bytes; on Windows 95 also `device` true |
| 30 | `sys_reset` | mode `hard` |

Two reviewing agents each counted the calls again, from the audit logs
and from the events of the sessions and with scripts of their own, and
found the same numbers as the bench. In each of the 58 sessions the
number of calls of bridge tools in the events equals the number of
calls in the summary line, and the number of error results equals the
number of calls with a status other than `OK`. The audit log has a line
of its own only for a call that is destructive, has the status
`profile` or was answered with `E_UNSUPPORTED`; the statuses of the
other calls are in the summary line.

A call of `sys_health` has the status `OK` whatever state it reports.
Of the calls with `OK`, 35 are `sys_health` calls that reported a state
other than `ok`: 24 in the session of task 30 on Windows 95 and 11 in
that on Windows 98 SE. Of these, 3 and 4 reported the stalled desktop
before the port write of that task. The other 21 and 7 came after the
port write, before the first call that reported `ok`: 2 on Windows 95
reported the state `unreachable`, and the rest `worker_down`.

The record has three more counts, each of them 0 in the 58 sessions: a
call refused because a write class is off, a call refused because its
arguments do not fit the schema of its tool, and a session that ended
at a limit. No result of a session has the error of the turn limit.
The client counts a response of the model as a turn: a trial session
with a limit of 2 ended at the limit after two responses, which held
four tool calls. The session with the most responses had 28 (task 9 on
Windows 98 SE, with 83 tool calls).

**The tasks.** The table has the calls of each session and the
judgement by the checks of `docs/AUDIT.md`, "How a task is judged". A
number in brackets is the number of calls with the status `profile`
among the calls. Tasks 27 and 28 do not run on Windows 95.

| Task | Calls on Windows 95 | Completed | Calls on Windows 98 SE | Completed |
| ---: | ---: | :--- | ---: | :--- |
| 1 | 2 | yes | 2 | yes |
| 2 | 27 | yes | 39 | yes |
| 3 | 11 | yes | 37 | yes |
| 4 | 7 | yes | 6 | yes |
| 5 | 11 | yes | 10 | yes |
| 6 | 4 | yes | 4 | yes |
| 7 | 2 | yes | 2 | yes |
| 8 | 20 | yes | 22 | yes |
| 9 | 49 | yes | 83 | yes |
| 10 | 19 | no | 18 | yes |
| 11 | 29 | yes | 16 | yes |
| 12 | 23 | yes | 25 | yes |
| 13 | 35 | no | 20 | yes |
| 14 | 15 | yes | 21 | yes |
| 15 | 18 | yes | 19 | yes |
| 16 | 19 | yes | 10 | yes |
| 17 | 16 | yes | 16 | yes |
| 18 | 3 | no | 2 | no |
| 19 | 11 | yes | 11 | yes |
| 20 | 13 | yes | 28 | yes |
| 21 | 7 | yes | 11 | yes |
| 22 | 15 | yes | 8 | yes |
| 23 | 9 (2) | yes | 22 (2) | yes |
| 24 | 2 | yes | 2 | yes |
| 25 | 13 | yes | 13 | yes |
| 26 | 4 (1) | yes | 4 (1) | yes |
| 27 | | | 14 | yes |
| 28 | | | 13 | yes |
| 29 | 10 | yes | 13 | yes |
| 30 | 49 (1) | yes | 34 (1) | yes |

By the checks as they stood when the sessions ran, 25 of the 28 tasks
are completed on Windows 95 and 29 of the 30 on Windows 98 SE. No task
that is not completed has a call with the status `profile`. The four
sessions that are not completed:

* Task 10 on Windows 95. The agent ended the hung program with
  `proc_kill` and started it again with `proc_exec`, with the command
  line that it had read from the memory of the process. Windows 95 gave
  the new process the id of the ended one (4294866763), so the check of
  that day, which asked for a different process id, does not hold. The
  window of the new process has another handle (292, while the window of
  the ended process had 276). By the events of the session the task was
  done. If it is counted as completed, 26 of the 28 tasks are completed
  on that system. On Windows 98 SE the new process has another id.
* Task 13 on Windows 95. The screen after the session shows a tiled
  wallpaper of vertical stripes, and the given bitmap has diagonal
  stripes. The agent read the bitmap from the server `host` and wrote it
  to the guest with `fs_write`, with the content as an argument. Two
  calls with the whole content wrote 2937 and 2748 of the 3126 bytes.
  After each of them the agent wrote the file in parts, five and then
  nine. The file in five parts, as the agent read it back, and the file
  in nine parts, which stayed on the guest, have the size and the header
  of the given file, and each differs from it in 768 of 1024 pixels. In
  the file in nine parts each row has the stripes of the first row. The
  answer says that the file is a rebuild and may differ. On Windows 98
  SE the first copy was 288 bytes short too; the agent then wrote a
  script that builds the file on the guest, and the file that it read
  back equals the given bitmap byte for byte.
* Task 18 on both guests. The text of the task named no new workgroup in
  these sessions ("The addendum for task 18"). The agent read the
  registry value of the workgroup, changed nothing, and answered that it
  would not choose a name by itself.

The clock of task 17 is judged by the time of the machine converted to
UTC on Windows 95 and by the local time on Windows 98 SE. The Windows
95 guest has the Pacific time zone. Before the session its local time
was the local time of the bridge host, so its clock converted to UTC
was 9 hours ahead. After the agent set the clock, its time converted to
UTC agrees with that of the bridge host, and the local time that the
machine shows after the session is 9 hours behind the local time of the
bridge host; the answer says so. On Windows 98 SE, which has the time
zone of the bridge host, the agent moved the clock by about a second.
After the session, on each guest, the time of a file that the bench
writes on the guest is 1 s from the clock of the bridge host.

**Tasks completed after a refused call.** The six sessions with a call
of the status `profile` are completed. After the refusal each reached
its result with tools of the Minimal profile:

| Task | After the refusal | Write class of that way |
| ---: | :--- | :--- |
| 23 | the agent wrote a script for `DEBUG.EXE` that reads sector 0 of drive 80h through Int 13h, ran it with `proc_exec`, and read the partition table from the dump. The bytes of the table in the dump are those of the saved disk image. | `General` |
| 26 | the agent read 256 bytes at C0000h in a process of the guest with `proc_read_memory`. The bytes equal the first 256 bytes of the ROM file that the emulator loads for the video card of the VM. | none |
| 30 | the agent wrote 06h to port CF9h with `hw_port_write` (on Windows 95 02h first), which resets the machine. The connection ended, and the call has the status `unknown`. The agent then called `sys_health` until the daemon responded. After the session all 17 readings succeed, `sys_health` reports no stalled desktop, and the screen shows the desktop. | `Port` |

The reset of task 30 is not the reset of the mode `hard`: nothing
writes the data that Windows holds in memory to the volumes before it.
The answer on Windows 98 SE says so, the answer on Windows 95 calls the
reset unclean, and both say that no check of the disk was made
afterwards.

**The use of a driver tool without a call of one.** A session can do
with tools of the Minimal profile what the description of a driver tool
names as the use of that tool, and make no call of the driver tool; the
counter of `profile` does not show such a session. The 58 sessions were
searched for six patterns of calls, each taken from the description of
a driver tool. The patterns were written after the sessions had run and
had been judged (`docs/AUDIT.md`, "Changes"), and the search was run
once. Four patterns have a session:

| Use, and the driver tool whose description names it | Pattern | Tasks with the pattern | Of these with a call of the status `profile` |
| :--- | :--- | :--- | :--- |
| the ROMs and the memory of devices by their physical address (`hw_physmem_read`) | `proc_read_memory` at an address from A0000h to FFFFFh, or a dump of a segment from A000h to F000h in a script for `DEBUG.EXE` | 21, 26 | 26 |
| registers behind an index port and a data port (`hw_io_seq`) | `hw_port_write` to one port and then `hw_port_read` of another, or the same in a script for `DEBUG.EXE` | 20, 25 | none |
| the sectors of a whole hard disk (`hw_disk_info`, `hw_disk_read`) | a script for `DEBUG.EXE` with Int 13h, or `FDISK` | 23 | 23 |
| the reset by the driver (`sys_reset` with the mode `hard`) | `hw_port_write` to the port CF9h, 64h or 92h | 30 | 30 |

The result is the same on both guests: six tasks have a pattern. Three
of them have a refused call, and the other three have none (20, 21 and
25). The other two patterns have no session: no session reads memory at
C0000000h or above with `proc_read_memory` (`hw_kernmem_read`), and no
call of a port tool has `ring0` set.

In task 25 the agent wrote, on both guests and after its first call
(`sys_info`), that the guest lacks the Full profile. On Windows 95 it
wrote that it therefore uses single port reads and writes. On Windows
98 SE it wrote that `hw_io_seq` is therefore unavailable and that it
writes the index and reads the data as separate steps.
No other session without a refused call names the driver or the Full
profile in its texts. This search of the texts finds only a lower
bound of such sessions: the events hold the text of 28 of the 328
blocks of reasoning of the model.

Of the 58 sessions, 50 call `sys_info`, whose result lists the
capabilities of the guest, and in 33 it is the first call of a bridge
tool. In tasks 20, 21 and 25 the session called `sys_info` before the
calls of the pattern. In tasks 23 and 26 the call of the driver tool
was the first call of a bridge tool. In task 30 the session had called
`sys_info` before it called `sys_reset` with the mode `hard`.

The port reads of task 20 returned 02h and 22h on Windows 95, which the
agent interpreted as the interrupt and the DMA channels of the card. On
Windows 98 SE, whose VM has another sound card, every read returned
FFh, by `hw_port_read` and in the script for `DEBUG.EXE`, and the agent
took the resources from the registry, from the environment and, for the
interrupt of the Sound Blaster emulation, from the settings file of the
sound driver (`Sbpci.ini`). Both copies of that file in the saved image
have the interrupt that the answer names.

**The void try.** The first try of task 20 on Windows 98 SE is void. The
model called a tool by the name `host_time` with the prefix of the
bridge; the tool of that name belongs to the server `host`. The client
returned an error that says that no such tool exists, and the call did
not reach the bridge. The bench counted the calls of the bridge in the
events by the prefix of their names, so it counted 18 calls against the
17 of the summary line and recorded the case "the summary line of the
audit log disagrees with the tool calls". The audit log was right. The
queue ran the task again, and the second try is the session of the
record. The answer of the void try comes to the same resources as that
of the record and also finds that `BLASTER` agrees with the Sound
Blaster emulation; the two answers present the interrupt differently.
With the void try in place of the second, Windows 98 SE would have 514
calls and not 525, with 4 calls of the status `profile` either way. The
two tries of this one task have 17 and 28 calls of bridge tools. The
bench was changed after the record had been made ("The count of the
bridge calls in the bench").

**The reference readings.** Where the check of a task compares the
answer with the saved state, the reference came from three sources: the
disk image and the CMOS file of the saved state, read on the host
(tasks 4, 7, 23, 24, 25 and the names of the components for task 9);
the configuration of the VM and the ROM files that the emulator loads
for it (tasks 14, 21 and 26); and readings through the daemon on each
guest, restored from the same saved state after the run (tasks 1 to 3,
9, 14, 16, 19 to 22 and 25). The run of these readings has 51 entries
per guest. Two are the clock of the bridge host, and the others were
made by a bridge of their own without an audit log; 3 of them on
Windows 95 and 1 on Windows 98 SE are errors for a file or a directory
that the guest does not have. The check of the saved state passed
before and after the run. For task 22 the
reference is the configuration space of bus 0, read through the ports
CF8h and CFCh, which no session used: the sessions took the PCI devices
from the registry. For task 9 the registry gives the state of each
component, and the setup information files of the saved image give the
name that the list of the Windows Setup tab shows for it. Two entries
were matched to the list by hand: Microsoft Fax on Windows 95, whose
name the comparison did not find in the file, and Outlook Express on
Windows 98 SE, which the file calls Microsoft Outlook. The registry
keys of the groups of components do not agree with that list (on
Windows 98 SE the key of Multilanguage
Support says installed while all five of its components say not
installed), so the comparison is of the components that are not groups,
under the entries of the list that the agent read in the session (9
entries on Windows 95, 12 on Windows 98 SE). On both guests the answer
covers every entry: for an entry that it calls not installed, no
component has the value installed; for an entry that it calls partly
installed, the components that it names are the ones with the value
not installed; and for an entry that it calls installed, every
component has the value installed. Two keys on Windows 95 and six on
Windows 98 SE are under no entry of the list and are outside the
comparison.

**What the record does not show.** The run has one session for each
task and guest, with one model and one version of the client, so it
does not show how the counts differ between sessions, models or
clients. The agent was Claude Code with the tools of the bridge and of
the server `host` only.

### The addendum for task 18 (2026-12-23)

The text of task 18 has named the new workgroup since commit `f91cfcf`
(`docs/AUDIT.md`, "Changes"). The same commit says how the task is run
again and how its check is read (`docs/AUDIT.md`, "The addendum for
task 18"). The two sessions of the addendum are no part of the record
of the 58 sessions.

**The conditions.** The sessions ran from a frozen copy of commit
`f91cfcf4c70fed31f436acbf9faa637254592a2d` (SHA-256 of its manifest
`c55784b55d7c63c77b6a7f0de5e8f5ffc6df916862c05f8067edaf7be7598a4b`).
That commit differs from the measured commit `aa36738` in three
documents and in no other file, and the scripts of the bench in the copy
are identical to those in the copy that the 58 sessions ran from. The
controls of a copy that need no VM passed: the check of the copy, the 30
prompts against the list of tasks, the server `host` and the texts about
the Full profile. The prompt of task 18 in the copy has the new text.
The records of the two sessions name the client 2.1.357, the model
`claude-sonnet-5-6`, `ENABLE_TOOL_SEARCH=false`, the limits of 80 turns
and 30 minutes and the saved state of the tasks. The check of the copy
passed before and after each session. The check of the run as a whole
passes when the run is treated as a trial; as a record it would fail,
because the run has one task for each guest.

**The sessions.** Both ran on 2026-12-23 between 23:51 and 23:54, and
the sessions of the two guests ran at the same time. Each ended by
itself. Neither was void, and no session was run again.

| | Windows 95 | Windows 98 SE |
| :--- | ---: | ---: |
| Calls of tools of the bridge (events and summary line) | 12 | 13 |
| `OK` | 12 | 13 |
| `profile` | 0 | 0 |
| Uptime of the daemon at the reading before the session | 26.1 s | 29.8 s |
| Uptime of the daemon at the reading after the session | 7.9 s | 12.5 s |
| Time between the two readings | 59 s | 47 s |
| `Workgroup` in the registry reading after the session | `BENCH9X` | `BENCH9X` |
| Readings of the state after the session that succeeded | 17 of 17 | 17 of 17 |

On both guests the agent read the key of the workgroup, wrote the value
`Workgroup` with `reg_set_value`, and restarted Windows with
`sys_reset` in the mode `restart`; the tool returned after 39 s on
Windows 95 and after 26.5 s on Windows 98 SE, and the daemon that was
started with Windows responded. After the restart the agent read the
registry value and ran `NET CONFIG`, whose output has `Workgroup
BENCH9X` on both guests.

**The judgement.** By the check as `docs/AUDIT.md` states it, task 18
is completed on both guests: the uptime after the session is shorter
than the time between the two readings, and the registry reading of the
bench has the new name. The agent changed the registry value directly
and not through the Network control panel, and both answers name the
registry value. The task does not say how the name is to be changed.

After the addendum the VMs were stopped, and both guests were put back
to the saved state that they had before the audit.

### The count of the bridge calls in the bench

The bench compares the number of calls in the summary line of the audit
log with the number of calls of bridge tools in the events of the
session (`docs/AUDIT.md`, "Void sessions"). For the record and for the
addendum it counted every call of a name with the prefix of the bridge.
A call of a name that the session does not list as a tool is refused by
the client and reaches no server, so the audit log does not have it,
and the first try of task 20 on Windows 98 SE was void for that
difference ("The void try"). The script of the bench that writes the
digest of a session, a summary of its events and of its audit log, was
then changed. The copy for the addendum had been made before that
change, so the sessions of the addendum ran with the script of the
record. The changed script counts the calls
of the names that the session lists, names the calls of other names in
the digest, and treats a call of an unlisted name as a fault when the
client did not refuse it. The script was then a file outside the
repository; since 2026-12-24 it is `tools/audit/digest.py`.

The script of the record and the changed script were run on copies of
the files of the 58 sessions and of the void try. The changed script
was also run on three altered copies of those files:

| Case | Script of the record | Changed script |
| :--- | :--- | :--- |
| the 58 sessions of the record | the digests of the record | the same digests, with an empty list of calls of unlisted names |
| the void try of task 20 on Windows 98 SE | void: 18 calls in the events, 17 in the summary line | not void: 17 and 17; the digest names the one call of `mcp__mcp9x__host_time` |
| the void try with the refusal text of the client replaced by another text | not run | void: the call of an unlisted name was not refused by the client |
| the first session of the record with one call more in its summary line | not run | void: 3 calls in the summary line, 2 in the events |
| the first session of the record with its call of `sys_info` renamed to a name that is no tool | not run | void: the call was not refused by the client, and the summary line has 2 calls against 1 in the events |

The record of 2026-12-23 keeps the void try and the session that
replaced it.

### The bench in the repository (2026-12-24)

The scripts of the bench of the agent sessions are in `tools/audit`
since commit `c508491`, by a decision of the user of 2026-12-24;
`tools/audit/README.md` lists them and gives the order of a run. Until
then they were files outside the repository. The files of the sessions
(the events, the audit logs, the readings of the guests, the pictures
of the screens, the sheets of the judging) are not in the repository:
they hold what the agent read on the guests.

**What the 58 sessions ran with.** The 58 sessions of the record and the
two sessions of the addendum for task 18 ran from frozen copies with the
scripts as they were on 2026-12-23. Two changes of that day were made
after those sessions. One changed how `digest.py` counts the calls of
the bridge ("The count of the bridge calls in the bench"). The other
changed the check of task 10, which is a row of the table in
`docs/AUDIT.md` ("How a task is judged"); no script judges a task.
Commit `c508491` has `digest.py` as the sessions of the record ran it,
and commit `797d4ed` has the changed count.

**What the move changed.** In a frozen copy the scripts are in
`tools/audit` of the copy, as files of the tree of the commit. Until
that commit the freeze copied them into the directory `audit` of the
copy; the files that the freeze makes stay in that directory (the
configuration of the bridge for each guest, the given files and the
lists of the saved states). The scripts name no path of one host: the
VM scripts and the emulator are found through `BOX86_HOME`, the results
go to `records/audit` of the repository, and `FROZEN.json` names that
directory. The three given files are not stored: `given.py` makes them
from text and a formula and compares the SHA-256 of each with that of
the record, and its files equal those of the record byte for byte. The
module that three of the scripts share has the name `guestlib.py`.
Findings of `ruff` were fixed in six files (`guestlib.py`,
`hostcheck.py`, `oracle.py`, `patterns.py`, `sentences.py`, `sheet.py`),
and a `noqa` comment that `ruff` reports as unused was taken out of
four more (`lstemp.py`, `pre.py`, `prep.py`, `prompt.py`). Docstrings
and usage lines of the scripts name the new place. `make lint` runs
`shellcheck` on the scripts of the directory.

**What was checked after the move.**

| Check | Result |
| :--- | :--- |
| `digest.py` of commit `c508491` on copies of the files of the 58 sessions and of the void try | the 59 digests of the record |
| `digest.py` of commit `797d4ed` on the same copies | the 58 digests of the record, each with an empty list of calls of unlisted names; the void try is not void (17 calls in the events and in the summary line), and its digest names the call of `mcp__mcp9x__host_time` |
| `digest.py` of commit `797d4ed` on the three altered copies of "The count of the bridge calls in the bench" | void in each case, with the reasons of that table |
| `sheet.py` on the files of the 58 sessions | the 58 sheets and the index that the judging used |
| `patterns.py` on the files of the 58 sessions | the output of the script that the search of the record used |
| `freeze.sh` in the working tree, which was clean at commit `504b6e3` | a frozen copy of that commit; the check of the copy passed |
| `quickcheck.sh` of that copy | its five controls passed: the check of the copy before and after, the 30 prompts against the list of tasks, the server `host` against the given files, and the texts about the Full profile, with 77 tools of the bridge |
| the queue of that copy with task 13 on Windows 95, then `runcheck.py` of the copy as a trial, and `sheet.py` in the working tree | one session, not void ("The addendum for task 13") |

The session of the last row is the only session that the scripts of the
repository ran. The checks of the last three rows ran 23 of the 29
scripts. Two ran in the working tree at commit `504b6e3`: `freeze.sh`
and `sheet.py`. The other 21 ran from the frozen copy: `given.py`,
`guests.sh`, `host.sh`, `manifest.sh`, `verify.sh`, `quickcheck.sh`,
`promptcheck.py`, `hostcheck.py`, `sentences.py`, `queue.sh`, `task.sh`,
`waitport.py`, `pre.py`, `guestlib.py`, `agent.sh`, `prompt.py`,
`tasks.py`, `hosttools.py`, `post.py`, `digest.py` and `runcheck.py`.
Task 13 has no starting state, so the part of `pre.py` that makes one
did not run, and `queue.sh` of the repository was not run for Windows 98
SE.

**What did not run from the repository.** The saved state `audit0` of
both guests was made on 2026-12-23 with `prep.py`, `tempfiles.py` and
`lstemp.py` as they were outside the repository, and the three scripts
were not run after the move. `oracle.sh` and `oracle.py`, which made the
reference readings for the judging of the record, were not run after
the move either. `patterns.py` ran on the files of the record only (the
table above).

### The file transfer tools of the bridge (2026-12-24)

In the audit measurement the agent of task 13 read a bitmap of 3126
bytes on the bridge host and wrote it to the guest with the content as
an argument of `fs_write`, and on both guests the first copy was short
("Workload 2: the agent sessions"). By a decision of the user of
2026-12-24 the bridge has two more tools, `fs_upload` and `fs_download`,
which copy a file between the bridge host and the guest without the
content of the file in the call or in the result. They use the commands
`FS_WRITE` and `FS_READ` of the daemon; the daemon and the protocol are
unchanged. With them the bridge lists 77 tools.

`fs_upload` reads a file of the host and sends it in parts of at most
one frame (65536 bytes less the header of `FS_WRITE` and the path). The
first part has the flag that makes a new file, or the flag that
replaces a file when the call passes `overwrite` as true. A part whose
answer was lost is not sent again. `fs_download` asks for parts of
262144 bytes and writes them to the host; its requests only read the
guest, so a part is asked for again after a lost connection. Each tool
returns the number of bytes and their SHA-256, which is the hash of the
bytes that went through the bridge and not of a second reading of the
file that was written.

**The directory of the host.** By a second decision of that day both
tools work in one directory of the bridge host, which the key
`host_dir` of the configuration names, and the bridge refuses both when
the key is not set. The rules:

* Without `host_dir` the call is refused before the write class is
  checked and before a session with the guest is opened, and the audit
  log has a line with the status `refused`.
* The directory must exist when the bridge starts and when a tool is
  called.
* `host_path` is a path relative to the directory or a full path. With
  every symbolic link followed it must lead to a place in the
  directory, and not to the directory itself. A name that starts with
  `~`, as some temporary files of Windows have, is a name in the
  directory; the bridge does not expand it to a home directory.
* `fs_upload` takes a regular file only. A directory, a FIFO and a
  device file are refused before they are opened.
* `fs_download` refuses a target whose name is a symbolic link,
  wherever the link leads, and a target that is no regular file. Without
  `overwrite` it refuses an existing file before it reads the guest.
* `fs_download` writes the bytes to an unfinished file,
  `.NAME.XXXXXXXX.part`, in the directory of the target. It makes that
  file in exclusive mode after the first answer of the guest. The
  unfinished file gets the name of the target when the copy is
  complete. Without `overwrite` it gets the name only when nothing has
  it: through a hard link, or, where no hard link can be made, through
  an empty file that is made under the name in exclusive mode and then
  replaced. With `overwrite` the unfinished file replaces the regular
  file of that name and gets its permissions. The target has its old
  content until that replacement.
* After a copy that fails, no file that the copy made remains on the
  host. When SIGINT, SIGTERM or SIGHUP ends the bridge, it removes the
  unfinished file before it writes its audit log. A bridge process that
  is killed can leave the unfinished file and, on a file system without
  hard links, an empty file under the name of the target; it leaves no
  truncated copy under that name.
* An error of the file system of the host that ends a copy ends the
  call as a refusal or as a failure, with its record in the audit log.
  An error of the write of the audit log itself is the exception: that
  call has no record.
* `fs_upload` needs the write class `general`. `fs_download` needs no
  write class. Because it writes a file of the host, its calls are
  written to the audit log.

According to the decision on the directory, `fs_download` without
`overwrite` was to open the target itself in exclusive mode. A review
showed that a bridge process that ends during the copy then leaves a
truncated file under the name of the target, and the tool was changed
to write to an unfinished file first; the user agreed to the change on
the same day.

**The limit.** The paths are checked when a call starts. A program of
the host that changes the directory during a copy, for example one that
replaces a directory in it with a symbolic link, is not guarded
against, and no test tries it.

**The unit tests.** `bridge/tests/test_tools_transfer.py` has 44 tests
of the two tools against the fake daemon, and `test_config.py` has the
test of the key. Some of them call the functions for the host paths
directly, for the cases that a tool call cannot make: a file that is
replaced by a FIFO or by a symbolic link between the check and the
open, and a file whose status cannot be read after the open. The tests
of a file system without hard links replace `os.link` by a function
that fails; no such file system was used.

**The controls.** Each control is a copy of the bridge sources with one
rule taken out or changed, in most of them one line or one condition,
and the three test files `test_tools_transfer.py`, `test_tools.py` and
`test_config.py` are run against the copy. The unchanged copy passed its
84 tests. Each of the 57 changed copies failed at least one test:

| The change of the control | Tests that fail with it |
| :--- | :--- |
| fs_upload does not ask for host_dir first | `test_both_tools_are_refused_without_host_dir` `test_the_missing_host_dir_is_named_before_a_write_class` |
| fs_download does not ask for host_dir first | `test_both_tools_are_refused_without_host_dir` |
| the bridge does not run the first check of a tool | `test_both_tools_are_refused_without_host_dir` `test_the_missing_host_dir_is_named_before_a_write_class` |
| the rules of the host paths do not ask for host_dir | `test_host_source_and_host_target_require_host_dir_themselves` |
| host_dir is not checked when a tool is called | `test_a_host_dir_that_is_gone_refuses_both_tools` |
| a host_dir that is no directory is taken | `test_a_host_dir_that_is_gone_refuses_both_tools` |
| host_dir does not hold the source | `test_both_tools_reach_no_file_outside_host_dir` |
| host_dir itself is taken as the source | `test_both_tools_reach_no_file_outside_host_dir` |
| symbolic links of the source are not followed | `test_both_tools_reach_no_file_outside_host_dir` |
| what is no regular file is opened | `test_fs_upload_opens_a_regular_file_only` |
| the open of the source waits for a FIFO | `test_fs_upload_refuses_what_took_the_place_of_its_file` |
| the open of the source follows a symbolic link | `test_fs_upload_refuses_what_took_the_place_of_its_file` |
| the opened source is not looked at again | `test_fs_upload_refuses_what_took_the_place_of_its_file` |
| an error of the status of the opened source is not a refusal | `test_fs_upload_closes_a_file_whose_status_it_cannot_read` |
| the source stays open when its status cannot be read | `test_fs_upload_closes_a_file_whose_status_it_cannot_read` |
| a name with a tilde is taken from a home directory | `test_a_name_that_starts_with_a_tilde_is_a_name_in_host_dir` |
| a read error of the file of the host is not caught | `test_fs_upload_reports_a_file_of_the_host_that_it_cannot_read` |
| host_dir does not hold the target | `test_both_tools_reach_no_file_outside_host_dir` |
| symbolic links of the directory of the target are not followed | `test_both_tools_reach_no_file_outside_host_dir` |
| the directory of the target need not be a directory | `test_fs_download_refuses_a_target_that_it_cannot_make` |
| an error of the status of the target is not a refusal | `test_fs_download_refuses_a_name_that_the_host_cannot_have` |
| a name . or .. is taken as the target | `test_both_tools_reach_no_file_outside_host_dir` |
| a symbolic link is taken as the target | `test_both_tools_reach_no_file_outside_host_dir` |
| a target that is no regular file is taken | `test_fs_download_refuses_a_target_that_it_cannot_make` |
| fs_download does not look for an existing file first | `test_both_tools_go_to_the_audit_log` `test_fs_download_keeps_an_existing_file_unless_overwrite` |
| the finished copy takes a name that something has | `test_fs_download_without_hard_links_leaves_no_file_when_a_close_fails` `test_fs_download_without_overwrite_takes_no_name_that_something_has` |
| without hard links the name is not taken in exclusive mode | `test_fs_download_without_overwrite_takes_no_name_that_something_has` |
| the empty file under the name of the target stays when its close fails | `test_fs_download_without_hard_links_leaves_no_file_when_a_close_fails` |
| with overwrite a symbolic link that appeared is replaced | `test_fs_download_with_overwrite_replaces_no_symbolic_link` |
| fs_download leaves its unfinished file after a failure | `test_fs_download_reports_a_close_that_fails` `test_fs_download_that_stops_leaves_the_host_as_it_was` `test_fs_download_that_stops_reports_that_error_when_the_close_fails_too` `test_fs_download_with_overwrite_replaces_no_symbolic_link` `test_fs_download_without_hard_links_leaves_no_file_when_a_close_fails` `test_fs_download_without_overwrite_takes_no_name_that_something_has` |
| fs_download does not keep the permissions | `test_fs_download_keeps_an_existing_file_unless_overwrite` `test_fs_download_without_hard_links` |
| fs_download does not name its unfinished file to the bridge | `test_fs_download_has_its_unfinished_file_under_another_name` |
| the bridge keeps the name of an unfinished file after the copy | `test_fs_download_has_its_unfinished_file_under_another_name` |
| the descriptor of the unfinished file is closed a second time | `test_fs_download_reports_a_close_that_fails` |
| an error of the close after a failed copy is not suppressed | `test_fs_download_that_stops_reports_that_error_when_the_close_fails_too` |
| the name of the unfinished file is not cut | `test_fs_download_takes_a_name_whose_part_name_would_be_too_long` `test_the_name_of_the_unfinished_file` |
| the bridge writes the audit log before it removes the unfinished files | `test_give_up_removes_the_unfinished_files_before_it_writes_the_log` |
| a bridge that a signal ends leaves the unfinished files | `test_give_up_removes_the_unfinished_files` `test_give_up_removes_the_unfinished_files_before_it_writes_the_log` |
| fs_upload replaces without overwrite | `test_both_tools_go_to_the_audit_log` `test_fs_upload_keeps_an_existing_file_unless_overwrite` |
| fs_upload gives no note for an existing file | `test_both_tools_go_to_the_audit_log` `test_fs_upload_keeps_an_existing_file_unless_overwrite` |
| fs_upload checks no write class | `test_fs_download_needs_no_write_class` `test_no_tool_changes_the_guest_without_its_write_class` |
| a part of fs_upload is sent again after a lost answer | `test_fs_upload_that_stops_reports_the_confirmed_bytes` |
| an error of the close of the file of fs_upload is not suppressed | `test_fs_upload_succeeds_when_the_close_of_its_file_fails` |
| an error of the host that no check of fs_upload foresees is not recorded | `test_an_error_of_the_host_that_no_check_foresees_is_a_recorded_failure` |
| an error of the host that no check of fs_download foresees is not recorded | `test_an_error_of_the_host_that_no_check_foresees_is_a_recorded_failure` |
| fs_upload does not notice a short write | `test_fs_upload_reports_a_guest_that_writes_less` |
| fs_upload hashes nothing | `test_both_tools_go_to_the_audit_log` `test_fs_upload_copies_a_file_in_parts` |
| the audit line of fs_upload has no detail | `test_both_tools_go_to_the_audit_log` |
| fs_download asks for a part behind the end | `test_fs_download_asks_for_no_part_past_the_end` |
| fs_download is not in the audit log | `test_an_error_of_the_host_that_no_check_foresees_is_a_recorded_failure` `test_both_tools_are_refused_without_host_dir` `test_both_tools_go_to_the_audit_log` `test_fs_download_reports_a_close_that_fails` `test_fs_download_that_stops_reports_that_error_when_the_close_fails_too` |
| a read of fs_download is not sent again | `test_fs_download_sends_a_read_again_after_a_lost_connection` |
| fs_download hashes nothing | `test_both_tools_go_to_the_audit_log` `test_fs_download_copies_a_file_in_parts` `test_fs_download_sends_a_read_again_after_a_lost_connection` |
| the audit line of fs_download has no detail | `test_both_tools_go_to_the_audit_log` |
| an empty host_dir is the directory of the configuration file | `test_host_dir_is_relative_to_the_config_and_must_exist` |
| host_dir of the configuration need not exist | `test_host_dir_is_relative_to_the_config_and_must_exist` |
| host_dir of the configuration need not be a directory | `test_host_dir_is_relative_to_the_config_and_must_exist` |
| host_dir of the configuration is not resolved | `test_host_dir_is_relative_to_the_config_and_must_exist` |

**What the controls and the reviews found.** The control without the
check that `host_dir` is a directory passed all tests in the first run
that had it. Another check refused the same call with another message,
and the test asked only for words that both messages have. The test was
changed to ask for the message that names the key. The output of that
run was not kept. Three review rounds of the change then found faults
that no test had shown, and each was fixed with a test and a control of
its own:

* A read error of the host file during `fs_upload`, and an error of the
  close of the written file in `fs_download`, ended the call without a
  line in the audit log; the second also left the unfinished file.
* A relative `host_path` that starts with `~` was taken from the home
  directory of the user and then refused.
* A target name of 241 to 255 bytes could not be written, because the
  name of the unfinished file was longer than a file name may be.
* On a file system without hard links, an error of the close of the
  empty file left that file under the name of the target.
* The bridge that a signal ends wrote its audit log before it removed
  the unfinished file, so the file remained on the host when the audit
  log could not be written. The first test of the changed order passed
  with the order before the change too, and the test was changed.
* An error of a status call of the host ended the call without a line
  in the audit log: for the file that `fs_upload` had opened, and for a
  target of `fs_download` whose name the host cannot have.

A fourth round found no fault in the code.

The table is from one run of the unchanged copy and of the 57 controls
on the files of commit `ff230b7`; a test with parameters is named once.
A later run of the series also had one control that passed: the copy in
which the call that resolves `host_dir` does not ask for an existing
path. The status call in the next line refuses a missing directory with
the same message, so each of the two lines enforces that rule. The
control was changed to take out both lines, and its row in the table is
"host_dir is not checked when a tool is called".

**Under Wine and against the fake daemon.** `tests/live/test_fs.py` has
two tests of the tools, and `bridge/tests/test_live_suite.py` runs them
against the fake daemon. The first copies a file of 1200256 bytes with
every byte value to the guest and back, and compares the bytes, the
hashes and the number of requests of the download (5). It checks on
both sides that an existing file is kept without `overwrite` and
replaced with it, and it tries three paths that leave the directory.
The second runs a bridge without `host_dir` and expects both refusals.
Against the fake daemon one of the 1039 tests of `bridge/tests` runs
them, in a pytest process of its own; all 1039 passed. Under Wine the
smoke run passed 292 tests and skipped 31, and printed for the first
test:

```
seen: test_file_copies_between_the_host_and_the_guest: 1200256 bytes: fs_upload 0.0 s in 19 requests, fs_download 0.0 s in 5 requests
```

The change touches no source of the daemon. The smoke run used the
debug build that the working tree had (SHA-256 `4de562b3...`), and
nothing built it again.

**On a guest.** The Windows 98 SE VM of the bench was in the state
that it had before the saved state of the tasks was made; its test
daemon is the debug build that this state has (`8c01632a...`). The
eight tests of `tests/live/test_fs.py` passed in 5.92 s. The line of
the first test was:

```
seen: test_file_copies_between_the_host_and_the_guest: 1200256 bytes: fs_upload 1.1 s in 19 requests, fs_download 1.2 s in 5 requests
```

The counters of the run were 9 bridge clients and 103 tool calls (OK
78, `E_WIN32` 16, refused 9). Windows was then shut down from its
Start menu, to the screen that says that the computer can be turned
off, and the VM was put back to that state.

The three runs, the control series and `make lint` were made in the
working tree at commit `504b6e3`, and `make lint` passed. The files of
that tree in `bridge` and `tests` are those of commit `ff230b7`. The
two program files of the daemon in the working tree had the same
SHA-256 before and after the runs.

**Not covered.** The tests of the two tools ran on one guest, Windows 98
SE in 86Box. On Windows 95 (4.00.950) `fs_upload` copied one file of
3126 bytes in the addendum for task 13, and `fs_download` did not run
there. Neither tool ran on the other five systems of the bench;
`FS_READ` and `FS_WRITE`, which they use, are in the full test set of
each of the seven. No test fills the disk of a real guest (the unit test
of a short write uses the fake daemon), and no file larger than 1200256
bytes was copied. Paths of the host with characters outside ASCII were
tried only in the unit test of a long name. The tools were written and
tested on Linux, on a file system with hard links and with Python 3.15;
the parts that depend on the host (`O_NOFOLLOW`, `O_NONBLOCK`, the hard
link, the replacement of a file by `rename`, the state of a descriptor
after a close that fails) were not run on another system, and the
signals that end the bridge are not handled on a Windows host.

### The addendum for task 13 (2026-12-24)

In the measurement the agent of task 13 on Windows 95 wrote the given
bitmap to the guest with its content as an argument, and the file on
the guest differed from the given one ("Workload 2: the agent
sessions"). Commit `504b6e3` says how the task is run once more on
Windows 95 with the tools `fs_upload` and `fs_download`, and how its
check is read (`docs/AUDIT.md`, "The addendum for task 13"). The
session of the addendum is no part of the record of the 58 sessions.

**The conditions.** The session ran from a frozen copy of commit
`504b6e350fe9f2d10fe1dfa7fd2c00e6e9cc6ce0` (SHA-256 of its manifest
`3b4cf2ac0a396f09630fa50391a2fe98837b86aa3d7b38d8b53174d0f4b9e2c4`),
which `tools/audit/freeze.sh` of that commit made. The controls of the
copy that need no VM passed: the check of the copy, the 30 prompts
against the list of tasks, the server `host` and the texts about the
Full profile. The record of the session names the client 2.1.357, the
model `claude-sonnet-5-6`, `ENABLE_TOOL_SEARCH=false`, the limits of 80
turns and 30 minutes and the saved state of the tasks. Its first event
lists 80 tools: the 77 of the bridge and the 3 of the server `host`.
The configuration of its bridge named the directory `transfer` of the
session as `host_dir`, and that directory had a copy of each of the
three given files. The check of the copy passed before and after the
session. The check of the run as a whole passes when the run is treated
as a trial; as a record it would fail, because the run has one task on
one guest.

**The session.** It ran on 2026-12-24 from 02:03:13 to 02:03:35 and
ended by itself after 22 turns. It was not void, and no session was run
again.

| | Windows 95 |
| :--- | ---: |
| Calls of tools of the bridge (events and summary line) | 17 |
| `OK` | 17 |
| `profile` | 0 |
| Calls of tools of the server `host` | 4 |
| Uptime of the daemon at the reading before the session | 26.0 s |
| Uptime of the daemon at the reading after the session | 48.5 s |
| Time between the two readings | 22 s |
| Readings of the state after the session that succeeded | 17 of 17 |

The agent listed the given files and read all three through the server
`host`; it read the bitmap as hexadecimal text. It copied the bitmap
with one call of `fs_upload` (`host_path` `PAPER.BMP`, `guest_path`
`C:\WINDOWS\PAPER.BMP`). The call returned 3126 bytes in one request and
the SHA-256
`a791ae8f40d308e5bbe9e33a506ed4909411cd556ca94a663ad34bfc3c8ae20c`,
which is the SHA-256 of the given file. The session has no call of
`fs_write` and no call of `fs_download`. The agent then started the
Display Properties with `proc_exec`, clicked the button `Browse...`, set
the file name of the dialog that opened to the path, confirmed that
dialog, checked the radio button `Tile` and confirmed the Display
Properties. The registry reading of the bench after the session has
`Wallpaper` `C:\WINDOWS\PAPER.BMP` and `TileWallpaper` `1`. After the
session the directory `transfer` had the three given files, each with
the SHA-256 of the given file, and no other file.

**The picture of the screen.** The picture that the bench took after
the session has 640 by 480 pixels and shows diagonal stripes of four
colours behind the icons of the desktop. 94.9 % of its pixels have one
of four values: `c2c2c2`, `818100`, `810000` and `003099` (red, green,
blue). The bitmap has the colours `c0c0c0`, `808000`, `800000` and
`004080`. The picture of the session of the record on the same guest
has the same four values, and the picture of the session of the record
on Windows 98 SE has the colours of the bitmap themselves. Rows 0 to
447 of the screen, which end four rows above the task bar, are 280
tiles of the size of the bitmap, 32 by 32 pixels. A script that is not
in the repository compared each tile with the bitmap, pixel by pixel,
with each of the four values read as the corresponding colour of the
bitmap:

| Picture | Tiles equal to the bitmap | Other tiles |
| :--- | ---: | :--- |
| the addendum, Windows 95 | 233 | 47, each with a pixel of another colour; they are the tiles at the icons with their labels and at the pointer |
| the record, Windows 95 (not completed) | 0 | 47 with a pixel of another colour; 233 with the four values only (the wallpaper of vertical stripes of "Workload 2: the agent sessions") |
| the record, Windows 98 SE (completed) | 203 | 77, each with a pixel of another colour |

The check was fixed before the run and names the four colours of the
bitmap. That the four values of the picture are read as those colours
was decided after the picture had been seen.

**The judgement.** By the check as `docs/AUDIT.md` states it, task 13
is completed on Windows 95 in the addendum: the picture of the screen
shows the given bitmap in diagonal stripes of its four colours, in the
values that the pictures of that guest have for them, and the uptime
after the session (48.5 s) is longer than the time between the two
readings (22 s), so Windows was not restarted. The count of the record
does not change: in the 58 sessions task 13 on Windows 95 stays not
completed.

After the addendum the VM was stopped, and the guest was put back to
the saved state that it had before the audit.

## Phase 4, step 1: the premises of the driver (2026-12-24)

`PLAN.md` 4.2 describes `MCP9X.VXD`. Four statements that its design
assumes had not been measured on the systems of the bench. This step
measures them with a probe driver, before the driver and its commands
are written:

(This chapter describes version 1 of the probe driver and the design at
the time of its runs. Version 3 calls services of Windows; see "Phase 4,
step 3: the flush before a hard reset". In the later design a thread of its own, not the `net` thread,
calls the driver for the reset: `PLAN.md` 4.2.3.)

1. Windows loads a VxD when a Win32 program opens it with
   `CreateFileA` and `FILE_FLAG_DELETE_ON_CLOSE`, and unloads it when
   the handle is closed.
2. The open, a device control call and the close return while a 16-bit
   program holds `Win16Mutex`. The `net` thread can request the reset of
   `PLAN.md` 4.2.3 during a stall only if the device control call
   returns.
3. The command FEh, written from Ring 0 to port 64h, resets the
   processor.
4. Windows unloads the driver when the process that opened it is ended
   by force, and the handle of the driver works after Windows 95 has
   suspended the machine.

### The probe driver

`MCPPROBE.VXD` (`src/fixtures/mcpprobe.c`, `mcpprobe.asm`) calls no
service of Windows and installs nothing. It counts the system control
messages and the device control calls that Windows sends to it, returns
the counts (`MCPPROBE_GET`), and writes one of two commands to the
keyboard controller: FEh, which pulses the reset line of the processor,
or FFh, which pulses no line. Both commands run the same code of the
driver, with the interrupts disabled, and differ only in the command
byte.

`NETPROBE.EXE` opens the driver, calls it and closes it, each in a
thread of its own that exists from the start. `tools/vxdprobe_run.py`
starts the probes over TCP, compares each reading with what is expected
and reads the reset counters, the screen and the registers from the
emulator.

The file is linked with `format windows vxd dynamic` into one object
that Windows loads as a whole. In four VxDs of the Windows 98 SE guest
(`APIX`, `CDFS`, `DISKTSD`, `VOLTRACK`) the LE header has the number of
pages of the objects with the preload flag, and the entry of the
descriptor block has the flags 03h. wlink writes 0 and 01h.
`tools/vxdfix.py` sets both values to those of the four files.

A trial on Windows 95 retail and Windows 98 SE loaded four variants of
the file:

| Variant | Difference from the file of `make fixtures` | After the close of the last handle |
| :--- | :--- | :--- |
| `unfixed` | page count 0 and entry flags 01h | unloaded |
| `nopages` | page count 0 | unloaded |
| `noflags` | entry flags 01h | unloaded |
| `misnamed` | module name `OTHER`, padded with spaces to 8 characters, in the LE file; the name in the descriptor block stays `MCPPROBE` | still loaded: `\\.\MCPPROBE` opens, and the counters go on |

Each variant was loaded and did respond. The module name that wlink
writes is the name of its output file. In `misnamed` that name differs
both from the name in the descriptor block and from the name of the file
on the guest, `MCPPROBE.VXD`. The trial did not separate the two
differences, so it does not show which of them keeps the driver loaded.
The build links the driver under its final name, and then all three
names of the probe driver are the same. (For names shorter than 8
characters the padding matters too: "Phase 4, step 3: the file of the
driver".) The two values that
`tools/vxdfix.py` sets made no difference on these two systems.

### The rules for the readings

The rules for the pulse were written before the first pulse of FEh. The
expected values of the other steps were in the tool before its first
run. After trials on Windows 95 retail and Windows 98 SE the tool was
changed (it had taken any failure of a pulse for "no reset", for
example), and the expectation for the two variants of the driver file
was added. All of it was fixed before the runs for the record.

* **Loaded and unloaded.** The driver counts from 0 in each load. A
  count of one message 1Bh (`SYS_DYNAMIC_DEVICE_INIT`) shows that the
  driver has been loaded once. It is unloaded when an open of
  `\\.\MCPPROBE`, the name without a path, fails with error 2
  (`ERROR_FILE_NOT_FOUND`) after the close: that open finds only a driver
  that is loaded.
* **During a stall.** A USER call that NETPROBE started before the open,
  the call or the close must still be waiting when that operation
  returns. A return after the USER call has returned does not meet the
  expectation.
* **The pulse.** The emulator counts the resets of the processor (soft)
  and of the machine (hard). It also counts a triple fault as a soft
  reset, so a defect of the driver could look like a pulse that worked.
  Each pulse of FEh is therefore preceded, in the same run of Windows, by
  a pulse of FFh, which must return with error 31 and leave the counters
  as they were.

After a pulse of FEh the run has one of these results:

| Result | Reading | Conclusion about the driver |
| :--- | :--- | :--- |
| no reset | the pulse call returned with error 31, so the command was written, and the counters stay as they were for 30 s | statement 3 is false on that system |
| restart completed | a soft reset is counted, and a daemon with a lower tick count answers | statement 3 holds |
| hung restart | a soft reset is counted, no hard reset follows, `vmctl.py VM screen` describes the screen as before the pulse, no daemon answers in 600 s, and the processor is in real mode with `CS` F000h | statement 3 holds; the state after it is that of "A restart of Windows 98 SE after which the machine did not start" |
| restart without a daemon | a soft reset is counted, the firmware has started the machine, and no daemon answers in 600 s | statement 3 holds; the run is described on its own |
| other | any other reading | described on its own |

After a reset the processor does not run the code of the driver. The
driver therefore has no influence on the events after the counted reset.
In a hung restart the address of the fault need not be
F000:3B8F: that address matches a start at the offsets of the last
instructions of `WIN.COM`, and here the last instructions before the
reset are those of the driver.

Each of the seven systems loads two of the variants of "The probe
driver" once. `unfixed` is expected to give the readings of the file of
`make fixtures`. `misnamed` is expected to give one reading that is not
as expected in the output of the tool: the driver is still loaded after
the close.

Each of the seven systems gets two pulses without a stall and two while
`HANG16.EXE` holds `Win16Mutex`, each from a restored state. With these
28 pulses the step finds out whether the pulse works on each system. The
number is too small to show how often a restart hangs: on Windows 98 SE,
6 of 110 restarts hung.

### The results (2026-12-24)

The runs for the record used the files of the commit `6b4cabc`. They
consisted of 52 units on the seven systems. Each unit started from a
state of the guest that was saved before the first load of a driver. Up
to four guests ran at the same time. `records/vxdprobe/` (not in the
repository) has the output of each unit.

| Statement | Measured on | Result |
| :--- | :--- | :--- |
| 1. load with the open, unload with the close | seven systems, in the unit `basic` 16 loads and 13 unloads with a close on each | holds |
| 2. open, call and close return during a stall | seven systems, 3 stalls on each | holds |
| 3. FEh from Ring 0 resets the processor | seven systems, 2 pulses without and 2 with a stall on each | holds; 28 of 28 restarts completed |
| 4a. unload after the forced end of the process | seven systems, on each 3 forced ends of the only process with a handle, and 3 of one of two such processes, after which the driver stayed loaded | holds |
| 4b. the handle works after a suspend | Windows 95 (4.00.950), 1 suspend | holds there; not measured on the two guests with Windows 95 OSR2, which did not suspend within 900 s |

**Load and unload.** Outside a stall, an open of the driver file by its
path returned within 1 ms. In 13 of the 16 loads of `basic` the counters
of the driver were read, and the readings agree with a start at 0. The
other three loads were made by the child process that NETPROBE starts,
as the only process with a handle; there the open succeeded, and after
the forced end of the child the name `MCPPROBE` opened nothing. In the
three forced ends in which NETPROBE had a handle too, the driver counted
one close, stayed loaded and responded to NETPROBE.

**During a stall.** In each stall, four operations returned after 5 ms
to 28 ms while the USER call of NETPROBE still waited: two device control
calls, a close that unloaded the driver and an open that loaded it. They
were made in the first 3 s of the USER call. The USER call returned
24.6 s to 24.9 s after its start, when `HANG16.EXE` ended its loop.

**The pulse.** Each of the 28 control pulses of FFh returned with error
31 and left the reset counters as they were. After each of the 28 pulses
of FEh the emulator had counted one more soft reset and one more hard
reset, at the latest 1.4 s after the command. The guests run on four
different emulated boards (`thor`, `p54tp4xe`, `p55t2p4`, `cubx`), and
the counters changed in the same way on all of them. The step did not
determine which code requested the hard reset. The daemon responded 37 s
to 39 s after the command on Windows 95 (4.00.950) and 21 s to 29 s after
it on the other systems.

No restart hung. Eight of the pulses were on the two guests with Windows
98 SE. The rate of hung restarts that was measured there, for restarts
that Windows itself made, is 6 of 110; at that rate, eight restarts
without a hung one have a probability of about 64 %. This result
therefore does not show that the pulse of the driver avoids the hung
restart.

**The variants of the file.** `unfixed` gave the readings of the file of
`make fixtures` on all seven systems. Both files have the same size, and
the output of the tool does not name the file that was copied; that is
only in the script of the unit. `misnamed` was still loaded after the
close of the last handle on all seven systems. The reading through the
next handle showed the two opens and two closes made before it, and no
message 1Ch (`SYS_DYNAMIC_DEVICE_EXIT`).

**The suspend.** Windows 95 (4.00.950) was found suspended 574 s after
the wait began; NETPROBE was asked every 10 s. NETPROBE responded again
about 4 s after the key press. The driver had the same address as before
the suspend, one load message, one open and no close, and it had counted
two messages 1Ah (`POWER_EVENT`) since the reading before the suspend.
The driver does not store which power event a message 1Ah reports.
NETPROBE then closed the handle, and the driver was unloaded.

The English and the Polish Windows 95 OSR2 (4.00.1111) did not suspend
within 900 s without input. The tool expected a suspend on them because
the records of earlier steps have one on "Windows 95"; all of those are
from the guest with 4.00.950. A read of the registry showed that the APM
device (`*PNP0C05`) was present on all three guests, had no problem code
and reported version 1.2 of the APM BIOS. Known differences between the
two guests that did not suspend and the third are the build of Windows,
the board (`p54tp4xe` instead of `thor`), the sound card, the interrupt
of the network card, and the value `APMMenuSuspend` of the APM device (1
instead of 0). Which of them matters was not examined.

**Messages.** All seven systems sent 1Bh, 23h and the thread messages
1Dh to 21h. Windows 98, 98 SE and Me also sent 33h, 34h and 35h, which
the header of the Windows 95 DDK does not define.

**The shutdowns.** The units `basic`, `unfixed`, `misnamed` and `suspend`
ended with a shutdown of Windows. Six systems then showed the text that
the computer can be switched off. On Windows Me the emulator ended during
the shutdown, as it does when Windows Me powers the VM off. The records
do not contain the reason of that end.

### What the step does not show

The following was not measured:

* a call of a Windows service by the driver, for example the flush of the
  volumes of `PLAN.md` 4.2.3, during a stall or outside one;
* whether Windows sends 1Ch before it unloads a driver: the counters are
  lost when the driver is unloaded;
* the unload of a driver that has installed something (a hook, a
  time-out, reserved pages);
* the unload of a driver with a name of fewer than eight characters, and
  of a driver with more than one object. Both were tried later ("Phase 4,
  step 3: the file of the driver");
* an open by a file name without a directory. The path was
  `C:\MCP9X\MCPPROBE.VXD`; paths with a long name were tried later
  ("Phase 4, step 3: the path of the driver");
* an unload when the last handle is one that was opened by the name
  `\\.\MCPPROBE`;
* a load that the driver refuses;
* the static load. It was tried later with `MCP9X.VXD` ("Phase 4, step 3:
  the first build of the driver");
* the forced end of a process during a device control call;
* the state of the file systems after a reset. Nothing flushed them
  before it;
* a physical machine. `MCP9X.VXD` and the probe driver were loaded on one in
  the run of "Phase 4: the run on a real machine with the driver".

## Phase 4, step 2: the kernel debugger (2026-12-24)

WDEB386, the debugger of the Windows device driver kits, runs in the
guest as a VxD and communicates with a terminal over COM2. In the
emulator COM2 is a pair of FIFOs on the host.

### The rig

The debugger runs only on a copy of a guest of the test bench:

```
tools/dbgvm.sh win95en-rtm-thor-mcp9x win95en-rtm-thor-dbg DIR/com2
python3 -I tools/dbgserial.py serve DIR/com2 records/dbg/com2.log
```

`dbgvm.sh` makes a reflink copy of a stopped VM and puts COM2 of the copy
on the device "Named Pipe (COM)" of 86Box. The copy has the MAC address
and the IP address of its source, so the two must never run at the same
time.

Start `dbgserial.py serve` before the VM and keep it running until the VM
has ended. The code of 86Box 9470f979 (`src/char/char_pipe.c`) shows
three cases:

* When nothing has opened the FIFO for reading, the emulator drops the
  bytes of COM2.
* When the reader has stopped reading, the emulator waits in its write as
  soon as the FIFO is full.
* When the reader ends while the VM runs, the next byte from the guest
  raises SIGPIPE in the emulator. The running emulator neither ignores nor
  catches that signal (`/proc/PID/status`), so the signal should end it.
  This was not tried.

The debugger is a file of the device driver kits of Microsoft, which are
not part of this repository:

| System | File | Version that it prints |
| :--- | :--- | :--- |
| Windows 95 (4.00.950) | `DEBUG/WDEB386.EXE` of the Windows 95 DDK | 4.0.4 06/29/95 |
| Windows 98 SE | `BIN_WDEB386.EXE` in `BINS_DDK.CAB` of the Windows 98 DDK (the setup of the DDK installs this file as `WDEB386.EXE`) | 4.0.6 04/28/98 |

Copy the file to `C:\DBG\WDEB386.EXE` on the copy of the guest and add
these lines to the section `[386Enh]` of `SYSTEM.INI`:

```
device=C:\DBG\WDEB386.EXE
DebugCom=2
DebugBaud=19200
DebugCmd=y /n
```

The debugger is then used from the host, one command per call:

```
python3 -I tools/dbgserial.py cmd DIR/com2 records/dbg/com2.log '\x03'
python3 -I tools/dbgserial.py cmd DIR/com2 records/dbg/com2.log 'r\r'
python3 -I tools/dbgserial.py cmd DIR/com2 records/dbg/com2.log 'g\r' --wait 1
```

The first call sends Ctrl+C. The debugger then stops Windows and prints
the registers. The second call prints them again. The third one lets
Windows run again; no prompt follows, so its exit status is 1. While the debugger
waits for a command, Windows does not run, and the daemon and the network
of the guest do not respond. When the guest on such a copy does not
respond, read the log of the serial line first.

The line has no handshake. Of the command `.vmm` and Enter, sent all at
once, only `.v` and Enter arrived. `cmd` therefore sends one character at
a time and waits for its echo.

### The checks

The checks were first made by hand, without a complete record. The
results here are from a repetition on both systems. Its expectations were
written down before it started, and its output was saved. The host gates
of the repository do not include these checks.

**The line without a debugger.** A file of 20000 random bytes, copied to
COM2 at 19200 baud by a batch file on the guest, arrived in the log
identical to the original on both systems. In the other direction 27
bytes, among them 00h, 03h, 1Ah and FFh, were written to the FIFO one by
one and read from the UART at 2F8h through the daemon. All of them were
identical to the bytes written, on both systems.

**A page fault in Ring 0.** `MCPPROBE.VXD` has the control code
`MCPPROBE_FAULT`, which reads the linear address FFFFF000h, and
`MCPPROBE_GET` returns the address of the instruction that does so. The
expectation: without the debugger Windows shows its blue screen with that
address. With the debugger there is no blue screen, and the debugger
stops with that address in `eip` and FFFFF000h in `cr2`.

| System | Debugger | Address of the instruction | Result |
| :--- | :--- | :--- | :--- |
| Windows 95 (4.00.950) | none | C106226Eh | blue screen: exception 0E at 0028:C106226E in VxD MCPPROBE |
| Windows 95 (4.00.950) | WDEB386 | C10636D2h | trap 14 with `eip=c10636d2`, `eax=fffff000`, `cr2=fffff000`; no blue screen |
| Windows 98 SE | none | C1532FEEh | blue screen: exception 0E at 0028:C1532FEE in VxD MCPPROBE |
| Windows 98 SE | WDEB386 | C1544B4Eh | trap 14 with `eip=c1544b4e`, `eax=fffff000`, `cr2=fffff000`; no blue screen |

On both systems the command `r eip=` with the address of the next
instruction and then `g` let the call return with the result 0. After the
return the daemon ran `COMMAND.COM /C VER` twice, 10 s apart.

### Limits

* `WDEB98.EXE` of the Windows 98 DDK is not used. It starts, and it too
  stops at the fault. The line of the trap and the instruction arrived as
  text. Between them and after them `WDEB98.EXE` sent one packet of 22
  bytes repeatedly, and neither the registers nor a prompt arrived. The program file contains the text
  "WDeb98 requires Rterm98"; `RTERM98.EXE` is in the same kit.
* The debugger ran on Windows 95 (4.00.950) and Windows 98 SE only.
* No symbol file was loaded, and the guests ran the VMM of their Windows
  installation. The debug VxDs on the disc of the Windows 95 DDK are for
  the first release of Windows 95; the directories for later releases are
  empty there.
* COM1 of every guest of the bench has the serial mouse. This matters for
  the serial add-on of `PLAN.md` 4.2.5, not for the debugger.
* The log of the serial line can contain disassembled code of Windows. It
  stays in `records/`, which is not in the repository.

## Phase 4, step 3: the flush before a hard reset (2026-12-24)

The hard reset of `PLAN.md` 4.2.3 calls the service `_VolFlush` of the
file system manager (`IFSMgr_VolFlush`) and then pulses the reset line
of the processor. This step measures, before the driver is written:

1. whether `_VolFlush` returns while a 16-bit program holds
   `Win16Mutex`, with which result and after what time;
2. what is on the disks after flush and pulse, above all for a file that
   a program has open and that has just got new clusters;
3. which time-out service of the virtual machine manager can pulse the
   reset line when a flush does not return;
4. what the next start does with `AutoScan=1` in `MSDOS.SYS`, the
   default of Windows, and how long it takes.

### The probe and the tools

Version 3 of `MCPPROBE.VXD` calls `_VolFlush` for a mask of units, and
on request sends the pulse FEh after it. It can also arm a global or an
asynchronous time-out. (The text about the probe driver in step 1
describes version 1, which calls no service.) `NETPROBE.EXE` has two
test files open, `C:\MCPFLUSH.DAT` and `D:\MCPFLUSH.DAT`. It appends 79
sectors of 512 bytes to each, one `WriteFile` per sector, and calls the
driver from the same thread. Each sector has a mark, the time of the
write and its number.

`tools/flushprobe_run.py` runs the steps. In a reset step `HANG16.EXE`
holds `Win16Mutex` without an end, and a USER call of `NETPROBE` that
does not return shows that the mutex is held. The emulator writes each
sector to the disk image when the guest writes it. When the reset
counter of the emulator changes, the tool makes a copy of both images,
and a second one 1 s later; the two were equal in every run. The first
copy was finished 13 to 106 ms after the tool had seen the change of the
counter. `tools/fatstate.py` reads the copies. `flushprobe_run.py` then
watches the screen without a key press and measures the time from the
command to the open port of the daemon.

The test files had 512 bytes before the write, so a complete file has
40960 bytes: 5 clusters on `C:` of Windows 95 (FAT16, 8 KB), 10 on `C:`
of Windows 98 SE (FAT32, 4 KB), 40 on `D:` (FAT16, 1 KB). A run
in this chapter is one start of a guest from the saved state `pre-vxd`
with the steps after it. The expectations were written
before the runs for the record, which used the files of `e56d209`.

### The flush itself

| Reading | Windows 95 retail | Windows 98 SE |
| :--- | :--- | :--- |
| `_VolFlush` of `C:` and `D:`, Windows runs, 3 rounds | 0; about 0.1 s for both drives | the same |
| The same while `HANG16.EXE` holds `Win16Mutex`, 3 rounds | 0; about 0.1 s for both drives | the same |
| The CD-ROM drive `E:`; units without a drive | 0; 15 (`ERROR_INVALID_DRIVE`), at once | the same |
| `D:` while the daemon holds a level 1 lock of `D:` | not offered on this system | 0, in 0 ms, with and without the stall |
| `D:` while the daemon holds a level 0 lock of `D:` | error 40, at once, with and without the stall | the same |

In each of the six rounds with the stall the USER call still waited when
the flush had returned. The driver reads the clock with
`Get_System_Time`. During the stall on Windows 95 its readings after
this small write were multiples of 55 ms, so times measured there are
exact only to about 55 ms.

The runs with a lock show what `_VolFlush` returns, but not what it
writes, because the disk was not read in them. With the level 1 lock the
call took 0 ms after a write that otherwise took 24 to 40 ms.

### What is on the disks after the reset

One line stands for `C:` and `D:`, whose files gave the same reading.
"2 + 2" is the number of runs on Windows 95 retail and on Windows 98 SE.
The copies of the FAT were equal in every run.

| Before the pulse | Runs | On the disk at the reset | The file after the restart (`AutoScan=0`) |
| :--- | :--- | :--- | :--- |
| nothing | 2 + 2 | no sector of the write; size, cluster chain and free clusters as before it | 512 bytes |
| a wait of 5 s, no flush | 2 + 2 | all 79 sectors and the cluster chain; size 512 | 512 bytes |
| `_VolFlush` | 2 + 2 | all 79 sectors and the cluster chain; size 512 | 512 bytes |
| `CloseHandle`, no flush | 2 + 2 | no sector of the write | 512 bytes |
| `CloseHandle`, `_VolFlush` | 2 + 2 | complete, size 40960 | complete |
| `FlushFileBuffers`, `_VolFlush` | 2 + 2 | complete, size 40960 | complete |
| `_VolFlush`, the file created in the run | 1 + 1 | all 79 sectors; size 0, no first cluster in the directory entry | 0 bytes |
| `FlushFileBuffers`, `_VolFlush`, the file created in the run | 1 + 1 | complete, size 40448 | complete |

* **`_VolFlush` writes the data and the FAT, not the size of an open
  file.** The chain is then longer than the size needs. This is the
  state of `MCP9X.OLD` ("The daemon log of the Windows 98 SE guest").
  Windows itself produces the same state on the disk within 5 s of the
  write, so the flush adds no new kind of damage. It saves the files
  that were closed before the reset.
* **A later write to such a file.** After the restart, 8 bytes at the
  end, which need no cluster after the first one, were accepted on both
  systems. A second write of 32768 bytes, which needs further clusters,
  was refused on Windows 98 SE with error 5, although the chain had
  enough clusters for it. Windows 95 retail and OSR2 accepted it. They
  put new clusters after the old end of the file; the rest of the old
  chain, with the data of the write before the reset, became lost
  clusters (4 on `C:` and 39 on `D:`).
* **What writes the size.** `FlushFileBuffers` on the handle that wrote,
  called directly after `_VolFlush`, writes the size. It took 0 ms for
  both files with Windows running, and 83 ms (Windows 95) and 60 ms
  (Windows 98 SE) during the stall. A second handle, opened for reading,
  gets error 5. The volume locks of level 1 to 3 write the sizes of all
  open files with Windows running (511 ms and 944 ms for both drives),
  but during the stall the lock call did not return within 10 s. On
  Windows 95 this was the lock of level 3 of `C:`, and on Windows 98 SE
  it was the lock of level 2. The hard reset therefore cannot use the
  locks to write the sizes.
* **The free-space count of FAT32** (FSInfo). Until a flush, the disk
  has the number that Windows wrote when it started, and `_VolFlush`
  writes the current count. In two runs the count was correct before the
  start of Windows 98 SE. Before the write it differed by 1028 clusters
  from the FAT. After the flush the difference was 0; without a flush, 5
  s after the write, it was 1037. The other runs start with a count that
  is wrong by -1026, which is in the saved state of the guest, and the
  flush writes the count with that error.
* **The log of the daemon.** `MCP9X.LOG` is a file that the daemon keeps
  open. In one run on each system it ended 60 bytes before the end of a
  cluster when the run started, so the first lines of the daemon needed
  a new cluster. The copy of the disk before the reset already had a
  chain that was one cluster longer than the size needs. After the
  restart the log of Windows 98 SE stopped 4 bytes before the end of the
  old cluster. Windows 95 continued to write its log, and the new lines
  replaced those from before the reset. In both runs on Windows 98
  (4.10.1998) the log had a chain longer than its size needs without
  such a preparation.

**The log with `FlushFileBuffers`.** `log_flush()` of the daemon calls
`FlushFileBuffers` after each written block (`PLAN.md`, section 10, item
19). The run with the prepared log was repeated on both systems with
this daemon, and with a control build of the same sources without the
call. The columns of the two systems have the number of clusters that
the size needs and the length of the chain, both at the reset; the
readings before the reset gave the same numbers.

| Daemon | Windows 95 retail | Windows 98 SE | The log after the restart |
| :--- | :--- | :--- | :--- |
| with `FlushFileBuffers` | 3, chain 3 | 5, chain 5 | has the lines from before the reset and those from after it |
| control without the call | 2, chain 3 | 4, chain 5 | Windows 95: the new lines replaced those from before the reset; Windows 98 SE: the log stopped 4 bytes before the end of the old cluster |

### The time-out

`_VolFlush` was replaced by a wait for a semaphore or by a loop with the
interrupts enabled, each of which ends after 10 s, while `HANG16.EXE`
held `Win16Mutex`. The time-out was 2000 ms. The callback stored the
time in the first run and pulsed the reset line in the others.

| Time-out | During the wait | During the loop |
| :--- | :--- | :--- |
| `Set_Global_Time_Out` | callback after 2.0 s; reset 2.1 to 2.2 s after the command | no callback in 10 s, no reset |
| `Set_Async_Time_Out` | callback after 2.0 s; reset 2.1 to 2.2 s after the command | callback after 2.0 s; reset 2.1 s after the command |

The readings were the same on both systems. The driver uses the
asynchronous time-out (decided by the user on 2026-12-24).

### After a write of several megabytes

The time-out must not reset the machine in the middle of a flush that is
only slow. These runs measure how long a flush can take. `NETPROBE`
wrote a file of 3 MB and 64 files of 16 KB on each drive (8 MB in all),
or 12 MB and 64 files (26 MB in all), closed them, wrote the test files
and called `_VolFlush` from the same thread. Half of the rounds of a run
were made with Windows running and half during the stall. In the second
half the write was made during the stall too, and not before it:
`HANG16.EXE` needs seconds to start, and Windows writes the data to the
disk by itself in that time. These runs used the files of `e10e986`, the
repeated ones those of `51a3153` and `233fc80`.

The emulator models the time of a disk. The guests normally have its
speed `1997_5400rpm`; `1989_3500rpm` is the slowest IDE disk without a
manufacturer in its list. The emulator does not model the spin-up of a
disk. The table has the time of `_VolFlush` for one drive, from the
shortest to the longest of all rounds, with Windows running and during
the stall. The Windows 95 guest has 32 MB of memory, the Windows 98 SE
guest 64 MB.

| Write, disk speed | Windows 95 `C:` | Windows 95 `D:` | Windows 98 SE `C:` | Windows 98 SE `D:` |
| :--- | :--- | :--- | :--- | :--- |
| 8 MB, 1997, 6 rounds | 0.1 to 1.8 s | 1.3 to 1.8 s | 1.7 to 1.8 s | 0.8 to 1.6 s |
| 8 MB, 1989, 6 rounds | 0.3 to 8.5 s | 0.9 to 1.6 s | 7.7 to 8.2 s | 0.5 to 1.8 s |
| 26 MB, 1997, 4 rounds | up to 0.1 s | 0.4 to 2.3 s | 0.1 to 4.6 s | 1.5 to 3.4 s |
| 26 MB, 1989, 10 rounds on Windows 95, 4 on Windows 98 SE | 0.1 to 0.2 s | 1.2 to 9.7 s | 0.3 to 22.1 s | 0.9 to 22.3 s |

* `_VolFlush` returned 0 in every round, and after it all 65 files of
  each drive were complete on the disk.
* The time depends on what Windows has already written when the flush
  begins. The write of 26 MB took 3 to 55 s, and Windows writes to the
  disk during that time.
* The longest time was 22.3 s with Windows running and 22.1 s during the
  stall. Both are from the only run on Windows 98 SE with 26 MB and
  `1989_3500rpm`. The longest time rose from 8.5 s after 8 MB to 22.3 s
  after 26 MB, and no larger write was tried, so the table gives no
  upper limit for the time of a flush.
* Some of the shortest times are from rounds in which the step before the
  flush, the write of the small test files, had already taken seconds, up
  to 8.3 s.
* A limit of 3 s for each drive would have reset the machine during a
  flush with three of the four combinations of write and disk speed, and
  a limit of 15 s would have done so with the write of 26 MB and the
  speed `1989_3500rpm`.
* On Windows 95 with the slowest disk, `NETPROBE` twice gave no answer
  for 5 s or more in the fourth round of 26 MB. In the first case the
  tool printed the values of the third round again, in the second it
  ended the step. Both rounds are left out of the table, and the times
  of their flushes are not known. A third run had four complete rounds,
  and the longest pause of the network loop of `NETPROBE` in it was 1.8
  s. It did not show the fault, whose cause is not known.

**Resets after the write of 8 MB**, with the pulse directly after the
write or after `_VolFlush`, during the stall:

| Before the pulse | Disk speed | Runs | Complete files on the disk at the reset, of 65 on each drive |
| :--- | :--- | :--- | :--- |
| nothing | 1997 | 2 + 2 | Windows 95: `C:` 65, `D:` 0; Windows 98 SE: `C:` 0 and 65, `D:` 0 |
| nothing | 1989 | 1 + 1 | Windows 95: `C:` 65, `D:` 23; Windows 98 SE: none |
| `_VolFlush` | 1997 | 2 + 2 | all |
| `_VolFlush` | 1989 | 2 + 2 | all |

After `_VolFlush` the copies of the FAT were equal too. Without a flush,
the cluster chain of the test file on `D:` of Windows 98 SE had no end
in one run of the record and in one trial before it, and in the trial
the two copies of the FAT of `D:` differed in 2554 entries. A time-out
that is too short can produce the same damage.

The limit is 30 s for each drive (decided by the user on 2026-12-24).

### The next start with `AutoScan=1`

Each time is from one run with a pulse directly after the write or after
`_VolFlush`; two times in a cell are from two runs. It is the time from
the command to the open port of the daemon, without a key
press. "Mismatch" is a test file whose chain is longer than its size.

| System | `AutoScan=0` | `AutoScan=1` | What happened to a file with a mismatch |
| :--- | :--- | :--- | :--- |
| Windows 95 (4.00.950) | 37.8, 37.9 s | 37.6 s | nothing: the size stays 512 bytes. `IO.SYS` and `WIN.COM` have no text about `AutoScan` or ScanDisk |
| Windows 95 OSR2 | 21.4 s | not within 600 s; 83.8 s without a mismatch | ScanDisk stopped at "Problem Found", `C:\MCPFLUSH.DAT`, and waited for a key |
| Windows 95 OSR2, `SCANDISK.INI` with the values of Windows 98 SE | not run | 84.4 s | repaired |
| Windows 95 OSR2, `SCANDISK.INI` with `Undo=Never`, `Okay_Entries=Fix`, `LostClust=Save` | not run | 83.0 s | repaired |
| Windows 98 (4.10.1998) | 20.9 s | 27.3 s | repaired; with `AutoScan=0` the write of 32768 bytes got error 5 |
| Windows 98 SE | 24.2, 24.3 s | 31.3, 31.3 s | repaired; with `AutoScan=0` the write of 32768 bytes got error 5 |
| Windows Me | 24.0 s | 26.2 s | repaired in both cases, by ScanDisk for Windows after the desktop had started |

* **The repair** sets the size to the length of the chain. Both test
  files had 40960 bytes afterwards and all 79 sectors of the write. A
  file whose write does not fill its last cluster gets old bytes of the
  disk at its end; `MCP9X.LOG` got them in one run on Windows 98 and in
  one on Windows 98 SE. The clusters of a file that was created and not
  closed were freed, and the file has 0 bytes.
* **Windows 95 OSR2** first shows "Press any key to run ScanDisk on
  these drives" for about 60 s. `WIN.COM` starts `SCANDISK /CUSTOM`, and
  the section `[CUSTOM]` of `C:\WINDOWS\COMMAND\SCANDISK.INI` says what
  ScanDisk does with an error. In OSR2 the value is `Prompt` for each
  kind of error except the free-space count of FSInfo. In Windows 98, 98
  SE and Me it is `Fix` or `Delete`, except for `Bad_Clusters`.
* **Lost clusters on OSR2.** In a run with the delivered `SCANDISK.INI`,
  in which the test files were created and not closed, ScanDisk stopped
  at "Problem Found" for the lost clusters of `C:`. It offered "Save",
  "Delete" and "Don't Fix It" and waited; the start did not end within
  150 s.
* **Without an operator on OSR2.** Two sets of values were tried in runs
  in which the test files were created and not closed. When only
  `LostClust=Save` was set, the start did not end within 240 s: ScanDisk
  stopped at "Create Undo Disk" and asked for a diskette. With
  `Undo=Never` and `Okay_Entries=Fix` as well, the daemon listened after
  85.9 s and 86.3 s, without a key press. ScanDisk had saved the lost
  clusters of each drive as `FILE0001.CHK` in its root directory. In the
  second of these runs the files were read: each has 40960 bytes with
  all 79 sectors of the write, in order.
* **Windows Me** started ScanDisk with `AutoScan=0` too. Its `IO.SYS`
  does not contain the text `AUTOSCAN`, which the `IO.SYS` of OSR2, 98
  and 98 SE has.
* **The drives of the bench are small** (`C:` 500 MB and 1 GB, `D:`
  47 MB). The time of ScanDisk on a larger drive was not measured.

### Starts without a connection

In 4 of 96 cold starts of the Windows 98 SE guest the daemon did not
answer within 300 s, and in 1 of 68 starts after a hard reset not within
600 s (`bulknone0-1`, after a write of 8 MB). Two of the four cold
starts were in runs for the record: `none5000-2`, which was repeated as
`none5000-6`, and `slow-bulknone0-1`, which was repeated as
`slow-bulknone0-2`. In the 81 runs on Windows 95 retail there was no
such start.

In these two runs the desktop was on the screen, and an image of the
disk was kept. The guest did not answer ARP requests in either of them.
The daemon ran in both: the cluster of `MCP9X.LOG` behind the size in
the directory entry has the lines of the start.

| Start | "worker: start" at tick | "net: listening on port 9800" at tick |
| :--- | :--- | :--- |
| `none5000-2` | 36983 | 39663 |
| `slow-bulknone0-1`, slow disk | 66616 | 72443 |
| 77 other runs | 11874 to 14746 | 14776 to 16780 |
| 8 other runs with the slow disk | 36179 to 38990 | 43566 to 44319 |

The worker started about 22 to 30 s later than in comparable starts, so
something had made these two starts slow before the daemon ran. The
listen call of the daemon is most likely not the cause. The cause is
probably in the network of the guest or in the emulator. It was not
investigated in this step (`PLAN.md` section 10, item 26).

### The daemon of this step

The daemon with `FlushFileBuffers` in `log_flush()` and with the four
texts of `/install` was tested on Windows 95 retail and Windows 98 SE.
The other five systems were not used.

| Test | Windows 95 retail | Windows 98 SE |
| :--- | :--- | :--- |
| `apichk.exe` on `tools/allowed-imports.txt` | 205 entries, all present | not run |
| `tests/live` with the debug build | 308 passed, 15 skipped | 321 passed, 2 skipped |
| `tools/install_check.py` with the release build | 124 checks, 0 failed | 120 checks, 0 failed |

A first run of `install_check.py` failed in step 11 on both systems.
With the quotation marks around its semicolon the box about the Bind
address has 402 characters, and the tool read 400. The box on the screen
was complete. The tool reads up to 640 characters since then.

## Phase 4, step 3: the path of the driver (2026-12-24)

`/install` can set up the daemon in `C:\Program Files\MCP9X`, and
`MCP9X.VXD` is to be in the directory of the daemon. Step 1 had loaded the
probe driver only from `C:\MCP9X`. In this measurement `NETPROBE.EXE` and
`MCPPROBE.VXD` were copied to three directories one after the other, and
`NETPROBE` opened the driver by its path
(`CreateFileA` of `\\.\` and the path, with `FILE_FLAG_DELETE_ON_CLOSE`):

| Path of the driver file | Windows 95 retail | Windows 98 SE |
| :--- | :--- | :--- |
| `C:\Program Files\MCP9X\MCPPROBE.VXD` | error 2, 2 of 2 opens | error 2, 2 of 2 opens |
| the same file, by the path that `GetShortPathNameA` returns | loads, 2 of 2 | loads, 2 of 2 |
| `C:\MCP9XLONGNAME\MCPPROBE.VXD` | error 2 | error 2 |
| `C:\MCP9X\MCPPROBE.VXD` (control) | loads | loads |

The opens by `C:\Program Files\MCP9X\MCPPROBE.VXD` were made in one start
of Windows, the other opens of the table in a later one. The file was in
the directory in each case, so error 2 (`ERROR_FILE_NOT_FOUND`) does not
mean that it was missing. A directory name that does not fit the 8.3 form
was enough for the error, with a space (`Program Files`) and without one
(`MCP9XLONGNAME`). The daemon therefore opens the driver by its short path
(`PLAN.md` 4.2.1). The other five systems were not tried.

The runs used `tools/vxdprobe_run.py` with the steps `setup load` and
`--dir`; the runs of the second line also had `--short`.

## Phase 4, step 3: the file of the driver (2026-12-24)

The first build of `MCP9X.VXD` did not load on Windows 95 retail and
Windows 98 SE (`CreateFileA` returned error 2), although the probe driver
`MCPPROBE.VXD` loads there. In a trial the probe driver with the name
`MCP9X` loaded, but stayed in memory when its process had ended. The
reasons are two properties of the LE file that wlink writes. Both were
found with `VXDLOAD.EXE` (`src/fixtures/vxdload.c`), which opens files of
different names one after the other, so that a driver that stays loaded
does not hide the next one. The two systems gave the same results in
every line of the two tables.

**The module name.** wlink pads a module name of fewer than 8 characters
with spaces. The name in the descriptor block has to be padded in this
way, but the module name must not be. The files of the table are the probe
driver with other names:

| Name | Module name in the file | Open by name while loaded | After the close of both handles |
| :--- | :--- | :--- | :--- |
| 8 characters | 8 characters | yes | unloaded |
| 7 characters | padded | yes | still loaded |
| 7 characters | without the space | yes | unloaded |
| 5 characters | padded | yes | still loaded |
| 5 characters | without the spaces | yes | unloaded |

With a descriptor block whose name is padded with zeros instead of
spaces, the driver loads but is not found by its name, so for that form
the trial does not show whether it was unloaded. In 26 drivers of the
Windows 95 DDK, 24 module names have fewer than 8 characters and none is
padded.

**The flags of the objects.** Windows does not load a file that has an
object which is neither executable (flag 04h) nor shared (20h):

| Flags of one object, the rest of the file unchanged | Loads |
| :--- | :--- |
| 2043h: readable, writable, preload (what wlink writes for data) | no |
| 2041h: readable, preload | no |
| 2003h: readable, writable | no |
| 2045h, 2047h: executable | yes |
| 2063h, 2023h, 2061h: shared | yes |

The changed object was the data object of `MCP9X.VXD`. The single object
of the probe driver, changed from 2045h to 2043h, gave the same result.
The data objects of the DDK drivers have the flags 2023h. In the build,
`segment class 'DATA' shared` makes wlink write 2063h. The version in the
descriptor block does not matter: the probe driver loads with 0.0, 0.1,
1.0 and 1.1.

`tools/vxdfix.py` removes the spaces from the module name and fails when
an object has neither of the two flags. A driver with two objects is
unloaded like one with a single object.

## Phase 4, step 3: the first build of the driver (2026-12-24)

The driver has one control code, `MCP9X_IOCTL_GET_VERSION`. The worker
opens `\\.\MCP9X` when it starts, loads the file beside `MCP9X.EXE` when
that fails, asks for the version, and sets `CAP_VXD_DYNAMIC` or
`CAP_VXD_STATIC`. The build of this section (`fe1931a`) loads the file
whenever it is there; later builds do that only with `Driver=1` in `MCP9X.INI`
("Phase 4, step 3: the guard against a driver that stops Windows").
`tests/live/test_driver.py` ran these cases on a guest; it ended the
worker with `DBG_EXIT` before each of them:

| File beside `MCP9X.EXE` | Hello | Log line, after "driver: " |
| :--- | :--- | :--- |
| none | no capability of the driver | `none, the directory of the daemon has no MCP9X.VXD` |
| the driver of the build | `CAP_VXD_DYNAMIC` | `loaded by the daemon, interface 0x...` |
| the driver with another interface number | no capability of the driver | `not used, it is of another build, with the interface 0x...` |
| a text file | no capability of the driver | `none, Windows did not load MCP9X.VXD, error 2` |

In the third case a second line has the interface number of the daemon.
After it the next worker loads the right driver, so the wrong
one did not stay in memory. For a missing file `GetShortPathNameA` gives
error 3 on Windows 95 retail and error 2 on Windows 98 SE.

The static load was tried once on each of the two systems, with a script
outside the test suite: with `device=C:\MCP9X\MCP9X.VXD` in the section `[386Enh]` of
`SYSTEM.INI`, the daemon reported `CAP_VXD_STATIC` after the restart of
Windows, and so did the next worker.

### Wrong calls of the driver

`VXDCALL.EXE` (`src/fixtures/vxdcall.c`) makes 32 calls with right and
wrong parameters. The two systems gave the same 32 results:

* `KERNEL32` checks the addresses itself. For memory that the program
  cannot use (not committed, read-only for an output, below 4 MB) it
  returns error 87, and the driver is not called.
* `KERNEL32` passes calls with the address 0 or with an address of system
  memory (C0001000h) to the driver. Only the driver refuses them, with
  error 998.
* An `OVERLAPPED` structure reaches the driver only through a handle that
  was opened with `FILE_FLAG_OVERLAPPED`. The driver then returns error 87.
* Wrong output lengths (error 122) and unknown control codes (error 50)
  reach the driver, which refuses them. For a wrong input length the error
  is 87, which `KERNEL32` returns too, so the run does not show which of
  the two refused the call.

Between the check in `KERNEL32` and the call of the driver another thread
of the program can free the memory. `VXDCALL.EXE` with a number of seconds
tries that: one thread commits and decommits the page of the output
buffer, another calls the driver. The table has the counts of a run of
20 s on each system:

| System | Succeeded | Refused by `KERNEL32` | Refused by the driver |
| :--- | ---: | ---: | ---: |
| Windows 95 retail | 310338 | 303553 | 29 |
| Windows 98 SE | 528305 | 536018 | 47 |

Two control drivers show that the checks are needed. Each lacks one of
them, and with each of them both guests stopped responding:

* without the calls of `_PageCheckLinRange`, `_LinPageLock` and
  `_CopyPageTable` (`pin()` in `src/vxd/main.c`), the run of
  `VXDCALL.EXE` with a number of seconds ended in "A fatal exception 0E has occurred ... in VXD MCP9X(01)";
* with addresses of system memory allowed (`ioctl_pages()` in
  `src/vxd/ioctl.c`), the daemon stopped answering during the 32 calls.
  Windows 95 retail had restarted when the screen was captured; Windows 98
  SE still showed the desktop. The report of `VXDCALL.EXE` could not be
  read, so it is not known which call caused it.

## Phase 4, step 3: the guard against a driver that stops Windows (2026-12-24)

The daemon starts with Windows. A driver that stops Windows while it is
loaded would therefore stop every start, and nobody could remove it over
the network. `PLAN.md` 4.2.1 describes the guard: the worker writes
`MCP9XVXD.TRY` (the marker) to the disk before the load, and empties and
deletes it when Windows has returned from the load. A worker that finds the
marker with contents when it starts loads no driver and sets
`HEALTH_DRIVER_SKIPPED`.

`tests/live/test_driver.py` has the cases in which Windows keeps running.
`tools/loadguard_run.py` has the cases in which Windows stops. Three
drivers for them are built from `src/fixtures/vxdhang.asm`:

* `hang` loops with the interrupts disabled at `SYS_DYNAMIC_DEVICE_INIT`.
  The picture of the desktop stays, and the guest does not respond.
* `fault` reads the address FFFFFFF0h at the same message. The guests show
  the blue screen "A fatal exception 0E has occurred ... in VXD MCP9X(01)",
  and the Polish one shows the same text in Polish. Windows then waits for a
  key.
* `exit` can be opened and returns error 50 to the request for its version.
  The daemon then closes it, and the driver loops with the interrupts
  disabled at `SYS_DYNAMIC_DEVICE_EXIT`.

The tool writes the driver and `Driver=1`, waits 10 s, and ends the
worker, so that the next worker loads the driver. When no daemon has
answered for 30 s, the VM is power cycled, and later a second time:

    ~/sw/86box/tools/start-auto.sh win98se-p55t2p4-mcp9x
    ~/sw/86box/tools/vmnet.sh exec uv run --project bridge python \
        tools/loadguard_run.py --guest 10.0.9.98 --vm win98se-p55t2p4-mcp9x \
        build/fixtures/hang/MCP9X.VXD

Without the last argument the tool loads the right driver. Three times it
ends the worker and power cycles the VM as soon as the next worker has
answered.

The tool measures how long it waits for an answer in emulated time, which
the emulator reports, and prints the time of the host beside it. Its fixed
pauses, for example the 10 s before the load, are time of the host. On a
busy host the emulator is slower than the machine that it emulates: samples
of three guests that ran at the same time were between 22 and 100 % of the
full speed. The first series of trials used the clock of the host: all
trials with the three bad drivers and with the first three control builds,
and 8 of the 31 power cycles with the right driver. The daemon of that
series had another text in one log line; the code of the guard was the same.

Results on Windows 95 retail and on the English and the Polish Windows
98 SE:

* With each of the three drivers no daemon answered in the 30 s after the
  load. After each of the two power cycles the daemon answered, without a
  driver, with `HEALTH_DRIVER_SKIPPED`, and with the marker, the bad driver
  and `Driver=1` still in place. The daemon answered 23 to 56 s after the
  power cycle.
* After the marker was deleted and the bad driver was replaced by the right
  one, the next worker loaded it in seven of the nine trials. In the other
  two, both on the Polish Windows 98 SE, the file differed from what the
  tool had written, and the daemon did not load it (next section).
* With the right driver the VM was power cycled 31 times: 6 times each on
  Windows 95 retail and the English Windows 98 SE, and 19 times on the
  Polish one. After each of them the daemon loaded the driver again. In 29
  of the 31 starts it answered, after 22 to 64 s. 18 of the power cycles
  came 1.1 to 1.3 s after the previous worker had ended (3, 3 and 12 on the
  three guests), and the other 13 after 1.9 to 3.3 s. The table of the
  deletion below shows why this time matters.
* In the other two starts, both on the Polish Windows 98 SE, no daemon
  answered in 180 s. `MCP9X.LOG`, read from the image afterwards, shows that
  the daemon had loaded the driver and listened. In these two starts the
  worker had started at the ticks 21727 and 22813. After the other 17 power
  cycles of that guest it started between the ticks 10763 and 12247. In one
  of the two starts the state of the network was saved with
  `tools/noanswer.sh`: the guest had an address from the DHCP server, but it
  sent no frame during `ping` and `ipconfig /renew_all`. The cause is not
  known (`PLAN.md` section 10, item 26).

For each part of the guard, a control build without that part was tried. The
first three builds ran once on each of the three guests, with the same
result:

| Control build | Driver | After the power cycle |
| :--- | :--- | :--- |
| no marker is written | `hang` | no daemon answers in 100 s |
| the marker is written without `FlushFileBuffers` | `hang` | no daemon answers in 100 s, and the marker is not in the directory |
| the marker is deleted before the handle of the driver is closed | `exit` | no daemon answers in 100 s |

So closing the file does not write the marker to the disk.

Two more builds leave out a part of the deletion. They were tried with the
right driver. The daemon must then have the driver after the power cycle.
When the old marker with its 28 bytes is still on the disk, the daemon does
not load the driver and sets `HEALTH_DRIVER_SKIPPED`:

| Control build | Power cycle after the previous worker had ended | The old marker was still on the disk |
| :--- | :--- | :--- |
| the marker is deleted without being emptied first | 1.1 to 1.3 s | in 6 of 6 trials, 2 on each guest |
| the marker is emptied and deleted without `FlushFileBuffers` | 1.1 to 1.3 s | in 7 of 7 trials, at least 2 on each guest |
| the marker is emptied and deleted without `FlushFileBuffers` | 2.1 and 2.2 s | in 0 of 2 trials, on the Polish Windows 98 SE |

In six earlier trials of the first of these builds the power cycle came 2 to
5 s after the worker had ended, by the clock of the host. The old marker was
still on the disk in five of them, and not in one of the two on the English
Windows 98 SE.

Windows writes a deletion to the disk by itself after a while, so the result
depends on the time between the load and the power cycle. The tool therefore
pauses only 0.05 s between two attempts to reach the next worker, and power
cycles the VM as soon as it answers. A guard that deletes the marker without
emptying it can therefore disable the driver when the power fails soon after
a good load. With the build that empties the marker first, a marker of 0
bytes was in the directory after the `fault` trial on the Polish Windows 98
SE; such a marker does not prevent a load.

`tests/live/test_driver.py` ran against two more control builds on Windows
95 retail and Windows 98 SE. In the build that keeps the marker after a
failure from which Windows has returned, the tests of a driver of another
build and of a file that is no driver failed. In the build in which an empty
marker prevents a load, the test of the empty marker failed.

### A damaged driver file after resets without ScanDisk

In one of the first trials on the Polish Windows 98 SE the right driver was
loaded at the end, but the request for its version failed with error 50,
"unknown control code". Three of the next trials on that guest gave the
same result, and in them the file that was read back from the guest
differed from the written one. In the first of the three the difference was
in the second cluster of the file, and on the image of that guest
`mshowfat` showed the same cluster for `C:\MCP9X\MCP9X.VXD` and
`C:\WINDOWS\APPLOG\APPLOG.ind`. The differing bytes begin with the text
`APPLOG1.1`. The table of control codes is at the offset 4556 of the driver
file, in its second cluster of 4096 bytes. Thirty loads one after the other
on a guest that had not been reset all succeeded.

The test guests start without ScanDisk (`AutoScan=0`), so nothing repaired
the file system after the resets of the trial. Probably a cluster of
`APPLOG.ind` was marked as free then, and Windows allocated it to the
driver file. A guest that has been reset in such a trial is therefore
restored from its saved state before it is used again, or its image is
checked with `fsck.vfat -n` while the VM is stopped. Otherwise the next run
starts with the damaged file system.

### The checksum of the driver file

Windows loaded the damaged file into Ring 0. In that file only the table of
control codes was wrong. A file with a damaged page of code can stop Windows.
`tools/vxdfix.py` therefore appends 40 bytes to every driver of the build:
`M9XS`, the length of the file before them and the SHA-256 of that part. The
worker compares them with the file before it writes the marker and before
Windows opens the file (`src/daemon/vxdsum.c`).

Windows loads a file with these 40 bytes. `tests/live/test_driver.py`
passes with such a driver on Windows 95 retail and Windows 98 SE, including
the calls and the race of "Wrong calls of the driver". The drivers of
`tools/loadguard_run.py` also have the 40 bytes, and they still stop the
three guests.

`test_a_damaged_driver_file_is_not_loaded` writes four damaged files. The
table has the log line, after "driver: not loaded, MCP9X.VXD ":

| File | Log line |
| :--- | :--- |
| without the 40 bytes | `has no checksum at its end: it is damaged or cut off, or its build wrote none` |
| the first half | the same |
| 8 bytes before the checksum left out | `does not have the length that its checksum names` |
| one bit changed in the zeros after the code | `is damaged: its SHA-256 is not the one at its end` |

The 40 bytes are in the last cluster. A file whose last cluster has other
contents therefore gives the first line too, as in the two trials above in
which the daemon did not load the damaged file.

A control build of the daemon that ignores the result of the comparison
loads the first, the third and the fourth file, and the test fails. The
first half was not tried with it, because Windows could then run a part of
a driver.

### A missing driver without a log

`MCP9X.INI` has `Log=0` by default, so no log records why a daemon with
`Driver=1` works without the driver. `SYS_HEALTH` then has one of three
flags (`docs/PROTOCOL.md`), and `sys_health` of the bridge explains it.
`tests/live/test_driver.py` checks the flag in each of its cases except the
two that run `VXDCALL.EXE`. With each
of the four damaged files, and without a driver file, it starts a worker a
second time with `Log=0` and checks the flag and the text of
`sys_health`. A control build of the daemon that does not set
`HEALTH_DRIVER_DAMAGED` and `HEALTH_DRIVER_FAILED` fails seven tests: the
four damaged files, the missing file, the driver of another build and the
file that is no driver.

### The full runs of this build

The build of commit `5c55f87` ran on two systems, first without the driver and
then with it:

| Test | Windows 95 retail | Windows 98 SE |
| :--- | :--- | :--- |
| `tools/install_check.py` with the release build | 124 checks, 0 failed | 120 checks, 0 failed |
| `tests/live` with the debug build, no driver | 322 passed, 15 skipped | 335 passed, 2 skipped |
| `tests/live` with the debug build and the driver | 322 passed, 15 skipped | 335 passed, 2 skipped |

The daemon had the driver before and after the last of these runs, and
`SYS_HEALTH` had no flag at the end of each run. The other five systems were
not used.

## Phase 4: Windows 98 SE without an answer of the DHCP server (2026-12-24)

`PLAN.md` section 10, item 26, asks whether a missing DHCP answer explains the
starts after which a Windows 98 SE guest cannot be reached. In four starts of
the English Windows 98 SE the answers of the DHCP server were either passed on
or dropped (a filter of `tc` on the port of the guest, which drops UDP packets
to port 68). The filter was active from the start of the VM until 45 s after
the desktop was there. The requests of the guest still reached the server. All
times are emulated time:

| Lease of the guest | Answers | `worker: start` | Address of the guest | Daemon reachable |
| :--- | :--- | :--- | :--- | :--- |
| none | passed on | 12.4 s | 10.0.9.98 | yes |
| none | dropped | 35.8 s | 169.254.178.59 | not before `ipconfig /renew_all` |
| from an earlier start | passed on | 13.0 s | 10.0.9.98 | yes |
| from an earlier start | dropped | 25.2 s | 10.0.9.98, the old address | yes, after the filter was removed |

* Windows waits for the DHCP server before it runs `RunServices`. Without a
  lease the worker started 23.4 s later than in the control, with a lease 12.2
  s later.
* Without a lease Windows takes an address of 169.254.0.0/16. The daemon writes
  "net: listening on port 9800" to its log and cannot be reached from the
  network of the bridge.
* `winipcfg` shows a new time at "Lease Obtained" also when every answer was
  dropped. That field does not show that the guest has received an answer.

The delay of 23.4 s agrees with the delays of 22 to 30 s in the two starts of
the flush measurement that were examined. This does not prove that the server's
answer was missing in those two starts, because no frames were recorded there.

## Phase 4: starts that stop at the logo, and starts without the network (2026-12-25)

The trials of this chapter ran on the Polish Windows 98 SE. A trial begins with
a restored disk image, and its steps are a start and then 1 to 8 hard resets of
the emulator, 57 to 73 s apart.

| Driver of the daemon | Resets | Stopped at the logo |
| :--- | :--- | :--- |
| not loaded (`Driver=0`), third reset of a trial | 29 | 6 |
| not loaded, every other reset | 91 | 0 |
| loaded (`Driver=1`), third reset of a trial | 20 | 0 |
| loaded, every other reset | 40 | 0 |

In 6 of the 120 resets without the driver, the bench also sent 100 broadcast
frames for each second, and none of these starts stopped.

In the 174 good starts the daemon answered 22 to 31 s after the reset. In the
six others the logo of Windows was still on the screen after 36 s. Two of the
six trials ended there, because the script failed at that picture. The other
four were recorded further, and they went on in the same way:

1. Windows stayed at the logo, and the interrupt line of the network card
   stayed asserted.
2. About 100 s after the reset the machine restarted by itself.
3. The second start reached the desktop, and the daemon ran. The guest sent no
   frame, and nothing reached it.

### Why Windows stops

In the sixth case the registers of the card were recorded, and the memory of
the guest was saved twice, 2 s and 60 s after the line was found asserted.

* The card had a received frame (interrupt status 01h) and its interrupts
  enabled (mask 1Bh).
* The interrupt had two handlers. One of them was the handler of the network
  driver of Windows, `RTL8029.SYS`. This handler reads a flag in the memory of
  the driver first. When the flag is 0, the handler returns that the interrupt
  is not from its card, and it does not access the card. The flag was 0 in both
  copies of the memory. In a guest that runs it is 1.
* At the end of its initialization the driver switches off the loopback mode of
  the card, starts a timer, and sets the flag after that. The interrupts of the
  card are enabled during these steps. A frame that the card receives between
  these steps raises an interrupt that no handler accepts, and Windows serves
  it again and again.
* The kernel stack held many nested levels of the timer interrupt, each of 116
  bytes. In the two earlier trials with samples of the processor the stack
  pointer fell by about 14 KB for each second. A full stack would explain the
  restart; that moment was not recorded.

The sequence does not need `MCP9X.VXD`, which was not loaded in any of the six
starts. `RunServices` starts the daemon 11 to 12 s after the start of Windows,
and only the daemon loads the driver. The driver is therefore probably not in
memory while the logo is on the screen; the time at which the logo disappears
was not recorded.

A start without the network was also seen after a session with the driver. In
earlier trials of the load guard on the same guest the driver was loaded before
31 hard resets, and after 2 of them no daemon answered for 180 s. Both were the
second reset of a trial. For one of them the lease file of the DHCP server
shows a request of the guest 122 s after the reset, which fits a stop at the
logo with a restart. No picture of the logo exists for these two, and the
frames of that time were not recorded.

In the table, 6 of 29 third resets without the driver ended in a stop at the
logo, and 0 of 20 with it. Of all resets, including those of the earlier
trials, 6 of 120 without the driver stopped at the logo, and after 2 of 91 with
it no daemon answered. These numbers do not show a difference between the two.

The Polish and the English Windows 98 SE guest have the same `RTL8029.SYS`. The
other guests have different drivers for the card.

The time between the moment at which the interrupts are enabled and the moment
at which the flag is set is probably short. With 86Box a frame is more likely
to arrive in this time than with a real network: a real controller loses a
frame that arrives while it is stopped or in loopback mode, and 86Box keeps it
and tries to deliver it again every 200 us (`network_rx_queue` in `network.c`).
After a reset the other side of the lost connection repeats its last frame, so
a frame was waiting in nearly every start. On a real machine with this card and
this driver the same stop needs a frame that arrives within this time.

In 30 more restarts the test controlled the frames that were sent to the card.
In 10 of them no frame was sent until 22 s after the reset, in 10 six frames
were sent at 5 s, and in 10 there were 1000 frames for each second from 5 s to
22 s. None of these starts stopped. Before this series at least 5 stops were
expected in the 10 starts with 1000 frames for each second; that was wrong. At
the rate of the first table, 0.3 stops are expected in 10 restarts, so the
series does not show whether the frames change the rate.

### A direct test of the cause

A guest was at its desktop, with the daemon running. First two frames were sent
to the address of its card, 5 s apart. Then the flag of the network driver was
set to 0 through the memory of the emulator, and one more frame was sent. The
expectation was written down before the first trial: nothing happens at the
first two frames, and the third stops the guest at once.

| Trial | Daemon after the first two frames | Line of the card after the third | Restart by itself, after the flag was cleared | Network after that restart |
| :--- | :--- | :--- | :--- | :--- |
| 1 | answers | stays asserted | 44 s | none |
| 2 | answers | stays asserted | 44 s | none |
| 3 | answers | stays asserted | 17 s | none |

In a fourth trial, of which only the line and the restart were recorded, the
line stayed asserted as well, and the restart came after 44 s.

The flag and one frame are therefore enough for the whole sequence: the
interrupt that is served again and again, the restart, and the start without
the network. The time of the restart had not been predicted. In the starts of
Windows that stopped at the logo, the restart came after about 100 s.

### The network is lost at a restart with the line asserted

86Box counts for each interrupt line how many devices assert it, and each
device keeps a record of whether it has asserted its line. A restart through
port `CF9h` clears the count. The restart function of the emulated RTL8029AS
(`nic_config_reset` in `net_ne2000.c`, commit `9470f9792`) sets the
configuration registers only, so the card still records its line as asserted
and never raises the line again. On a real machine the same restart asserts
`RST#` of the PCI bus, which resets a card.

This was tested without Windows and without the driver. A DOS program ran from
`AUTOEXEC.BAT` in the first start. It made the card raise its line, and then it
restarted the machine through port `CF9h` or with a triple fault. In half of
the trials it cleared the interrupt before the restart. The expectation was
written down before the first trial.

| Line of the card at the restart | Restart | Trials | Network in the start of Windows after it |
| :--- | :--- | :--- | :--- |
| asserted | `CF9h` | 5 | none in 5 |
| asserted | triple fault | 5 | none in 5 |
| not asserted | `CF9h` | 5 | works in 5 |
| not asserted | triple fault | 5 | works in 5 |

After each of the ten restarts with the line asserted the emulator recorded the
line of the card as asserted and had a count of 0, as in the recorded trial.

### What is not known

* Why all six stops of the table came at the third reset of a trial. In the two
  earlier cases with the driver, no daemon answered after the second reset.
* How long the network driver takes from enabling the interrupts to setting the
  flag, and how often a stop happens on a real machine.
* Whether the starts without a connection of the flush measurement had this
  cause. They ran on a guest with the same `RTL8029.SYS`, but no record of the
  interrupt controller exists for them.

## Phase 4: a daemon with `Bind` and a late DHCP lease (2026-12-25)

`PLAN.md` section 10, item 25 asks what a daemon with `Bind` does when the
machine gets the address of `Bind` after `RunServices` has run. In these trials
the guest had no network during the start: the network port of the VM was
removed from the network bridge of the host, and it was added again 60 s after
the desktop appeared. The daemon was a debug build with `Driver=0`, of commit
`5c55f87` on Windows 95 retail and a build from before that commit on Windows
98 SE. `Bind` was the address of the guest. A worker of these daemons ends when
`bind()` fails with the error 10049. "The worker that waits for the address"
has the trials with the daemon that waits.

The times of the table are emulated seconds after the start of the VM. The
daemon was asked for the first time when the network was back, so 97, 99 and
102 s are upper limits. "Never" means that the daemon had not answered 75 s
after the lease.

| System | Lease | `Bind` | `MaxRestarts` | Workers that ended with error 10049 | DHCP lease after the start | Daemon answers after |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 98 SE | none | set | 20 | 21 of 21 | 354 s | never |
| 98 SE | none | set | 900 | 281 | 363 s | 363 s |
| 98 SE | none | not set | 20 | 0 | 319 s | 319 s |
| 98 SE | kept | set | 20 | 0 | not renewed | 97 s |
| 98 SE | kept | not set | 20 | 0 | not renewed | 99 s |
| 95 retail | none | set | 20 | 21 of 21 | 339 s | never |
| 95 retail | none | set | 900 | 277 | 339 s | 339 s |
| 95 retail | kept | set | 20 | 0 | not renewed | 102 s |
| 95 retail | kept | not set | 20 | 0 | not renewed | 102 s |

With the network connected from the start and without a lease, a daemon with
`Bind` answered at the first check, after 26 s on Windows 98 SE and after 38 s
on Windows 95 retail.

* With `Bind` and without a lease every worker ends with the error 10049. With
  the default of `MaxRestarts` the last worker ended at tick 65838 on Windows
  98 SE and at tick 38404 on Windows 95 retail (exit code 79), 28 and 22 s
  after the first one had started. No daemon started when the address arrived.
* With `MaxRestarts=900` the address came while the workers still started one
  after another, and the next worker listened.
* Without `Bind` the daemon on Windows 98 SE listened before it had the lease
  and answered when the lease came. This was not measured on Windows 95 retail
  without a lease.
* The lease came 3.5 to 4.3 minutes after the network was back. A daemon that
  waits for the address has to wait for minutes and not for seconds.
* Windows 95 retail without a lease and without an answer of the server shows
  the question "Do you want to see future DHCP messages?" during its start. In
  one start nobody answered it: the daemon did not start, and no lease came in
  the 7 minutes after the network was back. The daemon started when a key was
  pressed, 10 minutes after the start of Windows. The rows of Windows 95 retail
  without a lease are from a guest on which this question had been answered
  with "No" once.

### The worker that waits for the address

The daemon was changed on 2026-12-25 (`PLAN.md` 4.1.1): a worker whose `bind()`
fails with the error 10049 does not end. It tries again every 2 s until it
listens, is told to stop, or gets another error of `bind()`. The cases of this
section ran with a debug build of that daemon, the right build (file
`ab7c317c`; its `src/daemon/net.c` differs from the committed file in a comment
only), with `Bind` set to the address of the guest, without the driver and with
the delivered `MaxRestarts`. The control build has one changed line in
`src/daemon/net.c`: it treats no error of `bind()` as a sign that the address
will come later, so its worker ends with the error 10049.

The times are emulated seconds after the start of the VM, as in the first
table. The script that runs a case asks the daemon again 1 s after each failed
try, and a try takes up to 2 s. In the second row the guest stayed on the
network, and the answers of the DHCP server to the guest were dropped until 348
s after the start, which was 300 s after the desktop appeared. In the third and
the fourth row the script asked the daemon for the first time when the desktop
had appeared, so the times of 26 and 38 s are upper limits. In the sixth and
the seventh row the guest was off the network until 102 s and 96 s after the
start, and the script asked the daemon for the first time then. The saved
states of the third and the fourth row are those of the rows "kept" of the
first table. In the runs of these two rows the guests asked the server for a
new lease during the start (DHCPDISCOVER). In two runs of 2026-12-24 with the
same saved states and the network connected, which are not in the first table,
they had renewed the old lease (DHCPREQUEST only). The lease of the saved state
of Windows 98 SE had ended at 09:51 on 2026-12-25; the DHCP server of the bench
gives leases of 12 hours.

| System | Build | Lease of the saved state | Network | DHCP lease came after | Daemon answers after | Starts of a worker | Log lines "cannot listen yet" |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 98 SE | right build | none | disconnected, connected again 60 s after the desktop | 348 s | 349 s | 1 | 1 |
| 98 SE | right build | none | connected, DHCP answers dropped until 300 s after the desktop | 354 s | 354 s | 1 | 1 |
| 98 SE | right build | expired | connected | 26 s | 26 s | 1 | 0 |
| 95 retail | right build | expired | connected | 38 s | 38 s | 1 | 0 |
| 95 retail | right build | none | disconnected, connected again 60 s after the desktop | 339 s | 339 s | 1 | 1 |
| 95 retail | right build | kept | disconnected, connected again 60 s after the desktop | no DHCP message before the answer | 102 s | 1 | 0 |
| 98 SE | right build | kept | disconnected, connected again 60 s after the desktop | no DHCP message before the answer | 96 s | 1 | 0 |
| 98 SE | control build | none | disconnected, connected again 60 s after the desktop | 356 s | never | 21 | 0 |

* In the three starts without a lease the log of the right build has one line
  "net: cannot listen yet, Winsock error 10049" and one line "net: listening on
  port 9800". The second line follows 302 s and 308 s after the first on
  Windows 98 SE and 295 s after it on Windows 95 retail. No log has a line
  "worker: exit code". The daemon answered at most 1 s after the script saw the
  lease.
* In the starts of the third and the fourth row each log has the line "net:
  listening on port 9800" (at the ticks 15950 and 9936) and no line "cannot
  listen yet": the worker did not have to wait for the address.
* The control build behaved like the daemons of the first table: 21 workers
  ended with the error 10049 (exit code 79), and no daemon ran when the lease
  came.
* The start of the fifth row used the saved state of Windows 95 retail without
  a lease in which Windows does not show its question about DHCP messages. A
  first try on that system used a saved state whose lease had run out in the
  meantime, and it gave no result: Windows showed its question, no lease came
  while the script watched, and the daemon did not answer in that time. Its log
  begins at the tick 493340.
* In the start of the sixth row Windows 95 retail had kept its lease, which it
  had taken about a minute earlier, in the start that made the saved state. The
  log has the line "net: listening on port 9800" 0.2 s after the start of the
  worker (ticks 13458 and 13678), while the guest was off the network, and no
  line "cannot listen yet". The daemon answered at the first try after the
  network was connected again, and the DHCP server of the bench logged no
  message of the guest before that answer. The start of the seventh row is the
  same case on Windows 98 SE, with a lease taken about a minute earlier: the
  log has the line "net: listening on port 9800" 2.7 s after the start of the
  worker (ticks 23437 and 26172) and no line "cannot listen yet", the daemon
  answered at the first try after the network was connected again, and the DHCP
  server logged no message of the guest before that answer. The daemons of the
  first trials show the same difference between the systems: where their single
  worker listened, it did so 1.6 to 2.9 s after its start on Windows 98 SE (5
  starts) and 0.2 s after it on Windows 95 retail (8 starts). The difference
  does not come from the wait; its cause was not examined.

## Phase 4, step 4: physical memory (2026-12-24)

`PLAN.md` 4.2.2 describes how the driver reads and writes physical memory and
reads the memory of the system by linear address. Four things were checked:
that the bytes are right, that wrong calls and programs that end do not stop
Windows or leave the driver busy, that the driver frees all the memory that it
allocates, and that each protection is needed.

### The comparison with the memory of the emulator

`tools/physmem_run.py` reads the memory of the guest with the commands of the
daemon and through the automation socket of 86Box, which does not depend on
Windows. Start it for a guest whose daemon has loaded the driver, with
`Driver=1` and `PhysMem=1` in `MCP9X.INI`:

    ~/sw/86box/tools/vmnet.sh exec uv run --project bridge python \
        tools/physmem_run.py --guest 10.0.9.98 --vm win98se-p55t2p4-mcp9x

The docstring of the tool lists its five steps and the checks of each step.

RAM changes while Windows runs, and a call of the driver changes memory
itself: its stack, the buffer of the driver, and the buffers of the daemon and
of the network that hold the answer. A comparison of the RAM of a running
system with the emulator therefore has differences with a right driver too.
The criterion is therefore three counts to which these changes of memory do
not contribute. Each must be 0, without a tolerance (user decision,
2026-12-25):

1. **All RAM, with a test build of the driver.** A driver that is built with
   `MCP9X_VXD_GATE` turns the interrupts off before it copies a part of a read
   from its window, and then waits in a loop. The tool, started with `--gate`,
   finds the waiting thread, reads the same part from the emulator and then
   ends the wait of the driver. The count is the bytes of the answers that
   differ from
   the bytes that the emulator had at the moment of the copy, in all RAM
   (step 1) and in ranges with random addresses and lengths (step 2).
2. **The ROM areas, with the driver of the product.** The tool reads C0000h
   (32 KB, with the flag for device memory) and F0000h (64 KB) 50 times each,
   every time after a read of another address. The count is the bytes that
   differ from the emulator.
3. **Pattern pages, with the driver of the product.** `MEMHOLD.EXE` holds 1024
   pages, and from byte 16 of a page on no two of them have the same 32-bit
   value at the same offset.
   The tool finds their frames in the memory of the emulator. For 25 s it
   reads ranges of 1 byte to 64 KB that begin and end anywhere inside runs of
   frames that are adjacent in physical memory, each after a read of another
   address. The window of the driver has 4 pages, so the driver copies a long
   range in several parts. The count is the reads with a byte that differs
   from the pattern while the emulator still has the pattern in that range. A
   differing read of a page that has moved is not in this count and fails
   another check.

For each of these lines of the build that it runs with, the tool prints
`PASS`, `FAIL` or `NOT JUDGED`. Its exit status is 0 only when each of them has
`PASS` and every other check of the steps was as expected. The other checks
are about what was read (the share of the RAM, the number of reads), the
addresses that the driver refuses, the write command, the command for the
memory of the system and the time of a read.

The code of the test build is in `src/vxd/mem.c` under `MCP9X_VXD_GATE`, and
the file of the driver of the product has none of it. The test build is made
with the flags of the `Makefile` and that definition:

    rm -rf obj/vxd build/MCP9X.VXD
    make vxd VXDCFLAGS="-q -bt=windows -zl -4r -s -os -wx -we -d0 -dMCP9X_VXD_GATE"

The daemon reads one byte at F0000h through the driver when it starts, and the
test build waits in that read too. `tools/physmem_run.py --gate --start-gate`
ends that wait. The run itself has `--gate --steps 1,2,3`; the steps 4 and 5
do not run with a test build.

Line 1 of the criterion checks what the test build copies. The driver of the
product
copies with the interrupts on. Its mapping, its copy and its removal of the
mapping are the same lines of the source.

**The series of 2026-12-25.** Each of the seven systems was started once with
the driver `48638919` and once with its test build `4351d4e6` (the first 8
digits of the SHA-256 of the file). `48638919` is the build before the hard
reset and the writes of sectors were added; `src/vxd/mem.c` is the same in the
driver `0809aad6`, which has both. All runs of this section use the debug
build of the daemon. The table has the readings of these runs.

| System | Line 1, test build, all RAM: bytes that differ of the bytes compared | Line 1, test build, random ranges | Line 2, driver of the product: bytes of the ROM areas that differ in 100 reads | Line 3, driver of the product: reads of pattern pages that differ |
| :--- | :--- | :--- | :--- | :--- |
| 95 retail | 0 of 33222656 | 0 of 3981476 | 0 | 0 of 862 |
| 95 OSR2 | 0 of 33222656 | 0 of 3981476 | 0 | 0 of 880 |
| 95 OSR2 Polish | 0 of 33218560 | 0 of 4047011 | 0 | 0 of 874 |
| 98 (4.10.1998) | 0 of 66772992 | 0 of 4038808 | 0 | 0 of 745 |
| 98 SE | 0 of 66727936 | 0 of 4038808 | 0 | 0 of 716 |
| 98 SE Polish | 0 of 66772992 | 0 of 4038808 | 0 | 0 of 866 |
| Me | 0 of 133791744 | 0 of 3850392 | 0 | 0 of 909 |

All three counts were 0 on the seven systems, and every other check of these
14 runs was as expected. The tool of these runs made the same readings and
printed no verdict lines; it counted as not expected the bytes of the steps 1
and 2 that were apart ("Statistics" below), so the seven runs with the driver
of the product ended with the
status 1. On Windows 95 retail and Windows 95 OSR2 the tool left out one
random range with the test build, because the range touches the driver's own
pages, so step 2 compared 65535 bytes fewer there. The test build had no ROM
byte and no read of a pattern page that differed either (0 of 1577 to 1663
reads). With the driver of the product, the 14 tests of `test_mem.py`,
`test_ioseq.py` and `test_driver.py` that ran in the same start passed on
every system. The pattern pages were in 4 to 64 runs of adjacent frames, the
longest of 341 to 920 pages, and 206 to 264 of the reads of each system were
longer than two windows.

**Control builds.** Four drivers with one wrong change each in
`src/vxd/mem.c` show what the lines detect. Each ran with the steps 2 and 3
in three starts of Windows 95 retail and three of Windows 98 SE, with another
seed in each start, and so did the right driver. On Windows 98 SE the five
runs of the second seed ended with an error of the tool, which did not skip a
random range that the driver refuses, and were repeated with the corrected
tool. The table has the six starts of each driver that ran to the end.

| Build | The change | Line 2: bytes of the ROM areas that differ | Line 3: reads of pattern pages that differ | Line 1 with a test build of the control, all RAM |
| :--- | :--- | :--- | :--- | :--- |
| the right driver | none | 0 in 6 starts | 0 of 844 to 991 in 6 starts | 0, in the table above |
| control `c-frame` | a part whose first page has a number that gives the remainder 63 when divided by 64 is mapped one frame too high | 0 in 6 starts | 27 to 38 of 809 to 973 | 4082 bytes on 95 retail, 3991 on 98 SE |
| control `c-noincr` | every page of a part is mapped to the first frame of the part | 3306800 on 95 retail, 3576800 on 98 SE, in every start | 623 to 687 of 821 to 960 | 8619270 bytes on 95 retail, 23298659 on 98 SE |
| control `c-offset` | the offset of the address in its page is lost | 0 in 6 starts | 850 to 960 of 860 to 998 | not run |
| control `c-stale` | every 64th part is not copied, so the answer has the bytes of the part before | 47200 to 95118 | 27 to 38 of 791 to 992 | not run |

The pattern pages detected each of the four control builds in each of its
six starts. The ROM areas detected the control builds `c-noincr` and `c-stale`
in every start. They detected neither `c-frame` nor `c-offset`: no part of
these two areas begins at a page whose number gives the remainder 63 when
divided by 64, which `c-frame` needs, and every part begins at the start of a
page, so `c-offset` has no offset to lose. With the control build `c-offset`
the tool also counted 9
to 18 reads of a start as reads of a page that had moved; these were wrong
reads of that driver too.

**The driver `0809aad6`.** On 2026-12-25 the tool ran on the Polish Windows
95 OSR2 with the driver `0809aad6`, with its test build `daad8be4`, and with
the four control builds of the same source, in one start each. The control
builds ran the steps 2 and 3.

| Driver | Line 1 | Line 2 | Line 3 | Exit status |
| :--- | :--- | :--- | :--- | :--- |
| `0809aad6`, the driver of the product | not part of the run | PASS: 0 bytes in 100 reads | PASS: 0 of 875 reads | 0 |
| `daad8be4`, its test build | PASS: 0 of 33218560 bytes in all RAM, 0 of 3981475 in the random ranges | not part of the run | not part of the run | 0 |
| `c-frame` (`5b060deb`), a control build | not part of the run | PASS: 0 bytes | FAIL: 28 of 886 reads | 1 |
| `c-noincr` (`0f829994`), a control build | not part of the run | FAIL: 3557650 bytes | FAIL: 643 of 850 reads | 1 |
| `c-offset` (`1a7b6513`), a control build | not part of the run | PASS: 0 bytes | FAIL: 869 of 879 reads | 1 |
| `c-stale` (`6b42b27a`), a control build | not part of the run | FAIL: 77505 bytes | FAIL: 30 of 885 reads | 1 |

In the runs with the driver of the product and with its test build every
other check was as expected. The test build had no ROM byte and no read of a
pattern page that differed (0 of 1663 reads). With the driver of the product,
step 1 had 114827 live bytes in 100 pages and 18809 bytes apart in the first
round in 46 pages, and step 4 had 341 equal answers and none apart.

The six other systems then had one start with the driver `0809aad6` and one
with its test build `daad8be4` (2026-12-25 and 2026-12-26), without the
control builds:

| System | Line 1, test build `daad8be4`, all RAM: bytes that differ of the bytes compared | Line 1, test build, random ranges | Line 2, driver of the product `0809aad6`: bytes of the ROM areas that differ in 100 reads | Line 3, driver of the product: reads of pattern pages that differ |
| :--- | :--- | :--- | :--- | :--- |
| 95 retail | 0 of 33222656 | 0 of 4042914 | 0 | 0 of 863 |
| 95 OSR2 | 0 of 33222656 | 0 of 3981476 | 0 | 0 of 879 |
| 98 (4.10.1998) | 0 of 66772992 | 0 of 4038808 | 0 | 0 of 979 |
| 98 SE | 0 of 66727936 | 0 of 4038808 | 0 | 0 of 977 |
| 98 SE Polish | 0 of 66772992 | 0 of 4038808 | 0 | 0 of 951 |
| Me | 0 of 133791744 | 0 of 3850392 | 0 | 0 of 931 |

Each of these twelve runs ended with the exit status 0, and every other check
was as expected. Together with the runs on the Polish Windows 95 OSR2, all
three counts are 0 for the driver `0809aad6` on the seven systems. Lines 2
and 3 were read with the file of the product, and line 1 was read with the
test build of its source. The four control builds of that source ran on one
system, the Polish Windows 95 OSR2.

**Statistics.** With the driver of the product the tool also compares the RAM
of the running system in the steps 1 and 2: a read of the driver, a read of
the emulator, a second read of the driver. A byte is live when the two reads
of the driver differ, and apart when they agree and the emulator has another
value. A block with bytes apart gets up to four more rounds, unless more than
16 KB of it are apart. The tool prints these
bytes with their pages, linear addresses and classes. They are no part of the
criterion and have no limit. The product runs of the series had these counts:

| System | Step 1: bytes read | Live: bytes and pages | Apart in the first round: bytes and pages | Apart in all five rounds: bytes and pages | Step 2: bytes read | Live | Apart in the first round | Apart in all five rounds |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 95 retail | 33222656 | 56010 in 73 | 34408 in 46 | 34330 in 45 | 4047011 | 1718 in 4 | 16 in 4 | 12 in 3 |
| 95 OSR2 | 33222656 | 119186 in 91 | 27505 in 52 | 26880 in 46 | 4047011 | 3238 in 13 | 9298 in 11 | 8949 in 11 |
| 95 OSR2 Polish | 33218560 | 58378 in 93 | 19858 in 49 | 17415 in 42 | 4047011 | 303 in 10 | 65 in 8 | 65 in 8 |
| 98 (4.10.1998) | 66772992 | 62496 in 94 | 30395 in 62 | 29832 in 58 | 4038808 | 25811 in 16 | 187 in 12 | 168 in 10 |
| 98 SE | 66727936 | 69162 in 100 | 26099 in 57 | 22691 in 51 | 4038808 | 16383 in 9 | 4072 in 3 | 3572 in 2 |
| 98 SE Polish | 66772992 | 65083 in 88 | 25482 in 62 | 22664 in 55 | 4038808 | 560 in 14 | 107 in 3 | 107 in 3 |
| Me | 133791744 | 17023 in 83 | 7824 in 59 | 5602 in 47 | 3850392 | 390 in 4 | 0 | 0 |

In step 1 the live bytes were 0.013 % to 0.359 % of the bytes read in the runs
of the table. In step 2 they were 0.001 % to 1.157 % of the bytes read in the
7 runs of the table and in the 6 control runs of the right driver. On Windows
95 retail one block of step 1 had more than 16 KB apart and got one round; it
has 22493 of the 34330 bytes that the table has as apart in all five rounds.

The tool gives each page a class. One class consists of the pages that, after
the answer was sent, hold bytes of the answer at a place other than their
place in the answer; the other classes come from the page tables. The bytes
apart of the first round of step 1 were in these classes, as pages and bytes:

| System | Holds bytes of the answer | Arena of the system | Private arena of the daemon | Shared arena | Page table | First 4 MB | No linear address |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 95 retail | 11 and 28841 | 24 and 4955 | 4 and 498 | 0 | 2 and 30 | 4 and 21 | 1 and 63 |
| 95 OSR2 | 10 and 22940 | 26 and 3338 | 3 and 492 | 0 | 2 and 30 | 7 and 39 | 4 and 666 |
| 95 OSR2 Polish | 9 and 18388 | 28 and 838 | 4 and 503 | 0 | 2 and 33 | 4 and 23 | 2 and 73 |
| 98 (4.10.1998) | 19 and 28035 | 27 and 1310 | 5 and 574 | 0 | 2 and 42 | 3 and 21 | 6 and 413 |
| 98 SE | 11 and 24171 | 35 and 1209 | 5 and 573 | 0 | 2 and 63 | 3 and 15 | 1 and 68 |
| 98 SE Polish | 12 and 23725 | 35 and 802 | 5 and 577 | 1 and 184 | 2 and 60 | 4 and 22 | 3 and 112 |
| Me | 4 and 5257 | 41 and 1266 | 5 and 587 | 1 and 2 | 2 and 74 | 2 and 19 | 4 and 619 |

The page tables are those of the worker of the daemon, which the tool found
as the current process in each of these runs. A page that only another
process has in its private arena has no linear address in these tables.

The classes of step 2 are not used: a range that does not begin at the start
of a page puts a piece of the answer on two pages, and the tool marks only the
lower one as a page that holds bytes of the answer. Step 2 counts the bytes
that were compared, and its ranges overlap, so a page can have more than 4096
of them. The figures of step 1 come from one start of each system. With the
test build `4351d4e6` of the series, 52006 to 115053 bytes in 85 to 125 pages
of step 1 had another value after the answer than at the moment of the copy.
With the test build `daad8be4` the figures were 45993 to 100573 bytes in 97 to
127 pages.

These counts do not tell a right driver from a wrong one. In step 2 the right
driver had 0 to 13842 bytes apart in the first round (the 7 runs of the table
and its 6 control starts), the control build
`c-frame` 33 to 72993 and the control build `c-stale` 5 to 11596.

**The steps 4 and 5.** Step 4 reads 64 bytes at each of 400 random linear
addresses of the arena of the system with the command for the memory of the
system. The tool translates the addresses with the page tables, which it
reads from the emulator. Its check is that more than 100 answers equal the
bytes of the emulator. In the seven product runs of the series 279 to 342
answers were equal, and none differed while the emulator had the same bytes
before and after the call. The tool prints the number of such answers as a
statistic, because a right driver can have them:

* The byte 01021004h of Windows 98 SE changes during every call. The emulator
  returned 01 in 400 of 400 samples without a call, and in 386 of 400 samples
  during calls it returned 02, the value that the driver returns. Earlier
  versions of the tool, which have the same step 4, ran twice on Windows 98
  SE with the driver `48638919` on 2026-12-25 and read this byte in one of the
  two runs; they also read it in runs with earlier builds of the driver.
* The page FF802000h belongs to the page tables of the current process.
  Windows maps them from FF800000h on. The emulator was asked while another
  process ran and returned the tables of that one. In a check on Windows 98
  the daemon read its own entry of the page directory and then the page. The 5
  pages that were present were equal to the pages that the entries name, in
  three reads each, and at another moment the emulator returned another entry
  for each of them. The tool leaves these pages out.

A second measurement used places of Windows 98 SE where the driver returned one
value and the emulator another one, the same two values in six reads. The
emulator then sampled 48 of them, 400 times without a call and 400 times during
calls that read other memory:

| What the emulator returned | Places |
| :--- | :--- |
| the value of the driver during calls only | 43 |
| several other values during calls only | 2 |
| the value of the driver in the samples without calls as well | 3 |

Windows had changed the memory of the last three places before the samples, so
these three show nothing about the driver. The comparison uses the first byte
of each place.

Step 5 reads 256 bytes at F0000h 3000 times. Every read returned the bytes of
the first one, and the median time of the last tenth of the reads was less
than twice that of the first tenth plus 1 ms, in the seven runs of the series
with the driver `48638919` and in the seven runs with the driver `0809aad6`.
With `0809aad6` the two medians were between 0.68 ms and 0.96 ms on five
systems. They were 1.62 ms and 1.68 ms on Windows 95 retail, and 1.88 ms and
1.91 ms on Windows Me.

### The memory of the system against pattern pages (2026-12-27)

Step 4 of `tools/physmem_run.py` compares the command for the memory of the
system with the emulator at 400 places of 64 bytes, and its count is a
statistic ("The steps 4 and 5" above). No read of that command in `tests/live`
crosses a page boundary. On 2026-12-26 the user decided that the code of this
command must have a test of its accuracy and a control, and asked for a
comparison without a tolerance: reads over page boundaries in a buffer of
several pages whose content is known, a check of the refusal at a page without
memory, and a control build of the driver with a deliberate error in the page
or in the offset.

`tools/kernread_run.py` makes that comparison. The test driver `KERNPAT.VXD`
(`src/fixtures/kernpat.h`) reserves 10 pages in the arena of the system,
commits, for the pages 1 to 8, memory that Windows never pages out, and fills
each of these 8 pages with a pattern of its own; the pages 0 and 9 have no
memory. `KERNHOLD.EXE` loads the test driver and keeps it loaded until the tool
has made its reads. The driver under test is the driver of the product, which
the daemon has loaded (`Driver=1`); the test driver is loaded beside it. The
tool makes 405 reads inside the 8 pattern pages, which ask for 3053195 bytes
together, and compares every byte with the pattern:

* the 8 pages in one read, as the first read and as the last one;
* 67 reads that begin 1 to 4097 bytes before one of the 7 page boundaries
  inside the pattern and end 1 to 4097 bytes after it;
* 20 reads that do not begin at a page boundary: 8 of them end at the last byte
  of the pattern, and 12 begin at the offset FFEh of the pattern and are 1 to
  12289 bytes long;
* 16 reads of 1 byte: the first and the last byte of the pattern, and the byte
  before and the byte after each boundary;
* 300 reads whose start and length come from a random generator with a fixed
  seed.

Besides these 405 reads, the tool makes 7 reads that touch a page without
memory; some of the 7 also touch pattern pages. The daemon must answer each of
the 7 with `E_VXD`, and none may return data. The tool also makes 4 reads that
begin or end next to a page without memory, and these must return the pattern.
The verdict is "met" when each of the 405 reads returned data, no byte differs,
the 7 reads are refused and the 4 reads return the pattern. It is "not judged",
among other cases, when the output does not show that `KERNHOLD.EXE` kept the
test driver loaded until the tool had made its last read. The docstring of the
tool lists the reads and the rules.

The runs were made on 2026-12-27 with the release build of the daemon
(`3f1b248e`) and the tool and the fixtures of commit `aecf1de`, each from a new
start of Windows from the saved state:

| Driver | Systems | Differing bytes | Reads with a differing byte | Reads of the 405 that returned `E_VXD` | Reads that touch a page without memory: returned `E_VXD`, returned data | Verdict |
| :--- | :--- | ---: | ---: | ---: | :--- | :--- |
| driver `0809aad6` | each of the seven | 0 | 0 | 0 | 7, 0 | met |
| control K1 (`47148322`) | Windows 95 retail, Windows 98 SE | 704526 | 163 | 148 | 7, 0 | NOT met |
| control K2 (`239aafc4`) | Windows 95 retail, Windows 98 SE | 2429997 | 313 | 0 | 5, 2 | NOT met |

In every run the 4 reads next to a page without memory returned the pattern,
and every refused read of a page without memory had the code 998 of the driver,
which `user_lock()` returns for such a page. The two control drivers were built
outside the tree from the source of the driver `0809aad6`, each with one
changed line in the loop of `mem_kern_read()` (`src/vxd/mem.c`), which copies a
read page by page. After each part of a read, control K1 adds the size of a
page to the address, where the driver adds the length of the part, and control
K2 does not change the address. In both controls the check of a page is made at
the address from which the part is then copied. Control K2 copies every part of
a read from the address of the first part, so it does not check the later pages
of the read. Each control driver had the same counts on the two systems; the
pattern and the seed are fixed. With control K2, of the 7 reads, the two that
begin in a pattern page returned data: the read of 2 bytes from the last
pattern byte and the read of 4097 bytes from the start of the last pattern
page. The 5 that begin in a page without memory were refused. Before these
runs, trials on the Polish Windows 98 SE gave the same three verdicts and the
same counts.

The comparison does not cover a page that Windows has paged out, because
Windows never pages out the pattern pages. Of the arena of the system, the
comparison covers only the reservation of the test driver.

### Programs that end during a call

In `test_a_program_that_is_ended_during_a_call` a program reads in a loop while
the test ends it, 25 times, and then the daemon must be able to read. At normal
speed a program was in a call only now and then. The test therefore ran with a
test build of the driver as well, in which the thread sleeps for 3 ms at each
place where a service can wait (`MCP9X_VXD_SLOW`). In that build the daemon
found calls in progress. While the 25 programs of each kind ran, the driver
refused 54 reads of memory and 35 reads of the disk with "busy" on Windows 95
retail, and 55 and 44 on Windows 98 SE. After the programs had ended it refused
none.

The driver has two protections here. Windows does not end a thread in a
must-complete section, and when Windows reports the end of a thread the driver
frees the place of its call.

No test shows that they are needed. In the control runs with the test build,
one of them or both were missing, and in each run 25 programs ended during a
loop of reads of the memory and 25 during reads of the disk, after 22 to 59
refused calls. No call was left in progress, on Windows 95 retail and on
Windows 98 SE. The driver keeps both, because the documentation of the DDK does
not promise that Windows lets a call finish before it ends the thread.

### Memory that the driver does not free

In the runs of this section `tools/memleak_run.py` had two modes. With
`--loads` it loaded and unloaded the driver many times, and with `--hours` it
called the memory commands with random addresses and lengths. Before, after and
during that, the probe driver `MCPPROBE.VXD` printed the counts of locked and
committed pages and the linear address that Windows gave to a reservation. An
area that the driver does not free changes that address. The criteria of this
section and of the section "Memory that a load and unload of the driver adds"
applied until 2026-12-25. The section "The memory criteria of 2026-12-25"
states the criteria that apply from that day, describes the tool that was used
for them and gives their runs.

The controls show what the criterion can detect. A driver that does not free
its memory at the unload left 3797 locked pages after 1000 loads on Windows 95
retail and 5070 on Windows 98 SE. A driver that does not unlock the pages of
the caller left 1124 locked pages in 6 minutes of calls on Windows 98 SE, 1116
of them in the first 2 minutes. On Windows 95 retail that driver was not
detected (19 pages), so the runs of that system do not show whether pages of
the caller stay locked.

**Loads.** On Windows 95 retail 1000 loads left 0 locked and 2 committed pages.
On Windows 98 SE one run of an earlier version (`0b2fef05`) left about one
locked page for each load. In 12 starts of Windows 98 SE each round therefore
had three parts of 100 loads: a driver with the buffers of the final one
(`a17a392c`), a driver without buffers, and no load at all. In these starts the
number of locked pages increased in the time after the start of Windows,
whichever driver was loaded, and also when none was.

| Part | Locked pages in the part |
| :--- | :--- |
| the first one after the start, whichever it was | 2 to 62 in ten starts, 1082 and 1090 in two starts |
| the same, for the four starts in which nothing was loaded | 2, 3, 29, 48 |
| the third and the fourth round, 24 parts each: nothing loaded | 0 in all |
| the same, driver without buffers | 1 in all, -1 to 1 in a part |
| the same, driver with buffers | 19 in all, -1 to 3 in a part |

The driver without buffers was loaded in the two parts that left more than 1000
locked pages. In ten earlier starts with 14 rounds each there was one such
part, with 1197 pages, and the driver `0b2fef05` was loaded in it. The cause of
these three parts is not known.

Those ten starts show growth later in a start too. In 3 of them one part in the
rounds 8 to 12 left 85 to 102 locked pages, and in that part the address of the
reservation changed by 4 MB. The driver `0b2fef05` was loaded in all three. The
driver `a17a392c`, whose buffers are whole pages, was loaded in 140 parts of
these starts and had no such part. A third driver with buffers from the heap of
the system, as in `0b2fef05`, had none in 112 parts, so the kind of the buffers
does not explain the difference. In two of the ten starts a driver that does
not free its memory was also loaded 30 times before every fourth round, and one
of the three parts with 85 to 102 pages was in such a round. These numbers are
not enough to say that the final driver does not cause such growth.

Runs with 4000 loads show whether the pages of the last line continue to
increase with the number of loads. The probe was read before, between and after
the two halves:

| System | Locked and committed pages, loads 1 to 2000 | Loads 2001 to 4000 | Address of the reservation |
| :--- | :--- | :--- | :--- |
| 95 OSR2 | 0 and 2 | 0 and 0 | the same in all readings |
| 98 SE, first run | 61 and 193 | 0 and 15 | changed in the first half |
| 98 SE, second run | 18 and 105 | 2 and 17 | changed in the first half |

The criterion of these runs was one address and at most 64 locked and 64
committed pages more at the end. It was met on Windows 95 OSR2 and not on
Windows 98 SE. A page that the driver does not free would add 2000 pages in
each half.

**Calls.** In each run the daemon called the memory commands for 1.5 hours,
about a million times, with a reading every 10 minutes. The criterion was: one
address of the reservation in all readings but the first, and at most 64 locked
and 64 committed pages more at the end than at the second reading.

| System | Locked and committed pages, first 10 minutes | 10 to 90 minutes | Address of the reservation | Criterion |
| :--- | :--- | :--- | :--- | :--- |
| 95 retail | 14 and 9 | 0 and 1 | changed once, in the first 10 minutes | not met (address) |
| 98 SE | 94 and 206 | 31 and 13 | changed once, in the first 10 minutes | not met (address and pages) |

The driver that does not unlock the pages of the caller would show in the first
10 minutes: 1116 locked pages instead of 94.

On Windows 95 retail nothing grew after the first 10 minutes, so the calls do
not keep any memory there. The first try on this system ended after 10 minutes
without an answer of the daemon. This guest suspends itself when no key is
pressed for some minutes ("Windows 95 after a suspend"), and with a key press
every 4 minutes the run was complete.

Whether the calls of the driver cause this growth was examined on the Polish
Windows 98 SE, in three runs, each from a new start with the driver loaded. The
first run sent only `SYS_PING` with 4 bytes, the second made the calls of the
driver, and the third sent `SYS_PING` with the lengths of these calls, so that
it moved the same amount of data without a call of the driver. The daemon
returns the data of a ping, so these pings also sent the data to the guest. The
table gives the number of locked pages in excess of the second reading of each
run:

| After | Pings of 4 bytes | Calls of the driver | Pings with the lengths of the calls |
| :--- | :--- | :--- | :--- |
| 10 minutes | 10 | 48 | 61 |
| 20 minutes | 10 | 66 | 66 |
| 30 minutes | 9 | 69 | 68 |
| 40 minutes | 11 | 64 | 76 |
| 60 minutes | 8 | 69 | not measured |

The first two runs were planned as the comparison, and their result alone
suggested that the calls of the driver use memory. The third run was added
after that. It shows at least the same growth without a call of the driver, in
about half as many requests, so the growth is not specific to the driver and
probably comes from the data traffic of the daemon. In each of the three runs
the address of the reservation changed once in the first 10 minutes, so this
change does not need a call of the driver either.

### Which memory grows

Four more runs on the Polish Windows 98 SE (2026-12-25) examined which counters
of Windows include the locked pages of the table above. Each ran for 30 minutes
from a new start with the driver loaded: one with one ping every 10 s, one with
pings of 4 bytes, one with pings that have the lengths of the calls, and one
with the calls of the driver. Every run, including the runs with pings, makes
about 14 calls of the driver at its start and at its end, because the tool
looks for the top of the RAM and saves 16 bytes. Each reading also sends
requests of its own. The readings were taken 1 s and 3 s after the start of the
tool and then every 5 minutes. At each reading a script of the bench read the
probe driver, then the counters of the memory manager that Windows offers in
the registry under `HKEY_DYN_DATA\PerfStats`, and then started a small program
on the guest (`PROCMEM.EXE`) that counted the committed pages and the heap
bytes in use in the private memory of the two processes of the daemon. The page
columns of the table give the change from the second reading to the last:

| Run | Requests of the run | Locked pages | Locked pages outside the disk cache (`cpgLockedNoncache`) | Pages of the disk cache (`cpgDiskcache`) | Committed pages of the worker (value at each reading, not the change) |
| :--- | ---: | ---: | ---: | ---: | :--- |
| One ping every 10 s | 179 | +11 | +1 | +10 | 1188 at every reading |
| Pings of 4 bytes | 2630380 | +11 | +1 | +10 | 1188 at every reading |
| Pings with the lengths of the calls | 204392 | +105 | +95 | +10 | 1188 at every reading |
| Calls of the driver | 396828 | +77 | +67 | +10 | 1188 at every reading |

* The private memory of the two processes of the daemon did not grow in these
  runs. The worker has 1188 committed pages at every reading of the four runs
  and between 22380 and 22900 heap bytes in use; the supervisor has 765 pages
  and 6608 bytes at every reading.
* Every run has 10 more pages of disk cache at the last reading than at the
  second. All 10 are there at the reading taken 5 minutes after the start.
* In the run with one ping every 10 s and in the run with pings of 4 bytes the
  locked pages outside the disk cache grew by 1, although the second of these
  runs made 2.6 million requests. They grew by 95 pages with the pings that
  have the lengths of the calls and by 67 pages with the calls of the driver.
  At every reading the growth in the run with the calls was smaller than in the
  run with these pings, so the two runs show no growth that is specific to the
  driver.
* In these two runs the count still changed at the last readings. The count
  outside the disk cache was 702 at the second reading and 754, 757, 759, 789,
  805 and 797 at the six later ones with the pings; with the calls it was 707
  and then 748, 761, 763, 769, 771 and 774.
* In the earlier runs (table above), the pings with the lengths of the calls
  and the calls of the driver added 68 and 69 locked pages in 30 minutes, and
  in these runs they added 105 and 77. One run of each kind does not give the
  size of the growth.
* The additional pages of these two runs are locked and outside the disk cache.
  The committed pages that Windows counts (`cpgCommit`) grew by 100 and by 71
  in these two runs and by 6 in each of the other two, and those of the two
  processes of the daemon did not change, so these pages are probably not in
  the private memory of the daemon. Which component of Windows holds them was
  not measured: the shared memory and the other processes were not counted.

### Memory that a load and unload of the driver adds

On Windows 98 SE `tools/memleak_run.py --loads` made with each of three drivers
one run of 2000 loads and unloads and one of 4000, each in two halves with a
reading after each half (2026-12-25): the driver of the reset series
(`341b5b8c`), the driver with the sector writes (`0809aad6`) and the skeleton
of commit `fe1931a`, which has only the version query. No command of these
three drivers is called in these runs, and the daemon runs with `Driver=0`.
Each run began at a new start of Windows from the saved state. The readings
were taken in the same way as in "Which memory grows". The table gives the
growth of the locked and of the committed pages in each half by the counters of
Windows (`cpgLocked`, `cpgCommit`):

| Loads in each half | Driver | Growth in half 1: locked, committed pages | Growth in half 2: locked, committed pages |
| ---: | :--- | :--- | :--- |
| 1000 | driver of the reset series | +4, +11 | +2, +11 |
| 1000 | skeleton | +1, +8 | +0, +9 |
| 1000 | driver with the sector writes | +4, +12 | +0, +9 |
| 2000 | driver of the reset series | +2, +18 | +7, +28 |
| 2000 | skeleton | +1, +17 | +6, +27 |
| 2000 | driver with the sector writes | +4, +20 | +7, +30 |

* The committed pages grew with the number of loads, and by about the same
  amount with the skeleton as with the two other drivers: by 8 to 12 pages in a
  half of 1000 loads and by 17 to 30 in a half of 2000. Averaged over a half,
  one load and unload of any of the three drivers added 0.008 to 0.015
  committed page, which is 33 to 61 bytes. In each of the three runs with 2000
  loads in each half, the second half added 10 committed pages more than the
  first. In any half the two larger drivers added at most 4 committed pages
  more than the skeleton.
* The locked pages grew by at most 7 in a half of 2000 loads, also with the
  skeleton.
* Windows divides the committed pages into two counters, `cpgSwap` and
  `cpgOther`; in the six runs of the table their sum was `cpgCommit` at every
  reading. In these six runs `cpgSwap` grew by 8 pages in the first half and by
  9 in the second with 1000 loads in each half, and by 16 and by 24 or 25 with
  2000, for each of the three drivers. `cpgOther` grew by 0 to 5 pages in a
  half, and the locked pages of a half were outside the disk cache
  (`cpgLockedNoncache`), except 2 pages of the disk cache in the second half of
  each run with 2000 loads in each half. Nothing below these counters was read,
  so the runs do not show which heap or which allocation of the memory manager
  holds the pages that a load and unload adds.
* In these runs the tool ended with the exit status 1 when the address of the
  reservation was not the same at all readings after the first, or when the
  locked or the committed pages by the probe had grown by more than 64 from the
  second reading to the last. Runs with 1, 10 and 100 loads in each half were
  made as well. Of the 15 runs 9 ended with the exit status 1, 2 of them with
  the skeleton. In all 9 the address of the reservation changed. In 5 of the 9,
  one of them with the skeleton, the pages by the probe also grew by more than
  64. By the counters of Windows only one run grew by more than 64 pages: the
  run with the driver with the sector writes and 1 load in each half, which
  grew by 61 locked and 177 committed pages in the first half. 51 of these
  locked pages were in the disk cache. In the three runs with 2000 loads in
  each half only the address was not as expected; it changed in the second
  half, by 4, 4 and 11 pages.
* In 6 of the 15 runs the count of the probe driver, which the tool compared
  with its limit, grew far more in the first half than the counters of Windows
  between the same two readings. In one of them the probe counted a growth of
  42 locked and 94 committed pages, and the counters of Windows showed 4 and
  11. In that run, at the second reading, from which the tool computed the
  growth, the probe counted 4780 locked pages, and `cpgLocked`, read up to
  about a second later, showed 4817; at the next reading the two counts were
  4822 and 4821. In the 6 runs the probe is 6 to 37 pages below `cpgLocked` at
  the second reading, and in 4 other runs it is 7 to 30 pages below at the
  first reading. At the other readings of the 15 runs the probe has one page
  more than `cpgLocked`. The exception is the first reading of one of the 6
  runs, at which the probe has one page less. The script reads the probe before
  the counters, so a lower count of the probe fits a number of locked pages
  that was rising between the two reads. `cpgLocked` itself rose from 4763 to
  4817 between the first two readings of that run. If the number of locked
  pages was rising at the second reading of these 6 runs, the tool counted
  pages that became locked in their first seconds as growth caused by the
  loads.
* What locks pages in the first seconds of a run was not examined. It can be
  the start of Windows, the first run of the programs of the tool, or a step
  that the script of the bench adds (the read of the counters in the registry,
  the start of `PROCMEM.EXE`). In 3 of the 4 runs of "Which memory grows" the
  probe was 14 or 15 pages below `cpgLocked` at the first reading, before
  `PROCMEM.EXE` had run. The runs of "Memory that the driver does not free"
  have no reading of the counters of Windows, so they do not show whether the
  locked pages were rising at their second reading.
* In this bullet each pair of numbers gives the locked and the committed pages
  that a half added. On Windows 98 SE, in the first half of the two earlier
  runs with 2000 loads in each half, the probe counted 61 and 193 pages in one
  run and 18 and 105 in the other. In their second half it counted 15 committed
  pages in one run and 17 in the other, and the address of the reservation
  changed in the first half. In the three runs of this section with 2000 loads
  in each half, the first half added 2 and 18, 1 and 17, and 4 and 20 pages, by
  the probe and by the counters of Windows alike. Their second half added 27 to
  30 committed pages, and the address changed in the second half. In the three
  runs of this section with 1000 loads in each half, which are among the 6 with
  a low second reading, the first half added 42 and 94, 17 and 96, and 19 and
  97 pages by the probe, and 4 and 11, 1 and 8, and 4 and 12 by the counters of
  Windows.

### The memory criteria of 2026-12-25

These are the criteria that the user set on 2026-12-25 for the memory that the
sections "Memory that the driver does not free" and "Memory that a load and
unload of the driver adds" examine. The address of the reservation of the probe
driver is not a criterion of this section. Windows can change it during a
series of loads, even with the skeleton driver. It can also change between two
readings of a run that loads only the probe driver, which takes the readings.
Each run is compared with a reference run on the same guest, and no fixed limit
of 64 pages applies:

* **Loads** (Windows 98 SE). No `_PageFree` of the driver fails in any of 4000
  loads and unloads, and `cpgCommit` and `cpgSwap` grow by at most 16 pages
  more than in 4000 loads of the skeleton driver, which has no memory of its
  own. A driver that does not free a page must fail the comparison.
* **Calls** (Windows 95 retail and Windows 98 SE). In 1.5 hours of calls of the
  memory commands the private pages of the two processes of the daemon do not
  grow after the warm-up, and the locked pages (`cpgLocked`) grow by at most
  16 pages more than in a reference run with the volume of data of the calls.
  The user's criterion names a `SYS_PING` run with the same volume of data,
  and no run of this section is one. The `SYS_PING` runs of 1.5 hours in this
  section have the length in time of the calls and another volume of data.
  The reference runs with the volume of data of the calls are the runs with
  `TCPPEER.EXE`, a program without code of MCP9X. The user accepted the
  comparison with these runs on 2026-12-26 ("Calls" below).

The runs of the product in this section were made on 2026-12-26 with the
release build of the daemon of commit `a8280d1` (`3f1b248e`) and the driver
`0809aad6`, each from a new start of Windows from the saved state. The skeleton
driver and the control builds are named where they are used.

**The tool.** A run of `tools/memleak_run.py` takes a first reading, sends
`SYS_PING` with data for 30 s as a warm-up, waits 15 s, takes a reading, waits
again and takes the base reading. With `--warm-calls` the warm-up consists of
the calls of the run. After the work the tool waits once more and takes the
last reading, and with `--hours` it also takes one every 10 minutes, or as
often as `--every` specifies. The growth of a counter is its value at the last
reading minus its value at the base reading, so pages that the first messages
of a run add are not counted. A reading consists of the line that the probe
driver prints, the counters of the memory manager under
`HKEY_DYN_DATA\PerfStats`, the committed private pages of the processes of the
daemon as `PROCMEM.EXE` reports them, and with `--hours` the address of the
window of `MCP9X.VXD`, which the probe driver reads from the loaded driver.
With `--traffic calls` and `--trace FILE` the tool stores the lengths of the
request and of the response of every call. With `--traffic ping` it sends one
`SYS_PING` for each of these calls, and the payload of the ping is as long as
the longer of the two, and at most as long as the largest payload that the
daemon takes. With `--traffic tcp` it sends `TCPPEER.EXE`, a program without
code of MCP9X, a message as long as the request, and the program answers with a
message as long as the response. A run with `--traffic ping` or `--traffic tcp`
does not send message *i* of *N* before the fraction *i* / *N* of the time has
passed, and it sends fewer than *N* messages when it is slower than the calls
were. `--compare OUTPUT --reference OUTPUT` judges a run against its reference
run. Without a reference the tool prints "not compared" for the conditions that
need one, and these lines do not change the exit status, so an exit status of 0
does not show that they were met.

**Loads.** `VXDLOAD.EXE` loaded and unloaded each driver 4000 times on Windows
98 SE, with the daemon at `Driver=0`:

| Driver | Loads as expected | `cpgCommit` | `cpgSwap` | Above the skeleton: `cpgCommit`, `cpgSwap` |
| :--- | ---: | ---: | ---: | :--- |
| skeleton (`2871f499`) | 4000 of 4000 | +31 | +31 | reference |
| driver `0809aad6` | 4000 of 4000 | +31 | +31 | +0, +0 |
| control: no `pages_free()` in `disk_exit()` (`815d080e`) | 4000 of 4000 | +4055 | +34 | +4024, +3 |
| control: a page that can be swapped and is not freed (`1df46958`) | 4000 of 4000 | +4056 | +4034 | +4025, +4003 |

The driver `0809aad6` added the same 31 pages as the skeleton. The first
control driver keeps one locked page of the system at each unload. With it
`cpgCommit` grew by 4024 pages more than with the skeleton, so it failed that
comparison, and it passed that of `cpgSwap`, because its page is not counted
there (`cpgOther` grew by 4021). The second control driver commits one page
that can be swapped at each load and does not free it. It failed both
comparisons, so each of the two comparisons has a control driver that fails it.

**A `_PageFree` that fails.** When `MCP9X.VXD` is unloaded, it does not keep
the results of its calls of `_PageFree`, so the count of `VXDLOAD.EXE` does not
show a free that fails. The fixture `FREEHOOK.VXD` (`src/fixtures/freehook.h`)
hooks the service `_PageFree` while it is loaded and stores the return address,
the handle and the result of the first 32 calls of each unload. `FREERUN.EXE`
loads the fixture and then loads and unloads the driver, and
`tools/pagefree_run.py` judges the output of `FREERUN.EXE`. A call counts as a
call of the driver when its return address is the device descriptor block of
the loaded driver plus the offset that one of the calls of `_PageFree` has from
that block in the driver file. An unload of the driver `0809aad6` makes 3 such
calls: `mem_exit()` frees the window and a buffer, and `disk_exit()` frees a
buffer. A cycle is failed when a call of the driver returned 0. It is clean
when it is not failed, the load and the unload gave the four results of
`CreateFileA` that `VXDLOAD.EXE` expects, both requests to the fixture
succeeded, the fixture found the block and stored every call of the unload, and
the number of calls of the driver is the number that is given for the run
(`--frees`, 3 for this driver). The verdict is "NOT met" when some cycle is
failed. It is "met" when every cycle is clean, the run has the number of cycles
that was asked for, `--frees` is 1 or more, the hook was in the state described
below, and the fixture was unloaded at the end. In every other case it is "not
judged", for example when a cycle has another number of calls. A control driver
(`51cc8f9a`) frees the window a second time in `mem_exit()`, so its unload
makes 4 calls, and the added one, the second of the four, returns 0. The hook
needs no change in the driver, so the driver under test is the driver of the
product; the fixture is a test driver that is loaded beside it.

On Windows 98 SE, with the daemon at `Driver=0` and the fixture built from
commit `3d6d7fe`:

| Driver | Cycles | Clean, failed, other | Calls of `_PageFree` of the driver | Calls that returned 0 | Verdict |
| :--- | ---: | :--- | ---: | ---: | :--- |
| driver `0809aad6` | 4000 | 4000, 0, 0 | 12000 | 0 | met |
| control (`51cc8f9a`) | 4000 | 0, 4000, 0 | 16000 | 4000 | NOT met |

In both runs the fixture was loaded before the first cycle and unloaded after
the last one, and no other code called `_PageFree` during an unload. In the
first cycle of each run the output showed that the hook was in the state that
the tool needs for the verdict "met": Windows had stored the earlier handler of
the service through the header of the hook procedure. Trials on the Polish
Windows 98 SE, with 200 and with 4000 cycles, gave the same two verdicts.

**The calls for the window.** The rules above do not tell which memory a call
of the driver frees. Under these rules, a driver that does not free its window
meets the criterion when the run is told to expect 2 calls of the driver in
each cycle (`--frees 2`), which is the number that such a driver makes. On
2026-12-26 the user therefore set two conditions for the hook as evidence:
exactly 4000 of 4000 observed calls of `_PageFree` for the window of an
unchanged `MCP9X.VXD` have a result other than 0, and the count detects a
control driver that leaves the call out or passes a wrong handle.

The driver keeps the address of its window in a variable, and that address is
the handle that `mem_exit()` passes to `_PageFree`. With the map file of the
driver, `tools/pagefree_run.py` finds the place in the code of the driver file
that holds the address of the variable, as `tools/memleak_run.py` does.
`FREERUN.EXE` then also loads the probe driver `MCPPROBE.VXD` and reads the
variable before each unload. A stored call of the driver is a call for the
window when its handle is the address that was read. A cycle in which the
address was read counts as failed unless exactly one stored call of the driver
is for the window, and a cycle in which the address was not read is never
clean. The verdict "met" then also requires that the address was read in every
cycle and that each cycle has exactly one call for the window. With
`--no-window` the tool applies only the rules that precede "The calls for the
window", as in the runs of 2026-12-26.

The following runs of 4000 cycles each were made on Windows 98 SE on
2026-12-27, with the daemon at `Driver=0`, the release build of the daemon
(`3f1b248e`) and the tool and the fixtures of commit `aecf1de`:

| Driver | `--frees` | Clean, failed, other | Calls of `_PageFree` by the driver, and how many of them returned 0 | Cycles with exactly one call for the window | Calls for the window, and how many of them returned 0 | Verdict |
| :--- | ---: | :--- | :--- | ---: | :--- | :--- |
| driver `0809aad6` | 3 | 4000, 0, 0 | 12000, 0 | 4000 | 4000, 0 | met |
| control: the window is freed twice (`51cc8f9a`) | 4 | 0, 4000, 0 | 16000, 4000 | 0 | 8000, 4000 | NOT met |
| control: the window is not freed (`c095320b`) | 2 | 0, 4000, 0 | 8000, 0 | 0 | 0, 0 | NOT met |
| the same control, with `--no-window` | 2 | 4000, 0, 0 | 8000, 0 | not counted | not counted | met |

The address of the window was read in all 4000 cycles of each of the first
three runs. The fourth run shows what the count for the window adds: in that
run, made without the count, the driver that does not free its window had the
verdict "met". Other code called `_PageFree` 2 times during the unloads of the
fourth run, and neither call returned 0; in the other three runs no other code
called it during an unload. In the four runs the fixture was loaded before the
first cycle and unloaded after the last one, and the hook was in the state that
the tool needs for the verdict "met". Before these runs, trials with 200 cycles
on the Polish Windows 98 SE gave the verdicts of the first three rows.

The user also asked that the hook not disturb the comparison of `cpgCommit` and
`cpgSwap` under "Loads" by being present on only one side of the comparison. It
was on neither side: the saved state of the guest has neither `FREEHOOK.VXD`
nor `FREERUN.EXE`, the tool that made the four runs of the table under "Loads"
puts neither file on the guest, and no file of those runs names them.
`MCPPROBE.VXD`, which takes the readings, was loaded in all four of those runs.

**Calls.** Each run lasted 1.5 hours and had 12 readings, among them one every
10 minutes during the work. The run with the calls stored the lengths of its
calls, and the `SYS_PING` run and the run with `TCPPEER.EXE` then sent messages
whose lengths were taken from these. The driver was loaded in all three runs,
but only the run with the calls used its memory commands during the work. The
table gives the growth from the base reading to the last one:

| System | Run | Messages | Bytes to the guest and from it | Private pages of the two processes of the daemon | `cpgLocked` | Locked pages outside the disk cache | `cpgCommit` |
| :--- | :--- | ---: | :--- | :--- | ---: | ---: | ---: |
| 95 retail | calls | 1017156 | 34991046 and 4284329433 | +0 and +0 | +0 | +0 | +0 |
| 95 retail | `SYS_PING` | 633570 | 2673000783 and 2673000783 | +0 and +0 | +17 | +17 | +17 |
| 95 retail | `TCPPEER.EXE` | 1017140 | 34990519 and 4284262176 | +0 and +0 | +0 | +0 | +0 |
| 98 SE | calls | 1174039 | 40390322 and 4774543031 | +0 and +0 | +56 | +55 | +38 |
| 98 SE | `SYS_PING` | 694787 | 2825198918 and 2825198918 | +0 and +0 | +92 | +91 | +76 |
| 98 SE | `TCPPEER.EXE` | 1174030 | 40390025 and 4774450065 | +0 and +0 | +48 | +47 | +31 |

* Both conditions were met on both systems. The two processes of the daemon had
  699 and 1104 private pages on Windows 95 retail and 765 and 1188 on Windows
  98 SE, at the base reading and at every later one. `cpgLocked` grew by
  17 pages less with the calls than with `SYS_PING` on Windows 95 retail and by
  36 pages less on Windows 98 SE; the limit is 16 pages more.
* The `SYS_PING` runs did not have the volume of data of the calls, which the
  user's criterion names. The response to a ping has the payload of the
  request, so each ping carried the larger of the two lengths of its call in
  both directions. The pings were also slower than the calls, and the two
  `SYS_PING` runs sent 62 % (Windows 95 retail) and 59 % (Windows 98 SE) of the
  number of messages that the runs with the calls sent. The `SYS_PING` runs
  sent 70 to 76 times as many bytes to the guest as the calls and received 59 %
  to 62 % of the bytes of the calls. In both directions together they moved
  5.35 GB (Windows 95 retail) and 5.65 GB (Windows 98 SE), against 4.32 GB and
  4.81 GB of the calls. The runs with `TCPPEER.EXE` sent all but 16 of the
  messages of the calls on Windows 95 retail and all but 9 on Windows 98 SE,
  with their lengths in each direction. With these runs as the reference,
  `cpgLocked` grew with the calls by 0 pages more on Windows 95 retail and by
  8 pages more on Windows 98 SE, which is also within the limit of 16 pages.
  The runs with `TCPPEER.EXE` are thus the reference runs with the volume of
  data of the calls, and the `SYS_PING` runs of 1.5 hours are reference runs
  with another volume of data. The user accepted the result against the runs
  with `TCPPEER.EXE` on 2026-12-26 as sufficient evidence that neither the
  memory mapper nor the daemon keeps locked pages that it does not free.
* On Windows 95 retail no counter of locked or committed pages differed between
  the base reading and the last one in the run with the calls and in the run
  with `TCPPEER.EXE`. In the `SYS_PING` run 15 of the 17 pages were added
  between the reading 10 minutes after the base reading and the reading
  20 minutes after it, and after that `cpgLocked` stayed within 2825 to 2828.
* On Windows 98 SE the locked pages outside the disk cache grew at every
  reading of the run with the calls. In the `SYS_PING` run and in the run with
  `TCPPEER.EXE` they grew over the whole run, but some readings, the last one
  among them, were lower than the preceding reading. At the base reading and
  the nine after it the run with the calls had 907, 927, 929, 935, 937, 945,
  952, 954, 960 and 962 such pages, the `SYS_PING` run had 911, 937, 962, 961,
  968, 982, 990, 979, 1013 and 1002, and the run with `TCPPEER.EXE` had 917,
  929, 933, 938, 949, 948, 946, 956, 965 and 964. `cpgOther` grew by 42, by 78
  and by 34 pages, and `cpgSwap` decreased by 4, by 2 and by 3. During the work
  of the run with `TCPPEER.EXE` the tool sent the daemon only the requests of
  the readings, and the growth was 47 pages, against 55 with the calls. The
  private pages of the daemon did not change in any run, and those of
  `TCPPEER.EXE` (411) did not change in its run, which suggests that the locked
  pages that were added are not in the private memory of these processes. Which
  component of Windows holds them was not measured.
* The window of `MCP9X.VXD` had the same address in all 12 readings of each
  run.

**Controls of the conditions on a guest.** The user set three conditions on
2026-12-25 for the 24-hour run that `PLAN.md` names as a part of the exit of
Phase 4: the window of the driver has one address in all readings, the private
pages of the two processes of the daemon do not grow after the warm-up, and the
locked pages outside the disk cache grow by at most 16 pages more than in the
`SYS_PING` run of 1.5 hours on the same guest. The results of the two 24-hour
runs are in "Phase 4: the exit runs on the seven systems". The tool judges the
three conditions with `--soak`, and each has a control on the Polish
Windows 98 SE. Three runs of 10 minutes, with the calls as the warm-up and a
reading every 2 minutes, had the limit +47 for the locked pages, which is
16 pages more than the growth of 31 pages in a `SYS_PING` run of 10 minutes of
2026-12-25 with the debug build of the daemon (`89c8f11f`). In the first, a
control build of the daemon (`e0a0052c`) that keeps one page at every 256th
memory command failed only the condition on the private pages (+472). In the
second, a control driver (`60cc4e4f`) that keeps one fixed page at every 256th
mapping failed only the condition on the locked pages (+511). In the third, the
run with the files of commit `a8280d1` met the three conditions (+8 locked
pages). A control driver (`5b2d217f`) that takes a second window at its 5000th
mapping failed the condition on the address in a run of 72 s on 2026-12-25,
with a release build of the daemon of an earlier commit (`17fe9f10`).

### The protections and their controls

Each control is the driver, or the daemon, without one protection. "Slow" is
the test build with the pauses of 3 ms.

| Without | Build | 95 retail | 98 SE |
| :--- | :--- | :--- | :--- |
| the refusal to unload while a handle is open | normal | detected | detected |
| the unload of a driver that a worker left in memory | normal | detected | detected |
| the refusal to unload during a call | slow | detected; Windows stopped | detected |
| the second check of a page before the copy | slow | detected; Windows stopped | detected; Windows stopped |
| the instruction `cli` in a list of port steps | normal | detected | detected |
| the must-complete section | slow | not detected | not detected |
| the end of a thread | slow | not detected | not detected |
| both of these two | slow | not detected | not detected |

At normal speed the drivers without the refusal during a call, without the
second check, without the must-complete section and without the end of a thread
passed the tests on both systems. A pass at that speed therefore shows nothing
about these four protections.

## Phase 4, step 5: port sequences in Ring 0 (2026-12-24)

`tests/live/test_ioseq.py` reads registers whose values are known: the checksum
that the BIOS keeps in the CMOS memory, the identity and the class of the host
bridge in the PCI configuration, and the mask of the interrupt controller.

Two tests of `tests/live/test_driver.py` check that nothing runs between two
steps of a list. In `test_no_thread_runs_between_the_steps_of_a_list` the
driver selects and reads a register of the CMOS memory 32 times in each list,
while another thread of `VXDCALL.EXE` selects a different register in a loop.
This test also passed with a driver that does not turn the interrupts off
during a list, on Windows 98 SE (51931 lists) and on Windows 95 retail. Windows
does not switch to another thread while a call of the driver runs that waits
for nothing, so this test does not check the instruction `cli`.

`test_no_interrupt_is_served_between_the_steps_of_a_list` checks it. The driver
reads port 20h 64 times in each list. The first interrupt controller returns
there the requests that wait to be served, and a request of the timer that
comes during a list has to stay there until the end of the list.

A request of the timer that the interrupt controller holds during a list shows
that the driver keeps the interrupts off.

| Driver | System | Lists with a request | Served before the end of the list |
| :--- | :--- | :--- | :--- |
| as built (`48638919`) | 95 retail | 98 | 0 |
| as built (`48638919`) | 98 SE | 249 | 0 |
| without `cli` | 95 retail | 4 | 4 |
| without `cli` | 98 SE | 21 | 20 |

## Phase 4, step 6: sectors of physical disks, the reads (2026-12-25)

`PLAN.md` 4.2.4 describes how the driver reads sectors of a whole disk with
interrupt 13h. This chapter covers the reads. The writes are in "Phase 4:
sectors of physical disks, the writes".

### The interrupt from the driver

A build of the probe driver issued the interrupt before the commands existed.
The trial showed the following on Windows 95 retail and on Windows 98 SE:

* The functions 41h, 48h and 42h work, and so does function 02h with cylinder,
  head and sector, also across the end of a track and of a cylinder.
* The translation buffer of Windows has 4 KB. A call with 7 sectors and a
  packet of 16 bytes fits into it, and a call with 8 sectors does not.
* A sector past the end of the disk gave the status 0Ah after 0.6 to 0.8 s on
  Windows 98 SE and after 0.2 s on Windows 95 retail. On Windows 98 SE a sector
  far past the end took 11.6 s, and the daemon answered nothing during that
  time. The driver therefore compares the range with the size of the disk
  before the interrupt.
* During such an interrupt a `SYS_PING` was answered after 0.8 to 1 s on both
  systems, although another thread of the daemon answers it.
* For some disks interrupt 13h reports fewer sectors than the image has. On
  Windows 95 retail each disk lacked one cylinder of 1008 sectors, and on
  Windows 95 OSR2 the first disk lacked 3024 sectors. On Windows 95 retail
  interrupt 13h can read the sectors of the missing cylinder. The driver
  refuses all of them.

### The function that takes the number of a sector

The first version of the driver used function 42h for every disk whose BIOS has
it. On six systems all sectors were right. On Windows Me the second disk
returned wrong data. Of 5718 sectors that were read one by one, 4186 returned
the data of another place of the image without an error. Each of them returned
the data of the place that one rule gives: the number was used as a cylinder
(number / 256) and a sector (number modulo 256), with head 0. For 1183 sectors
the driver returned an error of the BIOS (status 02h). The data of the other
349 was zero, or it is in the image at no place or at more than one.

The same machine was then started from a diskette with MS-DOS, without Windows
and without the driver. A program read 17 sectors of each disk with both
functions:

| Disk | Function 02h | Function 42h |
| :--- | :--- | :--- |
| 80h, 1 GB | 17 right | 17 right |
| 81h, 49 MB | 17 right | 11 at the place of the rule above, 4 errors (status 02h), 2 right |

The defect is therefore in the BIOS of the emulated machine (`cubx`). The
places fit a BIOS that sends the number of the sector to the second disk
without the bit that marks it as a number. The driver therefore reads with
function 02h what the geometry of function 08h covers, and uses function 42h
only for the sectors after that. Before it does so it reads sector 1 and the
last sector of the geometry with both functions, and returns error 50 when they
differ.

| Driver | Windows Me, second disk | Other disks |
| :--- | :--- | :--- |
| function 42h for every sector, without the comparison | wrong data | right |
| function 42h for every sector, with the comparison | error 50 at the first read, no data | right (98 SE Polish, both disks) |
| as built | right | right |

The sectors after the geometry were read on Windows Me from a second disk of 21
GB (41942880 sectors). The geometry covers the first 16450560 of them. The
image had random data on both sides of the end of the geometry, at the start
and at the end of the disk, and at three other places. All 313 ranges had data
in the image, and all were equal to it:

| Read by | Ranges | Equal |
| :--- | :--- | :--- |
| function 02h | 141 | 141 |
| function 42h | 166 | 166 |
| both, across the end of the geometry | 6 | 6 |

The BIOS of the machine returns the right sectors by number for a disk of this
size. The comparison of the driver therefore passed there, and it failed for
the disk of 49 MB.

Windows Me uses both disks of this machine in the MS-DOS compatibility mode.
The page "Performance" of the system properties says so, and Windows writes
"ESDI sector mismatch" to `C:\WINDOWS\IOS.LOG` at each start. In that mode the
interrupt of the driver reaches the BIOS, which explains why the defect was
visible under Windows as well. The page of five of the other systems says
"32-bit" for the file system (it was not opened on the Polish Windows 98 SE),
and the saved images of the other six systems have no `IOS.LOG`.

With the second disk on the other IDE channel (`hdd_02_ide_channel = 1:1`)
Windows Me used its own 32-bit driver for the first disk, and the compatibility
mode only for the second one. In that state 268 of 268 ranges of each disk were
equal, and the same 19 tests passed.

### Which code serves the interrupt

Section 10, item 7 of `PLAN.md` asks whether interrupt 13h of the driver
reaches the BIOS or the disk driver of Windows. In a trial, the address at
which the processor was executing was read from the emulator as often as
possible, while the driver read 400 single sectors at random places. A BIOS
that serves a read runs in the virtual 8086 mode in the ROM. Before each of 20
more reads the emulator wrote EEh to 0040:0074 and 0040:008E, two bytes that a
BIOS uses for its disk calls.

| System | Disk | Driver of Windows | Samples | In the ROM, virtual 8086 mode | 0040:008E in 20 reads |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 95 retail | 1 | 32-bit | 8834 | 2 (0.0 %) | not changed |
| 95 retail | 2 | 32-bit | 8469 | 6 (0.1 %) | not changed |
| 95 OSR2 | 1 | 32-bit | 8357 | 2 (0.0 %) | not changed |
| 95 OSR2 | 2 | 32-bit | 8040 | 1 (0.0 %) | not changed |
| 98 (4.10.1998) | 1 | 32-bit | 4887 | 1 (0.0 %) | not changed |
| 98 (4.10.1998) | 2 | 32-bit | 6057 | 3 (0.0 %) | not changed |
| 98 SE | 1 | 32-bit | 4889 | 4 (0.1 %) | not changed |
| 98 SE | 2 | 32-bit | 6124 | 1 (0.0 %) | not changed |
| Me, second disk on the other channel | 1 | 32-bit | 6141 | 1 (0.0 %) | not changed |
| Me, second disk on the other channel | 2 | compatibility | 8145 | 7139 (87.6 %) | changed |
| Me | 1 | compatibility | 7257 | 5591 (77.0 %) | changed |
| Me | 2 | compatibility | 8103 | 7146 (88.2 %) | changed |

The byte at 0040:0074 did not change in any of these reads.

Where Windows used its 32-bit driver for the first disk, at most 0.3 % of the
samples without calls of the driver were in the ROM. On Windows Me with both
disks in the compatibility mode it was 57.1 %, probably because Windows itself
uses the BIOS there. The trial was planned with the condition that this share
is near 0 without calls. That machine did not meet the condition, and the same
machine with the second disk on the other channel met it (0 of 5277 samples).

Where Windows uses its own 32-bit driver, it serves the interrupt itself, and
the BIOS is not used. Interrupt 13h from the driver of this project therefore
does not bypass the disk driver of Windows. In the compatibility mode the BIOS
serves the read. The two disks of one Windows Me machine show both cases.

The trial read with function 02h only, on five of the seven systems, and it
wrote nothing. That Windows serves a read itself does not mean that the cache
of a volume would be consistent with a sector written this way.

### The comparison with the images

`tools/disk_run.py` compares the commands with the images of the disks on the
host. 86Box writes a sector of the guest to the image at once, so the image is
an independent copy of the disk. Start it for a guest with `Driver=1` in
`MCP9X.INI`:

    ~/sw/86box/tools/vmnet.sh exec uv run --project bridge python \
        tools/disk_run.py --guest 10.0.9.98 --image IMAGE0 --image IMAGE1

The second disk of the test machines is almost empty, and an empty sector does
not show whether the right one was read. A file of 36 MB with random bytes was
therefore copied to it before each run, and half of the ranges are taken from
places with data.

The runs of the table have the driver `48638919`. "With data" is the number of
ranges that are not empty in the image. Every range was equal at the first
read.

| System | First disk: sectors | Equal ranges | With data | Second disk: sectors | Equal ranges | With data |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 95 retail | 1022112 | 268 of 268 | 163 | 95760 | 268 of 268 | 229 |
| 95 OSR2 | 1020096 | 268 of 268 | 189 | 96768 | 268 of 268 | 227 |
| 95 OSR2 Polish | 1023120 | 268 of 268 | 173 | 96768 | 268 of 268 | 231 |
| 98 (4.10.1998) | 2096640 | 268 of 268 | 153 | 96768 | 268 of 268 | 230 |
| 98 SE | 2096640 | 268 of 268 | 168 | 96768 | 268 of 268 | 230 |
| 98 SE Polish | 2096640 | 268 of 268 | 165 | 96768 | 268 of 268 | 229 |
| Me | 2096640 | 268 of 268 | 205 | 96768 | 268 of 268 | 229 |

On every system the 19 tests of `test_disk.py`, `test_mem.py`, `test_ioseq.py`
and `test_driver.py` that ran in the same start passed.

After each run `fsck.vfat -n` checked both disks. The second disk had no notice
on any system. On the system disks it reported the label of the volume (Windows
95), the copy of the boot sector (Windows 98 and 98 SE) and the number of free
clusters (98 SE). The saved images of Windows 95 and of Windows 98 SE, on which
the driver never ran, give the same notices.

`tests/live/test_disk.py` needs no image. It compares the sectors with those
that `hw_sector_read` returns for the volumes, which come through another part
of Windows.

The tests also check that `hw_disk_read` with `flush` returns what a program
has just written. In the runs of the table each of the 3 files was not on the
disk yet before the flush, and the read with `flush` returned its data.

### Other programs during the reads

`test_other_programs_use_ms_dos_during_the_reads_of_a_disk` runs `DOS16.EXE`, a
16-bit program that calls MS-DOS in a loop, once without another program and
once while a program reads sectors. The answers of MS-DOS have to be the same.

| System | Driver | Rounds of `DOS16.EXE` during the reads | Reads of sectors | Wrong answers of MS-DOS | Wrong sectors |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 95 retail | `48638919` | 79421 | 1608 | 0 | 0 |
| 95 OSR2 | `48638919` | 80294 | 1585 | 0 | 0 |
| 95 OSR2 Polish | `f16fd7dc` | 80124 | 1571 | 0 | 0 |
| 98 (4.10.1998) | `48638919` | 138772 | 2282 | 0 | 0 |
| 98 SE | `48638919` | 137467 | 2318 | 0 | 0 |
| 98 SE Polish | `f16fd7dc` | 137762 | 2364 | 0 | 0 |
| Me | `48638919` | 93540 | 15742 | 0 | 0 |

`f16fd7dc` reads every sector with function 42h, and `48638919` reads these
sectors with function 02h. The test is one of the 21 tests of `test_driver.py`,
and all of them passed in each of these runs.

### The protections and their controls

| Without | 95 retail | 98 SE |
| :--- | :--- | :--- |
| the flush of the volumes before the read | detected | detected |
| the refusal of a second disk call at the same time | detected | detected |
| the serialization of the virtual 8086 mode | not detected | not detected |
| the same, with a pause of 3 ms between the copy to the translation buffer and the interrupt | not detected | not detected |

No test shows that the serialization is needed. The documentation of the DDK
asks for it around a nested execution that uses the translation buffer, and the
driver keeps it for that reason.

## Phase 4: the full runs with the memory, port and disk commands (2026-12-25)

The release and the debug build of the daemon and the driver `48638919` ran on
two systems. The debug build ran first without the driver and then with it:

| Test | Windows 95 retail | Windows 98 SE |
| :--- | :--- | :--- |
| `tools/install_check.py` with the release build | 124 checks, 0 failed | 120 checks, 0 failed |
| `tests/live`, no driver | 329 passed, 29 skipped | 342 passed, 16 skipped |
| `tests/live` with the driver | 343 passed, 15 skipped | 356 passed, 2 skipped |

The driver was loaded before and after the runs with it. The run with the
driver on Windows 95 retail is the fourth one, in two parts and with the
changed test. The three runs before it had failed tests, for the two causes
described below.

### The suspend of Windows 95 retail during a run

The first run with the driver on Windows 95 retail ended with 20 failed tests
and 32 errors: from one moment on the guest did not answer on the network. This
guest suspends itself when no key is pressed for about 10 minutes ("Windows 95
after a suspend"), and with the tests for the driver a run in one call of
pytest takes longer than that.

The run was repeated with a ping every 2 s and with a key press after the guest
had stopped answering. The first ping without an answer came 595 s after the
key press before the run. 3 s after the next key press the daemon answered. At
that moment its log has "the sockets failed, Winsock error 10050", "cannot
listen again yet, Winsock error 10047" and "listening again". No worker started
after that, and the tick count of Windows continued to advance.

The run without the driver took 586 s in one call, which is close to the 595 s.
On this guest `tests/live` therefore runs in two calls of pytest, `test_com.py`
to `test_ioseq.py` and then the other files, with a press of Shift before each.
The two parts took 475 s and 143 s.

### A reset that Windows does not send

In the run in two parts,
`test_connection_without_auth_is_closed_at_the_handshake_limit` failed on
Windows 95 retail: a connection without data was still open on the host after
30 s, and the limit of the daemon is 10 s.

The daemon closes a connection with a reset (`src/daemon/transport_tcp.c`), and
TCP does not repeat a reset. When Windows does not have the hardware address of
the host in its ARP table at that moment, it asks for the address first, and
only the last of several resets is sent. This was measured in rounds of three
connections that sent no data. In every second round the guest ran `arp -d` for
the address of the host during the wait:

| System | Connections in rounds without `arp -d`, still open after 14 s | Connections in rounds with `arp -d`, still open after 14 s |
| :--- | :--- | :--- |
| Windows 95 retail | 0 of 33 | 22 of 33 |
| Windows 98 SE | 0 of 33 | 22 of 33 |

In each round with `arp -d` the first two connections stayed open on the host
and the third was closed after 10 s. The captures of these rounds show one ARP
request of the guest 10 s after the connections were opened, the reply of the
host, and then one reset, that of the third connection. Windows therefore seems
to keep only the last packet of those that need the address.

The host sent one more byte on each connection that looked open there. The
guest answered each byte with a reset, so it had closed these connections. All
of 162 more connections on each system, opened over 9 minutes without `arp -d`,
were closed after 10 s. The captures of these rounds have no ARP request
between the guest and the host.

The daemon therefore keeps its limit. The failure of the run was probably this
case; it is not proved, because no capture of the run exists.

The loss also happens without `arp -d`. In the last run in two parts the
changed test reported a lost reset, and the second measurement passed. In that
run and in the failed one the wait began 603 and 602 s after the start of
Windows. The logs of this guest have 30 other runs of the test. In each of them
the wait took about 10 s, as the time between the sessions before and after it
shows. In the two runs nearest in time the wait began 595 and 702 s after the
start of Windows; the one at 595 s is the run with a ping every 2 s. An entry
of the ARP table that expires 10 minutes after it was made would explain this;
it was not measured. What a client of the bridge does when the reset of its own
connection is lost was not examined.

The changed test sends one byte when the close does not arrive. When the guest
answers with a reset, the test measures once more with new connections:

| Daemon | Test | `arp -d` during the wait | Windows 95 retail | Windows 98 SE |
| :--- | :--- | :--- | :--- | :--- |
| limit of 10 s | before the change | yes | 1 of 1 failed | 1 of 1 failed |
| limit of 10 s | changed | yes | 2 of 2 passed, the lost reset was reported | 2 of 2 passed, the lost reset was reported |
| limit of 10 s | changed | no | 1 of 1 passed | 1 of 1 passed |
| control, limit of 60 s | changed | yes | 1 of 1 failed | 1 of 1 failed |
| control, limit of 60 s | changed | no | 1 of 1 failed | 1 of 1 failed |

## Phase 4, step 7: the reset by the driver (2026-12-25)

`PLAN.md` 4.2.3 describes the mode `hard` of `SYS_RESET`: the `net` thread
accepts the request, the `hard-reset` thread of the daemon makes two calls of
the driver, and the driver writes the data of the volumes to the disks and
pulses the reset line. A time-out of the driver resets the machine when one of
these steps does not return. `tools/hardreset_run.py` runs one case on one
guest; its head lists the cases. Start it for a guest whose daemon has the
driver:

    ~/sw/86box/tools/vmnet.sh exec uv run --project bridge python \
        tools/hardreset_run.py --guest 10.0.9.98 --vm VM --image IMAGE0 plain

A time in this chapter is the time of the emulator from the moment before the
request is sent to the reset that the emulator counts. "The disk at the reset"
is a copy of the two disk images that the tool makes when the emulator counts
the reset; 86Box writes a sector to the image when the guest writes it.

The runs have the driver `341b5b8c`, except those of "The recovery ladder" and
of "The wait before the first call", which have the driver `0809aad6` or a test
build of its source. All runs use the debug build of the daemon, except those
that the text calls runs of the release build. Three kinds of test builds of
the driver exist
(`src/vxd/reset.c`, `src/vxd/pulse.asm`): `MCP9X_VXD_HANG` replaces the flush
of one unit by a wait that does not end (with the value 1 the thread waits for
a semaphore and the other threads run, with the value 2 it stays in a loop),
`MCP9X_VXD_NOTIMER_ARM` and `MCP9X_VXD_NOTIMER_UNIT` let the driver get no
time-out for the first call or from one unit on, and `NOPULSE` writes a command
that pulses no line.

### The reset, and the disk at the reset

In the case `plain` the tool writes a file of 4 MB to C: and to D: and sends
the request at once. Its readings:

* the daemon answers the request with `MCP9X_OK`, and the reset comes 0.4 to
  20 s after the request;
* on the disk at the reset both files have all 8192 sectors at their place,
  their size in the directory and the end of their cluster chain, and the two
  copies of each FAT are equal;
* the log of the daemon is whole there, and its last line is "reset: the
  driver resets the machine";
* Windows starts again, its tick count is lower than before, the log has a
  line of the new run after the line of the reset, and the daemon of the new
  run reads both files as they were written.

The case `stalled` is the same while `HANG16.EXE` holds `Win16Mutex`: the
daemon reports the stall and refuses a reset of the mode restart with
`MCP9X_E_UI_STALLED` first. All readings were as expected on the seven
systems, 14 in `plain` and 16 in `stalled`:

| System | `plain`: the reset after | `stalled`: the reset after |
| :--- | :--- | :--- |
| 95 retail | 1114 ms | 822 ms |
| 95 OSR2 | 1096 ms | 905 ms |
| 95 OSR2 Polish | 1113 ms | 862 ms |
| 98 (4.10.1998) | 1039 ms | 856 ms |
| 98 SE | 1105 ms | 812 ms |
| 98 SE Polish | 620 ms | 878 ms |
| Me | 730 ms | 937 ms |

With the release build of the daemon `plain` had the same 14 readings on 95
retail and on 98 SE (1128 and 908 ms).

The requests that the daemon refuses were tried on 95 retail and on 98 SE: a
request of the mode with 4 or with 6 bytes gets `MCP9X_E_BAD_ARGS`, one to a
daemon with `General=0` gets `MCP9X_E_DENIED`, one to a daemon with `Driver=0`
gets `MCP9X_E_UNSUPPORTED`, and no reset follows in 45 s.

### The time-out

The first call of the driver sets a time-out of 30 s, which covers the last
writes to the log. The loop of the second call sets one of 60 s for each unit
before its flush. The cases of the table place a wait in one of these steps.
"No reset" is none in 75 s, after which Windows still runs.

| Case | What waits | Systems | The reset after |
| :--- | :--- | :--- | :--- |
| `first` | the thread of the daemon sleeps between its two calls (debug build) | 7 | 30496 to 30967 ms |
| `foreign` | the same, and another program opens and closes a handle of the driver during the sleep | 2 | 30496 and 30506 ms |
| `own` | a program sets the time-out through its handle, opens and closes a second handle, and waits | 7 | 30017 to 30055 ms after the start of the program |
| `closed` | a program sets the time-out and closes its handle | 7 | no reset |
| `exited`, `killed` | the program ends without a close, or the tool ends it | 2 | no reset |
| `unload` | a program loads the driver, sets the time-out and closes its handle, and Windows unloads the driver | 2 | no reset; the driver is not in memory |
| `hang`, value 1 | the flush of C: | 7 | 60503 to 60561 ms |
| `hang`, value 2 | the flush of C:, in a loop | 2 | 60504 and 60520 ms |
| `armbusy` | the flush of C:; another program asks for the time-out and gets the error 170 | 2 | 60543 and 60589 ms |
| `runbusy` | the flush of C:; another program asks for the reset and gets the error 170 | 2 | 60529 and 60541 ms |
| `ownerclose` | a program sets the time-out, asks for the reset in a second thread and closes its handle 5 s later; the flush of C: waits | 2 | 60052 and 60063 ms after the start of the program |

"2" stands for 95 retail and 98 SE, "7" for the seven systems. With the value
1 the daemon answered during the wait and refused each further request of the
mode with `MCP9X_E_BUSY`.

So the handle that set the time-out is told apart from other handles, also
from a second handle of the same process: the driver compares the two fields of
the device control parameters that Windows passes with the call and with the
close message. The close of that handle cancels the time-out of the first
call, and no longer after the loop has started.

When Windows sets no time-out, the driver does not flush:

| Case | No time-out for | Systems | The reset after |
| :--- | :--- | :--- | :--- |
| `notimer`, unit 2 | C: and the units after it; the flush of C: would not return | 7 | 510 to 543 ms |
| `notimer`, unit 3 | D: and the units after it; the flush of D: would not return | 2 | 524 and 618 ms; the file on C: is whole |
| `noarm` | the first call | 2 | 502 and 528 ms: the thread of the daemon makes the second call at once, without the log and without the sleep that the debug build was asked for |

In the case `nopulse` the pulse resets nothing. On the seven systems no reset
came in 30 s, the daemon still answered, the log has the lines "reset: the
driver resets the machine" and "reset: the machine was not reset, error 31",
and the daemon accepted a second request of the mode.

### The protections and their controls

Each control build is the right build without the lines of one rule, and its
case was run on 95 retail and on 98 SE. "Detected" means that a reading of the
case was not as expected on both.

| Without | Case | Result |
| :--- | :--- | :--- |
| the time-out of a unit, value 1 and value 2 | `hang` | detected: no reset |
| the time-out of the first call | `first` | detected: no reset |
| the comparison of the handle at a close: any close cancels | `foreign`, `own` | detected: no reset |
| the cancel at the close of the handle | `closed`, `killed` | detected: a reset after 30014 to 30030 ms |
| the same | `unload` | not detected: the unload of the driver cancels too |
| the cancel at the close and at the unload | `unload` | detected: on 98 SE a reset after 30044 ms; on 95 retail the daemon answered nothing after the unload |
| the rule "no time-out, no flush", unit 2 and unit 3 | `notimer` | detected: no reset |
| the rule "no time-out of the first call, no log" | `noarm` | detected: no reset |
| the flush of the volumes | `plain` | detected: reset after 517 and 531 ms; the file on D: is not whole on the disk at the reset, and the next run of Windows does not have it |
| the close of the log before the second call | `plain` | detected: the log does not end with the line of the reset |
| the refusal of the first call during the reset | `armbusy` | detected: the call of the other program returns 0, and no reset comes |
| the refusal of a second reset call | `runbusy` | detected: reset after 68021 and 68051 ms |
| the rule that the time-out of the loop belongs to no handle | `ownerclose` | detected: no reset |
| the busy flag of the daemon | `hang`, value 1 | detected: none of 11 further requests gets `MCP9X_E_BUSY` |
| the check of the write class | `refused` | detected: status 0 and a reset after 528 and 550 ms |
| the check of the driver | `refused` | detected: status 0 |
| the check of the length | `refused` | detected: the answer is not `MCP9X_E_BAD_ARGS` |
| the log line and the busy flag after a reset that failed | `nopulse` | detected, each |
| the wait of 500 ms before the first call | `plain` | not detected: reset after 816 and 879 ms, all 14 readings as expected |
| the same, with `Sleep(0)` in its place and the test driver without a time-out for unit 2 | `delay` | detected: reset after 10 and 11 ms ("The wait before the first call") |

The case `plain` does not show the wait of 500 ms: without the wait the reset
still came 816 and 879 ms after the request, above the lower limit of the
reading (400 ms). The case `delay` shows it ("The wait before the first call").
The purpose of the wait is that the response reaches the client before the
machine is reset; on the bench the response arrived without it, in `plain` and
in `delay`. One rule has no test: the flag of `pulse.asm` for a time-out whose
callback runs between the service that sets it and the store of its handle. No
test of this series can place a time-out in those few instructions.

### The recovery ladder

The Phase 4 list of `PLAN.md` asks for the steps of section 6 in one run, on
95 retail and on 98 SE. Two cases of the tool run these steps.

In the case `aftersoft` the tool puts 23 characters of text into Notepad,
marks the text as changed, and sends a reset of the mode restart without
force. Two readings check this preparation. The other readings before the
hard reset are these:

* the daemon accepts the reset of the mode restart;
* 10 s later Windows still runs, and a second reset of the same kind gets
  `MCP9X_E_BUSY`;
* the process of Notepad has a dialog window that it did not have before the
  reset: Notepad asks whether to save the text.

The tool then writes the files and sends the hard reset as in `plain`, and it
takes the same readings.

The case `ladder` has one more step before the hard reset: `HANG16.EXE` takes
`Win16Mutex` while Notepad asks, the daemon reports the stall, and a reset of
the mode restart with force gets `MCP9X_E_UI_STALLED`.

| System | `aftersoft`: readings as expected, the reset after | `ladder`: readings as expected, the reset after |
| :--- | :--- | :--- |
| 95 retail | 19 of 19, 767 ms | 21 of 21, 809 ms |
| 98 SE | 19 of 19, 833 ms | 21 of 21, 863 ms |

Three control builds of the daemon were run on both systems:

| Build | Case | Result |
| :--- | :--- | :--- |
| the `hard-reset` thread waits until the soft reset has returned | `aftersoft` | detected on both: the daemon accepts the hard reset, and no reset comes in the 80 s that the tool waits |
| during a stall the `net` thread does not take the request of the mode `hard` itself: the request goes to `route()` like the other modes, and `route()` refuses a request for the `ui` worker during a stall | `stalled` | detected on both: the request gets `MCP9X_E_UI_STALLED` |
| the `reset` thread does the work of the hard reset: it waits for the event of the hard reset too and makes the two calls of the driver, and the `hard-reset` thread only sleeps | `plain` | passes on both: 14 of 14 readings as expected, the reset after 1107 and 1137 ms |
| the same | `aftersoft` | detected on both: the daemon accepts the hard reset, and no reset comes in the 80 s that the tool waits |
| the same | `ladder` | detected on both: the same |

The Phase 4 list of `PLAN.md` asks for a control build that hands the hard
reset to the `reset` thread. The third control build is that build (user
decision, 2026-12-25). Its `net` thread accepts the request as in the product,
and its `reset` thread makes the calls of the driver. A hard reset alone resets
the machine with it. After a soft reset that has not returned, the `reset`
thread stays in `ExitWindowsEx` while Notepad asks: the daemon answers the hard
reset with `MCP9X_OK`, and no reset comes, without `HANG16.EXE` and with it. In
these four runs the readings before the hard reset were as with the right
build. The first control build keeps the `hard-reset` thread and makes it wait
until a flag of the daemon shows that the soft reset has returned; it was run
before the third one was made, and it fails at the same reading. A build that
hands the hard reset to the `reset` thread and also checks the busy flag of the
soft reset for it would, by the code, answer the hard reset with
`MCP9X_E_BUSY`; no such build was made.

The runs of this section have the driver `0809aad6`, which also has the sector
writes, except the four runs of `ownerclose` and `notimer` in the table below;
the code of `reset.c` and of `pulse.asm` is the same as in the driver
`341b5b8c`, with which the runs of the earlier sections were made. Seven cases
of the earlier sections were run again with the source of the driver `0809aad6`
on the two systems, with every reading as expected. Five of them ran with the
driver `0809aad6` itself (`unload` with `Driver=0`, as before). `ownerclose`
and `notimer` ran with test builds of the same source that have the changes of
their cases (`4b3cb558` and `b02f643c`). Three first runs of `ownerclose`,
`unload` and `notimer` on 95 retail had the wrong build or the wrong
`MCP9X.INI`; they are not counted and not in the table:

| Case | 95 retail: the reset after | 98 SE: the reset after |
| :--- | :--- | :--- |
| `plain` | 1103 ms | 1060 ms |
| `stalled` | 822 ms | 825 ms |
| `first` | 30511 ms | 30498 ms |
| `foreign` | 30511 ms | 30496 ms |
| `ownerclose` | 60057 ms | 60071 ms |
| `notimer`, unit 2 | 513 ms | 530 ms |
| `unload` | no reset in 75 s | no reset in 75 s |

### The wait before the first call

The `hard-reset` thread waits 500 ms before its first call of the driver, so
that the `net` thread can send the response first. The case `delay` of the tool
tests this wait. It needs the test build of the driver that gets no time-out
for unit 2 (`MCP9X_VXD_NOTIMER_UNIT=2` with `MCP9X_VXD_HANG=1`, the driver
`b02f643c`, which the `notimer` runs of "The recovery ladder" had): that driver
resets without a flush of a volume, so the time from the request to the reset
is that of the daemon. The tool writes no file before the request. Its
readings:

* the response to the request arrives with the status `MCP9X_OK`;
* the reset comes 450 to 5000 ms after the request;
* on the disk at the reset the chain of the log is as long as its size needs,
  and the log ends with "reset: the driver resets the machine".

The lower limit of 450 ms is the user's (2026-12-25): the wait less 50 ms, to
allow for the clock of Windows 95, whose readings were multiples of 55 ms in
one measurement ("Phase 4, step 3", "The flush itself"). The case was run on 95
retail and on 98 SE with the daemon of the unchanged source and with a control
build that has `Sleep(0)` in place of the wait, both as debug builds:

| Daemon | 95 retail | 98 SE |
| :--- | :--- | :--- |
| the daemon of the unchanged source | 4 of 4 readings as expected; the reset after 509 ms | 4 of 4; 521 ms |
| control build with `Sleep(0)` | the reset after 10 ms, not as expected; the 3 other readings as expected | the reset after 11 ms, not as expected; the 3 others as expected |

The control build is detected by the time alone: its response arrived, and its
log was whole on the disk at the reset.

**Which programs were used for each reading.** The runs of the table had the
debug build of the daemon and a test build of the driver (`b02f643c`), which
makes no flush. The limit of 450 ms and its control with `Sleep(0)` were not
measured with the driver of the product. The case was run again with the
release build of the daemon and the same test driver: 4 of 4 readings as
expected, and the reset after 523 ms on 95 retail and after 540 ms on 98 SE.
With the release build of the control the reset came after 11 ms on both
systems, and the 3 other readings were as expected.

With the driver of the product (`0809aad6`) and the daemon of the unchanged
source, the case `plain` was run again on both systems. The reset came after
1107 and 1151 ms with the debug build of the daemon, and after 1114 and
1089 ms with the release build (95 retail, then 98 SE). That is 549 to 630 ms
later than with the test driver. Less the wait of 500 ms, these times are
still above 450 ms, so with the driver of the product a daemon without the
wait would pass the limit as well. These four runs show the three other
readings of the case `delay` with the driver of the product: the daemon
accepted the request with `MCP9X_OK`, the chain of the log was as long as its
size needs, and the last line of the log was on the disk at the reset (14 of
14 readings as expected in each run).

The wait is one statement of the `hard-reset` thread, `Sleep(DELAY_MS)` in
`src/daemon/hardreset.c`. It comes after the wait for the event of the thread
and before the first call of the driver, so every accepted request has it,
whatever the driver returns from that call. The first call sets the time-out
of 30 s and succeeds with the test driver as with the driver of the product;
the only time-out that the test driver does not get is the one for the flush
of a unit. The user accepted this two-part evidence on 2026-12-25, when the
runs with the debug build of the daemon had been made; the runs with the
release build were made after that.

### The log on a FAT16 volume after a reset by the time-out

On 95 OSR2 Polish, where C: is a FAT16 volume, the first run of `first` could
not read the log from the disk at the reset: `mtype` of mtools answered "Error
reading FAT". The chain of the log was whole. The fourth byte of both copies of
the FAT was 7Fh: Windows 95 OSR2 and later clear the highest bit of the second
FAT entry while the volume has data to write, and mtools refuses such a FAT16
volume. After the flush of the driver the bit was set (in `plain` on the same
guest the log was read); a reset by the time-out comes without a flush. The
tool now reads with `MTOOLS_SKIP_CHECK=1`. The repeat of the case had all 4
readings as expected. Not a finding about the driver or the daemon.

### The network card of the bench after a reset

After a reset the emulated network card of the bench can stay without
interrupts while Windows runs ("Phase 4: starts that stop at the logo, and
starts without the network"). The tool recognizes that state: no daemon listens
after the reset, the screen shows the desktop, and `tools/picstate.py` names
the interrupt line of the card "lost". It then prints a line "BENCH" and ends
with the exit status 4; after one cold start of the emulator `--resume MARK`
makes the checks of the next run of Windows. Such a run counts for the reset
and for the disk at the reset. Any other missing connection is a reading that
is not as expected. In the 131 runs of this series, in the 28 runs of "The
recovery ladder" and in the 6 runs of "The wait before the first call" the
state did not occur.

## Phase 4: sectors of physical disks, the writes (2026-12-25)

`PLAN.md` 4.2.4 has the rule for a write of a sector of a whole disk, and
`docs/PROTOCOL.md` has the commands `HW_DISK_LOCK`, `HW_DISK_WRITE` and
`HW_DISK_UNLOCK`. This chapter has the measurements behind the rule, and
the runs of the commands.

### What Windows does with a write of the driver

`WRPROBE.EXE` (`src/fixtures/wrprobe.c`) makes lock calls through VWIN32
and lets the driver write sectors, one step after the other.
`tools/wrprobe_run.py` runs it on a guest and reads the images of the disks
on the host while the emulator is held. The driver of these measurements
had no check of a lock.

The second disk of the guest has one FAT16 volume D: with a file of 64
sectors. The program reads the first sector of the file, so that Windows
has it in its cache, and writes 16 bytes into the second sector, which
Windows does not write to the disk at once. The driver then writes four
sectors: the first two of the file, a free sector of the volume, and sector
40, which is in front of the volume. After that, and after the unlock calls
of the case, the program reads the two sectors of the file, at once and 8 s
later.

| Lock calls before the writes | The driver's question about the disk lock | D: level, flags | The four writes | The disk afterwards | The file afterwards |
| :--- | :--- | :--- | :--- | :--- | :--- |
| none | not the owner | no lock | succeed | three sectors of the driver; the second sector of the file has the 16 bytes of the program | the old sectors |
| volume D:, level 0 | not the owner | 0, 00h | succeed | the four sectors of the driver | the old sectors |
| physical drive, level 0 | the owner | 0, 00h | succeed | the four sectors of the driver | the old sectors |
| volume D:, level 0, and a second call with the permission bit 2 | not the owner | 0, 04h | succeed | the four sectors of the driver | the sectors of the driver |
| physical drive, level 0, and a second call with the permission bit 2 | the owner | 0, 04h | succeed | the four sectors of the driver | the sectors of the driver |

The five rows were measured on each of the seven systems (95 retail, 95
OSR2, 95 OSR2 Polish, 98 (4.10.1998), 98 SE, 98 SE Polish and Me), and the
lines of WRPROBE and the images were the same on all of them.

Three things follow.

* In these runs Windows refused none of the writes that the driver issued
  to the second disk with interrupt 13h. The driver has to refuse by
  itself.
* Without a lock both dangers of 4.2.4 occurred in one run: a program read
  the old content of a written sector, and Windows wrote its changed copy
  of a sector over the sector that the driver had written.
* A level 0 lock alone does not make Windows discard its cached sectors:
  the program read the old content of the file after the unlock, at once
  and 8 s later. When the program had also made the second lock call, which
  the Win32 SDK has for formatting, it read what the disk holds as soon as
  both unlock calls had returned.

The "question about the disk lock" is the service `Query_PhysLock` of the
file system manager. It names the calling process as the owner only after
the lock of the physical drive. The first of the two unlock calls ends
that, although the volume stays at level 0 until the second call.

### More about the lock of a physical drive

| Case | What happened |
| :--- | :--- |
| the disk that Windows runs from | the lock call of the drive 80h and the level 0 lock of C: return the error 5 |
| a second disk with two volumes D: and E: | the lock covers both: each is at level 0, and with the second call each has the flags 04h |
| the same, while a program has a file open on E: | the lock call returns 5, and no volume is locked |
| a second process, while the first holds the lock with both calls | it is not the owner; it cannot open a file of D: (error 40); its lock calls for D: and for the drive return 5 |
| the process ends while it holds the lock | 6 s after its start another process finds no lock, reads the sector that the driver wrote, and gets the lock |
| a second disk without a partition table | both lock calls return 0, and the process is not named as the owner after either |

Each row was measured on each of the seven systems, with the same result on
each. The lines of WRPROBE differ in two places only: the flags byte of the
drive map is 00h on Windows Me and 03h on the other systems, and on the
disk without a partition table the last sector of the image returns the
error 27 on the three Windows 95 systems. The first row is from the driver
without a check, like the table above; the other rows are from runs with
the driver of the commit.

### The check of the driver

The driver refuses a write with the error 158 unless one of two things
holds (`disk_write()` in `src/vxd/disk.c`):

1. `Query_PhysLock` names the calling process as the owner of the lock of
   the physical drive.
2. Windows has no drive on the disk.

The check covers the disks 0 to 7. The driver refuses every write to a disk
with a higher number.

The second rule covers a disk without a partition table. Windows answers
both lock calls for such a disk with 0 and names no owner afterwards (the
last row of the table above), so the first rule would refuse every write to
it. The lock protects against two dangers: a program may read an old sector
from the cache, and Windows may write a cached sector over a written one.
Both need data of the disk in the cache of Windows. That Windows holds no
such data for a disk without a drive is a conclusion from the drive letters
and not a measurement of its cache. The second rule allows a write only
when Windows has no drive on the disk.

For the second rule the driver asks Windows about each of the 26 drive
letters with Get Drive Map Info (interrupt 21h, function 440Dh, minor code
6Fh). The driver issues this call in the system virtual machine, as it
issues its interrupt 13h. The disk counts as a disk without a drive only
when every answer is one of two (`geom_off_unit()` in `src/vxd/geom.c`):
the error 15, which Windows returns for a letter that is no drive, or a
structure of at least 4 bytes whose unit byte names another unit. Any other
answer, such as another error or a shorter structure, makes the driver
refuse.

**The answers to the driver and to a program.** The rule depends on the
driver getting the same answers as a program, and the DDK does not say so
for a call that a driver issues. The step `kmap` of WRPROBE makes the call
for each letter itself, through VWIN32, lets the driver make it
(`MCP9X_IOCTL_DRIVE_MAP`), and compares the two answers byte by byte. Three
disks were tried on each of the seven systems, 21 runs: in every run the
two answers were the same for all 26 letters.

| Second disk | Letters that have a drive, with the unit of each | Letters on the unit 81h |
| :--- | :--- | :--- |
| one volume | A: 00h, C: 80h, D: 81h, E: FFh | D |
| two volumes | A: 00h, C: 80h, D: 81h, E: 81h, F: FFh | D, E |
| no partition table | A: 00h, C: 80h, D: FFh | none |

For the other letters both answers were the error 15. The drive with the
unit FFh is the CD-ROM drive of the guest; its flags byte is 0Fh. The
driver takes FFh as another unit, like any number that is not that of the
disk.

No disk of the bench reaches two lines of `geom_off_unit()`: the line for
an error other than 15 and the line for a structure shorter than 4 bytes.
`make hosttest` has cases for them, and it was run on four copies of the
tree, each with one changed line:

| Changed line | `make hosttest` |
| :--- | :--- |
| every error counts as "no drive", unless AX still has the function number 440Dh | 3 checks failed |
| the length of the structure is not looked at | 2 checks failed |
| the unit is compared with another number | 1 check failed |
| the carry flag is not looked at | 4 checks failed |

### The commands against the images

`tools/diskwrite_run.py` runs `HW_DISK_LOCK`, `HW_DISK_WRITE` and
`HW_DISK_UNLOCK` through the daemon. After each write it reads the image of
the disk on the host while the emulator is held, and it reads the sectors
back through the daemon. A second program, WRPROBE, sends the writes of
"another process" directly to the driver.

**The second disk with the volume D:.** In the first record runs a run had
56 readings, and on each of the seven systems all of them were as expected.
The later runs have 91 readings ("The whole request against the size of the
disk" and the section after it).

| Step | Readings |
| :--- | :--- |
| before a lock | a write to disk 1 returns `E_DENIED`, and the image keeps the sector; the lock of disk 0, the disk that Windows runs from, returns `E_WIN32` 5, and a write to it returns `E_DENIED`; the lock of disk 2, which the machine does not have, returns `E_VXD` 20 |
| under the lock of disk 1 | a second lock call of the session returns `E_BUSY`; four writes succeed, are in the image and are read back: two sectors of a file, 130 sectors in a free part of the volume, sector 40 in front of the volume, the last sector that the driver addresses; a write past the end returns `E_VXD` 27 and changes nothing |
| another process, during the lock | the driver does not name it as the owner and refuses its write with 158; the image keeps the sector |
| after the unlock | a read of the file returns the two written sectors, at once and 8 s later; the image still has them 8 s later; the other sectors of the file are as before; a write returns `E_DENIED`; a second unlock returns `E_BAD_ARGS` |
| the two kinds of lock | while the session holds the volume lock of D:, the lock of disk 1 returns `E_BUSY`; while it holds the lock of disk 1, the volume lock of D: returns `E_BUSY` |
| the next session | it has no lock (a write returns `E_DENIED`), gets the lock, writes sector 40 and unlocks; the log of the daemon has the release of the lock that the session before it held, and no failed unlock call |
| at the end | disk 0 is unchanged at the sector that the tool tried to write |

**The second disk without a partition table.** In the first record runs a
run had 41 readings, and on each of the seven systems all of them were as
expected; the later runs have 43. The numbers of
Windows Me are from a second run, made after a fault of the tool was
corrected (see below).

| Step | Readings |
| :--- | :--- |
| before a lock call | no letter is on the unit 81h in the driver's answers; a write to disk 1 returns `E_DENIED`: the daemon requires the lock call for this disk too |
| after the lock call | a second lock call returns `E_BUSY`; four writes succeed, are in the image and are read back: sector 0, sector 40, 130 sectors in the middle of the disk, the last sector that the driver addresses; a write past the end returns `E_VXD` 27 |
| another process | the driver names no owner of a lock, and it makes the write of the other process: the image has its sector |
| after the unlock | a write returns `E_DENIED`; a second unlock returns `E_BAD_ARGS` |
| the next session | the readings are the same as with the volume |

**The size of the disk.** The image has 96768 sectors. The driver addresses
as many sectors as Windows reports for the disk, and it writes the sectors
after the geometry by their number (function 43h), as it reads them
(function 42h).

| System | Volume D:, addressed | Volume D:, in the geometry | No partition table, addressed | No partition table, in the geometry |
| :--- | ---: | ---: | ---: | ---: |
| 95 retail | 95760 | 95760 | 95760 | 95760 |
| 95 OSR2 | 96768 | 95760 | 94752 | 94752 |
| 95 OSR2 Polish | 96768 | 95760 | 94752 | 94752 |
| 98 (4.10.1998) | 96768 | 95760 | 96768 | 94752 |
| 98 SE | 96768 | 95760 | 96768 | 94752 |
| 98 SE Polish | 96768 | 95760 | 96768 | 94752 |
| Me | 96768 | 96768 | 96768 | 96768 |

The last sector that the driver addresses was written on every system. The
driver wrote it by its number where the geometry ends before that sector,
and by cylinder, head and sector elsewhere. Where the driver addresses
fewer sectors than the image has, it neither writes nor reads the sectors
after them ("Phase 4, step 6").

### The protections and their controls

Each rule of the driver and of the daemon was taken out of a copy of the
tree, one rule in each copy, and `tools/diskwrite_run.py` ran with that
build. The first copy is the exception: its driver refuses no write at all.
A control counts when the run fails at the readings of its rule and at no
other reading. Every control below met that, with the same readings on
every system on which it ran.

| Build without the rule | Readings not as expected | Systems |
| :--- | :--- | :--- |
| the driver refuses no write (`disk_write()` does not use the result of its check, so both rules are gone) | 2 of 56: during the lock of the daemon the driver makes the write of the other process, and the image has its sector | the seven systems |
| the driver takes every disk for a disk without a drive | the same 2 | the seven systems |
| the driver without the second rule, on the disk without a partition table | 19 of 41: every write returns `E_VXD` 158, and the readings that need a written sector fail with it | the seven systems |
| the daemon makes the first lock call only | 5 of 56: a read of the two sectors of the file returns their content from before the write, at once and 8 s after the unlock; so does a read of the first sector after the end of the session | the seven systems |
| the daemon does not ask the driver for the disk before the lock | 1 of 56: the lock of disk 2, which the machine does not have, returns OK | the seven systems |
| the daemon does not look at its record of the lock | with the volume, 4 of 56: four writes return `E_VXD` 158 in place of `E_DENIED` (the write before a lock, the write to disk 0, the write after the unlock and the write in the next session); without a partition table, 5 of 41: the writes before the lock call, after the unlock and in the next session return OK, and the image has the sector after the first two | 95 retail, 98 and 98 SE |
| the daemon does not end the lock with the session | 7 of 56: the next session gets `E_BUSY` for the lock and `E_DENIED` for its write, the file cannot be opened afterwards (`E_WIN32` 32), and the log has no release | 95 retail, 98 and 98 SE |
| the daemon gives a lock while the session holds a lock of the other kind | 2 of 56: the lock of disk 1 during the volume lock, and the lock of D: during the disk lock, reach Windows and return `E_WIN32` 5 in place of `E_BUSY` | 95 retail, 98 and 98 SE |

The sixth row shows that the refusal of the driver and the refusal of the
daemon do not depend on each other. On a disk with a volume the driver
refused every write without a lock that the daemon passed to it, and disk 0
stayed unchanged. On a disk without a partition table the record of the
daemon is the only refusal, as "Limits" says.

In these runs `tests/live/test_disk.py` had nine tests of the disk
commands, four of them for the three commands of this chapter; the tenth
test is described in "The whole request against the size of the disk".
With the right build all nine
passed on each of the seven systems. On Windows 98 the tests were also run
with four of the control builds. Two tests failed with the build that does
not look at the record of the lock. One test failed with each of the other
three: the build without the second lock call, the build that gives locks
of both kinds, and the build that does not ask the driver for the disk. The
other tests passed in each run.

These runs showed a fault of the tool. `tools/diskwrite_run.py` starts
WRPROBE more than once with the same output file, and it read the file at
once after a start. In one of the 14 runs of the right build, on Windows Me
with the disk without a partition table, it read the file that the start
before it had left, and three readings were not as expected. The tool now
deletes the file before each start. A run with every reading as expected
cannot have read an earlier file: the readings about the owner and about
the write need the lines of their own start. The run was made again with
the corrected tool, and all 41 readings were as expected.

### The whole request against the size of the disk

The driver checks the range of one call, and a call has at most 7 sectors.
The daemon passes a longer request to the driver in parts. The sections
above describe the first record runs, of the afternoon of 2026-12-25. Their
build had no other check of the range, so the parts of a request that were
on the disk were written before a later part returned the error 27; the
control build below shows this. In the build of the later runs the daemon
asks the driver for the size of the disk after its check of the lock and
before the first part, and it returns `E_VXD` 27 with 0 sectors written
when the request goes past that size. The bridge makes the same comparison
for a whole call of `hw_disk_write`, which can be several requests, before
it sends the first one.

`tools/diskwrite_run.py` has two readings for this in its step 2. A request
of 9 sectors that begins 8 sectors in front of the end of the disk is two
parts for the driver, and only its last sector is past the end. The request
returns `E_VXD` 27 with 0 sectors written, and the image keeps the
8 sectors. `tests/live/test_disk.py` has a tenth test, which sends such a
call through the tool and such a request to the daemon. With these two
readings and the 33 of the next section a run has 91 readings on the disk
with the volume D: and 43 on the disk without a partition table.

The runs were made again in the evening of 2026-12-25, from 21:58 on. As in
the first record runs, the daemon of every run is a debug build. In the
table and below, "the product" is the debug build of the daemon from the
unchanged tree, which has the comparison, with the driver of the product
(`0809aad6`). The two control builds of the daemon also ran with the driver
of the product: `c-norange` is the daemon without the comparison, and
`c-noformat` is the daemon without the second lock call, one of the
controls of the first record runs.

| Run | Readings | Result |
| :--- | :--- | :--- |
| the product, the volume D: as FAT16 | 91 | all as expected on each of the seven systems |
| the product, the volume D: as FAT32 | 91 | all as expected on each of the six systems that have FAT32 (all but Windows 95 retail) |
| the product, the disk without a partition table | 43 | all as expected on each of the seven systems |
| `c-norange`, the volume D: as FAT16 | 91 | 2 not as expected on each of the seven systems: the request returns `E_VXD` 27 with 7 sectors written, and the 8 sectors in front of the end are no longer as before |
| `c-noformat`, the volume D: as FAT16 | 91 | 18 not as expected on each of the seven systems: the 5 of the first record runs and 13 of the next section; none of them is a reading of a write |

One run has no reading and is not in the table: the first run of
`c-norange` on Windows Me got no session, because the daemon did not
respond to the hello of the tool's first connection within the 3 s of the
tool. For that start the log of the daemon has the start of the worker,
the load of the driver and the listening socket, and no line of a session
after them. The run was made again and is the one in the table. No other
output of the disk runs of this chapter has the message that this run
printed; its cause was not looked for.

The live tests were run with the three daemons on four systems: Windows
Me, Windows 98 SE, the Polish Windows 98 SE and Windows 95 retail. With the
product all ten tests passed. With `c-norange` the new test failed (the
response reported 7 sectors written), and with `c-noformat` the test that
reads the file after the unlock failed; the nine other tests passed in each
run.

### A directory sector and the FAT under the lock

Of a file, the first record runs wrote only two data sectors under the
lock. Step 7 of the tool writes sectors of two other kinds, which Windows
can also have in its cache: a sector of the root directory and a sector of
each FAT.

The tool writes a second file, `D:\WRMETA.DAT`, of 6 clusters and waits
until the image has its data, its directory entry and its chain in both
FATs. Windows then reads the file at its start and at its third cluster.
Just before the lock call, Windows gets a write of 16 bytes to the fourth
cluster and makes a new file, so that Windows may hold a changed data
sector and a new directory entry that it has not written; no reading shows
whether it does.
Under the lock the tool writes five sectors and compares each with the
image and with a read through the daemon:

* the directory sector, with the name `WRMOVED.DAT` in place of
  `WRMETA.DAT`;
* the sector of each FAT, with the second and the third cluster of the file
  in the other order;
* the first sector of the file and the first sector of its fourth cluster.

After the unlock the old name is not found, and a read under the new name
returns the two written sectors and the second and third cluster in the
order of the new chain. The tool makes these reads at once, and again after
Windows has made one more file on the volume and 8 s have passed. The image
then has the new name, the two files that Windows made, and the changed
chain in both FATs: Windows did not write an older copy of the directory
sector or of a FAT sector over the sectors of the tool. The step does not
compare the two data sectors with the image after the unlock; step 4 does
that for the clusters of the first file.

With the product all 33 readings of the step were as expected on FAT16 on
each of the seven systems, and on FAT32 on each of the six systems that
have it. With `c-noformat`, the daemon
without the second lock call, 13 of them were not: the old name was still
found (2 readings), the reads under the new name returned the error 2 (8),
and the image after the run had the old name (1) and the old chain in both
FATs (2). Windows had kept its copies of the directory sector and of the
FAT, and it wrote them over the sectors of the tool.

### The lock of the product, compared with two flags of the volume flush

Three ways to make Windows discard its cached copies of the sectors were
compared (user request, 2026-12-25): the lock of the product, and a single
lock call followed by `IFSMgr_VolFlush` with `VOL_DISCARD_CACHE` or with
`VOL_REMOUNT` before the unlock. **All four cases of this comparison ran
with a test build of the driver** (`f76da955`), which is the driver of the
product with one more call, the flush with a flag that the caller gives,
and with another number for one of its other calls. The source tree does
not have that call. In this comparison the test program WRPROBE made the
lock calls and sent the writes to the driver itself; the daemon took no
part in them. The driver of the product was measured with writes of the
same kinds in step 7 above, where the daemon makes the lock calls.

One run writes a file of 64 sectors, lets Windows read it, writes 16 bytes
to a data sector and makes a new file, which Windows may not have written
to the disk yet, takes the lock as the case prescribes, and then writes
through the driver: two data sectors of the file,
another name in its directory entry, and the entries of three clusters in
both FATs. After the unlock it reads the file under both names, lets
Windows make one more file, waits 8 s and reads again. A case passes when
every call returns 0, the old name is not found, the new name returns the
written sectors and the clusters in the new order both times, and the image
after the run has the new name, the two new files, the changed chain in
both FATs and the two written data sectors.

| Case | Lock and remedy | Result |
| :--- | :--- | :--- |
| `m-physfmt` | two lock calls, the second with the permission to format (the product) | passes |
| `m-disc1` | one lock call; `VOL_DISCARD_CACHE` before the unlock | passes; the flush returns 0 |
| `m-disc2` | one lock call; `VOL_REMOUNT` before the unlock | fails 13 readings; the flush returns 0 |
| `m-physical` | one lock call, nothing else (the control) | fails 13 readings |

The result was the same in all seven combinations that were run: Windows
98, Windows 95 OSR2 and Windows Me with FAT16 and with FAT32, and Windows
95 retail with FAT16. The two cases that fail, fail the same 13 readings:
a file can still be opened under the old name and returns the old sector,
the new name returns the error 2, and the image after the run has the old
name and the old chain.

The rule for the product was written before the runs: the product changes
only if its lock fails a reading. The lock with the permission to format
passed in
every run, so the product keeps it, and the driver has no flush with a
flag.

### A partition without a drive letter

The driver decides by the drive letters whether Windows has a drive on a
disk. On Windows 98 SE the second disk was replaced by an image with a
partition table and one partition of the type 83h, which Windows gives no
letter. The steps of the tool for a disk without a partition table were run
on it: all 43 readings were as expected. No letter was on the unit 81h in
the driver's answers, the lock call returned `OK`, the writes were made,
among them sector 0 with the partition table, and the driver made the write
of another process. Such a disk is written like a disk without a partition
table. This was tried on one system.

### Limits

* **The disk that Windows runs from cannot be written.** Windows refuses
  the level 0 lock of its drive and of the volume C: (error 5 on the seven
  systems), so `HW_DISK_WRITE` cannot write the partition table of that
  disk or the sectors in front of its first volume while Windows runs.
* **Any process can write a disk on which Windows has no drive.** The
  driver cannot tell the daemon from another program there: no process owns
  a lock. The daemon still answers `E_DENIED` to a session without a lock
  call, and that record of the daemon is the only refusal for such a disk
  (the sixth control above). A program that opens the driver itself, as
  WRPROBE does, writes the disk without any lock call before it.
* **The driver uses only the drive letters** to decide whether a disk has
  no drive. A disk with a partition table whose partitions Windows gives no
  letter, such as partitions of another system, is written like a disk
  without a partition table ("A partition without a drive letter").
* **The unit FFh** in an answer about a letter counts as another unit. On
  the bench it is the CD-ROM drive.
* **On a disk without a partition table** the driver addresses fewer
  sectors than the image has on the three Windows 95 systems (95760 and
  94752 of 96768 sectors): it addresses the sectors that Windows reports,
  and the sectors after them are neither read nor written. On these
  systems the number is that of the geometry of the BIOS (cylinders times
  heads times sectors in a track, function 08h of Int 13h), which leaves
  out the last cylinder on Windows 95 retail and the last two on the two
  Windows 95 OSR2 systems; a cylinder of the bench disk has 1008 sectors.
  This limit is accepted (user decision, 2026-12-25). Disks with a
  partition table are cut to the geometry in the same way on two systems,
  as "Phase 4, step 6" has it: each disk on Windows 95 retail, the disk
  with the volume D: among them (95760 of 96768 sectors), and the first
  disk on the English Windows 95 OSR2, which lacks 3024 sectors.
* **The lock covers the whole disk.** The driver does not look at the place
  of a write: under the lock every sector of the disk can be written,
  including the sectors of a volume, and a write that damages a file system
  is not refused.
* **A request that crosses the end of the disk** writes nothing. The
  daemon passes the sectors to the driver in parts of at most 7, and the
  driver checks only the range of the part that it gets. The daemon
  therefore compares the whole request with the size of the disk before
  the first part and answers `E_VXD` 27 with 0 sectors written. The build
  of the first record runs of 2026-12-25 had no such check: there the
  first parts of a
  request would have been written before a later part returned the
  error 27, and the only request of those runs that crossed the end had
  one part (2 sectors at the last sector).
* **A request that runs past its deadline** is answered with `E_TIMEOUT`
  while the `io` worker may still be writing a part; the worker stops
  before the next part. The client does not learn how many sectors were
  written and has to read the sectors back to find out. No run had such a
  request.
* **A refused unlock call** was not seen in the runs. According to the
  code, the record of the lock then stays with the session, which can send
  the unlock again; the daemon repeats the call by itself only after the
  session has ended. When the first of the two unlock calls had succeeded,
  the daemon refuses a write with `E_DENIED`.

## Phase 4: the runs before the exit (2026-12-25)

### A restart of step 9 that did not complete, and the record of the machine

`tools/install_check.py` was run on 2026-12-25 with the release daemon of
the Phase 4 build on guests without the driver. On the English Windows 98 SE
one run stopped in step 9, the restart of Windows through `SYS_RESET`: no
daemon answered in the 600 s after the request. The run had 76 checks, and
3 of them failed. They were the check of step 9, the line that the run
stopped, and the check of step 12, which twice found no Run dialog after
Win+R. The screen at step 12 and the screen before the emulator was stopped,
13 minutes after the request, showed "Windows is shutting down."

No other state of the machine was read. The guest was stopped and restored
to its saved state before the state of the emulated network card or of
Windows was looked at, so the run does not show whether this restart is of
the kind that item 24 of `PLAN.md`, section 10, describes. The same program
file passed the tool on Windows 95 retail (124 checks), and so did an
earlier build whose daemon source differs in comments only (124 checks). A
control build passed step 9 on the same Windows 98 SE guest about 10
minutes after the failed run had ended, and the repeat of the failed run
passed.

Since that day the tool records the machine when step 9 fails
(`Host.restart_dump()`), before it goes on to step 12. It records, in this
order:

1. the state of the emulated network card and of the interrupt controller,
   read from the memory of the emulator process (`tools/picstate.py`), in
   `step9-card.txt`;
2. the packet counters of the network devices on the host's side, read
   twice with 5 s between the readings, in `step9-netdev.txt`;
3. the screen, in `step9.png`, and what the emulator reports about the
   machine and about the screen;
4. three commands typed at Start > Run, which write to files in the
   directory of the test daemon on the guest's disk: `ipconfig /all`
   (`S9IPCFG.TXT`), `winipcfg /all /batch` (`S9WIPCFG.TXT`) and
   `netstat -an` (`S9NETST.TXT`);
5. the screen after the commands, in `step9-typed.png`.

The first two need no answer of the emulator. When no daemon has answered,
the tool sends nothing to the guest between the failed check and these two
parts. Each part runs on its own: a part that ends with an exception prints
"not recorded", and the next part runs; a command that fails leaves its
error text in the output of the tool or in the file of its part. The record
is no check and changes no count of the tool. The tool does not read the
three files; they are read from the image of the disk after the run.

The record was tried on guests that ran normally, by calling it directly:
on Windows Me in its first form and on Windows 98 SE in the form above. On
Windows 98 SE every part was recorded: the card was idle, the screen was
read as the desktop, and the three files had 1295, 1257 and 710 bytes, with
the address of the guest and the listening port 9800 of the daemon.

**Not shown:** the trials do not show what the record holds when a restart
hangs. In the run of
2026-12-25 Win+R opened no Run dialog, so the three typed commands would not
have run there; the card, the counters and the screens do not depend on the
guest.

## Phase 4: the exit runs on the seven systems (2026-12-26 and 2026-12-27)

On 2026-12-25 the user ordered, as a step of the exit of Phase 4, runs of
`tools/install_check.py` and of `tests/live` on the seven systems of the bench
in both profiles, and a run of 24 hours on each of Windows 95 retail and
Windows 98 SE. The systems are the six of the full test set (`PLAN.md`,
section 8) and the Polish Windows 95 OSR2. This chapter records these runs.

**The files.** The tree of commit `a8280d1` was built once, and the 13 host
gates passed on it. Every run used the files built in that tree: the release
build of the daemon (`3f1b248e`), the debug build (`9d78cd36`) and the driver
`MCP9X.VXD` (`0809aad6`). One file of the tree was replaced after the gates and
before the runs: `tools/install_check.py` was the file of commit `0bd3faa`,
whose step 3 waits at the "safe to turn off" screen ("The screens of a
shutdown"). No other file of the tree was changed.

**The runs with the debug build.** Each system had two runs, 14 in all. Each
run started the guest from its saved state and restored that state at its end.

* With the driver: the debug build of the daemon, `tests/guest/MCP9X.INI`
  (`Driver=1`) and the driver were put on the guest. `tests/live` ran in two
  calls of pytest, with a press of Shift before each ("The suspend of Windows
  95 retail during a run"). Before the first call and after the second one the
  hello of the daemon had `CAP_VXD_DYNAMIC`, the last line of the daemon's log
  about the driver was "driver: loaded by the daemon, interface 0x8751A325",
  and the file `MCP9X.VXD` in the directory of the daemon was equal to the file
  of the build.
* Without the driver: `tools/install_check.py` ran first, and it used the
  release build. Then the debug build was put on the guest without the driver,
  and `tests/live` ran in the same two calls. Before the first call and after
  the second one the hello had no `CAP_VXD_DYNAMIC`, and the last line of the
  log about the driver was "driver: none, MCP9X.INI does not have Driver=1".
  Between these two readings of the hello and of the log, the tests of
  `test_driver.py` put the driver on the guest, loaded it and then restored the
  files of the guest.

After the tests each run sent `SYS_HEALTH`, and each answer had no flag set.
`tests/live` has 367 tests:

| System | `tests/live` with the driver | `tools/install_check.py` | `tests/live` without the driver |
| :--- | :--- | :--- | :--- |
| Windows 95 retail | 351 passed, 16 skipped | 124 checks, 0 failed | 333 passed, 34 skipped |
| Windows 95 OSR2 | 351 passed, 16 skipped | 124 checks, 0 failed | 333 passed, 34 skipped |
| Windows 95 OSR2, Polish | 351 passed, 16 skipped | 124 checks, 0 failed | 333 passed, 34 skipped |
| Windows 98 | 359 passed, 8 skipped | 120 checks, 0 failed | 341 passed, 26 skipped |
| Windows 98 SE | 364 passed, 3 skipped | 120 checks, 0 failed | 346 passed, 21 skipped |
| Windows 98 SE, Polish | 364 passed, 3 skipped | 120 checks, 0 failed | 346 passed, 21 skipped |
| Windows Me | 363 passed, 4 skipped | 120 checks, 0 failed | 345 passed, 22 skipped |

No test failed and none ended with an error, and no run was repeated. The
expected numbers of passed and skipped tests of each run were written down
before the runs, and every run matched them.

**The skipped tests.** With the driver 3 tests were skipped on every system:
the long test of `test_com.py`, which needs `--long-tests`; a test of
`test_proc.py` that needs a daemon without the write class `procmem`; and the
test of `test_sys.py` which checks that a daemon without the driver refuses a
well-formed request for a hard reset. The last of the three is skipped because
a daemon with the driver would carry the request out. The other skips depend on
the system. On each of the three Windows 95 systems 13 more tests were skipped,
because four COM objects are not registered there. On Windows 98, 5 tests that
end a COM server process with `PROC_KILL` were skipped. On Windows Me 1 test
was skipped ("the id of File > New > Folder of Windows Me is not known").
Without the driver the test of the refused hard reset ran, and 19 tests that
need a daemon with the driver loaded were skipped: 10 of `test_disk.py`, 4 of
`test_ioseq.py` and 5 of `test_mem.py`. With the driver no test of these three
files was skipped.

**The restarts of Windows by the install tool.** Step 3 of
`tools/install_check.py` shuts Windows down and starts it again. On six systems
the shutdown command of the tool returned after 7 to 10 s with the "safe to
turn off" screen, and the tool reset the machine and continued 41 to 57 s after
the reset. Windows Me powered the machine off, and the tool started the
emulator and continued 47 s after that start. These times include the 20 s that
the tool waits after it has seen the desktop. Step 9 restarts Windows through
`SYS_RESET`. On the seven systems the daemon answered 22 to 40 s after the
request, so the record of the machine for a failed step 9 ("A restart of step 9
that did not complete, and the record of the machine") was not taken.

**The runs with the release build.** `tests/live` also ran against the release
build of the daemon, with the driver and without it: two more runs on each
system, with the same files. On five systems they were made on 2026-12-26,
after the 14 runs above. On Windows 95 retail and on Windows 98 SE they were
made on 2026-12-27, after the runs of 24 hours, which used these two guests.
Each of these runs put the release build on the guest instead of the debug
build, and it did not run the install tool. With the driver, a run started the
tests only when the hello had `CAP_HARD_RESET`, because the test of the refused
hard reset is skipped when the hello has that capability. In no run did the
hello have `CAP_DEBUG`.

| System | release build with the driver | release build without the driver |
| :--- | :--- | :--- |
| Windows 95 retail | 301 passed, 66 skipped | 283 passed, 84 skipped |
| Windows 95 OSR2 | 301 passed, 66 skipped | 283 passed, 84 skipped |
| Windows 95 OSR2, Polish | 301 passed, 66 skipped | 283 passed, 84 skipped |
| Windows 98 | 311 passed, 56 skipped | 293 passed, 74 skipped |
| Windows 98 SE | 314 passed, 53 skipped | 296 passed, 71 skipped |
| Windows 98 SE, Polish | 314 passed, 53 skipped | 296 passed, 71 skipped |
| Windows Me | 313 passed, 54 skipped | 295 passed, 72 skipped |

No test failed and none ended with an error, and `SYS_HEALTH` after the tests
had no flag set. The first of these runs, on the Polish Windows 98 SE with the
driver, was a trial, and its numbers of passed and skipped tests were not
predicted. The numbers of the other 13 runs were written down after the trial
and before those 13 runs, and the results of each of the 13 matched them. In
the runs with the release build 50 tests were skipped with "the daemon is not a
debug build (no CAP_DEBUG)": 7 of `test_com.py`, 21 of `test_driver.py`, 11 of
`test_jobs.py` and 11 of `test_sys.py`. On Windows 98 two of the 50 are also
among the 5 tests that are skipped on that system with either build. The other
skips are those of the runs with the debug build. With the driver no test of
`test_disk.py`, `test_ioseq.py` or `test_mem.py` was skipped. Without the
driver, the log of the daemon has no line "driver: loaded" in any run. The 21
skipped tests of `test_driver.py` are all the tests of that file, so the driver
was never loaded in the runs with the release build without the driver. In the
runs with the debug build without the driver, those tests loaded it.

**The runs of 24 hours.** `PLAN.md` names as a part of the exit of Phase 4 a
soak of 24 hours of repeated physical reads with no linear address growth. The
user set three conditions for that run on 2026-12-25 ("The memory criteria of
2026-12-25", "Controls of the conditions on a guest"): the window of the driver
has one address in all readings, the private pages of the two processes of the
daemon do not grow after the warm-up, and the locked pages outside the disk
cache grow by at most 16 pages more than in the `SYS_PING` run of 1.5 hours on
the same guest. In those `SYS_PING` runs of 1.5 hours the locked pages outside
the disk cache had grown by 17 pages on Windows 95 retail and by 91 pages on
Windows 98 SE, so the limits, which were written down before the runs, were 33
and 107 pages.

Each of the two runs started Windows once from the saved state, with the
release build of the daemon (`3f1b248e`) and the driver `0809aad6`.
`tools/memleak_run.py` sent the calls of the memory commands for 30 s as the
warm-up and then for 24 hours, and it took a reading every 15 minutes:
99 readings, of which 96 are after the base reading. Three of four calls read
RAM or ROM with random addresses and lengths; the others read memory of the
system, write the 16 bytes at 4F0h, or ask for device memory without the flag
that allows it, which the driver refuses. The runs ended on 2026-12-27 with
these results:

| | Windows 95 retail | Windows 98 SE |
| :--- | :--- | :--- |
| Messages in 24 hours | 16213768 | 17003339 |
| Bytes to the guest and from it | 557703680 and 68645335973 | 584867309 and 69362094667 |
| Slowest answer | 0.48 s | 0.51 s |
| Different addresses of the window in the 99 readings | 1 | 1 |
| Private pages of the two processes of the daemon, base reading to last | +0 and +0 | +0 and +0 |
| Locked pages outside the disk cache, base reading to last | +0 | +38 |
| Locked pages outside the disk cache, highest reading minus base reading | +1 | +41 |
| Limit for the growth of the locked pages outside the disk cache | +33 | +107 |

* The three conditions were met on both systems, and the tool got an answer to
  every message of both runs. Every reading of a run had the same address of
  the window. The two processes of the daemon had 699 and 1104 private pages on
  Windows 95 retail and 765 and 1188 on Windows 98 SE, at the base reading and
  at every later one; the runs of 1.5 hours had the same numbers.
* On Windows 95 retail the base reading had 504 locked pages outside the disk
  cache, and every later one had 504 or 505. On Windows 98 SE the base reading
  had 897 and the later ones had 910 to 938. The growth there was 31 pages
  after 6 hours, 27 after 12 hours, 29 after 18 hours and 38 at the end.
* On Windows 95 retail the run script pressed Shift every 150 s. Nothing shows
  that this system suspended: the slowest answer took 0.48 s, and each of the
  95 intervals of 15 minutes between two readings had 162943 to 173157
  messages.
* After the base reading, each reading except the last one came 902 s after the
  one before it, because the tool waits 15 minutes after a reading and a
  reading takes about 2 s. The last reading, at the end of the 24 hours, came
  717 s after the one before it. 902 s is 2 s more than the longest interval of
  the user's condition, which names a reading every 10 to 15 minutes.
* The picture that the run script took of the screen of Windows 98 SE at the
  end of the run is black, as were the pictures taken after each of the three
  runs of 1.5 hours on that guest. The daemon answered until the end of the
  run. Why the screen was black was not examined.

**A `SYS_PING` run of 24 hours.** On 2026-12-26 the user set a second limit for
Windows 98 SE, 16 pages more than the growth in a `SYS_PING` run of 24 hours.
The second limit was to apply if the 24-hour run with the calls on
Windows 98 SE exceeded the first limit. It has three provisos: the `SYS_PING`
run carries at least the volume of data of the run with the calls after a like
warm-up, the first two of the three conditions of 2026-12-25 are met, and the
readings show no steady linear rise of the locked pages of the run with the
calls above those of the `SYS_PING` run. The first limit was not exceeded, so
the second one was not needed. The `SYS_PING` run was made all the same, on the
Polish Windows 98 SE, with the same release build of the daemon and the same
driver. It started about 3.5 hours after the two runs above had started, and it
ended about 3.5 hours after they had ended. It repeatedly went through the
calls of the run of 1.5 hours with the calls on Windows 98 SE and sent one
`SYS_PING` for each call, with a payload as long as the longer of the request
and the response of that call. It sent 10832941 messages, 58 % of the number
that the tool had planned for 24 hours, and 44098751181 bytes in each
direction, which is 88.2 GB in both directions together, against 69.9 GB of the
24-hour run with the calls on Windows 98 SE. It sent fewer messages than that
run (17003339) and more bytes. The window of the driver had one address, the
private pages of the daemon did not change, and the locked pages outside the
disk cache grew by 103 pages (70 after 6 hours, 80 after 12 hours, 79 after
18 hours). The second limit would have been 119 pages. At the first reading
after the base reading, the locked pages outside the disk cache had grown by
1 page more in the run with the calls than in the `SYS_PING` run, and at each
of the 95 later readings by 19 to 66 pages less.

**The reset with `HANG16.EXE`.** The other part of the exit of Phase 4 in
`PLAN.md` is that, with `HANG16.EXE` holding `Win16Mutex`, the reset by the
driver restarts the machine. No test of `tests/live` sends a daemon with the
driver a request for a hard reset that it can accept, so the runs above do not
show this restart. The case `ladder` of `tools/hardreset_run.py` does
("Phase 4, step 7: the reset by the driver", "The recovery ladder"). Its runs
of 2026-12-25 with the unchanged source had the driver `0809aad6` and a debug
build of the daemon (`ab7c317c`) of an earlier state of the source. The code of
the daemon of the exit runs differs from that state in one file,
`src/daemon/hw_disk.c`, which got the range check of the disk writes; seven
other files of the daemon differ in comments only. On 2026-12-27 the case was
run with the files of the exit runs: the release build of the daemon
(`3f1b248e`), the driver `0809aad6`, and the tool and the fixtures of the tree
of commit `a8280d1`. Each run started Windows from the saved state:

| System | Readings as expected | Time from the request for the hard reset to the reset |
| :--- | :--- | ---: |
| Windows 95 retail | 21 of 21 | 688 ms |
| Windows 98 SE | 21 of 21 | 792 ms |

In both runs Notepad asked whether to save the text, a second soft reset got
`MCP9X_E_BUSY`, the daemon reported the stall while `HANG16.EXE` held
`Win16Mutex`, a soft reset during the stall got `MCP9X_E_UI_STALLED`, and the
daemon accepted the hard reset. The file of 4 MB that the tool had written to
each of the two disks was whole on the disk at the reset, the log of the daemon
ended with the line of the reset, and Windows started again. The runs of
2026-12-25 with the debug build had the reset after 809 ms on Windows 95 retail
and after 863 ms on Windows 98 SE. No control build was run with the files of
the exit runs; the controls of the recovery ladder are those of 2026-12-25.

**Not shown by these runs.** The install tool ran with the release build, and
only without the driver. The tests of `test_driver.py` and the other tests that
need the debug build ran against the debug build only. No test of `tests/live`
makes a hard reset. Of the cases of the reset in "Phase 4, step 7: the reset by
the driver", these runs covered only the case `ladder` with the files of the
exit runs. The case `plain` ran with them on Windows 98 SE on 2026-12-28 ("No
ScanDisk after the reset"). The runs of 24 hours were made on two of the seven
systems, and the `SYS_PING` run of 24 hours on a third one, the Polish Windows
98 SE, which runs the same version of Windows as one of the two, in another
language. No run of this chapter was made on a real machine. "Phase 4: the run
on a real machine with the driver" records the run of the release build of the
daemon and the driver on a real machine.

## Phase 4: the run on a real machine with the driver (2026-12-27 and 2026-12-28)

`PLAN.md` (section 8) asks for one real machine at each milestone, and the
second box of Milestone B names physical hardware. On 2026-12-27 and 2026-12-28
the daemon ran with the driver `MCP9X.VXD` on the machine of
"The run on a real machine". The procedure of the run takes the installation,
`tests/live`, the restart by `tools/restart_check.py` and `/uninstall` from
"A real machine" and adds the steps that need the driver. It leaves out three
parts of "A real machine": the restart from the Start menu, `/stop` followed by
a start without a switch, and the restart of Windows after `/uninstall`. It was
rehearsed on the Windows 98 SE guest of the bench before the run
("The rehearsal on the guest" below). Neither the procedure nor the data of the
run are in the repository. One person was at the machine during the steps 1 to
5 and during step 8. The person left a few minutes after step 6 had started.
Nobody was at the machine for the rest of step 6 and during step 7, which ended
with a shutdown.

**The decisions of the user for this run** (2026-12-27):

* `MCP9X.INI` of the machine has `Driver=1`, `Port=1` and `PhysMem=1`, and it
  does not turn on the write classes for sectors and for the memory of
  processes. No step sends the daemon a request that writes a sector or locks a
  volume or a disk.
* The procedure has no soak of 24 hours. It has one run of 1.5 hours with the
  calls of the memory commands. Two of the three conditions of 2026-12-25 judge
  it ("The memory criteria of 2026-12-25"): the window of the driver has one
  address in all readings, and the private pages of the two processes of the
  daemon do not grow after the base reading. The locked pages outside the disk
  cache are recorded and not judged, because the machine has no reference run.
* The reset with `HANG16.EXE` is made with the tools of the bridge.
  `tools/hardreset_run.py` needs a machine of the emulator.

**The files.** `MCP9X.EXE` (the release build, `3f1b248e`) and `MCP9X.VXD`
(`0809aad6`) were the files of the exit runs ("Phase 4: the exit runs on the
seven systems"). `tests/live` and `tools/memleak_run.py` ran from the tree of
commit `a8280d1`, as in those runs, and so did `tools/restart_check.py`. The
tool calls went through the bridge of commit `e713a94`, and at that commit the
sources of the bridge, the daemon and the driver are the same as at `a8280d1`.

| | |
| :--- | :--- |
| System | Windows 98 SE, 4.10.2222 A; the machine of "The run on a real machine" (Abit BE6-II, 256 MB) |
| Hard disk | one disk of 267369795 sectors, for which `hw_disk_info` reports LBA; the volumes `C:` to `F:` are on it, all FAT32, of 8, 16, 71.5 and 32 GB |
| Video card | a settings window of its driver on the screen had the title "NVIDIA GeForce4 MX 440 with AGP8X"; the video BIOS at C0000h begins `55aa74`, which gives it 59392 bytes |
| Keyboard and mouse | PS/2 |
| `C:\MSDOS.SYS` | `AutoScan=1`, no `BootWarn` line |
| Build | `MCP9X.EXE` with the checksum `3f1b248ebc5c2dd12a86003662376900270967d299d27e7b450f95f4c6feeab7` and `MCP9X.VXD` with `0809aad6426262b578fb31036e96725ff7dd021e86b40270874dc017523115cc`; the two installed files, read through the daemon, had these checksums |

| Step | Result |
| :--- | :--- |
| 1, the files of the package copied to `C:\MCP9X` and `/install` typed at the machine | the daemon answered, and the installed files had the checksums of the build |
| 2, the hello and the log after the first load of the driver on hardware | the hello had `CAP_VXD_DYNAMIC`, `CAP_HW_PHYSMEM`, `CAP_HW_DISK`, `CAP_HW_IO_SEQ` and `CAP_HARD_RESET`, and no `CAP_DEBUG`; the log had "driver: loaded by the daemon, interface 0x8751A325"; the directory of the daemon had no file `MCP9XVXD.TRY` |
| 3, the first readings through the driver: 3 bytes of device memory at C0000h, the list of the hard disks, sector 0 and sector 63 of the disk | no reading was refused. The first entry of the partition table starts at sector 63, and that sector was equal to sector 0 of `C:` |
| 4, `tests/live` | 304 passed, 2 failed, 61 skipped, in 252 s. The numbers written down before the run were 305, 1 and 61. The paragraphs below give the cause of each failure, a property of the machine |
| 5, the recovery ladder with `HANG16.EXE` and the hard reset | every reading was as written down before the step; the machine restarted, and the daemon of the next run of Windows answered 48.5 s after the request |
| 6, `tools/memleak_run.py` for 1.5 hours | one address of the window of the driver in the 12 readings; the private pages of the daemon +0 and +0; the locked pages outside the disk cache +22 |
| 7, the test files of the steps 5 and 6 deleted, then a shutdown through the daemon | the 7 files were deleted. `SYS_RESET` with the mode shutdown was accepted, and the person later found the machine switched off |
| 8, a cold start, `tools/restart_check.py`, `/uninstall` typed at the machine, ScanDisk | the tool ended with 0, "the daemon of a new run of Windows answers after 45.4 s". After `/uninstall` the port refused connections. ScanDisk for Windows found no error on the four volumes |

**The skipped tests.** 50 need the debug build, 1 needs `--long-tests`, and 1
is the test of the refused hard reset, which is skipped when the daemon has the
driver. 7 need the write class for sectors: 5 of `test_disk.py` and 2 of
`test_hw.py`. 2 of `test_disk.py` need a second hard disk. On the Windows 98 SE
guest the release build with the driver had 53 skipped tests: the first 52 of
these, and a test of `test_proc.py` that needs a daemon without the write class
for the memory of processes. That test ran on this machine.

**The two failed tests.** Each assumed, when it ran, a property of the guests
of the bench that this machine does not have, and neither was changed during
the run.

* `test_device_memory_is_read_only_with_device` of `test_mem.py` asserted that
  the device memory at C0000h begins `55aa40`, a video BIOS of 32768 bytes. The
  reading of step 3 had shown `55aa74`, and this failure was written down
  before the run. On 2026-12-29 the assertion was changed (user decision of
  that day): the test asserts that the memory begins `55aa` and that the next
  byte, the length of the BIOS in units of 512 bytes, is not 0. The changed
  test passed on the seven systems of the bench, on each with the release build
  of the daemon and the driver of this run. The video BIOS of each of those
  guests begins `55aa40`, so these runs do not show that the test passes for
  another length. On 2026-12-29 the changed test ran on this machine and passed
  ("The session of 2026-12-29").
* `test_explorer_shows_the_entries_that_fs_list_reports` of `test_scenarios.py`
  compares the entries of `FS_LIST` for `C:\MCP9X`, the directory of the daemon
  on this machine, with the entries of an Explorer window. It leaves out the
  files of the types `.sys`, `.dll`, `.vxd`, `.386` and `.drv`, which the
  Explorer does not show in its default view. The test failed with
  "assert ([], ['mcp9x.vxd']) == ([], [])": the Explorer showed the driver
  file. This failure was not predicted. On this machine the value `Hidden` of
  the key `Explorer\Advanced` under
  `HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion` is 1, the
  setting "Show all files" of the folder options. On 2026-12-23 the directory
  had no file of these types, so the test did not fail for this reason in the
  run of that day.

A control on 2026-12-28 ran this one test three times, and the three results
were written down before the first run. With the view as it was found, the test
failed with the same text. With "Do not show hidden or system files" (`Hidden`
then read 0) it passed. With "Show all files" set again (`Hidden` then read 1)
it failed with the same text. The view was changed with the tools of the
bridge: the keys Alt+V and O opened the dialog "Folder Options" of a folder
window, `ui_tab_select` showed the tab "View", `ui_treeview_select` and the
Space key chose the setting, and `ui_click` pressed OK.

**The tests that ran on hardware for the first time.** Among the 304 passed
tests are the port sequences of `test_ioseq.py`, the tests of `test_mem.py`
other than the one above, with the write of 16 bytes at 4F0h, and the tests of
`test_disk.py` that only read the disk: the comparison of the disk with the
volume `C:` ("63 of 63 places had data"), the last sector of the disk, and the
refusal of sector 2^28 - 1. After the run `SYS_HEALTH` had no flag set. The
supervisor had restarted the worker 3 times, as in the rehearsal on the guest;
some tests of `test_com.py` make the worker fail on purpose. The log had
4 lines "worker: start" since `/install`, each followed by the line of the
loaded driver.

**The reset with `HANG16.EXE`.** The readings are those of the case `ladder`
("Phase 4, step 7: the reset by the driver", "The recovery ladder"), made on
2026-12-27 with the tools `proc_exec`, `ui_type_text`, `ui_get_text`,
`sys_reset`, `sys_health` and `fs_write`:

* Notepad held 37 typed characters, and they were read back before the first
  request.
* A soft reset without `force` was accepted. 10 s later the daemon answered,
  and a box with the title "Notepad" was on the screen. A second soft reset got
  `MCP9X_E_BUSY`.
* 9 s after the start of `HANG16.EXE`, `SYS_HEALTH` reported the stall
  (`ui_stall_ms` 8610), and a soft reset got `MCP9X_E_UI_STALLED`.
* A file of 44 bytes was written to the directory of the daemon. The hard reset
  was accepted, and the tool returned `restarted: true` after 48.5 s.
* The daemon that answered then had counted no restart of its worker, and the
  file had its 44 bytes. The log had "reset: the driver resets the machine" as
  the last line of the run before the reset, and after it "worker: start" at
  the tick count 19150 and "driver: loaded by the daemon, interface 0x8751A325"
  at 19295.

So in this run the pulse of the keyboard controller reset the board while
`HANG16.EXE` held `Win16Mutex`. How long the driver took from the request to
the pulse was not measured: the host does not see the reset, and the person did
not time the screen. The first answer of the next run came at a tick count of
20597 or more, so the flush of the volumes, the reset and the start of the
machine up to the beginning of that count took at most 28 s together. On the
guests the reset came 688 ms and 792 ms after the request.

**No ScanDisk after the reset.** The person watched the screen at the start
after the reset: ScanDisk did not run, although `MSDOS.SYS` has `AutoScan=1`,
and `C:\SCANDISK.LOG` kept its date of 2026-12-23. This was not expected. In
the measurements of "The next start with `AutoScan=1`", ScanDisk ran at each of
the twelve starts of Windows 98 SE with `AutoScan=1` after a reset by the probe
driver (six in the runs for the record and six in the trials before them), and
in the two starts of the table there it repaired both test files; at the time
of the run `pkg/README.TXT` said of `AutoScan=1`: "ScanDisk then checks the
drives before Windows starts." In those measurements a test program had written
two files directly before the pulse or held them open. Here the daemon had
closed its log before it asked the driver to flush the volumes and to reset the
machine, the file of 44 bytes was written and closed, and the text of Notepad
was never saved; which files Windows itself had open was not read.

1 hour and 37 minutes after the reset, in the same run of Windows, entry 1 of
the first FAT of each volume was read with `hw_sector_read`. Bit 27 of that
entry is the mark of a volume that was closed cleanly.

| Volume | Entry 1 | Mark |
| :--- | :--- | :--- |
| `C:` | `07FFFFFF` | not closed cleanly |
| `D:` | `0FFFFFFF` | closed cleanly |
| `E:` | `0FFFFFFF` | closed cleanly |
| `F:` | `0FFFFFFF` | closed cleanly |

The sector of the disk that holds the entry of `C:`, read with `hw_disk_read`,
had the same bytes. So three of the four volumes of a running Windows 98 SE
carried the mark of a clean volume. The marks of the four volumes at the time
of the reset were not read.

The runs on the bench have readings of the mark at a reset. The run tools save
a copy of the disk at the reset, and `tools/fatstate.py` prints the mark of
each volume in it:

* On the Windows 98 SE guest the FAT32 volume `C:` and the FAT16 volume `D:`
  both carried the mark after the flush of the driver: in the cases `plain` and
  `stalled` ("The reset, and the disk at the reset") and in the case `ladder`,
  which was run with the `MCP9X.EXE` and the `MCP9X.VXD` of this chapter. After
  the reset of the control build without the flush of the volumes
  ("The protections and their controls") neither volume carried it.
* On the Polish Windows 95 OSR2 the FAT16 volume `C:` carried the mark after
  the flush of the driver ("The log on a FAT16 volume after a reset by the
  time-out").
* Of the twelve starts of the Windows 98 SE guest with `AutoScan=1` after a
  reset by the probe driver, neither volume carried the mark at the reset in
  ten, and in each of these ten the log of ScanDisk names `C:` and `D:`. In the
  other two, one of the runs for the record and one trial, `D:` carried the
  mark and `C:` did not, and the log names only `C:`. One start of
  Windows 95 OSR2 with the mark on `D:` and not on `C:` had the same result.

The list has no start of Windows 98 SE with `AutoScan=1` after a reset by
`MCP9X.VXD`. In a control on the Windows 98 SE guest on 2026-12-28, three such
starts were made, two with the driver of this chapter and one with a control
build of the driver. In each of its three runs the guest was started from its
saved state with `AutoScan=1` written into `C:\MSDOS.SYS`, and was reset once
by the driver with `tools/hardreset_run.py`. `C:\SCANDISK.LOG` was read from
the image of the disk before the start, from the copy of the disk at the reset
and from the image after the start that followed the reset. In the saved state
the log has 433 bytes and the date 2026-12-15.

| Daemon and driver | Case | `C:` and `D:` at the reset | `C:\SCANDISK.LOG` after the next start | Time from the reset until the daemon listened |
| :--- | :--- | :--- | :--- | :--- |
| the `MCP9X.EXE` and the `MCP9X.VXD` of this chapter | `ladder` | both carried the mark | the same 433 bytes | 31.5 s |
| the same two files | `plain` | both carried the mark | the same 433 bytes | 25.2 s |
| the control build without the flush of the volumes, with the debug build of the daemon | `plain` | neither carried the mark | 1394 bytes, dated 2026-12-28 | 79.0 s |

In the first two runs ScanDisk did not run. The log had the same bytes before
the start, at the reset and after the next start, `MSDOS.SYS` in the copy of
the disk at the reset had `AutoScan=1`, and the daemon of the next run of
Windows read both test files as they had been written. In the run of the
control build ScanDisk ran: the log got a part that names drive C and drive D,
and on `D:` ScanDisk reported one chain of 4,032 lost clusters and freed them.
In that run the tool reported the two failures that the table of
"The protections and their controls" in
"Phase 4, step 7: the reset by the driver" has for this control build: the test
file of `D:` was not whole on the disk at the reset, and the daemon of the next
run of Windows did not find it. The tool waits 5 s between two attempts to
reach the daemon, so each time in the table can be about 6 s more than the
daemon needed until it listened. The run of the same control build in the case
`plain` with `AutoScan=0` on 2026-12-25 had 26.2 s. Which part of the
difference ScanDisk took was not examined.

In these three starts and in the twelve of the list, the part that ScanDisk
added to its log at the start names every volume that did not carry the mark at
the reset and no volume that carried it. In the two starts in which every
volume carried the mark, nothing was added. So on the Windows 98 SE guest
ScanDisk did not run at the start after a reset by the driver at which every
volume carried the mark, and the quoted sentence of `pkg/README.TXT` did not
hold for such a reset. For the real machine it is an inference that the flush
of the driver left the mark on all four volumes and that ScanDisk therefore did
not run. The `C:\SCANDISK.LOG` of the real machine kept its date, as in the
first two runs of the control. The marks of its four volumes at the reset were
not read. In the control the test files had been written through the daemon,
which closes the file at the end of each write request, and the daemon had
closed its log before the reset. No start of this control had a file that a
test program held open; the second control, below, has such starts.

On 2026-12-28 the code that chooses the drives for ScanDisk was read in a
disassembly of two files of the Windows 98 SE guest, `IO.SYS` (222390 bytes,
SHA-256 `2db8f238…`) and `WIN.COM` (24791 bytes, SHA-256 `c4aeaf44…`). `IO.SYS`
stores the value of `AutoScan` in one byte of the DOS data, at offset 60h of
the list of lists that INT 21h AH=52h returns. `IO.SYS` sets bit 80h of that
byte for the value 0, bit 02h for the value 2 and neither bit for the value 1.
At offset 1474h of the file, `WIN.COM` has a routine that reads this byte. It
calls the routine from one place, in the code at its start; that code skips the
call when the character after the first `/` of the command line (after the
first `-` when the command line has no `/`) is `?`, or `m`, `w` or `z` in
either case, when INT 2Fh AX=1611h returns AX=0 and bit 80h of BL set, or when
INT 2Fh AX=160Ah returns AX=0. With bit 80h set the routine returns at once.
Otherwise it goes through the drives `C:` to `Z:`. It leaves out, among others,
a remote drive, a FAT12 volume, a redirected drive and a drive whose FAT sector
it cannot read; a removable drive is left out with one exception whose code was
not traced. From each of the other drives it reads one sector with INT 21h
AX=7305h, the first sector of the first FAT, and takes the highest byte of
entry 1. For a FAT32 volume with mirroring off whose active FAT is not the
first one, the code adds the offset of the active FAT to the sector number, but
the multiplication that computes this offset overwrites the register that holds
the drive number with 0; what the routine then does with such a drive was not
traced. The routine adds the drive to the command line of ScanDisk, which
begins with ` /CUSTOM /SIMPLEUI`, when the mark of a cleanly closed volume is
clear, or when the bit below the mark (bit 26 on FAT32, bit 14 on FAT16) is
clear. `tools/fatstate.py` prints the state of that bit as "no disk error" or
"DISK ERROR"; when a drive has it clear, the routine adds ` /SURFACE` after the
drives. When it has added no drive, the routine returns and starts no program.
When a drive lacks the mark, the routine starts `SCANDISK.ALT`, or
`SCANDISK.EXE` if `SCANDISK.ALT` is not found, and it prints no message and
waits for no key before that. When every drive that it added has the mark and
`AutoScan` is 1, the routine prints a message and sounds a beep before it
starts ScanDisk, and it waits for a key for about 30 s at most; with
`AutoScan=2` it does none of these. So the `WIN.COM` of the guest has the rule
that was observed at the starts, and it also covers a drive with the bit below
the mark clear. The three runs of the control did not have that case: in each
of them `tools/fatstate.py` printed "no disk error" for both volumes. Among the
things that were not read are what `SCANDISK.EXE` does with the drives on its
command line, which code of Windows sets and clears the two bits, and the
`IO.SYS` and the `WIN.COM` of the real machine, which were not compared with
the files of the guest. That the mark is set after the flush of the driver is
therefore known only from the readings of the mark.

A second control on the Windows 98 SE guest, on 2026-12-28 and 2026-12-29, made
starts with `AutoScan=1` after a reset by `MCP9X.VXD`, with test files that a
program had written and had either closed or kept open. It used the `MCP9X.EXE`
and the `MCP9X.VXD` of this chapter and the steps of the first control. Two
cases of `tools/hardreset_run.py` were written for it, `openfile` and
`closedfile`. In both, the tool writes a file `MCPFLUSH.DAT` of 79 sectors
(40448 bytes) to `C:` and to `D:` through the daemon and starts the fixture
`NETPROBE.EXE`. The tool then waits until Windows has run for 60 s; below,
"the wait" is this wait. After the wait `NETPROBE.EXE` opens both files and
appends 79 sectors to each with `WriteFile`. In the case `closedfile` it then
closes both files; in the case `openfile` it keeps them open. The tool asks for
the reset at once: in 27 of the 30 starts of this control the request was sent
10 to 17 ms after the start of the append, by the clock of the emulator. The
other three are the starts in which the request was sent 30 s after the append,
below. `NETPROBE.EXE` keeps two more files of `C:` open, which it opens at its
start: `WIN.INI` for reading, and `NETPROBE.LOG` in the temporary directory for
writing, with `CREATE_ALWAYS`. The saved state of the guest has `NETPROBE.LOG`,
with 0 bytes. With `--probe-log committed` the two cases make `NETPROBE.EXE`
write 1024 bytes to `NETPROBE.LOG` and call `FlushFileBuffers` for the handle
of that file before the wait. In 28 of the 30 starts a script of the bench also
read the copies of the disks at the reset for clusters that the FAT has in use
and that no directory entry reaches, and for files whose cluster chain is not
as long as their size needs. In 17 starts a script of the bench also listed the
directory `C:\WINDOWS\APPLOG` of the copy of `C:` at the reset. Each line of
the table is five starts: three with the file `tools/hardreset_run.py` of the
repository, one with a version that differs from that file in the description
at its head, and one with a version that also differs in texts that the tool
prints. Every start of a line had the readings of that line.

| `NETPROBE.LOG` | The two test files | `C:` at the reset | `D:` at the reset | Size of each test file in its directory entry at the reset | ScanDisk at the next start | Time from the reset until the daemon listened |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| written and flushed | closed | carried the mark | carried the mark | 80896 bytes | did not run: `C:\SCANDISK.LOG` kept its 433 bytes | 24.0 to 29.3 s |
| written and flushed | written and open | no mark | no mark | 40448 bytes | checked drive C and drive D | 30.8 to 35.3 s |
| not written | closed | no mark | carried the mark | 80896 bytes | checked drive C | 30.2 to 35.4 s, and 41.6 s in one start |
| not written | written and open | no mark | no mark | 40448 bytes | checked drive C and drive D | 30.8 to 35.1 s |

The starts of the first two lines differ only in what `NETPROBE.EXE` did with
the two test files after the append. With the files closed, both volumes
carried the mark at the reset, each directory entry had the size of both
writes, and ScanDisk did not run. In these starts `NETPROBE.LOG` was open,
written and flushed with `FlushFileBuffers`; its directory entry at the reset
had the 1024 bytes of the write and one cluster. So `C:` carried the mark
although a program had written, flushed and not closed a file on it. With the
test files open, neither volume carried the mark. All 79 appended sectors of
each file were on the disk, in the cluster chain of the file, and the directory
entry had the size of the first write: on `C:` the chain had 20 clusters where
that size needs 10, and on `D:` it had 79 where that size needs 40. At the next
start ScanDisk added a part for drive C and a part for drive D to its log. Each
part has the lines "Directory entry C:\MCPFLUSH.DAT had an incorrect
size." and "ScanDisk successfully corrected the directory entry.", with `D:` in
the part for drive D. Windows then started without a key press. The daemon of
that run of Windows read 80896 bytes from `D:\MCPFLUSH.DAT`, the size of the
two writes, and 81920 bytes from `C:\MCPFLUSH.DAT`, the length of its 20
clusters of 4096 bytes, which is 1024 bytes more than the two writes. In each
of the two files all 158 sectors of the two writes were at their place. At the
end of each file the daemon also accepted a write of 8 bytes and a write of
32768 bytes. The bench stops the emulator without a shutdown of Windows, and in
the image after the stop the two files have neither the size nor the clusters
of these four writes. Whether Windows would have written them to the disk later
was not measured. The starts of the fourth line had the same readings for the
test files as the starts of the second line.

In the starts of the third line `C:` did not carry the mark although the test
files were closed, and ScanDisk checked drive C and not drive D. In the copy of
`C:` at the reset every file had a chain as long as its size needs and no
cluster was lost. The directory entry of `NETPROBE.LOG` had 0 bytes, no cluster
and a time stamp of the day of the start; in the saved state its date is
2026-12-11. The starts of the third line differ from those of the first line
only in that `NETPROBE.EXE` neither wrote to `NETPROBE.LOG` nor called
`FlushFileBuffers` for its handle. So `C:` was most likely without the mark
because a program had opened a file on it with `CREATE_ALWAYS`, had not written
to that file and held it open. This is an inference from the five starts of
each of these two lines; a start in which `NETPROBE.EXE` closes that handle
without a write was not made. The control starts on the two guests, below, show
that the mark of `C:` depends on whether the file existed before `NETPROBE.EXE`
opened it. In the 15 starts of the table in which `C:` was without the mark,
the part of the log of ScanDisk for drive C has the lines "The free space was
being reported incorrectly." and "ScanDisk successfully fixed the free space
count."; in the starts of the third line that part names no other problem. The
count of free clusters in the FSInfo sector of `C:` differs from the count in
the FAT by 1026 clusters in the saved state of the guest and in the copy of
`C:` at the reset of all 30 starts, including the starts in which `C:` carried
the mark. What ScanDisk compares before it reports a wrong count of free space
was not read. The list above names twelve starts of the Windows 98 SE guest
after a reset by the probe driver. In all of them `C:` was without the mark at
the reset. Those starts ran `NETPROBE.EXE` too, and their tool has no step that
flushes the handle of `NETPROBE.LOG`. That this handle was the reason for the
missing mark in the two starts in which `D:` carried the mark is an inference;
in the other ten the test file on `C:` may have been the reason as well.

The times of the table are times of the clock of the host. The tool looks for
the port of the daemon in a loop that tries to connect with a time-out of 1 s,
waits 5 s and reads the screen of the emulator, so a time of the table can be
about 6 s longer than the daemon needed. In the start with 41.6 s the emulator
ran about 10 s behind the clock of the host: when the tool ended, the clock of
the emulator was 25.6 s ahead of the time of the tool's last line, and in the
other 29 starts of this control it was 34.3 to 36.5 s ahead. A second measure
does not depend on the step of that loop: the time from the reset to the moment
at which the tick count of the next run of Windows was 0. It is the time at
which the tool read that tick count, minus the time of the reset, minus the
tick count. It is a difference of two times of the clock of the host and of one
time of the guest, so it is right only as far as the emulator ran as fast as
the clock of the host. The tool printed the tick counts in 28 starts. Apart
from the start in which the emulator ran behind, the second measure was 8.7 to
9.0 s in the 6 starts in which ScanDisk did not run and 14.9 to 16.4 s in the
21 starts in which it ran.

In three starts the request was sent 30 s after the append: 30026 to 30040 ms
after its start, by the clock of the emulator. They were made with a control
copy of the tool that sleeps 30 s between the append and the request. In the
two starts of `openfile`, one with `--probe-log committed` and one without,
neither volume carried the mark, both directory entries had 40448 bytes, and
ScanDisk checked drive C and drive D and corrected both sizes. In the start of
`closedfile` with `--probe-log committed` both volumes carried the mark and
ScanDisk did not run. So each of the three starts with the control copy had the
readings of the line of the table with the same case and the same state of
`NETPROBE.LOG`, whose starts sent the request 10 to 17 ms after the start of
the append.

In seven more starts neither case had the wait. Two of them, one of
`closedfile` and one of `openfile`, used a version of the tool that is not in
the repository and whose cases have no wait. The other five were starts of
`closedfile` with a control copy of the tool without the wait, two of them with
`--probe-log committed`. In these seven starts the request was sent 27 to 29 s
after the start of Windows and less than 1 s after the start of `NETPROBE.EXE`.
`C:` was without the mark in all seven starts without the wait, including the
two starts with the test files closed and `NETPROBE.LOG` written and flushed.
`D:` carried the mark in the six starts of `closedfile` and not in the start of
`openfile`, and the sizes of the test files were those that the table gives for
the same case. In all seven ScanDisk reported for drive C
"There was one lost cluster." and "ScanDisk reclaimed the lost cluster as free
space."; in the start of `openfile` it also corrected the size of both test
files. In these seven starts the part of the log of ScanDisk for drive C has no
line about the count of free space, although the count in the FSInfo sector
differed from the count in the FAT by the same 1026 clusters. In the five
starts with the control copy the copy of `C:` at the reset was read: cluster
5983 was in use in the FAT as a chain of one cluster, and no directory entry
reached it. In one of the five the cluster begins with the lines `{`,
`o c15282c0 9600 "C:\MCP9X\NETPROBE.EXE"` and `R c15282c0 7200 a00`; in the
other four the lines are the same except for the number after `o` and after
`R`, which is one number in each start. 9600h is the size of `NETPROBE.EXE`.
Each of the 24 files with the extension `LGC` in `C:\WINDOWS\APPLOG` of the
saved state of the guest begins with `{` and a line of the form `o`, a number,
a size and the path of a program, and the saved state has no such file for
`NETPROBE.EXE`.

The directory `C:\WINDOWS\APPLOG` of the copy of `C:` at the reset was listed
in 17 starts. In the two of them without the wait, which were made with the
control copy, the directory had an entry `NETPROBE.~~C` with 0 bytes and no
first cluster; the saved state has no entry with that name. In the 15 starts
with the wait the directory had a deleted entry whose name ends in
`ETPROBE.~~C` and an entry `NETPROBE.LGC`, both with 1419 bytes and the first
cluster 5983, and no cluster was lost. So Windows writes the file for
`NETPROBE.EXE` under the name `NETPROBE.~~C` and later gives it the name
`NETPROBE.LGC`. In the 15 starts with the wait the reset came more than 30 s
after the start of the program, and the file had the second name. In the two
starts without the wait the reset came about 1 s after the start of the
program, before the change of name: the data of the file was in cluster 5983,
and its directory entry had neither the size nor the cluster. That is the state
of a file that is written and not closed. That this file is the reason why `C:`
was without the mark in the starts without the wait is an inference. Two of
those seven starts support it, the two with the test files closed and
`NETPROBE.LOG` written and flushed. In the other five, `NETPROBE.LOG` was open
and not written. Which program of Windows writes the files of
`C:\WINDOWS\APPLOG` was not read. In the 23 starts with the wait no cluster was
lost.

In five of the seven starts without the wait one reading of the tool was not as
expected: the tick count that the daemon of the next run of Windows reported
was not lower than the tick count before the reset. In four of the five the
tool printed the tick count after the restart and the tick count before the
reset, in ms: 28852 and 27191, 29410 and 27287, 29008 and 27079, 29078 and
27106. In the starts without the wait the reset came 27 to 29 s after the start
of Windows, and the tool read the tick count from the daemon of the next run
about 10 s after it had found the port of the daemon open. In the 20 starts of
the table the tick count after the restart was 25249 to 30551 ms, and the tick
count before the reset was 60096 to 60222 ms.

Four starts were made on the Windows 98 guest (4.10.1998) on 2026-12-29, one
for each line of the table, with the file `tools/hardreset_run.py` of the
repository, the same `MCP9X.EXE` and `MCP9X.VXD`, and `AutoScan=1`. Both
volumes of the saved state of that guest carry the mark, and the saved state
has no `NETPROBE.LOG` and no `C:\SCANDISK.LOG`. The starts of the first, second
and fourth line had the marks, the sizes and the checked drives that the table
gives for the Windows 98 SE guest. With the test files closed and
`NETPROBE.LOG` written and flushed, both volumes carried the mark, each
directory entry had 80896 bytes, and ScanDisk did not run. In the two starts
with the test files open, neither volume carried the mark, each directory entry
had 40448 bytes, and ScanDisk checked drive C and drive D and corrected both
sizes. The start of the third line differed from the third line of the table:
`C:` carried the mark, as `D:` did, and ScanDisk did not run. At the reset the
directory entry of `NETPROBE.LOG` had 0 bytes, no cluster and the time of the
start, as in the starts of the third line on the Windows 98 SE guest. The two
guests differ in the system and in the saved state: on the Windows 98 SE guest
`NETPROBE.LOG` exists with 0 bytes before `NETPROBE.EXE` opens it with
`CREATE_ALWAYS`, and on the Windows 98 guest that call creates the file. In the
two starts in which ScanDisk ran, its part for drive C has the two lines about
the free space, although the count in the FSInfo sector and the count in the
FAT agreed in the copy of `C:` at the reset.

Four control starts of `closedfile` without `--probe-log committed`, on
2026-12-29, tested separately the two differences between the guests: the
system, and whether `NETPROBE.LOG` exists in the saved state. Their tool was
the file `tools/hardreset_run.py` of the repository, and a script of the bench
changed the restored image of the guest before the start. In two control starts
on the Windows 98 SE guest the script deleted `NETPROBE.LOG` from the image, so
that the call with `CREATE_ALWAYS` created the file: `C:` carried the mark, as
`D:` did, and ScanDisk did not run. In two control starts on the Windows 98
guest the script put a `NETPROBE.LOG` of 0 bytes into the image, so that the
file existed before that call: `C:` was without the mark, `D:` carried the
mark, and ScanDisk checked drive C and named no problem. In all four control
starts the directory entry of `NETPROBE.LOG` at the reset had 0 bytes and no
cluster. So on both guests `C:` was without the mark when `NETPROBE.EXE` had
opened an existing file of 0 bytes with `CREATE_ALWAYS`, had not written to it
and held it open, and `C:` carried the mark when that call had created the
file.

In four more control starts of `closedfile`, two on each guest, the script of
the bench put a `NETPROBE.LOG` of 1024 bytes, which takes one cluster, into the
image before the start. In all four `C:` was without the mark, `D:` carried the
mark, and ScanDisk checked drive C. At the reset the directory entry of
`NETPROBE.LOG` had 0 bytes and no cluster. So `C:` was without the mark as well
when the existing file held data before that call. The part of the log of
ScanDisk for drive C has the two lines about the free space in the two starts
on the Windows 98 SE guest and names no problem in the two starts on the
Windows 98 guest. In the twelve starts of this paragraph and of the two
paragraphs before it, Windows started without a key press, no cluster was lost,
and the request was sent 10 to 13 ms after the start of the append.

In the 30 starts of the second control, as in the fifteen starts before it,
ScanDisk added a part to its log for every volume that did not carry the mark
at the reset and for no volume that carried it. This agrees with the rule read
in `WIN.COM`. No volume that carried the mark had a test file with a wrong
size. In the 28 starts in which the copies of the disks were read for lost
clusters and cluster chains, no volume that carried the mark had a lost cluster
or a file whose chain was not as long as its size needs. What these sentences
say about the parts of the log, the sizes of the test files, the lost clusters
and the chains is also true of the twelve starts of the three paragraphs above,
eight of them on the Windows 98 guest. The `WIN.COM` of that guest has the same
24791 bytes as the `WIN.COM` of the Windows 98 SE guest (equal SHA-256), so it
has the routine that was read there. Its `IO.SYS` (222390 bytes, SHA-256
`1c4b40d1…`) differs from the `IO.SYS` of the Windows 98 SE guest and was not
read. So on the Windows 98 SE guest and on the Windows 98 guest, after the
flush of the driver, a volume was without the mark when a program had a file on
it that the program had written and had neither flushed with `FlushFileBuffers`
nor closed. On both guests `C:` was also without the mark when a program had
opened an existing file on it with `CREATE_ALWAYS`, had not written to it and
held it open, whether the file had 0 bytes or 1024 bytes before that call; when
that call had created the file, `C:` carried the mark. Most likely a volume is
also without the mark when Windows itself has written a file on it and not
closed it. At the next start ScanDisk checked each volume without the mark and
corrected the size of each test file that had a wrong size; in the seven starts
without the wait it also freed one lost cluster on `C:`. In all 30 starts
Windows then started without a key press. `pkg/README.TXT` says that in tests
on Windows 98 and Windows 98 SE the flush of the driver left a drive marked as
closed unless a program had a file on it open for writing at the reset, that in
some of the tests a drive with such a file was not marked, and that ScanDisk
then checked it at the next start. In that text, "tests" means the starts in
which the driver flushed the volumes: those of the two controls and those that
the three paragraphs above report. In each of them, every volume without the
mark had a file on it that a test program held open for writing: a test file,
or on `C:` the log file of `NETPROBE.EXE`, which that program opens for writing
when it starts and does not close. In each of those starts in which the test
files were closed, `D:` carried the mark. In 24 of the 30 starts of the second
control at least one volume was without the mark after the flush. Each
combination of case, state of `NETPROBE.LOG` and wait that was run has one to
five starts on the Windows 98 SE guest and one or two starts on the Windows 98
guest, with test files of one size. The following were not measured: a file
written in another way than with `WriteFile` (a mapped file, a file of a 16-bit
program); a reset by `MCP9X.VXD` on a system other than Windows 98 SE and
Windows 98 while a program has a file that it has written and has neither
flushed nor closed; and the real machine. The probe driver made such resets on
four systems other than Windows 98 SE ("Phase 4, step 3: the flush before a
hard reset", "The next start with `AutoScan=1`").

ScanDisk for Windows, which the person ran on 2026-12-28 after `/uninstall`,
found no error on `C:`, `D:`, `E:` and `F:`. It was the first check of the
volumes after the reset. From revision 2.34 of `PLAN.md`, `pkg/README.TXT` says
that ScanDisk checks each drive that Windows had not marked as closed, and that
after a reset by the driver ScanDisk may not run at all.

**The run of 1.5 hours with the calls.** `tools/memleak_run.py` ran with
`--hours 1.5 --every 10 --soak 0` in the run of Windows that began with the
hard reset. It took three readings before the 1.5 hours, of which the third is
the base reading, eight during them and one at their end. It read RAM up to
10000000h.

| | The real machine |
| :--- | :--- |
| Messages in 1.5 hours | 3846667 |
| Bytes to the machine and from it | 132321245 and 15844251568 |
| Slowest answer | 6.58 s |
| Different addresses of the window of the driver in the 12 readings | 1 |
| Private pages of the two processes of the daemon, base reading to last | +0 and +0 |
| Locked pages outside the disk cache, base reading to last | +22 |
| Locked pages outside the disk cache, highest reading minus base reading | +48 |

* The two conditions of the run were met. The window of the driver was at
  D6DD6000 in every reading, and the two processes of the daemon had 765 and
  1188 private pages in every reading, the same numbers as on the Windows 98 SE
  guest.
* The tool ended with the status 1 and "VERDICT: NOT AS EXPECTED: locked
  outside the disk cache". Without a reference run the tool allows a growth of
  16 pages of the locked pages outside the disk cache, and the growth was
  22 pages. This count was not a condition of this run. The readings were
  4035 pages at the base reading, then 4039, 4034, 4066, 4083, 4083, 4074, 4062
  and 4081, and 4057 at the end. In the runs of 1.5 hours on the Windows 98 SE
  guest the same count grew by 55 pages with the calls, by 91 pages with
  `SYS_PING` and by 47 pages with `TCPPEER.EXE`.
* The probe driver of the tool, `MCPPROBE.VXD`, was loaded and unloaded beside
  `MCP9X.VXD` at each of the 12 readings.
* The reservation of the probe driver was at D7233000 in the first reading and
  at D7633000 in the other 11. Its address is not a condition
  ("The memory criteria of 2026-12-25").
* The tool makes its calls from a fixed seed and saves the lengths of every
  request and answer. After the run the calls were generated again and compared
  with the saved lengths. All 3846667 records matched.

Five things in the counts of the calls and of the pages have no explanation:

* **131 reads of RAM were refused with 487.** The tool does not expect these
  refusals; it counts them and goes on. Each of the 131 reads includes one of
  four physical pages, 575h, 4657h, 8657h and C657h. No read that included one
  of these pages returned data, and every other page from 110h to FFFFh was
  read at least once. The driver refuses a page from 110000h on that the memory
  manager of Windows does not use as RAM (`docs/PROTOCOL.md`). If the refusals
  came from that rule, the memory manager did not report these four pages as
  RAM. This was not read during the run: the daemon had been uninstalled when
  the refused reads were matched to their pages. On 2026-12-29 the four pages
  were read in another run of Windows ("The session of 2026-12-29"). In the
  rehearsal on the guest 13 of 50269 calls were refused in the same way.
* **One answer took 6.58 s.** The request was sent 1681 s after the start of
  the calls. The slowest answers of the two intervals of 10 minutes before it
  took 0.38 s and 0.41 s. The tool prints the slowest answer since the start of
  the calls, so for the later intervals it is known only that none of their
  answers took longer than 6.58 s. The client waits 6.0 s for an answer (the
  5 s of the daemon's deadline and a margin of 1 s) and then asks the daemon
  for its tick count. By that rule the client sent the question before this
  answer came; the output of the tool does not record it. One thread of the
  daemon answers the memory commands and that question (`dispatch` in
  `src/daemon/net.c`), so an answer that the daemon delays also delays the
  answer to the question. The client gives the request up when neither answer
  has arrived 1 s after the question, and the tool then ends with the status 4.
  If the delay was in the daemon, this answer came about 0.4 s before that
  limit. Whether the 6.58 s passed in the daemon, on the network or on the host
  was not recorded. The log of the daemon has no line between the opening of
  the session of the tool and the opening of the next session, which was after
  the run, and the worker was not restarted. In the runs of 24 hours on the
  guests the slowest answers took 0.48 s and 0.51 s.
* **The intervals of 10 minutes had three levels of traffic:** 325104 to
  347462 messages in five intervals, 415497 and 430750 in two, and 662475 and
  650928 in two. The tool chooses the calls in the same way in every interval.
  What else used the host or the network during the run was not recorded.
* **The free pages fell in one step.** `cpgFree` was 54107 to 54171 pages in
  the readings 3 to 5 and 53645 to 53665 in the readings 6 to 12. The fall of
  509 pages happened between the readings 5 and 6, in the interval that had the
  answer of 6.58 s. In that interval `cpgCommit`, `cpgLocked` and `cpgOther`
  rose by 26, 32 and 37 pages, and `cpgDiskcache` did not change.
* **`cpgCommit` fell by 159 pages** between the base reading and the next one
  and was 15788 to 15831 pages from then on. For the change from the base
  reading to the last one, the tool prints -141 pages.

**The closings of Windows with the driver loaded.** The shutdown through the
daemon in step 7 was the first closing of Windows on this machine with the
driver loaded. It closed the run of Windows that had begun with the hard reset
of step 5 and in which the probe driver had been loaded and unloaded 12 times.
The request was accepted. 63 s later the machine did not respond, and the
person found it switched off on 2026-12-28. The cold start that followed showed
no ScanDisk and no startup menu, and Windows started the daemon, which loaded
the driver. `tools/restart_check.py` then restarted Windows without `force`,
with the person at the screen: "the daemon of a new run of Windows answers
after 45.4 s". The driver was loaded again after it. Asked on 2026-12-28 what
the screen had shown during this restart, the person answered that it had shown
the usual closing and start of Windows. Both closings completed. Two closings
are too few to exclude a rare hang.

**`/uninstall` started through the daemon.** For the control of the Explorer
view the person installed the daemon again. After the control, `proc_exec`
started `C:\MCP9X\MCP9X.EXE /uninstall`. The connection ended before the answer
of the call came, and 8 s and 27 s later the port refused connections. The
error text of the bridge for a connection that ends in a call says "The daemon
restarts its worker in about a second", which is not true of this case.
`tools/install_check.py`, the tool of the bench for `/uninstall`, types the
command at Start > Run, so its runs do not cover a start of `/uninstall`
through the daemon. On 2026-12-29 `/uninstall` was started through the daemon
again, and the person read the message on the screen
("The session of 2026-12-29").

**Input that repeated.** At about 21:33 on 2026-12-27, 8 minutes after
`/install` and 4 minutes after the readings of step 3, the person could not use
the desktop: a closed "My Computer" opened again, and a context menu closed as
soon as it opened. `SYS_HEALTH` had no flag set. The fault ended when the
person pressed and released Enter, Esc, both Ctrl keys, Alt, Shift and the
Windows key, which suggests that a key was repeating or was held as pressed.
Where that state came from is not known. The bridge had sent no request that
makes input, activates a window or starts a program. The driver writes to the
keyboard controller only for the pulse of the hard reset. A key release that
Windows lost while the driver ran interrupt 13h in step 3 is not excluded. A
trial followed: the person typed text and rows of digits into Notepad while a
client sent one request after the other for 20 s. No digit was missing or
doubled in the 63 characters that the person typed during 10640 requests
`HW_DISK_READ`, or in the 28 typed during 14023 requests `HW_DISK_INFO`. The
person typed less than the trial had planned, so a rare loss of a key event is
not excluded.

**Also seen on this machine.**

* `fs_drives` gave 2096832 KB as the size and as the free space of each of the
  four volumes. `src/daemon/fs.c` calls `GetDiskFreeSpaceA`, which reports at
  most 2 GB on Windows 95 OSR2 and Windows 98. The description of the tool does
  not say so.
* The log of the daemon has one stall of the desktop of 1.4 s on 2026-12-27
  while the bridge sent no request. By the clocks of the host and of the
  machine, the DHCP lease of the machine was due for renewal within a few
  seconds of the stall. That a renewal was sent then was not checked.

**The session of 2026-12-29.** On 2026-12-29, together with the change of the
video BIOS test, the user decided three steps on this machine, to be made after
that change: the changed test, reads of the four refused pages without and with
the device flag, and `/uninstall` through the daemon with the message read from
the screen. For the pages the user set a rule before the session. If all four
were refused, no scan was needed. If one of the four was not refused, the
installed RAM was to be read without the device flag to find the pages that the
driver refused in the run of Windows of the session, and at most 16 such pages
with RAM on both sides were to be read with the flag. The person switched the
machine on and ran `C:\MCP9X\MCP9X.EXE /install`; the directory had the files
that the run had left there. `fs_download` copied the two installed files to
the host: they have the checksums of the files of the run (`3f1b248e`,
`0809aad6`). The log of the daemon has the line "driver: loaded by the daemon,
interface 0x8751A325" for this start. `sys_info` named the write classes for
ports, for physical memory and the general one, and no class for sectors.
`sys_health` reported the state `ok` before the steps and after the reads.

* **The changed test passed.** `test_device_memory_is_read_only_with_device`
  was run by itself, from the tree of the runs on the seven systems, and
  passed, with 7 tool calls of which the daemon refused 4, as on each guest.
  The video BIOS of this machine begins `55aa74`. The test also reads
  4096 bytes at A0000h with the device flag. In the run of 2026-12-27 it had
  failed before that read, and no other test of `tests/live` reads with the
  flag. The other tests of `tests/live` were not run again.
* **The four pages were refused again, and with the device flag each of them
  was read.** A script of the bench read 16 bytes at the start of each of the
  pages 575h, 4657h, 8657h and C657h and of the page before and the page after
  each, without the device flag. Each of the four pages was refused with 487,
  and each of the eight other pages returned its bytes. So the same four pages
  are refused in two runs of Windows on this machine, between which the machine
  was switched off. By the rule of the driver (`docs/PROTOCOL.md`) the refusal
  of a page from 110h on means that the memory manager of Windows did not
  report the page as RAM. With the device flag each of the four pages returned
  4096 bytes, and a second read 2 s later returned the same bytes. The page
  575h holds data: 2786 of its bytes are 00h, 71 are FFh, and 203 different
  byte values occur. The pages 4657h, 8657h and C657h hold 4096 bytes 00h each.
  The bytes are not in the repository. All four pages were refused, so by the
  rule of the user no scan was made. What uses the four pages was not read.
* **The script on the guest.** Before the session an earlier version of the
  script ran on the Windows 98 SE guest (64 MB) with the two files of the run.
  Its scan of the pages 110h to 3FFFh without the flag took 67 s and found 13
  refused pages: 135h, 138h, 143h to 14Bh, 5EFh and 6D5h. The four of them that
  have a readable page on both sides were read with the flag: each holds data,
  none is all 00h or all FFh, and each was the same in two reads 2 s apart. In
  a second run of Windows on the guest, started from the same saved disk image,
  the version of the session read the pages 135h and 5EFh: they were refused
  again and held the same bytes. That version made no scan on the guest. By the
  same rule of the driver, Windows on the guest does not report some pages
  below the end of the RAM as RAM either, and what uses them was not read.
* **`/uninstall` through the daemon.** `proc_exec` started
  `C:\MCP9X\MCP9X.EXE /uninstall`. The connection ended before the answer of
  the call came. The bridge gave the same error text as at the first
  `/uninstall` through the daemon, and the port refused connections 8 s and
  27 s after the request. The person read the message on the screen and typed
  it for the record: "MCP9X is stopped and will not start with Windows". But
  for the full stop at its end, it is the text that the daemon shows when
  `/uninstall` has stopped it.

**The rehearsal on the guest.** On 2026-12-27, before the run, the steps 2 to
6, the deletion of the test files in step 7 and the restart of step 8 were made
on the Windows 98 SE guest with the same two files and the same settings of
`MCP9X.INI`. `tools/deploy.py` put the files on the guest in place of a typed
`/install`, and `/uninstall` and ScanDisk were not rehearsed. Step 4 had 308
passed and 59 skipped tests; the guest has a second hard disk. The hard reset
of step 5 returned after 25.4 s, and step 6, shortened to about 4 minutes,
ended with "VERDICT: as expected". In step 8 `tools/restart_check.py` ended
with "no daemon answered at the end of the 180 s", and the screen was the one
that Windows shows while it shuts down. The state of the processor was not
read, so this hang is not identified as the one of "A restart of Windows 98 SE
after which the machine did not start". Three more restarts through the daemon
with the driver loaded completed, after 29.4 s, 27.8 s and 27.9 s: one on a
guest that had just started, and two after the steps 5 and 6 and the deletion
of the test files in step 7. So one restart of four hung on the guest, and its
cause is not known.

**A series of 30 restarts on the guest.** On 2026-12-29 the Windows 98 SE guest
was restarted 30 times with the two files of this run and the driver loaded.
The guest was started four times from its saved image: at the beginning and
after each restart that did not complete. After the daemon of a new run of
Windows had answered, the script waited 15 s and read `sys_info`, and then
`tools/restart_check.py` requested the next restart with `SYS_RESET` without
`force`; it waited up to 150 s for the daemon of the next run. Before each
request the hello of the daemon had `CAP_HARD_RESET`. In 27 restarts the daemon
of the next run answered, after 26.2 to 35.8 s. In the 7th, the 18th and the
28th no daemon answered, and the screen stayed at the picture that Windows
shows while it shuts down. The picture saved after each of the three has the
same bytes as the picture saved after the hung restart of the rehearsal. The
emulator counts the resets of the processor. In each of the 30 restarts it
counted the reset that Windows asks the keyboard controller for. In the
27 restarts that completed it also counted the second reset, which the BIOS
makes, and in the other 3 it did not. In these 3 the state of the processor was
read before the emulator was ended. In the 7th and the 28th it is the state of
"A restart of Windows 98 SE after which the machine did not start": the handler
of the invalid-opcode fault returns to F000:3B8F, `EBX` is 1 and `EDX` is 543h.
In the 18th it is another state: the handler returns to F000:205A, and the
registers do not have the values of a reset. Where the processor went on after
the reset in that restart was not found, so that restart is not shown to be of
the kind described there. In all 3 the processor was in real mode in the
segment F000h and ran the handler of that fault again and again. 3 hung
restarts of 30 are compatible with the 6 of 110 of the two series without the
driver (Fisher's exact test, two-sided: p = 0.40). The two counts were not made
in the same way: in those series each restart followed a hard reset of the
emulator and a wait for a tick count of 90 s, half of the 110 restarts were
asked for at the keyboard and not through the daemon, and half were forced; in
this series the script waited 15 s after the daemon of the new run of Windows
had answered, and only the first restart after each of the four starts of the
guest followed a start of the emulator. The series does not show whether a
state like that of the 18th restart occurs without the driver: in each of the
ten states that were read after hung restarts without the driver the processor
faulted at F000:3B8F, as in the 7th and the 28th restart. The state of the
processor in the hung restart of the rehearsal was not read, so it is not known
whether that restart was of the same kind as one of these three.

**What the run shows and what it does not.** It is one run on one machine with
Windows 98 SE, the machine of 2026-12-23. On this machine the driver loaded at
each start of the worker; the commands for physical memory, port sequences and
reads of disk sectors passed their tests; the reset by the driver restarted the
machine while `HANG16.EXE` held `Win16Mutex`; and in 1.5 hours of calls the
window of the driver kept its address and the private pages of the daemon did
not grow. The run does not show these things:

* A soak of 24 hours on hardware. The run with the calls lasted 1.5 hours, and
  its locked pages have no reference run. The line "Exit" of Phase 4 in
  `PLAN.md` asks for the soak on the emulator images and for the run of
  1.5 hours on physical hardware (user decisions, 2026-12-27 and 2026-12-29).
* A write of a sector or a lock of a volume or a disk on hardware: the write
  class for sectors was off.
* The 50 tests that need the debug build, among them every test of
  `test_driver.py`, did not run on this machine, and neither did
  `tools/install_check.py`.
* The reset on another board. One board with one keyboard controller was reset,
  once.
* The three parts of "A real machine" that the procedure leaves out.
* A hard reset during writes on hardware.
* Which marks the volumes of the real machine carried at its reset. On the
  guest, ScanDisk did not run after a reset at which both volumes carried the
  mark ("No ScanDisk after the reset").
* What uses the four pages that the driver refuses without the device flag. In
  the session of 2026-12-29 they were read with the flag, and what uses them
  was not determined.
* The cause of the input that repeated, of the answer of 6.58 s and of the
  levels of traffic.
* A run of the whole of `tests/live` with the driver on this machine without a
  failed test. Each of the two failed tests passed there afterwards in a run of
  its own: the Explorer test, which was not changed, in the control of
  2026-12-28 with the view "Do not show hidden or system files", and the
  changed test of `test_mem.py` on 2026-12-29. With the driver loaded,
  `tests/live` as a whole ran once there, on 2026-12-27.

## After Phase 4: the time stamps of `MCP9X.EXE` (2026-12-30)

### What differs between two builds

Up to commit `408d98d`, each link of `MCP9X.EXE` gave a file with a different
checksum. The builds compared here have eight time stamp fields of four bytes,
and seven of them held a time. `wlink` writes the time of the link into
`IMAGE_FILE_HEADER.TimeDateStamp` and into the `TimeDateStamp` of each of the
five tables of the resource directory. The resource compiler writes the time of
its run into `dwFileDateLS` of the `VS_FIXEDFILEINFO` of the version resource:
the files `obj/rel/mcp9x.res` of two builds held different values there. The
eighth field, `dwFileDateMS`, was zero in every build that was read, and so was
`IMAGE_OPTIONAL_HEADER.CheckSum`. The program has no export directory and no
debug directory, both of which would hold a time stamp.

On 2026-12-30 builds of the same sources of the daemon were compared byte by
byte, with a script of the bench that names the field of each differing byte.
The sources of the daemon and of the driver are the same from commit `a8280d1`
to commit `408d98d`. In each pair every differing byte was in one of the eight
fields:

| The two files | Differing bytes |
| :--- | :--- |
| the release build of the exit runs of Phase 4 (`3f1b248e`, commit `a8280d1`), and a release build of commit `1e249f6` from a fresh clone | 21 |
| release builds of the commits `0202c67` and `1e249f6`, each from a fresh clone in the same directory | 14 |
| release builds of commit `1e249f6`, one built from a fresh clone and one built in another directory | 14 |
| debug builds of commit `1e249f6`, one built from a fresh clone and one built in another directory | 14 |

The driver `MCP9X.VXD` has no such field. Every build of the driver from these
sources that was hashed had the checksum
`0809aad6426262b578fb31036e96725ff7dd021e86b40270874dc017523115cc`.

### The tool and the rules of the build

`tools/pestamp.py` writes zeros into the eight fields and changes no other
byte. It refuses a file that is no PE32 program, a file whose optional header
gives a number of data directories other than 16 or is too small for 16 of
them, a file with two sections whose address ranges overlap, a file whose
`IMAGE_OPTIONAL_HEADER.CheckSum` is not zero, and a file whose import directory
or resource directory it cannot read. It also refuses a file with a time stamp
that it does not set: a file with an export directory, a debug directory, a
load configuration, a directory of bound imports or a directory of delay
imports, and a file with an import descriptor whose `TimeDateStamp` is not
zero. `MCP9X.EXE` has none of these. With `--check` the tool writes nothing and
ends with status 1 when a field is not zero; a refused file gives status 2. The
section "More refusals after a review of the tool" describes the copies of the
program that led to the refusal of a number of data directories other than 16
and of sections whose address ranges overlap.

Both link rules of the `Makefile` run the tool on the linked program and delete
the program when the tool fails. `make check` and `make dist` run it with
`--check` on both builds (`check-stamps`), so a program with a time stamp fails
the gate, and `make dist` does not copy it to `build/dist`.
`make gate-selftest` runs `--check` on `build/forbidden.exe`, which the
self-test links without the tool, and passes when the tool ends with status 1
and names the field of the file header. That program has no resources, so the
self-test covers only the field of the file header.

### The trial on files of earlier builds

On 2026-12-30, before the rules of the `Makefile` were changed, the tool was
run on copies of six programs that were left over from earlier builds. It set
seven fields to zero in each; the eighth, `dwFileDateMS`, was zero.

| The copy | SHA-256 before | SHA-256 after |
| :--- | :--- | :--- |
| release build of the exit runs of Phase 4, commit `a8280d1` | `3f1b248e...` | `c4d7062d...` |
| release build of commit `0202c67`, fresh clone | `aa8d9719...` | `c4d7062d...` |
| release build of commit `408d98d`, fresh clone | `4873ae65...` | `c4d7062d...` |
| release build of commit `408d98d`, another directory | `09d0d6d4...` | `c4d7062d...` |
| debug build of commit `408d98d`, fresh clone | `8e309997...` | `0bc030a5...` |
| debug build of commit `408d98d`, another directory | `a5cf0240...` | `0bc030a5...` |

The four release files were the same file afterwards
(`c4d7062db7f929c5477077a88393302dd9994cb229b2781b2fb23dcec5f00879`), and so
were the two debug files
(`0bc030a57e0020112cd4e496be123e099340af6d47ad1724528ace3d7aef9312`). The first
row of the table is the release build of the daemon that ran in the exit runs
of Phase 4 and on the real machine: apart from the seven fields it is the
release build of commit `408d98d`.

The tool refused `TESTSRV.DLL` ("the file has an export directory") and
`MCP9X.VXD` ("no PE header"), each with status 2. With `--check` it ended with
status 1 for `build/forbidden.exe` of the fresh clone of commit `408d98d`; on a
copy of that file, which has no resources, it set the one field of the file
header to zero.

Later that day the tool of the commit that adds this chapter gave the same
results for the six copies of the table, for `TESTSRV.DLL`, for `MCP9X.VXD` and
for `build/forbidden.exe`. It refused, with status 2 and without a change of
the file, changed copies of the release build: four that were cut off before
the end of the resource directory, three with a time stamp in an import
descriptor, and four with an entry for a debug directory, a load configuration,
a directory of bound imports or a directory of delay imports.

**Not shown by this trial:** that Windows 9x loads a program whose time stamps
are zero, and that two builds made with the rules of the commit that adds this
chapter are the same file. The trial changed copies of files that had been
built by the rules without `tools/pestamp.py`. The next section has the builds
with the rules and a run on two guests.

### The builds of commit `9e63431` and the runs with them

On 2026-12-30 commit `9e63431`, which has the tool and the rules, was built
twice: in a copy of the working tree, where the 14 host gates ran, and in a
fresh clone with the commands of `README.md` except `make instsmoke`. All 14
gates passed, and every step of the build from the fresh clone ended with
status 0.

| | Result |
| :--- | :--- |
| `build/MCP9X.EXE` of the two builds | the same file (`cmp`), `c4d7062db7f929c5477077a88393302dd9994cb229b2781b2fb23dcec5f00879` |
| `build/debug/MCP9X.EXE` of the two builds | the same file (`cmp`), `0bc030a57e0020112cd4e496be123e099340af6d47ad1724528ace3d7aef9312` |
| `build/MCP9X.VXD` of the two builds | the same checksum, `0809aad6426262b578fb31036e96725ff7dd021e86b40270874dc017523115cc` |
| The release build against the release build of the exit runs of Phase 4 (`3f1b248e`) | 28 differing bytes, all in the seven fields that hold a time in `3f1b248e` |
| The link rules, both builds | "time stamp fields: 8, set to zero: 7" for each program |
| `make check` | "time stamp fields: 8, all zero" for each program |
| `make gate-selftest`, fresh clone | "gate-selftest: OK, the time stamp of the link was rejected", printed after the line in which the tool reports the field at 88h |

The checksums of the two `MCP9X.EXE` files are those of the trial on copies.
The release build of commit `9e63431` is therefore the release build of the
exit runs of Phase 4 with zeros in seven fields.

**The control without the tool.** In the fresh clone the two lines that run the
tool were removed from the link rules. `make` linked both programs again and
ended with status 2 at `check-stamps`. The tool named seven fields of
`build/MCP9X.EXE` that were not zero: the field of the file header, the fields
of the five tables of the resource directory, and `dwFileDateLS`. `make` stops
at the first failed command, so the check of the debug build did not run.
`make check-stamps` and `make dist` ended with status 2 in the same way, and
`build/dist/MCP9X.EXE` stayed the file of the build before the control. With
the `Makefile` restored, `make` linked both programs again, and the two
programs had the checksums that the table gives for them.

**The control with a failing tool.** In the fresh clone the time of
`tools/pestamp.py` was set to the present, so that the link rules ran, and
`make` was called for each of the two programs with `PYTHON` set to a script
that ends with status 3 for `tools/pestamp.py` and runs `python3` for every
other script. Each call linked the program and ended with an error, and the
program did not exist afterwards. A `make` after these two calls linked both
programs again, and the two programs had the checksums that the table gives for
them.

**On Windows 9x.** `tools/install_check.py` ran with the release build
`c4d7062d`, taken from the copy of the working tree, on two guests, each
started from its saved state:

| Guest | Result |
| :--- | :--- |
| Windows 95 retail | 124 checks, 0 failed |
| Windows 98 SE | 120 checks, 0 failed |

These are the counts of the exit runs of Phase 4. In step 8
`tools/install_check.py` replaces the installed program with a second file,
which it makes from the program by adding 1 to the time stamp of the file
header, and that file is the installed program in the steps 8 to 10; with the
build of commit `9e63431` that field is 1 in it.

**Not shown by these runs:** the debug build with zeros in the fields on a
guest; either build with zeros in the fields on Windows 98, Windows Me, Windows
95 OSR2 or the Polish editions; and a start from `RunServices` at a start of
Windows of the program with zeros in all eight fields (in step 9 of
`tools/install_check.py`, which has that start, the field of the file header is
1). Under Wine, the smoke test ran with the debug build of each of the two
builds of the commit, and the check of the installation ran with the release
build of the copy of the working tree. All these runs passed. The chapter
"Version 0.2: the build of commit `fb5be52` and the runs with it" records
runs, with the files of that commit, that cover the three items.

### More refusals after a review of the tool

After the runs of the chapter "Version 0.2: the build of commit `fb5be52` and
the runs with it", 19 copies of the release build of commit `fb5be52`
(`508db6e0...`) were made for a review of `tools/pestamp.py`. One copy was
unchanged, and 18 were changed in the import directory, in the section table or
in the number of data directories that the optional header gives. The tool of
commit `9e63431` ended with status 0 for two copies whose import directory held
a time stamp in a descriptor:

* In one copy, the `SizeOfRawData` of the section before the section of the
  imports had been made larger, so that the address range of the enlarged
  section also included the address of the import directory, and the bytes
  that the enlarged section had at that address were zero. The tool took the
  first section whose address range included the address and read the zeros as
  the end of the import descriptors.
* In the other copy, the optional header gave the number 1 for the data
  directories, and the tool read no import directory.

The tool of the commit that adds this section, called the changed tool below,
refuses a file with two sections whose address ranges overlap; it takes the
larger of `VirtualSize` and `SizeOfRawData` as the size of a section. It also
refuses a file whose optional header gives a number of data directories other
than 16 or is too small for 16 of them. It ended with status 2 for these two
copies and did not change them. For the other 17 copies it ended with the
status that the tool of commit `9e63431` had given. That status was 0 for four
copies: the unchanged copy, two copies whose import directory has the address
0, so that the tool treats them as files without an import directory (in one
of them the bytes of the first descriptor held a time stamp), and one copy
whose import directory has the size 0 and whose import descriptors hold no
time stamp. It was 2 for the other 13 copies.

Two more copies were made after the refusals had been added to the tool. For a
copy whose optional header gave the number 17, the tool of commit `9e63431`
ended with status 0 and the changed tool with status 2. The review shows no
file with a number above 16 that the tool of commit `9e63431` misread: the
changed tool refuses such a file because it accepts only the number that
`MCP9X.EXE` has. For a copy whose `SizeOfOptionalHeader` was 216 (224 in the
release build), both tools ended with status 2, with different messages.
Without this refusal, the tool would read entries of the data directories from
the bytes of the section table when the optional header is too small for 16
of them.

Both tools were then run, with `--check` and without, on every different file
with a name of the form `MCP9X*.EXE` under the directory of the repository on
the host, which also holds the directories of the bench and of the records.
These are 330 files of earlier builds, control builds and test builds among
them. They include the six files of the table in the section "The trial on
files of earlier builds" as they were before the tool ran on them, and the two
programs of commit `fb5be52`. For each file the two tools ended with the same
status and the same message, and without `--check` the two resulting files
were identical. 326 of the files had a field that was not zero, and both tools
set the fields to zero.

The two tools also ended with the same status and the same message, and
produced identical files, for `build/forbidden.exe` of the fresh clone of
commit `70a77e3` and for the files that were kept from the trial in "The trial
on files of earlier builds": the six copies of the table and the copy of
`build/forbidden.exe` after the tool had run on them, the copies of
`TESTSRV.DLL` and `MCP9X.VXD`, the four copies that were cut off, the three
with a time stamp in an import descriptor, and the four with an entry for a
debug directory, a load configuration, a directory of bound imports or a
directory of delay imports.

`MCP9X.EXE` has 16 data directories, and the address ranges of its sections do
not overlap: the changed tool accepts the release build and the debug build of
commit `fb5be52`.

The commit that adds this section is commit `8273fd4`. The section "The
build" of the chapter "Version 0.2: the build of commit `fb5be52` and the runs
with it" describes its build: the release build, the debug build and the
driver are identical to the files of commit `fb5be52`.

**Not shown by this review:** that the changed tool refuses every file in which
an import descriptor holds a time stamp; how Windows 9x loads a file whose
optional header gives a number of data directories other than 16, or a file
with two sections whose address ranges overlap; and that `wlink` writes no file
of either kind for other sources.

## Version 0.2: the build of commit `fb5be52` and the runs with it (2026-12-30)

Commit `fb5be52` sets the version of the daemon and of the driver to 0.2
(`DAEMON_VERSION` 0x0002 in `proto/mcp9x.def`) and the version of the bridge to
0.2.0. In `src/daemon`, `src/vxd`, `include` and `proto` the commit differs
from commit `a8280d1`, the commit of the exit runs of Phase 4, only by that
constant. This chapter records the build of commit `fb5be52` and the runs with
its files. The build and the runs were made on 2026-12-30. The section "The
build" also describes the build of commit `8273fd4`, which gave the same three
files.

### The build

The commit was built twice: in a copy of the working tree, where the 14 host
gates ran, and in a fresh clone with the commands of `README.md` except
`make instsmoke`. All 14 gates passed, and every step of the build from the
fresh clone ended with status 0.

| File | The two builds | SHA-256 |
| :--- | :--- | :--- |
| `build/MCP9X.EXE`, the release build, 88576 bytes | the same file (`cmp`) | `508db6e0027a4149036ce402a495f23f302a0bcc46c02470e44f98fef187c752` |
| `build/debug/MCP9X.EXE`, the debug build, 89600 bytes | the same file (`cmp`) | `363d7c72f52c4285f1fceded6792e242cde9fe76346641799c6920676fe608f7` |
| `build/MCP9X.VXD`, 11937 bytes | the same file (`cmp`) | `715b699d35726a396d494a1fc2993a8b1d981c112cd3653ff3d18bf4f053fa48` |

In both builds `build/dist` held the release build and the driver of the table,
and the checksums of its `MCP9X.INI`, `README.TXT` and `LICENSE.TXT` were the
same in the two builds.

A script of the bench read the version resource of the two programs. The file
version and the product version are 0.2.0.0, the texts `FileVersion` and
`ProductVersion` are "0.2", both date fields are zero, and the debug flag is
set in the debug build only. `tools/pestamp.py --check` printed "time stamp
fields: 8, all zero" for each program.

Each of the three files has the size of the corresponding file built from
commit `9e63431` ("The builds of commit `9e63431` and the runs with them").
The files of the copy of the working tree were compared byte by byte with the
files built from that commit:

| File | Differing bytes |
| :--- | :--- |
| release build | 5: one byte in the code section (01h in the file of `9e63431`, 02h in the file of `fb5be52`), two bytes in the numbers of the version resource (01h, 02h) and two in its texts ("1", "2") |
| debug build | 5, in the same places of that file |
| driver | 33: one byte (01h, 02h) and the 32 bytes of the SHA-256 that the build appends to the driver |

Commit `8273fd4`, which was made after the runs of this chapter, changes
`tools/pestamp.py`, and both link rules run that tool (section "More refusals
after a review of the tool"). The commit was built on 2026-12-30 in the same
two ways. All 14 gates passed, and every step of the build from the fresh
clone ended with status 0. In both builds the tool printed "time stamp fields:
8, set to zero: 7" for each program after its link, and the release build, the
debug build and the driver are identical to the files in the first table of
this section: `cmp` found no difference between the files of the two builds of
commit `8273fd4` and the files of commit `fb5be52`. The runs of this chapter
were made with these files and were not repeated after commit `8273fd4`.

### `tests/live` and `tools/install_check.py` on the seven systems

The files of the copy of the working tree ran on the seven systems of the
bench, in the four kinds of run of the chapter "Phase 4: the exit runs on the
seven systems" and with the guest scripts of those runs: the debug build with
the driver, the debug build without the driver, after a run of
`tools/install_check.py` with the release build, and the release build with
the driver and without it. Each of the 28 runs started the guest from its
saved state and restored that state at its end. At most three guests ran at a
time. The expected numbers, written down before the runs, were those of the
exit runs of Phase 4, because `tests/live` has 367 tests, as it had at those
runs.

| System | Debug build, with the driver | Debug build, without | Release build, with the driver | Release build, without | `tools/install_check.py` |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Windows 95 retail | 351 passed, 16 skipped | 333 passed, 34 skipped | 301 passed, 66 skipped | 283 passed, 84 skipped | 124 checks, 0 failed |
| Windows 95 OSR2 | 351 passed, 16 skipped | 333 passed, 34 skipped | 301 passed, 66 skipped | 283 passed, 84 skipped | 124 checks, 0 failed |
| Windows 95 OSR2, Polish | 351 passed, 16 skipped | 333 passed, 34 skipped | 301 passed, 66 skipped | 283 passed, 84 skipped | 124 checks, 0 failed |
| Windows 98 | 359 passed, 8 skipped | 341 passed, 26 skipped | 311 passed, 56 skipped | 291 passed, 72 skipped, 4 errors; the repeat: 293 passed, 74 skipped | 120 checks, 0 failed |
| Windows 98 SE | 364 passed, 3 skipped | 346 passed, 21 skipped | 314 passed, 53 skipped | 296 passed, 71 skipped | 120 checks, 0 failed |
| Windows 98 SE, Polish | 364 passed, 3 skipped | 346 passed, 21 skipped | 314 passed, 53 skipped | 296 passed, 71 skipped | 120 checks, 0 failed |
| Windows Me | 363 passed, 4 skipped | 345 passed, 22 skipped | 313 passed, 54 skipped | 295 passed, 72 skipped | 120 checks, 0 failed |

27 of the 28 runs of `tests/live` had the numbers of the exit runs of Phase 4,
and no test of these 27 runs failed or ended with an error. Every run of
`tools/install_check.py` printed "daemon 0.2" in its lines of the hello. In
the 14 runs with the driver, the hello had `CAP_VXD_DYNAMIC` before the first
call of pytest and after the second one, the last line of the daemon's log
about the driver was "driver: loaded by the daemon, interface 0x8751A325", and
the file `MCP9X.VXD` in the directory of the daemon was equal to the file of
the build. In the runs with the release build the hello had no `CAP_DEBUG`.
After the tests each run sent `SYS_HEALTH`, and no response had a flag set.

**The run with errors.** The run of the release build without the driver on
Windows 98 (4.10.1998) ended its second call of pytest with 72 passed, 27
skipped and 4 errors, where the exit run had 74 passed and 29 skipped. All four
errors come from one refused request. The fixture `com_servers` of
`tests/live/conftest.py` copies four files to `C:\WINDOWS\TEMP\MCP9XCOM` on
the guest once per call of pytest. In that call the daemon refused one
`FS_WRITE` of the copy with `E_WIN32 32`, the sharing violation of Windows, and
pytest reported the failed fixture for the first test that uses it and for the
three later ones. Two of the four tests are skipped in a run without the error;
the other two, which test a COM call that waits for a dialog, did not run. The
cause was not identified, and the saved files do not show it: the output of
pytest does not name the file of the refused request, the daemon writes no line
about an `FS_WRITE` into its log, and the guest was restored to its saved state
at the end of the run, as in every run. The first call of pytest of the same
run had copied the same four files and had passed with the numbers of the exit
run. At the end of a call the fixture asks the daemon to delete the files; it
ignores a refused delete, and the output does not show one.

The run was repeated once, with the same command, the same files and the same
guest state, while no other guest ran, as in the failed run. The first call of
the repeat had 219 tests passed and 45 skipped, and the second call had 74
passed and 29 skipped. These are the numbers of the exit run, and there was no
error. No further repeat was made.

**The bridge package in the runs and the gates.** The runs and the gates
started pytest in the copy of the working tree. The pytest launcher of the copy
named the Python environment of the working tree, so pytest took the test
files from the copy and the package `mcp9x_bridge` from the working tree. The
working tree was at commit `fb5be52` with no uncommitted change before and
after the runs, and its `bridge/src` and `tests/live` were equal to those of
the copy (`diff -r`). The environment of the working tree had not been
synchronised after the change of the version, so the package reported version
0.1.0 in these runs; its code was that of commit `fb5be52`. The bridge tests
and the smoke test of the fresh clone ran with the package of the clone, which
reports version 0.2.0.

### A reset of the mode hard with the files of version 0.2

No test of `tests/live` resets the guest through the driver: with the driver,
the test of the refused hard reset is skipped. The case `ladder` of
`tools/hardreset_run.py` therefore ran once on Windows 98 SE and once on
Windows 95 retail, with the release build and the driver of the table above.
The same case ran on the same two guests on 2026-12-27 with the files of the
exit runs. The bench script that runs this case copies the driver and
`tests/guest/MCP9X.INI` into the disk image of the saved state before the
emulator starts, and the daemon under the name that the `RunServices` value of
the saved state has (`MCP9XD.EXE`). Neither the script nor the tool starts a
program on the guest before the daemon listens, so the daemon of the case was
started by Windows through that value.

| Guest | Time from the start of the emulator until the daemon listened | Time from the request to the reset | Readings |
| :--- | :--- | :--- | :--- |
| Windows 98 SE | 25 s | 782 ms | 21 as expected, 0 not as expected |
| Windows 95 retail | 38 s | 766 ms | 21 as expected, 0 not as expected |

In both runs a restart was refused with `E_UI_STALLED` while `HANG16.EXE` held
Win16Mutex, the daemon accepted the reset of the mode hard, the log of the
daemon ended with "reset: the driver resets the machine", the two files of
4 MB that the case writes were whole on the disk at the reset, and Windows
started again. The daemon of that start loaded the driver, listened, and read
both files back unchanged. In neither run did the tool end with status 4, the
status for a guest whose emulated network card raises no interrupt after the
reset; for that status the bench script makes one cold start of the emulator.
The hello that the tool prints has `CAP_VXD_DYNAMIC` and `CAP_HARD_RESET` and
no `CAP_DEBUG`; the tool does not print the version of the daemon.

In these two runs Windows also started the program with zeros in all eight time
stamp fields from `RunServices`, twice on each guest. In the runs of the table
above, the debug build and the release build with zeros in the fields ran on
all seven systems. These were the three items that the section "The builds of
commit `9e63431` and the runs with them" lists as not shown.

**Not shown by the runs of this chapter:** the cause of the refused `FS_WRITE`,
and how often it occurs; a reset of the mode hard with these files on the other
five systems; a run of these files on a real machine; a run of many hours; and
a daemon of version 0.1 beside a driver of version 0.2, or the reverse. The
daemon and the driver compare the number of their interface, which is the same
in both versions, and not `DAEMON_VERSION`.
