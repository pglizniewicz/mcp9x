# PLAN.md — Native MCP Bridge Architecture for Windows 9x (Physical Hardware)

*Revision 2.24. The revision history is in section 12.*

## 1. Project Goal
Replace inefficient screen-scraping automation (screenshots + simulated keyboard/mouse input) with a native, low-level **Model Context Protocol (MCP)** interface for Windows 9x systems (95 / 98 / Me) running on **physical retro hardware**.

The system is built in three layers. Each is optional on top of the one before it:
1. **Ring 3 daemon over TCP (Minimal profile):** GUI, COM, registry, processes, files, and basic hardware access. This layer alone must cover the bulk of everyday use (design target: about 95% of tool calls) with no kernel code installed. Its thread model keeps the control path answering even when the GUI subsystem stalls (`Win16Mutex` held by a hung 16-bit task).
2. **Ring 0 driver (Full profile):** physical RAM, real hardware state behind the virtualization layer, physical disk sectors, and a forced reset that works while the GUI subsystem is blocked.
3. **Emergency RS-232 channel (optional add-on to the Full profile):** out-of-band diagnosis of a machine that no longer answers over TCP.

Ring 0 code does not make the system more stable; it raises the cost of every bug. That is why it is an opt-in layer, and why every feature is designed Ring 3 first and moves to Ring 0 only when it cannot be done from Ring 3.

Screenshots and synthetic input remain available as a last-resort fallback for custom-drawn UI.

---

## 2. Design Assumptions & Constraints
* **Language Convention (English-Only):** All project artifacts — including source code, comments, identifiers, binary protocol definitions, log/error messages, MCP tool schemas, and documentation — are written strictly in English.
* **Target Environment:** Physical retro PC running Windows 9x with an Ethernet NIC (TCP/IP). A hardware RS-232 port (16550A UART) is needed only for the optional emergency channel (4.2.5).
* **Layered Installation:** two profiles, Minimal (Ring 3 only) and Full (with the Ring 0 driver), plus an optional emergency serial channel on top of Full (3.1). Network-only Minimal is the reference configuration.
* **OS Baseline:** The `MCP9X.EXE` import table stays compatible with retail Windows 95 (4.00.950) and uses the Winsock 1.1 API only. Newer features (FAT32 `Int 21h/7305h`, `SendInput`) are detected at run time. Supported systems: Windows 95 (retail and OSR2), Windows 98 (first and second edition), and Windows Me. English editions are the baseline; the Polish Windows 98 SE in the full test set stands for localized single-byte editions. Double-byte (Far East) editions stay untested until after 1.0 (Phase 6). The test sets are defined in section 8.
* **Single Session:** One authenticated bridge connection at a time. COM handles, volume locks, and event subscriptions belong to that session and are released when it ends.
* **Trusted Segment:** The control port is meant for an isolated LAN segment or a direct cable to the bridge host. Authentication (section 6) stops casual access, not an on-path attacker.
* **File Transfers:** Small and medium files use in-protocol chunked transfer. Out-of-band SMB stays optional for bulk data: Windows 9x speaks SMB1 only, which modern hosts ship disabled.
* **Memory Access Pattern:** Physical memory reads and writes are targeted (structures, buffers, live diagnostics) rather than full RAM dumps during normal operation.
* **Toolchain:** **OpenWatcom v2** (C cross-compilation from a modern host) for both the Ring 3 daemon (`.EXE`) and the Ring 0 driver (`.VXD` Linear Executable), sharing a single protocol header (`mcp9x_proto.h`).
* **Zero Heavy Parsing on Guest:** No HTTP, REST, or JSON parsing on Windows 9x. Communication between the modern host and the retro machine uses a compact binary framing protocol. The guest never transcodes text (see 5.2).

---

## 3. System Architecture (3-Tier)

| Tier | Module Name | Environment / Mode | Primary Responsibility |
| :--- | :--- | :--- | :--- |
| **1. Host Bridge** | `mcp9x-bridge` | Modern Host (Linux / Windows / RPi) | Exposes the MCP server to the AI agent. Translates JSON-RPC tool calls into binary frames over TCP, and optionally over RS-232 for the emergency add-on. Owns text transcoding, image encoding, write gating, and health tracking. |
| **2. User-Mode Daemon** | `MCP9X.EXE` | Windows 9x — Ring 3 (Win32 API, Winsock 1.1) | Hidden service process. Handles `HWND` trees, menus, window messages, registry, file system, COM (`IDispatch`) objects, Ring 3 hardware access, and, where the driver is installed, `DeviceIoControl` calls to it. |
| **3. Kernel Driver (optional)** | `MCP9X.VXD` | Windows 9x — Ring 0 (dynamic VxD; static only for the serial add-on) | Physical RAM access, atomic I/O port sequences, physical disk sectors, driver reset. With the serial add-on also the heartbeat and the emergency monitor. |

### 3.1. Deployment Profiles

| | **Minimal** (Ring 3 only) | **Full** (with Ring 0) | Add-on to Full: emergency serial |
| :--- | :--- | :--- | :--- |
| Files on the guest | `MCP9X.EXE`, `MCP9X.INI` | plus `MCP9X.VXD` | same files |
| System changes | one `RunServices` value | none beyond Minimal: the driver is loaded on demand and unloaded with the daemon | static driver registration; one UART dedicated to MCP9X; null-modem cable to the bridge host |
| Transport | TCP | TCP | TCP plus RS-232 |
| Tools | `UI`, `COM`, `REG`, `PROC`, `FS`; Ring 3 `HW` (ports, logical volume sectors, volume locks) | plus physical memory, atomic I/O sequences and the unvirtualized port view, physical sectors, driver reset | plus heartbeat, Ring 0 fault capture, and the monitor when TCP is dead |
| Own kernel code | none | yes | yes |
| Reset while USER is blocked | manual, by the operator | driver reset | driver reset |

Rules:
* **Minimal is the reference product.** Network-only Minimal must carry everyday use by itself, safely: no kernel code, no boot-time change beyond the autostart entry, hardware write classes off by default. Features are specified, built, and tested for Minimal first.
* **One protocol, one bridge.** The profile is discovered through the `SYS_HELLO` capabilities. The bridge lists the same tools for every guest. Before it sends a request, it refuses a call that the connected guest cannot serve, and names the capability that the guest lacks; a command that the daemon cannot serve returns `MCP9X_E_UNSUPPORTED`.
* **Upgrades are additive.** Going from Minimal to Full adds one file. Adding the serial channel adds one registration and a cable. Installing a higher layer never changes the behavior of a lower one.

### 3.2. Installation
* **Minimal:** copy the two files and run `MCP9X.EXE /install`. It writes the `RunServices` value, stops a daemon that is running (this program from an earlier start, or a copy in another directory) and starts the daemon from its own file. No reboot is needed. `/install` then waits for the result of the worker and reports it:
  * **Status window.** Without `/quiet`, a window appears as soon as `/install` has read `MCP9X.INI` and written the value, and says what `/install` is doing: stopping the daemon that is running, then starting the daemon and waiting until it listens on its port. It is a topmost window, it handles its messages while `/install` waits, and it is closed before the result box is shown. `/uninstall` shows the same window while it stops a daemon that is running.
  * **Result of the bind.** The worker writes into the memory that it shares with the supervisor whether it listens, is trying a port that is in use, or has given up, and the Winsock error. The supervisor clears these fields before it starts a worker. The memory of a stopped daemon exists for as long as another process has a view of it, so `/install` clears the fields of such a block before it starts the daemon, and its wait reads only the result of that daemon's worker. This is a contract between the worker, the supervisor and `/install` in one executable, and is not part of the protocol. `/install` ends its wait when the worker listens or has given up, or when the supervisor that it started has ended. A `Bind` address that the machine does not have ends the wait at once. A port that is in use is tried for 30 s, as at every start of a worker, and after the first 3 s of that time the status window says so and counts the seconds that are left. The port of a worker that has just ended is in use for a moment too, so the window does not report a port in use before those 3 s are over. Without a result `/install` ends its wait after 35 s.
  * **`/install` stops a daemon that does not listen.** When the worker cannot listen or gives no result, `/install` stops the daemon that it started, so that no worker is started again in the background. A daemon that still exists 15 s after `/install` has asked it to stop ends as soon as it can, and the box says that it has not stopped yet. The `RunServices` value stays. The daemon that ran before `/install` is not started again.
  * **Result box.** It names the cause and the next step: the Winsock error number, what it means (the `Bind` address is not an address of this machine; the port is in use by another program) and what to change in `MCP9X.INI`. When `/install` has written the value and the daemon that it started does not listen, the box also says that `/install` has set the daemon to start with Windows, so that it will be started the next time Windows starts, and names `MCP9X.EXE /uninstall` as the way to undo that. `/quiet` shows neither the status window nor the box.
  * **Exit status of `/install`.** With 2 to 6 the `RunServices` value is written.
    * 0: the daemon listens.
    * 1: nothing was installed (`MCP9X.INI` is missing or unusable, or the value could not be written).
    * 2: a daemon that was running did not stop.
    * 3: the daemon could not be started, ended without a result or gave none within 35 s.
    * 4: the `Bind` address is not an address of this machine (Winsock error 10049).
    * 5: the port is in use (Winsock error 10048). The worker has given up, or it still tries the port when the 35 s are over.
    * 6: the worker has given up with another Winsock error.

  `MCP9X.EXE /uninstall` removes the value and stops the daemon; deleting the two files completes the removal. `MCP9X.EXE /stop` stops the daemon without removing the value and shows no window; replacing the executable needs this switch. `/stop` and `/uninstall` return when both processes of the daemon have ended, or after 15 s with the exit status 1. The boxes of `/install` and `/uninstall` are topmost windows and do not take the focus by force.
* **Full:** additionally place `MCP9X.VXD` next to the executable and set `Driver=1` in `MCP9X.INI`. No reboot. The daemon loads the driver at start and reports the result in `SYS_HELLO`. A missing or failing driver downgrades the session to Minimal instead of stopping the daemon.
* **Emergency serial add-on:** `MCP9X.EXE /install-serial` registers the driver for static loading and records the UART base and IRQ; a reboot is required. `/uninstall-serial` reverts it.
* No installation step enables a write class (section 6).

### 3.3. Failure Model
The architecture is judged by what still works in each failure state. The bridge derives the state from TCP behavior alone: answered, accepted but silent, refused, or timed out. A refused connection is itself proof that the guest's Ring 0 network stack is alive. An ICMP echo is an optional refinement of the timed-out case, and the heartbeat joins where the serial add-on is installed.

| State | Network-only view | Extra with the serial add-on | Recovery |
| :--- | :--- | :--- | :--- |
| Target window hung | The request fails with `MCP9X_E_TIMEOUT`; everything else works | None | Agent dismisses or terminates the target |
| `Win16Mutex` held (hung 16-bit task) | `SYS`, `HW` (ports, sectors, volume locks), `REG`, `FS`, process listing, and process memory work (measured, section 10, item 1); process launch and termination, the drive list (`FS_DRIVES`), `UI`, and `COM` fail with `MCP9X_E_UI_STALLED` | Heartbeat reports UI stall age | Full: driver reset after a volume flush. Minimal: manual reset, because a soft reset needs USER (terminating the owning task is experimental, section 10) |
| Worker process crashed | Connection refused; the supervisor restarts the worker within seconds, provided `Win16Mutex` is free | Heartbeat reports daemon age | Automatic restart; the bridge reconnects |
| Worker hung (`net` thread stuck) | Connection accepted but no answer | Heartbeat reports daemon age | The supervisor kills and restarts the worker; during a `Win16Mutex` stall the kill completes only when the stall ends |
| Ring 0 fault, hard hang, or power loss | Connection times out; an echo, where available, goes unanswered too | Fault record and polled monitor after a captured fault; silence after a hang with interrupts disabled | Manual reset by the operator (an automated reset line is deferred, Phase 6) |

A machine in the suspend state of its power management looks like the last row from the network until a key press or another wake event ends the state. Retail Windows 95 fails every open socket of a program when it suspends; the daemon then opens its sockets again and the bridge reconnects (measured, `docs/TESTING.md`; section 10, item 15).

---

## 4. Component Scope

### 4.1. `MCP9X.EXE` (Ring 3 Daemon)

#### 4.1.1. Thread Model
On Windows 9x, USER and GDI are 16-bit code behind thunks, and every thunk acquires `Win16Mutex`. A hung 16-bit task that never yields keeps that mutex, and any thread that then calls into USER blocks before a timeout can start. The thread model therefore keeps the network path out of USER entirely.

| Thread | May call | Executes |
| :--- | :--- | :--- |
| `net` | KERNEL32, WSOCK32. Never USER32, GDI32, or OLE32 (including helpers such as `wsprintf` and `LoadString`) | All socket I/O, framing, authentication, dispatch, deadlines; every `SYS` command except the soft reset; the check and the acceptance of the hard reset; `HW` commands that cannot wait (ports, I/O sequences, physical memory) |
| `io` | KERNEL32, ADVAPI32 | `REG`, `FS`, process listing, sector I/O, volume locks: anything that can wait on a device or may turn out to take `Win16Mutex` |
| `exec` (fixed pool of four) | KERNEL32 | `CreateProcess`, which blocks while `Win16Mutex` is held |
| `ui` | USER32, GDI32 | Window tree, menus, control messages, capture, synthetic input; hands the soft reset to the `reset` thread |
| `reset` | USER32 (`ExitWindowsEx` only) | The soft reset. Without `EWX_FORCE` the call returns only after every program has answered, and the `ui` worker has to stay free for the dialogs of those programs |
| `hard-reset` (Phase 4) | KERNEL32 only | The driver reset (4.2.3). It has an event and a busy flag of its own, so a soft reset that has not returned does not delay it |
| `com` | OLE32, OLEAUT32 (main STA with message pump) | Object lifecycle and `IDispatch` calls |

