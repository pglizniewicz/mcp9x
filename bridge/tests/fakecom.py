"""Model of the COM commands for the fake daemon (docs/PROTOCOL.md, COM).

The fake daemon (fakeguest.py) hands the six COM requests to
`FakeCom.handle`. The model has classes by ProgID and CLSID, objects with
members, the table of handles, one worker that runs one request at a time,
the deadline rules and the late result.

A member of an object can wait for an event that a test sets (`gate`), as
a call waits for a dialog of its server; so can the creation of an object
of a class and the release of an object.

The values of a request are read, and those of a response written, with
commsg.py (`parse_value(request=True)`, `pack_value(request=False)`). The
layouts around the values (the requests, the E_HRESULT payload, the
members, the late result) are written here from docs/PROTOCOL.md, so a
wrong field in a builder or parser of the bridge fails a test.

Order of the checks. For COM_CREATE, COM_GET_ACTIVE, COM_RELEASE and
COM_INVOKE it follows src/daemon/com.c: the form of the request (for
COM_INVOKE the flags, the name, the count and the values of the
arguments), the write class (COM_RELEASE has none), the handle, then for
COM_INVOKE the arguments, the name and the call. The model differs from
com.c in three places. The daemon converts the arguments one at a time, so
it reports a lack of memory for one argument before an unknown handle in a
later one; the model checks the handles of all the arguments first and the
memory (`no_memory`) after them. The daemon does not run a COM_CREATE, a
COM_GET_ACTIVE or a COM_INVOKE of a session that has ended, which it
checks after the write class, and finds no handle for a COM_RELEASE of
such a session; the model drops a request of an ended session before every
check. The daemon makes the objects of a late result handles of the
session when the response of COM_RESULT has answered its request; the
model does so when it builds that response. The protocol text gives no
order for the other two commands: for COM_MEMBERS the model checks the
form, the handle and the type information, and for COM_RESULT the form.
Before any of that, as in route() of src/daemon/net.c, the model answers
E_UNSUPPORTED without CAP_COM, E_UI_STALLED during a ui stall and E_BUSY
while a call occupies the worker. A request that arrives while the worker
releases the objects of an ended session is queued, and the worker makes
the release before it starts the request.
"""

from __future__ import annotations

import asyncio
import contextlib
import random
import struct
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Protocol

from mcp9x_bridge import commsg, proto
from mcp9x_bridge.commsg import Array, Value
from mcp9x_bridge.text import Cursor, PayloadError

INPROC = "MCP9X.TestSrv"
INPROC_CLSID = "{C62DC525-ECFC-4EBB-86B5-8D6F8E9D09FD}"
LOCAL = "MCP9X.ModalSrv"
NO_DISPATCH = "MCP9X.NoDispatch"
NO_TYPEINFO = "MCP9X.NoTypeInfo"

E_NOTIMPL = 0x80004001
E_NOINTERFACE = 0x80004002
RPC_E_SERVERFAULT = 0x80010105
DISP_E_MEMBERNOTFOUND = 0x80020003
DISP_E_PARAMNOTFOUND = 0x80020004
DISP_E_TYPEMISMATCH = 0x80020005
DISP_E_UNKNOWNNAME = 0x80020006
DISP_E_BADVARTYPE = 0x80020008
DISP_E_EXCEPTION = 0x80020009
DISP_E_BADPARAMCOUNT = 0x8002000E
MK_E_UNAVAILABLE = 0x800401E3
CO_E_CLASSSTRING = 0x800401F3
REGDB_E_CLASSNOTREG = 0x80040154
RPC_S_SERVER_UNAVAILABLE = 0x800706BA
# What a call returns whose server process ended while it waited, and what
# a later call through the same object returns.
CALL_FAILED = 0x800706BE
SERVER_UNAVAILABLE = 0x800706BA
ACCESS_VIOLATION = 0xC0000005
ERROR_NOT_ENOUGH_MEMORY = 8

VT_I4 = 3
VT_BSTR = 8
VT_DISPATCH = 9
VT_VARIANT = 12
VT_UI2 = 18
VT_VOID = 24
TKIND_DISPATCH = 4

MAX_CLASS = 127
NO_ARG = 0xFFFFFFFF
INDEX_BITS = 10
GEN_MASK = (1 << (32 - INDEX_BITS)) - 1
_ALL_FLAGS = proto.COM_METHOD | proto.COM_GET | proto.COM_PUT | proto.COM_PUTREF
_PUTS = proto.COM_PUT | proto.COM_PUTREF

QUEUED, RUNNING, DONE = "queued", "running", "done"
LIVE, NEW, LATE = "live", "new", "late"


class Request(Protocol):
    """A request as the fake daemon read it."""

    cmd_id: int
    req_id: int
    timeout_ms: int
    payload: bytes


class Owner(Protocol):
    """What the model reads from the fake daemon."""

    caps: int
    write_classes: int
    max_response: int

    @property
    def ui_stalled(self) -> bool: ...

    def guest_s(self, ms: float) -> float: ...


