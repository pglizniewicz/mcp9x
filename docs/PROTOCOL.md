# Payload layouts

PLAN.md section 5 defines the frame header, the rules and the status
codes; `proto/mcp9x.def` holds the constants. This file defines the
payload of each command. All integers are little-endian and unaligned.

Notation: `u8`, `u16`, `u32` are unsigned integers; `bytes[n]` is n raw
bytes; `str` is a `u16` byte length followed by that many bytes, without a
terminator, in the encoding class named with the field (ANSI, OEM or
UTF-16LE; PLAN.md 5.2).

## Frames

* A request has `kind = REQUEST`, `status = 0`, a `req_id` chosen by the
  client (not 0) and `timeout_ms` (0 = `DEFAULT_TIMEOUT_MS`; a value
  above `MAX_TIMEOUT_MS`, 600000, counts as `MAX_TIMEOUT_MS`).
* A response has `kind = RESPONSE`, the `cmd_id` and `req_id` of its
  request and `timeout_ms = 0`.
* A response with a status other than `OK` has an empty payload, except
  `E_WIN32` (payload begins with the `u32` `GetLastError` value),
  `E_VXD` (payload begins with the `u32` Win32 error code of the driver
  call) and `E_HRESULT` (payload begins with the `u32` `HRESULT`; section
  COM, "Errors", has the rest).
* A request that the daemon hands to one of its workers gets one
  answer: the response of the worker, or a status that the daemon sends
  when the deadline of the request passes first (`E_TIMEOUT`, or
  `E_UI_STALLED` during a ui stall, see below) or when a `SYS_CANCEL`
  names the request (`E_CANCELLED`). A worker that has returned has made
  the answer. Its response is sent also when the deadline has passed by
  the time the daemon sends it, so a request whose work was done is not
  answered with `E_TIMEOUT`.