Rules:
* **Sockets:** every socket is non-blocking (`ioctlsocket(FIONBIO)`). The `net` thread runs a single `select()` loop with a 100–250 ms timeout, which also drives the deadline checks. `WSASetBlockingHook` and `WSAAsyncSelect` are never used. The Winsock documentation ties pseudo-blocking and its message-pumping default hook to 16-bit Winsock 1.1. Measured with `HANG16.EXE` on retail Windows 95 and on 98 SE (section 10, item 1): `select()` with a timeout, `accept()`, `send()`, and `recv()` of 32-bit `WSOCK32` keep running while `Win16Mutex` is held, so the zero-timeout polling fallback is not needed.
* **Threads exist before the daemon serves:** `CreateThread` does not return while `Win16Mutex` is held, and a thread that ends is not signaled until the mutex is free (section 10, item 1). The worker creates `io`, `ui`, `com` (from Phase 3 on), `pulse`, `reset`, `hard-reset` (from Phase 4 on), and the four `exec` threads at startup, before its `net` loop serves, and never creates or ends a thread afterwards.
* **Calls kept off the `net` thread:** besides USER32, GDI32, and OLE32, the KERNEL32 calls that were measured to wait for `Win16Mutex`: `CreateThread`, `CreateProcess`, `TerminateProcess`, `LoadLibrary`, `GetWindowsDirectory`, `GetSystemDirectory`, and the profile API. What the `net` thread needs from them (`SYS_SYSINFO` data, optional entry points) is fetched once at startup.
* **Transport boundary:** the `net` thread reaches the wire through a narrow transport interface (open, read, write, wake). TCP is the only implementation in 1.0. The interface exists so that a Ring 3 serial transport (Phase 6) is an addition, not a rewrite.
* **Response path:** workers never send. They post finished responses to an outbound queue and wake the `net` thread with a one-byte datagram to a UDP socket that the `net` thread has bound to `127.0.0.1` on an ephemeral port and added to its `select()` set (Winsock 1.1 has no waitable socket events). On wake-up the `net` thread drains that socket until `WSAEWOULDBLOCK`, so many wake-ups collapse into one pass. One socket, no connection state.
* **Hand-off:** per-worker job queues guarded by a `CRITICAL_SECTION` plus an event. `ui` and `com` wait in `MsgWaitForMultipleObjects`, `io` in `WaitForSingleObject`. No `PostThreadMessage` or hidden-window signalling, because both enter USER.
* **Lock discipline:** the queue lock is held only to enqueue or dequeue, never across a USER or COM call.
* **Deadlines:** every request carries `timeout_ms` (at most `MCP9X_MAX_TIMEOUT_MS`, 600 s; a larger value counts as that). On expiry the `net` thread answers `MCP9X_E_TIMEOUT` or `MCP9X_E_UI_STALLED` and abandons the job. Whether a worker starts a job, whether its response or the status of the `net` thread answers the request, and whether the job is abandoned are decided under one lock, so each request gets one answer and both threads know which: a job whose worker has returned is answered with the response of the worker, also when its deadline passes before the `net` thread has sent it, and a job that is abandoned before a worker took it is never run. Jobs are reference-counted so a late worker can free them safely. An `exec` thread that misses its deadline is left to finish on its own; while all four are busy, further launches return `MCP9X_E_BUSY`. For the `com` worker the status also says whether the call was made (4.1.3): `MCP9X_E_TIMEOUT` for a request that has started, and for no other; `MCP9X_E_BUSY`, `MCP9X_E_UI_STALLED`, or `MCP9X_E_CANCELLED` for one that has not.
* **Liveness:** a `pulse` thread that runs no jobs calls one cheap USER function every 250 ms (`FindWindowA`, measured to wait for `Win16Mutex`, section 10, item 1) and stamps a tick when the call has returned. The `net` thread reports stall age in `SYS_HEALTH` and sets `MCP9X_FLAG_UI_STALLED` on every response while that stamp is stale (older than one second). Because the stamp does not come from the `ui` or `com` worker, a job that takes long for another reason (a window that does not answer, a modal dialog) is reported as a busy worker (`MCP9X_E_TIMEOUT`, then `MCP9X_E_BUSY`), not as a stall.
* **Separate `ui` and `com` threads:** an automation call blocked behind a modal dialog must not block the UI tools needed to dismiss that dialog.
* **Startup:** launched from `HKLM\Software\Microsoft\Windows\CurrentVersion\RunServices` (before logon). `RegisterServiceProcess` is resolved with `GetProcAddress`. No visible window. Settings live in `MCP9X.INI` next to the executable and are read once at startup with the daemon's own parser, because the profile API thunks to 16-bit code (measured: `GetPrivateProfileString` waits for `Win16Mutex`).
* **Supervision:** the first process is a small supervisor. It starts the worker and restarts it after a crash, or after a hang of its `net` thread (the worker stamps a named shared counter on every loop pass). `MaxRestarts` (20) bounds the restarts that follow one another; a worker whose `net` thread has run for 60 s starts the count again, so a worker that a request ends from time to time does not use the restarts up. `SetErrorMode` and an unhandled-exception filter in the worker keep fault dialogs from blocking the restart.
  * The replacement is started only after the old process handle is signaled. The new worker retries `bind()` with back-off instead of setting `SO_REUSEADDR`, which on Windows lets a second socket take over a port that is still in use.
  * A restart needs a free `Win16Mutex`: process creation and the statically imported `USER32` both depend on the 16-bit subsystem. A worker that dies during a stall comes back only when the stall ends. The same holds for ending one: `TerminateProcess` waits for the mutex, and the handle of a process that exits is not signaled before the stall ends (section 10, item 1).

#### 4.1.2. Window & GUI Management (Semantic "Spy++")
1. **Enumeration:** window and control hierarchies (`EnumWindows`, `EnumChildWindows`) filtered by visibility and state (`IsWindowVisible`, `IsWindowEnabled`, `GetDlgCtrlID`, class name, caption). Results are depth-limited and filterable to keep tool output small.
2. **Text:** read with `SendMessageTimeout(WM_GETTEXT)`; `GetWindowText` does not query controls owned by other processes.
3. **Menus:** inspect and trigger items (`GetMenu`, `GetMenuItemInfo`, `WM_COMMAND`) without simulated clicks. Send `WM_INITMENU` and then `WM_INITMENUPOPUP` before reading item state, since many applications update enable/check state, and some their items, there (the Registry Editor adds Edit > Modify only after `WM_INITMENU`, and only while its value list has the keyboard focus, so the daemon can also set the focus). Refuse `WM_COMMAND` for a disabled item unless the request asks to force it. A menu bar that is a toolbar and not a window menu (Explorer of the Internet Explorer 4 shell and later) is not covered (section 10, item 14).
4. **Standard controls:** direct interaction (`BM_CLICK`, `WM_SETTEXT`, `CB_SETCURSEL`, etc.). `EM_GETLINE` is refused on Windows 9x: sent from the daemon it ends the worker process (section 10, item 13); `WM_GETTEXT` gives the same text.
5. **Common controls** (`SysListView32`, `SysTreeView32`, `SysTabControl32`, `SysHeader32`, `ToolbarWindow32`): their messages carry pointers that the system does not marshal across processes, and Windows 9x has no `VirtualAllocEx`. Place the item structure and text buffer in a `CreateFileMapping(INVALID_HANDLE_VALUE, ...)` view; on 9x such views live in the shared arena (at or above `0x80000000`) and are valid at the same address in every process. A message from `WM_USER` up is never sent with a buffer in the daemon's private memory: the control would use the address in its own process. A view that a timed-out message pointed to is set aside until its window answers again or is gone, because the window can still write to it.
6. **Hang protection:** every cross-process message goes through `SendMessageTimeout` with `SMTO_ABORTIFHUNG` (200–500 ms default, overridable per request). This covers a hung target window only; a held `Win16Mutex` is handled by the thread model in 4.1.1.
7. **Fallback for custom-drawn UI:** `ui_capture` (window or screen as a raw DIB with simple RLE, sent as a multi-frame response, see 5.2; the bridge encodes PNG) and `ui_send_input` (`keybd_event` / `mouse_event`, `SendInput` where available). Used only when the semantic tools return nothing useful (owner-draw, windowless toolkits, games, skinned installers). Text is typed through `VkKeyScanA`, honoring its shift-state byte (Shift, Ctrl, Alt; AltGr arrives as Ctrl+Alt), because Windows 9x has no Unicode key events. A text with a character that the active layout cannot produce directly (no key, or dead-key sequences) is posted as a whole as `WM_CHAR` messages to the focused window instead: a posted character overtakes key events that the window has not read yet, so the two ways are not mixed in one text.

#### 4.1.3. COM / OLE Automation Bridge
* The `com` thread is the only thread that initializes COM (`CoInitialize(NULL)`), which makes it the process's main STA, as legacy single-threaded in-process servers require. Startup order for Phase 3: the `com` thread starts first, and the startup waits for an event that this thread sets after `CoInitialize` has returned; the `ui` thread and the `net` loop start after that. The main STA is the first apartment that a thread of the process initializes, and with this order no code on another thread (a library that a shell call loads on the `ui` thread, for example) initializes COM before the `com` thread.
* Generic plain-C dispatch via `IDispatch` (`CoCreateInstance`, `GetIDsOfNames`, `Invoke`). Known pitfalls to implement up front:
  * property put needs the named argument `DISPID_PROPERTYPUT` (`DISPATCH_PROPERTYPUTREF` for object values);
  * arguments are passed in `rgvarg` in reverse order;
  * omitted optional arguments are passed as `VT_ERROR` with `DISP_E_PARAMNOTFOUND`;
  * `EXCEPINFO` (including deferred fill-in) is returned in the error payload.
* **`VARIANT` serialization, stage A:** `VT_EMPTY`, `VT_NULL`, `VT_I2`, `VT_I4`, `VT_R4`, `VT_R8`, `VT_CY`, `VT_DATE`, `VT_BSTR`, `VT_BOOL`, `VT_ERROR`, `VT_UI1`, `VT_DISPATCH`. A value of `VT_UNKNOWN` is sent as an object when its object has `IDispatch`. **Stage B:** one- and two-dimensional `SAFEARRAY` of `VARIANT`; in a result also of one of the stage A types or of `VT_UNKNOWN`. Any other type is coerced with `VariantChangeTypeEx(VT_BSTR)` under a fixed locale and flagged as coerced (the function is in OLEAUT32 of every system on which the imports were read, Windows 95 retail among them: `docs/TESTING.md`, M10). A value that the function does not convert is reported with its type and without a value. Which types it converts depends on the system: measured with `VT_UI2`, `VT_UI4` and `VT_I1`, the daemon got the text of all three on Windows 98 SE and of none on Windows 95 retail (2026-12-18, `docs/TESTING.md`, "Values and `COM_INVOKE`").
* **Handle table:** opaque 32-bit handles (index plus generation counter), owned by the session and released when it ends. The counters start at random values in each worker process, and the bridge keeps the handles of its session and sends no other, so a handle from before a reconnect is not taken for another object. `COM_RELEASE` removes the entry before it calls `Release`: the handle is used up when the command starts, and an exception inside `Release` leaves no entry with a bad pointer.
* **Blocked calls:** an out-of-process `Invoke` pumps messages while it waits. Because requests arrive through a queue rather than as window messages, a new request cannot re-enter a call in progress. The daemon does not end a call (section 10, item 20). When the deadline expires, a request that has started fails with `MCP9X_E_TIMEOUT`, and the `com` worker reports `MCP9X_E_BUSY` until the call returns; a request that has not started gets `MCP9X_E_BUSY` or `MCP9X_E_UI_STALLED` and is never run. `SYS_CANCEL` follows the same line: `MCP9X_E_TIMEOUT` for a request that has started, `MCP9X_E_CANCELLED` for one that has not. So `MCP9X_E_TIMEOUT` is the one status that leaves a call running, and the status tells a client whether the call was made. An `IMessageFilter` repeats a call that a busy server rejected as long as the next try comes before the deadline and the request has not been answered meanwhile (a `SYS_CANCEL`, the end of its session).
* **Late result:** the response of a request that was answered with `MCP9X_E_TIMEOUT` is kept in the daemon when its call returns, one per session, until the next one replaces it; `COM_RESULT` returns it without removing it. Every command that enters OLE or the object goes this way (`COM_CREATE`, `COM_GET_ACTIVE`, `COM_INVOKE`, `COM_MEMBERS`, `COM_RELEASE`): the release of the last reference to a busy local server waits as a call does (decided 2026-12-16 from M7). Objects in a late result are marked in their handle-table entries and become handles of the session with the first `COM_RESULT` that returns them; a result that is replaced unread has its objects released. `SYS_HEALTH` reports `HEALTH_COM_BUSY` and `HEALTH_COM_RESULT`; there is no event for it.
* **Session end and stop:** the `com` thread releases the objects of an ended session between requests. That can wait for a busy server too, so `SYS_HEALTH` reports the worker as occupied for that time (`HEALTH_COM_BUSY`). A request of the next session is not refused for it: it waits in the queue, the thread makes the release before it starts the request, and a request whose deadline passes meanwhile gets `MCP9X_E_BUSY` as one that was not run (changed 2026-12-18 from a refusal at once, which the first request after a session with objects of a local server met in up to every round: `docs/TESTING.md`, "The first COM request of a session"). The state behind it lives in a module of the `net` thread. `/stop` waits a short time for the `com` thread and then ends the process without the releases.
* **Server processes are not ended by the daemon** (decided 2026-12-16 from M6): it cannot know which process is a server that only it uses. A server left behind by a worker that ended is documented in `docs/PROTOCOL.md`, and the bridge points to `proc_list` and `proc_kill`. Measured with the worker of the daemon as the client on 2026-12-18 (Windows 95 retail and Windows 98 SE, `docs/TESTING.md`): the server ran on, and the next worker got its objects from that process.
* **Start:** the startup waits for the `CoInitialize` of the `com` thread for a limited time, shorter than the supervisor allows a worker to start. When the time passes or the call fails, the daemon serves without `CAP_COM`.
* **Write class:** `COM_CREATE`, `COM_GET_ACTIVE`, and `COM_INVOKE` need `W_GENERAL` on the daemon. COM calls cannot be split into reading and changing ones: a property get runs code of the server, and creation starts processes.
* **In-process servers** run inside the worker process. Their objects run on the `com` thread, which has a stack of 1 MB for them, unless OLE puts an object on a thread of its own: on Windows 98 SE the object of a server with the `ThreadingModel` `Free` ran on another thread (M12). The calls that make, call and release an object are wrapped in SEH, and a crash that still gets through is handled by the supervisor (4.1.1). When the session holds no object after a release, the daemon calls `CoFreeUnusedLibraries`, so that OLE unloads the servers that have no object left, and once more 11 minutes later: Windows 98 SE unloaded a server with the `ThreadingModel` `Both` or `Free` only in a call made that long after the release (M12). That call is not wrapped: an exception of `DllMain` at the unload did not reach a handler around it, and after an exception of `DllCanUnloadNow` that a handler took, Windows 98 SE left the server loaded (M13). Such an exception ends the worker, which holds no object of the session then, and the log names the module. A call into one that never returns keeps the `com` worker occupied until the worker process ends, for which a release build has `sys_reset` only; a command that restarts only the worker is on the backlog (Phase 6).

#### 4.1.4. Registry, Processes & File System
* Read and modify registry keys and values (`RegOpenKeyEx`, `RegQueryValueEx`, `RegSetValueEx`).
* File operations: LFN directory listing, metadata, and chunked read/write without state in the daemon (`FS_READ` / `FS_WRITE`: path, offset, length).
* Spawn processes (`CreateProcess`) on the `exec` threads (4.1.1), always with `bInheritHandles = FALSE`: file redirection needs no inherited handles, and no child can end up holding one of the daemon's handles. Output of console and DOS programs is captured by redirecting to a temporary file (`COMMAND.COM /C prog > file`), because pipe redirection of 16-bit children is unreliable on 9x. Captured output is in the OEM code page and is tagged as such (5.2). Launching depends on the 16-bit subsystem, DOS programs most of all, so it is unavailable during a `Win16Mutex` stall.
* Inspect running processes/threads (`Toolhelp32`) and virtual process memory (`ReadProcessMemory` / `WriteProcessMemory`), on the `io` worker.

