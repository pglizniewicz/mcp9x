"""Window tools: the window tree, text, menus, window actions, raw window
messages, and the list view and tree view controls.

The control tools send the messages of comctl32 4.00 through UI_MESSAGES.
A message with a structure goes through the arena that all processes of
Windows 9x share, so these tools need CAP_WIN9X. An item of a tree view is
named by the labels on the way to it; its handle is a pointer in the
process of the control and is used only inside the call that read it.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from mcp.server.mcpserver import MCPServer

from . import controls, proto, uimsg
from .errors import GuestError
from .runtime import (
    CHANGES,
    DESTRUCTIVE,
    MESSAGE_TIMEOUT_MS,
    READ_ONLY,
    Bridge,
    Guest,
    Refusal,
    ToolFailure,
    in_range,
    message_timeout,
    number,
)
from .text import decode_text, encode_text

# Default limit of one message that can make a program work for a while
# (the expansion or the selection of a tree view item).
SLOW_MESSAGE_TIMEOUT_MS = 5000
# Most nodes that ui_find_window reads when it searches below the first level.
FIND_MAX_NODES = 5000
PATH_SEPARATOR = " > "
# Levels and windows that the search for the node of one window reads.
NODE_SEARCH_DEPTH = 8
NODE_SEARCH_NODES = 4000

_HWND_RULE = "`hwnd` is a window handle from ui_get_window_tree or ui_find_window. "
_TIMEOUT_RULE = (
    "`timeout_ms` limits one window message (1 to 30000); a program that does "
    "not answer in that time gives the error E_TIMEOUT. "
)
_WIN9X_RULE = "Works on Windows 9x only. "
_TREE_PATH_RULE = (
    "`path` names an item by the labels from a root item down to it, as text "
    "joined with ' > ' (for example 'My Computer > HKEY_CURRENT_USER > "
    "Software') or as a list of labels; labels are compared without case. "
)
_BAD_WINDOW = {
    proto.E_BAD_ARGS: (
        "hwnd is not a window: it may be closed. Read the handle again with "
        "ui_find_window."
    ),
    proto.E_TIMEOUT: "The window did not answer in time: its program is busy or hung.",
}
_RARE_FLAGS = ("hung", "text_cut", "minimized", "maximized", "more_children")
_STATE_NAMES = ("grayed", "disabled", "checked", "default", "owner_drawn")


def hwnd_arg(hwnd: int, what: str = "hwnd") -> int:
    return in_range(hwnd, 1, 0xFFFFFFFF, what)


def label_path(path: str | Sequence[str] | None, what: str = "path") -> list[str]:
    """The labels of a path given as 'A > B' or as a list."""
    if path is None:
        return []
    if isinstance(path, str):
        return [part.strip() for part in path.split(">") if part.strip()]
    labels = [str(part).strip() for part in path]
    if any(not label for label in labels):
        raise Refusal(f"{what} has an empty label.")
    return labels


def same_text(left: str, right: str) -> bool:
    return left.strip().casefold() == right.strip().casefold()


def node_view(node: dict[str, object], details: bool) -> dict[str, object]:
    """A node of the window tree as a tool returns it."""
    view = {
        key: node[key]
        for key in (
            "hwnd",
            "parent",
            "depth",
            "class",
            "text",
            "id",
            "pid",
            "rect",
            "visible",
            "enabled",
        )
    }
    for key in _RARE_FLAGS:
        if node[key]:
            view[key] = True
    if details:
        for key in ("tid", "style", "exstyle"):
            view[key] = node[key]
    return view


async def window_tree(
    guest: Guest,
    root: int,
    max_depth: int,
    flags: int,
    max_nodes: int,
    max_text: int,
    timeout_ms: int,
    class_filter: str = "",
    text_filter: str = "",
) -> tuple[list[dict[str, object]], bool]:
    payload = uimsg.pack_window_tree(
        root,
        max_depth,
        flags,
        max_nodes,
        max_text,
        timeout_ms,
        class_filter,
        text_filter,
        guest.codec,
    )
    # Each hung thread costs one message timeout.
    answer = await guest.request(
        proto.UI_WINDOW_TREE, payload, timeout_ms=guest.deadline(4 * timeout_ms)
    )
    return uimsg.parse_window_tree(answer, guest.codec)


async def find_window_node(
    guest: Guest, hwnd: int, timeout_ms: int
) -> tuple[dict[str, object] | None, dict[str, object] | None]:
    """The node of one window in the window tree, and the node of its parent.

    The daemon has no request for one window, so the whole tree is read,
    without the window texts, `NODE_SEARCH_DEPTH` levels deep. Both values
    are None when the window is not among the nodes that were read; the
    parent is None for a top-level window.
    """
    nodes, _ = await window_tree(
        guest,
        0,
        NODE_SEARCH_DEPTH,
        proto.UI_TREE_NO_TEXT,
        NODE_SEARCH_NODES,
        0,
        timeout_ms,
    )
    by_hwnd = {node["hwnd"]: node for node in nodes}
    node = by_hwnd.get(hwnd)
    if node is None:
        return None, None
    return node, by_hwnd.get(node["parent"])


def menu_item_view(item: dict[str, object]) -> dict[str, object]:
    """A menu item as a tool returns it."""
    view: dict[str, object] = {"depth": item["depth"], "position": item["position"]}
    if item["separator"]:
        view["kind"] = "separator"
        return view
    trail = item["path"]
    assert isinstance(trail, list)
    view["kind"] = "submenu" if item["submenu"] else "command"
    view["path"] = PATH_SEPARATOR.join(trail)
    view["text"] = item["text"]
    if item["accelerator"]:
        view["accelerator"] = item["accelerator"]
    if not item["submenu"]:
        # The id of a submenu item is a menu handle, not a command.
        view["id"] = item["id"]
    state = [name for name in _STATE_NAMES if item[name]]
    if state:
        view["state"] = state
    return view


async def read_menu(
    guest: Guest,
    hwnd: int,
    system_menu: bool,
    init: bool,
    max_depth: int,
    timeout_ms: int,
) -> tuple[int, list[dict[str, object]]]:
    payload = uimsg.pack_get_menu(
        hwnd, 1 if system_menu else 0, init, max_depth, timeout_ms
    )
    answer = await guest.request(
        proto.UI_GET_MENU, payload, timeout_ms=guest.deadline(4 * timeout_ms)
    )
    return uimsg.parse_get_menu(answer, guest.codec)


_FOCUS_HINT = (
    "A menu can depend on the keyboard focus: a program may show a command "
    "only while the control that it works on has the focus. Give the focus to "
    "that control (ui_listview_select, ui_treeview_select or ui_window_action "
    "with the action focus) and call again."
)


def find_menu_command(
    items: list[dict[str, object]], labels: list[str], hwnd: int
) -> dict[str, object]:
    """The command item at the end of a label path, or a ToolFailure."""
    if not items:
        raise ToolFailure(
            f"The menu bar of window {hwnd} has no items, so the path "
            f"{PATH_SEPARATOR.join(labels)!r} cannot be found. Some programs draw "
            "their menu as a toolbar (the Explorer of Windows 98 does): such a "
            "menu is not a window menu."
        )
    item, matched, present = uimsg.match_menu_path(items, labels)
    if item is None:
        where = PATH_SEPARATOR.join(labels[:matched]) or "the menu bar"
        raise ToolFailure(
            f"The menu of window {hwnd} has no item {labels[matched]!r} under "
            f"{where}. Items there: {', '.join(present) or 'none'}. {_FOCUS_HINT}"
        )
    if item["submenu"]:
        raise ToolFailure(
            f"{PATH_SEPARATOR.join(labels)!r} is a submenu, not a command. Name "
            "an item below it; ui_get_menu lists them."
        )
    return item


async def listview_shape(
    guest: Guest, hwnd: int, timeout_ms: int
) -> tuple[int, int, int]:
    """Item count, selected count and column count of a list view.

    The columns are counted by the SysHeader32 child of the control: the
    message that returns the header came with a later comctl32. A list
    view without a header has one column, the item text.
    """
    nodes, _ = await window_tree(
        guest, hwnd, 0, proto.UI_TREE_NO_TEXT, 16, 0, timeout_ms, "SysHeader32"
    )
    entries = [controls.lv_item_count(hwnd), controls.lv_selected_count(hwnd)]
    if nodes:
        header = nodes[0]["hwnd"]
        assert isinstance(header, int)
        entries.append(controls.header_item_count(header))
    results = await guest.messages(entries, timeout_ms=timeout_ms)
    columns = results[2][0] if nodes else 0
    return results[0][0], results[1][0], columns


class TreeWalk:
    """Reads a tree view through its messages, inside one tool call."""

    def __init__(self, guest: Guest, hwnd: int, timeout_ms: int) -> None:
        self.guest = guest
        self.hwnd = hwnd
        self.timeout_ms = timeout_ms
        self.requests = 0

    async def send(self, entries: list[bytes], *, changes: bool = False) -> list[int]:
        self.requests += 1
        results = await self.guest.messages(
            entries, timeout_ms=self.timeout_ms, changes=changes
        )
        return [result for result, _out in results]

    async def first_root(self) -> int:
        return (
            await self.send([controls.tv_next_item(self.hwnd, controls.TVGN_ROOT)])
        )[0]

    async def first_child(self, item: int) -> int:
        entry = controls.tv_next_item(self.hwnd, controls.TVGN_CHILD, item)
        return (await self.send([entry]))[0]

    async def read(self, item: int) -> tuple[dict[str, Any], int, int]:
        """Returns the item, its next sibling and its first child."""
        self.requests += 1
        results = await self.guest.messages(
            [
                controls.tv_item(self.hwnd, item),
                controls.tv_next_item(self.hwnd, controls.TVGN_NEXT, item),
                controls.tv_next_item(self.hwnd, controls.TVGN_CHILD, item),
            ],
            timeout_ms=self.timeout_ms,
        )
        info = controls.parse_tv_item(results[0][0], results[0][1], self.guest.codec)
        if info is None:
            raise ToolFailure(
                f"The tree view {self.hwnd} did not return an item that it had "
                "listed: its content changed during the call. Call again."
            )
        return info, results[1][0], results[2][0]

    async def siblings(
        self, first: int, limit: int
    ) -> list[tuple[int, dict[str, Any], int]]:
        """The items of one level from `first` on: (handle, item, first child)."""
        found = []
        item = first
        while item and len(found) < limit:
            info, following, child = await self.read(item)
            found.append((item, info, child))
            item = following
        return found

    async def find(
        self, labels: list[str], *, expand: bool
    ) -> tuple[int, dict[str, Any]]:
        """The item at the end of a label path.

        With `expand` each item on the way is expanded, which makes a
        program that fills its tree on demand add the children. Without
        it only children that the control has already are found.
        """
        level = await self.first_root()
        for depth, wanted in enumerate(labels):
            items = await self.siblings(level, 100000)
            hit = next(
                (entry for entry in items if same_text(entry[1]["text"], wanted)), None
            )
            where = PATH_SEPARATOR.join(labels[:depth]) or "the top level"
            if hit is None:
                present = ", ".join(entry[1]["text"] for entry in items[:40]) or "none"
                raise ToolFailure(
                    f"The tree view {self.hwnd} has no item {wanted!r} under "
                    f"{where}. Items there: {present}."
                )
            handle, info, child = hit
            if depth == len(labels) - 1:
                return handle, info
            if expand:
                await self.send([controls.tv_expand(self.hwnd, handle)], changes=True)
                child = await self.first_child(handle)
            if not child:
                raise ToolFailure(
                    f"The item {PATH_SEPARATOR.join(labels[: depth + 1])!r} of the "
                    f"tree view {self.hwnd} has no children"
                    + (
                        "."
                        if expand
                        else " in the control. A program may add them only when "
                        "the item is expanded: call ui_treeview_expand first."
                    )
                )
            level = child
        raise Refusal("path is empty.")


def register(server: MCPServer, bridge: Bridge) -> None:
    """Adds the window tools to the server."""

    def ui_change(
        tool: str, arguments: dict[str, object], body: Any, **options: Any
    ) -> Any:
        """Runs a tool that changes a window; it needs the class general."""
        options.setdefault("hints", _BAD_WINDOW)
        options.setdefault("caps", proto.CAP_UI)
        return bridge.run(
            tool, arguments, body, changes=True, write_class=proto.W_GENERAL, **options
        )

    @server.tool(
        description=(
            "List windows of the guest as a tree. `root` 0 lists the top-level "
            "windows, another handle the children of that window. `max_depth` is "
            "the number of levels below the first one (0 = the first level "
            "only). Each window has hwnd, parent, depth, class, text, id (the "
            "control id of a child window), pid, rect (left, top, right, bottom "
            "on the screen), visible and enabled; hung, text_cut, minimized, "
            "maximized and more_children (children below max_depth exist) appear "
            "when true. `visible_only` leaves hidden windows out. `details` adds "
            "tid, style and exstyle. `truncated` is true when `max_nodes` ended "
            "the list. " + _TIMEOUT_RULE
        ),
        annotations=READ_ONLY,
    )
    async def ui_get_window_tree(
        root: int = 0,
        max_depth: int = 0,
        visible_only: bool = True,
        max_nodes: int = 300,
        max_text: int = 128,
        details: bool = False,
        timeout_ms: int = MESSAGE_TIMEOUT_MS,
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            in_range(root, 0, 0xFFFFFFFF, "root")
            in_range(max_depth, 0, 64, "max_depth")
            in_range(max_nodes, 1, 20000, "max_nodes")
            in_range(max_text, 1, 65535, "max_text")
            flags = proto.UI_TREE_VISIBLE_ONLY if visible_only else 0
            nodes, truncated = await window_tree(
                guest,
                root,
                max_depth,
                flags,
                max_nodes,
                max_text,
                message_timeout(timeout_ms),
            )
            return {
                "root": root,
                "count": len(nodes),
                "truncated": truncated,
                "windows": [node_view(node, details) for node in nodes],
            }

        arguments = {
            "root": root,
            "max_depth": max_depth,
            "visible_only": visible_only,
            "max_nodes": max_nodes,
            "max_text": max_text,
            "details": details,
            "timeout_ms": timeout_ms,
        }
        return await bridge.run(
            "ui_get_window_tree", arguments, body, caps=proto.CAP_UI, hints=_BAD_WINDOW
        )

    @server.tool(
        description=(
            "Find windows of the guest by class and text. `class_name` must "
            "equal the window class and `text` must be a part of the window "
            "text, both without case; give one or both. `root` 0 searches the "
            "top-level windows, another handle the windows below that window. "
            "`max_depth` 0 searches the first level only; a larger value also "
            "that many levels below it (use it to find a control inside a "
            "window). Returns the windows as ui_get_window_tree does. " + _TIMEOUT_RULE
        ),
        annotations=READ_ONLY,
    )
    async def ui_find_window(
        class_name: str = "",
        text: str = "",
        root: int = 0,
        max_depth: int = 0,
        visible_only: bool = False,
        timeout_ms: int = MESSAGE_TIMEOUT_MS,
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            if not class_name and not text:
                raise Refusal("Give class_name, text or both.")
            in_range(root, 0, 0xFFFFFFFF, "root")
            in_range(max_depth, 0, 64, "max_depth")
            flags = proto.UI_TREE_VISIBLE_ONLY if visible_only else 0
            limit = message_timeout(timeout_ms)
            if max_depth == 0:
                # The daemon compares the first level itself.
                nodes, truncated = await window_tree(
                    guest, root, 0, flags, FIND_MAX_NODES, 256, limit, class_name, text
                )
            else:
                nodes, truncated = await window_tree(
                    guest, root, max_depth, flags, FIND_MAX_NODES, 256, limit
                )
                nodes = [
                    node
                    for node in nodes
                    if (not class_name or same_text(str(node["class"]), class_name))
                    and (not text or text.casefold() in str(node["text"]).casefold())
                ]
            result: dict[str, Any] = {
                "count": len(nodes),
                "windows": [node_view(node, False) for node in nodes],
            }
            if truncated:
                result["truncated"] = True
            return result

        arguments = {
            "class_name": class_name,
            "text": text,
            "root": root,
            "max_depth": max_depth,
            "visible_only": visible_only,
            "timeout_ms": timeout_ms,
        }
        return await bridge.run(
            "ui_find_window", arguments, body, caps=proto.CAP_UI, hints=_BAD_WINDOW
        )

    @server.tool(
        description=(
            "Read the text of a window or a control of the guest: the title of a "
            "window, the content of an edit control, the label of a button. "
            + _HWND_RULE
            + "`max_bytes` is the most bytes to read (default 65536, "
            "at most 1048576); `length` is the full length and `truncated` tells "
            "whether text is missing. `split_lines` true adds `lines`, the text "
            "split at its line ends. " + _TIMEOUT_RULE
        ),
        annotations=READ_ONLY,
    )
    async def ui_get_text(
        hwnd: int,
        max_bytes: int = 65536,
        split_lines: bool = False,
        timeout_ms: int = MESSAGE_TIMEOUT_MS,
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            in_range(max_bytes, 1, 0x100000, "max_bytes")
            limit = message_timeout(timeout_ms)
            payload = uimsg.pack_get_text(hwnd_arg(hwnd), limit, max_bytes)
            answer = await guest.request(
                proto.UI_GET_TEXT, payload, timeout_ms=guest.deadline(2 * limit)
            )
            length, data = uimsg.parse_get_text(answer)
            text = decode_text(data, guest.codec)
            result: dict[str, Any] = {
                "hwnd": hwnd,
                "length": length,
                "truncated": length > len(data),
                "text": text,
            }
            if split_lines:
                result["lines"] = text.splitlines()
            return result

        arguments = {
            "hwnd": hwnd,
            "max_bytes": max_bytes,
            "split_lines": split_lines,
            "timeout_ms": timeout_ms,
        }
        return await bridge.run(
            "ui_get_text", arguments, body, caps=proto.CAP_UI, hints=_BAD_WINDOW
        )

    @server.tool(
        description=(
            "Replace the text of a window or a control of the guest (WM_SETTEXT): "
            "the content of an edit control, the title of a window. "
            + _HWND_RULE
            + "The text is sent in the ANSI code page of the guest; lines of an "
            "edit control end with CR LF. The program is not told that a user "
            "typed: a dialog that reacts to typing may need ui_click or a menu "
            "command afterwards. " + _TIMEOUT_RULE + "Needs the write class "
            "general."
        ),
        annotations=DESTRUCTIVE,
    )
    async def ui_set_text(
        hwnd: int, text: str, timeout_ms: int = MESSAGE_TIMEOUT_MS
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            limit = message_timeout(timeout_ms)
            data = encode_text(text, guest.codec)
            if b"\x00" in data:
                raise Refusal(
                    "text has a zero byte; the window would get its start only."
                )
            if len(data) + 12 > guest.max_payload:
                raise Refusal(
                    f"The text of {len(data)} bytes does not fit one request "
                    f"(frame cap {guest.max_payload} bytes)."
                )
            payload = uimsg.pack_set_text(hwnd_arg(hwnd), limit, data)
            answer = await guest.request(
                proto.UI_SET_TEXT,
                payload,
                timeout_ms=guest.deadline(limit),
                changes=True,
            )
            return {"hwnd": hwnd, "bytes": len(data), "result": uimsg.parse_u32(answer)}

        arguments = {"hwnd": hwnd, "text": text, "timeout_ms": timeout_ms}
        return await ui_change("ui_set_text", arguments, body)

    @server.tool(
        description=(
            "Read the menu of a window of the guest: the menu bar, or with "
            "`system_menu` true the system menu. " + _HWND_RULE + "Each item has "
            "depth, position and kind (command, submenu or separator); a command "
            "or submenu has path (its labels from the menu bar down, joined with "
            "' > ', without the & of the mnemonic), text (as stored), "
            "accelerator and state (grayed, disabled, checked, default, "
            "owner_drawn); a command has the id that ui_invoke_menu takes. "
            "`init` true (the default) first sends the window the messages that "
            "it gets when a user opens the menu, so that the program updates the "
            "items; some programs build a menu only then. The items can depend "
            "on which control has the keyboard focus. " + _TIMEOUT_RULE
        ),
        annotations=READ_ONLY,
    )
    async def ui_get_menu(
        hwnd: int,
        system_menu: bool = False,
        init: bool = True,
        max_depth: int = 8,
        timeout_ms: int = MESSAGE_TIMEOUT_MS,
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            in_range(max_depth, 0, 16, "max_depth")
            hmenu, items = await read_menu(
                guest,
                hwnd_arg(hwnd),
                system_menu,
                init,
                max_depth,
                message_timeout(timeout_ms),
            )
            result: dict[str, Any] = {
                "hwnd": hwnd,
                "hmenu": hmenu,
                "count": len(items),
                "items": [menu_item_view(item) for item in items],
            }
            if not items:
                result["note"] = (
                    "The menu has no items. Some programs draw their menu as a "
                    "toolbar (the Explorer of Windows 98 does)."
                )
            return result

        arguments = {
            "hwnd": hwnd,
            "system_menu": system_menu,
            "init": init,
            "max_depth": max_depth,
            "timeout_ms": timeout_ms,
        }
        hints = dict(_BAD_WINDOW)
        hints[proto.E_BAD_ARGS] = (
            "hwnd is not a window, or the window has no such menu (a child "
            "window and a dialog have no menu bar)."
        )
        return await bridge.run(
            "ui_get_menu", arguments, body, caps=proto.CAP_UI, hints=hints
        )

    @server.tool(
        description=(
            "Run a menu command of a window of the guest, without opening the "
            "menu on the screen. " + _HWND_RULE + "Name the command by `path`, "
            "the labels from the menu bar down, as text joined with ' > ' (for "
            "example 'File > Save As...') or as a list of labels; a label is "
            "compared without case, without the & of the mnemonic, without the "
            "accelerator and without the dots at its end. Or name it by `id` "
            "from ui_get_menu. `system_menu` true uses the system menu. A "
            "command that is grayed or disabled is not run unless `force` is "
            "true; `posted` tells whether it was sent. The command is posted: it "
            "runs after the call returns, and a dialog that it opens appears "
            "later as a new top-level window. A path that is missing may need "
            "the keyboard focus on another control first: a program can show a "
            "command only while the control that it works on has the focus "
            "(the Registry Editor shows Edit > Modify only while its value list "
            "has it). Needs the write class general."
        ),
        annotations=DESTRUCTIVE,
    )
    async def ui_invoke_menu(
        hwnd: int,
        path: str | list[str] | None = None,
        id: int | None = None,
        system_menu: bool = False,
        force: bool = False,
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            labels = label_path(path)
            if bool(labels) == (id is not None):
                raise Refusal("Give either path or id.")
            hwnd_arg(hwnd)
            result: dict[str, Any] = {"hwnd": hwnd}
            if labels:
                _hmenu, items = await read_menu(
                    guest, hwnd, system_menu, True, 16, MESSAGE_TIMEOUT_MS
                )
                item = find_menu_command(items, labels, hwnd)
                item_id = item["id"]
                assert isinstance(item_id, int)
                trail = item["path"]
                assert isinstance(trail, list)
                result["path"] = PATH_SEPARATOR.join(trail)
            else:
                assert id is not None
                item_id = in_range(id, 0, 0xFFFFFFFF, "id")
            payload = uimsg.pack_invoke_menu(
                hwnd, item_id, 1 if system_menu else 0, force
            )
            answer = await guest.request(
                proto.UI_INVOKE_MENU,
                payload,
                timeout_ms=guest.deadline(4 * MESSAGE_TIMEOUT_MS),
                changes=True,
            )
            posted, state = uimsg.parse_invoke_menu(answer)
            result.update(
                id=item_id, posted=posted, state=uimsg.menu_state_names(state)
            )
            if not posted:
                result["note"] = (
                    "The command is grayed or disabled and was not sent. force "
                    "true sends it anyway."
                )
            return result

        arguments = {
            "hwnd": hwnd,
            "path": path,
            "id": id,
            "system_menu": system_menu,
            "force": force,
        }
        hints = dict(_BAD_WINDOW)
        hints[proto.E_BAD_ARGS] = (
            "hwnd is not a window, the window has no such menu, or the menu has "
            "no command with this id. " + _FOCUS_HINT
        )
        return await ui_change("ui_invoke_menu", arguments, body, hints=hints)

    @server.tool(
        description=(
            "Act on a window of the guest. " + _HWND_RULE + "`action`: "
            "foreground (make a top-level window the foreground window and "
            "restore it when it is minimized), restore, minimize, maximize, "
            "close (post WM_CLOSE, as the close button does: the program may "
            "ask to save changes in a new dialog), focus (give the keyboard "
            "focus to a window, most often a control; it does not bring the "
            "top-level window to the foreground; a hidden or disabled window "
            "gives E_BAD_ARGS). Needs the write class general."
        ),
        annotations=DESTRUCTIVE,
    )
    async def ui_window_action(hwnd: int, action: str) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            actions = dict(uimsg.ACTIONS, focus=proto.UI_ACT_FOCUS)
            if action not in actions:
                raise Refusal(f"action must be one of {', '.join(actions)}.")
            payload = uimsg.pack_window_action(hwnd_arg(hwnd), actions[action])
            await guest.request(
                proto.UI_WINDOW_ACTION,
                payload,
                timeout_ms=guest.deadline(MESSAGE_TIMEOUT_MS),
                changes=True,
            )
            return {"hwnd": hwnd, "action": action, "ok": True}

        hints = dict(_BAD_WINDOW)
        hints[proto.E_BAD_ARGS] = (
            "hwnd is not a window, or with the action focus the window did not "
            "take the focus (it is hidden or disabled)."
        )
        hints[proto.E_WIN32] = (
            "Windows refused the action. With the action foreground this means "
            "that Windows did not let the daemon change the foreground window."
        )
        return await ui_change(
            "ui_window_action", {"hwnd": hwnd, "action": action}, body, hints=hints
        )

    @server.tool(
        description=(
            "Click a button control of the guest: a push button, a check box or "
            "a radio button. " + _HWND_RULE + "The click is posted (BM_CLICK): "
            "it runs after the call returns, so a dialog that the button closes "
            "or opens changes a moment later. Needs the write class general."
        ),
        annotations=DESTRUCTIVE,
    )
    async def ui_click(hwnd: int) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            results = await guest.messages(
                [controls.button_click(hwnd_arg(hwnd))], changes=True
            )
            return {"hwnd": hwnd, "posted": bool(results[0][0])}

        return await ui_change("ui_click", {"hwnd": hwnd}, body)

    @server.tool(
        description=(
            "Send or post one window message to a window of the guest, for a "
            "control or a program that no other tool covers. "
            + _HWND_RULE
            + "`msg`, `wparam` and `lparam` are numbers, or text such as "
            "'0x0111'. `mode` send waits for the result; post queues the message "
            "and returns at once. For a message whose lParam is a pointer give "
            "`buffer_size` above 0: the daemon passes the address of a zeroed "
            "buffer of that size as lParam (lparam is not used), after it copied "
            "`buffer_hex` to its start and stored, for each [at, to] of "
            "`pointers`, the address of offset `to` in the 4 bytes at offset "
            "`at`. `out_length` bytes from `out_offset` come back as `out_hex`. "
            "The buffer is private memory of the daemon, which is right only "
            "for the messages below WM_USER (0x0400) that Windows copies "
            "between processes, such as WM_GETTEXT. `shared` true uses a buffer "
            "that every process of Windows 9x sees at one address: the messages "
            "of the common controls (0x1000 and above) need it, and it exists "
            "on Windows 9x only. A wrong message or structure can crash the "
            "target program. " + _TIMEOUT_RULE + "Needs the write class general."
        ),
        annotations=DESTRUCTIVE,
    )
    async def ui_send_message(
        hwnd: int,
        msg: int | str,
        wparam: int | str = 0,
        lparam: int | str = 0,
        mode: str = "send",
        buffer_size: int = 0,
        buffer_hex: str = "",
        pointers: list[list[int]] | None = None,
        out_offset: int = 0,
        out_length: int = 0,
        shared: bool = False,
        timeout_ms: int = MESSAGE_TIMEOUT_MS,
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            message = in_range(number(msg, "msg"), 0, 0xFFFFFFFF, "msg")
            first = in_range(
                number(wparam, "wparam"), -0x80000000, 0xFFFFFFFF, "wparam"
            )
            second = in_range(
                number(lparam, "lparam"), -0x80000000, 0xFFFFFFFF, "lparam"
            )
            limit = message_timeout(timeout_ms)
            hwnd_arg(hwnd)
            if mode not in ("send", "post"):
                raise Refusal("mode must be send or post.")
            win9x = guest.session.has_cap(proto.CAP_WIN9X)
            if message in controls.REFUSED_ON_WIN9X and win9x:
                raise Refusal(f"{controls.REFUSED_ON_WIN9X[message]}.")
            note = None
            if buffer_size:
                in_range(buffer_size, 1, proto.UI_MSG_ARENA_SIZE, "buffer_size")
                if mode != "send" or second:
                    raise Refusal(
                        "A message with a buffer is sent, and lparam stays 0."
                    )
                try:
                    data = bytes.fromhex(buffer_hex)
                except ValueError:
                    raise Refusal("buffer_hex is not hexadecimal text.") from None
                fixups = [
                    (pair[0], pair[1]) for pair in pointers or [] if len(pair) == 2
                ]
                if len(fixups) != len(pointers or []):
                    raise Refusal("Each entry of pointers is a pair [at, to].")
                if shared:
                    guest.require(proto.CAP_WIN9X)
                elif message >= controls.WM_USER:
                    raise Refusal(
                        "A private buffer fits only messages below WM_USER "
                        "(0x0400): the control would use the address in its own "
                        "process. Pass shared true (Windows 9x only)."
                    )
                elif message not in controls.PRIVATE_BUFFER_VERIFIED:
                    note = (
                        "This message was not checked with a private buffer on "
                        "Windows 9x; a wrong result may be memory of the daemon."
                    )
                entry = uimsg.msg_buffer(
                    hwnd,
                    message,
                    first,
                    buffer_size,
                    data,
                    fixups,
                    (out_offset, out_length),
                    shared=shared,
                )
            elif buffer_hex or pointers or out_length or shared:
                raise Refusal("buffer_size is 0: the buffer arguments have no effect.")
            elif mode == "post":
                entry = uimsg.msg_post(hwnd, message, first, second)
            else:
                entry = uimsg.msg_send(hwnd, message, first, second)
            results = await guest.messages([entry], timeout_ms=limit, changes=True)
            value, out = results[0]
            result: dict[str, Any] = {"hwnd": hwnd, "msg": message, "result": value}
            if mode == "post":
                result["posted"] = bool(value)
            if buffer_size:
                result["out_hex"] = out.hex()
            if note:
                result["note"] = note
            return result

        arguments = {
            "hwnd": hwnd,
            "msg": msg,
            "wparam": wparam,
            "lparam": lparam,
            "mode": mode,
            "buffer_size": buffer_size,
            "buffer_hex": buffer_hex,
            "pointers": pointers,
            "out_offset": out_offset,
            "out_length": out_length,
            "shared": shared,
            "timeout_ms": timeout_ms,
        }
        return await ui_change("ui_send_message", arguments, body)

    # -- list view -------------------------------------------------------

    @server.tool(
        description=(
            "Read a list view control (class SysListView32) of the guest: its "
            "columns and rows. " + _HWND_RULE + "Returns item_count, "
            "selected_count, columns (text and width; empty when the control "
            "has no header) and rows from index `first` on, at most `count`: "
            "each row has index, cells (one text per column), selected and "
            "focused. `more` is true when rows follow. A program may show "
            "display names here that differ from file names (the Explorer hides "
            "extensions and hidden files). " + _WIN9X_RULE + _TIMEOUT_RULE
        ),
        annotations=READ_ONLY,
    )
    async def ui_listview_get(
        hwnd: int, first: int = 0, count: int = 100, timeout_ms: int = 2000
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            limit = message_timeout(timeout_ms)
            in_range(first, 0, 0x7FFFFFFF, "first")
            in_range(count, 1, 5000, "count")
            items, selected, column_count = await listview_shape(
                guest, hwnd_arg(hwnd), limit
            )
            cells = max(column_count, 1)
            last = min(first + count, items)
            entries = [
                controls.lv_column(hwnd, column) for column in range(column_count)
            ]
            for index in range(first, last):
                entries.append(controls.lv_item_state(hwnd, index))
                entries += [
                    controls.lv_item_text(hwnd, index, sub) for sub in range(cells)
                ]
            results = await guest.messages(entries, timeout_ms=limit) if entries else []
            columns = [
                controls.parse_lv_column(out, guest.codec)
                for result, out in results[:column_count]
                if result
            ]
            rows = []
            at = column_count
            for index in range(first, last):
                state = results[at][0]
                texts = [
                    controls.parse_lv_item_text(out, guest.codec)
                    for _result, out in results[at + 1 : at + 1 + cells]
                ]
                at += 1 + cells
                row: dict[str, Any] = {
                    "index": index,
                    "cells": [text for text, _ok in texts],
                    "selected": bool(state & controls.LVIS_SELECTED),
                    "focused": bool(state & controls.LVIS_FOCUSED),
                }
                if not all(ok for _text, ok in texts):
                    # The control kept the text in its own memory.
                    row["text_ok"] = False
                rows.append(row)
            return {
                "hwnd": hwnd,
                "item_count": items,
                "selected_count": selected,
                "columns": columns,
                "first": first,
                "rows": rows,
                "more": last < items,
            }

        arguments = {
            "hwnd": hwnd,
            "first": first,
            "count": count,
            "timeout_ms": timeout_ms,
        }
        return await bridge.run(
            "ui_listview_get",
            arguments,
            body,
            caps=proto.CAP_UI | proto.CAP_WIN9X,
            hints=_BAD_WINDOW,
        )

    @server.tool(
        description=(
            "Select a row of a list view control (class SysListView32) of the "
            "guest. " + _HWND_RULE + "Name the row by `index` (from "
            "ui_listview_get) or by `text`, the text of its first column, "
            "compared without case. The row becomes the selected and focused "
            "row and is scrolled into view; `add` true keeps the rows that are "
            "selected already. `focus` true (the default) also gives the "
            "keyboard focus to the control, as a click of a user does: menu "
            "commands of the program then apply to the row. "
            + _WIN9X_RULE
            + _TIMEOUT_RULE
            + "Needs the write class general."
        ),
        annotations=CHANGES,
    )
    async def ui_listview_select(
        hwnd: int,
        index: int | None = None,
        text: str | None = None,
        add: bool = False,
        focus: bool = True,
        timeout_ms: int = 2000,
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            limit = message_timeout(timeout_ms)
            hwnd_arg(hwnd)
            if (index is None) == (text is None):
                raise Refusal("Give either index or text.")
            count = (
                await guest.messages([controls.lv_item_count(hwnd)], timeout_ms=limit)
            )[0][0]
            row = index
            if text is not None:
                entries = [
                    controls.lv_item_text(hwnd, item, 0) for item in range(count)
                ]
                results = (
                    await guest.messages(entries, timeout_ms=limit) if entries else []
                )
                names = [
                    controls.parse_lv_item_text(out, guest.codec)[0]
                    for _r, out in results
                ]
                row = next(
                    (item for item, name in enumerate(names) if same_text(name, text)),
                    None,
                )
                if row is None:
                    shown = ", ".join(names[:40]) or "none"
                    raise ToolFailure(
                        f"The list view {hwnd} has no row {text!r}. Rows: {shown}."
                    )
            assert row is not None
            if not 0 <= row < count:
                raise ToolFailure(
                    f"The list view {hwnd} has {count} rows; no row {row}."
                )
            both = controls.LVIS_SELECTED | controls.LVIS_FOCUSED
            entries = []
            if not add:
                entries.append(
                    controls.lv_set_item_state(hwnd, controls.ALL_ITEMS, 0, both)
                )
            entries += [
                controls.lv_set_item_state(hwnd, row, both, both),
                controls.lv_ensure_visible(hwnd, row),
                controls.lv_item_state(hwnd, row),
                controls.lv_selected_count(hwnd),
            ]
            results = await guest.messages(entries, timeout_ms=limit, changes=True)
            if not results[-2][0] & controls.LVIS_SELECTED:
                raise ToolFailure(f"The list view {hwnd} did not select row {row}.")
            result: dict[str, Any] = {
                "hwnd": hwnd,
                "index": row,
                "selected_count": results[-1][0],
            }
            if focus:
                result.update(await give_focus(guest, hwnd))
            return result

        arguments = {
            "hwnd": hwnd,
            "index": index,
            "text": text,
            "add": add,
            "focus": focus,
            "timeout_ms": timeout_ms,
        }
        return await ui_change(
            "ui_listview_select", arguments, body, caps=proto.CAP_UI | proto.CAP_WIN9X
        )

    async def give_focus(guest: Guest, hwnd: int) -> dict[str, Any]:
        """Gives the keyboard focus to a control; reports a refusal."""
        payload = uimsg.pack_window_action(hwnd, proto.UI_ACT_FOCUS)
        try:
            await guest.request(
                proto.UI_WINDOW_ACTION,
                payload,
                timeout_ms=guest.deadline(MESSAGE_TIMEOUT_MS),
                changes=True,
            )
        except GuestError as exc:
            return {"focused": False, "focus_error": exc.status_name}
        return {"focused": True}

    # -- tree view -------------------------------------------------------

    @server.tool(
        description=(
            "Read a tree view control (class SysTreeView32) of the guest. "
            + _HWND_RULE
            + "Lists the root items, or with `path` the children of "
            "that item, and below each expanded item its children, down to "
            "`max_depth` levels below the first listed one. "
            + _TREE_PATH_RULE
            + "Each item has path, text, depth, has_children, expanded and "
            "selected. The tool expands nothing: a program that fills its tree "
            "on demand (the Registry Editor, the Explorer) has the children of "
            "an item only after ui_treeview_expand. `count` is the number of "
            "items that the control holds; `truncated` is true when `max_items` "
            "ended the list. " + _WIN9X_RULE + _TIMEOUT_RULE
        ),
        annotations=READ_ONLY,
    )
    async def ui_treeview_get(
        hwnd: int,
        path: str | list[str] | None = None,
        max_depth: int = 1,
        max_items: int = 200,
        timeout_ms: int = 2000,
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            in_range(max_depth, 0, 32, "max_depth")
            in_range(max_items, 1, 5000, "max_items")
            walk = TreeWalk(guest, hwnd_arg(hwnd), message_timeout(timeout_ms))
            labels = label_path(path)
            total = (await walk.send([controls.tv_count(hwnd)]))[0]
            prefix: list[str] = []
            if labels:
                handle, info = await walk.find(labels, expand=False)
                prefix = [*labels[:-1], info["text"]]
                level = await walk.first_child(handle)
            else:
                level = await walk.first_root()
            items: list[dict[str, Any]] = []
            truncated = False

            async def collect(first: int, trail: list[str], depth: int) -> None:
                nonlocal truncated
                entries = await walk.siblings(first, max_items - len(items) + 1)
                for _handle, info, child in entries:
                    if len(items) >= max_items:
                        truncated = True
                        return
                    here = [*trail, info["text"]]
                    item = {"path": PATH_SEPARATOR.join(here), "depth": depth, **info}
                    if item.pop("text_ok"):
                        items.append(item)
                    else:
                        items.append({**item, "text_ok": False})
                    if info["expanded"] and child and depth < max_depth:
                        await collect(child, here, depth + 1)

            if level:
                await collect(level, prefix, 0)
            return {
                "hwnd": hwnd,
                "count": total,
                "start": PATH_SEPARATOR.join(prefix),
                "items": items,
                "truncated": truncated,
            }

        arguments = {
            "hwnd": hwnd,
            "path": path,
            "max_depth": max_depth,
            "max_items": max_items,
            "timeout_ms": timeout_ms,
        }
        return await bridge.run(
            "ui_treeview_get",
            arguments,
            body,
            caps=proto.CAP_UI | proto.CAP_WIN9X,
            hints=_BAD_WINDOW,
        )

    @server.tool(
        description=(
            "Expand an item of a tree view control (class SysTreeView32) of the "
            "guest, or collapse it with `collapse` true. "
            + _HWND_RULE
            + _TREE_PATH_RULE
            + "The items on the way to it are expanded too, so "
            "that a program that fills its tree on demand adds them. Returns "
            "`changed` (false when the item was in that state already), "
            "`expanded` and `children`, the labels below the item. "
            + _WIN9X_RULE
            + _TIMEOUT_RULE
            + "Needs the write class general."
        ),
        annotations=CHANGES,
    )
    async def ui_treeview_expand(
        hwnd: int,
        path: str | list[str],
        collapse: bool = False,
        timeout_ms: int = SLOW_MESSAGE_TIMEOUT_MS,
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            walk = TreeWalk(guest, hwnd_arg(hwnd), message_timeout(timeout_ms))
            labels = label_path(path)
            if not labels:
                raise Refusal("path is empty.")
            handle, info = await walk.find(labels, expand=True)
            entry = controls.tv_expand(hwnd, handle, collapse=collapse)
            changed = (await walk.send([entry], changes=True))[0]
            after, _next, child = await walk.read(handle)
            children = await walk.siblings(child, 500) if child else []
            return {
                "hwnd": hwnd,
                "path": PATH_SEPARATOR.join([*labels[:-1], info["text"]]),
                "changed": bool(changed),
                "expanded": after["expanded"],
                "children": [entry[1]["text"] for entry in children],
            }

        arguments = {
            "hwnd": hwnd,
            "path": path,
            "collapse": collapse,
            "timeout_ms": timeout_ms,
        }
        return await ui_change(
            "ui_treeview_expand", arguments, body, caps=proto.CAP_UI | proto.CAP_WIN9X
        )

    @server.tool(
        description=(
            "Select an item of a tree view control (class SysTreeView32) of the "
            "guest, as a click on its label does. "
            + _HWND_RULE
            + _TREE_PATH_RULE
            + "The items on the way to it are expanded. The program reacts as to "
            "a user: the Registry Editor then fills its value list, which can "
            "take a second. `focus` true (the default) also gives the keyboard "
            "focus to the control. "
            + _WIN9X_RULE
            + _TIMEOUT_RULE
            + "Needs the write class general."
        ),
        annotations=CHANGES,
    )
    async def ui_treeview_select(
        hwnd: int,
        path: str | list[str],
        focus: bool = True,
        timeout_ms: int = SLOW_MESSAGE_TIMEOUT_MS,
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            walk = TreeWalk(guest, hwnd_arg(hwnd), message_timeout(timeout_ms))
            labels = label_path(path)
            if not labels:
                raise Refusal("path is empty.")
            handle, info = await walk.find(labels, expand=True)
            results = await walk.send(
                [
                    controls.tv_select(hwnd, handle),
                    controls.tv_ensure_visible(hwnd, handle),
                ],
                changes=True,
            )
            if not results[0]:
                raise ToolFailure(
                    f"The tree view {hwnd} did not select "
                    f"{PATH_SEPARATOR.join(labels)!r}."
                )
            result: dict[str, Any] = {
                "hwnd": hwnd,
                "path": PATH_SEPARATOR.join([*labels[:-1], info["text"]]),
                "selected": True,
            }
            if focus:
                result.update(await give_focus(guest, hwnd))
            return result

        arguments = {
            "hwnd": hwnd,
            "path": path,
            "focus": focus,
            "timeout_ms": timeout_ms,
        }
        return await ui_change(
            "ui_treeview_select", arguments, body, caps=proto.CAP_UI | proto.CAP_WIN9X
        )