Respond = Callable[[object, Request, bytes, int], None]


@dataclass(frozen=True)
class Info:
    """The EXCEPINFO of a call that failed with DISP_E_EXCEPTION."""

    code: int = 0
    scode: int = 0
    source: str = ""
    description: str = ""
    help_file: str = ""
    help_context: int = 0


class ComFailure(Exception):
    """A call of OLE or of an object that failed: an E_HRESULT answer."""

    def __init__(
        self,
        hresult: int,
        *,
        arg: int | None = None,
        fault: int = 0,
        info: Info | None = None,
    ) -> None:
        super().__init__(f"0x{hresult:08X}")
        self.hresult = hresult
        self.arg = arg
        self.fault = fault
        self.info = info
        self.step = 0


class _Refused(Exception):
    """An answer with a status other than OK and E_HRESULT."""

    def __init__(self, status: int, payload: bytes = b"") -> None:
        super().__init__(status)
        self.status = status
        self.payload = payload


def blob16(text: str) -> bytes:
    data = text.encode("utf-16-le", "surrogatepass")
    return struct.pack("<I", len(data)) + data


def str16(text: str) -> bytes:
    data = text.encode("utf-16-le", "surrogatepass")
    return struct.pack("<H", len(data)) + data


def failure_payload(failure: ComFailure) -> bytes:
    """The payload of E_HRESULT (docs/PROTOCOL.md, COM, "Errors")."""
    arg = NO_ARG if failure.arg is None else failure.arg
    info = failure.info
    payload = struct.pack(
        "<IBIIB",
        failure.hresult,
        failure.step,
        failure.fault,
        arg,
        0 if info is None else 1,
    )
    if info is not None:
        payload += struct.pack("<HI", info.code, info.scode)
        payload += blob16(info.source)
        payload += blob16(info.description)
        payload += blob16(info.help_file)
        payload += struct.pack("<I", info.help_context)
    return payload


def objref(obj: FakeObject | None) -> Value:
    """A value of the model that is an object; None is no object."""
    return Value(proto.COM_V_DISPATCH, obj)


MemberCall = Callable[[int, list[Value]], Awaitable[Value]]

# The DISPIDs that a type library gives the functions of IUnknown and of
# IDispatch. The daemon calls no member with one of them, and lists none
# (docs/PROTOCOL.md, COM_INVOKE and COM_MEMBERS).
BASE_RELEASE = 0x60000002
BASE_IDS = frozenset((*range(0x60000000, 0x60000003), *range(0x60010000, 0x60010004)))


@dataclass(frozen=True)
class Member:
    """A member of an object.

    `kinds` are the flags that the member takes. A member that is no
    variable is a function for each of them in the type information.
    """

    dispid: int
    name: str
    kinds: int
    call: MemberCall
    params: tuple[str, ...] = ()
    vt: int = VT_VARIANT
    nopt: int = 0
    variable: bool = False
    restricted: bool = False