#### 4.1.5. Hardware Access Without the VxD
These paths are the hardware tools of the Minimal profile, and they work the same in the Full profile, with the driver loaded or not.
* **I/O ports:** Win32 code on 9x can execute `in`/`out` directly. Ports trapped by a VxD (PIC, DMA, keyboard controller, COM/LPT, sound card emulation) show virtualized state, not the device.
* **Logical volume sectors** through `VWIN32.VXD`: `VWIN32_DIOC_DOS_DRIVEINFO` (`Int 21h/7305h`, OSR2 and later, required for FAT32) and `VWIN32_DIOC_DOS_INT25` / `_INT26` (FAT12/16, including retail 95).
* **Volume locks** through `VWIN32_DIOC_DOS_IOCTL`: `Int 21h/440Dh` minor codes `4Ah`/`6Ah` (logical volume) and `4Bh`/`6Bh` (physical drive), device category `08h`. The daemon passes `08h` for FAT32 volumes too: Windows 98 SE granted the lock call with it on a FAT32 volume (`docs/TESTING.md`), and category `48h` is not used. The daemon of the Minimal profile makes the calls for a logical volume only: the lock of a physical drive is offered with the physical sectors of the driver (4.2.4), which are its only use.
* **Lock level policy:** level 0 (exclusive, no open files on the volume) is the default. The level 1–2–3 hierarchy, needed for volumes with open files, can deadlock when taken from 32-bit code on retail Windows 95 (KB Q176905, fixed in OSR2). The daemon offers level 1 on Windows 98 SE only, the only system on which it was measured; another system is added after a measurement on it, made with a build that offers the level there. A session holds level 1 at most. The daemon takes levels 2 and 3 inside one sector write and gives them back before it answers. The Win32 SDK says that direct writes to a volume with open files should be made only at level 3, and it wants all the code of a level 3 lock inside the processing of one message. On Windows 98 SE the level 2 request that a client sent as a request of its own got no answer, and the desktop did not react to a key press afterwards (section 10, item 10). The permissions of level 1 decide whether Windows allows or fails the writes of other programs while the lock is held; the default of the bridge allows them. When Windows refuses an unlock call, the daemon keeps its record of the lock. It makes the call again for the lock of a session that has ended and for a level above 1 that a sector write could not give back; the second is the one case in which a level above 1 stays held after a response. Lock and sector commands run on the `io` worker under a deadline.
* The `HW` commands of this section are the same in both profiles, and the daemon serves them from Ring 3 in both: loading the driver does not change what a port read returns (3.1, "Upgrades are additive"). A caller that wants to access the port itself, bypassing the virtual device drivers, asks for the Ring 0 path in its request (4.2.3). `SYS_HELLO` reports whether the guest has that path.

### 4.2. `MCP9X.VXD` (Ring 0 Driver)
Present only in the Full profile. Nothing in 4.1 depends on it.

#### 4.2.1. Driver Lifecycle
* **One binary, two load modes:**
  * **Dynamic** (default for the Full profile): loaded by `MCP9X.EXE` via `CreateFile("\\\\.\\MCP9X.VXD", ...)` with `FILE_FLAG_DELETE_ON_CLOSE` and unloaded when the daemon exits; handles `Sys_Dynamic_Device_Init` and `Sys_Dynamic_Device_Exit`. Leaves no boot-time footprint. A measurement with a probe driver on seven systems (2026-12-24, `docs/TESTING.md`, "Phase 4, step 1") showed that an open by the full path of the file (`\\.\C:\MCP9X\MCPPROBE.VXD`) loads the driver, and that Windows unloads it when the last handle is closed or the process that has the only handle is ended by force. The form without a directory was not tried. The probe driver called no service of Windows.
  * **Static** (only for the serial add-on, 4.2.5): `device=MCP9X.VXD` in `[386Enh]` of `SYSTEM.INI`, or a `StaticVxD` value under `HKLM\System\CurrentControlSet\Services\VxD\MCP9X`. Handles `Sys_Critical_Init`, `Device_Init`, `Init_Complete`, and `System_Exit`.
* The daemon first opens `\\.\MCP9X` (an already loaded static instance) and falls back to dynamic loading. Without a driver it runs as the Minimal profile.
* `W32_DEVICEIOCONTROL`: `DIOC_OPEN` returns success, `DIOC_CLOSEHANDLE` releases session state, and `MCP9X_IOCTL_GET_VERSION` lets the EXE and VxD reject mismatched builds.
* Format `DDB_Name` as an exact 8-character uppercase space-padded string (`"MCP9X   "`).
* **Input validation:** every IOCTL checks buffer pointers, lengths, and structure versions before use. A bad pointer from Ring 3 is a Ring 0 page fault.
* **No code-execution primitive:** the driver deliberately offers no "call this address" IOCTL.

#### 4.2.2. Physical Memory Access (Avoiding VMM Linear Address Leaks)
* Avoid repeated `_MapPhysToLinear` calls, which can gradually exhaust system linear address space over long sessions.
* Reserve a fixed linear address window (e.g., 64 KB / 16 pages) at driver init via `_PageReserve(PR_SYSTEM, 16, PR_FIXED)`.
* Map target physical frames into the window via `_PageCommitPhys(..., PC_INCR)`, copy, and unmap via `_PageDecommit`. One mapping operation at a time.
* **No blocking while mapped:** before mapping, the caller's buffer is pinned with `_LinPageLock`, which also rejects an invalid range. Frames are then mapped, copied, and unmapped with no page fault or reschedule possible in between, and the buffer is unlocked afterwards. A small locked bounce buffer is the fallback if pinning proves unreliable. A read spanning several pages is still not atomic across pages: live RAM can change between them.
* **Contract note:** the DDK defines `_PageCommitPhys` for pages outside the memory manager's control (device memory) or otherwise owned by the caller. Mapping VMM-managed RAM is outside that contract. It is therefore mapped read-only by default; writing to managed RAM adds `PC_WRITEABLE` only under the `W_PHYSMEM` write class (section 6). The DDK also states that pages committed this way have no pager, which fits `_PageDecommit` merely removing the mapping; the Phase 4 soak test confirms it per OS version.
* **Address classes:** classify each frame with `_GetPhysPageInfo` as managed RAM, device memory, or ROM. Reads of device memory need an explicit request flag because some registers change state when read.
* **Linear kernel addresses** need no mapping: the range is validated first (e.g., `_PageCheckLinRange`), then copied.

#### 4.2.3. Hardware I/O Ports
* IOCTLs for single 8/16/32-bit `in` and `out`. Ring 0 I/O is never trapped, so these show the real device. Writes need the `W_PORT` write class (section 6). In the bridge they are the argument `ring0` of the two port tools, not tools of their own.
* **Atomic sequences (`HW_IO_SEQ`):** a short list (up to 64 steps) of port reads and writes executed with interrupts disabled, saving and restoring the index register around the sequence. Required for index/data register pairs that a live driver also uses: PCI configuration mechanism #1 (`0xCF8`/`0xCFC`), CMOS (`0x70`/`0x71`), VGA, and indexed chip registers such as the Envy24/ICE1712 indirect set.

* **Driver reset (`SYS_RESET`, hard mode):** the machine is reset without a shutdown of Windows. The mode has to work while `Win16Mutex` is held, and after a soft reset that has not returned.
  1. **Acceptance.** `dispatch()` on the `net` thread handles the hard mode itself, before it looks the command up in `g_routes` and calls `route()`. `route()` refuses a request for the `ui` worker during a stall and while an abandoned call still occupies that worker, and otherwise queues it behind the call that runs. `dispatch()` checks the write class (`MCP9X_E_DENIED` without `W_GENERAL`), the driver (`MCP9X_E_UNSUPPORTED` without `CAP_HARD_RESET`) and the busy flag of the hard reset (`MCP9X_E_BUSY`), signals the `hard-reset` thread and answers `MCP9X_OK`. The `net` thread calls neither the flush nor the pulse. The soft modes 0 to 2 keep their path.
  2. **The `hard-reset` thread** (4.1.1) waits 500 ms, so that the `net` thread can send the answer first. It then makes two device control calls. The first arms a time-out in the driver. Between the two calls the thread writes the remaining log lines to `MCP9X.LOG`, calls `FlushFileBuffers` and closes the file; if one of these calls does not return, the time-out still resets the machine. The second call flushes and pulses.
  3. **The driver** calls `IFSMgr_VolFlush` for the fixed drives that the daemon found when it started, never for units 0 and 1 (the diskette drives), and then pulses the reset line of the keyboard controller (`0xFE` to port `0x64`).
  4. **The time-out** (2 to 3 s) pulses the reset line itself when the flush has not returned. Its callback writes to the port and calls no other service. The driver cancels the time-out when a pulse has not reset the machine, and when it is unloaded, because the callback is code of the driver.
  5. **When the machine is not reset,** the second call returns with an error. The thread opens the log again, writes the error to it and clears the busy flag.

  Measured with the probe driver on the seven systems, without a flush (`docs/TESTING.md`, "Phase 4, step 1"): a device control call returns while `HANG16.EXE` holds `Win16Mutex`, and the pulse resets the machine in that state. Two points are open until the measurement of the flush is on record: whether `IFSMgr_VolFlush` returns in that state and what is on the disks after it, and which time-out service of VMM the driver uses.

#### 4.2.4. Raw Disk Access (Sector Level)
* **Logical volume sectors** are served from Ring 3 (4.1.5).
* **Physical sectors** (MBR, partition tables, unpartitioned space): the VWIN32 Int 13h control code fails on hard disks, so the VxD issues Int 13h itself in nested V86 execution (`V86MMGR_Allocate_Buffer`, `Push_Client_State`, `Begin_Nest_V86_Exec`, `Exec_Int`, `End_Nest_Exec`, `Pop_Client_State`), including the LBA extensions (`AH=41h/42h/43h`). The direct I/O Supervisor path (`IOS_SendCommand` with `IOR_READ` / `IOR_WRITE`) is deferred until a drive turns out to be unreachable through Int 13h.
* **What the Int 13h path really is:** when a protected-mode disk driver owns the drive, Windows is expected to route the virtualized Int 13h through the I/O Supervisor anyway, which keeps it serialized with normal disk traffic; only in MS-DOS compatibility mode does it reach the BIOS (verify, section 10). On first use per drive the driver probes `AH=41h` and `AH=48h`, falls back to CHS below 8.4 GB when the extensions are missing, and refuses sectors beyond the reported size or beyond 2^28 (137 GB), which the stock IDE driver cannot address.
* **Write policy:** sector writes never bypass locking. A write to a mounted volume requires a held volume lock under the level policy of 4.1.5; otherwise VFAT/VCACHE and the raw write overwrite each other. Physical writes additionally require the physical-drive lock. All sector writes need the `W_SECTOR` write class.
* **Read caveat:** raw reads of a mounted volume can be stale relative to the cache; a flush option is offered.

#### 4.2.5. Out-of-Band Emergency RS-232 Channel (Optional Add-On)
Optional. It requires the Full profile with the driver loaded statically, a dedicated UART, and a null-modem cable to the bridge host. Users who are served by what the network offers skip this section entirely.

Purpose: stay reachable when the daemon or the TCP stack is dead, and capture Ring 0 faults. It is not needed for `Win16Mutex` stalls, which the TCP path survives (4.1.1).

* **Port ownership:** the chosen UART (`0x3F8`/IRQ4 or `0x2F8`/IRQ3) stays enabled, with fixed resources in the BIOS and enabled in Device Manager, so it keeps decoding and its resources stay reserved. At `Init_Complete` the driver takes exclusive ownership through VCOMM port contention (`_VCOMM_Acquire_Port`; the contention handler for COM ports is `*VCD`), virtualizes the IRQ, and reprograms the UART from scratch, since boot-time probing by the COM enumerator or the mouse driver can leave it in any state. Fallbacks, in order: bind the port's device node to an INF that loads no port driver; use an add-in UART that Windows does not enumerate. Disabling the port in Device Manager is not part of the design: on Windows 95 a disabled port stays reachable (KB Q130378), while ACPI-era firmware may switch it off.
* **Self-test:** after takeover the driver checks the UART (scratch register, internal loopback through `MCR` bit 4, FIFO detection through `IIR`) and reports the result in the `SYS_HELLO` capabilities, so a missing emergency channel is visible rather than silently dead.
* **Heartbeat:** once per second, from a `Set_Global_Time_Out` callback, a 14-byte mini-frame (5.5): sequence number, uptime, daemon age (the daemon pets the driver once per second via IOCTL), UI stall age, and flags. It is written in one burst with interrupts disabled, and only when the transmitter is empty (`LSR.THRE`), so it never waits and fits the 16550A FIFO.
* **Transmit ownership:** one sender at a time. The monitor sets `tx_busy` (locked data) for the whole of a response. The heartbeat is skipped while `tx_busy` is set and for 2 seconds after the last received command byte, because an active exchange already proves the driver is alive. No heartbeats are sent in polled fault mode.
* **Monitor core:** one self-contained routine in locked code and data that calls no VMM services. Commands: fault record and register frame, guarded linear read, physical read, port `in`/`out`, `MON_CONTINUE`, reset.
* **Entry A — UART interrupt:** the receive interrupt (via `VPICD_Virtualize_IRQ`) runs the monitor at interrupt time. This works whenever interrupts are enabled, including a dead Ring 3 and Ring 0 loops. Responses are transmitted by polling with the UART interrupt masked and acknowledged, so other interrupts keep running during the roughly 50 ms a full 512-byte response takes.
* **Entry B — fault hooks, polled mode:** on a captured fault the handler stores the frame and serves the monitor by polling the line status register with interrupts off, until the host sends `MON_CONTINUE` (chain to the previous handler, i.e. the normal blue screen) or a reset.
  * `Hook_Invalid_Page_Fault` covers invalid page faults the system could not resolve, including those caused by VxDs (`IPF_VMM` in `IPF_Data`).
  * `Hook_VMM_Fault` covers the other Ring 0 faults (`00h`, `06h`, `0Ch`, `0Dh`). It is installed **during `Sys_Critical_Init`**, which places it after the VMM's own handlers (last chance); installed later it would run first and see every fault. This is the second reason for static loading.
  * `Log_Fault_Call_Out` (hooked with `Hook_Device_Service`) is evaluated as a low-risk first stage that only records faults the VMM is about to report.
  * NMI and hardware interrupts are never hooked through these services.
* **Memory rules at interrupt and fault time:**
  * ISR, monitor, ring buffer, and fault record live in locked segments.
  * Physical reads use a dedicated page, separate from the window in 4.2.2, reserved, committed, and locked with `_LinPageLock` at init so its page table is always present. It is remapped by rewriting its PTE and flushing the TLB (CR3 reload; `INVLPG` on 486+).
  * Guarded linear reads check the PDE and PTE present bits before touching each page.
  * Both rely on the page-table self-map, located at init by finding the self-referencing page-directory entry (expected at index `0x3FE`, tables at `0xFF800000`). If the check fails, memory reads are disabled in the monitor.