* The daemon counts the deadline of a request with the tick count of
  the guest (`GetTickCount()`, the `tick` of `SYS_HEALTH`), from the
  time at which it has read the whole request. On an emulated machine
  that count can advance slower than the clock of the client, and the
  answer that the deadline brings then comes later than `timeout_ms`
  of the client's clock after the request. The bridge asks for `tick`
  before it gives a request up (`docs/TESTING.md`, "The wait of the
  bridge and the clock of the guest").
* When the daemon has no memory to hand a request to a worker, the
  request is not run and is answered with `E_TOO_LARGE`. A COM request
  is answered with `E_BUSY` then (section COM, "Deadlines and the late
  result").
* An event has `kind = EVENT` and `req_id = 0`.
* The daemon sets `FLAG_UI_STALLED` on every response and event it sends
  during a ui stall (see below).

### The ui stall

A thread of the daemon that runs no requests (`pulse`) calls `FindWindowA`
every 250 ms and stamps a tick when the call has returned. `FindWindowA`
waits while a 16-bit task holds `Win16Mutex` (`docs/STALL.md`). A stamp
older than one second is a ui stall. During a stall:

* every response and event has `FLAG_UI_STALLED`;
* a command that runs on the `ui` worker, on the `com` worker or on an
  `exec` thread, and `FS_DRIVES`, is answered with `E_UI_STALLED` at
  once and is not run;
* a request of these commands that a thread already holds is answered
  with `E_UI_STALLED` when its deadline passes, unless its worker has
  returned by then: such a request is answered with the response of the
  worker (section "Frames"). A `ui` request that had not started is
  then never run. A process launch that had started completes when the
  stall ends. A COM request that had started is answered with
  `E_TIMEOUT`, not with `E_UI_STALLED`, and its call completes when the
  stall ends (section COM, "Deadlines and the late result");
* the other commands of the `io` worker (registry, files, process list,
  process memory, sectors, volume locks) and the port commands are run
  and answered as at any other time (`docs/TESTING.md`).

A `ui` request that takes long for another reason (a window that does not
answer, a modal dialog) is not a stall: it ends with `E_TIMEOUT` at its
deadline, and until the worker returns from it, further `ui` commands are
answered with `E_BUSY` and `SYS_HEALTH` reports `HEALTH_UI_BUSY`.

### Multi-frame responses

A response whose payload exceeds the negotiated frame cap is sent as
several frames with the same `req_id`. Every frame but the last has
`FLAG_MORE`. The payload of the first frame begins with a `u32`: the
length of the whole response payload, not counting that `u32` itself. The
status of the response is the status of the first frame. A response that
fits one frame has no `FLAG_MORE` and no length prefix. A response payload
above `max_response` is not sent: the request is answered with
`E_TOO_LARGE`.

## Session

1. The client connects. The daemon closes at once a connection from an
   address other than the configured bridge address.
2. The first frame must be a `SYS_HELLO` request; anything else closes the
   connection.
3. `SYS_AUTH` follows. Until it succeeds, every other command is answered
   with `E_AUTH`. A failed `SYS_AUTH` is answered with `E_AUTH`, and the
   daemon then closes the connection.
4. A connection that has not passed `SYS_AUTH` within 10 s of the accept
   is closed.
5. The daemon serves one session. A new connection that passes `SYS_AUTH`
   replaces the open session: the daemon closes the old connection and
   abandons its requests. (A bridge that lost its connection without a
   TCP reset can so return without waiting for the old one to time out.)
   The COM objects and the locks of volumes and of disks of the old
   session are released (sections COM and HW).
6. A frame with a wrong magic or version, a `kind` other than `REQUEST`,
   a `req_id` of 0, or a `payload_len` above the cap closes the connection
   without an answer. The cap is 64 bytes until `SYS_AUTH` has succeeded
   and the `max_payload` of the `SYS_HELLO` response afterwards.
7. The daemon holds at most four connections, the session included; a
   further one is closed at once.
8. The daemon closes a connection with a TCP reset, never with the normal
   close, so the client sees "connection reset" where this file says
   "closes". After a last response (a failed `SYS_HELLO` or `SYS_AUTH`)
   the reset follows 500 ms later, or at once when the client closes
   first. Reason: a connection that the daemon closed normally and the
   client has not closed stays in the TCP stack of Windows 9x after the
   worker process has ended, and the stack then refuses connections to the
   next worker (measured on Windows 95 retail and 98 SE).

## SYS

### `SYS_HELLO` (0x0001)

Request, 24 bytes:

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `ver_min` | `u8` | lowest protocol version the client speaks |
| `ver_max` | `u8` | highest protocol version the client speaks |
| `reserved` | `u16` | 0 |
| `max_payload` | `u32` | largest frame payload the client accepts; at least `MIN_PAYLOAD` |
| `nonce` | `bytes[16]` | client nonce, random |

Response, 48 bytes:

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `version` | `u8` | chosen protocol version |
| `platform` | `u8` | `dwPlatformId`: 1 = Windows 9x, 2 = NT family |
| `os_major` | `u8` | 4 |
| `os_minor` | `u8` | 0 (95), 10 (98), 90 (Me) |
| `os_build` | `u16` | low word of the build number: 950, 1111, 1998, 2222, 3000 |
| `ansi_cp` | `u16` | `GetACP()` |
| `oem_cp` | `u16` | `GetOEMCP()` |
| `daemon_version` | `u16` | `DAEMON_VERSION` |
| `max_payload` | `u32` | frame cap of this session: the smaller of the two sides' caps |
| `max_response` | `u32` | ceiling of one whole response |
| `caps` | `u32` | `CAP_*` bitmap |
| `write_classes` | `u32` | `W_*` classes enabled on the daemon |
| `reserved` | `u32` | 0 |
| `nonce` | `bytes[16]` | server nonce, random |

`E_UNSUPPORTED` when the version ranges do not overlap, `E_BAD_ARGS` for a
malformed payload; the daemon closes the connection after either.

### `SYS_AUTH` (0x0002)

Request: `bytes[32]`, `HMAC-SHA-256(secret, "MCP9X-C1" || client_nonce || server_nonce)`.

Response: `bytes[32]`, `HMAC-SHA-256(secret, "MCP9X-S1" || server_nonce || client_nonce)`.
The client verifies it, so each side proves that it holds the secret.

The secret is the bytes of the `Secret` value of `MCP9X.INI`, as written
there (no terminator). The two labels are 8 ASCII bytes each.

### `SYS_PING` (0x0003)

Request: any payload. Response: the same payload. Answered by the `net`
thread.

### `SYS_HEALTH` (0x0004)

Request: empty. Response, 36 bytes:

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `uptime_ms` | `u32` | time since the worker process started |
| `ui_stall_ms` | `u32` | age of the `pulse` stamp when it is older than one second, else 0 |
| `jobs_pending` | `u32` | requests handed to a worker and not answered yet |
| `jobs_abandoned` | `u32` | requests whose worker has not finished them and which the daemon has answered at their deadline or after `SYS_CANCEL`, or whose session has ended; for the `com` worker the field counts only calls that have started |
| `restarts` | `u32` | worker restarts by the supervisor since the supervisor started |
| `flags` | `u32` | `HEALTH_*` |
| `sessions` | `u32` | sessions that passed `SYS_AUTH` since the worker started |
| `tick` | `u32` | `GetTickCount()` |
| `last_exit` | `u32` | exit code of the previous worker process, 0 when there was none |

A daemon on Windows 9x whose `MCP9X.INI` has `Driver=1` and that works
without the driver has one of three flags. The flag stays set until the
worker ends; the next worker checks everything again.

* `HEALTH_DRIVER_SKIPPED`: the worker found the file `MCP9XVXD.TRY` with
  contents beside `MCP9X.EXE`, or could not open that file, and therefore
  did not load the driver. A file with contents shows that an earlier load
  did not end: Windows stopped, the machine lost power, or the worker was
  ended during the load. The next workers do not load the driver either,
  until the file has been deleted.
* `HEALTH_DRIVER_DAMAGED`: `MCP9X.VXD` does not match the checksum at its
  end, or has none. The worker did not load it.
* `HEALTH_DRIVER_FAILED`: the worker has no driver for any other reason.
  `MCP9X.VXD` is missing or cannot be read, Windows did not load it, the
  driver did not return its version or is of another build, or
  `MCP9XVXD.TRY` could not be written.

With `Log=1` the log has the exact reason, with the Win32 error code when a
call of Windows failed.

### `SYS_SYSINFO` (0x0005)

Request: empty. Response: values read once when the worker started.

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `platform` | `u32` | `dwPlatformId` |
| `os_major` | `u32` | |
| `os_minor` | `u32` | |
| `os_build` | `u32` | low word of the build number |
| `ansi_cp` | `u32` | |
| `oem_cp` | `u32` | |
| `processor_type` | `u32` | `SYSTEM_INFO.dwProcessorType` (386, 486, 586) |
| `processors` | `u32` | number of processors |
| `mem_total_kb` | `u32` | physical memory |
| `page_size` | `u32` | |
| `csd` | `str` ANSI | `szCSDVersion` (" A", " B", ...) |
| `computer` | `str` ANSI | computer name |
| `windows_dir` | `str` ANSI | |
| `system_dir` | `str` ANSI | |
| `exe_path` | `str` ANSI | path of the daemon |

### `SYS_CANCEL` (0x0006)

Request: `u32 req_id`. Response: `u32 found` (1 when a pending request had
that id). The cancelled request is answered with `E_CANCELLED`. A call
that a worker has started goes on. A request whose worker has returned,
and which the daemon has not answered yet, cannot be cancelled any more:
it is answered with the response of the worker, which is sent before the
response of `SYS_CANCEL`, and `found` is 1. A COM request that has
started is answered with `E_TIMEOUT` in place of `E_CANCELLED`, and the
result of its call is kept (section COM, "Deadlines and the late
result").

### `SYS_SUBSCRIBE` (0x0007)

Request: `u32 mask` (`EVMASK_*`). Response: `u32 mask`, the events the
daemon will send on this session. The mask replaces the previous one.

### `SYS_RESET` (0x0008)

Request: `u32 mode` (0 = restart Windows, 1 = shut down, 2 = log off;
3 is described below), `u8 force` (1 = `EWX_FORCE`: programs are not
asked). Needs the write class `W_GENERAL`. Response: empty. The daemon
answers first and calls `ExitWindowsEx` 500 ms later on a thread of its
own; `E_BUSY` while an earlier call has not returned, `E_WIN32` when the
daemon could not signal that thread. A failure of `ExitWindowsEx` is
written to the log only. The caller sees the result from outside: the
connection ends,
and after a restart the daemon of the next run of Windows answers.
Three fields of `SYS_HEALTH` tell which daemon answers, without a clock
of the caller: `tick` starts at zero with Windows; `tick - uptime_ms` is
the tick at which the worker started and is the same in every answer of
one worker; `restarts` grows when the supervisor starts the worker again
and is zero for the supervisor of the next run. A small `uptime_ms`
alone also follows a restart of the worker, and a `tick` below the one
read before the call is missing when the call came within seconds of the
start of Windows.

Without `force` a program with an unsaved document asks the user, and
`ExitWindowsEx` returns only after the answer. The dialog is in the
window tree and can be answered with the `UI` commands.
`E_UI_STALLED` during a ui stall.

**Mode 3 (`RESET_HARD`)** resets the machine through the driver
`MCP9X.VXD`, without a shutdown of Windows (`PLAN.md` 4.2.3). The request
is the same; the daemon does not read `force`. The `net` thread answers
it, so the daemon does not refuse it because of a ui stall or of a call of
the modes 0 to 2 that has not returned. Statuses, in this order:
`E_BAD_ARGS` for a payload that is not 5 bytes long, `E_DENIED` without
`W_GENERAL`, `E_UNSUPPORTED` when the hello lacks `CAP_HARD_RESET`,
`E_BUSY` while an earlier call of this mode has not ended, `E_WIN32` when
the daemon could not signal its thread. Response: empty. 500 ms after the
answer a thread of the daemon has the driver set a time-out of 30 s,
writes its log, closes it and calls the driver again. The time-out resets
the machine when the thread does not reach that second call; when the
driver could set none, the thread leaves the log as it is. In the second
call the driver writes the changed data of the volumes `C:` to `Z:` to
the disks, one volume after the other, and then makes the keyboard
controller pulse the reset line of the processor. If the data of a volume
is not written within 60 s, the machine is reset in the middle of that
write. No program is closed or asked. When the machine still runs after the
pulse, the daemon writes the error of the driver to its log, and the mode
can be called again.

## Common rules of the tool commands

* `hwnd`, `hmenu`, process ids and registry roots are `u32` values of the
  guest, passed back as they were received.
* `blob` is a `u32` byte length followed by that many bytes. It is used
  where the data can exceed the 65535 bytes of a `str`.
* Text is ANSI in the code page of the guest unless a field says OEM.
* A command that changes the registry, a file or a process needs the write
  class `W_GENERAL` on the daemon, and answers `E_DENIED` without it. So
  do the COM commands that create an object, attach to one or call a
  member (`COM_CREATE`, `COM_GET_ACTIVE`, `COM_INVOKE`), whatever the
  member does: the daemon cannot tell a call that only reads from one
  that changes something. The other COM commands check no class; without
  `W_GENERAL` no handle exists that they could take.
  Commands with a class of their own say so. The daemon checks no write
  class for the `UI` commands, also not for those that change a window
  or play input (`UI_SET_TEXT`, `UI_MESSAGES`, `UI_INVOKE_MENU`,
  `UI_WINDOW_ACTION`, `UI_INPUT`, `UI_TYPE_TEXT`). The bridge refuses
  its tools that change a window when `W_GENERAL` is off on either side;
  another client with the secret is not refused. That is a decision
  (`PLAN.md`, section 10, item 17).
* A Win32 call that fails gives `E_WIN32` with the `GetLastError` value.
* A `timeout_ms` field inside a payload limits one window message; 0 means
  300 ms, and a value above 30000 counts as 30000. It is not the deadline
  of the request (frame header).
* A path or a registry key path is shorter than 260 and 512 bytes; a
  longer one, or one that contains a zero byte, gives `E_BAD_ARGS`.

## UI

All UI commands run on the `ui` worker. Every message to a window goes
through `SendMessageTimeoutA` with `SMTO_ABORTIFHUNG`.

### `UI_WINDOW_TREE` (0x0101)

Request:

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `root` | `u32` | 0 = the top-level windows; otherwise the children of this window |
| `max_depth` | `u16` | levels below the first one to list; 0 = the first level only |
| `flags` | `u16` | `UI_TREE_*` |
| `max_nodes` | `u32` | stop after this many nodes; 0 = 500 |
| `max_text` | `u16` | longest text per node in bytes; 0 = 128 |
| `timeout_ms` | `u16` | limit of one `WM_GETTEXT` |
| `class_filter` | `str` | when not empty: first-level windows whose class equals it, without case |
| `text_filter` | `str` | when not empty: first-level windows whose text contains it, without case |

Response: `u32 count`, `u8 truncated` (1 when `max_nodes` ended the list),
then `count` nodes in pre-order (a parent before its children):

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `hwnd` | `u32` | |
| `parent` | `u32` | the listed parent, 0 on the first level |
| `depth` | `u16` | 0 on the first level |
| `flags` | `u16` | `UI_NODE_*` |
| `style` | `u32` | `GWL_STYLE` |
| `exstyle` | `u32` | `GWL_EXSTYLE` |
| `id` | `u32` | `GetDlgCtrlID` for a window with `WS_CHILD`, else 0 |
| `pid` | `u32` | process of the window |
| `tid` | `u32` | thread of the window |
| `left`, `top`, `right`, `bottom` | 4 x `u32` | `GetWindowRect`, screen coordinates, signed |
| `class` | `str` | |
| `text` | `str` | empty with `UI_TREE_NO_TEXT` or `UI_NODE_HUNG` |

When a window does not answer `WM_GETTEXT` in time it gets
`UI_NODE_HUNG`, and so does every other window of the same thread in this
response, without another attempt: one hung program costs one timeout.

### `UI_GET_TEXT` (0x0102)

Request: `u32 hwnd`, `u32 timeout_ms`, `u32 max_bytes` (0 = 65536, at
most 1048576). Response: `u32 full_len` (`WM_GETTEXTLENGTH`), `blob text`.
`E_TIMEOUT` when the window does not answer; `E_BAD_ARGS` when `hwnd` is
not a window.

### `UI_SET_TEXT` (0x0103)

Request: `u32 hwnd`, `u32 timeout_ms`, `blob text`. Sends `WM_SETTEXT`.
Response: `u32 result`. `E_TIMEOUT`, `E_BAD_ARGS` as above.

### `UI_MESSAGES` (0x0104)

Sends a list of window messages in order. It is the one primitive under
the control tools of the bridge: the bridge builds the structures of the
standard and common controls (`LVITEMA`, `TVITEMA`, ...) itself.

Request: `u32 timeout_ms`, `u16 count` (1 to 256), then `count` entries:

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `hwnd` | `u32` | |
| `msg` | `u32` | |
| `wparam` | `u32` | |
| `mode` | `u8` | `UI_MSG_*` |
| `lparam` | `u32` | `SEND` and `POST` only |
| buffer | see below | `SEND_BUF` and `SEND_SHARED` only |

A buffer entry has, in place of `lparam`:

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `size` | `u32` | size of the buffer, at most `UI_MSG_ARENA_SIZE`; it is zero-filled first |
| `nfix` | `u16` | number of pointer fields, at most 8 |
| `fix` | `nfix` x (`u32 at`, `u32 to`) | the 32-bit field at offset `at` is set to the address of offset `to` of the buffer |
| `data` | `blob` | copied to offset 0 before the pointer fields are set |
| `out_off` | `u32` | part of the buffer to return after the message |
| `out_len` | `u32` | |

`lParam` is the address of the buffer. With `SEND_BUF` the buffer is
memory of the daemon: correct for the messages below `WM_USER`, which
Windows copies between processes (`WM_GETTEXT`, `LB_GETTEXT`,
`CB_GETLBTEXT`, ...). A `SEND_BUF` entry with a message at or above
`WM_USER` is refused with `E_BAD_ARGS`: the control would use the address
in its own process and read and write its own memory there. With
`SEND_SHARED` the buffer is a view of a file mapping on the paging file,
which on Windows 9x has the same address in every process (at or above
0x80000000); the messages of the common controls need it. Where the view
is below 0x80000000 (NT family, Wine) a `SEND_SHARED` entry ends the list
with `E_UNSUPPORTED`.

`EM_GETLINE` (0x00C4) is refused with `E_UNSUPPORTED` on Windows 9x: sent
to an edit control of another process it ends the sending process
(measured on Windows 95 and 98 SE, `docs/TESTING.md`). `WM_GETTEXT`
returns the text of an edit control.

A window can process a message after the daemon has stopped waiting for
it. After a `SEND_SHARED` entry that timed out the daemon therefore uses
another view for the next entries, until that window is gone or answers
again. With 16 views waiting for windows in this way a `SEND_SHARED`
entry ends the list with `E_BUSY`.

Response: `u16 done`, `u16 stop_status`, then `done` results, each
`u32 result`, `blob out`. `stop_status` is `OK` when every entry ran;
otherwise the entry number `done` failed with that status (`E_TIMEOUT`:
the window did not answer; `E_BAD_ARGS`: not a window, or a field out of
range; `E_UNSUPPORTED`; `E_BUSY`) and the entries after it did not run. The status
of the response frame is `OK` in these cases, so that the results of the
entries before the failure arrive.

### `UI_GET_MENU` (0x0105)

Request: `u32 hwnd`, `u8 which` (0 = menu bar, 1 = system menu),
`u8 init` (1 = send the window what it gets when the user opens the menu:
`WM_INITMENU` once, then `WM_INITMENUPOPUP` before the items of each
submenu are read, so that the program updates their state and content),
`u16 max_depth` (submenu levels below the first; 0 = the first level
only), `u32 timeout_ms`.

Response: `u32 hmenu`, `u32 count`, then `count` items in pre-order:

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `depth` | `u16` | 0 = an item of the menu itself |
| `position` | `u16` | index in its menu |
| `id` | `u32` | command id; for a submenu item, its `hmenu` |
| `state` | `u32` | `UI_MENU_*` |
| `text` | `str` | as stored: `&` marks the mnemonic, a tab precedes the accelerator text |

`E_BAD_ARGS` when the window has no such menu.

### `UI_INVOKE_MENU` (0x0106)

Request: `u32 hwnd`, `u32 id`, `u8 which` (0 = menu bar: `WM_COMMAND`;
1 = system menu: `WM_SYSCOMMAND`), `u8 force`.

The daemon looks the item up in the menu (all levels), with the messages
of `init` as in `UI_GET_MENU`. Response:
`u32 posted` (1 when the message was posted), `u32 state` (`UI_MENU_*` of
the item). An item that is grayed or disabled is not posted unless
`force` is 1. `E_BAD_ARGS` when the menu has no item with that id.

### `UI_WINDOW_ACTION` (0x0107)

Request: `u32 hwnd`, `u8 action` (`UI_ACT_*`). Response: empty.

`FOREGROUND` makes a top-level window the foreground window and restores
it when it is minimized. `RESTORE`, `MINIMIZE`, `MAXIMIZE` and `CLOSE`
post the message that the system menu command would send. `FOCUS` gives
the keyboard focus to a window, most often a control: the daemon attaches
its ui thread to the input of the thread of the window for the call. It
does not bring the top-level window to the foreground. `E_TIMEOUT` when
the window does not answer; `E_BAD_ARGS` when the window did not take the
focus (a disabled or hidden window). An action whose call fails gives
`E_WIN32` with the error of the call; `FOREGROUND` does so under Wine
(error 5).

### `UI_CAPTURE` (0x0108)

Request: `u32 hwnd` (0 = the whole screen), `u8 client` (1 = client area
only).

Response: `u32 width`, `u32 height`, `u8 encoding` (1 = run-length), then
the pixel data: rows from the top, pixels left to right, 3 bytes per pixel
(blue, green, red), no padding. Run-length coding over whole pixels: a
control byte `n` below 128 is followed by `n + 1` literal pixels; a control
byte of 128 or more is followed by one pixel that repeats `n - 126` times
(2 to 129). A run does not cross the end of a row.

### `UI_INPUT` (0x0109)

Request: `u16 count` (at most 256), then `count` events of 12 bytes:
`u8 kind` (`UI_IN_*`), `u8 flags`, `u16 code`, `u32 a`, `u32 b`. The whole
list is checked before the first event is played; a wrong event gives
`E_BAD_ARGS` and nothing is played. A move to a point outside the screen
is a wrong event.

| Kind | `flags` | `code` | `a` | `b` |
| :--- | :--- | :--- | :--- | :--- |
| `KEY` | `UI_IN_KEY_UP`, `UI_IN_KEY_EXTENDED` | virtual key, 1 to 255 | scan code, 0 = from the layout | 0 |
| `MOUSE_MOVE` | 0 | 0 | x, screen pixels, below the width of the screen | y, below the height of the screen |
| `MOUSE_BUTTON` | 1 = release | 0 left, 1 right, 2 middle | 0 | 0 |
| `DELAY` | 0 | 0 | milliseconds, at most 2000 | 0 |

The daemon plays the events with `keybd_event` and `mouse_event`.
Response: empty.

### `UI_TYPE_TEXT` (0x010A)

Request: `u32 key_delay_ms` (at most 500), `blob text` (at most 4096
bytes). When the active layout has a key for every character of the
text, each character is typed through `VkKeyScanA` with the Shift, Ctrl
and Alt state it reports. Otherwise every character of the text is posted
as `WM_CHAR` to the window with the keyboard focus: a window reads a
posted character before key events that it has not read yet, so the two
ways are not mixed in one text. For the same reason a text that is
posted must not follow a typed text before the window has read the keys.
A line feed is typed as the Enter key; a carriage return before a line
feed is skipped. The keys go to the window that has the focus: bring the
target to the foreground first. Response: `u32 typed`, `u32 posted`
(numbers of characters; one of them is 0).

## REG

`root` is the Win32 value of the predefined key (`HKEY_CLASSES_ROOT`
0x80000000, `HKEY_CURRENT_USER` 0x80000001, `HKEY_LOCAL_MACHINE`
0x80000002, `HKEY_USERS` 0x80000003, `HKEY_CURRENT_CONFIG` 0x80000005,
`HKEY_DYN_DATA` 0x80000006); another value gives `E_BAD_ARGS`. `path` is
the subkey path with backslashes, empty for the root itself.

### `REG_ENUM` (0x0201)

Request: `u32 root`, `str path`, `u32 max_items` (per list; 0 = 1000),
`u32 max_data` (bytes of data per value; 0 = none).

Response: `u8 truncated`, `u32 nkeys`, `nkeys` x `str name`,
`u32 nvalues`, `nvalues` x (`str name`, `u32 type`, `u32 size`,
`blob data`). `size` is the full size of the value; `data` holds its first
`max_data` bytes. The default value has the empty name.

### `REG_GET` (0x0202)

Request: `u32 root`, `str path`, `str name`. Response: `u32 type`,
`blob data`. A value above 1048576 bytes gives `E_TOO_LARGE`.

### `REG_SET` (0x0203)

Request: `u32 root`, `str path`, `str name`, `u32 type`, `blob data`.
The key must exist. Response: empty. For `REG_SZ` and `REG_EXPAND_SZ` the
data includes the terminating zero byte, as Win32 stores it.

### `REG_CREATE_KEY` (0x0204)

Request: `u32 root`, `str path`. Response: `u32 created` (1 = the key did
not exist).

### `REG_DELETE_VALUE` (0x0205)

Request: `u32 root`, `str path`, `str name`. Response: empty.

### `REG_DELETE_KEY` (0x0206)

Request: `u32 root`, `str path` (not empty), `u8 recursive`. On Windows 9x
`RegDeleteKey` removes a key with all its subkeys; without `recursive` the
daemon answers `E_BAD_ARGS` for a key that has subkeys. Response: empty.

## PROC

### `PROC_LIST` (0x0220)

Request: empty. Response: `u32 count`, then per process `u32 pid`,
`u32 parent_pid`, `u32 threads`, `u32 priority` (base priority of its
threads), `str exe` (path).

### `PROC_KILL` (0x0221)

Request: `u32 pid`, `u32 exit_code`. Runs on an `exec` thread, because
`TerminateProcess` waits for `Win16Mutex`. The pid of the daemon itself
gives `E_BAD_ARGS`. Response: empty.

A process id names a process only while that process runs. On Windows
95 retail and Windows 98 SE a process that was started after another
had ended got the id of the ended one in 23 of 32 runs
(`docs/TESTING.md`, "The deadlines of COM requests and the late
result").

### `PROC_EXEC` (0x0222)

Request: `u32 flags` (`EXEC_*`), `u32 wait_ms`, `u32 max_output`
(0 = 65536, at most 1048576), `str command` (shorter than 1024 bytes),
`str directory` (empty = the directory of the daemon).

Runs on an `exec` thread, with `bInheritHandles` FALSE. With
`EXEC_CAPTURE` the daemon starts `COMMAND.COM /C command > file` with a
hidden window, waits like `EXEC_WAIT`, and returns the first `max_output`
bytes of the file, which is OEM text.

Response: `u32 pid`, `u8 exited`, `u32 exit_code` (always present; 0
unless `exited` is 1), `blob output`. A wait that ends at `wait_ms` is not an error: `exited` is
0 and the process keeps running. The deadline of the request has to be
longer than `wait_ms`.

### `PROC_READ_MEM` (0x0223)

Request: `u32 pid`, `u32 address`, `u32 length` (at most 1048576).
Response: `blob data`.

### `PROC_WRITE_MEM` (0x0224)

Request: `u32 pid`, `u32 address`, `blob data`. Write class `W_PROCMEM`.
Response: empty.

## FS

Paths are full paths with a drive letter. Times are `FILETIME` values
(two `u32`, low part first, UTC as the file system gives them).

### `FS_LIST` (0x0240)

Request: `str directory`, `str pattern` (empty = `*`), `u32 max_items`
(0 = 1000). Response: `u8 truncated`, `u32 count`, then per entry
`u32 attributes`, `u32 size_low`, `u32 size_high`, `u32 mtime_low`,
`u32 mtime_high`, `str name` (long name), `str short_name` (empty when it
equals the long name). The entries `.` and `..` are left out.

### `FS_STAT` (0x0241)

Request: `str path`. Response: `u32 attributes`, `u32 size_low`,
`u32 size_high`, creation, last access and last write time (3 x 2 `u32`).
For a root directory (`C:\`) only `attributes` is filled.

### `FS_READ` (0x0242)

Request: `str path`, `u32 offset_low`, `u32 offset_high`, `u32 length`
(at most 1048576). Response: `u32 size_low`, `u32 size_high` (size of the
file), `blob data` (shorter than `length` at the end of the file). The
file is opened and closed by each request.

### `FS_WRITE` (0x0243)

Request: `str path`, `u32 offset_low`, `u32 offset_high`, `u8 flags`
(`FS_WRITE_*`), `blob data`. Without a flag the file must exist.
`FS_WRITE_CREATE` creates the file or cuts an existing one to length 0
before the write; `FS_WRITE_NEW` fails when the file exists. A file is
written in parts with `FS_WRITE_CREATE` on the first request only.
Response: `u32 written`.

### `FS_DELETE` (0x0244), `FS_MKDIR` (0x0245), `FS_RMDIR` (0x0246)

Request: `str path`. Response: empty. `FS_RMDIR` removes an empty
directory.

### `FS_MOVE` (0x0247)

Request: `str from`, `str to`. `MoveFileA`: renames a file or a directory;
moves a file to another volume. Response: empty.

### `FS_DRIVES` (0x0248)

Request: empty. Response: `u32 count`, then per drive `u8 letter` (ASCII),
`u8 type` (`GetDriveType`), `u8 ready` (1 when the volume could be read),
`u32 total_kb`, `u32 free_kb`, `str label`, `str file_system`. Drives A:
and B: are listed with `ready` 0 and are not touched. `E_UI_STALLED`
during a ui stall: the command waits for `Win16Mutex`.

## COM

The COM commands exist when `SYS_HELLO` reports `CAP_COM`: the `com`
worker called `CoInitialize` when the daemon started. Without the
capability they answer `E_UNSUPPORTED`. All of them run on the `com`
worker, the only thread of the daemon that calls OLE, and they reach an
object through `IDispatch` only. Text of this namespace is UTF-16LE:
`str` for names, `blob` for the text of a value.

Where this section cites M1 to M13, it states what OLE did in the
measurement of that number on the systems of the test bench
(`docs/TESTING.md`, "Phase 3: OLE measurements before the protocol
text"); a measurement that did not run on all seven systems is cited
with the systems it ran on. Everything else in the section is what the
daemon does.

### Handles

An object that the session holds has a handle: a `u32` that is never 0.
The client passes it back as it was received.

* A handle belongs to the session that received it. A value that is no
  handle of the session gives `E_BAD_ARGS`; so does a handle that
  `COM_RELEASE` has taken, and a handle inside a late result that no
  `COM_RESULT` has returned yet (below).
* A handle of an earlier worker process is no handle of the session
  either. Each worker process starts the counters inside its handles at
  random values, so an old value is unlikely to be in use again; it is
  not impossible. A client keeps the handles of its session and sends no
  other.
* Every object in a response gets a handle of its own. The daemon does
  not recognize an object that it holds already: a member that returns
  the same object twice gives two handles, and each needs its
  `COM_RELEASE`.
* A session holds at most `COM_MAX_HANDLES` (1024) objects. A response
  that needs more is replaced by `E_TOO_LARGE`, and the objects of that
  response are released. The call itself was made.
* When the session ends, the `com` worker releases its objects. A COM
  request of the next session waits for that release (see "Deadlines and
  the late result").
* When the session holds no object and the `com` worker has released an
  object since the last such call, the worker calls
  `CoFreeUnusedLibraries`, with which OLE unloads the in-process servers
  that have no object left. The release can be that of `COM_RELEASE`,
  that of the objects of a session that ended, or that of an object
  which OLE made for a `COM_CREATE` or `COM_GET_ACTIVE` that failed
  after it. The worker makes the call once more 11 minutes after the
  last call that followed a release, when the session holds no object
  then. While the session holds an object, of any server, the worker
  does not make the call, and the files of the in-process servers that
  the session used stay in use.
  The call does not determine when a server is unloaded. In M12, which
  ran on Windows 95 retail and Windows 98 SE, the first call unloaded
  the server of the fixture, and its file could be renamed, with one
  exception: on Windows 98 SE the server registered with the
  `ThreadingModel` `Both` or `Free` stayed loaded in every call of the
  first 10 minutes, and the call 11 minutes after the release unloaded
  it.
* An exception that an in-process server raises while OLE unloads it
  ends the worker process, and the session with it. The supervisor
  starts the next worker, `last_exit` of `SYS_HEALTH` is 81 (a worker
  that an unhandled exception ended), and the log of the daemon names
  the module of the exception. The worker makes the call only when the
  session holds no object, so the session loses no object by it. It
  makes the call before it answers the request that led to it: that
  request gets no response, and its connection ends. After the end of a
  session the exception ends the worker while the next connection is
  open, and can end it before the login of that connection is complete.
  A COM request of that connection which waits for the release gets no
  response then; it was not started.
  In M13, on the same two systems, an exception in `DllMain` did not
  reach a handler around the call, and after an exception in
  `DllCanUnloadNow` that a handler took, Windows 98 SE left that server
  loaded in the two later calls.
* The daemon ends no server process; `PROC_LIST` and `PROC_KILL` find
  and end one. What is known of a server whose client is gone comes
  from M6, where a test client ended itself with `TerminateProcess`
  about 2 s after its start, with an object held: the local server of
  the fixture kept running, and the next client of its class got an
  object in that same process. With no next client that server, which
  ends with its last object, ended by itself after about 8 minutes on
  Windows 98, 98 SE and Me, and still ran after 30 minutes on Windows 95
  retail and the Polish Windows 95 OSR2. With the worker process of the
  daemon as the client, ended by an exception while it held an object
  or was inside a call, the first part was the same on Windows 95 retail
  and Windows 98 SE (`docs/TESTING.md`): the server kept running, and
  the next worker got a new object in that process. On Windows Me, in
  one of 25 creations, such a next worker got its object from a second
  server process, which OLE had started while the first still ran
  (`docs/TESTING.md`, "Windows Me: two tests"). In two later runs of
  `tests/live` on each of the three Windows 95 systems, Windows 98 SE,
  the Polish Windows 98 SE and Windows Me (2026-12-22), the next worker
  got its object from the server process that was already running, in
  both creations of each run. How long such a server runs without a
  next client was not measured again.

### Values

A value is a `u8` tag and its content. The tag of a type that OLE has is
its `VARTYPE`. `i16`, `i32` and `i64` are signed integers.

| Tag | Name | Content |
| :--- | :--- | :--- |
| 0 | `EMPTY` | none |
| 1 | `NULL` | none |
| 2 | `I2` | `i16` |
| 3 | `I4` | `i32` |
| 4 | `R4` | 4 bytes, IEEE 754, little-endian |
| 5 | `R8` | 8 bytes, IEEE 754, little-endian |
| 6 | `CY` | `i64`: the amount times 10000 |
| 7 | `DATE` | 8 bytes as `R8`: the `DATE` of OLE (days since 1899-12-30, the time of day in the fraction) |
| 8 | `BSTR` | `blob` UTF-16LE; the text may contain the character 0 |
| 9 | `DISPATCH` | `u32` handle; 0 is no object |
| 10 | `ERROR` | `u32`, the `SCODE` |
| 11 | `BOOL` | `u8`, 0 or 1 |
| 17 | `UI1` | `u8` |
| 0x80 | `MISSING` | none; request only |
| 0x81 | `COERCED` | `u16 vt`, `blob text`; response only |
| 0x82 | `UNSUPPORTED` | `u16 vt`; response only |
| 0x83 | `ARRAY` | see below |

* `MISSING` is an optional argument that is left out. The daemon passes
  `VT_ERROR` with `DISP_E_PARAMNOTFOUND` for it. It is valid as an
  argument only, not inside an array.
* `DISPATCH` in a request is a handle of the session, which stays valid,
  or 0. In a response it is a new handle. A value of the type
  `VT_UNKNOWN` is sent as `DISPATCH` when its object has `IDispatch`,
  and as `DISPATCH` 0 when it has no object.
* The text of a `BSTR` in a response has two bytes for each character
  that OLE counts for the string (`SysStringLen`).
* `COERCED` is a value of a type that the table does not have. `vt` is
  its `VARTYPE`, and `text` is what `VariantChangeTypeEx` gives for
  `VT_BSTR` with the locale 0x0409.
* `UNSUPPORTED` is a value for which that conversion gave no text (it
  failed, or raised an exception), an array that `ARRAY` does not
  cover, an object without `IDispatch`, or a value whose type has
  `VT_BYREF` (a value passed by reference), `VT_VECTOR` or `VT_RESERVED`.
  `vt` is its `VARTYPE`.
* Which types the conversion takes depends on the OLE of the system.
  Measured on 2026-12-18 with `VT_UI2`, `VT_UI4` and `VT_I1`
  (`docs/TESTING.md`, "Values and `COM_INVOKE`"): on Windows 98 SE all
  three were sent as `COERCED`, from an in-process server and from a
  local one. On Windows 95 retail a value of an in-process server was
  sent as `UNSUPPORTED`; a local server there gave no value, because
  `Invoke` returned `DISP_E_BADVARTYPE` (0x80020008).
* A request with a tag that is not valid there, a `BOOL` other than 0 or
  1, or a `BSTR` of an odd length gives `E_BAD_ARGS`.

`ARRAY`: `u8 dims` (1 or 2), then for each dimension `i32 lower` (the
lower bound) and `u32 count`, then the elements, each a value with its
tag. The elements of two dimensions come row by row: the second index
changes fastest. The daemon reads and writes each element of a
`SAFEARRAY` by its indexes (`SafeArrayPtrOfIndex`).

* An array has as many elements as the product of its counts. A
  `count` of 0 makes an array of no elements, whatever the other count
  is. Such an array keeps its bounds in both directions: measured on
  Windows 95 retail and Windows 98 SE with one dimension and with two,
  for a count of 0 in the first, in the second and in both, with an
  in-process server and with a local one (`docs/TESTING.md`, "Arrays").
* In a request the daemon makes a `SAFEARRAY` of `VARIANT`. These
  requests give `E_BAD_ARGS` before anything is allocated:
  * more elements than the bytes left in the payload; every element
    takes at least one byte;
  * a dimension whose last index, `lower` + `count` - 1, is above
    2147483647;
  * a dimension with a `count` above `COM_MAX_COUNT` (268435455). Only
    an array of no elements can have such a count. The limit is what
    both measured systems take: with 268435456 and a count of 0 in the
    other dimension, `SafeArrayCreate` of Windows 95 retail makes no
    array when the first dimension has the large count, and that of
    Windows 98 SE makes none when the second has it. With 268435455
    both make the array in both orders.
* When OLE makes no array for the bounds (`SafeArrayCreate` returns
  none), the answer is `E_WIN32` with 8, as for an argument for which
  the daemon has no memory (`COM_INVOKE`).
* An object in an array of a request is a handle of the session, as an
  object argument is. The array holds no reference of its own to it.
* In a response an `ARRAY` stands for a `SAFEARRAY` of `VARIANT`, or of
  one type of the table; every element then has the tag of that type.
  The element types are `VT_I2`, `VT_I4`, `VT_R4`, `VT_R8`, `VT_CY`,
  `VT_DATE`, `VT_BSTR`, `VT_DISPATCH`, `VT_ERROR`, `VT_BOOL`,
  `VT_VARIANT`, `VT_UNKNOWN` and `VT_UI1`. An element of `VT_UNKNOWN`
  is sent as the value of that type is.
* Every object in an array of a response gets a handle, under the rules
  of "Handles". When the session cannot hold them all, the response is
  replaced by `E_TOO_LARGE` and every object of the array is released,
  those that had got a handle too. The same holds for an array that
  makes the response larger than a COM response may be (`max_response`
  minus `COM_RESULT_OVERHEAD`, see "Deadlines and the late result").
* An array may contain arrays, to `COM_MAX_DEPTH` (4) levels in all. A
  deeper one gives `E_BAD_ARGS` in a request; in a response the array at
  the fifth level is `UNSUPPORTED`.
* These arrays are `UNSUPPORTED` in a response, with the `VARTYPE` of
  the array (`VT_ARRAY`, 0x2000, and the element type) as `vt`: an array
  of more than two dimensions; one of another element type; one whose
  elements do not have the size of the element type.
* Which element types an array can have depends on the OLE of the
  system. Measured on 2026-12-19 with `VT_I1`, `VT_UI2`, `VT_UI4`,
  `VT_INT` and `VT_UINT`: `SafeArrayCreate` of Windows 98 SE makes such
  an array, and it is sent as `UNSUPPORTED`; that of Windows 95 retail
  makes none.

### Deadlines and the late result

A call into an object returns when the object returns, and the daemon
does not end it. (The message filter of OLE can cancel a waiting call
only while a window message waits in the queue of the calling thread,
M3.) The deadline of a COM request therefore decides when the client
gets an answer, not when the call ends, and a client has to know whether
a request was run. The rules, which differ from those of the other
workers:

* **Not started.** A request that the daemon did not start is answered
  with `E_BUSY` or, during a ui stall, with `E_UI_STALLED`. It is never
  run afterwards: no call was made, and the handle of a `COM_RELEASE` is
  still valid. A request gets this answer at once while a call occupies
  the `com` worker or a ui stall lasts, or when the daemon has no memory
  for it (`E_BUSY`), and at its deadline when it waited until then:
  behind another request of the session, or for the release of the
  objects of an ended session. A request that `SYS_CANCEL` names before
  it has started is answered with `E_CANCELLED` and is not run either.
* **Started.** A request that has started when its deadline passes is
  answered with `E_TIMEOUT`, during a ui stall too. `SYS_CANCEL` of a
  request that has started ends the wait in the same way: the answer is
  `E_TIMEOUT`, not `E_CANCELLED`, because the call goes on. `E_TIMEOUT`
  is the only status of a COM request that leaves a call running.
* **Occupied.** The `com` worker is occupied until that call returns.
  A call that runs when its session ends occupies the worker in the same
  way. For that time every COM command is answered with `E_BUSY` at once
  (`E_UI_STALLED` during a ui stall), and `SYS_HEALTH` has
  `HEALTH_COM_BUSY`.
* **After the end of a session.** The worker releases the objects of
  the session, one `Release` for each. `SYS_HEALTH` has
  `HEALTH_COM_BUSY` for that time as well; a call that occupies the
  worker counts in `jobs_abandoned`, the release does not. A COM command
  of the next session is not refused for the release: the request
  waits, and the worker starts it when the release is made, so the
  request finds no object of the session before. On Windows 95 retail
  and Windows 98 SE the release of 256 objects of a local server took
  less than 0.2 s (`docs/TESTING.md`, "The first COM request of a
  session"). The release can take longer: the `Release` of an object of
  a local server can wait for that server as a call does (see "What a
  call can wait for"), and while a 16-bit program held `Win16Mutex` the
  worker began the release only when the hold had ended
  (`docs/TESTING.md`, "The order of the release and of the request"). A
  request whose deadline passes meanwhile is answered as one that was
  not started, with `E_BUSY` or, during a ui stall, with `E_UI_STALLED`,
  and is not run.
* **Late result.** When the call of a request that was answered with
  `E_TIMEOUT` returns, the daemon keeps the response that it would have
  sent, status and payload, as the late result of the session.
  `COM_RESULT` returns it.

The late result:

* A session has one. Every command of this section but `COM_RESULT`
  leaves one after `E_TIMEOUT`, `COM_RELEASE` and `COM_MEMBERS` too.
* It stays until the next late result replaces it or the session ends.
  `COM_RESULT` does not remove it, so a client can ask again.
* `SYS_HEALTH` has `HEALTH_COM_RESULT` from the moment a late result is
  kept until a `COM_RESULT` returns it, or until it is gone.
* The objects in a late result get their handles when the call returns,
  but these are handles of the session only from the first `COM_RESULT`
  that returns the result. When the result is replaced before that, or
  the session ends, the daemon releases them. Example: a call of a
  member that returns an object gets `E_TIMEOUT`; before a `COM_RESULT`,
  a `COM_RELEASE` of another handle gets `E_TIMEOUT` as well. Its result
  replaces the first, and the returned object is released unseen. A
  client asks for a late result before it sends its next COM command.
* A late result of a session that has ended meanwhile is not kept, and
  its objects are released.

The payload of a COM response is at most `max_response` minus
`COM_RESULT_OVERHEAD` (16) bytes, so that `COM_RESULT` can return every
late result; a larger one gives `E_TOO_LARGE`, and its objects are
released.

### Errors

A call of OLE or of the object that fails gives `E_HRESULT` with this
payload:

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `hresult` | `u32` | the `HRESULT` |
| `step` | `u8` | `COM_STEP_*`: the call that failed |
| `fault` | `u32` | 0, or the code of an exception that the daemon caught in the call (0xC0000005 for an access violation) |
| `arg` | `u32` | the argument that `Invoke` named as wrong, counted from 0 in the order of the request; 0xFFFFFFFF for none. The daemon reads it only when `Invoke` returned `DISP_E_TYPEMISMATCH` (0x80020005) or `DISP_E_PARAMNOTFOUND` (0x80020004) |
| `has_info` | `u8` | 1 when the fields of the `EXCEPINFO` follow |
| `code` | `u16` | `wCode` |
| `scode` | `u32` | `scode` |
| `source` | `blob` | `bstrSource` |
| `description` | `blob` | `bstrDescription` |
| `help_file` | `blob` | `bstrHelpFile` |
| `help_context` | `u32` | `dwHelpContext` |

| `step` | Call |
| :--- | :--- |
| `COM_STEP_CLASS` (1) | `CLSIDFromProgID`, `CLSIDFromString` |
| `COM_STEP_CREATE` (2) | `CoCreateInstance`, `GetActiveObject` |
| `COM_STEP_QUERY` (3) | `QueryInterface` for `IDispatch` |
| `COM_STEP_NAME` (4) | `GetIDsOfNames` |
| `COM_STEP_INVOKE` (5) | `Invoke` |
| `COM_STEP_TYPEINFO` (6) | the calls of `COM_MEMBERS` |
| `COM_STEP_RELEASE` (7) | `Release` |

* `Invoke` that returns `DISP_E_EXCEPTION` (0x80020009) has
  `has_info` 1. An `EXCEPINFO` with a deferred fill-in function is
  filled by the daemon before it is sent: the daemon calls the
  function. When that function raises an exception, `hresult` stays
  `DISP_E_EXCEPTION`, `fault` has the code of the exception, and
  `has_info` is 0. From a local server the `EXCEPINFO` was already filled,
  with no function to call, on the seven systems of the test bench.
* An exception inside a call reaches the daemon only from code that
  runs in its own process, an in-process server. The daemon catches it
  in the calls of the table of steps, `Release` in `COM_RELEASE` only,
  and answers with `hresult` `RPC_E_SERVERFAULT` (0x80010105), the step
  of the call, and the exception code in `fault`. It catches these
  calls too, with another result: the deferred fill-in function
  (above); the conversion of a value to text, after which the value is
  sent as `UNSUPPORTED`; and the releases that the daemon makes by
  itself, whose exception is not reported (what a result still holds
  once the response is written, an object that gets no handle, the
  objects of a session that has ended). With the test fixture the
  object answered the next call (M8); what state another server is in
  after its fault, the daemon cannot tell.
* A fault inside a local server gives the same `hresult` from OLE with
  `fault` 0, and the server process kept running (M8).

### What a call can wait for

* **A dialog of the server.** The `UI` commands are served while the
  `com` worker waits, and can read and close the dialog (M3). The call
  then returns, and `COM_RESULT` has its result.
* **A server that is occupied by another call.** A call, the release of
  the last reference (`COM_RELEASE`), and on Windows 95 retail and
  Windows 98 SE, where it was measured, `CoCreateInstance` wait until
  the server is free (M7).
* **A server that rejects the call** (`SERVERCALL_RETRYLATER`). The
  daemon has OLE make the call again 0.1 s after each rejection (M4:
  109 to 137 ms lay between two calls). It stops when the next call
  would come after the deadline of the request, and when the request
  has been answered meanwhile: after a `SYS_CANCEL`, which gives
  `E_TIMEOUT` here as for every call in progress, and after the end of
  the session. The call then ends with `RPC_E_CALL_REJECTED`
  (0x80010001). That is the answer to the request when it comes before
  the deadline, and the late result after an `E_TIMEOUT` when it does
  not. A call that ended so did not reach the object: the counter of
  the fixture did not move (M4). For `SERVERCALL_REJECTED` the daemon
  asks for no second call, and the request ends with
  `RPC_E_CALL_REJECTED` at once. No release was rejected in the
  measurements: on Windows 95 retail and Windows 98 SE a `COM_RELEASE`
  sent while the server rejected calls was answered within 12 ms, and
  the server ended with its last object while it still rejected calls
  (`docs/TESTING.md`).
* **A ui stall.** A call to a local server that runs or is made during a
  stall returns when the stall ends (M5). A new COM request is refused
  during a stall like the commands of the `ui` worker.
* **A server process that is ended** (`PROC_KILL`). The waiting call
  returns 0x800706BE, within about 1 s on Windows 95 and 3 to 4 s after
  the end of the process on Windows 98, 98 SE and Me (M11). The next
  call through that handle gives 0x800706BA; the handle still needs its
  `COM_RELEASE`, which does not wait. The server that the next object
  starts can have the process id of the ended one. When the process is
  ended while no call waits, the next call fails at once: with
  0x800706BA on Windows 98, 98 SE and Me and with 0x800706BF on the
  three Windows 95 systems (`docs/TESTING.md`, "`COM_MEMBERS`",
  "Windows 98 (4.10.1998): after a server process was ended by force"
  and "What the tests saw").

  On Windows 98 (4.10.1998, `OLE32.DLL` 4.71.1719) creations failed
  after a server process had been ended this way. In the worker that
  had ended the server, every `COM_CREATE` whose new server process had
  the id of the ended one failed with 0x800706BA at `COM_STEP_CREATE`
  and did not end the new process, which ran on without a client; the
  `COM_CREATE` after it made an object in another new process. When a
  worker of the daemon had such an id itself, its first `COM_CREATE`
  failed with 0x800706BA in one run; in three runs with a control
  build, the first `COM_CREATE` of the worker did not return. After a
  restart of Windows and before any `PROC_KILL`, no creation failed.
  The daemon has no rule for this system; the bridge adds a note to its
  texts there. On the Polish Windows 98 SE (4.10.2222,
  `OLE32.DLL` 4.71.2900), Windows Me and the English Windows 95 OSR2
  every creation whose server process had the id of an ended process
  made an object.
* **An in-process server that does not return.** The `com` worker
  stays occupied until the worker process of the daemon ends. A release
  build has no command for that but `SYS_RESET`, the restart of Windows.
  This case was not measured.

### `COM_CREATE` (0x0301)

Request: `str class`, `u32 context`. Write class `W_GENERAL`.

`class` is a ProgID, or a CLSID in braces, of at most 127 characters.
`context` says where the server may run: `COM_CTX_INPROC`,
`COM_CTX_LOCAL`, or both; 0 stands for both, and with both OLE chooses.
Another bit gives `E_BAD_ARGS`. An in-process server runs in the worker
process of the daemon.

Response: `u32 handle`. The daemon asks the new object for `IDispatch`;
a class without it gives `E_HRESULT` with `COM_STEP_QUERY`.

### `COM_GET_ACTIVE` (0x0302)

Request: `str class`, as in `COM_CREATE`. Write class `W_GENERAL`.
Response: `u32 handle` of the object that a running program registered
for the class (`GetActiveObject`). Without such an object: `E_HRESULT`
with `COM_STEP_CREATE` and `MK_E_UNAVAILABLE` (0x800401E3, M1).

### `COM_RELEASE` (0x0303)

Request: `u32 handle`. Response: empty.

The daemon takes the handle when the command starts and then calls
`Release`. From the start on the handle is no handle of the session,
whatever the answer is: after `E_TIMEOUT` the release is on its way,
and its late result is an empty `OK`, or `E_HRESULT` with
`COM_STEP_RELEASE` when `Release` raised an exception. After `E_BUSY`,
`E_UI_STALLED` or `E_CANCELLED` the command did not start and the
handle is as before.

### `COM_INVOKE` (0x0304)

Request: `u32 handle`, `u16 flags`, `u32 lcid`, `i32 dispid`, `str name`,
`u16 nargs`, then `nargs` values. Write class `W_GENERAL`.

* `flags`: `COM_METHOD`, `COM_GET`, `COM_PUT`, `COM_PUTREF`, or several
  of them; `Invoke` gets them as they are. 0 or another bit gives
  `E_BAD_ARGS`.
* The member: with a `name` that is not empty the daemon asks the object
  for the id (`GetIDsOfNames`) and does not read `dispid`. With an empty
  `name` it calls the member `dispid`. A `name` of an odd length, or
  with the character 0, gives `E_BAD_ARGS`.
* `lcid` is the locale for the name and for the call; 0 stands for
  `LOCALE_USER_DEFAULT`.
* The arguments are in the order of the call; `nargs` is at most
  `COM_MAX_ARGS` (32). With `COM_PUT` or `COM_PUTREF` the last argument
  is the new value of the property, which the daemon passes as the named
  argument `DISPID_PROPERTYPUT`; `nargs` is then at least 1. Other named
  arguments do not exist in this protocol.

Response: `i32 dispid` (the id that was called), then one value: the
result of the member, `EMPTY` when it gives none. With `COM_PUT` or
`COM_PUTREF` and neither `COM_METHOD` nor `COM_GET` the daemon asks the
member for no result, and the value is `EMPTY`.

* A request that is not valid, an argument `DISPATCH` that is no handle
  of the session included, gives `E_BAD_ARGS` before the object is
  called.
* **Functions of `IUnknown` and `IDispatch`.** The daemon calls no
  member whose id is 0x60000000 to 0x60000002 or 0x60010000 to
  0x60010003, and answers `E_BAD_ARGS` with an empty payload. These are
  the ids that a type library gives `QueryInterface`, `AddRef` and
  `Release`, and `GetTypeInfoCount`, `GetTypeInfo`, `GetIDsOfNames` and
  `Invoke`. `Invoke` of `WScript.Shell` of Windows 98 SE takes them: a
  `COM_INVOKE` of `AddRef` returned 2 and one of `Release` returned 1,
  for an object that only the handle referred to (`docs/TESTING.md`).
  `COM_RELEASE` is the command that releases the object of a handle.
  The handle is as before the request. With a `name` the daemon has
  asked the object for the id (`GetIDsOfNames`) before it refuses, so
  such a request can wait as a call does, and its `E_BAD_ARGS` can be a
  late result. The rule goes by the id alone and holds for every
  object: a member of the object's own that has one of the seven ids is
  not called either. The ids from 0x60020000 on, which the members of
  `Shell.Application` of Windows 98 SE have, are called.
* When the daemon has no memory for the arguments or for the name, or
  OLE makes no array for an `ARRAY` argument or gives no access to the
  elements of the array it made, the answer is `E_WIN32` with 8
  (`ERROR_NOT_ENOUGH_MEMORY`), and the member was not called. No other
  answer to this command has that status.
* An object in the result that raises an exception when the daemon asks
  it for `IDispatch` gives `E_HRESULT` with `COM_STEP_QUERY`. The member
  was called.

### `COM_MEMBERS` (0x0305)

Request: `u32 handle`, `u32 max_items` (0 = 1000).

Response: `u8 truncated`, `u16 type_kind` (the `TYPEKIND`, 4 for a
dispatch interface), `str type_name`, `u32 count`, then `count` members:

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `id` | `i32` | the `DISPID` |
| `kinds` | `u16` | how the member is called: `COM_METHOD`, `COM_GET`, `COM_PUT` or `COM_PUTREF` for a function; `COM_GET` and `COM_PUT` for a variable, `COM_GET` alone for a read-only one |
| `vt` | `u16` | `VARTYPE` of the result of the function, or of the variable, as the type information declares it: `VT_VOID` (24) for a function without a result, and `VT_PTR` (26) or `VT_USERDEFINED` (29) where the declaration names another type |
| `nparams` | `u16` | parameters of the function; 0 for a variable |
| `nopt` | `i16` | `cParamsOpt` of the function: optional parameters at the end, -1 when the last parameter takes all further arguments as an array |
| `nnames` | `u16` | names that follow |
| names | `nnames` x `str` | the name of the member, then the names of its parameters as far as the type information has them |

The members are the functions of the type information of the object
(`IDispatch::GetTypeInfo`), then its variables. A property with a get
and a put function has two entries with the same `id`. Functions and
variables with the restricted flag are left out, and so are those with
an id that `COM_INVOKE` does not call. `truncated` is 1 when the
object has more than `max_items` members. The daemon asks for the
type information of the user's default locale, the locale of a
`COM_INVOKE` with `lcid` 0.

* **A dual interface.** `GetTypeInfo` can give the description of the
  interface itself (`TKIND_INTERFACE` with `TYPEFLAG_FDUAL`), in which
  every function returns an `HRESULT` and has its result as one more
  parameter. `WScript.Shell` and `Shell.Application` of Windows 98 SE
  do. The daemon lists the dispatch view of such a type: `type_kind` is
  4, and `vt`, `nparams` and the names are those of the member as
  `COM_INVOKE` calls it. A type of another kind is listed as it is
  described, and `type_kind` tells which kind it is.
* **Functions of `IUnknown` and `IDispatch`.** The dispatch view of a
  dual interface has entries for `QueryInterface`, `AddRef`, `Release`
  and the four functions of `IDispatch` (ids 0x60000000 to 0x60000002
  and 0x60010000 to 0x60010003). The type libraries of
  `Scripting.Dictionary` and `Shell.Application` of Windows 98 SE give
  them the restricted flag; the type library of `WScript.Shell` of
  Windows 98 SE does not. The daemon leaves out every function and
  variable with one of these ids, whatever its flags: `COM_INVOKE` does
  not call them.
* **An entry that is counted and not described.** A function or
  variable for which `GetFuncDesc` or `GetVarDesc` answers
  `TYPE_E_ELEMENTNOTFOUND` (0x8002802B) is left out, and the list goes
  on.

An object without type information gives `E_HRESULT` with
`COM_STEP_TYPEINFO`: `E_NOTIMPL` (0x80004001) when `GetTypeInfoCount`
reports none, or when `GetTypeInfo` succeeds and gives no description;
otherwise the `HRESULT` of `GetTypeInfo`, also when `GetTypeInfoCount`
itself fails. Every other call for the type information that fails,
the one for the dispatch view of a dual interface among them, gives its
`HRESULT` with the same step. When the daemon has no memory for the
names of a member, the answer is `E_WIN32` with 8
(`ERROR_NOT_ENOUGH_MEMORY`).

`GetTypeInfoCount` and `GetTypeInfo` are calls to the object and wait
as a call of a member does (see "What a call can wait for"): for a
server that is occupied by another call, where the request gets
`E_TIMEOUT` at its deadline and the list is the late result, and for a
server that rejects calls, where the request ends with
`RPC_E_CALL_REJECTED` when the server still rejects them at the
deadline. For an object whose server process has ended, the request
fails at once with the `HRESULT` that a call of a member gives
(0x800706BA on the two Windows 98 SE systems and Windows Me,
0x800706BF on the three Windows 95 systems, each for a server that was
ended while no call waited).

### `COM_RESULT` (0x0306)

Request: `u32 req_id` (0 = the late result of whichever request).

Response: `u8 state`, then:

| `state` | Meaning | Rest of the payload |
| :--- | :--- | :--- |
| `COM_RES_NONE` (0) | the session has no late result | none |
| `COM_RES_THIS` (1) | the late result of the request | `u32 req_id`, `u16 cmd`, `u16 status`, then the payload of that response |
| `COM_RES_OTHER` (2) | the session has the late result of another request than `req_id` | `u32 req_id`, `u16 cmd` of that request |

`E_BUSY` at once when a call occupies the `com` worker: the call of a
request that was answered with `E_TIMEOUT` has not returned yet, which
can be the one asked for, or a call of an ended session still runs.
`E_BUSY` also, as for every COM command, at the deadline of a request
that waited until then, and when the daemon has no memory to hand the
request to the worker. `E_UI_STALLED` during a ui stall; the
late result is kept. The command calls no object, needs no write class
and leaves no late result itself.

## HW (without the driver)

### `HW_PORT_READ` (0x0401), `HW_PORT_WRITE` (0x0402)

Read request: `u16 port`, `u8 width` (1, 2 or 4). Response: `u32 value`.
Write request: `u16 port`, `u8 width`, `u32 value`; write class `W_PORT`;
response: empty. Answered by the `net` thread. `E_UNSUPPORTED` outside
Windows 9x.

### `HW_SECTOR_READ` (0x0410), `HW_SECTOR_WRITE` (0x0411)

Read request: `u8 drive` (0 = A:, 2 = C:), `u32 sector`, `u16 count` (at
most 64). Response: `blob data`, 512 bytes per sector.
Write request: `u8 drive`, `u32 sector`, `blob data` (a multiple of 512
bytes, at most 64 sectors); write class `W_SECTOR`, and the session must
hold a lock on the volume (`HW_VOL_LOCK`), else `E_DENIED`.

Under a level 0 lock the daemon writes at once. Under a level 1 lock it
reads the sectors first, so that a sector outside the volume fails while
the volume is still at level 1; then it takes level 2 and level 3 of the
locking hierarchy of Windows, writes, and goes back to level 1 before it
answers. The Win32 SDK says that a direct write to a volume with open
files should be made only at level 3, where other programs cannot read
the volume. While the daemon is above level 1, the writes of other
programs wait or fail according to the permissions of the lock
(`HW_VOL_LOCK`). One request is one such step: when the caller sends a
write in several requests, other programs read the volume between the
requests and, with permission bit 0 set, write to it.

An unlock call of such a request can fail. A level above 1 then stays
held, and the response is `E_WIN32` with the code of that call (with the
code of the write, when the write failed too). When the call that failed
followed the write, the sectors were written. When it is the call at the
start of a request, which gives back a level that an earlier request
left held, nothing was written. The daemon makes the unlock call again
after every request of the `io` worker and at least once a second.

### `HW_VOL_LOCK` (0x0412), `HW_VOL_UNLOCK` (0x0413)

Lock request: `u8 drive`, `u8 level` (0 or 1), `u16 permissions` (used
for level 1; for level 0 the daemon passes 0 to Windows). Write class
`W_SECTOR`. Response: empty.

Level 0 is the exclusive lock and fails while the volume has open files.
Level 1 is the first level of the locking hierarchy and can be taken on a
volume with open files, the volume that Windows runs from among them.
Its permissions, as the Win32 SDK describes them:

| Bit | Set | Clear |
| :--- | :--- | :--- |
| 0 | write operations of other programs are allowed; they wait during a sector write of the session | write operations of other programs are failed for as long as the lock is held |
| 1 | new file mappings of other programs are failed | new file mappings are allowed; they wait during a sector write of the session |

Measured on Windows 98 SE (`docs/TESTING.md`): with bit 0 set, a program
that copied files to the volume went on while the session wrote sectors,
and every file it wrote was complete. With bit 0 clear, a file copy by
`COMMAND.COM` to the volume did not end within 4 s and returned no error.
Bit 1 was not tried.

Level 1 gives `E_UNSUPPORTED` on every system but Windows 98 SE
(4.10.2222), the only system on which it was measured. On Windows 95
retail (4.00.950) the hierarchy can deadlock (KB Q176905); on Windows 95
OSR2, Windows 98 and Windows Me no run was made. A level above 1 gives
`E_BAD_ARGS`: the daemon holds levels 2 and 3 inside `HW_SECTOR_WRITE`
only, as the Win32 SDK asks for level 3 ("Volume-Locking Guidelines").
On Windows 98 SE the request for a level 2 lock that a client sent as a
request of its own got no answer, and the desktop did not react to a key
press afterwards (`docs/TESTING.md`). A lock request for a drive that is
locked already gives `E_BUSY`.

Unlock request: `u8 drive`. `E_BAD_ARGS` when the session holds no lock on
the drive. `E_WIN32` when Windows refuses the unlock call; the session
then still holds the lock. Response: empty.

The daemon releases the locks of a session when the session ends. When
Windows refuses that unlock call, the lock stays recorded and a lock
request for the drive gives `E_BUSY`; the daemon makes the call again
after every request of the `io` worker and at least once a second.

## HW (with the driver)

These commands need the driver `MCP9X.VXD`. `proto/mcp9x.def` has the
capabilities that the hello reports for them when the guest has the
driver. A daemon on a guest without the driver reports none of them and
answers `E_UNSUPPORTED`; `HW_DISK_UNLOCK` answers `E_BAD_ARGS` there, as
for every disk on which the session holds no lock.

A call of the driver that fails gives `E_VXD`; the payload begins with the
`u32` Win32 error code of the call. The flush of `HW_DISK_READ` is the
exception: it gives `E_WIN32`. The commands for physical and system memory
give `E_BUSY` when the daemon has no memory for the data.

| Capability | What needs it |
| :--- | :--- |
| `CAP_HW_PHYSMEM` | reads and writes of physical memory, and reads at linear addresses of the kernel |
| `CAP_HW_IO_SEQ` | port I/O that the driver makes in Ring 0, where no virtual device driver traps it: single reads and writes, and lists of them that run with interrupts off |
| `CAP_HW_DISK` | sectors of a whole hard disk, and the lock of the physical drive |
| `CAP_HARD_RESET` | the reset of the machine by the driver, mode 3 of `SYS_RESET` |

`CAP_VXD_DYNAMIC` and `CAP_VXD_STATIC` say how the driver was loaded.
The commands of "HW (without the driver)" stay as they are when the
guest has the driver: the daemon serves them from Ring 3. The bridge sends
`HW_IO_SEQ` with one step for a port access in Ring 0.

The bridge has the tools that need these capabilities
(`bridge/src/mcp9x_bridge/tools_drv.py`; `docs/AUDIT.md`, "The tools of
the Full profile"). It refuses a call when the hello lacks the
capability, and sends nothing.

### `HW_PHYS_READ` (0x0420), `HW_PHYS_WRITE` (0x0421)

Read request: `u32 address`, `u32 length` (1 to 65536), `u8 flags`.
Response: `blob data` with `length` bytes. The address is a physical
address, and the range must not go past `0xFFFFFFFF`.

Without the flag `PHYS_DEVICE` (1) every page of the range must be RAM or
ROM:

* an address below `0xA0000`, or from `0xF0000` to `0x10FFFF`;
* a page from `0x110000` on that the memory manager of Windows knows as RAM.

For any other page the answer is `E_VXD` with 487 and nothing is read,
because the read of a device register can change the state of the device.
The range from `0xA0000` to `0xEFFFF` contains the memory, the ROMs and the
registers of cards, and the driver cannot tell them apart without a read; the video BIOS at
`0xC0000` therefore needs the flag too. With the flag the daemon reads any
address; a read of an address without memory gives the value that the bus
supplies.

Write request: `u32 address`, `blob data` (1 to 65536 bytes, and the
request must fit into one frame); write class `W_PHYSMEM`; response:
empty. The daemon does not check what the pages are used for. Windows does
not record that a page was changed in this way: when it takes the page away
from a program, it can drop the change as if the page were still equal to
its copy on the disk.

The driver copies 32 bits at a time, and then 16 bits and 8 bits for the
rest. A range of 4, 2 or 1 bytes at an address that is a multiple of its
length is therefore one access to a device. A longer range is copied in
parts of at most 16 KB, and Windows can change the memory between two
parts and during the copy. A write that fails can have written the first
parts.

| Error of `E_VXD` | Meaning |
| :--- | :--- |
| 8 | the driver has no memory, or Windows did not map or lock a page |
| 31 | Windows did not remove a mapping; the driver serves no memory request until it is loaded again |
| 170 | another program uses the driver at this moment |

### `HW_KERN_READ` (0x0422)

Request: `u32 address` (from `0xC0000000`), `u32 length` (1 to 65536).
Response: `blob data`. The address is a linear address in the arena of the
system. The arena is the same in every process, except the page tables of the
current process, which Windows maps from `0xFF800000` on. `E_VXD` with 998 when
a page of the range has no memory, and with 487 when a page is mapped to memory
that `HW_PHYS_READ` reads only with `PHYS_DEVICE`. The error 8 also means that
Windows moved a page to other physical memory during the read, three times in a
row. The other errors are those of `HW_PHYS_READ`.

### `HW_IO_SEQ` (0x0403)

Request: `u8 count` (1 to 64), then `count` steps of 8 bytes: `u8 op`
(`IO_IN` 0, `IO_OUT` 1), `u8 width` (1, 2 or 4), `u16 port`, `u32 value`
(only of an `IO_OUT`). The last byte of a step must not be after port
`0xFFFF`. Write class `W_PORT` when a step is an `IO_OUT`. Response:
`count` times `u32`: the value that an `IO_IN` read, and 0 for an `IO_OUT`.

The driver makes the port accesses in Ring 0, one after the other and with
the interrupts off. No interrupt handler and no other thread runs between
two steps, and no driver of Windows traps the accesses.

Some registers are selected through an index port and accessed through a
data port, and a driver of Windows can rely on the index that it has
written before. For these pairs the driver of MCP9X reads the index port
before the first step and writes that value back after the last one:

| Index port | Data port | Registers |
| :--- | :--- | :--- |
| `0xCF8`, 32 bits | `0xCFC` to `0xCFF` | PCI configuration |
| `0x3C4`, `0x3CE`, `0x3B4`, `0x3D4` | the port after it | VGA |

It does so only when the list writes the index port and uses the data
port. When a list writes an index port and does not use its data port, the
driver does not restore the index. The index of the CMOS memory (port
`0x70`) is not restored, because that port cannot be read on every machine.

`E_VXD` with 170 when another program uses the port sequences of the driver
at this moment, and with 8 when Windows did not lock a page.

The `net` thread answers the four commands from `HW_PHYS_READ` to
`HW_IO_SEQ`.

### `HW_DISK_INFO` (0x0430)

Request: `u8 disk`: 0 to 127, 0 for the first hard disk, which the BIOS calls
80h. Response: `u8 disks` (the number of hard disks), `u8 flags`
(`DISK_EXTENDED` 1: `sectors` comes from the function 48h of Int 13h), `u32
sectors`, `u16 cylinders`, `u16 heads`, `u8 per_track`.

`sectors` comes from function 48h of Int 13h when the disk has it, and
otherwise from the geometry. The geometry always comes from function 08h.
The number is at most 2^28: the IDE driver of Windows 95 and 98 cannot address
more. It can be smaller than the number of the sectors of the disk. `E_VXD` with 20 when there is no
such disk, and with 50 when its sectors do not have 512 bytes or when the
BIOS returned neither a size nor a geometry.

### `HW_DISK_READ` (0x0431)

Request: `u8 disk`, `u32 sector`, `u16 count` (1 to 64), `u8 flags`.
Response: `blob data` with `count * 512` bytes. The sectors are counted
from the start of the disk: sector 0 has the partition table.

With the flag `DISK_FLUSH` (1) the daemon first asks Windows to write the
cached data of every volume that `GetDriveTypeA` calls fixed (the service
`_VolFlush` of the file system manager, which the driver calls). Without it
a sector of a mounted volume can be older than what a program reads from a
file. When the service returns an error for a volume, the daemon goes on
with the next volume, then answers `E_WIN32` with the first error, and reads
nothing; 40 is the error for a volume that a program has locked at level 0.
The bridge gives a request with this flag 60 s.

The driver calls Int 13h in the system virtual machine, for at most
7 sectors at a time, so another program can write to the disk between two
parts. It reads the sectors that the geometry covers with function 02h, and
the sectors after them with function 42h, which takes the number of a
sector. The BIOS of one test machine returned other sectors with function
42h for its second disk. Before the driver uses that function, it therefore
reads sector 1 and the last sector of the geometry with both functions
and compares them.

| Error of `E_VXD` | Meaning |
| :--- | :--- |
| 8 | no memory, or not enough free space in the translation buffer of Windows |
| 20 | there is no such disk |
| 27 | the range goes past the size that `HW_DISK_INFO` reports |
| 30 | the BIOS read fewer sectors than the driver asked for |
| 50 | the BIOS returned neither a size nor a geometry, a sector does not have 512 bytes, or the read needs function 42h and the driver could not confirm with two sectors of the geometry that this function returns the right ones |
| 170 | another program uses the disk commands of the driver at this moment |
| `DISK_BIOS_ERROR` (`0x20001300`) plus a status | Int 13h returned the status in `AH`, such as `0x20001310` for a sector whose data is damaged |

`HW_DISK_INFO` has the same errors, except that it does not return 27 or 30,
and it returns 50 only for the first two reasons.

For a disk whose BIOS does not have the function 48h of Int 13h, the driver
reads sector 0 in each call of the two commands, to check that a sector has
512 bytes. When that read fails, the command returns its status, also when
the request was for other sectors. The same is true for the two sectors that
the driver compares before it uses function 42h.

The `io` worker answers the two commands, because a call for a disk with a
defect can last many seconds. The daemon may send no response during such a
call: on the two bench systems, Windows 95 retail and Windows 98 SE, a
`SYS_PING` sent during a call of Int 13h that failed after about 0.6 s was
answered after 0.8 to 1 s, and on Windows 98 SE the daemon answered nothing during one of 11.6 s.

### `HW_DISK_LOCK` (0x0433), `HW_DISK_UNLOCK` (0x0434)

Request of both: `u8 disk`, 0 to 7. Response: empty. The `io` worker
answers them. The lock needs the write class `W_SECTOR`. The unlock is not
checked for the class: it ends a lock that the session holds.

Only the first eight hard disks, the units 80h to 87h of Int 13h, can be
locked and therefore written: the driver learns the owner of a lock with
the service `Query_PhysLock`, and this service takes no other hard disk.
`HW_DISK_INFO` and `HW_DISK_READ` take the disks 0 to 127.

The lock is the lock of a physical drive of Windows 9x (Int 21h function
440Dh, minor code 4Bh, through VWIN32) at level 0. The daemon takes it
with two calls: the first with the permissions 0, the second with the
permission bit 2, which the Win32 SDK has for a level 0 lock that is taken
a second time in order to format. The session that sent the request holds
the lock until `HW_DISK_UNLOCK`, which gives both calls back, or until the
session ends: the `io` worker then gives them back after its current
request, at the latest a second later, and always before it takes another
lock.

What the lock does was measured (`docs/TESTING.md`, "Phase 4: sectors of
physical disks, the writes"):

* It covers every volume of the disk. Windows refuses it with the error 5
  while a file is open on one of them, and while another process holds it.
  The disk that Windows runs from therefore gets no lock.
* While it is held, a file on these volumes cannot be opened: another
  process gets the error 40, and a file command of the same session gets
  `E_WIN32` 32.
* Without the second call Windows keeps what it has cached of the volumes:
  after the unlock a program read the old content of a sector that
  `HW_DISK_WRITE` had written, 8 s later too. With it, a program that
  reads a file gets what the disk holds as soon as the lock has ended.
* Windows releases the lock of a process that ends.

Both calls return 0 for a disk on which Windows has no drive, such as a
disk without a partition table. Nothing is locked then, and the unlock
calls return 0 as well.

| Status | When |
| :--- | :--- |
| `E_BAD_ARGS` | `disk` above 7, or more bytes in the request; for the unlock: the session holds no lock on the disk |
| `E_BUSY` | lock: the disk is locked already, or a volume is locked with `HW_VOL_LOCK`. The daemon holds locks of one kind at a time; `HW_VOL_LOCK` returns `E_BUSY` while a disk is locked |
| `E_VXD` | lock: the daemon asks the driver for the disk before the first call, and the driver has no hard disk with this number (error 20) or cannot use the disk (the errors of `HW_DISK_INFO`); payload `u32 error`. No lock call is made. Windows 98 answered the lock call for a drive that the machine does not have with 0 |
| `E_WIN32` | Windows refused a call; the payload has its error. After a refused second lock call the daemon gives the first one back. After a refused unlock call the lock stays recorded for the session, and the unlock can be repeated; the unlock is two calls, and when the first of them succeeded, `HW_DISK_WRITE` returns `E_DENIED` |
| `E_CANCELLED` | lock: the session ended before the worker took the request |

### `HW_DISK_WRITE` (0x0432)

Request: `u8 disk`, `u32 sector`, `blob data` with 1 to 64 whole sectors of
512 bytes. Write class `W_SECTOR`. Response: empty. The session must hold
the lock of the disk (`HW_DISK_LOCK`); without it the daemon answers
`E_DENIED` and does not call the driver. A disk above 7 has no lock, and
the disk that Windows runs from gets none. A well-formed request for one of
these disks is therefore answered with `E_DENIED`. A disk above 127 is
refused before this check, with `E_BAD_ARGS`.

The driver has a check of its own, because Windows does not check an Int
13h that a driver issues against any lock: on the bench such a write
succeeded while no lock was held, a program then read the old content of
the sector from the cache of Windows, and Windows later wrote its own copy
of a changed sector over the written one (`docs/TESTING.md`). The driver
writes in two cases only:

* the process that calls owns the lock of the disk (the service
  `Query_PhysLock` of the file system manager, for the units 80h to 87h);
* or Windows has no drive on the disk: for each of the 26 drive letters
  Get Drive Map Info (Int 21h function 440Dh, minor code 6Fh), which the
  driver issues, reports that the letter is no drive or that the drive is
  on another unit of Int 13h. The driver refuses the write when the
  result for one letter is of another kind. A drive whose unit Windows
  does not know (FFh, as for a CD-ROM drive) counts as a drive on another
  unit.

In every other case the driver returns 158, and the payload of `E_VXD`
has that error.

The daemon passes the sectors to the driver in parts of at most 7, as the
reads. The driver checks the range of one part, so the daemon first asks
the driver for the size of the disk and writes no part of a request that
goes past it: the answer is `E_VXD` with the error 27 and `written` 0.
When a part fails, the earlier parts stay written: the payload of
`E_VXD` is `u32 error`, `u32 written`, the number of sectors that the
request has written. A request whose deadline passes stops before its next
part, and the client does not learn how many sectors were written.

| Error of `E_VXD` | Meaning |
| :--- | :--- |
| 8, 20, 50, 170 and `DISK_BIOS_ERROR` plus a status | as for `HW_DISK_READ` |
| 27 | the request goes past the size that `HW_DISK_INFO` reports; no sector of it is written (`written` is 0) |
| 29 | the BIOS wrote fewer sectors than the driver asked for |
| 158 | the check of the driver: the process of the daemon does not own the lock of the disk, and Windows has a drive on the disk, or did not answer for every letter |

## Debug commands (builds with `CAP_DEBUG`)

| Command | Request | Effect |
| :--- | :--- | :--- |
| `DBG_CRASH` (0x00F0) | empty | the `net` thread writes through a null pointer; no response |
| `DBG_HANG_NET` (0x00F1) | empty | the `net` thread stops in an endless loop; no response |
| `DBG_EXIT` (0x00F2) | `u32 code` | empty response, then the worker process exits with `code` |
| `DBG_UI_ECHO` (0x00F3) | `u32 delay_ms`, then any bytes | the `ui` worker calls `FindWindowA`, sleeps `delay_ms` and returns the bytes |
| `DBG_IO_ECHO` (0x00F4) | `u32 delay_ms`, then any bytes | the `io` worker sleeps `delay_ms` and returns the bytes |
| `DBG_PULSE_HOLD` (0x00F5) | `u32 ms` | empty response; the `pulse` thread sleeps `ms` before its next call, so the daemon sees a ui stall of about that length |
| `DBG_BIG` (0x00F6) | `u32 n` | the `net` thread answers with `n` bytes, byte `i` being `i mod 251`; `n` may be `max_response + 1`, which gives `E_TOO_LARGE` |
| `DBG_NET_DOWN` (0x00F7) | empty | empty response; on its next pass the `net` thread treats its sockets as failed: it resets every connection, closes the listener and opens it again |
| `DBG_NET_HOLD` (0x00F8) | `u32 ms`, at most 1000 | the `net` thread sleeps `ms` and then answers with `u32 pass`, the number of the pass of its loop in which it read the command |
| `DBG_JOB_NOMEM` (0x00F9) | empty | empty response; the daemon then treats the next request for a worker as one that it has no memory to hand over |
| `DBG_RESET_HOLD` (0x00FA) | `u32 ms` | empty response; at the next `SYS_RESET` with mode 3 the thread that calls the driver sleeps `ms` between its two calls, after it has closed the log |

In a release build these commands answer `E_UNSUPPORTED`.

`DBG_NET_HOLD` is for the tests of the deadlines. In one pass of its
loop the `net` thread sends the responses of the workers that have
returned, then reads at most 32 frames of each connection and answers
them, and then checks the deadlines against the time at which the pass
began. A hold therefore lets a worker return after the first of these
steps and before the last, and two holds with numbers that follow each
other ran in two passes with no other pass between them.

## Events

### `EVT_UI_STALL` (0x0501)

Sent when a ui stall begins and when it ends, to a session that
subscribed with `EVMASK_UI_STALL`. Payload: `u32 stalled` (1 or 0),
`u32 stall_ms` (age of the `pulse` stamp when the event was made).
