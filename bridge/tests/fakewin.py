"""In-memory model of a Windows 9x guest for the tool commands.

The fake daemon (fakeguest.py) hands the FS, REG, PROC and UI requests to
`FakeWindows.handle`. The model has a file tree, a registry, a process
list and a window tree with a Notepad and a Registry Editor that
`PROC_EXEC` starts.

The decoders of this file are written from docs/PROTOCOL.md and from
commctrl.h (the comctl32 4.00 layouts). They share no code with the
bridge, so a wrong offset in a builder of the bridge fails a test. A
control that gets an address outside the buffer of its message, or an
item handle that it does not know, adds a line to `faults`: on a real
guest that message reads or writes foreign memory.
"""

from __future__ import annotations

import fnmatch
import re
import struct
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from mcp9x_bridge import proto

WM_SETTEXT = 0x000C
WM_GETTEXT = 0x000D
WM_GETTEXTLENGTH = 0x000E
WM_CLOSE = 0x0010
WM_COMMAND = 0x0111
EM_GETLINE = 0x00C4
BM_CLICK = 0x00F5
WM_USER = 0x0400

LVM_GETITEMCOUNT = 0x1004
LVM_GETNEXTITEM = 0x100C
LVM_ENSUREVISIBLE = 0x1013
LVM_GETCOLUMNA = 0x1019
LVM_SETITEMSTATE = 0x102B
LVM_GETITEMSTATE = 0x102C
LVM_GETITEMTEXTA = 0x102D
LVM_GETSELECTEDCOUNT = 0x1032
HDM_GETITEMCOUNT = 0x1200
HDM_GETITEMA = 0x1203
TVM_EXPAND = 0x1102
TVM_GETCOUNT = 0x1105
TVM_GETNEXTITEM = 0x110A
TVM_SELECTITEM = 0x110B
TVM_GETITEMA = 0x110C
TVM_ENSUREVISIBLE = 0x1114

WS_CHILD = 0x40000000
WS_MINIMIZE = 0x20000000
WS_VISIBLE = 0x10000000
WS_DISABLED = 0x08000000
WS_MAXIMIZE = 0x01000000

REG_SZ = 1
REG_BINARY = 3
REG_DWORD = 4
HKCR = 0x80000000
HKCU = 0x80000001
HKLM = 0x80000002
ROOT_NAMES = {
    HKCR: "HKEY_CLASSES_ROOT",
    HKCU: "HKEY_CURRENT_USER",
    HKLM: "HKEY_LOCAL_MACHINE",
    0x80000003: "HKEY_USERS",
    0x80000005: "HKEY_CURRENT_CONFIG",
    0x80000006: "HKEY_DYN_DATA",
}

# Addresses of the two message buffers: the arena is above 0x80000000 as
# on Windows 9x, the buffer of the daemon is private memory.
ARENA_BASE = 0x81F30000
LOCAL_BASE = 0x00530000
# 1998-05-11 20:01:00 UTC as a FILETIME.
FIRST_FILETIME = 0x01BD7D1784AEA600
DAEMON_EXE = "C:\\MCP9X\\MCP9X.EXE"

ERROR_FILE_NOT_FOUND = 2
ERROR_PATH_NOT_FOUND = 3
ERROR_ACCESS_DENIED = 5
ERROR_FILE_EXISTS = 80
ERROR_INVALID_PARAMETER = 87
ERROR_INVALID_NAME = 123
ERROR_DIR_NOT_EMPTY = 145
ERROR_ALREADY_EXISTS = 183
ERROR_DIRECTORY = 267
ERROR_PARTIAL_COPY = 299


class Refused(Exception):
    """A request that the daemon answers with a status other than OK."""

    def __init__(self, status: int, payload: bytes = b"") -> None:
        super().__init__(proto.STATUS_NAMES.get(status, str(status)))
        self.status = status
        self.payload = payload


def bad_args() -> Refused:
    return Refused(proto.E_BAD_ARGS)


def win32(code: int) -> Refused:
    return Refused(proto.E_WIN32, struct.pack("<I", code))


# Pixels of the pictures of UI_CAPTURE: blue, green, red.
CAPTURE_DESKTOP = b"\x80\x80\x00"
CAPTURE_FACE = b"\xc0\xc0\xc0"
CAPTURE_TITLE = b"\x80\x00\x00"
CAPTURE_TITLE_ROWS = 23
# Most pixels of a picture in one direction.
CAPTURE_SIDE_MAX = 4096


class Owner(Protocol):
    """What the model reads from the fake daemon."""

    caps: int
    write_classes: int
    ansi_cp: int
    oem_cp: int


class Reader:
    """Reads the fields of a request; a short request is E_BAD_ARGS."""

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.pos = 0

    def unpack(self, layout: str) -> tuple[int, ...]:
        size = struct.calcsize(layout)
        if self.pos + size > len(self.data):
            raise bad_args()
        values = struct.unpack_from(layout, self.data, self.pos)
        self.pos += size
        return values

    def u8(self) -> int:
        return self.unpack("<B")[0]

    def u32(self) -> int:
        return self.unpack("<I")[0]

    def take(self, size: int) -> bytes:
        if self.pos + size > len(self.data):
            raise bad_args()
        self.pos += size
        return self.data[self.pos - size : self.pos]

    def str(self) -> bytes:
        return self.take(self.unpack("<H")[0])

    def blob(self) -> bytes:
        return self.take(self.u32())

    def end(self) -> None:
        if self.pos != len(self.data):
            raise bad_args()


def _str(data: bytes) -> bytes:
    return struct.pack("<H", len(data)) + data


def _blob(data: bytes) -> bytes:
    return struct.pack("<I", len(data)) + data


# -- files -------------------------------------------------------------


@dataclass
class File:
    name: str
    directory: bool = False
    data: bytearray = field(default_factory=bytearray)
    attributes: int = 0x20
    mtime: int = 0


class FakeFiles:
    """The volume C: as a dict of upper-case path to entry."""

    def __init__(self) -> None:
        self.nodes: dict[str, File] = {}
        self._clock = FIRST_FILETIME
        self.nodes["C:"] = File("C:", directory=True, attributes=0x10)
        for path in (
            "C:\\WINDOWS",
            "C:\\WINDOWS\\TEMP",
            "C:\\WINDOWS\\SYSTEM",
            "C:\\Program Files",
            "C:\\MCP9X",
        ):
            self.mkdir(path)
        self.put("C:\\AUTOEXEC.BAT", b"@ECHO OFF\r\n")
        self.put("C:\\MSDOS.SYS", b"[Paths]\r\nWinDir=C:\\WINDOWS\r\n", 0x07)
        self.put("C:\\WINDOWS\\NOTEPAD.EXE", b"MZ" + bytes(1022))
        self.put("C:\\WINDOWS\\REGEDIT.EXE", b"MZ" + bytes(1022))
        self.put("C:\\WINDOWS\\WIN.INI", b"[windows]\r\nload=\r\n")
        self.put(DAEMON_EXE, b"MZ" + bytes(4094))

    def _now(self) -> int:
        self._clock += 20_000_000
        return self._clock

    @staticmethod
    def key(path: str) -> str:
        """The dict key of a path; raises for a path that Win32 refuses."""
        if len(path) >= 260 or "\x00" in path:
            raise bad_args()
        if not re.fullmatch(r"[A-Za-z]:(\\[^\\/:*?\"<>|]+)*\\?", path):
            raise win32(ERROR_INVALID_NAME)
        key = path.rstrip("\\").upper()
        if not key.startswith("C:"):
            raise win32(ERROR_PATH_NOT_FOUND)
        return key

    def _parent(self, key: str) -> File:
        parent = self.nodes.get(key.rpartition("\\")[0])
        if parent is None or not parent.directory:
            raise win32(ERROR_PATH_NOT_FOUND)
        return parent

    def put(self, path: str, data: bytes, attributes: int = 0x20) -> None:
        """Adds a file, for the set-up of a test."""
        key = self.key(path)
        self._parent(key)
        name = path.rstrip("\\").rpartition("\\")[2]
        self.nodes[key] = File(
            name, data=bytearray(data), attributes=attributes, mtime=self._now()
        )

    def get(self, path: str) -> File:
        node = self.nodes.get(self.key(path))
        if node is None:
            self._parent(self.key(path))
            raise win32(ERROR_FILE_NOT_FOUND)
        return node

    def children(self, key: str) -> list[File]:
        prefix = key + "\\"
        return [
            node
            for name, node in self.nodes.items()
            if name.startswith(prefix) and "\\" not in name[len(prefix) :]
        ]

    def mkdir(self, path: str) -> None:
        key = self.key(path)
        if key in self.nodes:
            raise win32(ERROR_ALREADY_EXISTS)
        self._parent(key)
        name = path.rstrip("\\").rpartition("\\")[2]
        self.nodes[key] = File(name, directory=True, attributes=0x10, mtime=self._now())

    def write(self, path: str, offset: int, flags: int, data: bytes) -> int:
        key = self.key(path)
        self._parent(key)
        node = self.nodes.get(key)
        if node is not None and (node.directory or node.attributes & 0x01):
            raise win32(ERROR_ACCESS_DENIED)
        if node is not None and flags & proto.FS_WRITE_NEW:
            raise win32(ERROR_FILE_EXISTS)
        if node is None:
            if not flags & (proto.FS_WRITE_CREATE | proto.FS_WRITE_NEW):
                raise win32(ERROR_FILE_NOT_FOUND)
            self.put(path, b"")
            node = self.nodes[key]
        elif flags & proto.FS_WRITE_CREATE:
            del node.data[:]
        if offset > len(node.data):
            node.data += bytes(offset - len(node.data))
        node.data[offset : offset + len(data)] = data
        node.mtime = self._now()
        return len(data)

    def delete(self, path: str) -> None:
        node = self.get(path)
        if node.directory or node.attributes & 0x01:
            raise win32(ERROR_ACCESS_DENIED)
        del self.nodes[self.key(path)]

    def rmdir(self, path: str) -> None:
        key = self.key(path)
        node = self.get(path)
        if not node.directory:
            raise win32(ERROR_DIRECTORY)
        if key == "C:":
            raise win32(ERROR_ACCESS_DENIED)
        if self.children(key):
            raise win32(ERROR_DIR_NOT_EMPTY)
        del self.nodes[key]

    def move(self, source: str, target: str) -> None:
        old, new = self.key(source), self.key(target)
        self.get(source)
        if new in self.nodes:
            raise win32(ERROR_ALREADY_EXISTS)
        self._parent(new)
        moved = {}
        for key in list(self.nodes):
            if key == old or key.startswith(old + "\\"):
                moved[new + key[len(old) :]] = self.nodes.pop(key)
        moved[new].name = target.rstrip("\\").rpartition("\\")[2]
        self.nodes.update(moved)

    @staticmethod
    def short_name(name: str) -> str:
        """The 8.3 name of an entry, empty when the long name is one."""
        stem, dot, ext = name.rpartition(".")
        if not dot:
            stem, ext = name, ""
        plain = re.fullmatch(r"[A-Z0-9_~$-]{1,8}", stem) and re.fullmatch(
            r"[A-Z0-9_~$-]{0,3}", ext
        )
        if plain:
            return ""
        short = re.sub(r"[^A-Z0-9_]", "", stem.upper())[:6] + "~1"
        return short + ("." + ext.upper()[:3] if ext else "")