* **Limits:** a hang with interrupts disabled is invisible from inside. The bridge sees the heartbeat stop and reports that a manual reset is needed. An NMI break-in (ISA `IOCHK#` switch, `Set_NMI_Handler_Addr`) is a deferred extension (Phase 6).

### 4.3. `mcp9x-bridge` (Host)
* **MCP server:** stdio transport first; Streamable HTTP optional. The legacy HTTP+SSE transport is deprecated and not implemented.
* **Session:** connect, `SYS_HELLO`, authentication, capability discovery, automatic reconnect.
* **Profile awareness:** the bridge registers its tools when it starts, before the first session with a guest, and compares the capabilities that a tool needs with those of the guest at each call (3.1). A call that needs a capability of the Full profile on a guest without it gets the status `profile` in the audit log (below). The serial transport is an optional module; without it the bridge has no serial dependency.
* **Translation:** ANSI code page and UTF-16 to UTF-8, DIB to PNG, chunk reassembly, compact tool output (depth limits, filters, pagination).
* **Tool surface:** read-only and destructive operations are separate MCP tools, marked with tool annotations (`readOnlyHint`, `destructiveHint`) so a client can auto-approve reads and prompt for writes. Operations that need the driver have separate tools (physical and kernel memory, I/O sequences, whole hard disks), except where the driver adds a variant of a call of the Minimal profile: the argument `ring0` of the port tools and the mode `hard` of `sys_reset`. `docs/AUDIT.md`, "The tools of the Full profile", lists them with their capabilities; the names and the division into tools are fixed before the audit measurement of Milestone A and stay as they are when the driver gets its commands.
* **File transfer:** `fs_upload` and `fs_download` copy a file between the bridge host and the guest in chunks (`FS_WRITE`, `FS_READ`), without the content of the file in the tool call or in its result (section 2, "File Transfers"). They work in one directory of the host, which the configuration of the bridge names (`host_dir`), and the bridge refuses both without that key (section 6). The daemon has no command for them.
* **Health tracking:** implements the state table in 3.3 from TCP behavior alone, which needs no privileges on the host. ICMP echo is an optional refinement (an unprivileged ICMP datagram socket on Linux, otherwise the system `ping`), and the heartbeat joins when the serial add-on is present. The state is exposed as a tool, so the agent can tell "window hung" from "UI stalled" from "machine unreachable".
* **Recovery ladder:** soft reset (`SYS_RESET`, `ExitWindowsEx` on the `reset` thread); then, in the Full profile, driver reset (4.2.3), which does not wait for a soft reset that has not returned; then the operator. When the guest needs a manual reset, the bridge says so in the tool result so the agent can ask the user, and keeps probing until the guest returns. An automated reset line is deferred (Phase 6).
* **Audit log:** every destructive operation is logged with its arguments. The log also counts the calls that the bridge refused because the guest lacks a capability of the Full profile (status `profile`), apart from the calls that the daemon answered with `E_UNSUPPORTED`, and writes the number of all calls when the bridge ends. The share of `profile` calls is the share of the calls that the Minimal profile does not cover; `docs/AUDIT.md` has the measure and its workload.
* **Implementation language:** open. Python with the official MCP SDK is the lowest-friction choice (`pyserial` only for the serial add-on) and runs unchanged on a dedicated Raspberry Pi later.

---

## 5. Binary Wire Protocol (`mcp9x_proto.h`)

### 5.1. Frame Header
TCP communication (default port `9800`) uses packed binary frames. All multi-byte fields are little-endian.

```c
#define MCP9X_PROTO_VERSION  1
#define MCP9X_TCP_PORT       9800
#define MCP9X_MAX_PAYLOAD    0x10000UL  /* Default cap; negotiated in SYS_HELLO */

#pragma pack(push, 1)
typedef struct {
    uint8_t  magic[4];     /* 'M','C','9','X' as bytes on the wire */
    uint8_t  version;      /* MCP9X_PROTO_VERSION */
    uint8_t  kind;         /* MCP9X_KIND_REQUEST, _RESPONSE, or _EVENT */
    uint16_t cmd_id;       /* Namespaced opcode; high byte is the namespace */
    uint16_t flags;        /* MCP9X_FLAG_* */
    uint16_t status;       /* Responses and events: MCP9X_E_*; requests: 0 */
    uint32_t req_id;       /* Request-response correlation ID; 0 for events */
    uint32_t timeout_ms;   /* Requests: execution deadline, 0 = default; else 0 */
    uint32_t payload_len;  /* Byte length of payload following the header */
} Mcp9xHeader;             /* 24 bytes */
#pragma pack(pop)
```

Flags: `MCP9X_FLAG_MORE` (the response continues in another frame with the same `req_id`), `MCP9X_FLAG_UI_STALLED` (set by the daemon while the `ui` thread is stalled).

### 5.2. Rules
* **Handshake:** the first frame must be `SYS_HELLO` (protocol version range, maximum payload, client nonce). The reply carries the chosen version, OS version and build, ANSI and OEM code pages, a capability bitmap (profile: driver absent, dynamic, or static; serial channel present; the `HW` features of the guest) with the enabled write classes, and a server nonce. `SYS_AUTH` follows; until it succeeds every other command returns `MCP9X_E_AUTH`. The payload layout of every command is in `docs/PROTOCOL.md`.
* **Bad frames:** wrong magic or version, or `payload_len` above the negotiated maximum, closes the connection. The length is checked before any allocation.
* **Multi-frame responses:** `MCP9X_MAX_PAYLOAD` and the negotiated maximum limit each frame, not the whole response. A larger response is sent as several frames with the same `req_id`, all but the last carrying `MCP9X_FLAG_MORE`, and the first frame's payload begins with the 32-bit total length. Frames of different responses may interleave; reassembly is by `req_id`. The total is bounded by a per-response ceiling advertised in `SYS_HELLO` (default 4 MB, enough for a 1024×768 capture at 32 bpp).
* **Strings:** 16-bit length prefix, no terminator. Every string field has a fixed encoding class: ANSI in the guest's code page for Win32 text, OEM for console and DOS program output, UTF-16LE for `BSTR` content. The bridge transcodes to and from UTF-8 using the code pages reported in `SYS_HELLO`.
* **Ordering:** requests may be pipelined; responses may arrive out of order and are matched by `req_id`.
* **Cancellation:** `SYS_CANCEL` names a `req_id` and is best-effort (the job is abandoned, as on deadline expiry). A request whose worker has already returned is answered with the response of the worker instead of `MCP9X_E_CANCELLED`.
* **Events:** `kind = EVENT`, `req_id = 0`, opt-in through `SYS_SUBSCRIBE`.

### 5.3. Command Namespaces (`cmd_id`)
| Range | Namespace | Contents |
| :--- | :--- | :--- |
| `0x00xx` | `SYS` | `HELLO`, `AUTH`, `PING`, `HEALTH`, `SYSINFO`, `CANCEL`, `SUBSCRIBE`, `RESET` |
| `0x01xx` | `UI` | Windows, controls, menus, Win32 messages, capture, synthetic input |
| `0x02xx` | `REG` / `PROC` / `FS` | Registry, processes (`Toolhelp32`), execution, file operations |
| `0x03xx` | `COM` | `IDispatch` bridge: `CREATE`, `GET_ACTIVE`, `RELEASE`, `INVOKE`, `MEMBERS`, `RESULT` |
| `0x04xx` | `HW` | I/O ports and sequences, physical memory, sectors, volume locks (Ring 3 or VxD backend) |
| `0x05xx` | `EVT` | Heartbeat, UI stall, process exit, fault record |
| `0x06xx` | `MON` | Serial add-on only: fault frame, guarded linear read, continue |

### 5.4. Status Codes
| Code | Meaning |
| :--- | :--- |
| `MCP9X_OK` | Success |
| `MCP9X_E_BAD_FRAME` | Malformed frame (the connection is closed) |
| `MCP9X_E_AUTH` | Not authenticated |
| `MCP9X_E_UNSUPPORTED` | Unknown opcode, or feature missing on this OS or backend |
| `MCP9X_E_BAD_ARGS` | Payload failed validation |
| `MCP9X_E_TOO_LARGE` | Requested or resulting data exceeds the per-response ceiling (an oversized single frame is a framing error instead) |
| `MCP9X_E_DENIED` | Write class disabled on the daemon |
| `MCP9X_E_TIMEOUT` | Deadline expired (target hung or call still pending). For a `COM` request: the call was started, and its result is kept for `COM_RESULT` |
| `MCP9X_E_UI_STALLED` | UI worker blocked, typically on `Win16Mutex` |
| `MCP9X_E_BUSY` | Worker or resource occupied (an abandoned request still runs, every `exec` thread is taken, a volume is locked already, a restart that was asked for has not run yet); the request was not run |
| `MCP9X_E_CANCELLED` | Cancelled by `SYS_CANCEL` |
| `MCP9X_E_WIN32` | Win32 failure; payload starts with the `GetLastError` value |
| `MCP9X_E_HRESULT` | COM failure; payload starts with the `HRESULT`, then the failed step, a caught exception code, the argument index, and the `EXCEPINFO` fields |
| `MCP9X_E_VXD` | Driver not loaded, or its IOCTL failed |

### 5.5. Serial Framing (Optional Add-On)
The same header travels over RS-232 inside a link layer that TCP does not need: `0x00`, then COBS-encoded header + payload + CRC-16/CCITT, then `0x00`. A receiver resynchronizes on the next zero byte. Exchange is stop-and-wait with payloads of at most 512 bytes. At 115200 8N1 the link carries about 11 KB/s, so a 64 KB memory read takes 6 to 7 seconds including framing overhead. The driver implements only `SYS_PING`, `SYS_HEALTH`, `SYS_RESET`, the `HW` read subset, and `MON`.

**Heartbeat mini-frame:** the heartbeat does not carry the 24-byte header. Its 11 raw bytes are: tag `'H'` (1), sequence (1), uptime in seconds (4), daemon age in seconds (1, saturating), UI stall age in seconds (1, saturating), flags (1), CRC-16 (2). With one byte of COBS overhead and the two delimiters it occupies 14 bytes on the wire. After COBS decoding the receiver tells the two frame types apart by shape: 11 bytes starting with `'H'`, versus at least 26 bytes starting with the magic. Anything that fails decoding or CRC is discarded, which also absorbs the garbage produced when Windows probes the port during boot. Transmit ownership rules are in 4.2.5.

---

## 6. Safety & Access Control
* **Profile safety:** the Minimal profile installs no kernel code, so the daemon itself cannot take the kernel down. With the hardware write classes at their default (off), an agent can do no more damage than any user-mode program can do to files, the registry, and other processes. Ring 0 features, and the risks that come with them, exist only where the user installed the driver.
* **Network exposure:** the daemon binds to the configured interface, serves one session, and accepts connections only from the configured bridge address. A new connection that passes `SYS_AUTH` replaces the open session, so a bridge whose connection was lost without a TCP reset can return at once. `SYS_AUTH` is a challenge-response over both nonces with a shared secret: HMAC-SHA-256 with a built-in SHA-256 (retail Windows 95 has no CryptoAPI), and each side proves to the other that it holds the secret. The secret is stored in `MCP9X.INI` and in the bridge configuration.
* **Write classes**, each disabled by default and enabled independently in **both** `MCP9X.INI` and the bridge configuration: `W_PORT` (port writes and sequences containing writes; a write to a reset register of the chipset resets the machine with no flush of the volumes, section 10, item 12), `W_PHYSMEM` (physical memory writes), `W_SECTOR` (sector writes), `W_PROCMEM` (`WriteProcessMemory`). Registry, file, and process operations are enabled by default and can be switched off as a group for a read-only deployment; the same switch covers creating, attaching to, and calling COM objects, checked in the daemon (4.1.3). For the commands that act on windows and play input, the bridge alone applies that switch (section 10, item 17): the daemon carries them out for any client that passed `SYS_AUTH`.
* **Files of the bridge host:** on behalf of an agent, the bridge reads and writes files of its host only through `fs_upload` and `fs_download`, and only in the directory that `host_dir` of its configuration names. Without the key it refuses both tools. A path that leaves the directory through `..` or through a symbolic link is refused, and `fs_download` writes to no symbolic link and replaces a file only when the call says so. The paths are checked when a call starts; a program of the host that changes the directory during a copy is not guarded against. `fs_download` needs no write class: the write classes protect the guest, and the limit to one directory protects the host.
* **Unattended recovery:** in `MSDOS.SYS` `[Options]`, set `AutoScan=0` and `BootWarn=0` so a reset does not stop at ScanDisk or the Safe Mode startup menu.
* **Driver hardening:** see 4.2.1 (validation, no code-execution primitive) and 4.2.2 (read-only mapping by default).

---