class FakeObject:
    """An object of a test server, reached through its members.

    Members: Value (the default member; get, put and putref), Echo(value),
    Add(a, b), Name, Item(index) (get and put), Cells(row, column) (a
    method), Child, Fail(), Fault(), Wait(what), Describe(...), Many(n),
    Quit(), Broken(), Unsigned, LateValue (Value after a wait), the
    variables Tag and Version, the restricted _Hidden, and Release with
    the DISPID of IUnknown::Release, which returns 1 to a caller of
    invoke() and which the model of the daemon never calls.
    """

    type_name = "ITestObject"

    def __init__(self, name: str = "object", *, typeinfo: bool = True) -> None:
        self.name = name
        self.typeinfo = typeinfo
        # References that handles hold, and whether the last one is gone.
        self.refs = 0
        self.value: Value = commsg.empty()
        self.items: dict[object, Value] = {}
        self.tag: Value = commsg.bstr("")
        # "put" or "putref" for every assignment to Value, in order.
        self.puts: list[str] = []
        self.children: list[FakeObject] = []
        self.quit = False
        # Wait() returns when this event is set.
        self.gate = asyncio.Event()
        # Release waits for this event when there is one, and so does the
        # call for the type information.
        self.release_gate: asyncio.Event | None = None
        self.typeinfo_gate: asyncio.Event | None = None
        # Exception code that Release raises.
        self.release_fault = 0
        # The server process of the object has ended.
        self.dead = False
        # Exception code that the object raises when the daemon asks it for
        # IDispatch, as an object in a result.
        self.query_fault = 0
        # What the guest makes of the VT_UI2 that Unsigned returns:
        # "coerced", "unsupported" or "badvartype" (docs/PROTOCOL.md, COM,
        # "Values": it depends on the OLE of the system).
        self.unsigned = "coerced"
        self.members = [
            Member(0, "Value", proto.COM_GET | _PUTS, self._value),
            Member(1, "Echo", proto.COM_METHOD, self._echo, ("value",)),
            Member(2, "Add", proto.COM_METHOD, self._add, ("a", "b"), VT_I4),
            Member(3, "Name", proto.COM_GET, self._name, (), VT_BSTR),
            Member(4, "Item", proto.COM_GET | proto.COM_PUT, self._item, ("index",)),
            Member(
                5, "Cells", proto.COM_METHOD, self._cells, ("row", "column"), VT_BSTR
            ),
            Member(6, "Child", proto.COM_GET, self._child, (), VT_DISPATCH),
            Member(7, "Fail", proto.COM_METHOD, self._fail, (), VT_VOID),
            Member(8, "Fault", proto.COM_METHOD, self._fault, (), VT_VOID),
            Member(9, "Wait", proto.COM_METHOD, self._wait, ("what",)),
            Member(
                10,
                "Describe",
                proto.COM_METHOD,
                self._describe,
                ("values",),
                VT_BSTR,
                nopt=-1,
            ),
            Member(11, "Many", proto.COM_METHOD, self._many, ("count",)),
            Member(12, "Quit", proto.COM_METHOD, self._quit, (), VT_VOID),
            Member(13, "Broken", proto.COM_METHOD, self._broken, (), VT_VOID),
            Member(14, "Unsigned", proto.COM_GET, self._unsigned, (), VT_UI2),
            Member(15, "LateValue", proto.COM_GET, self._late_value),
            Member(
                20,
                "Tag",
                proto.COM_GET | proto.COM_PUT,
                self._tag,
                vt=VT_BSTR,
                variable=True,
            ),
            Member(
                21, "Version", proto.COM_GET, self._version, vt=VT_I4, variable=True
            ),
            Member(30, "_Hidden", proto.COM_METHOD, self._quit, restricted=True),
            Member(
                BASE_RELEASE, "Release", proto.COM_METHOD, self._base_release, vt=VT_I4
            ),
        ]

    def __repr__(self) -> str:
        return f"FakeObject({self.name!r})"

    @property
    def released(self) -> bool:
        """True when no handle holds the object."""
        return self.refs == 0

    def kill(self) -> None:
        """Ends the server process of the object, as PROC_KILL does."""
        self.dead = True
        self.gate.set()
        if self.release_gate is not None:
            self.release_gate.set()

    def dispid_of(self, name: str) -> int:
        if self.dead:
            raise ComFailure(SERVER_UNAVAILABLE)
        for member in self.members:
            if member.name.lower() == name.lower():
                return member.dispid
        raise ComFailure(DISP_E_UNKNOWNNAME)

    async def invoke(self, dispid: int, flags: int, args: list[Value]) -> Value:
        if self.dead:
            raise ComFailure(SERVER_UNAVAILABLE)
        for member in self.members:
            if member.dispid == dispid and member.kinds & flags:
                return await member.call(flags, args)
        raise ComFailure(DISP_E_MEMBERNOTFOUND)

    def child(self) -> FakeObject:
        made = FakeObject(f"{self.name}.child{len(self.children)}")
        self.children.append(made)
        return made

    @staticmethod
    def _count(args: list[Value], low: int, high: int | None = None) -> None:
        if not low <= len(args) <= (low if high is None else high):
            raise ComFailure(DISP_E_BADPARAMCOUNT)

    async def _value(self, flags: int, args: list[Value]) -> Value:
        if flags & _PUTS:
            self._count(args, 1)
            self.puts.append("putref" if flags & proto.COM_PUTREF else "put")
            self.value = args[0]
            return commsg.empty()
        self._count(args, 0)
        return self.value

    async def _late_value(self, _flags: int, _args: list[Value]) -> Value:
        """Waits for `gate`, then returns the value of Value."""
        await self.gate.wait()
        return self.value

    async def _echo(self, _flags: int, args: list[Value]) -> Value:
        self._count(args, 1)
        return args[0]

    async def _add(self, _flags: int, args: list[Value]) -> Value:
        self._count(args, 2)
        total = 0
        for index, arg in enumerate(args):
            if arg.tag == proto.COM_V_MISSING:
                raise ComFailure(DISP_E_PARAMNOTFOUND, arg=index)
            if arg.tag not in (proto.COM_V_I2, proto.COM_V_I4, proto.COM_V_UI1):
                raise ComFailure(DISP_E_TYPEMISMATCH, arg=index)
            assert isinstance(arg.value, int)
            total += arg.value
        return commsg.i4(total)

    async def _name(self, _flags: int, args: list[Value]) -> Value:
        self._count(args, 0)
        return commsg.bstr(self.name)

    async def _item(self, flags: int, args: list[Value]) -> Value:
        if flags & proto.COM_PUT:
            self._count(args, 2)
            self.items[args[0].value] = args[1]
            return commsg.empty()
        self._count(args, 1)
        return self.items.get(args[0].value, commsg.empty())

    async def _cells(self, _flags: int, args: list[Value]) -> Value:
        self._count(args, 2)
        return commsg.bstr(f"R{args[0].value}C{args[1].value}")

    async def _child(self, _flags: int, args: list[Value]) -> Value:
        self._count(args, 0)
        return objref(self.child())

    async def _fail(self, _flags: int, _args: list[Value]) -> Value:
        raise ComFailure(
            DISP_E_EXCEPTION,
            info=Info(
                1004,
                0x800A03EC,
                "Test Server",
                "The method failed: za\u017c\u00f3\u0142\u0107",
                "C:\\TEST\\TEST.HLP",
                77,
            ),
        )

    async def _fault(self, _flags: int, _args: list[Value]) -> Value:
        raise ComFailure(RPC_E_SERVERFAULT, fault=ACCESS_VIOLATION)

    async def _broken(self, _flags: int, _args: list[Value]) -> Value:
        """An error whose function for the EXCEPINFO raises an exception."""
        raise ComFailure(DISP_E_EXCEPTION, fault=ACCESS_VIOLATION)

    async def _unsigned(self, _flags: int, _args: list[Value]) -> Value:
        if self.unsigned == "badvartype":
            # Invoke names an argument, which the daemon does not read
            # for this HRESULT.
            raise ComFailure(DISP_E_BADVARTYPE, arg=0)
        if self.unsigned == "unsupported":
            return commsg.unsupported(VT_UI2)
        return commsg.coerced(VT_UI2, "65535")

    async def _wait(self, _flags: int, args: list[Value]) -> Value:
        """Waits for `gate`; `what` chooses the result."""
        self._count(args, 0, 1)
        what = args[0].value if args else "value"
        await self.gate.wait()
        if self.dead:
            raise ComFailure(CALL_FAILED)
        if what == "object":
            return objref(self.child())
        if what == "objects":
            return commsg.array([objref(self.child()), objref(self.child())])
        if what == "fail":
            return await self._fail(0, [])
        return commsg.bstr("late")

    async def _describe(self, _flags: int, args: list[Value]) -> Value:
        return commsg.bstr(",".join(commsg.TAG_NAMES[arg.tag] for arg in args))

    async def _many(self, _flags: int, args: list[Value]) -> Value:
        self._count(args, 1)
        count = args[0].value
        assert isinstance(count, int)
        return commsg.array([objref(self.child()) for _ in range(count)])

    async def _quit(self, _flags: int, _args: list[Value]) -> Value:
        self.quit = True
        return commsg.empty()

    async def _tag(self, flags: int, args: list[Value]) -> Value:
        if flags & proto.COM_PUT:
            self._count(args, 1)
            # The value before, which a put alone does not ask for.
            before, self.tag = self.tag, args[0]
            return before
        return self.tag

    async def _version(self, _flags: int, _args: list[Value]) -> Value:
        return commsg.i4(3)

    async def _base_release(self, _flags: int, _args: list[Value]) -> Value:
        return commsg.i4(1)

    def type_members(self) -> list[bytes]:
        """The members of COM_MEMBERS: the functions, then the variables."""
        functions, variables = [], []
        for member in self.members:
            if member.restricted or member.dispid in BASE_IDS:
                continue
            names = (member.name, *member.params)
            if member.variable:
                variables.append(_member_entry(member, member.kinds, 0, (member.name,)))
                continue
            for kind in (
                proto.COM_METHOD,
                proto.COM_GET,
                proto.COM_PUT,
                proto.COM_PUTREF,
            ):
                if member.kinds & kind:
                    # A put function has one parameter more, the new value;
                    # the type information has no name for it here.
                    extra = 1 if kind & _PUTS else 0
                    functions.append(
                        _member_entry(member, kind, len(member.params) + extra, names)
                    )
        return functions + variables


