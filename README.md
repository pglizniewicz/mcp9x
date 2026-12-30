# mcp9x

An MCP bridge to Windows 9x: a daemon on the Windows machine
(`MCP9X.EXE`, Ring 3, Winsock 1.1) and an MCP server on the host
(`mcp9x-bridge`, Python) that turns tool calls into frames of a binary
protocol over TCP. An agent reads and drives windows, menus and controls,
the registry, files, processes, COM automation objects and, without a
driver, ports and volume sectors of the guest.

`PLAN.md` is the design and the roadmap; section 9 has the state of each
phase. `docs/PROTOCOL.md` describes the wire protocol, `docs/TESTING.md`
the test bench and the results of the checks, `docs/STALL.md` the
measurements with a blocked `Win16Mutex`.

## Status

The exit checks of phases 0 to 3 of `PLAN.md` are met: the Ring 3 daemon
and the bridge with the tools for windows, menus, controls, screen
capture and input, the registry, files, processes, ports, volume sectors
and COM automation (`IDispatch`) pass them in 86Box and, for the
commands that Wine supports, under Wine. The tests ran on Windows 95
retail (4.00.950), Windows 95 OSR2, Windows 98, Windows 98 SE, the
Polish Windows 98 SE and Windows Me (`docs/TESTING.md`, "The full test
set"). On physical hardware the daemon ran on one machine, with Windows
98 SE (`docs/TESTING.md`, "The run on a real machine"). The
commands of the Ring 0 driver `MCP9X.VXD` (phase 4) for memory, port
sequences, reads and writes of disk sectors, and the hard reset are
built. They ran on the emulated machines. On physical hardware the
driver ran on one machine, with Windows 98 SE: the commands for memory,
for port sequences and for reads of disk sectors ran there, as did the
hard reset, and no write of a disk sector was sent (`docs/TESTING.md`,
"Phase 4: the run on a real machine with the driver"). The exit checks
of phase 4 are met: a soak of 24 hours and the hard reset during a
blocked `Win16Mutex` ran on two of the emulated machines (Windows 95
retail and Windows 98 SE), and a run of 1.5 hours and the same reset ran
on the physical machine (`PLAN.md`, Phase 4, "Exit"). The serial
emergency channel (phase 5) is not built.

The daemon, the driver and the bridge are at version 0.2
(`DAEMON_VERSION` in `proto/mcp9x.def` for the daemon and the driver,
`version` in `bridge/pyproject.toml` for the bridge); version 1.0 is
phases 0 to 5 of `PLAN.md`. The protocol is at version 1.

## Security

The daemon gives every client that knows the secret control of the
machine: by default it changes the registry, files and processes, and
starts programs. Run it only on an isolated network segment or a direct
cable to the bridge host (`PLAN.md` sections 2 and 6):

- The traffic is not encrypted. `SYS_AUTH` is an HMAC-SHA-256
  challenge-response with a shared secret; it stops casual access, not
  an attacker on the network path.
- Set `Bridge` in `MCP9X.INI` to the address of the bridge host. With the
  default `0.0.0.0` the daemon accepts a connection from any address.
- The write classes for ports, physical memory, sectors and process
  memory are off by default; each one has to be switched on in both
  `MCP9X.INI` and the configuration of the bridge. With the class for
  ports on, a port write can also reset the machine. This happened on
  the two emulated machines of the audit measurement, where a write to
  the reset control port of the chipset (0xCF9) reset the machine, and
  nothing flushed the disks before the reset (`PLAN.md`, section 10,
  item 12).
- `fs_upload` and `fs_download` copy a file between the bridge host and
  the guest. A model that follows text which it read on the guest could
  use them to send a file of the host to the guest, or to write a file
  of the host. Both tools therefore work in one directory of the host,
  which `host_dir` in the `[bridge]` table of the configuration names,
  and the bridge refuses both when the key is not set. A path that
  leads out of that directory, through `..` or through a symbolic link,
  is refused. `fs_download` writes to no symbolic link and replaces a
  file only when the call passes `overwrite` as true; it needs no write
  class, because the write classes protect the guest. The paths are
  checked when a call starts: a program of the host that changes the
  directory during a copy, for example one that replaces a directory in
  it with a symbolic link, is not guarded against. When a bridge process
  is killed while `fs_download` runs, the unfinished copy can remain in
  the directory, as a file `.NAME.XXXXXXXX.part` beside the target; on a
  file system without hard links, an empty file under the name of the
  target can remain too. Keep in that directory only files that the
  guest may get, and no file that a program of the host runs or reads
  as its settings.
- `tests/guest/MCP9X.INI` and `tests/guest/bridge-*.toml` hold a secret
  that is published here (`test-secret`); `tests/guest/MCP9X.INI` also
  switches the write classes for ports, sectors and process memory on.
  These files are for the test VMs on the private network of the test
  bench only.

## Layout

| Path | Content |
| :--- | :--- |
| `proto/mcp9x.def` | the constants of the protocol; `tools/genproto.py` writes `include/mcp9x_proto.h` and `bridge/src/mcp9x_bridge/proto.py` from it |
| `src/daemon/` | `MCP9X.EXE` |
| `src/vxd/` | `MCP9X.VXD`, the driver of the Full profile; `include/mcp9x_vxd.h` is its interface to the daemon |
| `src/fixtures/` | test programs for the guest (`HANG16`, `HANG32`, `NETPROBE`, `MODALSRV`, `TESTSRV`, `MODALCLI`, `COMPROBE`), test programs for the driver (`VXDCALL`, `VXDLOAD`, `MEMHOLD`, `PORTHOLD`, `DOS16`, `PROCMEM`, `TCPPEER`), the probe driver `MCPPROBE.VXD` and three drivers that stop Windows while they are loaded or unloaded (`vxdhang.asm`) |
| `bridge/` | the MCP server and its unit tests (a fake daemon stands in for the guest) |
| `tests/host/` | host tests of the plain C modules |
| `tests/live/` | tests against a running daemon: under Wine, or on a test VM |
| `tests/guest/` | files for the test VMs: daemon settings, bridge settings, batch files |
| `pkg/` | what goes onto a Windows 9x machine beside `MCP9X.EXE`: the sample `MCP9X.INI` and `README.TXT` with the installation steps; `make dist` puts them into `build/dist` with the release build, the driver `MCP9X.VXD` and `LICENSE.TXT` |
| `tools/` | build gates, the deploy tool, the VM control script, the checks of `/install`, `/stop` and `/uninstall` under Wine (`wine-install.sh`) and on a test VM (`install_check.py`), a restart of Windows through the daemon (`restart_check.py`), a trial with a driver that stops Windows while the daemon loads or closes it (`loadguard_run.py`), a comparison of the memory commands of the driver with the memory of the emulator (`physmem_run.py`) and of its disk commands with the images of the disks (`disk_run.py`), a count of the memory that the driver does not free (`memleak_run.py`), the state of the network of a guest that does not answer after a start (`noanswer.sh`) and of the interrupt line of its card (`picstate.py`), the host end of the kernel debugger's serial line (`dbgserial.py`) and a script that copies a VM for the debugger (`dbgvm.sh`) |
| `tools/audit/` | the bench of the audit measurement of `docs/AUDIT.md`: the frozen copy of a commit, the agent sessions on two test VMs and the checks of a run (`tools/audit/README.md`) |

## Build and checks

The daemon is cross-built on Linux with Open Watcom v2; `make toolchain`
downloads the pinned snapshot (150 MB) to `.cache/dl`, checks its
SHA-256 and unpacks it to `.cache/watcom` (520 MB). The other programs
of the build and the checks: GNU make, Python 3, curl, tar and xz
(`make toolchain`), binutils (`objdump`), gcc with libasan and libubsan
(`make hosttest`), cppcheck, ruff, shellcheck, xorriso
(`make guestkit`), Wine (`make smoke`), [uv](https://docs.astral.sh/uv/)
(the bridge and `make smoke`) and mtools (`tools/mkvm.sh`,
`tools/guest-unattended.sh`). The header of the `Makefile` lists the
targets. The usual sequence of commands:

```
make toolchain                              # once
make                                        # daemon, gates, fixtures
make gate-selftest check-proto hosttest analyze cppcheck lint
make smoke                                  # daemon under Wine + tests/live
make instsmoke                              # /install, /stop, /uninstall under Wine
uv run --project bridge pytest bridge/tests
make dist                                   # build/dist: the release build, the driver, pkg/, LICENSE.TXT
```

`tools/headless.sh make smoke` runs the smoke test on a display of its
own, from the `headless.sh` of 86box-vm-tools (see below); the tests
that open windows need a display (`docs/TESTING.md`, "Under Wine").
`make instsmoke` needs a display too, for the windows of `/install`.

## On a guest

The daemon reads `MCP9X.INI` beside its executable; `pkg/MCP9X.INI` is
a sample with most of the keys that a user of the daemon can set. All keys
are listed at the top of `src/daemon/config.c`. `MCP9X.EXE /install` adds the
daemon to `RunServices`, stops a running daemon and starts the daemon
from this executable. It reports in a box and in its exit status
whether that daemon listens (`PLAN.md` 3.2). When that daemon does not
listen, `/install` stops it, and the `RunServices` value stays
written: Windows starts the daemon again at its next start. The box
says so. `/uninstall` removes the `RunServices` value and stops the
daemon, and `/stop` ends a running daemon.
`pkg/README.TXT` has the steps for the person at the Windows machine.

`docs/TESTING.md` describes the test VMs under 86Box, how a build
reaches them (`tools/deploy.py`) and how the live tests run against them.
The VMs are driven with the scripts of
[86box-vm-tools](https://github.com/pglizniewicz/86box-vm-tools), in
`$BOX86_HOME/tools` (by default `~/sw/86box/tools`); its `vmnet.sh`
creates the private network of the VMs:

```
~/sw/86box/tools/vmnet.sh exec uv run --project bridge pytest tests/live --guest 10.0.9.98
```

## The bridge

```
uv run --project bridge mcp9x-bridge --config FILE
```

The settings are in a TOML file (`bridge/src/mcp9x_bridge/config.py`
describes it): the address of the guest, the shared secret and the write
classes that the bridge allows. The bridge speaks MCP on stdio; an MCP
client such as Claude Code starts it, for example:

```
claude mcp add mcp9x -- uv run --project /path/to/mcp9x/bridge mcp9x-bridge --config /path/to/bridge.toml
```

`tools/guest-net.sh bridge win98` starts the bridge for a test VM inside
the network namespace of the VMs.

With `host_dir` in the `[bridge]` table, `fs_upload` copies a file of
that directory of the bridge host to the guest, and `fs_download`
copies a file of the guest into it. The content of the file is no
argument and no result of the call, so it does not pass through the
model; both tools return the number of bytes and their SHA-256. Without
the key the bridge refuses both tools ("Security").

With `audit_log` in the `[bridge]` table, the bridge writes a line for
each call of a tool that changes the guest or writes a file of the
bridge host, for each call that it refused for a capability of the Full
profile and for each call that the daemon answered with
`E_UNSUPPORTED`, and a summary line with its counters when it ends
(`bridge/src/mcp9x_bridge/audit.py`). `docs/AUDIT.md` says how those
counters measure how large a share of the calls the Minimal profile
covers.

## License

MIT, see [LICENSE](LICENSE).

`MCP9X.EXE` and the test fixtures, built with Open Watcom, contain its C
runtime, linked statically. That runtime is under the Sybase Open Watcom
Public License 1.0, not under MIT; its source code is available under
that license at https://github.com/open-watcom/open-watcom-v2. The
version resource of `MCP9X.EXE` (`src/daemon/mcp9x.rc`) and
`pkg/README.TXT` contain this notice. This repository publishes no built
programs.