## 7. OpenWatcom Build & Coding Guidelines
* **Language & Naming:** English-only identifiers, comments, commit messages, documentation, and MCP tool descriptions (`snake_case` for C functions/MCP tools, `PascalCase` for typedef structs, `UPPER_SNAKE_CASE` for macros/opcodes).
* **Single source for opcodes:** command IDs, status codes, and flags are defined once (X-macro table or small definition file) and generate both `mcp9x_proto.h` and the bridge constants. The header must compile for the Win32 daemon, the VxD (no C runtime), and the host.
* **`MCP9X.EXE`:**
  * Static C runtime; system DLLs (`KERNEL32`, `USER32`, `GDI32`, `ADVAPI32`, `OLE32`, `OLEAUT32`, `WSOCK32`) imported normally. No redistributable packages.
  * PE subsystem version 4.0 (`runtime windows=4.0`).
  * Every build checks the import table against the retail Windows 95 export list. Typical leaks: `GetDiskFreeSpaceEx`, `GetFileAttributesEx`, `SendInput`. Optional APIs are resolved with `GetProcAddress`.
  * **C runtime usage rules** (from the import analysis in section 10, item 8):
    * `getenv`, `putenv`, and the `_mb*` case functions call `USER32!CharUpperA` / `CharLowerA`, so they are off limits on the `net` thread.
    * `assert` reports through `MessageBoxA` in a GUI-subsystem program. Release builds define `NDEBUG` and route fatal errors to the daemon's own handler.
    * `clock_gettime` and `clock_getres` rely on `GetSystemTimeAdjustment`, which Windows 95 exports but does not support. Use `GetTickCount`.
  * **Structured exception handling:** `_try` / `_except` (`<excpt.h>`). A function with `_try` saves only the registers that its own code changes, and after an exception that its `_except` block took, only EBP and ESP are restored, so its caller loses what it kept in the other registers (measured: `docs/TESTING.md`, "`_try` and `_except` of Open Watcom"). Every function with `_try` therefore calls an inline function declared with `#pragma aux ... modify [ebx ecx edx esi edi]`, which makes the compiler save and restore these registers in that function. `__saveregs` does not do this on a 32-bit target.
  * **Enumerations are `int`:** `CFLAGS` has `-ei`. By default the compiler gives an enumeration the smallest type that holds its values (1 byte for `TYPEKIND`), and the Win32 headers assume 4 bytes. Without the switch `FUNCDESC` and `VARDESC` have another size, and `TYPEATTR` keeps its size but has `cFuncs`, `cVars`, and `wTypeFlags` 2 bytes early; no warning says so. A module that uses these structures therefore checks `sizeof(TYPEKIND) == 4` at compile time. The switch changed no object file of the daemon of Phases 1 and 2 (measured: `docs/TESTING.md`, "The fixtures").
  * **Lead-byte-safe strings:** the daemon treats text as opaque byte strings with explicit lengths. Where it has to scan one (path separators, command lines), it steps with `IsDBCSLeadByte`, so a trail byte equal to `\` is never taken for a separator. This costs nothing now and is what a later Far East test would check.
* **`MCP9X.VXD`:**
  * `wlink` output `format windows vxd dynamic`; the DDB is exported as ordinal 1. `wlink` takes the module name of the LE file from the name of the output file, so the driver is linked as `MCP9X.VXD` and not renamed afterwards: a probe driver whose module name was neither the name in its DDB nor the name of its file stayed loaded after the close of its last handle (`docs/TESTING.md`, "The probe driver").
  * Compile without stack checks (`-s`) and without default libraries (`-zl`). No C runtime means no floating point and no 64-bit multiply/divide helpers. Ring 0 stacks are small: no large locals.
  * Separate locked code and data (ISR, fault handlers, monitor, their buffers), pageable code, and discardable init code via segment classes and `wlink` segment directives.
  * **Service wrappers (`#pragma aux`):** explicitly declare clobbered registers (`modify [eax ecx edx]`) and enforce `__cdecl` stack cleanup when calling VMM C services from code compiled with default `__watcall`. Register-based services that return status in the carry flag (`VPICD_Virtualize_IRQ`, `Hook_VMM_Fault`, `Hook_Invalid_Page_Fault`) get small assembly stubs.

---

## 8. Test Strategy
* **Test sets:**
  * **Minimal set** (every change): Windows 95 (retail, 4.00.950) and Windows 98 SE.
  * **Full set** (every phase exit and every release): Windows 95 (retail), Windows 95 OSR2, Windows 98, Windows 98 SE, Windows 98 SE Polish edition, and Windows Me.
  * All systems are English editions except the Polish one. It is the localized variant: ANSI code page 1250 and OEM code page 852, localized captions, menus, and folder names, and non-ASCII keyboard input, including AltGr characters typed through `ui_send_input`.
* **Profiles:** every run names its profile. The Minimal profile runs on each system of the set. The Full profile joins from Phase 4, the serial add-on whenever it is touched and at the Phase 5 exit.
* **Emulator or VM first:** all Ring 0 work starts in an emulator or VM (86Box, or VMware/VirtualBox) with a virtual COM port wired to the host and a kernel debugger (WDEB386 or SoftICE) on a second port. The blue screen, reset, ScanDisk cycle on real hardware is too slow for driver development. The Minimal profile needs no debugger rig.
* **Fixtures:**
  * `HANG16.EXE` — 16-bit task that never yields (holds `Win16Mutex`).
  * `HANG32.EXE` — Win32 window whose window procedure never returns.
  * `MODALSRV` — automation server that opens a modal dialog inside a method call.
  * Debug-only IOCTL that injects a Ring 0 page fault or general protection fault.
* **Physical hardware:** at least one real machine at each milestone.

---

## 9. Implementation Roadmap
The order follows the layers: the Minimal profile is completed and released first, then the driver, then the serial channel. Version 1.0 is Phases 0 to 5; Phase 6 is the backlog for everything after it.

### Phase 0: Test Rig & Fixtures
- [x] Emulator/VM images for the minimal test set (Windows 95 retail, Windows 98 SE), each with a scratch volume for the sector tests (`docs/TESTING.md`).
- [x] The other four configurations of the full set. Windows 98 and Windows Me have been on the bench since 2026-12-15, Windows 98 SE Polish edition (4.10.2222) and the English Windows 95 OSR2 since 2026-12-16 (`docs/TESTING.md`, "The other systems of the full set"). The Polish Windows 95 OSR2 (build 4.00.1111, CSD B) stays on the bench as an additional system.
- [x] Build `HANG16.EXE` and `HANG32.EXE`.
- [x] Build `NETPROBE.EXE`, a throwaway probe that runs the planned `net` loop and the calls of the other threads under `HANG16.EXE`, before the daemon is built on those assumptions (section 10, items 1 and 11).
- [x] Build `MODALSRV` (needed from Phase 3), with its client `MODALCLI`.
- [x] Unattended boot configuration (`AutoScan=0`, `BootWarn=0`, `RunServices` entry).
- **Exit:** on both systems of the minimal test set: a cold start reaches the desktop without a key press and the guest answers at its fixed address; `HANG16.EXE` stalls USER for a set time and the system then works again; `NETPROBE.EXE` answers throughout the stall and a closed port refuses the connection; a hard reset during an endless stall leads back to the desktop without ScanDisk and without the startup menu. Met on 2026-12-11 (`docs/TESTING.md`); a call of `MODALSRV` that shows its message box returns on both systems only after the box is closed.

### Phase 1: Wire Protocol & Ring 3 Skeleton
- [x] Opcode table, generated `mcp9x_proto.h`, and cross-platform OpenWatcom `Makefile` with the import-table check.
- [x] `MCP9X.EXE` skeleton with the thread model of 4.1.1: supervisor and worker, non-blocking Winsock 1.1 TCP server (`select()` loop, loopback wake-up), `SYS_HELLO` / `SYS_AUTH`, `SYS_PING`, `SYS_HEALTH`, `SYS_SYSINFO`, `/install` and `/uninstall`.
- [x] Minimal `mcp9x-bridge` MCP server translating tool calls into TCP frames, with session handling and network-only health tracking (3.3).
- **Exit:** with `HANG16.EXE` running, `SYS_PING` and `SYS_HEALTH` still answer and report the stall, on both systems of the minimal test set; a worker killed while a client connection is open is restarted and the bridge reconnects. **Met** on 2026-12-11 (`docs/TESTING.md`, "Phase 1 checks"; `tests/live`).

### Phase 2: GUI, Registry, Process & Ring 3 Hardware
- [x] Window tree (`ui_get_window_tree`), menu inspection/invocation (`ui_get_menu`, `ui_invoke_menu`), hang-safe control interaction, common controls via the shared arena. The bridge has tools for the list view, the tree view, the tab control, the header, the list box, the combo box, buttons, and the toolbar.
- [x] Capture and synthetic input fallback (`ui_capture`, `ui_send_input`, `ui_type_text`).
- [x] Registry CRUD, process listing (`Toolhelp32`), execution with output capture, chunked file transfer.
- [x] Ring 3 port I/O, logical volume sector reads, volume locks, gated sector writes (the `hw_*` tools).
- [x] Classify registry, file, process listing, and `CreateProcess` calls under `HANG16.EXE`, and record the results in section 10.
- **Exit:** Notepad, Regedit, and Explorer driven end to end without screenshots; `HANG32.EXE` does not stall the daemon. **Met** on 2026-12-11 (`docs/TESTING.md`, `tests/live/test_scenarios.py`): all four scenarios pass on both systems through the tools of the bridge, without screenshots and without input events. One step differs from the scenario as planned: the Explorer of Windows 98 SE has no window menu, and its new folder is made with a posted `WM_COMMAND` whose id was read from the menu of Windows 95. The exit counts as met with that step; reading the menus of that Explorer on the guest stays open as item 14 of section 10.

### Phase 3: COM Automation Bridge (`IDispatch`)
- [x] Object handle table on the `com` thread.
- [x] `VARIANT` serialization stage A and generic `CoCreateInstance` / `GetIDsOfNames` / `Invoke` execution; then stage B (`SAFEARRAY`).
- [x] Blocked-call handling and `IMessageFilter`.
- **Exit:** with `MODALSRV` blocking an `Invoke`, the dialog is dismissed through `ui_*` tools and the call completes. **Met** on 2026-12-22 (`docs/TESTING.md`, "The full test set"; `tests/live/test_scenarios.py`, `test_a_com_call_that_waits_for_a_dialog_returns_after_a_click_on_its_button`): the scenario passed on the six systems of the full test set and on the Polish Windows 95 OSR2, in a run of all of `tests/live` with one build of the daemon.

### Milestone A: Minimal Profile (Network Only, Ring 3 Only)
- [x] Installation and removal as described in 3.2, with no driver present on the guest. On 2026-12-22 `tools/install_check.py` had no failed check on the seven systems of the bench, with one build of the daemon (`docs/TESTING.md`, "The record on the seven systems"). The first of two runs on the Polish Windows 98 SE stopped at a restart of Windows after which the machine did not start (section 10, item 24). The box was ticked on 2026-12-23: the user allowed the tick once three decisions of that day were carried out (a restart through `SYS_RESET` in the procedure for a real machine, no change to the texts of `/install` in Milestone A, corrections to the task list of `docs/AUDIT.md`); revision 2.13 and `docs/AUDIT.md`, "Changes", have them.
- [x] The scenario suite of Phases 1 to 3 passes on the full test set. On 2026-12-22 `tests/live` had no failed test on the six systems and on the Polish Windows 95 OSR2, with one build of the daemon (`docs/TESTING.md`, "The runs on the seven systems"). Two scenarios are skipped on one system each: the local server ended with `proc_kill` on Windows 98 (section 10, item 22), and the folder made through the Explorer menu on Windows Me (item 14).
- [x] The bridge audit log shows which calls, if any, were refused for lack of a Full-profile feature; this is the measurement behind the 95% target. The measurement was made on 2026-12-23 on Windows 95 (4.00.950) and Windows 98 SE with the daemon of Milestone A (`docs/AUDIT.md`, "The result of the measurement"). In `tests/live`, 0 of 871 and 0 of 942 tool calls had the status `profile`, which the bridge gives to such a refusal. In the 58 agent sessions of the task list, 4 of 443 and 4 of 525 calls had it (0.9 % and 0.8 %), in tasks 23, 26 and 30 on each guest: `hw_disk_info`, `hw_disk_read`, `hw_physmem_read` and `sys_reset` with the mode `hard`. The agent completed these three tasks on both guests with tools of the Minimal profile. In three more tasks on each guest (20, 21 and 25) the agent did with tools of the Minimal profile what the description of a driver tool names as the use of that tool, and called no driver tool, so the sessions may have had more use for the driver than the share of calls with the status `profile` shows. By the checks of the audit as they stood on that day, 25 of 28 tasks are completed on Windows 95 and 29 of 30 on Windows 98 SE; no task that is not completed has a call with that status. Task 18, whose text named no new workgroup in those sessions, was run again on the same day with the name BENCH9X in its text, as an addendum outside the 58 sessions, and is completed on both guests. Task 13, in which the agent on Windows 95 had written a copy of the given bitmap that differed from it, was run again on that guest on 2026-12-24 with the tools `fs_upload` and `fs_download` in the bridge, as a second addendum outside the 58 sessions, and is completed there (`docs/AUDIT.md`, "The addendum for task 13").
- [x] One run on a real machine (section 8), by the procedure of `docs/TESTING.md`, "A real machine". The run was made on 2026-12-23 on an Abit BE6-II with Windows 98 SE (`docs/TESTING.md`, "The run on a real machine"). `tests/live` had one failed test, whose assertion compared the case of a registry key name; it was corrected and passed in a run of only that test. The first restart from the Start menu stopped at a fatal exception in `ASB16WAV.DRV`, a sound driver left over from a removed card; the restart from the next run of Windows, in which that driver was not loaded, completed.

### Phase 4: `MCP9X.VXD` Core (Full Profile)
- [x] The tools of the Full profile in the bridge, before the driver: names, arguments, capabilities and write classes (`docs/AUDIT.md`, "The tools of the Full profile"; `docs/TESTING.md`, "The tools of the Full profile in the bridge"). A call on a guest without the driver gets the status `profile`; a call on a guest that reports the capability fails with a text that says that the bridge has no command for the call. The audit measurement of Milestone A is made with these tools.
- [ ] The premises of the driver, measured with a probe driver before the driver is written. Measured on the seven systems (2026-12-24, `docs/TESTING.md`, "Phase 4, step 1"): dynamic load and unload, device control calls during a `Win16Mutex` stall, the reset pulse from Ring 0. Whether the handle of a driver works after a suspend was measured only on retail Windows 95. Open: the flush of the volumes before the reset (`IFSMgr_VolFlush`) while `HANG16.EXE` holds `Win16Mutex`, and the state of the file systems after flush and reset, on retail Windows 95 (FAT16) and Windows 98 SE (FAT32 on `C:`, FAT16 on `D:`).
- [x] Kernel debugger rig for the emulator images (2026-12-24, `docs/TESTING.md`, "Phase 4, step 2: the kernel debugger"): WDEB386 on COM2 of a copy of the guest, checked with a page fault in Ring 0 on retail Windows 95 and Windows 98 SE.
- [ ] With the first build of `MCP9X.EXE` of this phase, four texts of `/install` (`src/daemon/super.c`) are reworded. A prose review of the Milestone A change proposed the rewordings; they were left out of Milestone A, because changing a text changes the program file, and the record on the seven systems would have to be repeated. "Remove the cause and run /install again." names a cause that the box has not given; the proposal is "Correct what the Winsock error reports, then run /install again." In place of "the MCP9X that you just installed" the box should say "the MCP9X that /install has set up". In the status window, "MCP9X keeps trying it." (about the port) should read "MCP9X keeps trying to open it." In "put a ; in front of the Bind line" the semicolon should be in quotation marks, as in `README.TXT`; this text has a copy in `tools/install_check.py`. `docs/TESTING.md` quotes all four texts.
- [ ] VxD skeleton in OpenWatcom with dynamic loading, version handshake, IOCTL validation, and the downgrade to Minimal when loading fails.
- [ ] Test of the recovery ladder (section 6), on retail Windows 95 and Windows 98 SE. Notepad has a document with unsaved text. A soft `SYS_RESET` without `force` is accepted, and Notepad asks whether to save; a second soft `SYS_RESET` gets `MCP9X_E_BUSY`; a hard `SYS_RESET` gets `MCP9X_OK`, and the guest restarts. The test is repeated with `HANG16.EXE` taking `Win16Mutex` after the first soft `SYS_RESET`: then the second soft `SYS_RESET` gets `MCP9X_E_UI_STALLED`, and the hard one restarts the guest. A control build that hands the hard reset to the `reset` thread must fail the test.
- [ ] Fixed-window physical memory mapper (`_PageReserve` + `_PageCommitPhys` + `_PageDecommit`), `HW_IO_SEQ`, physical sectors via nested V86 Int 13h, driver reset.
- **Exit:** 24-hour soak of repeated physical reads with no linear address growth; with `HANG16.EXE` holding `Win16Mutex`, the driver reset reboots the machine.

