"""COM tools: com_create, com_attach, com_release, com_call, com_get,
com_set, com_members and com_result (docs/PROTOCOL.md, section COM).

A handle names an object of one session with the daemon. The bridge opens
its session again without telling the agent, and the objects of a session
end with it, so the bridge keeps the handles that the open session
received (`Objects`) and refuses every other one itself. A request with a
handle is checked and written in one step of the event loop
(`Guest.request_once`): it cannot reach another session than the one whose
handles were checked.

When a handle enters and leaves the set:

* The handle of an OK response of COM_CREATE and COM_GET_ACTIVE enters,
  and every object in the value of an OK response of COM_INVOKE, those
  inside arrays included.
* The handles of a late result enter when COM_RESULT returns that result
  for the first time. COM_RESULT returns the same result again later; a
  handle that was released in between does not enter again.
* The handle of COM_RELEASE leaves with every answer but E_BUSY,
  E_UI_STALLED and E_CANCELLED, the statuses of a request that did not
  start. After E_TIMEOUT and E_HRESULT the daemon has taken the handle.
* All handles leave when the session that received them is not the open
  one.

A request that is answered with E_TIMEOUT has started and goes on. Its
tool returns `pending` with the id of the request, and com_result returns
the late result.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from mcp.server.mcpserver import MCPServer

from . import comjson, commsg, proto
from .commsg import Failure, LateResult, Value
from .errors import ConnectionLost, GuestError, RequestTimeout
from .runtime import (
    CHANGES,
    DESTRUCTIVE,
    READ_ONLY,
    Answer,
    Bridge,
    Guest,
    OutcomeUnknown,
    Refusal,
    explain,
    in_range,
)
from .sysmsg import PLATFORM_WIN9X, SessionInfo
from .text import STR_MAX

# Characters of a ProgID or of a CLSID in braces.
CLASS_NAME_MAX = 127
MEMBERS_MAX = 100000
_U32_MAX = 0xFFFFFFFF

# Statuses of a COM request that the daemon did not start.
NOT_STARTED = (proto.E_BUSY, proto.E_UI_STALLED, proto.E_CANCELLED)

# Handles of ended sessions and released handles that the bridge remembers
# for the text of a refusal.
_REMEMBERED_MAX = 4 * proto.COM_MAX_HANDLES

_CONTEXTS = {
    "any": 0,
    "inproc": proto.COM_CTX_INPROC,
    "local": proto.COM_CTX_LOCAL,
}
_FLAGS = {
    "method": proto.COM_METHOD,
    "get": proto.COM_GET,
    "put": proto.COM_PUT,
    "putref": proto.COM_PUTREF,
}
_TOOLS = {
    proto.COM_CREATE: "com_create",
    proto.COM_GET_ACTIVE: "com_attach",
    proto.COM_RELEASE: "com_release",
    proto.COM_INVOKE: "com_call, com_get or com_set",
    proto.COM_MEMBERS: "com_members",
}
_STATES = {
    proto.COM_RES_NONE: "none",
    proto.COM_RES_THIS: "this",
    proto.COM_RES_OTHER: "other",
}

_STEPS = {
    proto.COM_STEP_CLASS: "COM_STEP_CLASS (CLSIDFromProgID, CLSIDFromString)",
    proto.COM_STEP_CREATE: "COM_STEP_CREATE (CoCreateInstance, GetActiveObject)",
    proto.COM_STEP_QUERY: "COM_STEP_QUERY (QueryInterface for IDispatch)",
    proto.COM_STEP_NAME: "COM_STEP_NAME (GetIDsOfNames)",
    proto.COM_STEP_INVOKE: "COM_STEP_INVOKE (Invoke)",
    proto.COM_STEP_TYPEINFO: "COM_STEP_TYPEINFO (the type information)",
    proto.COM_STEP_RELEASE: "COM_STEP_RELEASE (Release)",
}

DISP_E_MEMBERNOTFOUND = 0x80020003
DISP_E_BADVARTYPE = 0x80020008
DISP_E_EXCEPTION = 0x80020009
RPC_S_SERVER_UNAVAILABLE = 0x800706BA

# Names of HRESULT values (winerror.h). The last three are Win32 error codes
# in the form of an HRESULT (0x8007 and the code).
_HRESULTS = {
    0x80004001: "E_NOTIMPL",
    0x80004002: "E_NOINTERFACE",
    0x80004005: "E_FAIL",
    0x8000FFFF: "E_UNEXPECTED",
    0x80010001: "RPC_E_CALL_REJECTED",
    0x80010105: "RPC_E_SERVERFAULT",
    DISP_E_MEMBERNOTFOUND: "DISP_E_MEMBERNOTFOUND",
    0x80020004: "DISP_E_PARAMNOTFOUND",
    0x80020005: "DISP_E_TYPEMISMATCH",
    0x80020006: "DISP_E_UNKNOWNNAME",
    DISP_E_BADVARTYPE: "DISP_E_BADVARTYPE",
    DISP_E_EXCEPTION: "DISP_E_EXCEPTION",
    0x8002000A: "DISP_E_OVERFLOW",
    0x8002000B: "DISP_E_BADINDEX",
    0x8002000E: "DISP_E_BADPARAMCOUNT",
    0x8002000F: "DISP_E_PARAMNOTOPTIONAL",
    0x800401E3: "MK_E_UNAVAILABLE",
    0x800401F3: "CO_E_CLASSSTRING",
    0x80040154: "REGDB_E_CLASSNOTREG",
    0x80070005: "E_ACCESSDENIED",
    0x8007000E: "E_OUTOFMEMORY",
    0x80070057: "E_INVALIDARG",
    0x800706BA: "RPC_S_SERVER_UNAVAILABLE",
    0x800706BE: "RPC_S_CALL_FAILED",
    0x800706BF: "RPC_S_CALL_FAILED_DNE",
}
# What the bridge adds about an HRESULT (docs/PROTOCOL.md, section COM;
# docs/TESTING.md).
_HRESULT_NOTES = {
    0x80010001: (
        "The server rejected the call. A call that fails this way did not reach "
        "the object."
    ),
    0x80010105: (
        "Code of the server raised an exception. It ran in the process of the "
        "daemon when the exception code is given, and in a local server "
        "otherwise."
    ),
    DISP_E_MEMBERNOTFOUND: (
        "The object has no member with this DISPID, or the member does not take "
        "this kind of call: a property is read with com_get and set with "
        "com_set, and a method is called with com_call."
    ),
    DISP_E_BADVARTYPE: (
        "A member whose result has a type that the protocol does not carry can "
        "fail this way. Such a result can also arrive as a value of the type "
        "coerced or of the type unsupported; which of the three happens depends "
        "on the OLE of the guest."
    ),
    0x800401E3: "No running program has registered an object of the class.",
    0x800706BA: (
        "The server process has ended. A handle of an object of that server "
        "still needs com_release, which does not wait."
    ),
    0x800706BE: "The server process ended while the call waited.",
    0x800706BF: (
        "The server process has ended, and the call was not made: Windows 95 "
        "returns this HRESULT for a server that ended while no call waited. A handle "
        "of an object of that server still needs com_release."
    ),
}

_RESCUE = (
    "To free the com worker of the daemon: 1. Look at the windows of the guest "
    "(ui_get_window_tree, ui_find_window) and close the dialog of the server "
    "that the call waits for (ui_click, ui_window_action); the call then "
    "returns, and com_result has its result. 2. If a local server (a process "
    "of its own, see proc_list) does not return, end its process with "
    "proc_kill; the waiting call then returns with an error HRESULT, which "
    "com_result has. 3. If an in-process server does not return, only "
    "sys_reset, the restart of Windows, ends the call."
)
_BUSY = (
    "The request was not started and nothing was run. Either a call occupies "
    "the com worker of the daemon: a call whose tool returned `pending` has "
    "not returned yet, or a call of a session that has ended still runs. Or "
    "the request waited until its deadline, behind another com_* call or "
    "while the daemon released the objects of an ended session. sys_health "
    "shows HEALTH_COM_BUSY for a call that occupies the worker and for that "
    "release, and not for a com_* call that is still within its own "
    "deadline. Or the daemon had no memory to hand the request to its "
    "worker. " + _RESCUE
)
_HINTS = {
    proto.E_BUSY: _BUSY + " Then repeat this call.",
    proto.E_UI_STALLED: (
        "The request was not started and nothing was run: the daemon starts "
        "no COM call during a ui stall. Call sys_health."
    ),
    proto.E_CANCELLED: (
        "The request was cancelled before it started: nothing was run."
    ),
    proto.E_TOO_LARGE: (
        "The call was made, but its response was not sent: with this response "
        f"the session would hold more than {proto.COM_MAX_HANDLES} objects, or "
        "the response is larger than a COM response may be (the largest "
        f"response of the daemon less {proto.COM_RESULT_OVERHEAD} bytes). The daemon "
        "released the objects of that response. Release handles that are not "
        "needed (com_release)."
    ),
    proto.E_BAD_ARGS: (
        "The daemon refuses the request: an argument is not valid, or the "
        "daemon does not hold the handle."
    ),
}
_INVOKE_HINTS = _HINTS | {
    proto.E_WIN32: (
        "The daemon had no memory for the arguments or for the name of the "
        "member, or OLE made no array for an array argument: the member was "
        "not called."
    ),
    proto.E_BAD_ARGS: (
        "The daemon refuses the request, and no member was called. Either an "
        "argument is not valid or the daemon does not hold the handle. Or the "
        "member is a function of IUnknown or IDispatch (QueryInterface, AddRef, "
        "Release, GetTypeInfoCount, GetTypeInfo, GetIDsOfNames, Invoke: the "
        "DISPIDs 0x60000000 to 0x60000002 and 0x60010000 to 0x60010003), which "
        "the daemon calls for no object: the handle is then still valid, and "
        "com_release is the tool that releases an object."
    ),
}
_RELEASE_HINTS = _HINTS | {
    status: f"{_HINTS[status]} The handle is still valid." for status in NOT_STARTED
}
_RESULT_HINTS = {
    proto.E_BUSY: (
        "A call occupies the com worker of the daemon: the call of a tool "
        "that returned `pending` has not returned yet, or a call of a session "
        "that has ended still runs. Or this request waited until its "
        "deadline, behind another com_* call or while the daemon released "
        "the objects of an ended session. Or the daemon had no memory to hand "
        "the request to its worker. " + _RESCUE + " Then call com_result "
        "again."
    ),
    proto.E_UI_STALLED: (
        "The daemon answers no COM command during a ui stall. A late result is "
        "kept: call com_result again when sys_health reports no stall."
    ),
}
_SESSION_ENDED = (
    "The COM objects of the session ended with its connection: every handle "
    "from before is invalid, and a late result is not kept. Get the objects "
    "again with com_create or com_attach. A server process that still runs "
    "without a client is in proc_list, and proc_kill ends it."
)
# What the bridge adds on Windows 98 (4.10.1998) to a text that names proc_kill
# for a server process, and to a creation that fails with
# RPC_S_SERVER_UNAVAILABLE (docs/TESTING.md, "Windows 98 (4.10.1998): after
# a server process was ended by force").
_OLE_OF_4_10_1998 = (
    "This guest is Windows 98 (4.10.1998). On this system creations failed "
    "after a COM server process had been ended by force (proc_kill ends a "
    "process by force). In the daemon worker that had ended the server, a "
    "com_create whose new server process got the process id of the ended "
    "one failed with 0x800706BA and did not end the new process, which ran "
    "on without a client (see proc_list). A client process that got such an "
    "id itself, a daemon worker among them, failed its first creation the "
    "same way or did not return from it. After proc_kill of a COM server "
    "process on this guest, restart Windows with sys_reset before the next "
    "com_create or com_attach of a local server."
)


def ole_note(session: SessionInfo) -> str:
    """Returns the note about Windows 98 (4.10.1998) for a session with
    that system, and an empty string for another system."""
    system = (session.platform, session.os_major, session.os_minor, session.os_build)
    return _OLE_OF_4_10_1998 if system == (PLATFORM_WIN9X, 4, 10, 1998) else ""


_HANDLE_RULE = (
    "A handle is a number that names the object in the other com_* tools "
    "until com_release takes it. It is valid only in the session of the bridge "
    "with the daemon that returned it: when that session ends (the daemon or "
    "Windows restarts, the connection is lost), the objects end with it, and "
    "the bridge refuses the old handles. A session holds at most "
    f"{proto.COM_MAX_HANDLES} objects, so release what is not needed. "
)
_HANDLE_REF = "The handle is as in com_create. "
_TIMEOUT_RULE = (
    "`timeout_ms` (default 0) is added to the request timeout of the bridge. "
    "When the call has started and has not returned by then, the result is "
    "{pending: true, call, hint}: the call goes on, and until it returns "
    "every com_* tool, com_result too, fails with E_BUSY (E_UI_STALLED during "
    "a ui stall). After that com_result returns the result of the call. The "
    "hint tells how to end a call that waits for a dialog or for a server. A "
    "request that has not started by then fails with E_BUSY (E_UI_STALLED "
    "during a ui stall) and was not run. "
)
_TIMEOUT_REF = (
    "`timeout_ms` and the result {pending: true, call, hint} are as in com_call. "
)
_VALUE_RULE = (
    "A value in `args` is JSON. An integer is sent as I4 (32 bits), a number "
    "with a fraction as R8, a text as BSTR, true or false as BOOL, null as "
    "NULL, and a list as an array of one dimension with the lower bound 0. "
    "Every other value is an object with `type`. {type:'empty'} is EMPTY. "
    "{type:'missing'} is an optional argument that is left out. "
    "{type:'i2'|'i4'|'ui1'|'r4'|'r8'|'bstr'|'bool', value} names the type of "
    "the value; for r4 and r8 the value may be the text 'nan', 'inf' or "
    "'-inf'. {type:'cy', value:'12.3456'} has the amount as decimal text or as "
    "a number. {type:'date', value:'1999-12-31T23:59:59'} has ISO 8601 text "
    "without a time zone. {type:'error', value:'0x80020004'} has an SCODE. "
    "{type:'object', handle} is an object, and with the handle null no object. "
    "{type:'array', lower, items} is an array of one dimension with another "
    "lower bound, and {type:'array', lower:[1,1], rows:[[...],[...]]} is an "
    "array of two dimensions; one without elements has rows:[] and its two "
    "counts as `row_count` and `columns` (a count that is left out is 0, "
    "and a result leaves `row_count` out then). A result uses these forms too. I2, "
    "I4 and UI1 "
    "are returned as integers, R4 and R8 as numbers (a NaN or an infinity as "
    "{type:'r4'|'r8', value:'nan'|'inf'|'-inf'}), BSTR as text, BOOL as true "
    "or false, NULL as null, and an array of one dimension with the lower "
    "bound 0 as a list. Every other type is returned as its object, which can "
    "be passed back as an argument. {type:'object', handle} in a result is a "
    "new handle that needs its com_release. A date in a result also has "
    "`days`, the DATE number that OLE uses. A text with half of a surrogate "
    "pair is returned as {type:'bstr', value, utf16}: `value` has U+FFFD in "
    "place of the half, and `utf16` is the hex of the UTF-16LE bytes. Two "
    "types exist in results only: {type:'coerced', vt, vt_name, text} is a "
    "value of a type that the protocol does not carry, as text, and "
    "{type:'unsupported', vt, vt_name} is a value that could not be sent; "
    "`vt` is the VARTYPE and `vt_name` is its name. Which of the two such a type gets "
    "depends on the OLE of the guest, and the call can also fail with "
    "E_HRESULT 0x80020008 instead. "
)
_VALUE_REF = (
    "The values in `args` and in the result have the forms that com_call describes. "
)
_MEMBER_RULE = (
    "The member is named by `member`, its name, or by `dispid`, its DISPID "
    "(0 is the default member). `lcid` is the locale of the name and of the "
    "call; 0 is the default locale of the user. The daemon calls no function "
    "of IUnknown or IDispatch (such as AddRef or Release) and answers "
    "E_BAD_ARGS for one: com_release releases an object. "
)


class _CallOfEndedSession(Exception):
    """com_result was asked for a call of a session that has ended."""


class _HandleOfEndedSession(Refusal):
    """A tool was given a handle of a session that has ended."""


class Objects:
    """The COM handles and the unread calls of the session with the daemon.

    `session` is the number of the session that returned them (`connects`
    of the client). `enter` is called in the step of the event loop that
    writes a request, with the session that gets it.
    """

    def __init__(self) -> None:
        self.session = 0
        self.handles: set[int] = set()
        # Requests that were answered with E_TIMEOUT and whose late result
        # com_result has not returned: the id and the tool of each.
        self.calls: dict[int, str] = {}
        # The id and the tool of the late result that com_result returned
        # last.
        self.returned = 0
        self.returned_tool = ""
        # For the text of a refusal: handles that com_release took in this
        # session, and the handles and calls of sessions that ended.
        self.released: set[int] = set()
        self.ended: set[int] = set()
        self.ended_calls: set[int] = set()
        self.sessions_ended = 0

    def enter(self, session: int) -> None:
        """Drops what was received in a session other than `session`."""
        if session == self.session:
            return
        if self.session:
            self.sessions_ended += 1
        if len(self.ended) + len(self.handles) > _REMEMBERED_MAX:
            self.ended.clear()
        self.ended |= self.handles
        self.ended_calls |= set(self.calls)
        self.handles.clear()
        self.calls.clear()
        self.released.clear()
        self.returned = 0
        self.session = session

    def use(self, handle: int) -> None:
        """Refuses a handle that the session of `enter` does not hold."""
        if handle in self.handles:
            return
        if handle in self.released:
            raise Refusal(
                f"The handle {handle} was given to com_release in this session: "
                "it names no object. Nothing was sent to the guest."
            )
        if handle in self.ended:
            raise _HandleOfEndedSession(
                f"The handle {handle} was returned in a session with the daemon "
                "that has ended: the bridge has opened its session again since, "
                "and the objects of a session end with it. Get the object again "
                "with com_create or com_attach. A server process that still "
                "runs without a client is in proc_list, and proc_kill ends it. "
                "Nothing was sent to the guest."
            )
        text = (
            f"{handle} is no handle of the session with the daemon: the bridge "
            "sends only handles that com_create, com_attach, the result of a "
            "call or com_result returned in this session."
        )
        if self.sessions_ended:
            text += (
                " The bridge has opened its session again since the first COM "
                "call; the objects of the session before ended with it."
            )
        raise Refusal(f"{text} Nothing was sent to the guest.")

    def add(self, session: int, handles: Sequence[int]) -> None:
        """Takes the handles of a response that came from `session`."""
        if session != self.session:
            # The session of the response ended while the tool waited.
            self.ended.update(handles)
            return
        self.handles.update(handles)
        self.released.difference_update(handles)
        self.ended.difference_update(handles)

    def take(self, session: int, handle: int) -> None:
        """Removes a handle that a started COM_RELEASE has made invalid."""
        if session != self.session:
            return
        self.handles.discard(handle)
        if len(self.released) >= _REMEMBERED_MAX:
            self.released.clear()
        self.released.add(handle)

    def pending(self, session: int, req_id: int, tool: str) -> list[int]:
        """Records a request answered with E_TIMEOUT.

        Returns the ids of the earlier ones whose late result no com_result
        has returned.
        """
        if session != self.session:
            return []
        earlier = sorted(self.calls)
        self.calls[req_id] = tool
        self.ended_calls.discard(req_id)
        return earlier

    def replaced(self, req_id: int) -> None:
        """Forgets the calls whose late result that of `req_id` replaced."""
        for call in [call for call in self.calls if call < req_id]:
            del self.calls[call]

    def read(self, req_id: int, cmd_id: int) -> tuple[bool, str]:
        """Notes that com_result returned a late result.

        Returns whether that is the first time, and the tool of the call.
        """
        first = req_id != self.returned
        if first:
            self.returned = req_id
            self.returned_tool = self.calls.get(req_id) or _TOOLS.get(cmd_id, "")
        self.replaced(req_id)
        self.calls.pop(req_id, None)
        return first, self.returned_tool


def _hex(value: int) -> str:
    return f"0x{value:08X}"


def _quoted(text: str) -> str:
    return f'"{comjson.clean(text)}"'


def failure_text(failure: Failure) -> str:
    """The sentences of a tool error for the payload of E_HRESULT."""
    name = _HRESULTS.get(failure.hresult)
    text = f"HRESULT {_hex(failure.hresult)}"
    if name:
        text += f" ({name})"
    text += f" at the step {_STEPS.get(failure.step, f'number {failure.step}')}"
    if failure.arg is not None:
        text += (
            f"; Invoke reported argument {failure.arg} (counted from 0) as the "
            "wrong one"
        )
    if failure.fault and failure.hresult == DISP_E_EXCEPTION:
        text += (
            "; the function of the server that fills the EXCEPINFO raised the "
            f"exception {_hex(failure.fault)}, which the daemon caught, so the "
            "error comes without its description"
        )
    elif failure.fault:
        text += f"; the daemon caught the exception {_hex(failure.fault)} in the call"
    info = failure.info
    if info is not None:
        text += (
            f"; EXCEPINFO: code {info.code}, scode {_hex(info.scode)}, "
            f"source {_quoted(info.source)}, "
            f"description {_quoted(info.description)}, "
            f"help file {_quoted(info.help_file)}, "
            f"help context {info.help_context}"
        )
    text += "."
    note = _HRESULT_NOTES.get(failure.hresult)
    return f"{text} {note}" if note else text


def invoke_note(failure: Failure) -> str:
    """What the step of a failed COM_INVOKE shows about the member."""
    if failure.step == proto.COM_STEP_QUERY:
        return (
            "The member was called: the failure came when the daemon asked an "
            "object in its result for IDispatch."
        )
    return ""


def failure_fields(failure: Failure) -> dict[str, Any]:
    """The payload of E_HRESULT as a part of a result."""
    fields: dict[str, Any] = {"hresult": _hex(failure.hresult)}
    name = _HRESULTS.get(failure.hresult)
    if name:
        fields["name"] = name
    fields["step"] = _STEPS.get(failure.step, f"number {failure.step}").split(" ")[0]
    if failure.arg is not None:
        fields["arg"] = failure.arg
    if failure.fault:
        fields["fault"] = _hex(failure.fault)
    info = failure.info
    if info is not None:
        fields["excepinfo"] = {
            "code": info.code,
            "scode": _hex(info.scode),
            "source": comjson.clean(info.source),
            "description": comjson.clean(info.description),
            "help_file": comjson.clean(info.help_file),
            "help_context": info.help_context,
        }
    return fields


def members_fields(listing: commsg.Members, name: str = "") -> dict[str, Any]:
    """The response of COM_MEMBERS as a part of a result.

    `name` keeps only the members whose name contains it, without regard
    to case.
    """
    wanted = name.casefold()
    members = []
    for member in listing.members:
        names = [comjson.clean(text) for text in member.names]
        if wanted and wanted not in (names[0] if names else "").casefold():
            continue
        entry: dict[str, Any] = {
            "id": member.id,
            "name": names[0] if names else "",
            "kinds": flag_names(member.kinds),
            "vt": member.vt,
            "type": comjson.vt_name(member.vt),
            "nparams": member.nparams,
            "params": names[1:],
        }
        if member.nopt < 0:
            entry["vararg"] = True
        else:
            entry["optional"] = member.nopt
        members.append(entry)
    return {
        "type_name": comjson.clean(listing.type_name),
        "type_kind": listing.type_kind,
        "truncated": listing.truncated,
        "count": len(listing.members),
        "members": members,
    }


def flag_names(mask: int) -> list[str]:
    """The names of the bits of a COM_INVOKE flag mask."""
    names = [name for name, bit in _FLAGS.items() if mask & bit]
    rest = mask & ~sum(_FLAGS.values())
    return [*names, f"0x{rest:X}"] if rest else names


def flag_mask(
    flags: str | Sequence[str] | None, default: int, allowed: Sequence[int], tool: str
) -> int:
    """The flag mask of a call: `default`, or the one that `flags` names."""
    if flags is None:
        return default
    if isinstance(flags, str):
        flags = flags.replace(",", " ").replace("|", " ").replace("+", " ").split()
    if not flags:
        return default
    mask = 0
    for name in flags:
        bit = _FLAGS.get(name.strip().lower()) if isinstance(name, str) else None
        if bit is None:
            raise Refusal(
                f"flags has {name!r}; the names are {', '.join(_FLAGS)}. Nothing "
                "was sent to the guest."
            )
        mask |= bit
    if mask not in allowed:
        choices = " or ".join(
            "[" + ", ".join(flag_names(choice)) + "]" for choice in allowed
        )
        raise Refusal(
            f"{tool} takes the flags {choices}; another kind of call has a tool "
            "of its own (com_call, com_get, com_set). Nothing was sent to the "
            "guest."
        )
    return mask


def class_name_checked(name: str) -> str:
    units = len(commsg.encode16(name)) // 2
    if not 1 <= units <= CLASS_NAME_MAX or "\x00" in name:
        raise Refusal(
            "class_name is a ProgID such as 'Excel.Application', or a CLSID in "
            f"braces, of 1 to {CLASS_NAME_MAX} characters."
        )
    return name


def member_ref(member: str, dispid: int | None) -> str | int:
    """The member of a call: its name, or its DISPID as an integer."""
    if member:
        if dispid is not None:
            raise Refusal("Give `member`, the name, or `dispid`, not both.")
        if "\x00" in member or len(commsg.encode16(member)) > STR_MAX:
            raise Refusal(
                "member is a name without the character NUL (code 0) that takes "
                f"at most {STR_MAX} bytes as UTF-16, two bytes for most characters."
            )
        return member
    if dispid is None:
        raise Refusal(
            "Give the member: its name in `member` or its DISPID in `dispid`."
        )
    return in_range(dispid, -0x80000000, 0x7FFFFFFF, "dispid")


def arguments_checked(args: Sequence[object] | None) -> list[Value]:
    """The values of `args`."""
    items = list(args or ())
    if len(items) > proto.COM_MAX_ARGS:
        raise Refusal(
            f"args has {len(items)} values; a call has at most {proto.COM_MAX_ARGS}."
        )
    try:
        return [
            comjson.to_value(item, f"args[{index}]") for index, item in enumerate(items)
        ]
    except comjson.NotAValue as exc:
        raise Refusal(f"{exc}.") from None


def deadline(guest: Guest, timeout_ms: int) -> int:
    """The deadline of a request that allows `timeout_ms` for the call."""
    most = max(0, proto.MAX_TIMEOUT_MS - guest.deadline(0))
    if timeout_ms < 0 or (timeout_ms and timeout_ms > most):
        raise Refusal(
            f"timeout_ms must be from 0 to {most}: with the request timeout of "
            f"the bridge ({guest.deadline(0)} ms) the daemon takes a deadline of "
            f"at most {proto.MAX_TIMEOUT_MS} ms; timeout_ms is {timeout_ms}."
        )
    return guest.deadline(timeout_ms)


def register(server: MCPServer, bridge: Bridge) -> None:
    """Adds the COM tools to the server."""
    objects = Objects()

    async def exchange(
        guest: Guest,
        cmd_id: int,
        payload: bytes,
        timeout_ms: int | None,
        *,
        changes: bool,
        uses: Sequence[int] = (),
        releases: int | None = None,
    ) -> Answer:
        """Sends a COM request; returns its answer with OK or E_TIMEOUT.

        `uses` are the handles of the request, `releases` is the handle
        that a COM_RELEASE uses up. Raises GuestError for another status.
        """

        def check(session: int) -> None:
            objects.enter(session)
            for handle in uses:
                try:
                    objects.use(handle)
                except _HandleOfEndedSession as exc:
                    # Its text names proc_kill for a server process.
                    if ole_note(guest.session):
                        exc.add_note(ole_note(guest.session))
                    raise

        try:
            answer = await guest.request_once(
                cmd_id, payload, timeout_ms=timeout_ms, changes=changes, check=check
            )
        except (OutcomeUnknown, ConnectionLost, RequestTimeout) as exc:
            exc.add_note(_SESSION_ENDED)
            if ole_note(guest.session):
                exc.add_note(ole_note(guest.session))
            raise
        if releases is not None and answer.status not in NOT_STARTED:
            objects.take(answer.session, releases)
        if answer.status in (proto.OK, proto.E_TIMEOUT):
            return answer
        error = GuestError(answer.status, answer.payload, cmd_id)
        # The hint of E_BUSY names proc_kill for a server that does not
        # return, and after such an end the system can fail a creation
        # with this HRESULT.
        noted = answer.status == proto.E_BUSY
        if answer.status == proto.E_HRESULT:
            failure = commsg.parse_failure(answer.payload)
            error.add_note(failure_text(failure))
            noted = failure.hresult == RPC_S_SERVER_UNAVAILABLE and cmd_id in (
                proto.COM_CREATE,
                proto.COM_GET_ACTIVE,
            )
        if noted and ole_note(guest.session):
            error.add_note(ole_note(guest.session))
        raise error

    def pending(guest: Guest, answer: Answer, tool: str) -> dict[str, Any]:
        """The result of a tool whose request was answered with E_TIMEOUT."""
        earlier = objects.pending(answer.session, answer.req_id, tool)
        guest.audit_status = proto.STATUS_NAMES[proto.E_TIMEOUT]
        guest.audit_detail = f"pending, call {answer.req_id}"
        hint = (
            "The call has started and has not returned by its deadline. It "
            "goes on, and the daemon keeps its result. Until it returns, "
            "every com_* tool, com_result too, fails with E_BUSY. " + _RESCUE + " Read "
            f"the result with com_result (call {answer.req_id}) before the "
            "next com_* tool: the daemon keeps one late result, and the next "
            "one replaces it."
        )
        if ole_note(guest.session):
            hint += " " + ole_note(guest.session)
        if earlier:
            calls = ", ".join(str(call) for call in earlier)
            hint += (
                f" No com_result has returned the late result of call {calls}: "
                "the late result of this call replaces it, and the daemon "
                "releases the objects of the replaced result."
            )
        return {"pending": True, "call": answer.req_id, "hint": hint}

    def take_value(session: int, value: Value, *, first: bool = True) -> object:
        """The JSON of a value of a response; its objects enter the set."""
        if first:
            objects.add(session, comjson.handles(value))
        return comjson.from_value(value)

    async def obtain(
        tool: str, cmd_id: int, payload: bytes, timeout_ms: int, guest: Guest
    ) -> dict[str, Any]:
        answer = await exchange(
            guest, cmd_id, payload, deadline(guest, timeout_ms), changes=True
        )
        if answer.status == proto.E_TIMEOUT:
            return pending(guest, answer, tool)
        handle = commsg.parse_handle(answer.payload)
        objects.add(answer.session, [handle])
        return {"handle": handle}

    @server.tool(
        description=(
            "Create a COM object on the guest (CoCreateInstance) and return its "
            "handle. The object is used through IDispatch, as a script does. "
            "`class_name` is a ProgID such as 'Excel.Application', or a CLSID "
            "in braces. `context` names where the server may run: 'local' (a "
            "process of its own), 'inproc' (inside the process of the daemon) "
            "or 'any' (default: OLE chooses). "
            + _HANDLE_RULE
            + _TIMEOUT_REF
            + "Needs the write class general."
        ),
        annotations=CHANGES,
    )
    async def com_create(
        class_name: str, context: str = "any", timeout_ms: int = 0
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            if context not in _CONTEXTS:
                raise Refusal("context must be 'any', 'inproc' or 'local'.")
            payload = commsg.pack_create(
                class_name_checked(class_name), _CONTEXTS[context]
            )
            result = await obtain(
                "com_create", proto.COM_CREATE, payload, timeout_ms, guest
            )
            return {"class_name": class_name, "context": context} | result

        return await bridge.run(
            "com_create",
            {"class_name": class_name, "context": context, "timeout_ms": timeout_ms},
            body,
            changes=True,
            write_class=proto.W_GENERAL,
            caps=proto.CAP_COM,
            hints=_HINTS,
        )

    @server.tool(
        description=(
            "Attach to the object that a running program of the guest "
            "registered for a class (GetActiveObject) and return a handle of "
            "it. `class_name` is a ProgID or a CLSID in braces. Without such "
            "an object the error is E_HRESULT 0x800401E3. "
            + _HANDLE_REF
            + _TIMEOUT_REF
            + "Needs the write class general."
        ),
        annotations=CHANGES,
    )
    async def com_attach(class_name: str, timeout_ms: int = 0) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            payload = commsg.pack_get_active(class_name_checked(class_name))
            result = await obtain(
                "com_attach", proto.COM_GET_ACTIVE, payload, timeout_ms, guest
            )
            return {"class_name": class_name} | result

        return await bridge.run(
            "com_attach",
            {"class_name": class_name, "timeout_ms": timeout_ms},
            body,
            changes=True,
            write_class=proto.W_GENERAL,
            caps=proto.CAP_COM,
            hints=_HINTS,
        )

    @server.tool(
        description=(
            "Release the object of a handle (IDispatch::Release). The handle is "
            "invalid from the moment the daemon starts the command, whatever "
            "the result is, also when the result is `pending` or an E_HRESULT; "
            "only after E_BUSY, E_UI_STALLED or E_CANCELLED, when nothing was "
            "run, is it still valid. The release of the last reference to an "
            "object waits while its server is occupied by another call. "
            + _TIMEOUT_REF
            + "Needs no write class."
        ),
        annotations=CHANGES,
    )
    async def com_release(handle: int, timeout_ms: int = 0) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            answer = await exchange(
                guest,
                proto.COM_RELEASE,
                commsg.pack_handle(in_range(handle, 0, _U32_MAX, "handle")),
                deadline(guest, timeout_ms),
                changes=True,
                uses=[handle],
                releases=handle,
            )
            if answer.status == proto.E_TIMEOUT:
                result = pending(guest, answer, "com_release")
                result["hint"] = (
                    "The handle is invalid: the release still runs on the guest. "
                    + result["hint"]
                )
                return {"handle": handle} | result
            return {"handle": handle, "released": True}

        return await bridge.run(
            "com_release",
            {"handle": handle, "timeout_ms": timeout_ms},
            body,
            changes=True,
            caps=proto.CAP_COM,
            hints=_RELEASE_HINTS,
        )

    async def invoke(
        guest: Guest,
        tool: str,
        handle: int,
        mask: int,
        member: str | int,
        values: list[Value],
        lcid: int,
        timeout_ms: int,
    ) -> dict[str, Any]:
        """COM_INVOKE for com_call, com_get and com_set."""
        in_range(lcid, 0, _U32_MAX, "lcid")
        in_range(handle, 0, _U32_MAX, "handle")
        try:
            payload = commsg.pack_invoke(handle, mask, member, values, lcid)
        except ValueError as exc:
            raise Refusal(f"{exc}.") from None
        uses = [handle]
        for value in values:
            uses += comjson.handles(value)
        result: dict[str, Any] = {"handle": handle, "flags": flag_names(mask)}
        if isinstance(member, str):
            result["member"] = member
        try:
            answer = await exchange(
                guest,
                proto.COM_INVOKE,
                payload,
                deadline(guest, timeout_ms),
                changes=True,
                uses=uses,
            )
        except GuestError as exc:
            if exc.status == proto.E_HRESULT:
                note = invoke_note(commsg.parse_failure(exc.payload))
                if note:
                    exc.add_note(note)
                names = ", ".join(flag_names(mask))
                exc.add_note(f"The flags of the call were {names}.")
            raise
        if answer.status == proto.E_TIMEOUT:
            return result | pending(guest, answer, tool)
        dispid, value = commsg.parse_invoke(answer.payload)
        result["dispid"] = dispid
        result["value"] = take_value(answer.session, value)
        return result

    @server.tool(
        description=(
            "Call a method of a COM object (IDispatch::Invoke with the flag "
            "METHOD) and return its result in `value`; {type:'empty'} when the "
            "method gives none. " + _MEMBER_RULE + "`args` are the arguments in "
            "the order of the call, at most 32. `flags` ['method', 'get'] "
            "sends both flags, for a server that refuses the call when "
            "'method' is the only flag. " + _VALUE_RULE + _TIMEOUT_RULE + "Needs the "
            "write class general."
        ),
        annotations=DESTRUCTIVE,
    )
    async def com_call(
        handle: int,
        member: str = "",
        dispid: int | None = None,
        args: list[Any] | None = None,
        flags: str | list[str] | None = None,
        lcid: int = 0,
        timeout_ms: int = 0,
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            mask = flag_mask(
                flags,
                proto.COM_METHOD,
                (proto.COM_METHOD, proto.COM_METHOD | proto.COM_GET),
                "com_call",
            )
            return await invoke(
                guest,
                "com_call",
                handle,
                mask,
                member_ref(member, dispid),
                arguments_checked(args),
                lcid,
                timeout_ms,
            )

        return await bridge.run(
            "com_call",
            {
                "handle": handle,
                "member": member,
                "dispid": dispid,
                "args": args,
                "flags": flags,
                "lcid": lcid,
                "timeout_ms": timeout_ms,
            },
            body,
            changes=True,
            write_class=proto.W_GENERAL,
            caps=proto.CAP_COM,
            hints=_INVOKE_HINTS,
        )

    @server.tool(
        description=(
            "Read a property of a COM object (IDispatch::Invoke) and return it "
            "in `value`. The read runs code of the server. "
            + _MEMBER_RULE
            + "`args` are the arguments of a property that has them, such as "
            "an index. Without `args` the flag is GET; with `args` the flags "
            "are GET and METHOD, so the caller need not know whether the "
            "server has a member such as Cells(1, 1) as a property with "
            "arguments or as a method. `flags` ['get'] or ['get', 'method'] "
            "sends that mask in place of the default one. "
            + _VALUE_REF
            + _TIMEOUT_REF
            + "Needs the "
            "write class general."
        ),
        annotations=CHANGES,
    )
    async def com_get(
        handle: int,
        member: str = "",
        dispid: int | None = None,
        args: list[Any] | None = None,
        flags: str | list[str] | None = None,
        lcid: int = 0,
        timeout_ms: int = 0,
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            values = arguments_checked(args)
            both = proto.COM_GET | proto.COM_METHOD
            mask = flag_mask(
                flags,
                both if values else proto.COM_GET,
                (proto.COM_GET, both),
                "com_get",
            )
            return await invoke(
                guest,
                "com_get",
                handle,
                mask,
                member_ref(member, dispid),
                values,
                lcid,
                timeout_ms,
            )

        return await bridge.run(
            "com_get",
            {
                "handle": handle,
                "member": member,
                "dispid": dispid,
                "args": args,
                "flags": flags,
                "lcid": lcid,
                "timeout_ms": timeout_ms,
            },
            body,
            changes=True,
            write_class=proto.W_GENERAL,
            caps=proto.CAP_COM,
            hints=_INVOKE_HINTS,
        )

    @server.tool(
        description=(
            "Set a property of a COM object (IDispatch::Invoke). "
            + _MEMBER_RULE
            + "The last value of `args` is the new value of the property; the "
            "values before it are the arguments of a property that has them "
            "(Item(3) = 'x' is args [3, 'x']). The flag is PUT for a value "
            "and PUTREF for {type:'object', handle}, the assignment of an "
            "object. `flags` ['put'], ['putref'] or ['put', 'putref'] sends "
            "that mask in place of the default one. The values in `args` "
            "have the forms that com_call describes; the result has no value. "
            + _TIMEOUT_REF
            + "Needs the write class general."
        ),
        annotations=DESTRUCTIVE,
    )
    async def com_set(
        handle: int,
        args: list[Any],
        member: str = "",
        dispid: int | None = None,
        flags: str | list[str] | None = None,
        lcid: int = 0,
        timeout_ms: int = 0,
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            values = arguments_checked(args)
            if not values:
                raise Refusal(
                    "args needs the new value of the property as its last value."
                )
            if values[-1].tag == proto.COM_V_MISSING:
                raise Refusal("The new value of a property cannot be {type:'missing'}.")
            is_object = values[-1].tag == proto.COM_V_DISPATCH
            mask = flag_mask(
                flags,
                proto.COM_PUTREF if is_object else proto.COM_PUT,
                (proto.COM_PUT, proto.COM_PUTREF, proto.COM_PUT | proto.COM_PUTREF),
                "com_set",
            )
            result = await invoke(
                guest,
                "com_set",
                handle,
                mask,
                member_ref(member, dispid),
                values,
                lcid,
                timeout_ms,
            )
            # With only PUT or PUTREF the daemon asks the member for no
            # result, and the value is EMPTY.
            if result.get("value") == {"type": "empty"}:
                del result["value"]
            if "pending" not in result:
                result["ok"] = True
            return result

        return await bridge.run(
            "com_set",
            {
                "handle": handle,
                "args": args,
                "member": member,
                "dispid": dispid,
                "flags": flags,
                "lcid": lcid,
                "timeout_ms": timeout_ms,
            },
            body,
            changes=True,
            write_class=proto.W_GENERAL,
            caps=proto.CAP_COM,
            hints=_INVOKE_HINTS,
        )

    @server.tool(
        description=(
            "List the members of a COM object from its type information: the "
            "functions, then the variables. Each member has id (the DISPID), "
            "name, kinds (how it is called: 'method', 'get', 'put', 'putref'; "
            "a variable has 'get' and 'put', a read-only one 'get'), vt and "
            "type (the VARTYPE of the result or of the variable), nparams, "
            "params (the names of the parameters as far as the type "
            "information has them) and optional (how many parameters at the "
            "end are optional) or vararg true (the last parameter takes all "
            "further arguments). A property with a get and a put function has "
            "two entries with the same id. `name` keeps only the members "
            "whose name contains that text. `max_items` is 1 to "
            f"{MEMBERS_MAX}. `truncated` is true when the "
            "object has more than `max_items` members; `count` is the number "
            "that the daemon sent. The entries are the members as com_call, "
            "com_get and com_set take them: of an object with a dual "
            "interface the list is the dispatch view, with the result of a "
            "function as its type and not as a parameter, and the functions "
            "of IUnknown and IDispatch are left out. An object without type "
            "information gives E_HRESULT at the step COM_STEP_TYPEINFO. The "
            "tool calls the object for its type information; it calls no "
            "member. " + _TIMEOUT_REF
        ),
        annotations=READ_ONLY,
    )
    async def com_members(
        handle: int, name: str = "", max_items: int = 1000, timeout_ms: int = 0
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            in_range(max_items, 1, MEMBERS_MAX, "max_items")
            answer = await exchange(
                guest,
                proto.COM_MEMBERS,
                commsg.pack_members(in_range(handle, 0, _U32_MAX, "handle"), max_items),
                deadline(guest, timeout_ms),
                changes=False,
                uses=[handle],
            )
            if answer.status == proto.E_TIMEOUT:
                return {"handle": handle} | pending(guest, answer, "com_members")
            listing = commsg.parse_members(answer.payload)
            return {"handle": handle} | members_fields(listing, name)

        arguments = {
            "handle": handle,
            "name": name,
            "max_items": max_items,
            "timeout_ms": timeout_ms,
        }
        return await bridge.run(
            "com_members", arguments, body, caps=proto.CAP_COM, hints=_HINTS
        )

    def late_fields(session: int, late: LateResult) -> dict[str, Any]:
        """The late result of a request, decoded as its response would be."""
        first, tool = objects.read(late.req_id, late.cmd)
        fields: dict[str, Any] = {
            "state": _STATES[late.state],
            "call": late.req_id,
            "command": proto.CMD_NAMES.get(late.cmd, f"0x{late.cmd:04X}"),
            "tool": tool,
            "status": proto.STATUS_NAMES.get(late.status, str(late.status)),
            "ok": late.status == proto.OK,
        }
        invoked = late.cmd == proto.COM_INVOKE
        if late.status == proto.E_HRESULT:
            failure = commsg.parse_failure(late.payload)
            fields["error"] = failure_fields(failure)
            fields["note"] = f"The call failed: {failure_text(failure)}"
            if invoked and invoke_note(failure):
                fields["note"] += f" {invoke_note(failure)}"
        elif late.status != proto.OK:
            fields["note"] = explain(
                GuestError(late.status, late.payload, late.cmd),
                _INVOKE_HINTS if invoked else _HINTS,
            )
        elif late.cmd in (proto.COM_CREATE, proto.COM_GET_ACTIVE):
            handle = commsg.parse_handle(late.payload)
            if first:
                objects.add(session, [handle])
            fields["handle"] = handle
        elif late.cmd == proto.COM_RELEASE:
            fields["released"] = True
        elif late.cmd == proto.COM_INVOKE:
            dispid, value = commsg.parse_invoke(late.payload)
            fields["dispid"] = dispid
            fields["value"] = take_value(session, value, first=first)
        elif late.cmd == proto.COM_MEMBERS:
            fields |= members_fields(commsg.parse_members(late.payload))
        else:
            fields["payload_hex"] = late.payload.hex()
        return fields

    @server.tool(
        description=(
            "Return the late result of a COM call: the result of a com_* tool "
            "that returned {pending: true, call}. `call` is that number; 0 "
            "(default) returns the late result that the daemon has, whichever "
            "call made it. `state` shows what the daemon has. 'this': the late "
            "result follows, decoded like the response of its command: "
            "`status` is the status of that response, `ok` is true for OK, and "
            "the fields are handle (com_create, com_attach), dispid and value "
            "(com_call, com_get, and com_set, whose value is {type:'empty'}), "
            "released (com_release) or the "
            "members (com_members, without its `name` filter); for E_HRESULT, "
            "`error` has the HRESULT, the step and the EXCEPINFO, and `note` "
            "states them in a sentence. 'none': the session has no late "
            "result. 'other': the session has the late result of another "
            "call, whose number is in `call`; the daemon no longer has the "
            "result that was asked for. The daemon keeps one late result per "
            "session until the next one replaces it, and this tool does not "
            "remove it. The objects of a late result are handles of the "
            "session from the first com_result that returns them; when a late "
            "result is replaced before a com_result has returned it, the "
            "daemon releases its objects. While the call still runs the error "
            "is E_BUSY, with the ways to end the call."
        ),
        annotations=READ_ONLY,
    )
    async def com_result(call: int = 0) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            in_range(call, 0, _U32_MAX, "call")

            def check(session: int) -> None:
                objects.enter(session)
                if call and call in objects.ended_calls:
                    raise _CallOfEndedSession

            try:
                answer = await guest.request_once(
                    proto.COM_RESULT, commsg.pack_result(call), check=check
                )
            except _CallOfEndedSession:
                return {
                    "state": _STATES[proto.COM_RES_NONE],
                    "note": (
                        f"Call {call} was made in a session with the daemon "
                        "that has ended: the bridge has opened its session "
                        "again since. The daemon keeps no late result of an "
                        "ended session, and it released the objects of that "
                        "result. Nothing was sent to the guest."
                    ),
                }
            except (ConnectionLost, RequestTimeout) as exc:
                exc.add_note(_SESSION_ENDED)
                if ole_note(guest.session):
                    exc.add_note(ole_note(guest.session))
                raise
            if answer.status != proto.OK:
                error = GuestError(answer.status, answer.payload, proto.COM_RESULT)
                if answer.status == proto.E_BUSY and ole_note(guest.session):
                    error.add_note(ole_note(guest.session))
                raise error
            late = commsg.parse_result(answer.payload)
            if late.state == proto.COM_RES_THIS:
                return late_fields(answer.session, late)
            if late.state == proto.COM_RES_OTHER:
                objects.calls.pop(call, None)
                objects.replaced(late.req_id)
                command = proto.CMD_NAMES.get(late.cmd, f"0x{late.cmd:04X}")
                return {
                    "state": _STATES[late.state],
                    "call": late.req_id,
                    "command": command,
                    "tool": objects.calls.get(late.req_id) or _TOOLS.get(late.cmd, ""),
                    "note": (
                        f"The session has the late result of call {late.req_id} "
                        f"({command}), not of call {call}. A session keeps one "
                        f"late result: that of call {call} was replaced, or no "
                        "such call was pending. The daemon released the objects "
                        "of a replaced result unless a com_result had returned "
                        "it before. Read the result that exists with com_result "
                        f"(call {late.req_id})."
                    ),
                }
            objects.calls.clear()
            note = "The session has no late result."
            if call:
                note += (
                    f" Call {call} did not return `pending` in this session, "
                    "or the daemon no longer has its result."
                )
            if objects.ended_calls:
                calls = ", ".join(str(old) for old in sorted(objects.ended_calls))
                note += (
                    f" The pending calls {calls} were made in a session that "
                    "has ended; the daemon keeps no late result of an ended "
                    "session."
                )
            return {"state": _STATES[late.state], "note": note}

        return await bridge.run(
            "com_result", {"call": call}, body, caps=proto.CAP_COM, hints=_RESULT_HINTS
        )