def _member_entry(
    member: Member, kinds: int, nparams: int, names: tuple[str, ...]
) -> bytes:
    entry = struct.pack(
        "<iHHHhH", member.dispid, kinds, member.vt, nparams, member.nopt, len(names)
    )
    return entry + b"".join(str16(name) for name in names)


@dataclass
class ComClass:
    """A class that COM_CREATE can make objects of."""

    name: str
    contexts: int
    clsid: str = ""
    dispatch: bool = True
    typeinfo: bool = True
    # CoCreateInstance waits for this event when there is one.
    gate: asyncio.Event | None = None
    # CoCreateInstance fails with RPC_S_SERVER_UNAVAILABLE, the HRESULT
    # that OLE returns for a server process that it cannot reach.
    unavailable: bool = False

    def make(self) -> FakeObject:
        return FakeObject(self.name, typeinfo=self.typeinfo)


@dataclass(frozen=True)
class Call:
    """One call of a member that the worker made."""

    obj: FakeObject
    member: str
    flags: int
    args: tuple[Value, ...]
    lcid: int


@dataclass(eq=False)
class _Entry:
    obj: FakeObject
    conn: object
    state: str


@dataclass(eq=False)
class _Job:
    conn: object
    req: Request
    state: str = QUEUED
    # The request has its response, or gets none.
    answered: bool = False
    timer: asyncio.TimerHandle | None = None
    # Handles that the job made.
    new: list[int] = field(default_factory=list)