### Milestone B: Full Profile
- [ ] Everything in Milestone A still passes with the driver loaded.
- [ ] Phase 4 exit criteria met on the full test set and on physical hardware.

### Phase 5: Emergency Serial Channel (Optional Add-On)
- [ ] Static loading path, UART takeover through VCOMM contention, self-test.
- [ ] Heartbeat mini-frames with transmit arbitration, daemon petting; serial transport and heartbeat-aware health tracking in the bridge.
- [ ] Monitor core in locked segments; UART interrupt entry (`VPICD_Virtualize_IRQ`).
- [ ] Fault hooks, fault record, polled mode, `MON_CONTINUE`, reset.
- [ ] TCP-to-RS-232 failover and monitor tools in `mcp9x-bridge`.
- **Exit:** an injected Ring 0 page fault and an injected general protection fault are both captured and dumped over serial; `MON_CONTINUE` proceeds to the normal blue screen; a forced hard hang is detected by heartbeat loss and reported as needing a manual reset.

### Phase 6: Post 1.0 (Backlog)
Not scheduled. Items are collected here so that nothing is forgotten; one is promoted into a numbered phase when it is picked up.
- [ ] **Far East editions (DBCS):** test on a Japanese, Chinese, or Korean Windows 9x. This would validate lead-byte-safe string handling in the daemon (section 7), transcoding of double-byte code pages in the bridge, and behavior next to an IME. The value for the target audience is uncertain. Japanese NEC PC-98 editions are a different hardware platform and out of scope for the Ring 0 parts. Bidirectional (Arabic, Hebrew) editions belong to the same question.
- [ ] **Ring 3 serial transport** as an alternative to TCP, for machines without a NIC or without TCP/IP installed: Win32 comm API (`CreateFile("COMx")`, overlapped I/O) behind the transport interface of 4.1.1, with the link layer of 5.5 extended by sequence numbers and acknowledgments, because commands are not idempotent. About 11 KB/s at 115200 with RTS/CTS flow control. It cannot share a UART with the emergency channel. First check: the comm API stays responsive under `HANG16.EXE`.
- [ ] **Single-cable mode:** route normal daemon traffic through the driver-owned UART, so one cable serves both the transport and the emergency channel.
- [ ] **Automated hardware reset line:** GPIO on a dedicated Raspberry Pi bridge host, optocoupler, motherboard RESET header. Until then every hard reset is done by the operator.
- [ ] **NMI break-in** for hangs with interrupts disabled.
- [ ] **Direct I/O Supervisor path** for drives that Int 13h cannot reach.
- [ ] **COM, beyond Phase 3:** enumerating a collection (`IEnumVARIANT`), arguments by reference (`VT_BYREF`), named arguments, an event when a late call returns (`EVT_COM_DONE`), event sinks of objects (`IConnectionPoint`).
- [ ] **Restart of the worker process alone**, outside debug builds, as the way out of an in-process COM call that never returns (decided 2026-12-16: not in Phase 3, where `sys_reset` is that way out). First check: what becomes of the volume locks of a worker that ends.
- [ ] **Automated recovery from a `Win16Mutex` stall:** terminating the lock owner (section 10, item 5) and a Ring 3 forced reset for the Minimal profile (item 12), once the experiments show they are safe. Also a worker that can start during a stall (`USER32`, `GDI32`, and `OLE32` loaded lazily on their own threads, startup free of `CharUpperA`), if `CreateProcess` turns out to work in that state at all.

---

