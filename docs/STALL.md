# Calls under a `Win16Mutex` stall

Measured on 2026-12-11 with `NETPROBE.EXE` and `HANG16.EXE` (both in
`src/fixtures`), on the two systems of the minimal test set:

| System | Build | VM (86Box, commit 9470f979) |
| :--- | :--- | :--- |
| Windows 95 retail | 4.00.950 | `win95en-rtm-thor-mcp9x`: Pentium 133, 32 MB, NE2000 ISA |
| Windows 98 SE | 4.10.2222 | `win98se-p55t2p4-mcp9x`: Pentium, 64 MB, RTL8029AS PCI |

Both have the Microsoft TCP/IP stack and Winsock 1.1 that ship with the
system.

## Method

`HANG16.EXE 5 60` is a Win16 program that shows a window, waits 5 s and
then loops on `GetTickCount()` for 60 s without yielding, so it holds
`Win16Mutex` for 60 s. During the hold the Start menu does not open and no
window repaints.

`NETPROBE.EXE` runs one `select()` loop (200 ms timeout) over non-blocking
Winsock 1.1 sockets on its main thread. Each probe has a thread of its own
that exists before the stall and waits for an event; the loop starts a
probe by setting the event. `tools/netprobe_client.py` runs on the host
inside the VM network (`vmnet.sh exec`), sends a ping every 250 ms, opens a
new connection and connects to a closed port every 5 s, and starts the
probes at separate times inside the hold.

A probe "returns" when it finished within the hold; the time is that of the
whole probe. A probe "waits" when it finished only after `HANG16` released
the mutex; its time is then the rest of the hold.

The logs are in `docs/stall/`: `win98se-a.log`, `win98se-b.log`,
`win95rtm-a.log`, `win95rtm-b.log`, and `win98se-first.log` for the run with
the first version of `NETPROBE` (see the end of the result).

## Result

The two systems agree on every probe.

### The network path

| Observation | Windows 95 retail | Windows 98 SE |
| :--- | :--- | :--- |
| Pings sent / without answer (100 s, 60 s of it in the hold) | 314 / 0 | 323 / 0 |
| Longest round trip of a ping | 95 ms | 110 ms |
| Longest gap between two passes of the `select()` loop | 291 ms | 299 ms |
| New connection (`accept`) in the hold | answered, about 150 ms | answered, about 150 ms |
| Connection to a closed port in the hold | refused within 2 ms | refused within 2 ms |
| ICMP echo in the hold | answered | answered |

Outside the hold a ping takes 1 to 2 ms and a new connection 2 ms; inside
it both take about 100 ms longer.

### Calls that return during the hold

| Probe | Calls | Windows 95 retail | Windows 98 SE |
| :--- | :--- | :--- | :--- |
| `wake` | `send` of one datagram to a UDP socket on 127.0.0.1 that the loop has in its `select()` set, until the loop has read it | 137 ms | 120 ms |
| `alloc` | `HeapAlloc` 64 KB, `VirtualAlloc` 1 MB, both freed | 27 ms | 20 ms |
| `mapping` | `CreateFileMappingA` on the paging file, `MapViewOfFile` | 27 ms, view at `0x825D2000` | 15 ms, view at `0x828A3000` |
| `event` | `CreateEventA` (named), `SetEvent`, `CloseHandle` | 27 ms | 20 ms |
| `getproc` | `GetModuleHandleA`, `GetProcAddress` | 27 ms | 20 ms |
| `tmppath` | `GetTempPathA` | 27 ms | 20 ms |
| `modname` | `GetModuleFileNameA` | 27 ms | 20 ms |
| `vertime` | `GetVersionExA`, `GetLocalTime` | 27 ms | 20 ms |
| `reg` | `RegOpenKeyExA`, `RegQueryValueExA`, `RegEnumKeyExA`, `RegCloseKey` | 27 ms | 20 ms |
| `regw` | `RegCreateKeyExA`, `RegSetValueExA` | 28 ms | 20 ms |
| `attr` | `GetFileAttributesA` | 27 ms | 20 ms |
| `find` | `FindFirstFileA` .. `FindClose` over the Windows directory | 28 ms | 25 ms |
| `open` | `CreateFileA`, `GetFileSize`, `CloseHandle` | 27 ms | 20 ms |
| `read` | `SetFilePointer`, `ReadFile` on a handle opened before | 27 ms | 20 ms |
| `filew` | create an 8 KB file, `FlushFileBuffers`, `DeleteFileA` | 55 ms | 80 ms |
| `append` | `WriteFile`, `FlushFileBuffers` on a handle opened before | 55 ms | 60 ms |
| `th32` | `CreateToolhelp32Snapshot`, `Process32First` / `Next` | 83 ms | 20 ms |
| `openproc` | `OpenProcess`, `ReadProcessMemory`, `GetExitCodeProcess` | 55 ms | 40 ms |