@dataclass(eq=False)
class _Late:
    """The late result of a session."""

    conn: object
    req_id: int
    cmd_id: int
    status: int
    payload: bytes
    handles: list[int]


class FakeCom:
    """Classes, objects, handles and the com worker of the fake guest."""

    def __init__(self, owner: Owner, respond: Respond) -> None:
        self.owner = owner
        self._respond = respond
        self.classes = [
            ComClass(INPROC, proto.COM_CTX_INPROC, INPROC_CLSID),
            ComClass(LOCAL, proto.COM_CTX_LOCAL),
            ComClass(NO_DISPATCH, proto.COM_CTX_INPROC, dispatch=False),
            ComClass(NO_TYPEINFO, proto.COM_CTX_INPROC, typeinfo=False),
        ]
        # Objects that running programs registered, by the name of the class.
        self.active: dict[str, FakeObject] = {}
        # Records for tests: every request, every object that COM_CREATE
        # made, every call of a member, every object that was released.
        self.requests: list[Request] = []
        self.created: list[FakeObject] = []
        self.invoked: list[Call] = []
        self.released: list[FakeObject] = []
        self._queue: deque[_Job] = deque()
        self._running: _Job | None = None
        self._task: asyncio.Task[None] | None = None
        self._ended: list[object] = []
        self._late: _Late | None = None
        self.late_unread = False
        # True: the daemon has no memory for the arguments of a COM_INVOKE.
        self.no_memory = False
        self._table: dict[int, _Entry] = {}
        self._gens: list[int] = []
        self._next = 0
        # Not 0: the number of the next handle that the worker makes. The
        # counters of a worker start at random values, so a number of an
        # earlier worker can come again.
        self.reuse_next = 0
        self._new_worker()

    # -- controls and records for tests -----------------------------------

    def find_class(self, name: str) -> ComClass:
        for known in self.classes:
            if name.lower() in (known.name.lower(), known.clsid.lower()):
                return known
        raise KeyError(name)

    @property
    def refuses(self) -> bool:
        """A call runs whose request was answered or whose session ended.

        A request gets E_BUSY at once for that time (jobs_refuses() of
        src/daemon/jobs.c).
        """
        running = self._running
        return running is not None and running.answered

    @property
    def busy(self) -> bool:
        """The worker is occupied (HEALTH_COM_BUSY)."""
        return self.refuses or bool(self._ended)

    @property
    def held(self) -> dict[int, FakeObject]:
        """The handles of the session, with their objects."""
        return {
            handle: entry.obj
            for handle, entry in self._table.items()
            if entry.state == LIVE
        }

    @property
    def entries(self) -> int:
        """Entries of the table of handles in any state."""
        return len(self._table)

    @property
    def queued(self) -> int:
        """Requests that wait for the worker and have no response yet."""
        return sum(1 for job in self._queue if not job.answered)

    def waiting(self, conn: object) -> int:
        """Requests of a connection that have no response yet."""
        jobs = [*self._queue, self._running]
        return sum(
            1
            for job in jobs
            if job is not None and job.conn is conn and not job.answered
        )

    def cancel(self, conn: object, req_id: int) -> bool:
        """SYS_CANCEL of a COM request; True when it had no response yet."""
        for job in [*self._queue, self._running]:
            if job is None or job.conn is not conn or job.req.req_id != req_id:
                continue
            if job.answered:
                return False
            job.answered = True
            # A request that has started goes on: its answer is E_TIMEOUT.
            started = job.state == RUNNING
            self._respond(
                conn, job.req, b"", proto.E_TIMEOUT if started else proto.E_CANCELLED
            )
            return True
        return False

    def cancel_queued(self) -> int:
        """Cancels the requests that wait for the worker; returns how many.

        Each is answered with E_CANCELLED, as after a SYS_CANCEL with its
        id, and is never run.
        """
        waiting = [job for job in self._queue if not job.answered]
        for job in waiting:
            self.cancel(job.conn, job.req.req_id)
        return len(waiting)

    # -- the life of the worker -------------------------------------------

    def _new_worker(self) -> None:
        """The table of a new worker process: other handles than before."""
        self._table = {}
        self._gens = [random.randint(1, GEN_MASK) for _ in range(proto.COM_MAX_HANDLES)]
        self._next = 0

    def restart(self) -> None:
        """The worker process ended: nothing of it is left."""
        self.stop()
        self._queue.clear()
        self._running = None
        self._ended = []
        self._late = None
        self.late_unread = False
        self._new_worker()

    def stop(self) -> None:
        for job in [*self._queue, self._running]:
            if job is not None and job.timer is not None:
                job.timer.cancel()
        task, self._task = self._task, None
        if task is not None:
            task.cancel()

    async def close(self) -> None:
        """Stops the worker and waits until its task has ended."""
        task = self._task
        self.stop()
        if task is not None:
            with contextlib.suppress(asyncio.CancelledError):
                await task

    def session_ended(self, conn: object) -> None:
        """Abandons the requests of a connection and releases its objects."""
        owns = any(entry.conn is conn for entry in self._table.values())
        jobs = [
            job
            for job in [*self._queue, self._running]
            if job is not None and job.conn is conn
        ]
        late = self._late is not None and self._late.conn is conn
        if not (owns or jobs or late):
            return
        for job in jobs:
            # No response goes to a connection that ended. A request that
            # runs goes on, and the worker is occupied until it returns.
            job.answered = True
        self._ended.append(conn)
        self._start()

    # -- requests -----------------------------------------------------------

    def handle(self, conn: object, req: Request) -> None:
        """Takes one COM request; the answer comes at once or from the worker."""
        self.requests.append(req)
        if not self.owner.caps & proto.CAP_COM:
            self._respond(conn, req, b"", proto.E_UNSUPPORTED)
            return
        if self.owner.ui_stalled:
            self._respond(conn, req, b"", proto.E_UI_STALLED)
            return
        if self.refuses:
            self._respond(conn, req, b"", proto.E_BUSY)
            return
        job = _Job(conn, req)
        timeout = min(req.timeout_ms or proto.DEFAULT_TIMEOUT_MS, proto.MAX_TIMEOUT_MS)
        loop = asyncio.get_running_loop()
        job.timer = loop.call_later(self.owner.guest_s(timeout), self._deadline, job)
        self._queue.append(job)
        self._start()

    def _deadline(self, job: _Job) -> None:
        """The deadline of a request passed before its response."""
        if job.answered or job.state == DONE:
            return
        job.answered = True
        if job.state == RUNNING:
            # Started: the call goes on, and its response becomes the late
            # result.
            status = proto.E_TIMEOUT
        else:
            # Not started: the request is never run.
            status = proto.E_UI_STALLED if self.owner.ui_stalled else proto.E_BUSY
        self._respond(job.conn, job.req, b"", status)

    def _start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._work())

    async def _work(self) -> None:
        """The com worker: the ended sessions, then one request at a time."""
        try:
            while self._queue or self._ended:
                # Before a request starts: it finds no object of a session
                # that ended before it was queued.
                for conn in list(self._ended):
                    await self._release_session(conn)
                    self._ended.remove(conn)
                if self._queue:
                    job = self._queue.popleft()
                    if not job.answered:
                        await self._run(job)
        finally:
            if self._task is asyncio.current_task():
                self._task = None

    async def _run(self, job: _Job) -> None:
        job.state = RUNNING
        self._running = job
        handlers = {
            proto.COM_CREATE: self._create,
            proto.COM_GET_ACTIVE: self._get_active,
            proto.COM_RELEASE: self._release_command,
            proto.COM_INVOKE: self._invoke,
            proto.COM_MEMBERS: self._members,
            proto.COM_RESULT: self._result,
        }
        status, payload = proto.OK, b""
        try:
            payload = await handlers[job.req.cmd_id](job, Cursor(job.req.payload))
        except PayloadError:
            status = proto.E_BAD_ARGS
        except _Refused as refused:
            status, payload = refused.status, refused.payload
        except ComFailure as failure:
            status, payload = proto.E_HRESULT, failure_payload(failure)
        # A response stays COM_RESULT_OVERHEAD below the largest one, so
        # that the response of COM_RESULT can carry it as a late result.
        room = self.owner.max_response
        if job.req.cmd_id != proto.COM_RESULT:
            room -= proto.COM_RESULT_OVERHEAD
        if len(payload) > room:
            status, payload = proto.E_TOO_LARGE, b""
        job.state = DONE
        if job.timer is not None:
            job.timer.cancel()
        # The worker is occupied until the response is sent or kept.
        try:
            await self._finish(job, status, payload)
        finally:
            self._running = None

    async def _finish(self, job: _Job, status: int, payload: bytes) -> None:
        """Sends the response of a job, or keeps it as the late result."""
        ended = job.conn in self._ended
        keep = status == proto.OK and not ended
        if not keep:
            # The response does not carry the objects, or nobody gets it.
            await self._drop(job.new)
            job.new = []
        if ended:
            return
        if not job.answered:
            job.answered = True
            for handle in job.new:
                self._table[handle].state = LIVE
            self._respond(job.conn, job.req, payload, status)
            return
        if job.req.cmd_id == proto.COM_RESULT:
            return
        # The request was answered with E_TIMEOUT. Its response replaces
        # the late result of the session; the objects of a result that no
        # COM_RESULT returned are released.
        await self._drop_late()
        for handle in job.new:
            self._table[handle].state = LATE
        self._late = _Late(
            job.conn, job.req.req_id, job.req.cmd_id, status, payload, list(job.new)
        )
        self.late_unread = True

    async def _drop_late(self) -> None:
        late, self._late = self._late, None
        self.late_unread = False
        if late is not None:
            await self._drop([h for h in late.handles if self._state(h) == LATE])

    async def _release_session(self, conn: object) -> None:
        if self._late is not None and self._late.conn is conn:
            await self._drop_late()
        await self._drop([h for h, entry in self._table.items() if entry.conn is conn])

    def _state(self, handle: int) -> str:
        entry = self._table.get(handle)
        return "" if entry is None else entry.state

    async def _drop(self, handles: list[int]) -> None:
        """Releases the objects of handles that no client gets or holds."""
        for handle in handles:
            if handle in self._table:
                with contextlib.suppress(ComFailure):
                    await self._release(self._take(handle))

    # -- handles ------------------------------------------------------------

    def _new_handle(self, job: _Job, obj: FakeObject) -> int:
        """Makes the handle of an object of a response."""
        if len(self._table) >= proto.COM_MAX_HANDLES:
            raise _Refused(proto.E_TOO_LARGE)
        used = {handle & ((1 << INDEX_BITS) - 1) for handle in self._table}
        index = next(
            (self._next + step) % proto.COM_MAX_HANDLES
            for step in range(proto.COM_MAX_HANDLES)
            if (self._next + step) % proto.COM_MAX_HANDLES not in used
        )
        self._next = index + 1
        handle = (self._gens[index] << INDEX_BITS) | index
        if self.reuse_next:
            handle, self.reuse_next = self.reuse_next, 0
        self._table[handle] = _Entry(obj, job.conn, NEW)
        obj.refs += 1
        job.new.append(handle)
        return handle

    def _find(self, job: _Job, handle: int) -> FakeObject:
        """The object of a handle of the session of the job."""
        entry = self._table.get(handle)
        if entry is None or entry.state != LIVE or entry.conn is not job.conn:
            raise _Refused(proto.E_BAD_ARGS)
        return entry.obj

    def _take(self, handle: int) -> FakeObject:
        """Ends a handle; the next object at its place gets another one."""
        entry = self._table.pop(handle)
        index = handle & ((1 << INDEX_BITS) - 1)
        self._gens[index] = self._gens[index] % GEN_MASK + 1
        return entry.obj

    async def _release(self, obj: FakeObject) -> None:
        """Release of one reference; it can wait for the server."""
        if obj.release_gate is not None and not obj.dead:
            await obj.release_gate.wait()
        obj.refs -= 1
        self.released.append(obj)
        if obj.release_fault:
            failure = ComFailure(RPC_E_SERVERFAULT, fault=obj.release_fault)
            failure.step = proto.COM_STEP_RELEASE
            raise failure

    def _import(self, job: _Job, value: Value) -> Value:
        """An argument with the objects of its handles."""
        content = value.value
        if isinstance(content, Array):
            items = tuple(self._import(job, item) for item in content.items)
            return Value(value.tag, Array(content.bounds, items))
        if value.tag != proto.COM_V_DISPATCH:
            return value
        assert isinstance(content, int)
        return objref(self._find(job, content) if content else None)

    def _export(self, job: _Job, value: Value) -> Value:
        """A result with a new handle for every object."""
        content = value.value
        if isinstance(content, Array):
            items = tuple(self._export(job, item) for item in content.items)
            return Value(value.tag, Array(content.bounds, items))
        if value.tag != proto.COM_V_DISPATCH:
            return value
        if content is None:
            return commsg.dispatch(0)
        assert isinstance(content, FakeObject)
        if content.query_fault:
            failure = ComFailure(RPC_E_SERVERFAULT, fault=content.query_fault)
            failure.step = proto.COM_STEP_QUERY
            raise failure
        return commsg.dispatch(self._new_handle(job, content))

    def _allowed(self) -> None:
        if not self.owner.write_classes & proto.W_GENERAL:
            raise _Refused(proto.E_DENIED)

    # -- commands -----------------------------------------------------------

    @staticmethod
    def _class_name(cursor: Cursor) -> str:
        data = cursor.str_bytes()
        if not data or len(data) % 2 or len(data) // 2 > MAX_CLASS:
            raise _Refused(proto.E_BAD_ARGS)
        name = data.decode("utf-16-le", "surrogatepass")
        if "\x00" in name:
            raise _Refused(proto.E_BAD_ARGS)
        return name

    def _class(self, name: str) -> ComClass:
        try:
            return self.find_class(name)
        except KeyError:
            failure = ComFailure(CO_E_CLASSSTRING)
            failure.step = proto.COM_STEP_CLASS
            raise failure from None

    async def _create(self, job: _Job, cursor: Cursor) -> bytes:
        name = self._class_name(cursor)
        context = cursor.u32()
        cursor.expect_end()
        if context & ~(proto.COM_CTX_INPROC | proto.COM_CTX_LOCAL):
            raise _Refused(proto.E_BAD_ARGS)
        self._allowed()
        known = self._class(name)
        try:
            if not known.contexts & (
                context or proto.COM_CTX_INPROC | proto.COM_CTX_LOCAL
            ):
                raise ComFailure(REGDB_E_CLASSNOTREG)
            if known.unavailable:
                raise ComFailure(RPC_S_SERVER_UNAVAILABLE)
            if known.gate is not None:
                await known.gate.wait()
        except ComFailure as failure:
            failure.step = proto.COM_STEP_CREATE
            raise
        if not known.dispatch:
            failure = ComFailure(E_NOINTERFACE)
            failure.step = proto.COM_STEP_QUERY
            raise failure
        obj = known.make()
        self.created.append(obj)
        return struct.pack("<I", self._new_handle(job, obj))

    async def _get_active(self, job: _Job, cursor: Cursor) -> bytes:
        name = self._class_name(cursor)
        cursor.expect_end()
        self._allowed()
        known = self._class(name)
        obj = self.active.get(known.name)
        if obj is None:
            failure = ComFailure(MK_E_UNAVAILABLE)
            failure.step = proto.COM_STEP_CREATE
            raise failure
        return struct.pack("<I", self._new_handle(job, obj))

    async def _release_command(self, job: _Job, cursor: Cursor) -> bytes:
        handle = cursor.u32()
        cursor.expect_end()
        self._find(job, handle)
        # The handle is used up when the command starts.
        await self._release(self._take(handle))
        return b""

    async def _invoke(self, job: _Job, cursor: Cursor) -> bytes:
        handle, flags, lcid = cursor.u32(), cursor.u16(), cursor.u32()
        dispid = cursor.i32()
        name_bytes = cursor.str_bytes()
        nargs = cursor.u16()
        if (
            flags == 0
            or flags & ~_ALL_FLAGS
            or len(name_bytes) % 2
            or nargs > proto.COM_MAX_ARGS
            or (flags & _PUTS and nargs == 0)
        ):
            raise _Refused(proto.E_BAD_ARGS)
        args = [commsg.parse_value(cursor, request=True) for _ in range(nargs)]
        cursor.expect_end()
        name = name_bytes.decode("utf-16-le", "surrogatepass")
        if "\x00" in name:
            raise _Refused(proto.E_BAD_ARGS)
        self._allowed()
        obj = self._find(job, handle)
        args = [self._import(job, arg) for arg in args]
        if self.no_memory:
            raise _Refused(proto.E_WIN32, struct.pack("<I", ERROR_NOT_ENOUGH_MEMORY))
        try:
            if name:
                dispid = obj.dispid_of(name)
        except ComFailure as failure:
            failure.step = proto.COM_STEP_NAME
            raise
        if dispid in BASE_IDS:
            # After the object was asked for the id of a name; the member
            # is not called.
            raise _Refused(proto.E_BAD_ARGS)
        called = next(
            (member.name for member in obj.members if member.dispid == dispid), ""
        )
        self.invoked.append(Call(obj, called, flags, tuple(args), lcid))
        try:
            result = await obj.invoke(dispid, flags, args)
        except ComFailure as failure:
            failure.step = proto.COM_STEP_INVOKE
            if failure.hresult not in (DISP_E_TYPEMISMATCH, DISP_E_PARAMNOTFOUND):
                # The daemon reads the argument that Invoke named for these
                # two only.
                failure.arg = None
            raise
        if not flags & (proto.COM_METHOD | proto.COM_GET):
            # With a put alone the daemon asks the member for no result.
            result = commsg.empty()
        value = commsg.pack_value(self._export(job, result), request=False)
        return struct.pack("<i", dispid) + value

    async def _members(self, job: _Job, cursor: Cursor) -> bytes:
        handle, max_items = cursor.u32(), cursor.u32()
        cursor.expect_end()
        obj = self._find(job, handle)
        if not obj.typeinfo:
            failure = ComFailure(E_NOTIMPL)
            failure.step = proto.COM_STEP_TYPEINFO
            raise failure
        if obj.typeinfo_gate is not None:
            # GetTypeInfo is a call to the object and can wait like one.
            await obj.typeinfo_gate.wait()
        entries = obj.type_members()
        limit = max_items or 1000
        return (
            struct.pack("<BH", 1 if len(entries) > limit else 0, TKIND_DISPATCH)
            + str16(obj.type_name)
            + struct.pack("<I", min(len(entries), limit))
            + b"".join(entries[:limit])
        )

    async def _result(self, job: _Job, cursor: Cursor) -> bytes:
        req_id = cursor.u32()
        cursor.expect_end()
        late = self._late
        if late is None or late.conn is not job.conn:
            return struct.pack("<B", proto.COM_RES_NONE)
        if req_id not in (0, late.req_id):
            return struct.pack("<BIH", proto.COM_RES_OTHER, late.req_id, late.cmd_id)
        # The objects of the result are handles of the session from here on.
        for handle in late.handles:
            if self._state(handle) == LATE:
                self._table[handle].state = LIVE
        self.late_unread = False
        head = struct.pack(
            "<BIHH", proto.COM_RES_THIS, late.req_id, late.cmd_id, late.status
        )
        return head + late.payload