## 10. Open Questions (Verify Empirically)
1. Which calls stay responsive while `Win16Mutex` is held? **Answered** for retail Windows 95 and Windows 98 SE (2026-12-11, `docs/STALL.md`; the two systems agree). *Stay responsive:* the `net` thread's `select()` with a timeout, `accept()`, `send()`, and `recv()` with stock Winsock 1.1, and the loopback UDP wake-up; registry read and write; file attributes, directory listing, open, read, write, flush, and delete; `Toolhelp32`; `OpenProcess` and `ReadProcessMemory`; heap and virtual memory; file mappings (views at or above `0x80000000`); named events; `GetProcAddress`. *Wait for the mutex:* `CreateThread` and the end of a thread; `CreateProcess` (Win32 and DOS), `TerminateProcess`, and the end of a process; `LoadLibrary`; `GetWindowsDirectory`, `GetSystemDirectory`, and `GetPrivateProfileString`; every USER call, `SendMessageTimeout` included (its timeout does not run). Classified with the daemon itself in Phase 2 (2026-12-11, `docs/TESTING.md`, both systems): port I/O, sector reads through `VWIN32`, and a level 0 volume lock and its release stay responsive, as do all registry, file, process list, and process memory commands. The drive list (`GetDriveType`, `GetVolumeInformation`, `GetDiskFreeSpace`) waits for the mutex on Windows 98 SE; which of the three calls waits was not separated (item 16).
2. Does `_VCOMM_Acquire_Port` at `Init_Complete` keep `SERIAL.VXD`, the COM enumerator, and DOS boxes off the UART, and does `VPICD_Virtualize_IRQ` then succeed? If not, use the fallbacks in 4.2.5. Also record per machine whether disabling the port in Device Manager stops it decoding.
3. Does the fixed-window mapper behave for read-only mappings of VMM-managed RAM on all three OS versions, and does `_LinPageLock` reliably reject invalid caller buffers?
4. Is the page-table self-map present on 95, 98 SE, and Me? It is located by scanning for the page-directory entry whose frame equals the one in CR3 (`(pde & ~0xFFF) == (cr3 & ~0xFFF)`), never by a fixed index.
5. Can the daemon identify the `Win16Mutex` owner and terminate it from the `net` thread? `GetpWin16Lock` is KERNEL32 ordinal 93 on Windows 95, and KERNEL32 refuses ordinal lookups through `GetProcAddress`, so it is resolved by walking the export table; check the ordinal on 98 SE and Me. Terminating the owner may leave the lock held or the USER/GDI heaps damaged, so this is a last step before a reset and is always followed by a reboot.
6. What does `Log_Fault_Call_Out` actually cover, and is it enough as a first-stage fault recorder?
7. Is nested V86 Int 13h routed through the I/O Supervisor under a protected-mode driver, as assumed in 4.2.4? How do the LBA extensions behave on retail 95 versus OSR2 and later, on Windows Me, and with third-party controller drivers?
8. Does the OpenWatcom v2 C runtime import anything missing from retail Windows 95? **Answered at import level** (snapshot of 2026-12-10, `clib3r.lib` and `clib3s.lib`, identical in this respect): the whole static library references 123 Win32 functions (115 KERNEL32, 5 USER32, 3 ADVAPI32). All 115 KERNEL32 names are already in the NT 3.51 export set and none is marked as absent from Windows 95 in Geoff Chappell's export history; `IsProcessorFeaturePresent` does not occur. Startup alone imports 28 KERNEL32 functions plus `USER32!CharUpperA`; the default PE subsystem version is 4.0. **Run on retail Windows 95** (2026-12-11, `docs/TESTING.md`): `apichk.exe` resolved all 178 imports of the daemon against the system's own DLLs there (`tools/apichk-win95rtm.txt`), and the daemon passes the live tests on that system. With the `com` thread of Phase 3 the daemon has 186 imports, among them `KERNEL32!RtlUnwind` for the `_except` block; the run of 2026-12-16 on that system resolved all of them. With `COM_INVOKE` it has 191, five more functions of OLEAUT32, and the run of 2026-12-18 resolved all of them. The three ADVAPI32 names of `_dos_setdate` / `_dos_settime` are not among the daemon's imports.
9. Does the supervisor restart the worker cleanly on every system of the full test set: no fault dialog left blocking, the listening port bindable again without `SO_REUSEADDR` even when a connection was open at the time of the crash, automation servers of the dead worker cleaned up? Also confirm with `HANG16.EXE` that a restart during a `Win16Mutex` stall simply waits and completes when the stall ends. **Answered for the minimal test set** (2026-12-11, `docs/TESTING.md`): no fault dialog; the next worker listens 1.3 s to 1.6 s after the end of the old one, provided the daemon closes every connection with a reset (after a normal close the stack refused connections to the next worker for as long as the peer kept its side open); a fault during a stall is followed by a new worker when the stall ends. Automation servers, measured on the seven systems of the bench with a client process ended by `TerminateProcess` (2026-12-16, `docs/TESTING.md`, M6): the local server of the ended client kept running, and the next client got a working object in that same process. With no next client, the server of the fixture, which ends with its last object, ended by itself about 8 minutes after the client on Windows 98, 98 SE and Me (473 to 478 s by the clock of the guest), and still ran after 30 minutes on Windows 95 retail and the Polish Windows 95 OSR2 (the English one was watched for 8 minutes). The same with the worker of the daemon as the client, ended by `DBG_CRASH` with an object held or inside a call (2026-12-18, Windows 95 retail and Windows 98 SE, `docs/TESTING.md`, "The deadlines of COM requests and the late result"): the next worker listened 1.5 s later, the server kept running, and the next worker got a new object in that same process; the server still ran 10 s after that worker had released its object, and the test ended it with `PROC_KILL`. The nine cases of `tests/live` that end the worker (`DBG_EXIT`, `DBG_CRASH`, `DBG_HANG_NET`, an exception at the unload of an in-process server, `DBG_CRASH` with an object of the local server) passed on the seven systems of the bench on 2026-12-22, except that the two with the local server were skipped on Windows 98 (item 22; `docs/TESTING.md`, "The runs on the seven systems"). Open: the other checks of this item on the other systems of the full test set; a server that does not end with its last object.
10. Is the level 1–2–3 volume lock sequence from 32-bit code reliable on OSR2 and later, where KB Q176905 reports the retail deadlock as fixed? **Answered for Windows 98 SE** (2026-12-15, `docs/TESTING.md`): not as three requests. A level 1 lock was granted; the level 2 request that followed it got no answer, and the desktop did not react to a key press afterwards. That happened in two runs, the second on a guest started for it and with nothing between the two requests. In the first run a new connection to the daemon got no answer to its hello either. Whether the lock call returned was not seen. With levels 2 and 3 taken, used, and given back inside one request of the `io` worker, sector writes under a level 1 lock worked on a scratch volume and on the FAT32 volume that Windows runs from, also while a program in a DOS box and a 16-bit Windows program (the other party of the KB article) wrote files to the volume, and the system ran on. Open: Windows 95 OSR2, Windows 98, and Windows Me, where the daemon refuses level 1 until each has been measured; a Win32 program as the other writer; what stops the system after the level 2 request.
11. Does the guest's TCP stack keep refusing connections to a closed port, and answering ICMP echo, after a worker crash and during a `Win16Mutex` stall, as expected from a stack that lives in Ring 0? The network-only failure model in 3.3 relies on it. **Answered for the stall** (2026-12-11, retail Windows 95 and 98 SE, `docs/STALL.md`): a closed port refuses within 2 ms and ICMP echo is answered while `HANG16.EXE` holds the mutex. **Answered for a worker crash** (2026-12-11, `docs/TESTING.md`): outside a stall the port refuses until the next worker listens. During a stall, connections made 5 s to 13 s after the fault were accepted and got no answer, and later ones were refused until the stall ended; the cause of the first interval was not examined.
12. Is there a safe forced reset for the Minimal profile while USER is blocked (chipset reset port `0xCF9`, or the keyboard-controller pulse through the virtualized port), and can volumes be flushed from Ring 3 first? Until this is answered, that case needs the operator. Measured on 2026-12-23 (`docs/TESTING.md`, "Workload 2: the agent sessions", task 30): on the two emulated machines of the audit (the Intel 430FX and 430HX chipsets as 86Box emulates them), with the desktop stalled by a hung 16-bit program, a write of 06h to port `0xCF9` through `HW_PORT_WRITE` from Ring 3 reset the machine (on Windows 95 the agent wrote 02h to the port before it wrote 06h); Windows started again, and the daemon responded. Nothing was flushed before the reset, and no check of the disk was made afterwards, so the measurement does not show that this reset is safe. The task did not ask for this write: the agent chose it, with the write class `W_PORT` on, after the bridge had refused `sys_reset` with the mode `hard`. A real machine, the keyboard-controller pulse from Ring 3 (from Ring 0 it was measured on 2026-12-24, 4.2.3) and a flush from Ring 3 before the write were not tried.
13. Why does `EM_GETLINE`, sent from the daemon to an edit control of another process, end the worker process on retail Windows 95 and Windows 98 SE (exit code 0xFFFFFFFF, the fault filter not called), with either send function, a private or a shared buffer, and a 64 KB or 1 MB stack? Until this is answered the daemon refuses the message (`docs/TESTING.md`).
14. How is the menu bar of an Explorer window of the Internet Explorer 4 shell and later driven without input events? It is a toolbar, the window has no menu, and `UI_GET_MENU` returns nothing (Windows 98 SE). Measured (`docs/TESTING.md`): the toolbar buttons and their texts are readable with the toolbar messages, and the window runs a command whose id is posted as `WM_COMMAND` (File > New > Folder with the id that the menu of Windows 95 shows). Open: reading the drop-down menus and their ids on that system, for example through the popup menu window that a pressed button opens. The Explorer of Windows Me is of the same kind: `UI_GET_MENU` returns nothing there. The id of Windows 95, posted to its window or to its folder view, creates no folder. The id of File > New > Folder is not known on Windows Me, so `test_explorer_makes_a_folder` is skipped there.
15. Power management: retail Windows 95 fails every open socket of a program with `WSAENETDOWN` when the machine suspends, and the daemon opens its sockets again (measured on the emulated machine). Traffic to the daemon does not delay the suspend: the emulated machine suspended 10 minutes after the last key press while a client read `SYS_HEALTH` every 5 s (`docs/TESTING.md`). The English and the Polish Windows 95 OSR2 of the bench, on another emulated board, did not suspend within 900 s without input (2026-12-24); the cause was not examined. The handle of a dynamic VxD worked after the suspend of retail Windows 95. Do Windows 98 SE and Me behave the same, and on physical machines? Should the daemon keep the machine out of the suspend state while a session is open (a window that refuses `PBT_APMQUERYSUSPEND` is one candidate; not tried), or report a suspend that has happened?
16. Which of the calls behind `FS_DRIVES` (`GetDriveType`, `GetVolumeInformation`, `GetDiskFreeSpace`) waits for `Win16Mutex`, and is it the same on retail Windows 95, where only the refusal was run?
17. Should the daemon refuse the `UI` commands that change a window or play input when `W_GENERAL` is off? **Decided** (2026-12-11): no. A client that knows the secret and connects from the bridge address is trusted, and a bridge that works against the guest is not a threat this design defends against; a check in the daemon would cost the reading of controls in a read-only deployment, or a list of messages per window class. The bridge refuses every tool that changes the guest when its class is off on either side, and a unit test calls each of them both ways (`bridge/tests/test_tools.py`). State: the daemon checks the class for registry, file, and process commands, for `SYS_RESET`, and for the COM commands that create an object or call a member (`COM_CREATE`, `COM_GET_ACTIVE`, `COM_INVOKE`), and for no other command; the bridge refuses the `UI` tools of that kind when the class is off on either side, and a client other than the bridge that knows the secret is not refused. A read-only deployment (section 6) therefore depends on the bridge for windows and input. `UI_MESSAGES` carries the messages that read a control and those that change one, and the daemon cannot tell them apart without a list of messages per window class.
18. Should the daemon end a session whose peer no longer answers? The daemon has no keepalive and no idle limit: a session whose bridge host stopped without sending a TCP reset stays open until another connection passes `SYS_AUTH` (section 6), and its volume locks stay held for that time. A level 1 lock with permissions 1, the default of the bridge, keeps no other program from reading or writing files of the volume in that time, as long as no level above 1 is held; a level 0 lock, or a level 1 lock whose permissions make other writes fail, does. Candidates, neither tried: TCP keepalive on the connection (`SO_KEEPALIVE`), or a limit on the time a lock may be held without a request of its session.
19. What should the daemon do when Windows refuses a write to its log? `log_flush()` does not look at the result of `WriteFile`. Found on Windows 98 SE (2026-12-15, `docs/TESTING.md`): the log stopped 16 bytes before the end of its 12th cluster while the daemon ran, and nothing in the responses of the daemon showed it. The FAT chain of the file had 13 clusters, and after the daemon had been stopped, a write of 64 bytes at the end of the file failed with Win32 error 5. The daemon reports in its log, among other events, an unlock call that Windows refused for the volume lock of an ended session. The state of the file fits a run of Windows that ended without a shutdown after a further cluster had been added to the log. Candidates, neither tried: after a refused write, rename the file and start a new one; a bit in the `flags` of `SYS_HEALTH` that is set when the log has stopped. Open too: whether a reset at any time produces such a file, and whether Windows 95 refuses the write as well.
20. How does OLE behave for a client like the `com` thread: `CoInitialize` on a thread that is not the main thread and before the shell runs, a call that is blocked, rejected, or made during a `Win16Mutex` stall, a server that faults or is ended, and type information from a library written at run time? **Answered for the full test set and the Polish Windows 95 OSR2** (2026-12-16, `docs/TESTING.md`, "Phase 3: OLE measurements before the protocol text"; the systems agree except where noted). `CoInitialize(NULL)` works on a second thread as the first OLE call of the process, also from `RunServices` before the taskbar exists (0.2 to 0.7 s). `IMessageFilter::MessagePending` is called only while a message waits in the queue of the calling thread, so with an empty queue the filter cannot end a blocked call; with a message in the queue `PENDINGMSG_CANCELCALL` ends it with `RPC_E_CALL_CANCELED` while the server goes on. `RetryRejectedCall` gets the time since the start of the call and can retry until a deadline; giving up returns `RPC_E_CALL_REJECTED`. `Release` of a proxy waits for a busy server exactly as a call does, and so does `CoCreateInstance` (the latter measured on the minimal test set only). A call to a local server during a stall returns when the stall ends; in-process calls are not delayed. A fault in a local server returns `RPC_E_SERVERFAULT` and the server lives on; a fault in an in-process server is taken by `_try`/`_except`. Ending the server process ends a blocked call with 0x800706BE (within about 1 s on the Windows 95 systems, after 3 to 4 s on Windows 98, 98 SE and Me). A type library written with `CreateTypeLib` at registration gives `ITypeInfo` in-process and across processes, on Windows 95 retail too; all planned OLE32 and OLEAUT32 imports are present there, `VariantChangeTypeEx` among them, and `CoInitializeEx` is missing on Windows 95 retail and on both Windows 95 OSR2 guests. **Decided from these measurements** (2026-12-16, design in 4.1.3, protocol in `docs/PROTOCOL.md`, section COM): `COM_RELEASE` follows the deadline rules of a call and leaves a late result like one, as every command that enters OLE does; the daemon ends no server process, also not one that a worker left behind; a call that never returns in an in-process server is ended with `sys_reset`, and a command that restarts the worker alone is on the backlog of Phase 6. Decided with the protocol text, from the rule that the status says whether the call was made: `SYS_CANCEL` of a COM request that has started is answered with `MCP9X_E_TIMEOUT`, and only a request that has not started gets `MCP9X_E_CANCELLED`. Open: a guest that waits at a logon box; a call that never returns in an in-process server.
21. When does OLE unload an in-process server that has no object left, and what does an exception of the server at its unload do? **Answered for Windows 95 retail and Windows 98 SE** (2026-12-16, `docs/TESTING.md`, "The unload of an in-process server (M12, M13)"). `CoFreeUnusedLibraries` unloaded the server in the first call after the release, except on Windows 98 SE for a server registered with the `ThreadingModel` `Both` or `Free`: there no call of the first 10 minutes unloaded it, and the call 11 minutes after the release did. An exception in `DllMain` for `DLL_PROCESS_DETACH` did not reach an `_except` block around the call and went to the filter for unhandled exceptions. An exception in `DllCanUnloadNow` reached the block; after it Windows 98 SE left the server loaded in the two later calls, and Windows 95 retail raised the exception again while the fault was on. **Decided from these measurements** (design in 4.1.3): the daemon makes the call only when the session holds no object, makes it once more 11 minutes later, and does not wrap it, so that an exception at the unload ends the worker and the supervisor starts the next one. The three test cases with an exception at the unload passed on the seven systems of the bench on 2026-12-22, and so did the test in which the first call after the last release unloads the server, registered without a `ThreadingModel` (`docs/TESTING.md`, "The runs on the seven systems"). Open: the other values of `ThreadingModel` and the unload 11 minutes later on the other five systems, and a Windows 95 with DCOM95; which code passes the exception of `DllMain` to the filter (the fixture is built with Open Watcom).
22. Why do creations fail on Windows 98 (4.10.1998, `OLE32.DLL` 4.71.1719) after a COM server process was ended by force, and what, other than a restart of Windows, removes the failure? **Measured** (2026-12-22, `docs/TESTING.md`, "Windows 98 (4.10.1998): after a server process was ended by force"): in the worker that had ended a local server with `PROC_KILL`, every `COM_CREATE` whose new server process got the process id of the ended one failed with 0x800706BA (20 of 20), and the new process ran on without a client; every creation whose server had another id made an object (40 of 40). On the Polish Windows 98 SE (`OLE32.DLL` 4.71.2900), Windows Me and the English Windows 95 OSR2 every creation with such an id made an object. A control build of the daemon that kept the handle of each process it had ended had no failure in 30 creations, but the handles that it kept were closed when the worker ended: the next worker process got the id of the server that had been ended last, and its first `COM_CREATE` did not return. **Decided** (2026-12-22): the daemon gets no rule for this system. On it the bridge adds a note to the texts that name `proc_kill` for a server process and to a creation that fails with 0x800706BA; the note says to restart Windows with `sys_reset` after `proc_kill` of a COM server process (`docs/PROTOCOL.md`, "What a call can wait for"). `tests/live` skips on that system the five cases that end the local server with `PROC_KILL`. Open: the cause; whether a later OLE on that system behaves differently (DCOM98 was not tried); a test that restarts Windows with `sys_reset` after such an end.
23. Why does a shutdown of Windows 98 SE end at the text screen `FatalExit code = 0x0200` and not at "It's now safe to turn off your computer"? That screen was seen twice on that guest (2026-12-18 and 2026-12-19, `docs/TESTING.md`, "`COM_MEMBERS`" and "Arrays"), each time after a session of 55 to 70 minutes with 11 and 19 replacements of the daemon, control builds, measurements and runs of `tests/live`. It was also seen once on Windows 95 retail (2026-12-17). **Not reproduced.** A session with only 20 replacements of the daemon did not lead to that screen (2026-12-19), and neither did a session of 72 minutes with two runs of `tests/live` and no replacement of the daemon (2026-12-19, "The COM tools on the guests"). Six sessions of Windows 98 SE, each from a start of the guest with `tests/live` three times in a row and no replacement of the daemon, ended with a shutdown that reached the "safe" screen (2026-12-22, "The shutdown of Windows 98 SE after runs of `tests/live`"). Three of them ran without the 19 test cases that `tests/live/without-faults.args` names: those that end the worker or a COM server process, raise an exception in a member of a server, or hold `Win16Mutex` during a COM request. Open: the cause; a session with replacements of the daemon, control builds and the tests together.
24. Why does the machine sometimes not start after a restart of Windows 98 SE? On 2026-12-22, in 2 of 17 runs of step 9 of `tools/install_check.py` on the two Windows 98 SE guests of the bench, no daemon answered in the 600 s after `SYS_RESET` with a restart, and the screen stayed at the picture of the shutdown; in 26 runs on the other five systems the daemon answered each time. **Answered for the emulated machine** (2026-12-23, `docs/TESTING.md`, "A restart of Windows 98 SE after which the machine did not start"): the state of the machine was read in eight restarts of this kind (one in a run of the tool, one in a trial and six in two series of restarts on the English guest). In each, the emulator had counted the reset of the processor that Windows asks the keyboard controller for, and the processor had then executed bytes of a BIOS table at the offsets of the last instructions of `WIN.COM`, not the code that the BIOS runs from F000:FFF0 after a reset; the BIOS did not make the hard reset of a restart that completes. The readings point to a fault of the emulator (86Box at commit `9470f979`) in the reset of the processor; no line of its source was found that explains them. Windows had shut down before that reset, and no process of it existed. In the two series, 6 of 110 restarts did not complete. Of these 6, 3 were among the 55 restarts requested with `SYS_RESET` and 3 among the 55 requested at the Start menu or at Start > Run; 4 were among the 55 forced restarts and 2 among the 55 others (Fisher's exact test, two-sided, forced against not forced: p = 0.68). The daemon and step 9 of the tool are unchanged, and a run of the tool in which the restart does not complete is repeated. On 2026-12-23, after the two series, two more restarts of this kind, with the same readings, occurred in the check of `tools/restart_check.py` (`docs/TESTING.md`, "A restart through the daemon: `tools/restart_check.py`"): one on each Windows 98 SE guest, one of them after a `SYS_RESET` without `force`. They are in neither series. On a real machine with Windows 98 SE (2026-12-23, `docs/TESTING.md`, "The run on a real machine") two restarts from the Start menu and one through `SYS_RESET` completed; two others stopped at an exception in a sound driver, which is another failure. **Open:** a line of the emulator's source that explains the readings, why only some restarts hang, where the values that five of the ten states need in `AL` come from, and which code the other five systems run for the reset.
25. Does a daemon with a `Bind` address start with Windows when the machine gets that address after `RunServices` has run, as with a DHCP lease that arrives late? This was read from the source on 2026-12-23 and has not been measured: `net_run()` waits only when `bind` fails with the Winsock error 10048 (port in use); with every other error, 10049 (the machine does not have the address) among them, the worker ends at once. The supervisor starts a worker `MaxRestarts` times more, with a pause of 1 s before each, which is about 20 s with the default of 20, and then ends; no daemon runs until the next start of Windows or a start by hand. The sample `MCP9X.INI` does not set `Bind`, and the daemon then listens on every address. Whether the worker should wait for the address, as it waits for the port, is to be decided with the next build of the daemon.

---

## 11. References
* Windows 95 DDK, `_PageCommitPhys`: https://techshelps.github.io/MSDN/WIN95DDK/HTML/S320B.HTM
* Windows 95 DDK, `Hook_VMM_Fault`: https://techshelps.github.io/MSDN/WIN95DDK/HTML/S3319.HTM
* Windows 95 DDK, `Hook_Invalid_Page_Fault`: https://techshelps.github.io/MSDN/WIN95DDK/HTML/S3315.HTM
* Windows 95 DDK, `IPF_Data`: https://techshelps.github.io/MSDN/WIN95DDK/HTML/S345B.HTM
* Windows 95 DDK, `Log_Fault_Call_Out`: https://techshelps.github.io/MSDN/WIN95DDK/HTML/S32C4.HTM
* Windows 95 DDK, `StaticVxD` / `Start` registry values: https://techshelps.github.io/MSDN/WIN95DDK/HTML/S24C9.HTM
* Windows 95 DDK, About the VxD Loader: https://techshelps.github.io/MSDN/WIN95DDK/HTML/S3504.HTM
* Win32 SDK, Using VWIN32 to Carry Out MS-DOS Functions: https://techshelps.github.io/MSDN/WINBASE/devdoc/live/pdwbase/win95/devio_2b1v.htm
* KB Q137176, DeviceIoControl Int 13h Does Not Support Hard Disks: https://ftp.zx.net.nz/pub/archive/ftp.microsoft.com/MISC/KB/en-us/137/176.HTM
* KB Q262347, How To Use Int 13h in Windows 95 and Windows 98: https://ftp.zx.net.nz/pub/archive/ftp.microsoft.com/MISC/KB/en-us/262/347.HTM
* KB Q174569, Int 21h read/write track and FAT32 (`7305h`): https://techshelps.github.io/MSDN/KB/Source/win32sdk/q174569.htm
* Windows 95 DDK, About Pagers: https://techshelps.github.io/MSDN/WIN95DDK/HTML/S3235.HTM
* Windows 95 DDK, Port Contention: https://techshelps.github.io/MSDN/WIN95DDK/HTML/S2746.HTM
* Windows 95 DDK, `_VCOMM_Acquire_Port`: https://techshelps.github.io/MSDN/WIN95DDK/HTML/S278F.HTM
* Windows 95 DDK, Windows 95 COM Enumerator and `SERIAL.VXD` contention: https://techshelps.github.io/MSDN/WIN95DDK/HTML/S2752.HTM
* KB Q130378, Mouse Connected to Disabled COM Port Functions Properly: https://techshelps.github.io/MSDN/KB/Source/win95x/q130378.htm
* KB Q176905, A Level 3 Volume Lock Might Deadlock on Windows 95: https://ftp.zx.net.nz/pub/archive/ftp.microsoft.com/MISC/KB/en-us/176/905.HTM
* KB Q125867, Understanding Win16Mutex: https://ftp.zx.net.nz/pub/archive/ftp.microsoft.com/MISC/KB/en-us/125/867.HTM
* KB Q150523, Socket Inheritance in Windows 95 and Windows NT: https://techshelps.github.io/MSDN/KB/Source/win32sdk/q150523.htm
* Winsock, Using SO_REUSEADDR and SO_EXCLUSIVEADDRUSE: https://msdn.microsoft.com/en-us/library/ms740621
* Winsock, blocking routines and pseudo-blocking: https://techshelps.github.io/MSDN/WINSOCK/devdoc/good/pdnds/sock2/ovrvw3_7gfm.htm
* Winsock, Windows Sockets Compatibility Issues: https://learn.microsoft.com/en-us/windows/win32/winsock/windows-sockets-compatibility-issues-2
* Unauthorized Windows 95 update, W16LOCK (`GetpWin16Lock`): https://ftp.st.ryukoku.ac.jp/pub/published/oreilly/windows/win95.update/w16lock.html
* Geoff Chappell, KERNEL32 exports in version 3.51 and their later history: https://www.geoffchappell.com/studies/windows/win32/kernel32/history/names351.htm
* `wlink` directive summary (`format windows vxd dynamic`): https://gist.github.com/FlyingJester/4cffbf32577e95c526db59cda53d394e
* MCP specification, transports: https://modelcontextprotocol.io/specification/latest/basic/transports

---

## 12. Revision History

### Revision 2.24
* The hard mode of `SYS_RESET` gets a design (4.2.3): `dispatch()` accepts it on the `net` thread, and a `hard-reset` thread of its own (4.1.1) calls the driver. In the earlier text the `net` thread called the driver. The `reset` thread is not used for it, because `ExitWindowsEx` does not return while a program asks about a document, and the hard reset is needed after such a soft reset.
* Phase 4 has a box for a test of the recovery ladder: a soft reset that does not return because Notepad asks whether to save, then a hard reset.

### Revision 2.23
* Phase 4: the box for the kernel debugger rig is ticked (2026-12-24).

### Revision 2.22
* Phase 4: the box for the premises of the driver is open again (2026-12-24). The driver reset of 4.2.3 flushes the volumes before the pulse, and the runs of step 1 had no flush and no check of the file systems. The box is ticked when that is measured.

### Revision 2.21
* Phase 4: a box for the premises of the driver, measured with a probe driver on seven systems (2026-12-24). 4.2.1 and 4.2.3 name the results. Section 7 has a rule for the module name of the LE file. Section 10, item 12 names the pulse from Ring 0, and item 15 the two Windows 95 OSR2 guests that did not suspend.

### Revision 2.20
* Milestone A: the audit box names the addendum for task 13 (2026-12-24).

### Revision 2.19
* 4.3 and section 6: the bridge has the tools `fs_upload` and `fs_download` (2026-12-24), which copy a file between one directory of the bridge host (`host_dir`) and the guest. The reason is task 13 of the audit measurement, in which copies of a file that the model wrote with the content as an argument were short (`docs/TESTING.md`, "Workload 2: the agent sessions").

### Revision 2.18
* Section 10, item 12: the reset through port `0xCF9` from Ring 3 was seen on the two emulated machines of the audit (2026-12-23), without a flush before it. Section 6 names that effect of the write class `W_PORT`.
* Milestone A: the audit box names the addendum for task 18.

### Revision 2.17
* Milestone A: the audit box is ticked (2026-12-23), with the numbers of the measurement. All boxes of Milestone A are ticked.

### Revision 2.16
* Phase 4 has a first box, ticked on 2026-12-23: the bridge has the tools of the Full profile before the driver exists, so that the audit measurement of Milestone A can be made on the daemon of Milestone A.
* 4.1.5: the port commands are served from Ring 3 in both profiles, and a request asks for the Ring 0 path. The reason: with a backend that changes when the driver is loaded, a read of a trapped port would return a different value after the upgrade, against the rule of 3.1. The sentence that `SYS_HELLO` reports the backend of each `HW` command is replaced, and so is "backend per `HW` command" in the description of the capability bitmap in 5.2. The first sentence of 4.1.5 says that these paths work the same with the driver loaded, and the bullet on volume locks says that the lock of a physical drive is offered with the physical sectors of the driver only.
* 4.2.3 and 4.3: single port I/O in Ring 0 is the argument `ring0` of the port tools, and the driver reset is the mode `hard` of `sys_reset`.
* Two capabilities are added to `proto/mcp9x.def`: `CAP_HW_IO_SEQ` and `CAP_HARD_RESET`. The bridge has the write class `physmem`.
* Milestone A: the text of the audit box says that the bridge has the tools of the Full profile and that the box waits for the measurement.

### Revision 2.15
* Milestone A: the box for the run on a real machine is ticked (2026-12-23). The audit box stays open until Phase 4.
* Section 10: item 24 has the restarts of the real machine.

### Revision 2.14
* Milestone A: the installation box is ticked (2026-12-23). The audit box and the box for the run on a real machine stay open.

### Revision 2.13
* 3.1 and 4.3: the bridge lists the same tools for every guest and refuses a call that the guest cannot serve; the two sections said that the tool list follows the capabilities of the guest. The two sections describe what the bridge does (`check_session()` in `bridge/src/mcp9x_bridge/runtime.py`), and the `profile` status of the audit log (4.3) needs it: an agent can call a tool of the Full profile on a guest without the driver only when the tool is listed. `docs/AUDIT.md` got the conditions of a measurement on the same day, and corrections to the texts of its tasks (its section "Changes").
* Phase 4: a box for four rewordings of texts of `/install`, left out of Milestone A.
* Section 10: item 24 names the two restart steps of the procedure for a real machine and two more hung restarts of 2026-12-23; item 25 is added and asks about a `Bind` address that the machine gets late.

### Revision 2.12
* 3.2: the section describes the behaviour of `/install` that was chosen on 2026-12-22. `/install` stops a daemon that runs and starts the daemon from its own file; it shows a status window while it waits; the worker reports the result of its `bind` in the memory that it shares with the supervisor; the result box names the Winsock error, what it means and the next step; an `/install` whose daemon does not listen stops that daemon, and its box says that the `RunServices` value is written; the exit statuses are 0 to 6. `/uninstall` shows the status window while it stops a daemon.
* 3.2: the boxes and the status window are topmost windows. That was decided during the implementation, after a box had been drawn under the Welcome window of Windows 95 (`docs/TESTING.md`, "The windows of `/install`").
* 4.3: the audit log has the status `profile` for a call that the bridge refuses for lack of a capability of the Full profile, apart from `E_UNSUPPORTED` of the daemon, and a summary line with the number of all calls.
* Milestone A: the first box and the audit box have a note on their state, and neither is ticked. A box for the run on a real machine is added; section 8 asks for that run at each milestone.
* Section 10: item 24 added (a restart of Windows 98 SE after which the machine did not start).

### Revision 2.11
* Phase 3: the exit check is met. `tests/live` had no failed test on the six systems of the full test set and on the Polish Windows 95 OSR2 with one build of the daemon; the box of Milestone A for the scenario suite is ticked, and the installation box and the audit box stay open (`docs/TESTING.md`, "The full test set").
* 4.1.3: stage A names how a value of `VT_UNKNOWN` is sent, and stage B names `VT_UNKNOWN` among the element types of an array in a result.
* Section 10: items 9 and 21 record the runs on the seven systems of the bench; item 17 names the COM commands for which the daemon checks `W_GENERAL`.
* Section 10: item 22 added (Windows 98 (4.10.1998): creations fail after a COM server process was ended by force; the daemon gets no rule, and the bridge adds a note).
* Section 10: item 23 added (a `FatalExit` at the shutdown of Windows 98 SE, not reproduced in six sessions without a replacement of the daemon).

### Revision 2.10
* 4.1.5 and section 10, item 10: a session holds volume lock level 0 or 1; the daemon takes levels 2 and 3 inside one sector write. Measured on Windows 98 SE: the request for a level 2 lock that a client sent as a request of its own got no answer, and the desktop did not react to a key press afterwards (`docs/TESTING.md`).
* 4.1.5: the lock call passes device category `08h` for FAT32 volumes too.
* 4.1.5: the daemon offers lock level 1 on Windows 98 SE only, the only system on which it was measured.
* 4.1.1 and 4.3: the soft reset has a thread of its own that starts with the others; the daemon creates no thread after its start. The list of the threads created at startup names `pulse` and `reset`.
* 4.1.3: the startup order that makes the `com` thread the main STA.
* Section 10: item 18 added (a session whose peer no longer answers keeps its volume locks).
* Section 10: item 19 added (the daemon does not check whether Windows refused a write to its log).

### Revision 2.9
* `UI_INPUT`: a pointer move to a point outside the screen is refused with the whole list (`docs/PROTOCOL.md`).
* Section 10: item 15 records that traffic to the daemon does not delay a suspend; item 17 added (no write class check of the daemon for the `UI` commands).
* Phase 2: a review of the bridge tools, the defects it found and their fixes, and two restarts through `sys_reset` that did not complete (`docs/TESTING.md`).
* Phase 2: exit met. The posted `WM_COMMAND` in the Explorer scenario of Windows 98 SE is accepted; section 10, item 14 stays open.
* Section 10, item 17 decided: the daemon gets no write class check for the `UI` commands; section 6 says who applies the switch.

### Revision 2.8
* Phase 0: `MODALSRV` and `MODALCLI` built and run on both systems; the exit is complete.
* Phase 2: the bridge has the tools for files, the registry, processes, windows, hardware, capture, input, and restart; state of the exit scenarios through those tools recorded.
* Section 10, item 14: what was measured about the menu toolbar of the Windows 98 SE Explorer.

### Revision 2.7
* Phase 1 carried out on the minimal test set; exit met. Phase 2: the commands of the daemon carried out and checked on both systems (`docs/TESTING.md`).
* Section 10: item 1 completed with the classification by the daemon; items 8, 9, and 11 answered for the minimal test set; items 13 to 16 added.
* Failure model (3.3): the drive list waits for `Win16Mutex`; a suspended machine, and the daemon opening its sockets again after it.
* GUI (4.1.2): `WM_INITMENU` before `WM_INITMENUPOPUP` and the focus action; no private buffer for messages from `WM_USER` up; a shared view is set aside after a timeout; `EM_GETLINE` refused; a text is typed as keys or posted as a whole.
* `SYS_RESET` answers before it calls `ExitWindowsEx` on a thread of its own (`docs/PROTOCOL.md`).

### Revision 2.6
* Phase 0 carried out on the minimal test set; exit criterion added to section 9; results in `docs/TESTING.md` and `docs/STALL.md`.
* Section 10, items 1 and 11 answered from the `HANG16.EXE` measurements.
* Thread model: all threads are created at startup and `exec` is a fixed pool of four, because `CreateThread` waits for `Win16Mutex`; list of KERNEL32 calls kept off the `net` thread; the zero-timeout `select()` fallback dropped.
* Supervisor: ending a worker waits for `Win16Mutex` just as starting one does.
* Liveness: the stall stamp comes from a `pulse` thread that runs no jobs, so a slow `ui` job is not reported as a stall (4.1.1).
* `SYS_AUTH` is HMAC-SHA-256 in both directions; a new authenticated connection replaces the open session (6).
* `/install` starts the daemon, `/uninstall` stops it, `/stop` added (3.2).
* Payload layouts moved to `docs/PROTOCOL.md`; the constants are generated from `proto/mcp9x.def`.

### Revision 2.5
* Supervisor: restart only after the old process is gone, `bind()` retry instead of `SO_REUSEADDR`, restart of a hung worker, and the dependency of any restart on a free `Win16Mutex`.
* Wake-up of the `net` thread through a single loopback UDP socket instead of a socket pair.
* Child processes never inherit handles.
* `ui_send_input` types text through `VkKeyScanA` shift states (AltGr), with `WM_CHAR` as the fallback.
* Health model based on TCP behavior alone (four states); ICMP echo optional and unprivileged.

### Revision 2.4
* Full test set extended with the Polish edition of Windows 98 SE as the localized variant; string encoding classes (ANSI, OEM, UTF-16) made explicit.
* Phase 6 renamed to Post 1.0 (Backlog) and extended: Far East editions, Ring 3 serial transport, single-cable mode, automated `Win16Mutex` recovery. Version 1.0 defined as Phases 0 to 5.
* Transport interface in the `net` thread and lead-byte-safe string rule added as cheap provisions for backlog items.

### Revision 2.3
* Layered product: the Minimal profile (Ring 3, network only) is the reference product; the Full profile (Ring 0 driver) and the emergency serial channel are opt-in layers. Deployment profiles and installation added (3.1, 3.2).
* The driver loads dynamically by default; static loading only for the serial add-on.
* Automated hardware reset (GPIO) deferred to Phase 6. Manual reset by the operator is the baseline, and the bridge reports when one is needed.
* Network-only health model (TCP behavior and ICMP echo). A Ring 3 supervisor restarts a crashed worker, replacing the driver-based restart idea.
* Roadmap reordered: COM moved ahead of the driver so the Minimal profile completes first (Milestone A); heartbeat moved into the serial phase; Milestone B closes the Full profile.
* Test sets: minimal (95, 98 SE) and full (95, 95 OSR2, 98, 98 SE, Me).

### Revision 2.2
* OpenWatcom v2 C runtime import analysis recorded (section 10, item 8); C runtime usage rules added to section 7.

### Revision 2.1
* Network loop: non-blocking sockets, one `select()` loop, loopback wake-up for responses; retail Windows 95 added to the stall tests.
* New `io` worker and one-shot `exec` threads; the `net` thread keeps only `SYS` and the `HW` commands that cannot wait.
* UART ownership through VCOMM port contention with the port left enabled, instead of disabling it in Device Manager; UART self-test.
* Serial link: 14-byte heartbeat mini-frame and transmit ownership rules.
* Physical memory: caller buffer pinned before mapping, so nothing can block while frames are mapped.
* Disk: Int 13h path clarified (I/O Supervisor routing, capability probe, size limits); volume lock level policy (KB Q176905).
* Protocol: per-frame versus per-response limits, total length in the first frame, `MCP9X_E_TOO_LARGE` redefined.
* Failure model: a `Win16Mutex` stall is recovered by a driver reset, since a soft reset needs USER.
* Open questions updated with what the sources already settle.

### Revision 2 (changes since revision 1)
* Goal statement no longer claims Ring 0 code reduces hangs; added the failure model (now 3.3).
* Daemon thread model rebuilt around `Win16Mutex`: USER-free network thread, separate `ui` and `com` workers, deadlines, liveness reporting.
* Emergency channel: static loading, dedicated UART, heartbeat, fault hooks with correct ordering, polled monitor, serial link layer.
* Disk: logical sectors from Ring 3 via VWIN32 (FAT32 aware); physical sectors via nested V86 Int 13h; writes only under volume locks.
* I/O: Ring 3 port access, atomic Ring 0 sequences for index/data pairs.
* Protocol: 24-byte header with version, kind, separate flags and status, deadline; handshake, authentication, payload cap, events, cancellation, text encoding rules. The magic is now the byte string `MC9X` (was the integer `0x39584D43`).
* Safety: address allowlist, authentication, write classes, audit log, recovery ladder with hardware reset.
* GUI and COM: common controls via the shared arena, capture/input fallback, `IDispatch` pitfalls, wider `VARIANT` set, blocked-call handling.
* Build: static CRT with normally imported DLLs, import-table check, explicit OS baseline, VxD compiler and linker settings.
* Roadmap: new Phase 0 (test rig), exit criteria per phase, Ring 3 hardware tools moved to Phase 2, heartbeat moved to Phase 3.
* Host transport: stdio plus optional Streamable HTTP instead of stdio/SSE.