# -- registry ----------------------------------------------------------


class Key:
    def __init__(self, name: str) -> None:
        self.name = name
        self.keys: dict[str, Key] = {}
        # Upper-case name to (name, type, data).
        self.values: dict[str, tuple[str, int, bytes]] = {}

    def set(self, name: str, value_type: int, data: bytes) -> None:
        self.values[name.upper()] = (name, value_type, data)

    def dump(self) -> dict[str, object]:
        return {
            "values": sorted(self.values.values()),
            "keys": {key.name: key.dump() for key in self.keys.values()},
        }


class FakeRegistry:
    def __init__(self, codec: str) -> None:
        self.roots = {value: Key(name) for value, name in ROOT_NAMES.items()}
        version = self.create(HKLM, "Software\\Microsoft\\Windows\\CurrentVersion")[0]
        version.set("ProductName", REG_SZ, b"Microsoft Windows 98\x00")
        version.set("SystemRoot", REG_SZ, b"C:\\WINDOWS\x00")
        version.set("InstallType", REG_DWORD, struct.pack("<I", 3))
        version.set("DigitalProductId", REG_BINARY, bytes(range(200)))
        version.set("ProgramFilesDir", REG_SZ, b"C:\\Program Files\x00")
        for name in ("App Paths", "Explorer", "Run", "Setup", "Uninstall"):
            self.create(HKLM, f"Software\\Microsoft\\Windows\\CurrentVersion\\{name}")
        desktop = self.create(HKCU, "Control Panel\\Desktop")[0]
        desktop.set(
            "Wallpaper",
            REG_SZ,
            "C:\\WINDOWS\\\u017b\u00f3\u0142w.bmp\x00".encode(codec, "replace"),
        )
        self.create(HKCU, "Software\\Microsoft")
        self.create(HKCR, ".txt")[0].set("", REG_SZ, b"txtfile\x00")

    def root(self, value: int) -> Key:
        if value not in self.roots:
            raise bad_args()
        return self.roots[value]

    @staticmethod
    def parts(path: str) -> list[str]:
        if len(path) >= 512 or "\x00" in path:
            raise bad_args()
        return [part for part in path.split("\\") if part]

    def find(self, root: int, path: str) -> Key:
        key = self.root(root)
        for part in self.parts(path):
            if part.upper() not in key.keys:
                raise win32(ERROR_FILE_NOT_FOUND)
            key = key.keys[part.upper()]
        return key

    def create(self, root: int, path: str) -> tuple[Key, bool]:
        key = self.root(root)
        created = False
        for part in self.parts(path):
            if part.upper() not in key.keys:
                key.keys[part.upper()] = Key(part)
                created = True
            key = key.keys[part.upper()]
        return key, created

    def delete(self, root: int, path: str, recursive: bool) -> None:
        parts = self.parts(path)
        if not parts:
            raise bad_args()
        key = self.find(root, path)
        if key.keys and not recursive:
            raise bad_args()
        parent = self.find(root, "\\".join(parts[:-1]))
        del parent.keys[parts[-1].upper()]

    def dump(self) -> dict[str, object]:
        return {key.name: key.dump() for key in self.roots.values()}


# -- processes ---------------------------------------------------------


@dataclass
class Process:
    pid: int
    parent: int
    exe: str
    threads: int = 1
    priority: int = 8
    # The image of the program at 0x00400000.
    image: bytearray = field(default_factory=lambda: bytearray(b"MZ" + bytes(4094)))


IMAGE_BASE = 0x00400000


# -- message buffers ---------------------------------------------------


class Memory:
    """The memory that the target of one message can reach."""

    def __init__(self, base: int, buffer: bytearray | None, faults: list[str]) -> None:
        self.base = base
        self.buffer = buffer
        self.faults = faults

    def _at(self, address: int, size: int, what: str) -> int | None:
        if self.buffer is not None:
            offset = address - self.base
            if 0 <= offset and offset + size <= len(self.buffer):
                return offset
        self.faults.append(f"{what} of {size} bytes at 0x{address:08X}")
        return None

    def read(self, address: int, size: int) -> bytes:
        offset = self._at(address, size, "read")
        if offset is None or self.buffer is None:
            return bytes(size)
        return bytes(self.buffer[offset : offset + size])

    def write(self, address: int, data: bytes) -> None:
        offset = self._at(address, len(data), "write")
        if offset is not None and self.buffer is not None:
            self.buffer[offset : offset + len(data)] = data

    def u32(self, address: int) -> int:
        return struct.unpack("<I", self.read(address, 4))[0]

    def i32(self, address: int) -> int:
        return struct.unpack("<i", self.read(address, 4))[0]

    def put_u32(self, address: int, value: int) -> None:
        self.write(address, struct.pack("<I", value & 0xFFFFFFFF))

    def cstring(self, address: int) -> bytes:
        if self.buffer is None or self._at(address, 1, "read") is None:
            return b""
        start = address - self.base
        end = self.buffer.find(b"\x00", start)
        return bytes(self.buffer[start : len(self.buffer) if end < 0 else end])

    def put_text(self, address: int, text: bytes, room: int) -> int:
        """Stores a string with its zero byte in `room` bytes."""
        if room <= 0:
            return 0
        text = text[: room - 1]
        self.write(address, text + b"\x00")
        return len(text)


# -- windows -----------------------------------------------------------


@dataclass
class MenuItem:
    text: str = ""
    item_id: int = 0
    state: int = 0
    submenu: list[MenuItem] | None = None


def separator() -> MenuItem:
    return MenuItem(state=proto.UI_MENU_SEPARATOR)


class Window:
    def __init__(
        self,
        desk: Desktop,
        cls: str,
        text: str = "",
        *,
        parent: Window | None = None,
        ctrl_id: int = 0,
        pid: int = 0,
        rect: tuple[int, int, int, int] = (0, 0, 0, 0),
        visible: bool = True,
    ) -> None:
        self.desk = desk
        self.cls = cls
        self.text = text
        self.parent = parent
        self.ctrl_id = ctrl_id
        self.pid = parent.pid if parent is not None else pid
        self.rect = rect
        self.visible = visible
        self.enabled = True
        self.hung = False
        self.minimized = False
        self.maximized = False
        self.children: list[Window] = []
        # None: the window has no menu bar.
        self.menu: Callable[[bool], list[MenuItem]] | None = None
        self.on_command: Callable[[int], None] = lambda _item_id: None
        self.on_close: Callable[[], None] = lambda: None
        self.hwnd = desk.add(self)

    @property
    def top(self) -> Window:
        return self if self.parent is None else self.parent.top

    def shown(self) -> bool:
        return self.visible and (self.parent is None or self.parent.shown())

    def style(self) -> int:
        return (
            (WS_CHILD if self.parent is not None else 0x00CF0000)
            | (WS_VISIBLE if self.visible else 0)
            | (0 if self.enabled else WS_DISABLED)
            | (WS_MINIMIZE if self.minimized else 0)
            | (WS_MAXIMIZE if self.maximized else 0)
        )

    def message(self, msg: int, wparam: int, lparam: int, mem: Memory) -> int:
        return 0


class Edit(Window):
    pass


