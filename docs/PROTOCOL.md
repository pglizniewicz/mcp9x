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
  client (not 0) and `timeout_ms` (0 = `DEFAULT_TIMEOUT_MS`).
* A response has `kind = RESPONSE`, the `cmd_id` and `req_id` of its
  request and `timeout_ms = 0`.
* A response with a status other than `OK` has an empty payload, except
  `E_WIN32` (payload begins with the `u32` `GetLastError` value) and
  `E_HRESULT` (payload begins with the `u32` `HRESULT`).
* An event has `kind = EVENT` and `req_id = 0`.
* The daemon sets `FLAG_UI_STALLED` on every response and event it sends
  during a ui stall (see below).

### The ui stall

A thread of the daemon that runs no requests (`pulse`) calls `FindWindowA`
every 250 ms and stamps a tick when the call has returned. `FindWindowA`
waits while a 16-bit task holds `Win16Mutex` (`docs/STALL.md`). A stamp
older than one second is a ui stall. During a stall:

* every response and event has `FLAG_UI_STALLED`;
* a command that runs on the `ui` worker or on an `exec` thread, and
  `FS_DRIVES`, is answered with `E_UI_STALLED` at once and is not run;
* a request of these commands that a thread already holds is answered
  with `E_UI_STALLED` when its deadline passes. A `ui` request that had
  not started is then never run. A process launch that had started
  completes when the stall ends;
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
| `jobs_abandoned` | `u32` | requests answered with a timeout whose worker has not returned yet |
| `restarts` | `u32` | worker restarts by the supervisor since the supervisor started |
| `flags` | `u32` | `HEALTH_*` |
| `sessions` | `u32` | sessions that passed `SYS_AUTH` since the worker started |
| `tick` | `u32` | `GetTickCount()` |
| `last_exit` | `u32` | exit code of the previous worker process, 0 when there was none |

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
that id). The cancelled request is answered with `E_CANCELLED`.

### `SYS_SUBSCRIBE` (0x0007)

Request: `u32 mask` (`EVMASK_*`). Response: `u32 mask`, the events the
daemon will send on this session. The mask replaces the previous one.

### `SYS_RESET` (0x0008)

Request: `u32 mode` (0 = restart Windows, 1 = shut down, 2 = log off),
`u8 force` (1 = `EWX_FORCE`: programs are not asked). Needs the write
class `W_GENERAL`. Response: empty. The daemon answers first and calls
`ExitWindowsEx` 500 ms later on a thread of its own; `E_BUSY` while an
earlier call has not returned, `E_WIN32` when the daemon could not signal
that thread. A failure of `ExitWindowsEx` is written to the log only. The caller sees the result from outside: the connection ends,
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

## Common rules of the tool commands

* `hwnd`, `hmenu`, process ids and registry roots are `u32` values of the
  guest, passed back as they were received.
* `blob` is a `u32` byte length followed by that many bytes. It is used
  where the data can exceed the 65535 bytes of a `str`.
* Text is ANSI in the code page of the guest unless a field says OEM.
* A command that changes the registry, a file or a process needs the write
  class `W_GENERAL` on the daemon, and answers `E_DENIED` without it.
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

In a release build these commands answer `E_UNSUPPORTED`.

## Events

### `EVT_UI_STALL` (0x0501)

Sent when a ui stall begins and when it ends, to a session that
subscribed with `EVMASK_UI_STALL`. Payload: `u32 stalled` (1 or 0),
`u32 stall_ms` (age of the `pulse` stamp when the event was made).