The file mapping views are at or above `0x80000000` on both systems, as
PLAN.md 4.1.2 assumes for the shared arena.

### Calls that wait for the end of the hold

| Probe | Calls | Where it waits |
| :--- | :--- | :--- |
| `thread` | `CreateThread` | inside `CreateThread` |
| `threxit` | a thread returns from its thread function | the thread handle is not signalled |
| `exec32` | `CreateProcessA` of a Win32 program | inside `CreateProcessA` |
| `execdos` | `CreateProcessA` of `COMMAND.COM /C REM` | inside `CreateProcessA` |
| `procexit` | a child returns from `WinMain` | the process handle is not signalled |
| `kill` | `TerminateProcess` | inside `TerminateProcess` |
| `loadlib` | `LoadLibraryA` of a DLL that is not loaded yet | inside `LoadLibraryA` |
| `windir` | `GetWindowsDirectoryA` | inside the call |
| `sysdir` | `GetSystemDirectoryA` | inside the call |
| `profile` | `GetPrivateProfileStringA` | inside the call |
| `user` | `FindWindowA` | inside the call |
| `smto` | `SendMessageTimeoutA(WM_NULL, SMTO_ABORTIFHUNG, 1000 ms)` | inside the call; the timeout does not run |

All of them completed without an error once the mutex was free.

The first version of `NETPROBE` called `CreateThread` from the `select()`
loop for every probe. On Windows 98 SE the loop then stood for 41.6 s, the
rest of the hold (`p 416089 340 41631 41631` in `win98se-first.log`).

## What follows for `MCP9X.EXE`

* The `select()` loop with a timeout works as the `net` thread on both
  systems; the zero-timeout fallback of PLAN.md 4.1.1 is not needed.
* The loopback UDP wake-up works during a stall.
* Every thread exists before the daemon serves: `net`, `ui`, `io`, `com`,
  `pulse`, `reset` and a fixed pool of `exec` threads. Nothing calls
  `CreateThread` after startup.
* The `net` thread does not call `GetWindowsDirectoryA`,
  `GetSystemDirectoryA`, the profile API, `LoadLibraryA`, `CreateThread`,
  `CreateProcessA` or `TerminateProcess`. Values of that kind are read once
  at startup.
* Registry, file, Toolhelp and process memory commands on the `io` worker
  stay available during a stall. Process launch does not.
* The supervisor cannot end or replace a worker during a stall:
  `TerminateProcess` waits, and the exit of a process is not signalled
  until the stall ends.
* `SendMessageTimeoutA` gives no protection against a held `Win16Mutex`;
  the stall is detected by the stale stamp of the `ui` worker.

## Before logon and after logoff (Windows 95 retail)

`NETPROBE.EXE /service`, started from `RunServices`, answered pings and
ran the registry, file and Toolhelp probes while the "Enter Network
Password" box of the first logon was on the screen (6 processes in the
Toolhelp list). After "Close all programs and log on as a different user"
the same process kept answering: its pass counter went on (221 before,
376 at the logon box, 419 after the second logon).