class Button(Window):
    """A control of the class Button.

    `kind` is its BS_* type, the low four bits of the window style:
    0 push button, 1 default push button, 2 check box, 3 automatic check
    box, 4 radio button, 5 check box of three states, 6 automatic one,
    7 group box, 9 automatic radio button, 11 owner-drawn button.
    """

    # Set by the program that owns the button.
    on_click: Callable[[], None] | None = None

    kind = 0
    # BST_UNCHECKED 0, BST_CHECKED 1, BST_INDETERMINATE 2.
    check = 0
    # True while the button is drawn pressed (BST_PUSHED).
    pushed = False
    # How many BM_CLICK messages the button got.
    clicks = 0

    def style(self) -> int:
        return super().style() | self.kind

    def _checkable(self) -> bool:
        return self.kind in (2, 3, 4, 5, 6, 9)

    def message(self, msg: int, wparam: int, lparam: int, mem: Memory) -> int:
        if msg == 0x00F0:  # BM_GETCHECK
            return self.check if self._checkable() else 0
        if msg == 0x00F2:  # BM_GETSTATE: the check, BST_PUSHED 4, BST_FOCUS 8
            return (
                (self.check if self._checkable() else 0)
                | (0x0004 if self.pushed else 0)
                | (0x0008 if self.desk.focus == self.hwnd else 0)
            )
        if msg == 0x00F1 and self._checkable():  # BM_SETCHECK
            self.check = wparam if wparam <= (2 if self.kind in (5, 6) else 1) else 0
        if msg == BM_CLICK:
            self.clicks += 1
            # Only the automatic kinds change their check on a click.
            if self.kind == 3:
                self.check = 0 if self.check else 1
            elif self.kind == 6:
                self.check = (self.check + 1) % 3
            elif self.kind == 9:
                assert self.parent is not None
                for other in self.parent.children:
                    if isinstance(other, Button) and other.kind == 9:
                        other.check = 0
                self.check = 1
            if self.on_click is not None:
                self.on_click()
        return 0


class ListBox(Window):
    """A list box with single selection."""

    # LB_GETCOUNT, LB_GETCURSEL, LB_GETTEXTLEN, LB_GETTEXT, LB_SETCURSEL.
    MESSAGES = (0x018B, 0x0188, 0x018A, 0x0189, 0x0186)
    items: tuple[str, ...] = ()
    selected = -1

    def message(self, msg: int, wparam: int, lparam: int, mem: Memory) -> int:
        count, current, length, text, select = self.MESSAGES
        if msg == count:
            return len(self.items)
        if msg == current:
            return self.selected & 0xFFFFFFFF
        if msg in (length, text):
            if wparam >= len(self.items):
                return 0xFFFFFFFF
            raw = self.items[wparam].encode(self.desk.codec, "replace")
            if msg == text:
                # The control copies the whole text and its zero byte: the
                # caller has to give a buffer that is large enough.
                mem.write(lparam, raw + b"\x00")
            return len(raw)
        if msg == select:
            if wparam >= len(self.items):
                self.selected = -1
                return 0xFFFFFFFF
            self.selected = wparam
            return wparam
        return 0


class ComboBox(ListBox):
    """A combo box: the same model with the CB_* message numbers."""

    # CB_GETCOUNT, CB_GETCURSEL, CB_GETLBTEXTLEN, CB_GETLBTEXT, CB_SETCURSEL.
    MESSAGES = (0x0146, 0x0147, 0x0149, 0x0148, 0x014E)


class Header(Window):
    def message(self, msg: int, wparam: int, lparam: int, mem: Memory) -> int:
        if not isinstance(self.parent, ListView):
            return 0
        columns = self.parent.columns
        if msg == HDM_GETITEMCOUNT:
            return len(columns)
        if msg == HDM_GETITEMA:
            # HDITEMA: mask 0, cxy 4, pszText 8, cchTextMax 16, lParam 24.
            if wparam >= len(columns):
                return 0
            text, width, _fmt = columns[wparam]
            mask = mem.u32(lparam)
            if mask & 0x01:
                mem.put_u32(lparam + 4, width)
            if mask & 0x02:
                raw = text.encode(self.desk.codec, "replace")
                mem.put_text(mem.u32(lparam + 8), raw, mem.i32(lparam + 16))
            # Stored also when the mask does not name it.
            mem.put_u32(lparam + 24, 0)
            return 1
        return 0


class Toolbar(Window):
    """A toolbar: buttons of (command id, text, fsState, fsStyle)."""

    buttons: tuple[tuple[int, str, int, int], ...] = ()

    def message(self, msg: int, wparam: int, lparam: int, mem: Memory) -> int:
        if msg == 0x0418:  # TB_BUTTONCOUNT
            return len(self.buttons)
        if msg == 0x0417:  # TB_GETBUTTON: fills a TBBUTTON of 20 bytes
            if wparam >= len(self.buttons):
                return 0
            command, _text, state, style = self.buttons[wparam]
            # iBitmap 0, idCommand 4, fsState 8, fsStyle 9, dwData 12,
            # iString 16.
            mem.write(
                lparam,
                struct.pack("<iiBBHIi", wparam, command, state, style, 0, 0, wparam),
            )
            return 1
        if msg == 0x042D:  # TB_GETBUTTONTEXTA: wParam is the command id
            for command, text, _state, style in self.buttons:
                if command == wparam and not style & 0x01:
                    if not text:
                        return 0xFFFFFFFF
                    raw = text.encode(self.desk.codec, "replace")
                    # The whole text is copied, whatever the buffer holds.
                    mem.write(lparam, raw + b"\x00")
                    return len(raw)
            return 0xFFFFFFFF
        return 0


class TabControl(Window):
    """A tab control; its parent can be a property sheet."""

    tabs: tuple[str, ...] = ()
    selected = 0
    # The wParam of every TCM_SETCURSEL that the control got.
    set_calls: tuple[int, ...] = ()

    def message(self, msg: int, wparam: int, lparam: int, mem: Memory) -> int:
        if msg == 0x1304:  # TCM_GETITEMCOUNT
            return len(self.tabs)
        if msg == 0x130B:  # TCM_GETCURSEL
            return self.selected
        if msg == 0x130C:  # TCM_SETCURSEL: returns the tab that was shown
            self.set_calls += (wparam,)
            if wparam >= len(self.tabs):
                return 0xFFFFFFFF
            before, self.selected = self.selected, wparam
            return before
        if msg == 0x1305:  # TCM_GETITEMA
            # TCITEMA: mask 0, pszText 12, cchTextMax 16, lParam 24.
            if wparam >= len(self.tabs):
                return 0
            if mem.u32(lparam) & 0x01:
                raw = self.tabs[wparam].encode(self.desk.codec, "replace")
                mem.put_text(mem.u32(lparam + 12), raw, mem.i32(lparam + 16))
            # Stored also when the mask does not name it.
            mem.put_u32(lparam + 24, 0)
            return 1
        return 0


class TabParent(Window):
    """The dialog around a tab control.

    As a property sheet it shows a page on PSM_SETCURSEL. It records the
    WM_NOTIFY messages that it gets, each with the tab that the control
    showed at that moment, and every other message.
    """

    property_sheet = False
    # True: the page that is shown does not let the user leave it. A
    # property sheet then returns 0 for PSM_SETCURSEL; another dialog
    # answers TRUE to TCN_SELCHANGING.
    keeps_page = False
    pages_shown: tuple[int, ...] = ()
    # (hwndFrom, idFrom, code, tab shown) of every WM_NOTIFY.
    notices: tuple[tuple[int, int, int, int], ...] = ()
    # (msg, wParam) of every message that the dialog does not know.
    unknown: tuple[tuple[int, int], ...] = ()

    def message(self, msg: int, wparam: int, lparam: int, mem: Memory) -> int:
        tabs = [child for child in self.children if isinstance(child, TabControl)]
        if msg == 0x0465 and self.property_sheet:  # PSM_SETCURSEL
            for child in tabs:
                if wparam < len(child.tabs) and not self.keeps_page:
                    child.selected = wparam
                    self.pages_shown += (wparam,)
                    return 1
            return 0
        if msg == 0x004E:  # WM_NOTIFY: lParam is an NMHDR
            code = mem.u32(lparam + 8)
            shown = tabs[0].selected if tabs else -1
            self.notices += ((mem.u32(lparam), mem.u32(lparam + 4), code, shown),)
            # TCN_SELCHANGING (-552): TRUE keeps the tab that is shown.
            return 1 if code == 0xFFFFFDD8 and self.keeps_page else 0
        self.unknown += ((msg, wparam),)
        return 0


class ListView(Window):
    """SysListView32 in report view, with its SysHeader32 child."""

    def __init__(self, desk: Desktop, parent: Window, ctrl_id: int) -> None:
        super().__init__(desk, "SysListView32", parent=parent, ctrl_id=ctrl_id)
        # (text, width, format) of each column.
        self.columns: list[tuple[str, int, int]] = []
        self.rows: list[list[str]] = []
        # LVIS_FOCUSED 1 and LVIS_SELECTED 2, per row.
        self.states: list[int] = []
        self.ensured: int | None = None
        # True: the control answers a text request with a pointer to its
        # own string and leaves the buffer of the caller alone.
        self.own_text_pointer = False
        Header(desk, "SysHeader32", parent=self)

    def fill(self, rows: list[list[str]]) -> None:
        self.rows = rows
        self.states = [0] * len(rows)

    def selected(self) -> list[int]:
        return [index for index, state in enumerate(self.states) if state & 2]

    def message(self, msg: int, wparam: int, lparam: int, mem: Memory) -> int:
        codec = self.desk.codec
        if msg == LVM_GETITEMCOUNT:
            return len(self.rows)
        if msg == LVM_GETSELECTEDCOUNT:
            return len(self.selected())
        if msg == LVM_GETITEMSTATE:
            return self.states[wparam] & lparam if wparam < len(self.rows) else 0
        if msg == LVM_ENSUREVISIBLE:
            self.ensured = wparam
            return 1 if wparam < len(self.rows) else 0
        if msg == LVM_GETNEXTITEM:
            start = 0 if wparam == 0xFFFFFFFF else wparam + 1
            for index in range(start, len(self.rows)):
                if self.states[index] & lparam & 3 == lparam & 3:
                    return index
            return 0xFFFFFFFF
        if msg == LVM_GETITEMTEXTA:
            # LVITEMA: iSubItem at 8, pszText at 20, cchTextMax at 24.
            sub = mem.i32(lparam + 8)
            if wparam >= len(self.rows) or not 0 <= sub < len(self.columns):
                return 0
            text = self.rows[wparam][sub].encode(codec, "replace")
            # As the tree view of Windows 9x does with TVITEMA, the model
            # stores lParam (offset 32) also when the mask has no
            # LVIF_PARAM: a caller that keeps a value there loses it.
            mem.put_u32(lparam + 32, 0)
            if self.own_text_pointer:
                mem.put_u32(lparam + 20, 0x00440010)
                return len(text)
            return mem.put_text(mem.u32(lparam + 20), text, mem.i32(lparam + 24))
        if msg == LVM_SETITEMSTATE:
            # LVITEMA: state at 12, stateMask at 16.
            state, mask = mem.u32(lparam + 12), mem.u32(lparam + 16)
            rows = range(len(self.rows)) if wparam == 0xFFFFFFFF else [wparam]
            if wparam != 0xFFFFFFFF and wparam >= len(self.rows):
                return 0
            if state & mask & 1:
                # One row has the focus: it leaves the row that had it.
                self.states = [old & ~1 for old in self.states]
            for index in rows:
                self.states[index] = (self.states[index] & ~mask | state & mask) & 3
            return 1
        if msg == LVM_GETCOLUMNA:
            # LVCOLUMNA: mask 0, fmt 4, cx 8, pszText 12, cchTextMax 16.
            if wparam >= len(self.columns):
                return 0
            text, width, fmt = self.columns[wparam]
            mask = mem.u32(lparam)
            if mask & 1:
                mem.put_u32(lparam + 4, fmt)
            if mask & 2:
                mem.put_u32(lparam + 8, width)
            if mask & 4:
                room = mem.i32(lparam + 16)
                mem.put_text(mem.u32(lparam + 12), text.encode(codec, "replace"), room)
            return 1
        return 0


class TreeItem:
    def __init__(self, handle: int, text: str, parent: TreeItem | None) -> None:
        self.handle = handle
        self.text = text
        self.parent = parent
        self.children: list[TreeItem] = []
        self.expanded = False
        # Called at the first expansion; adds the children.
        self.fill: Callable[[TreeItem], None] | None = None
        # True: the item shows the expand button before it is filled.
        self.may_have_children = False
        self.data: object = None


class TreeView(Window):
    """SysTreeView32. An item handle is an address in the target process."""

    def __init__(self, desk: Desktop, parent: Window, ctrl_id: int) -> None:
        super().__init__(desk, "SysTreeView32", parent=parent, ctrl_id=ctrl_id)
        self.items: dict[int, TreeItem] = {}
        self.roots: list[TreeItem] = []
        self.caret: TreeItem | None = None
        self.ensured: TreeItem | None = None
        self.on_select: Callable[[TreeItem], None] = lambda _item: None
        self._next = 0x00C41F30 + (self.hwnd << 12)

    def add(self, parent: TreeItem | None, text: str) -> TreeItem:
        self._next += 0x2C
        item = TreeItem(self._next, text, parent)
        self.items[item.handle] = item
        (self.roots if parent is None else parent.children).append(item)
        return item

    def _item(self, handle: int) -> TreeItem | None:
        item = self.items.get(handle)
        if item is None:
            self.desk.faults.append(f"tree view item 0x{handle:08X} does not exist")
        return item

    def _prepare(self, item: TreeItem) -> None:
        if item.fill is not None:
            fill, item.fill = item.fill, None
            fill(item)

    def message(self, msg: int, wparam: int, lparam: int, mem: Memory) -> int:
        if msg == TVM_GETCOUNT:
            return len(self.items)
        if msg == TVM_GETNEXTITEM:
            if wparam == 0:
                return self.roots[0].handle if self.roots else 0
            if wparam == 9:
                return self.caret.handle if self.caret else 0
            item = self._item(lparam)
            if item is None:
                return 0
            siblings = self.roots if item.parent is None else item.parent.children
            index = siblings.index(item)
            if wparam == 1:
                return siblings[index + 1].handle if index + 1 < len(siblings) else 0
            if wparam == 2:
                return siblings[index - 1].handle if index else 0
            if wparam == 3:
                return item.parent.handle if item.parent else 0
            if wparam == 4:
                return item.children[0].handle if item.children else 0
            return 0
        if msg == TVM_GETITEMA:
            # TVITEMA: mask 0, hItem 4, state 8, stateMask 12, pszText 16,
            # cchTextMax 20, cChildren 32.
            mask = mem.u32(lparam)
            item = self._item(mem.u32(lparam + 4))
            if item is None:
                return 0
            if mask & 0x01:
                text = item.text.encode(self.desk.codec, "replace")
                mem.put_text(mem.u32(lparam + 16), text, mem.i32(lparam + 20))
            if mask & 0x08:
                state = (2 if item is self.caret else 0) | (
                    0x20 if item.expanded else 0
                )
                mem.put_u32(lparam + 8, state & mem.u32(lparam + 12))
            if mask & 0x40:
                more = bool(item.children) or item.may_have_children
                mem.put_u32(lparam + 32, 1 if more else 0)
            # The tree view of Windows 9x stores lParam (offset 36) also
            # when the mask has no TVIF_PARAM: a caller that keeps a value
            # of its own there loses it. The model items have lParam 0.
            mem.put_u32(lparam + 36, 0)
            return 1
        if msg == TVM_EXPAND:
            item = self._item(lparam)
            if item is None:
                return 0
            self._prepare(item)
            want = {1: False, 2: True, 3: not item.expanded}.get(wparam & 3)
            if want is None or not item.children or item.expanded == want:
                item.may_have_children = bool(item.children)
                return 0
            item.expanded = want
            return 1
        if msg == TVM_SELECTITEM:
            if wparam != 9:
                return 0
            item = self._item(lparam) if lparam else None
            if lparam and item is None:
                return 0
            self.caret = item
            if item is not None:
                self.on_select(item)
            return 1
        if msg == TVM_ENSUREVISIBLE:
            item = self._item(lparam)
            if item is None:
                return 0
            self.ensured = item
            parent = item.parent
            while parent is not None:
                parent.expanded = True
                parent = parent.parent
            return 0
        return 0


class Desktop:
    """The windows of the guest."""

    def __init__(self, codec: str) -> None:
        self.codec = codec
        self.windows: dict[int, Window] = {}
        self.top: list[Window] = []
        self.focus = 0
        self.foreground = 0
        self.faults: list[str] = []
        # (hwnd, wParam, lParam) of every WM_COMMAND that a menu or a
        # message delivered. The low word of wParam is the id of the item or
        # control, the high word the notification code; lParam is the
        # control, 0 for a menu item.
        self.commands: list[tuple[int, int, int]] = []
        self._next_hwnd = 0x0C40

    def add(self, window: Window) -> int:
        self._next_hwnd += 4
        self.windows[self._next_hwnd] = window
        if window.parent is None:
            self.top.insert(0, window)
        else:
            window.parent.children.append(window)
        return self._next_hwnd

    def get(self, hwnd: int) -> Window:
        if hwnd not in self.windows:
            raise bad_args()
        return self.windows[hwnd]

    def destroy(self, window: Window) -> None:
        for child in list(window.children):
            self.destroy(child)
        self.windows.pop(window.hwnd, None)
        if window.parent is None:
            if window in self.top:
                self.top.remove(window)
        elif window in window.parent.children:
            window.parent.children.remove(window)
        if self.focus == window.hwnd:
            self.focus = 0
        if self.foreground == window.hwnd:
            self.foreground = 0

    def close(self, window: Window) -> None:
        self.destroy(window)
        window.on_close()

    def send(
        self, window: Window, msg: int, wparam: int, lparam: int, mem: Memory
    ) -> int:
        """Delivers one message; returns what the window procedure returns."""
        if msg == WM_GETTEXT:
            return mem.put_text(
                lparam, window.text.encode(self.codec, "replace"), wparam
            )
        if msg == WM_GETTEXTLENGTH:
            return len(window.text.encode(self.codec, "replace"))
        if msg == WM_SETTEXT:
            window.text = mem.cstring(lparam).decode(self.codec, "replace")
            return 1
        if msg == WM_COMMAND:
            self.commands.append((window.hwnd, wparam, lparam))
            window.top.on_command(wparam & 0xFFFF)
            return 0
        if msg == WM_CLOSE:
            self.close(window)
            return 0
        return window.message(msg, wparam, lparam, mem)

    def dump(self) -> list[tuple[str, str]]:
        return [(window.cls, window.text) for window in self.top]


# -- the guest ---------------------------------------------------------


class FakeWindows:
    """State and request handlers of the tool commands."""

    def __init__(self, owner: Owner) -> None:
        self.owner = owner
        self.files = FakeFiles()
        self.registry = FakeRegistry(self.codec)
        self.desk = Desktop(self.codec)
        self.daemon_pid = 0xFFF1C2D5
        self.processes: dict[int, Process] = {}
        self._next_pid = 0xFFF20001
        self._next_menu = 0x0290
        # Width and height of the screen, for UI_CAPTURE with hwnd 0 and for
        # the pointer moves of UI_INPUT.
        self.screen = (640, 480)
        # The events that UI_INPUT played, decoded.
        self.input_log: list[tuple[object, ...]] = []
        # (way, text, key delay) of every UI_TYPE_TEXT request.
        self.typed_log: list[tuple[str, bytes, int]] = []
        kernel = self._spawn("C:\\WINDOWS\\SYSTEM\\KERNEL32.DLL", 0)
        self._spawn("C:\\WINDOWS\\SYSTEM\\MSGSRV32.EXE", kernel.pid)
        explorer = self._spawn("C:\\WINDOWS\\EXPLORER.EXE", kernel.pid, threads=4)
        # The supervisor of the daemon and its worker, which serves the
        # session and has the pid `daemon_pid`.
        supervisor = self._spawn(DAEMON_EXE, explorer.pid)
        self.processes[self.daemon_pid] = Process(
            self.daemon_pid, supervisor.pid, DAEMON_EXE, threads=6
        )
        self._shell(explorer.pid)

    @property
    def codec(self) -> str:
        return f"cp{self.owner.ansi_cp}"

    @property
    def faults(self) -> list[str]:
        return self.desk.faults

    def snapshot(self) -> dict[str, object]:
        """Files, registry, processes and windows, for a comparison."""
        return {
            "files": {key: bytes(node.data) for key, node in self.files.nodes.items()},
            "registry": self.registry.dump(),
            "processes": sorted(process.exe for process in self.processes.values()),
            "windows": self.desk.dump(),
        }

    # -- dispatch -------------------------------------------------------

    def handle(self, cmd_id: int, payload: bytes, timeout_ms: int) -> bytes | None:
        """Answers one request; None when the model has no such command.

        Raises Refused for a status other than OK.
        """
        table: dict[int, tuple[int, int, Callable[..., bytes]]] = {
            proto.FS_LIST: (proto.CAP_FS, 0, self._fs_list),
            proto.FS_STAT: (proto.CAP_FS, 0, self._fs_stat),
            proto.FS_READ: (proto.CAP_FS, 0, self._fs_read),
            proto.FS_WRITE: (proto.CAP_FS, proto.W_GENERAL, self._fs_write),
            proto.FS_DELETE: (proto.CAP_FS, proto.W_GENERAL, self._fs_delete),
            proto.FS_MKDIR: (proto.CAP_FS, proto.W_GENERAL, self._fs_mkdir),
            proto.FS_RMDIR: (proto.CAP_FS, proto.W_GENERAL, self._fs_rmdir),
            proto.FS_MOVE: (proto.CAP_FS, proto.W_GENERAL, self._fs_move),
            proto.FS_DRIVES: (proto.CAP_FS, 0, self._fs_drives),
            proto.REG_ENUM: (proto.CAP_REG, 0, self._reg_enum),
            proto.REG_GET: (proto.CAP_REG, 0, self._reg_get),
            proto.REG_SET: (proto.CAP_REG, proto.W_GENERAL, self._reg_set),
            proto.REG_CREATE_KEY: (proto.CAP_REG, proto.W_GENERAL, self._reg_create),
            proto.REG_DELETE_VALUE: (
                proto.CAP_REG,
                proto.W_GENERAL,
                self._reg_delete_value,
            ),
            proto.REG_DELETE_KEY: (
                proto.CAP_REG,
                proto.W_GENERAL,
                self._reg_delete_key,
            ),
            proto.PROC_LIST: (proto.CAP_PROC, 0, self._proc_list),
            proto.PROC_KILL: (proto.CAP_PROC, proto.W_GENERAL, self._proc_kill),
            proto.PROC_EXEC: (proto.CAP_PROC, proto.W_GENERAL, self._proc_exec),
            proto.PROC_READ_MEM: (proto.CAP_PROC, 0, self._proc_read),
            proto.PROC_WRITE_MEM: (proto.CAP_PROC, proto.W_PROCMEM, self._proc_write),
            proto.UI_WINDOW_TREE: (proto.CAP_UI, 0, self._ui_tree),
            proto.UI_GET_TEXT: (proto.CAP_UI, 0, self._ui_get_text),
            proto.UI_SET_TEXT: (proto.CAP_UI, 0, self._ui_set_text),
            proto.UI_MESSAGES: (proto.CAP_UI, 0, self._ui_messages),
            proto.UI_GET_MENU: (proto.CAP_UI, 0, self._ui_get_menu),
            proto.UI_INVOKE_MENU: (proto.CAP_UI, 0, self._ui_invoke_menu),
            proto.UI_WINDOW_ACTION: (proto.CAP_UI, 0, self._ui_action),
            proto.UI_CAPTURE: (proto.CAP_UI, 0, self._ui_capture),
            proto.UI_INPUT: (proto.CAP_UI, 0, self._ui_input),
            proto.UI_TYPE_TEXT: (proto.CAP_UI, 0, self._ui_type_text),
        }
        entry = table.get(cmd_id)
        if entry is None or not self.owner.caps & entry[0]:
            return None
        if entry[1] and not self.owner.write_classes & entry[1]:
            raise Refused(proto.E_DENIED)
        reader = Reader(payload)
        if cmd_id == proto.PROC_EXEC:
            return self._proc_exec(reader, timeout_ms)
        return entry[2](reader)

    # -- UI_CAPTURE, UI_INPUT, UI_TYPE_TEXT --------------------------------

    def _ui_capture(self, reader: Reader) -> bytes:
        """A picture made of a few plain areas and one row of unlike pixels.

        The run-length coding is written here from the areas, without the
        decoder of the bridge.
        """
        hwnd, client = reader.unpack("<IB")
        reader.end()
        title = 0
        face = CAPTURE_DESKTOP
        if hwnd == 0:
            width, height = self.screen
        else:
            window = self.desk.get(hwnd)
            left, top, right, bottom = window.rect
            width, height = right - left, bottom - top
            face = CAPTURE_FACE
            if window.parent is None and client:
                width, height = width - 8, height - 27
            elif window.parent is None:
                title = CAPTURE_TITLE_ROWS
        # An empty area and one above 4096 pixels in a direction are refused.
        if not (0 < width <= CAPTURE_SIDE_MAX and 0 < height <= CAPTURE_SIDE_MAX):
            raise bad_args()
        out = bytearray(struct.pack("<IIB", width, height, 1))
        for y in range(height):
            if y == title:
                # No two neighbours are equal: literal pixels only.
                pixels = b"".join(
                    bytes([x % 256, (x * 7) % 256, 0x40]) for x in range(width)
                )
                for start in range(0, width, 128):
                    part = pixels[3 * start : 3 * (start + 128)]
                    out += bytes([len(part) // 3 - 1]) + part
                continue
            pixel = CAPTURE_TITLE if y < title else face
            left_over = width
            while left_over >= 2:
                run = min(left_over, 129)
                out += bytes([126 + run]) + pixel
                left_over -= run
            if left_over:
                out += b"\x00" + pixel
        return bytes(out)

    def _ui_input(self, reader: Reader) -> bytes:
        (count,) = reader.unpack("<H")
        if count > 256:
            raise bad_args()
        events: list[tuple[object, ...]] = []
        for _ in range(count):
            kind, flags, code, a, b = reader.unpack("<BBHII")
            if kind == proto.UI_IN_KEY and 1 <= code <= 255 and flags <= 3 and b == 0:
                events.append(("key", code, bool(flags & 1), bool(flags & 2), a))
            elif (
                kind == proto.UI_IN_MOUSE_MOVE
                and flags == 0
                and code == 0
                # A point outside the screen is a wrong event.
                and a < self.screen[0]
                and b < self.screen[1]
            ):
                events.append(("move", a, b))
            elif kind == proto.UI_IN_MOUSE_BUTTON and flags <= 1 and code <= 2:
                events.append(("button", code, bool(flags)))
            elif kind == proto.UI_IN_DELAY and a <= 2000:
                events.append(("delay", a))
            else:
                raise bad_args()
        reader.end()
        # The whole list was checked; now it is played.
        self.input_log += events
        return b""

    def _ui_type_text(self, reader: Reader) -> bytes:
        (delay,) = reader.unpack("<I")
        text = reader.blob()
        reader.end()
        if len(text) > 4096 or delay > 500:
            raise bad_args()
        # The model layout has a key for every ASCII character.
        keys = all(byte < 0x80 for byte in text)
        focus = self.desk.windows.get(self.desk.focus)
        count = 0
        arrived = bytearray()
        for index, byte in enumerate(text):
            if byte == 0x0D and text[index + 1 : index + 2] == b"\n":
                continue
            count += 1
            arrived += b"\r\n" if byte in (0x0A, 0x0D) else bytes([byte])
        if focus is None and not keys:
            # A character cannot be posted without a focus window.
            return struct.pack("<II", 0, 0)
        if isinstance(focus, Edit):
            focus.text += arrived.decode(self.codec, "replace")
        self.typed_log.append(("keys" if keys else "posted", bytes(text), delay))
        return struct.pack("<II", count if keys else 0, 0 if keys else count)

    def _text(self, reader: Reader) -> str:
        return reader.str().decode(self.codec, "replace")

    def _out(self, text: str) -> bytes:
        return _str(text.encode(self.codec, "replace"))

    # -- FS -------------------------------------------------------------

    def _fs_list(self, reader: Reader) -> bytes:
        directory, pattern = self._text(reader), self._text(reader)
        max_items = reader.u32() or 1000
        reader.end()
        node = self.files.nodes.get(self.files.key(directory))
        if node is None:
            raise win32(ERROR_PATH_NOT_FOUND)
        if not node.directory:
            raise win32(ERROR_DIRECTORY)
        if pattern in ("", "*.*"):
            pattern = "*"
        found = [
            child
            for child in self.files.children(self.files.key(directory))
            if fnmatch.fnmatchcase(child.name.upper(), pattern.upper())
        ]
        out = struct.pack("<BI", len(found) > max_items, min(len(found), max_items))
        for child in found[:max_items]:
            size = 0 if child.directory else len(child.data)
            out += struct.pack(
                "<5I",
                child.attributes,
                size,
                0,
                child.mtime & 0xFFFFFFFF,
                child.mtime >> 32,
            )
            out += self._out(child.name) + self._out(self.files.short_name(child.name))
        return out

    def _fs_stat(self, reader: Reader) -> bytes:
        path = self._text(reader)
        reader.end()
        node = self.files.get(path)
        if self.files.key(path) == "C:":
            return struct.pack("<9I", 0x10, *([0] * 8))
        low, high = node.mtime & 0xFFFFFFFF, node.mtime >> 32
        size = 0 if node.directory else len(node.data)
        return struct.pack(
            "<9I", node.attributes, size, 0, low, high, low, high, low, high
        )

    def _fs_read(self, reader: Reader) -> bytes:
        path = self._text(reader)
        low, high, length = reader.unpack("<III")
        reader.end()
        if length > 0x100000:
            raise bad_args()
        node = self.files.get(path)
        if node.directory:
            raise win32(ERROR_ACCESS_DENIED)
        offset = low | high << 32
        data = bytes(node.data[offset : offset + length])
        return struct.pack("<II", len(node.data), 0) + _blob(data)

    def _fs_write(self, reader: Reader) -> bytes:
        path = self._text(reader)
        low, high, flags = reader.unpack("<IIB")
        data = reader.blob()
        reader.end()
        if high:
            raise win32(ERROR_INVALID_PARAMETER)
        return struct.pack("<I", self.files.write(path, low, flags, data))

    def _fs_delete(self, reader: Reader) -> bytes:
        path = self._text(reader)
        reader.end()
        self.files.delete(path)
        return b""

    def _fs_mkdir(self, reader: Reader) -> bytes:
        path = self._text(reader)
        reader.end()
        self.files.mkdir(path)
        return b""

    def _fs_rmdir(self, reader: Reader) -> bytes:
        path = self._text(reader)
        reader.end()
        self.files.rmdir(path)
        return b""

    def _fs_move(self, reader: Reader) -> bytes:
        source, target = self._text(reader), self._text(reader)
        reader.end()
        self.files.move(source, target)
        return b""

    def _fs_drives(self, reader: Reader) -> bytes:
        reader.end()
        out = struct.pack("<I", 3)
        out += struct.pack("<BBBII", ord("A"), 2, 0, 0, 0) + _str(b"") + _str(b"")
        out += struct.pack("<BBBII", ord("C"), 3, 1, 2096128, 1711104)
        out += self._out("\u017b\u00d3\u0141W") + _str(b"FAT32")
        out += struct.pack("<BBBII", ord("D"), 5, 0, 0, 0) + _str(b"") + _str(b"")
        return out

    # -- REG ------------------------------------------------------------

    def _reg_enum(self, reader: Reader) -> bytes:
        root, path = reader.u32(), self._text(reader)
        max_items, max_data = reader.unpack("<II")
        reader.end()
        key = self.registry.find(root, path)
        max_items = max_items or 1000
        keys = list(key.keys.values())
        values = list(key.values.values())
        truncated = len(keys) > max_items or len(values) > max_items
        out = struct.pack("<BI", truncated, min(len(keys), max_items))
        for sub in keys[:max_items]:
            out += self._out(sub.name)
        out += struct.pack("<I", min(len(values), max_items))
        for name, value_type, data in values[:max_items]:
            out += self._out(name) + struct.pack("<II", value_type, len(data))
            out += _blob(data[:max_data])
        return out

    def _reg_get(self, reader: Reader) -> bytes:
        root, path, name = reader.u32(), self._text(reader), self._text(reader)
        reader.end()
        key = self.registry.find(root, path)
        if name.upper() not in key.values:
            raise win32(ERROR_FILE_NOT_FOUND)
        _name, value_type, data = key.values[name.upper()]
        if len(data) > 0x100000:
            raise Refused(proto.E_TOO_LARGE)
        return struct.pack("<I", value_type) + _blob(data)

    def _reg_set(self, reader: Reader) -> bytes:
        root, path, name = reader.u32(), self._text(reader), self._text(reader)
        value_type = reader.u32()
        data = reader.blob()
        reader.end()
        self.registry.find(root, path).set(name, value_type, data)
        return b""

    def _reg_create(self, reader: Reader) -> bytes:
        root, path = reader.u32(), self._text(reader)
        reader.end()
        return struct.pack("<I", self.registry.create(root, path)[1])

    def _reg_delete_value(self, reader: Reader) -> bytes:
        root, path, name = reader.u32(), self._text(reader), self._text(reader)
        reader.end()
        key = self.registry.find(root, path)
        if name.upper() not in key.values:
            raise win32(ERROR_FILE_NOT_FOUND)
        del key.values[name.upper()]
        return b""

    def _reg_delete_key(self, reader: Reader) -> bytes:
        root, path = reader.u32(), self._text(reader)
        recursive = reader.u8()
        reader.end()
        self.registry.delete(root, path, bool(recursive))
        return b""

    # -- PROC -----------------------------------------------------------

    def _spawn(self, exe: str, parent: int, threads: int = 1) -> Process:
        self._next_pid += 0x1C44
        process = Process(self._next_pid, parent, exe, threads)
        self.processes[process.pid] = process
        return process

    def end_process(self, pid: int) -> None:
        self.processes.pop(pid, None)
        for window in [window for window in self.desk.top if window.pid == pid]:
            self.desk.destroy(window)

    def _proc_list(self, reader: Reader) -> bytes:
        reader.end()
        out = struct.pack("<I", len(self.processes))
        for process in self.processes.values():
            out += struct.pack(
                "<4I", process.pid, process.parent, process.threads, process.priority
            )
            out += self._out(process.exe)
        return out

    def _proc_kill(self, reader: Reader) -> bytes:
        pid, _exit_code = reader.unpack("<II")
        reader.end()
        if pid == self.daemon_pid:
            raise bad_args()
        if pid not in self.processes:
            raise win32(ERROR_INVALID_PARAMETER)
        self.end_process(pid)
        return b""

    def _proc_exec(self, reader: Reader, timeout_ms: int = 5000) -> bytes:
        flags, wait_ms, max_output = reader.unpack("<III")
        command, directory = self._text(reader), self._text(reader)
        reader.end()
        if max_output > 0x100000 or len(command) >= 1024 or not command.strip():
            raise bad_args()
        if directory and not self.files.get(directory).directory:
            raise win32(ERROR_DIRECTORY)
        if flags & proto.EXEC_CAPTURE:
            output = self._command_com(command, directory or "C:\\MCP9X")
            data = output.encode(f"cp{self.owner.oem_cp}", "replace")
            self._next_pid += 0x1C44
            return struct.pack("<IBI", self._next_pid, 1, 0) + _blob(
                data[: max_output or 65536]
            )
        match = re.match(r'\s*(?:"([^"]+)"|(\S+))\s*(.*)', command)
        assert match is not None
        program = (match.group(1) or match.group(2)).upper()
        name = program.rpartition("\\")[2].removesuffix(".EXE")
        if name not in ("NOTEPAD", "REGEDIT"):
            raise win32(ERROR_FILE_NOT_FOUND)
        process = self._spawn(f"C:\\WINDOWS\\{name}.EXE", self.daemon_pid)
        if name == "NOTEPAD":
            self._notepad(process.pid, match.group(3).strip().strip('"'))
        else:
            self._regedit(process.pid)
        if flags & proto.EXEC_WAIT and wait_ms >= (timeout_ms or 5000):
            # The program runs on; the deadline of the request ends the wait.
            raise Refused(proto.E_TIMEOUT)
        return struct.pack("<IBI", process.pid, 0, 0) + _blob(b"")

    def _command_com(self, command: str, directory: str) -> str:
        """The output of `COMMAND.COM /C command` for a few commands."""
        word, _, rest = command.strip().partition(" ")
        rest = rest.strip()
        if word.upper() == "ECHO":
            return rest + "\r\n"
        if word.upper() == "VER":
            return "\r\nWindows 98 [Version 4.10.2222]\r\n\r\n"
        if word.upper() == "CD":
            return directory + "\r\n"
        if word.upper() == "TYPE":
            try:
                return bytes(self.files.get(rest).data).decode(self.codec, "replace")
            except Refused:
                return f"File not found - {rest}\r\n"
        if word.upper() == "COPY":
            source, _, target = rest.partition(" ")
            try:
                self.files.put(target.strip(), bytes(self.files.get(source).data))
            except Refused:
                return f"File not found - {source}\r\n"
            return "        1 file(s) copied\r\n"
        return "Bad command or file name\r\n"

    def _image(self, reader: Reader) -> tuple[Process, int]:
        pid, address = reader.unpack("<II")
        if pid not in self.processes:
            raise win32(ERROR_INVALID_PARAMETER)
        return self.processes[pid], address - IMAGE_BASE

    def _proc_read(self, reader: Reader) -> bytes:
        process, offset = self._image(reader)
        length = reader.u32()
        reader.end()
        if length > 0x100000:
            raise bad_args()
        if offset < 0 or offset + length > len(process.image):
            raise win32(ERROR_PARTIAL_COPY)
        return _blob(bytes(process.image[offset : offset + length]))

    def _proc_write(self, reader: Reader) -> bytes:
        process, offset = self._image(reader)
        data = reader.blob()
        reader.end()
        if offset < 0 or offset + len(data) > len(process.image):
            raise win32(ERROR_PARTIAL_COPY)
        process.image[offset : offset + len(data)] = data
        return b""

    # -- UI: the window tree and the text ------------------------------

    def _ui_tree(self, reader: Reader) -> bytes:
        root, max_depth, flags, max_nodes, max_text, _timeout = reader.unpack("<IHHIHH")
        class_filter, text_filter = self._text(reader), self._text(reader)
        reader.end()
        first = self.desk.get(root).children if root else self.desk.top
        max_nodes = max_nodes or 500
        max_text = max_text or 128
        nodes: list[bytes] = []
        truncated = False
        hung_pids: set[int] = set()

        def emit(window: Window, parent: int, depth: int) -> bool:
            if (
                depth == 0
                and class_filter
                and window.cls.upper() != class_filter.upper()
            ):
                return False
            node_flags = (
                (proto.UI_NODE_VISIBLE if window.shown() else 0)
                | (proto.UI_NODE_ENABLED if window.enabled else 0)
                | (proto.UI_NODE_MINIMIZED if window.minimized else 0)
                | (proto.UI_NODE_MAXIMIZED if window.maximized else 0)
            )
            text = b""
            want_text = not flags & proto.UI_TREE_NO_TEXT or (
                depth == 0 and text_filter
            )
            if want_text:
                if window.hung or window.pid in hung_pids:
                    hung_pids.add(window.pid)
                    node_flags |= proto.UI_NODE_HUNG
                else:
                    text = window.text.encode(self.codec, "replace")
                    if len(text) > max_text:
                        text = text[:max_text]
                        node_flags |= proto.UI_NODE_TEXT_CUT
            shown_text = text.decode(self.codec, "replace").upper()
            if depth == 0 and text_filter and text_filter.upper() not in shown_text:
                return False
            if flags & proto.UI_TREE_NO_TEXT:
                text = b""
            if depth >= max_depth and window.children:
                node_flags |= proto.UI_NODE_MORE
            x0, y0, x1, y1 = window.rect
            nodes.append(
                struct.pack("<IIHH", window.hwnd, parent, depth, node_flags)
                + struct.pack(
                    "<5I",
                    window.style(),
                    0,
                    window.ctrl_id if window.parent is not None else 0,
                    window.pid,
                    window.pid + 0x24,
                )
                + struct.pack("<4i", x0, y0, x1, y1)
                + self._out(window.cls)
                + _str(text)
            )
            return True

        def walk(windows: list[Window], parent: int, depth: int) -> None:
            nonlocal truncated
            for window in windows:
                if truncated:
                    return
                if flags & proto.UI_TREE_VISIBLE_ONLY and not window.shown():
                    continue
                if len(nodes) >= max_nodes:
                    truncated = True
                    return
                if emit(window, parent, depth) and depth < max_depth:
                    walk(window.children, window.hwnd, depth + 1)

        walk(first, 0, 0)
        return struct.pack("<IB", len(nodes), truncated) + b"".join(nodes)

    def _window(self, hwnd: int) -> Window:
        window = self.desk.get(hwnd)
        if window.hung:
            raise Refused(proto.E_TIMEOUT)
        return window

    def _ui_get_text(self, reader: Reader) -> bytes:
        hwnd, _timeout, max_bytes = reader.unpack("<III")
        reader.end()
        text = self._window(hwnd).text.encode(self.codec, "replace")
        limit = min(max_bytes or 65536, 0x100000)
        return struct.pack("<I", len(text)) + _blob(text[:limit])

    def _ui_set_text(self, reader: Reader) -> bytes:
        hwnd, _timeout = reader.unpack("<II")
        text = reader.blob()
        reader.end()
        if b"\x00" in text:
            text = text[: text.index(b"\x00")]
        self._window(hwnd).text = text.decode(self.codec, "replace")
        return struct.pack("<I", 1)

    # -- UI: messages ---------------------------------------------------

    def _ui_messages(self, reader: Reader) -> bytes:
        _timeout, count = reader.unpack("<IH")
        if not 1 <= count <= 256:
            raise bad_args()
        results: list[bytes] = []
        stop = proto.OK
        for _ in range(count):
            hwnd, msg, wparam, mode = reader.unpack("<IIIB")
            size = out_off = out_len = 0
            fixups: list[tuple[int, ...]] = []
            data = b""
            lparam = 0
            if mode in (proto.UI_MSG_SEND, proto.UI_MSG_POST):
                lparam = reader.u32()
            elif mode in (proto.UI_MSG_SEND_BUF, proto.UI_MSG_SEND_SHARED):
                size, nfix = reader.unpack("<IH")
                if nfix > 8:
                    raise bad_args()
                fixups = [reader.unpack("<II") for _ in range(nfix)]
                data = reader.blob()
                out_off, out_len = reader.unpack("<II")
            else:
                raise bad_args()
            bad = (
                size > proto.UI_MSG_ARENA_SIZE
                or len(data) > size
                or out_off > size
                or out_len > size - out_off
                or any(size < 4 or at > size - 4 or to > size for at, to in fixups)
                or (mode == proto.UI_MSG_SEND_BUF and msg >= WM_USER)
                or hwnd not in self.desk.windows
            )
            if bad:
                stop = proto.E_BAD_ARGS
                break
            win9x = bool(self.owner.caps & proto.CAP_WIN9X)
            if msg == EM_GETLINE and win9x:
                stop = proto.E_UNSUPPORTED
                break
            if mode == proto.UI_MSG_SEND_SHARED and not win9x:
                stop = proto.E_UNSUPPORTED
                break
            buffer: bytearray | None = None
            base = 0
            if mode in (proto.UI_MSG_SEND_BUF, proto.UI_MSG_SEND_SHARED):
                base = ARENA_BASE if mode == proto.UI_MSG_SEND_SHARED else LOCAL_BASE
                buffer = bytearray(size)
                buffer[: len(data)] = data
                for at, to in fixups:
                    struct.pack_into("<I", buffer, at, base + to)
                lparam = base
            window = self.desk.windows[hwnd]
            if window.hung and mode != proto.UI_MSG_POST:
                stop = proto.E_TIMEOUT
                break
            memory = Memory(base, buffer, self.desk.faults)
            result = self.desk.send(window, msg, wparam, lparam, memory)
            if mode == proto.UI_MSG_POST:
                result = 1
            out = (
                bytes(buffer[out_off : out_off + out_len])
                if buffer is not None
                else b""
            )
            results.append(struct.pack("<I", result & 0xFFFFFFFF) + _blob(out))
        else:
            reader.end()
        return struct.pack("<HH", len(results), stop) + b"".join(results)

    # -- UI: menus ------------------------------------------------------

    def _menu(self, hwnd: int, which: int, init: bool) -> list[MenuItem]:
        window = self.desk.get(hwnd)
        if which == 1:
            if window.parent is not None:
                raise bad_args()
            return [
                MenuItem("&Restore", 0xF120, proto.UI_MENU_GRAYED),
                MenuItem("&Move", 0xF010),
                MenuItem("&Size", 0xF000),
                MenuItem("Mi&nimize", 0xF020),
                MenuItem("Ma&ximize", 0xF030),
                separator(),
                MenuItem("&Close\tAlt+F4", 0xF060, proto.UI_MENU_DEFAULT),
            ]
        if window.menu is None:
            raise bad_args()
        return window.menu(init)

    def _ui_get_menu(self, reader: Reader) -> bytes:
        hwnd, which, init, max_depth, _timeout = reader.unpack("<IBBHI")
        reader.end()
        items = self._menu(hwnd, which, bool(init))
        out: list[bytes] = []

        def walk(menu: list[MenuItem], depth: int) -> None:
            for position, item in enumerate(menu):
                state = item.state
                if item.submenu is not None:
                    state |= proto.UI_MENU_POPUP
                out.append(
                    struct.pack("<HHII", depth, position, item.item_id, state)
                    + self._out(item.text)
                )
                if item.submenu is not None and depth < max_depth:
                    walk(item.submenu, depth + 1)

        walk(items, 0)
        return struct.pack("<II", 0x0284, len(out)) + b"".join(out)

    def _ui_invoke_menu(self, reader: Reader) -> bytes:
        hwnd, item_id, which, force = reader.unpack("<IIBB")
        reader.end()

        def find(menu: list[MenuItem]) -> MenuItem | None:
            for item in menu:
                if item.submenu is not None:
                    found = find(item.submenu)
                    if found is not None:
                        return found
                elif (
                    not item.state & proto.UI_MENU_SEPARATOR and item.item_id == item_id
                ):
                    return item
            return None

        item = find(self._menu(hwnd, which, True))
        if item is None:
            raise bad_args()
        posted = 0
        if force or not item.state & (proto.UI_MENU_GRAYED | proto.UI_MENU_DISABLED):
            posted = 1
            window = self.desk.get(hwnd)
            if which == 1:
                if item_id == 0xF060:
                    self.desk.close(window)
            else:
                self.desk.commands.append((hwnd, item_id, 0))
                window.on_command(item_id)
        return struct.pack("<II", posted, item.state)

    def _ui_action(self, reader: Reader) -> bytes:
        hwnd, action = reader.unpack("<IB")
        reader.end()
        window = self.desk.get(hwnd)
        if action == proto.UI_ACT_FOCUS:
            if window.hung:
                raise Refused(proto.E_TIMEOUT)
            if not (window.shown() and window.enabled):
                raise bad_args()
            self.desk.focus = hwnd
        elif action == proto.UI_ACT_FOREGROUND:
            window.minimized = False
            self.desk.foreground = hwnd
        elif action == proto.UI_ACT_RESTORE:
            window.minimized = window.maximized = False
        elif action == proto.UI_ACT_MINIMIZE:
            window.minimized = True
        elif action == proto.UI_ACT_MAXIMIZE:
            window.minimized, window.maximized = False, True
        elif action == proto.UI_ACT_CLOSE:
            if not window.hung:
                self.desk.close(window)
        else:
            raise bad_args()
        return b""

    # -- the programs ---------------------------------------------------

    def _popup(self, text: str, items: list[MenuItem], handle: int = 0) -> MenuItem:
        """A submenu item; its id is the menu handle, a small number."""
        if not handle:
            self._next_menu += 4
            handle = self._next_menu
        return MenuItem(text, handle, submenu=items)

    def _shell(self, pid: int) -> None:
        desk = self.desk
        Window(desk, "Progman", "Program Manager", pid=pid, rect=(0, 0, 640, 480))
        tray = Window(desk, "Shell_TrayWnd", pid=pid, rect=(0, 452, 640, 480))
        Button(desk, "Button", "Start", parent=tray, ctrl_id=0x130)
        Window(desk, "DDEMLMom", pid=pid, visible=False)
        # The Explorer of Windows 98 SE: a menu bar without items.
        folder = Window(desk, "CabinetWClass", "My Computer", pid=pid)
        folder.menu = lambda _init: []

    def _dialog(self, owner: Window, title: str) -> Window:
        dialog = Window(
            self.desk, "#32770", title, pid=owner.pid, rect=(90, 90, 420, 250)
        )
        self.desk.foreground = dialog.hwnd
        return dialog

    def _notepad(self, pid: int, argument: str) -> None:
        desk = self.desk
        top = Window(
            desk, "Notepad", "Untitled - Notepad", pid=pid, rect=(40, 40, 560, 400)
        )
        edit = Edit(desk, "Edit", parent=top, ctrl_id=15, rect=(44, 82, 556, 396))
        if argument:
            try:
                data = bytes(self.files.get(argument).data)
            except Refused:
                data = None
            if data is not None:
                edit.text = data.decode(self.codec, "replace")
                top.text = f"{self.files.get(argument).name} - Notepad"
        wrap = [False]

        def menu(_init: bool) -> list[MenuItem]:
            undo = 0 if edit.text else proto.UI_MENU_GRAYED
            return [
                self._popup(
                    "&File",
                    [
                        MenuItem("&New", 9),
                        MenuItem("&Open...", 10),
                        MenuItem("&Save", 1),
                        MenuItem("Save &As...", 2),
                        separator(),
                        MenuItem("Page Se&tup...", 32),
                        MenuItem("&Print", 14),
                        separator(),
                        MenuItem("E&xit", 28),
                    ],
                    0x0294,
                ),
                self._popup(
                    "&Edit",
                    [
                        MenuItem("&Undo\tCtrl+Z", 25, undo),
                        separator(),
                        MenuItem("Cu&t\tCtrl+X", 768, proto.UI_MENU_GRAYED),
                        MenuItem("&Copy\tCtrl+C", 769, proto.UI_MENU_GRAYED),
                        MenuItem("&Paste\tCtrl+V", 770),
                        MenuItem("De&lete\tDel", 771, proto.UI_MENU_GRAYED),
                        separator(),
                        MenuItem("Select &All", 7),
                        MenuItem("Time/&Date\tF5", 12),
                        separator(),
                        MenuItem(
                            "&Word Wrap", 27, proto.UI_MENU_CHECKED if wrap[0] else 0
                        ),
                    ],
                    0x0298,
                ),
                self._popup(
                    "&Search",
                    [MenuItem("&Find...", 3), MenuItem("Find &Next\tF3", 8)],
                    0x029C,
                ),
                self._popup(
                    "&Help",
                    [
                        MenuItem("&Help Topics", 5),
                        separator(),
                        MenuItem("&About Notepad", 11),
                    ],
                    0x02A0,
                ),
            ]

        def command(item_id: int) -> None:
            if item_id == 28:
                desk.close(top)
            elif item_id == 9:
                edit.text, top.text = "", "Untitled - Notepad"
            elif item_id == 12:
                edit.text += "20:01 11/05/98"
            elif item_id == 27:
                wrap[0] = not wrap[0]
            elif item_id == 11:
                about = self._dialog(top, "About Notepad")
                Window(
                    desk,
                    "Static",
                    "Microsoft (R) Notepad",
                    parent=about,
                    ctrl_id=0xFFFF,
                )
                Button(desk, "Button", "OK", parent=about, ctrl_id=1).on_click = (
                    lambda: desk.close(about)
                )

        top.menu = menu
        top.on_command = command
        top.on_close = lambda: self.end_process(pid)

    def _regedit(self, pid: int) -> None:
        desk = self.desk
        registry = self.registry
        top = Window(desk, "RegEdit_RegEdit", "Registry Editor", pid=pid)
        tree = TreeView(desk, top, 1)
        values = ListView(desk, top, 2)
        values.columns = [("Name", 150, 0), ("Data", 300, 0)]
        Window(desk, "msctls_statusbar32", "My Computer", parent=top, ctrl_id=3)
        shown: list[Key | None] = [None]

        def fill(item: TreeItem) -> None:
            key = item.data
            assert isinstance(key, Key)
            for sub in key.keys.values():
                child = tree.add(item, sub.name)
                child.data, child.fill = sub, fill
                child.may_have_children = bool(sub.keys)

        def show(key: Key | None) -> None:
            shown[0] = key
            rows = []
            if key is not None:
                default = key.values.get("")
                rows.append(["(Default)", data_text(default) or "(value not set)"])
                for name, value in sorted(key.values.items()):
                    if name:
                        rows.append([value[0], data_text(value)])
            values.fill(rows)

        def data_text(value: tuple[str, int, bytes] | None) -> str:
            if value is None:
                return ""
            _name, value_type, data = value
            if value_type == REG_SZ:
                return '"' + data.rstrip(b"\x00").decode(self.codec, "replace") + '"'
            if value_type == REG_DWORD and len(data) == 4:
                number = int.from_bytes(data, "little")
                return f"0x{number:08x} ({number})"
            return " ".join(f"{byte:02x}" for byte in data)

        root = tree.add(None, "My Computer")
        root.expanded = True
        for key in registry.roots.values():
            child = tree.add(root, key.name)
            child.data, child.fill, child.may_have_children = key, fill, True
        tree.on_select = lambda item: show(
            item.data if isinstance(item.data, Key) else None
        )

        def menu(init: bool) -> list[MenuItem]:
            row = values.selected()
            in_list = init and desk.focus == values.hwnd and bool(row)
            edit = [MenuItem("&Modify", 0x101), separator()] if in_list else []
            edit += [
                self._popup(
                    "&New",
                    [
                        MenuItem("&Key", 0x102),
                        separator(),
                        MenuItem("&String Value", 0x103),
                        MenuItem("&Binary Value", 0x104),
                        MenuItem("&DWORD Value", 0x105),
                    ],
                    664,
                ),
                separator(),
                MenuItem("&Delete\tDel", 0x106, 0 if in_list else proto.UI_MENU_GRAYED),
                MenuItem("&Rename", 0x107),
                MenuItem(item_id=0xFFFF, state=proto.UI_MENU_SEPARATOR),
                MenuItem("&Copy Key Name", 0x108),
                # The command id equals the handle of the submenu New.
                MenuItem("&Find...\tCtrl+F", 664),
            ]
            return [
                self._popup(
                    "&Registry",
                    [
                        MenuItem("&Import Registry File...", 0x110),
                        MenuItem("&Export Registry File...", 0x111),
                        separator(),
                        MenuItem("&Connect Network Registry...", 0x112),
                        MenuItem("&Disconnect...", 0x113, proto.UI_MENU_GRAYED),
                        separator(),
                        MenuItem("E&xit", 0x115),
                    ],
                    0x02B0,
                ),
                self._popup("&Edit", edit, 0x02B4),
                self._popup(
                    "&View",
                    [
                        MenuItem("Status &Bar", 0x120, proto.UI_MENU_CHECKED),
                        MenuItem("&Refresh\tF5", 0x122),
                    ],
                    0x02B8,
                ),
                self._popup(
                    "&Help", [MenuItem("&About Registry Editor", 0x131)], 0x02BC
                ),
            ]

        def modify() -> None:
            key = shown[0]
            row = values.selected()
            if key is None or not row or desk.focus != values.hwnd:
                return
            name = "" if row[0] == 0 else values.rows[row[0]][0]
            stored = key.values.get(name.upper())
            if stored is not None and stored[1] != REG_SZ:
                return
            text = "" if stored is None else data_text(stored)[1:-1]
            dialog = self._dialog(top, "Edit String")
            Window(desk, "Static", "Value &name:", parent=dialog, ctrl_id=0xFFFF)
            Edit(desk, "Edit", name or "(Default)", parent=dialog, ctrl_id=1000)
            Window(desk, "Static", "&Value data:", parent=dialog, ctrl_id=0xFFFF)
            data = Edit(desk, "Edit", text, parent=dialog, ctrl_id=1001)

            def accept() -> None:
                key.set(name, REG_SZ, data.text.encode(self.codec, "replace") + b"\x00")
                desk.close(dialog)
                show(key)

            Button(desk, "Button", "OK", parent=dialog, ctrl_id=1).on_click = accept
            Button(desk, "Button", "Cancel", parent=dialog, ctrl_id=2).on_click = (
                lambda: desk.close(dialog)
            )

        def command(item_id: int) -> None:
            if item_id == 0x101:
                modify()
            elif item_id == 0x115:
                desk.close(top)
            elif item_id == 0x122:
                show(shown[0])

        top.menu = menu
        top.on_command = command
        top.on_close = lambda: self.end_process(pid)
