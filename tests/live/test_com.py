"""Live tests of the COM commands (docs/PROTOCOL.md, COM) at the level of
the protocol: frames over a Link. One test calls tools of the bridge:
test_a_tool_of_the_bridge_waits_for_such_a_release_after_its_session_was_replaced.
The tests of the COM tools themselves are in test_com_tools.py.

They need the two test servers that the fixture `com_servers` registers:
MCP9X.ModalSrv (MODALSRV.EXE, a local server that ends with its last
object) and MCP9X.TestSrv (TESTSRV.DLL, an in-process server).

The tests of the deadlines and of the late result use HANG16.EXE as
well, a 16-bit program that holds Win16Mutex for a time, and one test of
COM_MEMBERS uses COMPROBE.EXE as a second client of the local server.

The members of the test object are described at the top of
src/fixtures/testobj.c.
"""

from __future__ import annotations

import asyncio
import contextlib
import struct
import time
from typing import TYPE_CHECKING

import pytest
from conftest import LinkClosed, seen_in_this_run
from mcp9x_bridge import auth, commsg, fsmsg, procmsg, proto, regmsg, sysmsg, uimsg
from mcp9x_bridge.text import codec_for_codepage
from test_jobs import (
    FRAMES_PER_PASS,
    PING_GAP_S,
    frames_within,
    responses,
    send_together,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    from conftest import ComServers, Guest, GuestRun, Link, NextWorker, OpenLink
    from mcp9x_bridge.commsg import Value
    from mcp9x_bridge.frame import Frame

LOCAL = "MCP9X.ModalSrv"
INPROC = "MCP9X.TestSrv"
INPROC_CLSID = "{C62DC525-ECFC-4EBB-86B5-8D6F8E9D09FD}"

MK_E_UNAVAILABLE = 0x800401E3
E_INVALIDARG = 0x80070057
RPC_E_CALL_REJECTED = 0x80010001
RPC_E_SERVERFAULT = 0x80010105
# The HRESULTs of RPC_S_CALL_FAILED and RPC_S_SERVER_UNAVAILABLE.
RPC_S_CALL_FAILED = 0x800706BE
RPC_S_SERVER_UNAVAILABLE = 0x800706BA
DISP_E_MEMBERNOTFOUND = 0x80020003
DISP_E_PARAMNOTFOUND = 0x80020004
DISP_E_TYPEMISMATCH = 0x80020005
DISP_E_UNKNOWNNAME = 0x80020006
DISP_E_BADVARTYPE = 0x80020008
DISP_E_EXCEPTION = 0x80020009
ACCESS_VIOLATION = 0xC0000005
VT_I1 = 16
VT_UI2 = 18
VT_UI4 = 19
VT_UNKNOWN = 13
VT_USERDEFINED = 29
VT_BYREF_I4 = 0x4003
VT_ARRAY_VARIANT = 0x200C
# Exit code of a worker that an unhandled exception ended (src/daemon/mcp9x.h).
EXIT_FAULT = 81

U32 = struct.Struct("<I")
# hresult, step, fault, arg, has_info (docs/PROTOCOL.md, COM, "Errors")
FAILURE = struct.Struct("<IBIIB")
NO_ARG = 0xFFFFFFFF

# Seconds for one answer. The first creation of a local server starts a
# process and took up to 2.6 s on the test systems (docs/TESTING.md, M2).
ANSWER_S = 30.0
ANSWER_MS = 20000


def class_field(name: str) -> bytes:
    data = name.encode("utf-16-le")
    return struct.pack("<H", len(data)) + data


def create_request(name: str, context: int = 0) -> bytes:
    return class_field(name) + U32.pack(context)


def create(link: Link, name: str, context: int = 0) -> int:
    """COM_CREATE that must succeed; returns the handle."""
    answer = link.call(proto.COM_CREATE, create_request(name, context), ANSWER_MS)
    assert answer.status == proto.OK, answer.describe()
    (handle,) = U32.unpack(answer.payload)
    assert handle != 0
    return handle


def release(link: Link, handle: int) -> Frame:
    return link.call(proto.COM_RELEASE, U32.pack(handle), ANSWER_MS)


def released(link: Link, handle: int) -> None:
    """COM_RELEASE that must succeed."""
    answer = release(link, handle)
    assert answer.status == proto.OK, answer.describe()
    assert answer.payload == b""


def failure(answer: Frame) -> tuple[int, int]:
    """The HRESULT and the step of an E_HRESULT answer without EXCEPINFO."""
    assert answer.status == proto.E_HRESULT, answer.describe()
    hresult, step, fault, arg, has_info = FAILURE.unpack(answer.payload)
    assert hresult & 0x80000000, f"{hresult:#010x} is no failure"
    assert (fault, arg, has_info) == (0, NO_ARG, 0)
    return hresult, step


def codec_of(link: Link) -> str:
    assert link.hello is not None
    return codec_for_codepage(link.hello.ansi_cp)


def server_pids(link: Link) -> list[int]:
    """Process ids of the MODALSRV.EXE processes on the guest."""
    answer = link.call(proto.PROC_LIST)
    assert answer.status == proto.OK, answer.describe()
    return [
        int(str(process["pid"]))
        for process in procmsg.parse_proc_list(answer.payload, codec_of(link))
        if ("\\" + str(process["exe"]).upper()).endswith("\\MODALSRV.EXE")
    ]


def wait_for_no_server(link: Link, seconds: float = 15.0) -> bool:
    deadline = time.monotonic() + seconds
    while True:
        if not server_pids(link):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.25)


def health_flags(link: Link) -> int:
    answer = link.call(proto.SYS_HEALTH)
    assert answer.status == proto.OK, answer.describe()
    return int(struct.unpack_from("<I", answer.payload, 20)[0])


def worker_restarts(link: Link) -> tuple[int, int]:
    """`restarts` and `last_exit` of SYS_HEALTH."""
    answer = link.call(proto.SYS_HEALTH)
    assert answer.status == proto.OK, answer.describe()
    (restarts,) = struct.unpack_from("<I", answer.payload, 16)
    (last_exit,) = struct.unpack_from("<I", answer.payload, 32)
    return int(restarts), int(last_exit)


@pytest.fixture
def com(com_servers: ComServers, open_link: OpenLink, secret: bytes) -> Iterator[Link]:
    """A session for COM commands, with the test servers registered.

    The session before this one ended a few milliseconds ago, and the com
    worker can still release what that session held. The fixture does not
    wait for it: the first COM request of the test waits in the daemon
    until the release is made (docs/PROTOCOL.md, "Deadlines and the late
    result").

    After the test no MODALSRV.EXE may run: a server that a test left
    behind would serve the objects of the next test (docs/TESTING.md, M6).
    """
    link = open_link()
    link.timeout = ANSWER_S
    link.login(secret)
    yield link
    gone = False
    # A session that still holds an object of the server: ending the
    # session releases it.
    link.close()
    with contextlib.suppress(OSError, AssertionError):
        check = open_link()
        check.timeout = ANSWER_S
        check.login(secret)
        gone = wait_for_no_server(check)
        if not gone:
            for pid in server_pids(check):
                check.call(proto.PROC_KILL, procmsg.pack_proc_kill(pid, 99))
        check.close()
    assert gone, "a MODALSRV.EXE process was left after the test"


# ---- creation and release ---------------------------------------------


def test_the_hello_reports_the_com_commands(com: Link) -> None:
    assert com.hello is not None
    assert com.hello.caps & proto.CAP_COM


@pytest.mark.parametrize("name", [INPROC, INPROC_CLSID, INPROC_CLSID.lower()])
def test_create_and_release_in_process(com: Link, name: str) -> None:
    handle = create(com, name)
    released(com, handle)
    # The handle was used up by the release.
    assert release(com, handle).status == proto.E_BAD_ARGS


@pytest.mark.parametrize("context", [0, proto.COM_CTX_LOCAL])
def test_a_local_server_runs_while_its_object_is_held(com: Link, context: int) -> None:
    assert server_pids(com) == []
    handle = create(com, LOCAL, context)
    assert len(server_pids(com)) == 1
    released(com, handle)
    assert wait_for_no_server(com), "MODALSRV.EXE runs on after the release"


def test_every_object_has_a_handle_of_its_own(com: Link) -> None:
    handles = [create(com, INPROC) for _ in range(4)]
    assert len(set(handles)) == 4
    # Released in another order than created.
    for handle in (handles[2], handles[0], handles[3], handles[1]):
        released(com, handle)
    for handle in handles:
        assert release(com, handle).status == proto.E_BAD_ARGS


def test_a_new_object_does_not_get_a_released_handle(com: Link) -> None:
    seen: set[int] = set()
    for _ in range(8):
        handle = create(com, INPROC)
        assert handle not in seen
        seen.add(handle)
        released(com, handle)


def test_two_objects_of_a_local_server_share_its_process(com: Link) -> None:
    first = create(com, LOCAL)
    second = create(com, LOCAL)
    assert len(server_pids(com)) == 1
    released(com, first)
    # The server ends with its last object, not with the first release.
    time.sleep(1.0)
    assert len(server_pids(com)) == 1
    released(com, second)
    assert wait_for_no_server(com), "MODALSRV.EXE runs on after the last release"


# ---- failures -----------------------------------------------------------


def test_create_of_an_unknown_class(com: Link) -> None:
    answer = com.call(proto.COM_CREATE, create_request("MCP9X.NoSuchClass"), ANSWER_MS)
    _, step = failure(answer)
    assert step == proto.COM_STEP_CLASS
    # Text in braces that is no CLSID.
    answer = com.call(
        proto.COM_CREATE,
        create_request("{00000000-1111-2222-3333-44445555666"),
        ANSWER_MS,
    )
    _, step = failure(answer)
    assert step == proto.COM_STEP_CLASS
    # A CLSID that no class has: the text is valid, the creation fails.
    answer = com.call(
        proto.COM_CREATE,
        create_request("{00000000-1111-2222-3333-444455556666}"),
        ANSWER_MS,
    )
    _, step = failure(answer)
    assert step == proto.COM_STEP_CREATE


@pytest.mark.parametrize(
    ("name", "context"),
    [(INPROC, proto.COM_CTX_LOCAL), (LOCAL, proto.COM_CTX_INPROC)],
    ids=["dll-as-local", "exe-as-inproc"],
)
def test_create_in_a_context_that_the_class_does_not_have(
    com: Link, name: str, context: int
) -> None:
    answer = com.call(proto.COM_CREATE, create_request(name, context), ANSWER_MS)
    _, step = failure(answer)
    assert step == proto.COM_STEP_CREATE
    assert server_pids(com) == []


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        class_field(INPROC),
        class_field(INPROC) + b"\x00\x00\x00",
        create_request(INPROC) + b"\x00",
        create_request(""),
        # An odd number of bytes is no UTF-16 text.
        struct.pack("<H", 3) + b"abc" + U32.pack(0),
        # A character 0 inside the name.
        create_request("MCP9X\x00TestSrv"),
        create_request("A" * 128),
        # CLSCTX_INPROC_HANDLER and CLSCTX_REMOTE_SERVER are not offered.
        create_request(INPROC, 0x02),
        create_request(INPROC, 0x10),
        create_request(INPROC, 0x80000001),
    ],
    ids=[
        "empty",
        "no-context",
        "short-context",
        "byte-after",
        "empty-class",
        "odd-length",
        "nul-in-class",
        "long-class",
        "inproc-handler",
        "remote-server",
        "high-bit",
    ],
)
def test_create_requests_that_are_not_valid(com: Link, payload: bytes) -> None:
    answer = com.call(proto.COM_CREATE, payload, ANSWER_MS)
    assert answer.status == proto.E_BAD_ARGS, answer.describe()
    assert answer.payload == b""


@pytest.mark.parametrize(
    "payload",
    [b"", b"\x01\x00\x00", U32.pack(1) + b"\x00", U32.pack(0), U32.pack(0x12345678)],
    ids=["empty", "short", "byte-after", "zero", "never-given"],
)
def test_release_requests_that_are_not_valid(com: Link, payload: bytes) -> None:
    answer = com.call(proto.COM_RELEASE, payload, ANSWER_MS)
    assert answer.status == proto.E_BAD_ARGS, answer.describe()


def test_a_value_near_a_handle_is_no_handle(com: Link) -> None:
    handle = create(com, INPROC)
    # The same entry of the table with another generation, and other
    # entries with this generation.
    for other in (handle ^ 0x400, handle ^ 0x80000000, handle ^ 1, handle ^ 0x200):
        assert release(com, other).status == proto.E_BAD_ARGS
    released(com, handle)


# ---- the end of a session -----------------------------------------------


def not_busy(link: Link, cmd_id: int, payload: bytes, seconds: float = 15.0) -> Frame:
    """Repeats a COM request while the answer is E_BUSY.

    A call that was running when its session ended occupies the com
    worker until it returns, and the daemon refuses COM requests for that
    time.
    """
    deadline = time.monotonic() + seconds
    while True:
        answer = link.call(cmd_id, payload, ANSWER_MS)
        if answer.status != proto.E_BUSY or time.monotonic() >= deadline:
            return answer
        time.sleep(0.1)


def test_the_objects_of_a_replaced_session_are_released(
    com: Link, open_link: OpenLink, secret: bytes
) -> None:
    local = create(com, LOCAL)
    inproc = create(com, INPROC)
    assert len(server_pids(com)) == 1

    # The login of a second connection ends the first session.
    second = open_link()
    second.timeout = ANSWER_S
    second.login(secret)
    com.read_until_closed(10.0)
    # The requests wait for the release of the two objects; none is
    # refused for it.
    for handle in (local, inproc):
        answer = release(second, handle)
        assert answer.status == proto.E_BAD_ARGS, answer.describe()
    assert wait_for_no_server(second), "the object of the ended session is held"
    assert not health_flags(second) & proto.HEALTH_COM_BUSY
    # The second session gets objects of its own.
    released(second, create(second, INPROC))


def test_the_objects_of_a_closed_session_are_released(
    com: Link, open_link: OpenLink, secret: bytes
) -> None:
    create(com, LOCAL)
    assert len(server_pids(com)) == 1
    com.close()

    second = open_link()
    second.timeout = ANSWER_S
    second.login(secret)
    assert wait_for_no_server(second), "the object of the closed session is held"
    released(second, create(second, INPROC))


def test_a_handle_of_an_earlier_worker_is_no_handle(
    com: Link, next_worker: NextWorker
) -> None:
    assert com.hello is not None
    if not com.hello.caps & proto.CAP_DEBUG:
        pytest.skip("the daemon is not a debug build (no CAP_DEBUG)")
    # An in-process object: the server of a local one could outlive the
    # worker and would be found by the next test.
    old = create(com, INPROC)
    # Not 0 and not 78: after those codes the supervisor starts no worker.
    assert com.call(proto.DBG_EXIT, U32.pack(43)).status == proto.OK
    com.read_until_closed(15.0)

    link = next_worker(60.0)
    link.timeout = ANSWER_S
    assert release(link, old).status == proto.E_BAD_ARGS
    # The generations start at random values in each worker. When this
    # test makes the first object of the first worker too, both objects
    # have the same entry of the table, and the handles are the same once
    # in about four million runs (22 bits of generation). After other
    # tests the entries differ, and so do the handles.
    new = create(link, INPROC)
    assert new != old
    released(link, new)


def test_a_release_without_memory_for_its_job_keeps_the_handle(com: Link) -> None:
    assert com.hello is not None
    if not com.hello.caps & proto.CAP_DEBUG:
        pytest.skip("the daemon is not a debug build (no CAP_DEBUG)")
    handle = create(com, INPROC)
    assert com.call(proto.DBG_JOB_NOMEM).status == proto.OK
    # The status of a COM request that was not run: the client keeps the
    # handle. E_TOO_LARGE, which the other workers answer here, would say
    # that the release was made.
    refused = release(com, handle)
    assert refused.status == proto.E_BUSY, refused.describe()
    assert refused.payload == b""
    assert not health_flags(com) & proto.HEALTH_COM_BUSY
    released(com, handle)
    assert release(com, handle).status == proto.E_BAD_ARGS


# ---- in-process servers leave the worker ---------------------------------


def move(link: Link, source: str, destination: str) -> Frame:
    payload = fsmsg.pack_fs_move(source, destination, codec_of(link))
    return link.call(proto.FS_MOVE, payload, ANSWER_MS)


def test_an_in_process_server_is_unloaded_after_its_last_object(
    com: Link, com_servers: ComServers
) -> None:
    """The file of TESTSRV.DLL can be renamed after the last release.

    On Windows 95 retail and Windows 98 SE the rename of the file of a
    loaded module failed (docs/TESTING.md, M12), so the rename shows
    whether the worker has the DLL loaded. The test makes that check
    where the daemon reports CAP_WIN9X.
    """
    assert com.hello is not None
    dll = com_servers.path("TESTSRV.DLL")
    parked = com_servers.path("TESTSRV.TMP")
    first = create(com, INPROC)
    second = create(com, INPROC)
    try:
        if com.hello.caps & proto.CAP_WIN9X:
            held = move(com, dll, parked)
            if held.status == proto.OK:
                assert move(com, parked, dll).status == proto.OK
                pytest.fail(
                    "the file of a loaded DLL was renamed: no test of the unload"
                )
        released(com, first)
        if com.hello.caps & proto.CAP_WIN9X:
            assert move(com, dll, parked).status != proto.OK
    finally:
        release(com, second)
    there = move(com, dll, parked)
    assert there.status == proto.OK, there.describe()
    back = move(com, parked, dll)
    assert back.status == proto.OK, back.describe()
    # The server is found and loaded again.
    released(com, create(com, INPROC))


def test_no_server_is_unloaded_while_the_session_holds_an_object(
    com: Link, com_servers: ComServers
) -> None:
    """The worker has OLE unload servers only when the session holds no object.

    The session holds an object of the local server while it makes and
    releases one of TESTSRV.DLL: the file of the DLL stays in use. The
    release of the last object of the session frees the file.
    """
    assert com.hello is not None
    dll = com_servers.path("TESTSRV.DLL")
    parked = com_servers.path("TESTSRV.TMP")
    held = create(com, LOCAL)
    try:
        released(com, create(com, INPROC))
        if com.hello.caps & proto.CAP_WIN9X:
            early = move(com, dll, parked)
            if early.status == proto.OK:
                assert move(com, parked, dll).status == proto.OK
                pytest.fail("TESTSRV.DLL was unloaded while the session held an object")
    finally:
        release(com, held)
    there = move(com, dll, parked)
    assert there.status == proto.OK, there.describe()
    back = move(com, parked, dll)
    assert back.status == proto.OK, back.describe()


# ---- an exception of a server while OLE unloads it ------------------------

INPROC_KEY = f"CLSID\\{INPROC_CLSID}\\InprocServer32"


def set_inproc_value(link: Link, name: str, text: str | None) -> None:
    """Writes a value of the InprocServer32 key of TESTSRV.DLL, or deletes it for None."""
    codec = codec_of(link)
    root = regmsg.root_value("HKCR")
    value = regmsg.pack_reg_value_ref(root, INPROC_KEY, name, codec)
    if text is None:
        link.call(proto.REG_DELETE_VALUE, value)
        assert link.call(proto.REG_GET, value).status != proto.OK
    else:
        data = regmsg.encode_value(regmsg.REG_SZ, text, codec)
        payload = regmsg.pack_reg_set(
            root, INPROC_KEY, name, regmsg.REG_SZ, data, codec
        )
        answer = link.call(proto.REG_SET, payload)
        assert answer.status == proto.OK, answer.describe()


def set_unload_fault(link: Link, kind: str | None) -> None:
    set_inproc_value(link, "UnloadFault", kind)


def guest_tick(link: Link) -> int:
    """`tick` of SYS_HEALTH: the tick count of the guest."""
    answer = link.call(proto.SYS_HEALTH)
    assert answer.status == proto.OK, answer.describe()
    return int(struct.unpack_from("<I", answer.payload, 28)[0])


def daemon_log(link: Link) -> str:
    """The path of the log of the daemon: MCP9X.LOG next to its executable."""
    answer = link.call(proto.SYS_SYSINFO)
    assert answer.status == proto.OK, answer.describe()
    exe = str(sysmsg.parse_sysinfo(answer.payload, codec_of(link))["exe_path"])
    return exe.rpartition("\\")[0] + "\\MCP9X.LOG"


ERROR_FILE_NOT_FOUND = 2


def log_end(link: Link) -> tuple[str, int] | None:
    """The path of the log of the daemon and its size now.

    None when the file is not there: the daemon writes it only with
    Log=1 in MCP9X.INI, and the sample MCP9X.INI of pkg/ has Log=0.
    """
    path = daemon_log(link)
    answer = link.call(proto.FS_STAT, fsmsg.pack_path(path, codec_of(link)))
    if (
        answer.status == proto.E_WIN32
        and struct.unpack_from("<I", answer.payload)[0] == ERROR_FILE_NOT_FOUND
    ):
        return None
    assert answer.status == proto.OK, answer.describe()
    return path, int(str(fsmsg.parse_fs_stat(answer.payload)["size"]))


def log_names_the_fault(link: Link, mark: tuple[str, int] | None, dll: str) -> None:
    """The lines that the log got after `mark` name the exception and the DLL.

    Without a log the run summary says that these lines were not read.
    """
    if mark is None:
        seen_in_this_run(
            "the daemon has no MCP9X.LOG: the lines of the log were not read"
        )
        return
    path, start = mark
    text = read_from(link, path, start).decode(codec_of(link), "replace")
    assert "worker: unhandled exception 0xC0000005" in text
    assert f"the module there is {dll}".upper() in text.upper()


def read_from(link: Link, path: str, offset: int) -> bytes:
    """The bytes of a file from `offset` to its end."""
    data = bytearray()
    while True:
        payload = fsmsg.pack_fs_read(path, offset + len(data), 16384, codec_of(link))
        answer = link.call(proto.FS_READ, payload)
        assert answer.status == proto.OK, answer.describe()
        size, part = fsmsg.parse_fs_read(answer.payload)
        data += part
        if not part or offset + len(data) >= size:
            return bytes(data)


@pytest.mark.parametrize("kind", ["1", "2"], ids=["DllCanUnloadNow", "DllMain"])
def test_an_exception_of_a_server_at_its_unload_ends_the_worker(
    com: Link, com_servers: ComServers, next_worker: NextWorker, kind: str
) -> None:
    """The worker ends when TESTSRV.DLL raises an exception at its unload.

    The value UnloadFault makes the DLL raise an access violation in
    DllCanUnloadNow (1) or in DllMain (2) when OLE unloads it
    (docs/TESTING.md, M13). The worker has OLE unload the server after
    the release of the last object of the session and before it answers
    the request, so the worker that ends holds no object and the release
    gets no response. The supervisor starts the next worker, the log
    names the DLL, and the next worker serves the class again.
    """
    assert com.hello is not None
    if kind == "2" and not com.hello.caps & proto.CAP_WIN9X:
        pytest.skip("no Windows 9x: under Wine this fault raised no exception (M13)")
    dll = com_servers.path("TESTSRV.DLL")
    parked = com_servers.path("TESTSRV.TMP")
    log_mark = log_end(com)
    restarts, _ = worker_restarts(com)
    link = com
    set_unload_fault(com, kind)
    try:
        handle = create(com, INPROC)
        with pytest.raises(LinkClosed):
            release(com, handle)
        link = next_worker(60.0)
        link.timeout = ANSWER_S
        set_unload_fault(link, None)
        assert worker_restarts(link) == (restarts + 1, EXIT_FAULT)
        log_names_the_fault(link, log_mark, dll)
        # The next worker loads the server again and unloads it.
        released(link, create(link, INPROC))
        there = move(link, dll, parked)
        assert there.status == proto.OK, there.describe()
        back = move(link, parked, dll)
        assert back.status == proto.OK, back.describe()
    finally:
        # No later test may find the value.
        try:
            set_unload_fault(link, None)
        except (OSError, AssertionError):
            set_unload_fault(next_worker(60.0), None)


def worker_after(next_worker: NextWorker, restarts: int, seconds: float = 60.0) -> Link:
    """A session with a worker that reports more than `restarts` restarts.

    A login made while a worker is about to end can still reach that
    worker, so the function asks each worker for its count and tries
    again until the count is higher.
    """
    deadline = time.monotonic() + seconds
    while True:
        count = restarts
        try:
            link = next_worker(seconds)
            link.timeout = ANSWER_S
            count, _ = worker_restarts(link)
        except OSError:
            # The worker ended under this connection.
            pass
        if count > restarts:
            return link
        assert time.monotonic() < deadline, f"no worker after restart {restarts}"
        time.sleep(0.25)


def test_an_exception_at_the_unload_after_a_session_end_ends_the_worker(
    com: Link,
    com_servers: ComServers,
    open_link: OpenLink,
    next_worker: NextWorker,
    secret: bytes,
) -> None:
    """An exception of the server of an ended session ends the worker.

    The session holds an object of TESTSRV.DLL, which has UnloadFault 1,
    when the login of a second connection ends that session. The worker
    releases the object and has OLE unload the server, and the exception
    of the server ends the worker. The second connection ended before
    its login was complete on Windows 95 retail and Windows 98 SE, and
    after the login under Wine (docs/TESTING.md, "The unload of
    in-process servers by the worker"); the test accepts both orders.
    """
    dll = com_servers.path("TESTSRV.DLL")
    log_mark = log_end(com)
    restarts, _ = worker_restarts(com)
    link = com
    set_unload_fault(com, "1")
    try:
        create(com, INPROC)
        second = open_link()
        second.timeout = ANSWER_S
        with contextlib.suppress(OSError):
            second.login(secret)
        link = worker_after(next_worker, restarts)
        set_unload_fault(link, None)
        assert worker_restarts(link) == (restarts + 1, EXIT_FAULT)
        log_names_the_fault(link, log_mark, dll)
        released(link, create(link, INPROC))
    finally:
        # No later test may find the value.
        try:
            set_unload_fault(link, None)
        except (OSError, AssertionError):
            set_unload_fault(next_worker(60.0), None)


# ---- the second call that unloads a server --------------------------------

# Milliseconds of the guest from the call after a release to the second
# call of the worker (UNLOAD_AGAIN_MS in src/daemon/com.c).
UNLOAD_AGAIN_MS = 660000


def test_a_server_that_the_first_call_leaves_loaded_is_unloaded_by_the_second_call(
    com: Link, com_servers: ComServers, request: pytest.FixtureRequest
) -> None:
    """TESTSRV.DLL with the ThreadingModel "Both" is unloaded 11 minutes later.

    The OLE of Windows 98 SE left such a server loaded in the call that
    followed the release of its last object (docs/TESTING.md, M12). The
    session sends no COM command after the release, so only the second
    call of the worker can unload the DLL. On a system whose OLE unloads
    the server in the first call the test ends at once.
    """
    if not request.config.getoption("--long-tests"):
        pytest.skip("takes 12 minutes on Windows 98 SE: --long-tests")
    assert com.hello is not None
    if not com.hello.caps & proto.CAP_WIN9X:
        pytest.skip("no Windows 9x: under Wine the file of a loaded DLL can be renamed")
    dll = com_servers.path("TESTSRV.DLL")
    parked = com_servers.path("TESTSRV.TMP")
    seen: list[tuple[int, str]] = []
    set_inproc_value(com, "ThreadingModel", "Both")
    try:
        released(com, create(com, INPROC))
        start = guest_tick(com)
        while True:
            spent = (guest_tick(com) - start) & 0xFFFFFFFF
            answer = move(com, dll, parked)
            seen.append(
                (spent, proto.STATUS_NAMES.get(answer.status, str(answer.status)))
            )
            if answer.status == proto.OK:
                back = move(com, parked, dll)
                assert back.status == proto.OK, back.describe()
                break
            assert spent < UNLOAD_AGAIN_MS + 60000, f"the DLL is still loaded: {seen}"
            time.sleep(20.0)
    finally:
        set_inproc_value(com, "ThreadingModel", None)
    seen_in_this_run(
        "attempts to rename TESTSRV.DLL (ms of the guest after the release, "
        f"status): {seen}"
    )
    if len(seen) > 1:
        # The first call left the DLL loaded: only the second one, which
        # is due UNLOAD_AGAIN_MS after it, unloaded the DLL.
        assert seen[-1][0] >= UNLOAD_AGAIN_MS - 1000, seen


# ---- the end of a session while the worker is at work ---------------------


def test_a_session_end_during_the_unload_for_an_earlier_end_is_handled(
    com: Link, open_link: OpenLink, secret: bytes
) -> None:
    """The com worker handles a session end that arrives while it unloads.

    A session holds an object of TESTSRV.DLL when the login of a second
    connection ends that session: the worker releases the object and has
    OLE unload the server. The second connection closes as soon as its
    login is complete, so the end of its session can arrive during that
    work. The next session must find HEALTH_COM_BUSY clear: the flag is
    set from the end of a session until the worker has released what
    that session held, which is nothing for the second one.
    """
    link = com
    for attempt in range(150):
        create(link, INPROC)
        second = open_link()
        second.timeout = ANSWER_S
        second.login(secret)
        second.close()
        link.close()
        link = open_link()
        link.timeout = ANSWER_S
        link.login(secret)
        deadline = time.monotonic() + 5.0
        while health_flags(link) & proto.HEALTH_COM_BUSY:
            assert time.monotonic() < deadline, (
                f"the com worker is occupied 5 s after the sessions of round {attempt} ended"
            )
            time.sleep(0.05)


# ---- COM_INVOKE ---------------------------------------------------------


def invoke(
    link: Link,
    handle: int,
    member: str | int,
    *args: Value,
    flags: int = proto.COM_METHOD,
    lcid: int = 0,
) -> Frame:
    payload = commsg.pack_invoke(handle, flags, member, args, lcid)
    return link.call(proto.COM_INVOKE, payload, ANSWER_MS)


def call(
    link: Link,
    handle: int,
    member: str | int,
    *args: Value,
    flags: int = proto.COM_METHOD,
) -> Value:
    """COM_INVOKE that must succeed; returns the result of the member."""
    answer = invoke(link, handle, member, *args, flags=flags)
    assert answer.status == proto.OK, answer.describe()
    return commsg.parse_invoke(answer.payload)[1]


def get(link: Link, handle: int, member: str) -> Value:
    return call(link, handle, member, flags=proto.COM_GET)


def invoke_failure(answer: Frame) -> commsg.Failure:
    assert answer.status == proto.E_HRESULT, answer.describe()
    return commsg.parse_failure(answer.payload)


def same_bytes(left: Value, right: Value) -> bool:
    """Whether two values have the same wire form; a NaN equals itself
    here."""
    return commsg.pack_value(left, request=False) == commsg.pack_value(
        right, request=False
    )


def object_handle(value: Value) -> int:
    assert value.tag == proto.COM_V_DISPATCH, value
    assert isinstance(value.value, int)
    assert value.value != 0
    return value.value


def on_windows_9x(link: Link) -> bool:
    assert link.hello is not None
    return bool(link.hello.caps & proto.CAP_WIN9X)


SERVERS = pytest.mark.parametrize(
    "server", [LOCAL, INPROC], ids=["local", "in-process"]
)

ECHOED = [
    commsg.empty(),
    commsg.null(),
    commsg.i2(-5),
    commsg.i2(32767),
    commsg.i4(123456789),
    commsg.i4(-0x80000000),
    commsg.r4(1.5),
    commsg.r4(float("-inf")),
    commsg.r8(3.141592653589793),
    commsg.r8(-1e300),
    commsg.r8(float("nan")),
    commsg.cy(123456),
    commsg.cy(-123456789012345),
    commsg.date(36526.75),
    commsg.date(-1.25),
    commsg.bstr(""),
    commsg.bstr("hi"),
    commsg.bstr("a\x00b"),
    commsg.bstr("za\u017c\u00f3\u0142\u0107 g\u0119\u015bl\u0105 ja\u017a\u0144"),
    commsg.bstr("\U0001f600 \ud800"),
    commsg.bstr("x" * 20000),
    commsg.error(0x800A000D),
    commsg.error(0),
    commsg.boolean(True),
    commsg.boolean(False),
    commsg.ui1(0),
    commsg.ui1(255),
]


@SERVERS
def test_echo_returns_a_value_of_each_type(com: Link, server: str) -> None:
    handle = create(com, server)
    for value in ECHOED:
        got = call(com, handle, "Echo", value)
        assert same_bytes(got, value), f"{value!r} was returned as {got!r}"
    # An argument that is left out reaches the member as the VT_ERROR
    # that stands for it.
    assert call(com, handle, "Echo", commsg.missing()) == commsg.error(
        DISP_E_PARAMNOTFOUND
    )
    released(com, handle)


@SERVERS
def test_a_member_is_called_by_name_or_by_id(com: Link, server: str) -> None:
    handle = create(com, server)
    answer = invoke(com, handle, "Counter")
    assert answer.status == proto.OK, answer.describe()
    dispid, value = commsg.parse_invoke(answer.payload)
    assert value == commsg.i4(1)
    # The same member as a property, by its id, with both flags, in
    # another case of the letters, and with a locale.
    assert get(com, handle, "Counter") == commsg.i4(2)
    assert call(com, handle, dispid) == commsg.i4(3)
    both = proto.COM_METHOD | proto.COM_GET
    assert call(com, handle, "counter", flags=both) == commsg.i4(4)
    answer = invoke(com, handle, "COUNTER", lcid=0x0409)
    assert commsg.parse_invoke(answer.payload) == (dispid, commsg.i4(5))
    # The id is read only without a name.
    payload = bytearray(commsg.pack_invoke(handle, proto.COM_METHOD, "Counter"))
    struct.pack_into("<i", payload, 10, 0x7FFF0000)
    answer = com.call(proto.COM_INVOKE, bytes(payload), ANSWER_MS)
    assert commsg.parse_invoke(answer.payload) == (dispid, commsg.i4(6))
    released(com, handle)


@SERVERS
def test_a_member_that_the_object_does_not_have(com: Link, server: str) -> None:
    handle = create(com, server)
    failure = invoke_failure(invoke(com, handle, "NoSuchMember"))
    assert (failure.hresult, failure.step) == (DISP_E_UNKNOWNNAME, proto.COM_STEP_NAME)
    assert (failure.fault, failure.arg, failure.info) == (0, None, None)
    failure = invoke_failure(invoke(com, handle, 0x7FFF0000))
    assert (failure.hresult, failure.step) == (
        DISP_E_MEMBERNOTFOUND,
        proto.COM_STEP_INVOKE,
    )
    # The object is called as before.
    assert call(com, handle, "Counter") == commsg.i4(1)
    released(com, handle)


# The ids that a type library gives the functions of IUnknown and of
# IDispatch (docs/PROTOCOL.md, COM_INVOKE). The test object has a member
# Release with the third of them, which returns 8 and releases nothing.
BASE_IDS = (
    0x60000000,
    0x60000001,
    0x60000002,
    0x60010000,
    0x60010001,
    0x60010002,
    0x60010003,
)
DISPID_BASERELEASE = 0x60000002


@SERVERS
def test_a_function_of_iunknown_or_idispatch_is_not_called(
    com: Link, server: str
) -> None:
    handle = create(com, server)
    # Invoke of the test object would answer each of these with 8.
    for flags in (proto.COM_METHOD, proto.COM_GET, proto.COM_METHOD | proto.COM_GET):
        for member in ("Release", "release", DISPID_BASERELEASE):
            answer = invoke(com, handle, member, flags=flags)
            assert answer.status == proto.E_BAD_ARGS, (member, flags, answer.describe())
            assert answer.payload == b""
    # The object has no member with the other six ids, and would answer
    # DISP_E_MEMBERNOTFOUND.
    for dispid in BASE_IDS:
        for answer in (
            invoke(com, handle, dispid),
            invoke(com, handle, dispid, commsg.i4(1), flags=proto.COM_PUT),
        ):
            assert answer.status == proto.E_BAD_ARGS, (hex(dispid), answer.describe())
    # The ids next to the seven go to the object.
    for dispid in (0x5FFFFFFF, 0x60000003, 0x6000FFFF, 0x60010004, 0x60020000):
        failure = invoke_failure(invoke(com, handle, dispid))
        assert (failure.hresult, failure.step) == (
            DISP_E_MEMBERNOTFOUND,
            proto.COM_STEP_INVOKE,
        ), hex(dispid)
    # The handle is as before, and no request left a late result.
    assert call(com, handle, "Counter") == commsg.i4(1)
    assert late_result(com) == NO_RESULT
    released(com, handle)


@SERVERS
def test_the_arguments_arrive_in_the_order_of_the_request(
    com: Link, server: str
) -> None:
    handle = create(com, server)
    one, two, none = commsg.i4(1), commsg.i4(2), commsg.missing()
    # Opt(a, [b]): bit 0 when a is left out, bit 1 when b is.
    assert call(com, handle, "Opt", one, two) == commsg.i4(0)
    assert call(com, handle, "Opt", none, two) == commsg.i4(1)
    assert call(com, handle, "Opt", one, none) == commsg.i4(2)
    assert call(com, handle, "Opt", one) == commsg.i4(2)
    assert call(com, handle, "Opt", none, none) == commsg.i4(3)
    released(com, handle)


@SERVERS
def test_the_argument_that_invoke_names_as_wrong(com: Link, server: str) -> None:
    handle = create(com, server)
    text = commsg.bstr("text")
    # Raise(code, text, [deferred]) converts code to a number and text
    # to a string.
    failure = invoke_failure(invoke(com, handle, "Raise", commsg.bstr("abc"), text))
    assert (failure.hresult, failure.step) == (
        DISP_E_TYPEMISMATCH,
        proto.COM_STEP_INVOKE,
    )
    assert (failure.fault, failure.arg, failure.info) == (0, 0, None)
    failure = invoke_failure(invoke(com, handle, "Raise", commsg.missing(), text))
    assert (failure.hresult, failure.arg) == (DISP_E_PARAMNOTFOUND, 0)
    failure = invoke_failure(
        invoke(com, handle, "Raise", commsg.i4(1), commsg.missing())
    )
    assert (failure.hresult, failure.arg) == (DISP_E_TYPEMISMATCH, 1)
    # A failure of another kind names no argument.
    failure = invoke_failure(invoke(com, handle, "Exotic", commsg.i4(10)))
    assert (failure.hresult, failure.step) == (E_INVALIDARG, proto.COM_STEP_INVOKE)
    assert (failure.fault, failure.arg, failure.info) == (0, None, None)
    released(com, handle)


@SERVERS
def test_a_property_is_put_by_value_and_by_reference(com: Link, server: str) -> None:
    handle = create(com, server)
    assert get(com, handle, "Value") == commsg.empty()
    assert get(com, handle, "LastPut") == commsg.i4(0)

    assert (
        call(com, handle, "Value", commsg.i4(5), flags=proto.COM_PUT) == commsg.empty()
    )
    assert get(com, handle, "LastPut") == commsg.i4(1)
    assert get(com, handle, "Value") == commsg.i4(5)
    text = commsg.bstr("kept")
    assert call(com, handle, "Value", text, flags=proto.COM_PUT) == commsg.empty()
    assert get(com, handle, "Value") == text

    child = object_handle(call(com, handle, "Child"))
    assert call(com, child, "Counter") == commsg.i4(1)
    put = call(com, handle, "Value", commsg.dispatch(child), flags=proto.COM_PUTREF)
    assert put == commsg.empty()
    assert get(com, handle, "LastPut") == commsg.i4(2)
    # The handle of the argument stays valid, and the property returns
    # the same object under a handle of its own.
    kept = object_handle(get(com, handle, "Value"))
    assert kept != child
    assert call(com, kept, "Counter") == commsg.i4(2)
    assert call(com, child, "Counter") == commsg.i4(3)

    # A value that is no object is refused by the object for a put by
    # reference; with both flags the fixture puts by value.
    failure = invoke_failure(
        invoke(com, handle, "Value", commsg.i4(6), flags=proto.COM_PUTREF)
    )
    assert (failure.hresult, failure.step) == (
        DISP_E_TYPEMISMATCH,
        proto.COM_STEP_INVOKE,
    )
    assert failure.arg == 0
    both = proto.COM_PUT | proto.COM_PUTREF
    assert call(com, handle, "Value", commsg.i4(7), flags=both) == commsg.empty()
    assert get(com, handle, "LastPut") == commsg.i4(1)
    assert get(com, handle, "Value") == commsg.i4(7)

    # Tag is a variable of the type information.
    assert (
        call(com, handle, "Tag", commsg.bstr("t"), flags=proto.COM_PUT)
        == commsg.empty()
    )
    assert get(com, handle, "Tag") == commsg.bstr("t")
    for used in (kept, child, handle):
        released(com, used)


@SERVERS
def test_an_object_in_a_result_gets_a_handle(com: Link, server: str) -> None:
    parent = create(com, server)
    child = object_handle(call(com, parent, "Child"))
    other = object_handle(call(com, parent, "Child"))
    assert len({parent, child, other}) == 3
    # Each child counts for itself.
    assert call(com, child, "Counter") == commsg.i4(1)
    assert call(com, child, "Counter") == commsg.i4(2)
    assert call(com, other, "Counter") == commsg.i4(1)
    released(com, parent)
    assert invoke(com, parent, "Counter").status == proto.E_BAD_ARGS
    # A child keeps the process of the local server running.
    if server == LOCAL:
        assert len(server_pids(com)) == 1
    assert call(com, child, "Counter") == commsg.i4(3)
    released(com, child)
    released(com, other)


@SERVERS
def test_an_object_as_an_argument(com: Link, server: str) -> None:
    handle = create(com, server)
    child = object_handle(call(com, handle, "Child"))
    # Echo returns the object: a second handle of it.
    again = object_handle(call(com, handle, "Echo", commsg.dispatch(child)))
    assert again != child
    assert call(com, child, "Counter") == commsg.i4(1)
    assert call(com, again, "Counter") == commsg.i4(2)
    # No object, as an argument and as a result.
    assert call(com, handle, "Echo", commsg.dispatch(0)) == commsg.dispatch(0)
    # A value that is no handle of the session: the member is not called.
    for bad in (child ^ 0x400, 0xFFFFFFFF):
        answer = invoke(com, handle, "Echo", commsg.dispatch(bad))
        assert answer.status == proto.E_BAD_ARGS, answer.describe()
    released(com, again)
    answer = invoke(com, handle, "Echo", commsg.dispatch(again))
    assert answer.status == proto.E_BAD_ARGS, answer.describe()
    assert call(com, child, "Counter") == commsg.i4(3)
    released(com, child)
    released(com, handle)


def test_an_object_of_one_server_as_an_argument_of_the_other(com: Link) -> None:
    local = create(com, LOCAL)
    inproc = create(com, INPROC)
    local_pid = get(com, local, "ProcessId")
    inproc_pid = get(com, inproc, "ProcessId")
    assert local_pid != inproc_pid
    seen_by_local = object_handle(call(com, local, "Echo", commsg.dispatch(inproc)))
    assert get(com, seen_by_local, "ProcessId") == inproc_pid
    seen_by_inproc = object_handle(call(com, inproc, "Echo", commsg.dispatch(local)))
    assert get(com, seen_by_inproc, "ProcessId") == local_pid
    for handle in (seen_by_local, seen_by_inproc, local, inproc):
        released(com, handle)


@SERVERS
def test_an_exception_of_a_member_comes_with_its_excepinfo(
    com: Link, server: str
) -> None:
    handle = create(com, server)
    wanted = commsg.ExcepInfo(
        0, 0x800A03EC, "MCP9X.TestObj", "what failed", "mcp9x.hlp", 42
    )
    code = commsg.i4(0x800A03EC - 0x100000000)
    text = commsg.bstr("what failed")
    failure = invoke_failure(invoke(com, handle, "Raise", code, text))
    assert (failure.hresult, failure.step) == (DISP_E_EXCEPTION, proto.COM_STEP_INVOKE)
    assert (failure.fault, failure.arg) == (0, None)
    assert failure.info == wanted
    # With a function that fills the EXCEPINFO in later. Wine gives the
    # client of a local server the address that the function has in the
    # server process (docs/TESTING.md); the daemon would call it.
    if server == INPROC or on_windows_9x(com):
        failure = invoke_failure(
            invoke(com, handle, "Raise", code, text, commsg.boolean(True))
        )
        assert (failure.hresult, failure.fault, failure.arg) == (
            DISP_E_EXCEPTION,
            0,
            None,
        )
        assert failure.info == wanted
    assert call(com, handle, "Counter") == commsg.i4(1)
    released(com, handle)


@SERVERS
def test_a_fault_in_a_member(com: Link, server: str) -> None:
    if server == LOCAL and not on_windows_9x(com):
        pytest.skip("no Windows 9x: a fault in the local server was not measured there")
    handle = create(com, server)
    failure = invoke_failure(invoke(com, handle, "Crash"))
    assert (failure.hresult, failure.step) == (RPC_E_SERVERFAULT, proto.COM_STEP_INVOKE)
    # The daemon caught the exception of the in-process server; that of
    # the local server stayed in its process.
    assert failure.fault == (ACCESS_VIOLATION if server == INPROC else 0)
    assert (failure.arg, failure.info) == (None, None)
    # The object can be called again (M8), and so can a new one.
    assert call(com, handle, "Counter") == commsg.i4(1)
    child = object_handle(call(com, handle, "Child"))
    assert call(com, child, "Counter") == commsg.i4(1)
    released(com, child)
    released(com, handle)


@SERVERS
def test_an_iunknown_in_a_result(com: Link, server: str) -> None:
    handle = create(com, server)
    # Exotic(4): VT_UNKNOWN with an object that has IDispatch.
    found = object_handle(call(com, handle, "Exotic", commsg.i4(4)))
    assert call(com, found, "Counter") == commsg.i4(1)
    released(com, found)
    # Exotic(5): an object with IUnknown only. The daemon releases it:
    # the fixture `com` finds no server process after the test.
    assert call(com, handle, "Exotic", commsg.i4(5)) == commsg.unsupported(VT_UNKNOWN)
    # Exotic(6) and Exotic(7): VT_UNKNOWN and VT_DISPATCH without an
    # object.
    assert call(com, handle, "Exotic", commsg.i4(6)) == commsg.dispatch(0)
    assert call(com, handle, "Exotic", commsg.i4(7)) == commsg.dispatch(0)
    released(com, handle)


# Exotic(kind): the type of its result and the text of the value.
OTHER_TYPES = [(1, VT_UI2, "65535"), (2, VT_UI4, "4000000000"), (3, VT_I1, "-5")]


def converts_other_types(link: Link) -> bool | None:
    """Whether the OLE of the system converts VT_UI2, VT_UI4 and VT_I1, as
    measured (docs/TESTING.md); None for a system that was not measured."""
    assert link.hello is not None
    if not on_windows_9x(link):
        return True  # Wine
    return {
        (0, 950): False,
        (0, 1111): True,
        (10, 1998): True,
        (10, 2222): True,
        (90, 3000): True,
    }.get((link.hello.os_minor, link.hello.os_build))


@SERVERS
def test_a_value_of_a_type_outside_the_table(com: Link, server: str) -> None:
    handle = create(com, server)
    converted = []
    for kind, vt, text in OTHER_TYPES:
        answer = invoke(com, handle, "Exotic", commsg.i4(kind))
        if answer.status != proto.OK:
            # The OLE of the system does not send the type from one
            # process to another.
            failure = invoke_failure(answer)
            assert server == LOCAL
            assert (failure.hresult, failure.step) == (
                DISP_E_BADVARTYPE,
                proto.COM_STEP_INVOKE,
            )
            assert (failure.fault, failure.arg, failure.info) == (0, None, None)
            converted.append(False)
            continue
        value = commsg.parse_invoke(answer.payload)[1]
        if server == INPROC and value == commsg.unsupported(vt):
            # The OLE of the system does not convert the type to text.
            converted.append(False)
        else:
            assert value == commsg.coerced(vt, text)
            converted.append(True)
    # The three types give the same kind of result on one system.
    assert len(set(converted)) == 1, converted
    measured = converts_other_types(com)
    if measured is None:
        seen_in_this_run(
            "no measurement for this system; the three types were converted: "
            f"{converted[0]}"
        )
    else:
        assert converted[0] == measured
    assert call(com, handle, "Counter") == commsg.i4(1)
    released(com, handle)


def test_values_that_cannot_be_sent(com: Link) -> None:
    # In-process only, as in MODALCLI: Exotic(8) is a VT_BYREF | VT_I4 that
    # points into the server, Exotic(9) has a type number that OLE does
    # not convert.
    handle = create(com, INPROC)
    assert call(com, handle, "Exotic", commsg.i4(8)) == commsg.unsupported(VT_BYREF_I4)
    assert call(com, handle, "Exotic", commsg.i4(9)) == commsg.unsupported(
        VT_USERDEFINED
    )
    assert call(com, handle, "Counter") == commsg.i4(1)
    released(com, handle)


# ---- arrays ---------------------------------------------------------------
#
# docs/PROTOCOL.md, COM, "Values". Describe of the test object returns the
# text of its argument (src/fixtures/describe.h): of an array the bounds
# and every element, each read with SafeArrayGetElement by its indexes.
# The members MakeArray, MakeGrid, MakeTyped, MakeNested and MakeMixed
# write each element with SafeArrayPutElement by its indexes. So an array
# that the daemon made is compared with what OLE finds in it, and the
# daemon reads arrays that it did not make; Echo alone would compare the
# daemon with itself.


def describe(link: Link, handle: int, value: Value) -> str:
    got = call(link, handle, "Describe", value)
    assert got.tag == proto.COM_V_BSTR, got
    assert isinstance(got.value, str)
    return got.value


def array_of(*bounds: tuple[int, int]) -> Value:
    """An array without elements, with these (lower bound, count) pairs."""
    return commsg.Value(proto.COM_V_ARRAY, commsg.Array(tuple(bounds), ()))


def items_of(value: Value) -> tuple[Value, ...]:
    assert value.tag == proto.COM_V_ARRAY, value
    assert isinstance(value.value, commsg.Array)
    return value.value.items


def from_bits(tag: int, layout: str, bits: int) -> Value:
    """The R4, R8 or DATE whose bytes are those of the integer."""
    source = "<I" if layout == "<f" else "<Q"
    return commsg.Value(tag, struct.unpack(layout, struct.pack(source, bits))[0])


# Different lower bounds and counts in the two dimensions: bounds that
# changed places, or elements in the order of the columns, give another
# text.
ARRAYS = [
    (
        commsg.array([commsg.i4(-300), commsg.i4(-200), commsg.i4(-100)], lower=-3),
        "A1[-3:3](I4:-300,I4:-200,I4:-100)",
    ),
    (
        commsg.array2(
            [
                [commsg.i4(499), commsg.i4(500), commsg.i4(501)],
                [commsg.i4(599), commsg.i4(600), commsg.i4(601)],
            ],
            lower=(5, -1),
        ),
        "A2[5:2][-1:3](I4:499,I4:500,I4:501,I4:599,I4:600,I4:601)",
    ),
    (
        commsg.array2([[commsg.i4(0)], [commsg.i4(100)], [commsg.i4(200)]]),
        "A2[0:3][0:1](I4:0,I4:100,I4:200)",
    ),
    (
        commsg.array(
            [
                commsg.empty(),
                commsg.null(),
                commsg.i2(-5),
                commsg.i4(7),
                commsg.ui1(255),
                commsg.boolean(True),
                commsg.boolean(False),
                commsg.error(0x800A000D),
                commsg.r4(0.5),
                commsg.r8(0.5),
                commsg.cy(5000),
                commsg.date(0.25),
                commsg.bstr("za\u017c"),
                commsg.bstr(""),
                commsg.dispatch(0),
            ]
        ),
        (
            "A1[0:15](E,N,I2:-5,I4:7,U1:255,B:1,B:0,X:800A000D,R4:3F000000,"
            "R8:3FE0000000000000,CY:0000000000001388,D:3FD0000000000000,"
            "S:za\u017c,S:,O0)"
        ),
    ),
    (
        commsg.array([commsg.array([commsg.array([commsg.array([commsg.i4(7)])])])]),
        "A1[0:1](A1[0:1](A1[0:1](A1[0:1](I4:7))))",
    ),
    (
        commsg.array(
            [
                commsg.array2([[commsg.i2(1), commsg.i2(2)]], lower=(3, 4)),
                commsg.bstr("x"),
                array_of((0, 0)),
            ],
            lower=1,
        ),
        "A1[1:3](A2[3:1][4:2](I2:1,I2:2),S:x,A1[0:0]())",
    ),
    # Without elements. The bounds are kept; the last two have the most
    # elements that a dimension of an argument may have.
    (array_of((0, 0)), "A1[0:0]()"),
    (array_of((7, 0)), "A1[7:0]()"),
    (array_of((0x7FFFFFFF, 0)), "A1[2147483647:0]()"),
    (array_of((0, 0), (0, 3)), "A2[0:0][0:3]()"),
    (array_of((0, 3), (0, 0)), "A2[0:3][0:0]()"),
    (array_of((4, 0), (5, 0)), "A2[4:0][5:0]()"),
    (array_of((0, 0), (0, proto.COM_MAX_COUNT)), "A2[0:0][0:268435455]()"),
    (array_of((0, proto.COM_MAX_COUNT), (0, 0)), "A2[0:268435455][0:0]()"),
]


@SERVERS
def test_an_array_argument_has_its_bounds_and_its_elements_in_order(
    com: Link, server: str
) -> None:
    handle = create(com, server)
    for value, text in ARRAYS:
        assert describe(com, handle, value) == text
    released(com, handle)


@SERVERS
def test_echo_returns_an_array_as_it_was(com: Link, server: str) -> None:
    handle = create(com, server)
    for value, text in ARRAYS:
        got = call(com, handle, "Echo", value)
        assert same_bytes(got, value), f"{text} was returned as {got!r}"
    released(com, handle)


@pytest.mark.parametrize(
    "values",
    [
        struct.pack("<BBiIiI", 0x83, 2, 0, 0, 0, proto.COM_MAX_COUNT + 1),
        struct.pack("<BBiIiI", 0x83, 2, 0, proto.COM_MAX_COUNT + 1, 0, 0),
        struct.pack("<BBiIiI", 0x83, 2, 0, 0, 0, 0x7FFFFFFF),
        struct.pack("<BBiIiI", 0x83, 2, 0, 0x7FFFFFFF, 0, 0),
        struct.pack("<BBiI", 0x83, 1, 0x7FFFFFFF, 2) + b"\x00\x00",
        bytes.fromhex("83010000000001000000" * 5 + "00"),
    ],
    ids=[
        "no-rows-too-many-columns",
        "too-many-rows-no-columns",
        "no-rows-2147483647-columns",
        "2147483647-rows-no-columns",
        "index-past-2147483647",
        "five-levels",
    ],
)
def test_array_arguments_that_are_not_valid(com: Link, values: bytes) -> None:
    """An array of no elements with 2147483647 in the other dimension is
    one that the OLE of Windows 95 makes in one order of the dimensions
    and the OLE of Windows 98 SE in the other (docs/TESTING.md); the
    daemon takes neither."""
    handle = create(com, INPROC)
    answer = com.call(
        proto.COM_INVOKE,
        raw_invoke(handle, proto.COM_METHOD, name16("Echo"), 1, values),
        ANSWER_MS,
    )
    assert answer.status == proto.E_BAD_ARGS, answer.describe()
    assert call(com, handle, "Counter") == commsg.i4(1)
    released(com, handle)


@SERVERS
def test_an_array_in_a_result_has_its_bounds_and_its_elements_in_order(
    com: Link, server: str
) -> None:
    handle = create(com, server)

    def made(member: str, *numbers: int) -> Value:
        return call(com, handle, member, *[commsg.i4(n) for n in numbers])

    assert made("MakeArray", 3, 0) == commsg.array(
        [commsg.i4(0), commsg.i4(1), commsg.i4(2)]
    )
    assert made("MakeArray", 2, 3) == commsg.array2(
        [
            [commsg.i4(101), commsg.i4(102), commsg.i4(103)],
            [commsg.i4(201), commsg.i4(202), commsg.i4(203)],
        ],
        lower=(1, 1),
    )
    assert made("MakeArray", 0, 0) == commsg.array([])
    assert made("MakeGrid", 1) == commsg.array(
        [commsg.i4(100000), commsg.i4(110000)], lower=10
    )
    assert made("MakeGrid", 2) == commsg.array2(
        [
            [commsg.i4(102000), commsg.i4(102100), commsg.i4(102200)],
            [commsg.i4(112000), commsg.i4(112100), commsg.i4(112200)],
        ],
        lower=(10, 20),
    )
    # Three dimensions.
    assert made("MakeGrid", 3) == commsg.unsupported(VT_ARRAY_VARIANT)
    # Four arrays inside each other are sent; of five, the innermost is
    # not.
    assert made("MakeNested", 4) == commsg.array(
        [commsg.array([commsg.array([commsg.array([commsg.i4(7)])])])]
    )
    assert made("MakeNested", 5) == commsg.array(
        [
            commsg.array(
                [commsg.array([commsg.array([commsg.unsupported(VT_ARRAY_VARIANT)])])]
            )
        ]
    )
    assert call(com, handle, "Counter") == commsg.i4(1)
    released(com, handle)


# MakeTyped(vt, 3, 10): the element type and the elements 0 to 2.
TYPED_ARRAYS = [
    (2, [commsg.i2(k) for k in range(3)]),
    (3, [commsg.i4(k) for k in range(3)]),
    (4, [from_bits(proto.COM_V_R4, "<f", 0x3F000000 + k) for k in range(3)]),
    (5, [from_bits(proto.COM_V_R8, "<d", 0x3FE0000000000000 + k) for k in range(3)]),
    (6, [commsg.cy(5000 + 10000 * k) for k in range(3)]),
    (7, [from_bits(proto.COM_V_DATE, "<d", 0x3FD0000000000000 + k) for k in range(3)]),
    (8, [commsg.bstr(f"s{k}") for k in range(3)]),
    (10, [commsg.error(0x80040000 + k) for k in range(3)]),
    (11, [commsg.boolean(k == 1) for k in range(3)]),
    (12, [commsg.i4(k) for k in range(3)]),
    (17, [commsg.ui1(k) for k in range(3)]),
]
VT_ERROR = 10
VT_ARRAY = 0x2000


@SERVERS
def test_an_array_of_one_type_is_sent_with_the_tag_of_each_element(
    com: Link, server: str
) -> None:
    handle = create(com, server)
    for vt, items in TYPED_ARRAYS:
        expected = commsg.array(items, lower=10)
        if vt == VT_ERROR and server == LOCAL and not on_windows_9x(com):
            # Wine 11.23 hands an array of VT_ERROR from one process to
            # another with every element 0 (MODALCLI /typedlocal).
            expected = commsg.array([commsg.error(0)] * 3, lower=10)
        got = call(com, handle, "MakeTyped", commsg.i4(vt), commsg.i4(3), commsg.i4(10))
        assert same_bytes(got, expected), f"element type {vt}: {got!r}"
    # No elements, and the lower bound that MakeTyped has without its
    # third argument.
    assert call(com, handle, "MakeTyped", commsg.i4(8), commsg.i4(0)) == commsg.array(
        []
    )
    released(com, handle)


@SERVERS
@pytest.mark.parametrize("vt", [9, VT_UNKNOWN], ids=["VT_DISPATCH", "VT_UNKNOWN"])
def test_the_objects_of_an_array_of_objects_get_handles(
    com: Link, server: str, vt: int
) -> None:
    if vt == VT_UNKNOWN and server == LOCAL:
        # Measured with a build that wrote the flags of the array to the
        # log (docs/TESTING.md): the array that Wine 11.23 makes in the
        # client has fFeatures 0, and VariantClear then releases none of
        # its objects, so the server would stay.
        need_windows_9x(
            com, "Wine hands over an array of VT_UNKNOWN without FADF_UNKNOWN"
        )
    handle = create(com, server)
    made = call(com, handle, "MakeTyped", commsg.i4(vt), commsg.i4(3), commsg.i4(10))
    assert isinstance(made.value, commsg.Array)
    assert made.value.bounds == ((10, 3),)
    objects = [object_handle(item) for item in items_of(made)]
    assert len({handle, *objects}) == 4
    for obj in objects:
        assert call(com, obj, "Counter") == commsg.i4(1)
    released(com, handle)
    for obj in objects:
        assert call(com, obj, "Counter") == commsg.i4(2)
        released(com, obj)
    if server == LOCAL:
        assert wait_for_no_server(com), "an object of the array is held"


def test_an_array_whose_elements_do_not_have_the_size_of_its_type(com: Link) -> None:
    """MakeTyped(3, 3, 10, 5): the result says VT_ARRAY | VT_R8, and the
    array has three elements of 4 bytes. In-process only: between two
    processes OLE would read the array by the type of the result."""
    handle = create(com, INPROC)
    made = call(
        com,
        handle,
        "MakeTyped",
        commsg.i4(3),
        commsg.i4(3),
        commsg.i4(10),
        commsg.i4(5),
    )
    assert made == commsg.unsupported(VT_ARRAY | 5)
    # With the type that the array has, it is sent.
    made = call(
        com,
        handle,
        "MakeTyped",
        commsg.i4(3),
        commsg.i4(3),
        commsg.i4(10),
        commsg.i4(3),
    )
    assert made == commsg.array([commsg.i4(0), commsg.i4(1), commsg.i4(2)], lower=10)
    released(com, handle)


def makes_other_arrays(link: Link) -> bool | None:
    """Whether SafeArrayCreate of the system makes an array of VT_I1,
    VT_UI2, VT_UI4, VT_INT or VT_UINT, as measured (docs/TESTING.md); None
    for a system that was not measured."""
    assert link.hello is not None
    if not on_windows_9x(link):
        return True  # Wine
    return {
        (0, 950): False,
        (0, 1111): True,
        (10, 1998): True,
        (10, 2222): True,
        (90, 3000): True,
    }.get((link.hello.os_minor, link.hello.os_build))


@SERVERS
def test_an_array_of_a_type_outside_the_table(com: Link, server: str) -> None:
    handle = create(com, server)
    made = []
    for vt in (VT_I1, VT_UI2, VT_UI4, 22, 23):
        answer = invoke(
            com, handle, "MakeTyped", commsg.i4(vt), commsg.i4(3), commsg.i4(10)
        )
        if answer.status != proto.OK:
            # MakeTyped answers so when SafeArrayCreate makes no array.
            failure = invoke_failure(answer)
            assert (failure.hresult, failure.step) == (
                DISP_E_BADVARTYPE,
                proto.COM_STEP_INVOKE,
            )
            made.append(False)
            continue
        value = commsg.parse_invoke(answer.payload)[1]
        assert value == commsg.unsupported(VT_ARRAY | vt)
        made.append(True)
    assert len(set(made)) == 1, made
    measured = makes_other_arrays(com)
    if measured is None:
        seen_in_this_run(
            f"no measurement for this system; the arrays were made: {made[0]}"
        )
    else:
        assert made[0] == measured
    assert call(com, handle, "Counter") == commsg.i4(1)
    released(com, handle)


@SERVERS
def test_objects_in_an_array_argument(com: Link, server: str) -> None:
    handle = create(com, server)
    child = object_handle(call(com, handle, "Child"))
    other = object_handle(call(com, handle, "Child"))
    value = commsg.array(
        [
            commsg.dispatch(child),
            commsg.bstr("text"),
            commsg.array([commsg.dispatch(other), commsg.dispatch(0)]),
            commsg.dispatch(child),
        ]
    )
    assert describe(com, handle, value) == "A1[0:4](O,S:text,A1[0:2](O,O0),O)"
    # The array held no reference of its own: the handles name the
    # objects as before.
    assert call(com, child, "Counter") == commsg.i4(1)
    assert call(com, other, "Counter") == commsg.i4(1)

    # Echo returns the objects: a new handle for each element.
    back = items_of(call(com, handle, "Echo", value))
    assert back[1] == commsg.bstr("text")
    first, last = object_handle(back[0]), object_handle(back[3])
    inner = items_of(back[2])
    again = object_handle(inner[0])
    assert inner[1] == commsg.dispatch(0)
    assert len({handle, child, other, first, last, again}) == 6
    assert call(com, first, "Counter") == commsg.i4(2)
    assert call(com, last, "Counter") == commsg.i4(3)
    assert call(com, again, "Counter") == commsg.i4(2)

    # A value that is no handle of the session, after elements that the
    # daemon has made: the member is not called.
    for bad in (child ^ 0x400, 0xFFFFFFFF):
        answer = invoke(
            com,
            handle,
            "Describe",
            commsg.array(
                [
                    commsg.dispatch(child),
                    commsg.bstr("text"),
                    commsg.array([commsg.dispatch(other), commsg.dispatch(bad)]),
                ]
            ),
        )
        assert answer.status == proto.E_BAD_ARGS, answer.describe()
    assert call(com, child, "Counter") == commsg.i4(4)
    assert call(com, other, "Counter") == commsg.i4(3)
    for obj in (first, last, again, other, handle):
        released(com, obj)
    assert call(com, child, "Counter") == commsg.i4(5)
    if server == LOCAL:
        # The child is the last object of the server.
        assert len(server_pids(com)) == 1
    released(com, child)
    if server == LOCAL:
        assert wait_for_no_server(com), "a reference to an object is left"


@SERVERS
def test_an_array_argument_that_the_server_keeps(com: Link, server: str) -> None:
    """A put of Value: the server keeps a copy of the array after the
    call. The array of the daemon held no reference to the object in it,
    and the copy of the server has one of its own."""
    handle = create(com, server)
    child = object_handle(call(com, handle, "Child"))
    assert call(com, child, "Counter") == commsg.i4(1)
    value = commsg.array([commsg.bstr("kept"), commsg.dispatch(child)], lower=3)
    assert call(com, handle, "Value", value, flags=proto.COM_PUT) == commsg.empty()
    assert get(com, handle, "LastPut") == commsg.i4(1)
    # The handle was the only reference of the daemon to the object.
    released(com, child)
    for count in (2, 3):
        kept = get(com, handle, "Value")
        again = object_handle(items_of(kept)[1])
        assert kept == commsg.array(
            [commsg.bstr("kept"), commsg.dispatch(again)], lower=3
        )
        assert call(com, again, "Counter") == commsg.i4(count)
        released(com, again)
    # The object lives in the array of the server and nowhere else.
    kept = get(com, handle, "Value")
    assert call(com, object_handle(items_of(kept)[1]), "Counter") == commsg.i4(4)
    released(com, object_handle(items_of(kept)[1]))
    released(com, handle)
    if server == LOCAL:
        assert wait_for_no_server(com), "a reference to an object is left"


@SERVERS
def test_objects_and_texts_in_one_array_of_a_result(com: Link, server: str) -> None:
    handle = create(com, server)
    made = items_of(
        call(com, handle, "MakeMixed", commsg.i4(2), commsg.i4(2), commsg.i4(3))
    )
    assert len(made) == 6
    assert made[2:4] == (commsg.bstr("xxx"), commsg.bstr("xxx"))
    objects = [object_handle(made[n]) for n in (0, 1, 4, 5)]
    assert len({handle, *objects}) == 5
    for obj in objects:
        assert call(com, obj, "Counter") == commsg.i4(1)
    for obj in (handle, *objects):
        released(com, obj)
    if server == LOCAL:
        assert wait_for_no_server(com), "an object of the array is held"


def test_an_array_with_more_objects_than_the_table_has_room_for(com: Link) -> None:
    """The table has room for 10 of the 100 objects. The objects of the
    in-process server fill it; the array comes from the local server,
    whose process ends when none of its objects is held."""
    room = 10
    local = create(com, LOCAL)
    parent = create(com, INPROC)
    children = [
        object_handle(call(com, parent, "Child"))
        for _ in range(proto.COM_MAX_HANDLES - 2 - room)
    ]
    answer = invoke(com, local, "MakeObjects", commsg.i4(100))
    assert answer.status == proto.E_TOO_LARGE, answer.describe()
    assert answer.payload == b""
    # The 10 handles that the response had got are free again.
    children += [object_handle(call(com, parent, "Child")) for _ in range(room)]
    assert len({local, parent, *children}) == proto.COM_MAX_HANDLES
    assert invoke(com, parent, "Child").status == proto.E_TOO_LARGE
    # None of the 100 objects is held: the first 10, which had a handle,
    # and the 90 that the array still had.
    assert len(server_pids(com)) == 1
    released(com, local)
    assert wait_for_no_server(com), "an object of the array is held"
    # The end of the session releases the objects of the in-process
    # server.


@SERVERS
def test_an_array_that_makes_the_response_too_large(com: Link, server: str) -> None:
    """70 texts of 30000 characters are 4200350 bytes of a response that
    may have 4194304. The array has 5 objects before the texts and 5
    after them."""
    handle = create(com, server)
    answer = invoke(
        com, handle, "MakeMixed", commsg.i4(5), commsg.i4(70), commsg.i4(30000)
    )
    assert answer.status == proto.E_TOO_LARGE, answer.describe()
    assert answer.payload == b""
    assert call(com, handle, "Counter") == commsg.i4(1)
    released(com, handle)
    if server == LOCAL:
        # The 10 objects of the response that was not sent are not held:
        # the 5 that had a handle, and the 5 that the array still had.
        assert wait_for_no_server(com), "an object of an array is held"


# ---- COM_INVOKE requests that are not valid, and the limits ----------------


def name16(name: str) -> bytes:
    data = name.encode("utf-16-le")
    return struct.pack("<H", len(data)) + data


def raw_invoke(
    handle: int, flags: int, name: bytes, nargs: int, values: bytes
) -> bytes:
    return (
        struct.pack("<IHIi", handle, flags, 0, 0)
        + name
        + struct.pack("<H", nargs)
        + values
    )


I4_ONE = bytes.fromhex("0301000000")


@pytest.mark.parametrize(
    ("flags", "name", "nargs", "values"),
    [
        (0, name16("Echo"), 1, I4_ONE),
        (0x10, name16("Echo"), 1, I4_ONE),
        (proto.COM_METHOD | 0x8000, name16("Echo"), 1, I4_ONE),
        (proto.COM_METHOD, b"\x03\x00E\x00c", 1, I4_ONE),
        (proto.COM_METHOD, name16("Ec\x00ho"), 1, I4_ONE),
        (proto.COM_METHOD, name16("Echo"), 2, I4_ONE),
        (proto.COM_METHOD, name16("Echo"), 0, I4_ONE),
        (proto.COM_METHOD, name16("Echo"), 1, I4_ONE + b"\x00"),
        (proto.COM_METHOD, name16("Echo"), 1, I4_ONE[:-1]),
        (proto.COM_METHOD, name16("Echo"), 1, bytes.fromhex("0c")),
        (proto.COM_METHOD, name16("Echo"), 1, bytes.fromhex("0b02")),
        (proto.COM_METHOD, name16("Echo"), 1, bytes.fromhex("080300000061006200")),
        (proto.COM_METHOD, name16("Echo"), 1, bytes.fromhex("821d00")),
        (proto.COM_METHOD, name16("Echo"), 1, bytes.fromhex("8301000000000100000080")),
        (proto.COM_METHOD, name16("Echo"), 1, bytes.fromhex("830100000000ffffffff")),
        (proto.COM_METHOD, name16("Echo"), proto.COM_MAX_ARGS + 1, b"\x00" * 33),
        (proto.COM_PUT, name16("Value"), 0, b""),
        (proto.COM_PUTREF, name16("Value"), 0, b""),
    ],
    ids=[
        "no-flag",
        "unknown-flag",
        "high-flag",
        "odd-name",
        "zero-in-name",
        "fewer-values",
        "more-values",
        "byte-after",
        "value-cut",
        "unknown-tag",
        "bool-2",
        "odd-text",
        "response-only-tag",
        "missing-in-array",
        "array-count",
        "33-arguments",
        "put-without-value",
        "putref-without-value",
    ],
)
def test_invoke_requests_that_are_not_valid(
    com: Link, flags: int, name: bytes, nargs: int, values: bytes
) -> None:
    handle = create(com, INPROC)
    answer = com.call(
        proto.COM_INVOKE, raw_invoke(handle, flags, name, nargs, values), ANSWER_MS
    )
    assert answer.status == proto.E_BAD_ARGS, answer.describe()
    # The object can be called afterwards.
    assert call(com, handle, "Counter") == commsg.i4(1)
    released(com, handle)


def test_invoke_requests_that_end_early(com: Link) -> None:
    handle = create(com, INPROC)
    whole = commsg.pack_invoke(handle, proto.COM_METHOD, "Counter")
    for cut in range(len(whole)):
        answer = com.call(proto.COM_INVOKE, whole[:cut], ANSWER_MS)
        assert answer.status == proto.E_BAD_ARGS, f"{cut} bytes: {answer.describe()}"
    assert call(com, handle, "Counter") == commsg.i4(1)
    released(com, handle)


def test_invoke_with_a_value_that_is_no_handle(com: Link) -> None:
    handle = create(com, INPROC)
    for bad in (0, handle ^ 0x400, handle ^ 1, 0xFFFFFFFF):
        answer = invoke(com, bad, "Counter")
        assert answer.status == proto.E_BAD_ARGS, answer.describe()
    released(com, handle)
    assert invoke(com, handle, "Counter").status == proto.E_BAD_ARGS


def test_a_call_with_the_most_arguments(com: Link) -> None:
    handle = create(com, INPROC)
    # Echo takes one argument: with 32 the object returns a failure, and
    # the step of that failure shows that the call reached the object.
    args = [commsg.i4(n) for n in range(proto.COM_MAX_ARGS)]
    answer = invoke(com, handle, "Echo", *args)
    failure = invoke_failure(answer)
    assert failure.step == proto.COM_STEP_INVOKE
    assert call(com, handle, "Counter") == commsg.i4(1)
    released(com, handle)


def test_a_session_holds_at_most_1024_objects(com: Link) -> None:
    parent = create(com, INPROC)
    children = [
        object_handle(call(com, parent, "Child"))
        for _ in range(proto.COM_MAX_HANDLES - 1)
    ]
    assert len({parent, *children}) == proto.COM_MAX_HANDLES
    # The call is made, and its object is released: the response cannot
    # carry it.
    answer = invoke(com, parent, "Child")
    assert answer.status == proto.E_TOO_LARGE, answer.describe()
    answer = com.call(proto.COM_CREATE, create_request(INPROC), ANSWER_MS)
    assert answer.status == proto.E_TOO_LARGE, answer.describe()
    # A held object is called as before.
    assert call(com, children[-1], "Counter") == commsg.i4(1)
    released(com, children.pop())
    children.append(object_handle(call(com, parent, "Child")))
    assert invoke(com, parent, "Child").status == proto.E_TOO_LARGE
    # The end of the session releases the 1024 objects.


# ---- deadlines and the late result ----------------------------------------
#
# docs/PROTOCOL.md, COM, "Deadlines and the late result" and "What a call
# can wait for". A call that is to outlast its deadline takes 1 s or more
# and has a deadline of 200 ms: the net thread looks at the deadlines at
# least every 200 ms, so the request is answered while the call runs.

COM_BITS = proto.HEALTH_COM_BUSY | proto.HEALTH_COM_RESULT
NO_RESULT = commsg.LateResult(proto.COM_RES_NONE)
SHORT_MS = 200

WM_COMMAND = 0x0111
IDOK = 1
IDCANCEL = 2
# The message box of ShowModal (src/fixtures/testobj.c).
BOX_CLASS = "#32770"
BOX_CAPTION = "MODALSRV"


def com_bits(link: Link) -> int:
    """HEALTH_COM_BUSY and HEALTH_COM_RESULT of SYS_HEALTH."""
    return health_flags(link) & COM_BITS


def need_debug(link: Link) -> None:
    assert link.hello is not None
    if not link.hello.caps & proto.CAP_DEBUG:
        pytest.skip("the daemon is not a debug build (no CAP_DEBUG)")


def need_windows_9x(link: Link, what: str) -> None:
    if not on_windows_9x(link):
        pytest.skip(f"{what} (the daemon does not run on Windows 9x)")


# The skip message of the tests in tests/live/test_scenarios.py and in
# this file that are skipped on Windows 98 (4.10.1998).
FORCED_END_ON_4_10_1998 = (
    "the test ends a COM server process with PROC_KILL: on Windows 98 "
    "(4.10.1998) creations failed after that when a process got the id of "
    "the ended one (docs/TESTING.md)"
)


def need_a_system_for_a_forced_end(link: Link) -> None:
    """Skips a test that ends the process of the local server with
    PROC_KILL on Windows 98 (4.10.1998).

    On that system the creations of the tests after it fail, or do not
    return, when a process gets the id of the ended one (docs/TESTING.md,
    "Windows 98 (4.10.1998): after a server process was ended by force").
    """
    assert link.hello is not None
    if on_windows_9x(link) and (link.hello.os_minor, link.hello.os_build) == (10, 1998):
        pytest.skip(FORCED_END_ON_4_10_1998)


def invoke_request(
    handle: int, member: str | int, *args: Value, flags: int = proto.COM_METHOD
) -> bytes:
    return commsg.pack_invoke(handle, flags, member, args)


def start(
    link: Link, handle: int, member: str | int, *args: Value, timeout_ms: int
) -> int:
    """Sends a COM_INVOKE and does not wait for its answer; returns the id."""
    return link.send_request(
        proto.COM_INVOKE, invoke_request(handle, member, *args), timeout_ms
    )


def expect_timeout(link: Link, req_id: int) -> Frame:
    """The next response: E_TIMEOUT for the request, whose call goes on."""
    answer = link.recv_response(req_id)
    assert answer.status == proto.E_TIMEOUT, answer.describe()
    assert answer.payload == b""
    return answer


def late_result(link: Link, req_id: int = 0) -> commsg.LateResult:
    """COM_RESULT while the com worker is free."""
    answer = link.call(proto.COM_RESULT, commsg.pack_result(req_id), ANSWER_MS)
    assert answer.status == proto.OK, answer.describe()
    return commsg.parse_result(answer.payload)


def wait_for_return(link: Link, seconds: float = ANSWER_S) -> None:
    """Waits until the call of a request that got E_TIMEOUT has returned.

    Until then every report of SYS_HEALTH has HEALTH_COM_BUSY, and the
    first report without it has HEALTH_COM_RESULT: no report says that
    the worker is free before the late result is there.
    """
    deadline = time.monotonic() + seconds
    while True:
        bits = com_bits(link)
        if not bits & proto.HEALTH_COM_BUSY:
            assert bits == proto.HEALTH_COM_RESULT, "the call left no late result"
            return
        assert time.monotonic() < deadline, f"the call runs after {seconds:g} s"
        time.sleep(0.05)


def collect(
    link: Link, req_id: int, cmd_id: int = proto.COM_INVOKE
) -> commsg.LateResult:
    """The late result of a request that got E_TIMEOUT, read for the first time."""
    wait_for_return(link)
    result = late_result(link, req_id)
    assert (result.state, result.req_id, result.cmd) == (
        proto.COM_RES_THIS,
        req_id,
        cmd_id,
    ), result
    # A COM_RESULT has returned the result.
    assert com_bits(link) == 0
    return result


def result_value(result: commsg.LateResult) -> Value:
    """The value of the member in the late result of a COM_INVOKE that worked."""
    assert result.status == proto.OK, result
    return commsg.parse_invoke(result.payload)[1]


def boxes(link: Link) -> list[int]:
    """The windows of the message boxes of ShowModal that are open."""
    payload = uimsg.pack_window_tree(
        0, 0, 0, 500, 200, 300, BOX_CLASS, BOX_CAPTION, codec_of(link)
    )
    answer = link.call(proto.UI_WINDOW_TREE, payload, ANSWER_MS)
    assert answer.status == proto.OK, answer.describe()
    nodes, _ = uimsg.parse_window_tree(answer.payload, codec_of(link))
    return [int(str(node["hwnd"])) for node in nodes if node["text"] == BOX_CAPTION]


def wait_for_box(link: Link, seconds: float = 15.0) -> int:
    deadline = time.monotonic() + seconds
    while True:
        found = boxes(link)
        if found:
            assert len(found) == 1, f"{len(found)} message boxes of ShowModal"
            return found[0]
        assert time.monotonic() < deadline, f"no message box after {seconds:g} s"
        time.sleep(0.2)


def press(link: Link, box: int, button: int) -> None:
    """Posts to the box the WM_COMMAND of one of its buttons."""
    payload = uimsg.pack_window_tree(box, 0, 0, 100, 100, 300, "", "", codec_of(link))
    answer = link.call(proto.UI_WINDOW_TREE, payload, ANSWER_MS)
    assert answer.status == proto.OK, answer.describe()
    nodes, _ = uimsg.parse_window_tree(answer.payload, codec_of(link))
    (control,) = [int(str(node["hwnd"])) for node in nodes if node["id"] == button]
    entry = uimsg.msg_post(box, WM_COMMAND, button, control)
    answer = link.call(proto.UI_MESSAGES, uimsg.pack_messages([entry], 1000), ANSWER_MS)
    assert answer.status == proto.OK, answer.describe()
    assert uimsg.parse_messages(answer.payload)[1] == proto.OK


def cancel_boxes(link: Link) -> None:
    """After a failure: no box may stay open, with a call that waits for it."""
    with contextlib.suppress(OSError, AssertionError):
        for box in boxes(link):
            press(link, box, IDCANCEL)


def test_a_session_starts_without_a_late_result(com: Link) -> None:
    assert late_result(com) == NO_RESULT
    assert late_result(com, 1) == NO_RESULT
    assert com_bits(com) == 0
    # A request that is answered in time leaves none.
    released(com, create(com, INPROC))
    assert late_result(com) == NO_RESULT
    assert com_bits(com) == 0


@pytest.mark.parametrize(
    "payload",
    [b"", b"\x00", b"\x00" * 3, b"\x00" * 5],
    ids=["empty", "1-byte", "3-bytes", "5-bytes"],
)
def test_a_result_request_that_is_not_valid(com: Link, payload: bytes) -> None:
    answer = com.call(proto.COM_RESULT, payload, ANSWER_MS)
    assert answer.status == proto.E_BAD_ARGS, answer.describe()
    assert answer.payload == b""


@SERVERS
def test_a_call_that_waits_for_a_dialog_outlasts_its_deadline(
    com: Link, server: str
) -> None:
    handle = create(com, server)
    assert call(com, handle, "Counter") == commsg.i4(1)
    target = start(com, handle, "ShowModal", commsg.bstr("close me"), timeout_ms=1500)
    try:
        answer = expect_timeout(com, target)
        assert not answer.ui_stalled
        # The call goes on, and until it returns no COM command is run,
        # COM_RESULT included.
        assert com_bits(com) == proto.HEALTH_COM_BUSY
        refused = [
            (proto.COM_INVOKE, invoke_request(handle, "Counter")),
            (proto.COM_RELEASE, U32.pack(handle)),
            (proto.COM_CREATE, create_request(INPROC)),
            (proto.COM_GET_ACTIVE, class_field(LOCAL)),
            (proto.COM_RESULT, commsg.pack_result(target)),
            (proto.COM_RESULT, commsg.pack_result(0)),
        ]
        for cmd_id, payload in refused:
            answer = com.call(cmd_id, payload, ANSWER_MS)
            assert answer.status == proto.E_BUSY, answer.describe()
            assert answer.payload == b""
        # The UI commands are served meanwhile: they find the box of the
        # server and close it.
        box = wait_for_box(com)
        assert com_bits(com) == proto.HEALTH_COM_BUSY
        press(com, box, IDOK)
    except BaseException:
        cancel_boxes(com)
        raise
    result = collect(com, target)
    assert result_value(result) == commsg.i4(IDOK)
    # The refused requests were not run: the counter has not moved, and
    # the handle is still one.
    assert call(com, handle, "Counter") == commsg.i4(2)
    # COM_RESULT does not remove the result, and a request that is
    # answered in time does not either.
    assert late_result(com, target) == result
    assert late_result(com) == result
    assert late_result(com, target + 1000) == commsg.LateResult(
        proto.COM_RES_OTHER, target, proto.COM_INVOKE
    )
    released(com, handle)
    assert late_result(com) == result
    assert com_bits(com) == 0


EDGE_MS = 300
# Added to the time of the call; the deadline stays EDGE_MS.
EDGE_OFFSETS_MS = (0, 0, -20, 0, 20, 0, -50, 50)
EDGE_ROUNDS = 2


@SERVERS
def test_a_call_that_ends_at_its_deadline_gives_its_object_once(
    com: Link, server: str
) -> None:
    """Child(ms) with a deadline of about ms, as in test_jobs.py.

    Each request is answered once: with the object, or with E_TIMEOUT,
    and then the late result has the object. Either way the session gets
    one handle, and that handle is the new object.
    """
    parent = create(com, server)
    tally: dict[int, list[int]] = {offset: [0, 0] for offset in EDGE_OFFSETS_MS}
    number = 0
    for _ in range(EDGE_ROUNDS):
        for offset in EDGE_OFFSETS_MS:
            number += 1
            target = start(
                com, parent, "Child", commsg.i4(EDGE_MS + offset), timeout_ms=EDGE_MS
            )
            sent = [target]
            frames: list[Frame] = []
            end = time.monotonic() + ANSWER_S
            while not any(frame.req_id == target for frame in frames):
                assert time.monotonic() < end, f"request {number} got no answer"
                sent.append(com.send_request(proto.SYS_PING))
                frames += frames_within(com, PING_GAP_S)
            # A second answer to the request would come before the answer
            # to this ping.
            last = com.send_request(proto.SYS_PING)
            sent.append(last)
            while not any(frame.req_id == last for frame in frames):
                frames.append(com.recv_frame())
            assert sorted(frame.req_id for frame in frames) == sorted(sent), (
                f"request {number}: not one answer for each request"
            )
            (answer,) = [frame for frame in frames if frame.req_id == target]
            assert answer.cmd_id == proto.COM_INVOKE, answer.describe()
            if answer.status == proto.OK:
                value = commsg.parse_invoke(answer.payload)[1]
                tally[offset][0] += 1
                # The response was the answer: the request has no late
                # result, and the worker is free.
                assert com_bits(com) == 0, f"request {number}"
                assert late_result(com, target).state != proto.COM_RES_THIS
            else:
                assert answer.status == proto.E_TIMEOUT, answer.describe()
                assert answer.payload == b""
                tally[offset][1] += 1
                value = result_value(collect(com, target))
            child = object_handle(value)
            assert call(com, child, "Counter") == commsg.i4(1), f"request {number}"
            released(com, child)
    released(com, parent)
    assert frames_within(com, 0.3) == []
    # The summary of the run gets the number of requests that ended each
    # way.
    seen_in_this_run(
        "answers OK and E_TIMEOUT for each length of the call: "
        + ", ".join(
            f"{EDGE_MS + offset} ms {done} and {timed_out}"
            for offset, (done, timed_out) in sorted(tally.items())
        )
    )


def test_a_call_that_returned_before_the_deadline_check_leaves_no_late_result(
    com: Link,
) -> None:
    """The two passes of the net loop are those of
    test_a_worker_that_returned_before_the_deadline_check_answers_the_request
    in test_jobs.py: the deadline of the request passes at 300 ms, its
    call returns at 700 ms, and the net thread looks at the deadline at
    1000 ms. The response of the call is the answer, with its object.
    """
    need_debug(com)
    parent = create(com, INPROC)
    hold = U32.pack(500)
    for _ in range(3):
        batch = [
            (proto.SYS_HEALTH, b"", 0),
            (proto.COM_INVOKE, invoke_request(parent, "Child", commsg.i4(700)), 300),
            (proto.DBG_NET_HOLD, hold, 0),
        ]
        batch += [(proto.SYS_PING, b"", 0)] * (FRAMES_PER_PASS - len(batch))
        batch += [(proto.DBG_NET_HOLD, hold, 0), (proto.SYS_HEALTH, b"", 0)]
        ids = send_together(com, batch)
        frames = responses(com, len(ids))
        answers = {frame.req_id: frame for frame in frames}
        assert len(answers) == len(ids), "one request answered twice"
        target = ids[1]
        (first_pass,) = U32.unpack(answers[ids[2]].payload)
        (second_pass,) = U32.unpack(answers[ids[-2]].payload)
        if (second_pass - first_pass) & 0xFFFFFFFF == 1:
            break
        # The frames did not arrive together. Whichever answer the request
        # got, its object is released before the next attempt.
        if answers[target].status == proto.E_TIMEOUT:
            value = result_value(collect(com, target))
        else:
            assert answers[target].status == proto.OK, answers[target].describe()
            value = commsg.parse_invoke(answers[target].payload)[1]
        released(com, object_handle(value))
    else:
        pytest.fail(
            "the two holds did not run in two passes that follow each other "
            f"(passes {first_pass} and {second_pass} at the last attempt)"
        )

    assert frames[-1].req_id == target, "the request was answered before the hold ended"
    answer = answers[target]
    assert answer.status == proto.OK, answer.describe()
    child = object_handle(commsg.parse_invoke(answer.payload)[1])
    assert com_bits(com) == 0
    assert late_result(com, target).state != proto.COM_RES_THIS
    assert call(com, child, "Counter") == commsg.i4(1)
    released(com, child)
    released(com, parent)


@SERVERS
def test_a_cancel_tells_a_call_in_progress_from_a_request_that_waits(
    com: Link, server: str
) -> None:
    handle = create(com, server)
    running = start(com, handle, "Sleep", commsg.i4(3000), timeout_ms=ANSWER_MS)
    waiting = start(com, handle, "Counter", timeout_ms=ANSWER_MS)
    # The com thread has taken the first request by then.
    time.sleep(0.5)

    # The request that waits is not run: E_CANCELLED.
    cancel = com.send_request(proto.SYS_CANCEL, U32.pack(waiting))
    answer, found = responses(com, 2)
    assert (answer.req_id, answer.cmd_id) == (waiting, proto.COM_INVOKE)
    assert (answer.status, answer.payload) == (proto.E_CANCELLED, b"")
    assert (found.req_id, found.status) == (cancel, proto.OK)
    assert found.payload == U32.pack(1)

    # The call in progress goes on: E_TIMEOUT, and its result is kept.
    cancel = com.send_request(proto.SYS_CANCEL, U32.pack(running))
    answer, found = responses(com, 2)
    assert (answer.req_id, answer.cmd_id) == (running, proto.COM_INVOKE)
    assert (answer.status, answer.payload) == (proto.E_TIMEOUT, b"")
    assert (found.req_id, found.status) == (cancel, proto.OK)
    assert found.payload == U32.pack(1)
    assert com_bits(com) == proto.HEALTH_COM_BUSY
    assert result_value(collect(com, running)) == commsg.empty()

    assert call(com, handle, "Counter") == commsg.i4(1)
    released(com, handle)


@SERVERS
def test_a_request_that_waits_until_its_deadline_is_not_run(
    com: Link, server: str
) -> None:
    handle = create(com, server)
    first = start(com, handle, "Sleep", commsg.i4(1500), timeout_ms=ANSWER_MS)
    second = start(com, handle, "Counter", timeout_ms=300)
    answer = com.recv_response(second)
    assert answer.status == proto.E_BUSY, answer.describe()
    assert answer.payload == b""
    # No call was left running: the worker is not reported as occupied,
    # and the next request waits for its turn like the second one did.
    assert com_bits(com) == 0
    third = start(com, handle, "Counter", timeout_ms=ANSWER_MS)
    done, counted = responses(com, 2)
    assert (done.req_id, done.status) == (first, proto.OK), done.describe()
    assert commsg.parse_invoke(done.payload)[1] == commsg.empty()
    assert (counted.req_id, counted.status) == (third, proto.OK), counted.describe()
    # The second request was never run.
    assert commsg.parse_invoke(counted.payload)[1] == commsg.i4(1)
    assert late_result(com) == NO_RESULT
    assert com_bits(com) == 0
    released(com, handle)


def test_the_statuses_of_com_requests_during_a_ui_stall(com: Link) -> None:
    """Times in ms after DBG_PULSE_HOLD: the stall begins at about 1000 and
    ends at about 5000; the deadlines are at 2000 and 2300; the call of the
    first request returns at 3000.
    """
    need_debug(com)
    handle = create(com, INPROC)
    assert com.call(proto.DBG_PULSE_HOLD, U32.pack(5000)).status == proto.OK
    running = start(com, handle, "Sleep", commsg.i4(3000), timeout_ms=2000)
    waiting = start(com, handle, "Counter", timeout_ms=2300)

    # A call in progress: E_TIMEOUT in a stall too.
    answer = expect_timeout(com, running)
    assert answer.ui_stalled
    # A request that had not started: E_UI_STALLED, and it is never run.
    answer = com.recv_response(waiting)
    assert answer.status == proto.E_UI_STALLED, answer.describe()
    assert answer.payload == b""
    assert answer.ui_stalled
    # A new COM command, while the call runs.
    for cmd_id, payload in (
        (proto.COM_INVOKE, invoke_request(handle, "Counter")),
        (proto.COM_RESULT, commsg.pack_result(running)),
    ):
        answer = com.call(cmd_id, payload, ANSWER_MS)
        assert answer.status == proto.E_UI_STALLED, answer.describe()
        assert answer.payload == b""
    # The call returns inside the stall. Its result is kept, and
    # COM_RESULT is refused as long as the stall lasts.
    deadline = time.monotonic() + ANSWER_S
    while com_bits(com) != proto.HEALTH_COM_RESULT:
        assert time.monotonic() < deadline, "the call did not return"
        time.sleep(0.05)
    answer = com.call(proto.COM_RESULT, commsg.pack_result(running), ANSWER_MS)
    assert answer.status == proto.E_UI_STALLED, answer.describe()
    assert answer.ui_stalled
    assert com_bits(com) == proto.HEALTH_COM_RESULT

    assert com.wait_until_idle(15.0), "the stall of DBG_PULSE_HOLD did not end"
    assert result_value(collect(com, running)) == commsg.empty()
    assert call(com, handle, "Counter") == commsg.i4(1)
    released(com, handle)


@SERVERS
def test_the_object_of_a_late_result(com: Link, server: str) -> None:
    parent = create(com, server)
    target = start(com, parent, "Child", commsg.i4(1000), timeout_ms=SHORT_MS)
    expect_timeout(com, target)
    result = collect(com, target)
    child = object_handle(result_value(result))
    assert call(com, child, "Counter") == commsg.i4(1)
    # A second COM_RESULT returns the same handle and makes no object.
    assert late_result(com, target) == result
    released(com, parent)
    if server == LOCAL:
        # The child is the last object of the server.
        assert len(server_pids(com)) == 1
    assert call(com, child, "Counter") == commsg.i4(2)
    released(com, child)
    if server == LOCAL:
        assert wait_for_no_server(com), "the server has an object left"
    # The result stays as it was; its handle is none any more.
    assert late_result(com, target) == result
    assert release(com, child).status == proto.E_BAD_ARGS


# The layout of a handle (src/daemon/com.c): the entry of the table in
# the low 10 bits, and above it the generation of the entry, which the
# end of an object raises by 1, from the highest value to 1.
HANDLE_INDEX_BITS = 10
HANDLE_GENERATIONS = (1 << (32 - HANDLE_INDEX_BITS)) - 1


def test_the_object_of_a_late_result_is_no_handle_before_com_result(
    com: Link,
) -> None:
    """With one free entry in the table the test knows the handle that
    the next object gets, and sends it before a COM_RESULT has returned
    it."""
    parent = create(com, INPROC)
    children = [
        object_handle(call(com, parent, "Child"))
        for _ in range(proto.COM_MAX_HANDLES - 1)
    ]
    freed = children.pop()
    released(com, freed)
    index = freed & ((1 << HANDLE_INDEX_BITS) - 1)
    generation = freed >> HANDLE_INDEX_BITS
    generation = 1 if generation == HANDLE_GENERATIONS else generation + 1
    expected = (generation << HANDLE_INDEX_BITS) | index

    target = start(com, parent, "Child", commsg.i4(1000), timeout_ms=SHORT_MS)
    expect_timeout(com, target)
    wait_for_return(com)
    # The object exists and has its entry, and the session cannot name it.
    assert invoke(com, expected, "Counter").status == proto.E_BAD_ARGS
    assert release(com, expected).status == proto.E_BAD_ARGS
    assert invoke(com, parent, "Child").status == proto.E_TOO_LARGE
    assert com_bits(com) == proto.HEALTH_COM_RESULT

    child = object_handle(result_value(collect(com, target)))
    assert child == expected
    # The refused requests did not reach the object.
    assert call(com, child, "Counter") == commsg.i4(1)
    released(com, child)
    assert release(com, child).status == proto.E_BAD_ARGS
    # The end of the session releases the other 1023 objects.


def test_a_late_result_that_is_replaced_unread_releases_its_object(
    com: Link,
) -> None:
    parent = create(com, LOCAL)
    first = start(com, parent, "Child", commsg.i4(1000), timeout_ms=SHORT_MS)
    expect_timeout(com, first)
    wait_for_return(com)
    # No COM_RESULT asks for the object, and the next request times out
    # too. While its call runs, the first result is still there.
    second = start(com, parent, "Sleep", commsg.i4(1000), timeout_ms=SHORT_MS)
    expect_timeout(com, second)
    assert com_bits(com) == COM_BITS
    assert result_value(collect(com, second)) == commsg.empty()
    assert late_result(com, first) == commsg.LateResult(
        proto.COM_RES_OTHER, second, proto.COM_INVOKE
    )
    # The object of the first result was released with the result: the
    # parent is the last object of the server.
    released(com, parent)
    assert wait_for_no_server(com), "the object of the replaced result is held"


@SERVERS
def test_the_objects_of_an_array_in_a_late_result(com: Link, server: str) -> None:
    parent = create(com, server)
    target = start(
        com,
        parent,
        "MakeMixed",
        commsg.i4(2),
        commsg.i4(1),
        commsg.i4(3),
        commsg.i4(1000),
        timeout_ms=SHORT_MS,
    )
    expect_timeout(com, target)
    result = collect(com, target)
    made = items_of(result_value(result))
    assert len(made) == 5
    assert made[2] == commsg.bstr("xxx")
    objects = [object_handle(made[n]) for n in (0, 1, 3, 4)]
    assert len({parent, *objects}) == 5
    for obj in objects:
        assert call(com, obj, "Counter") == commsg.i4(1)
    # A second COM_RESULT returns the same handles and makes no object.
    assert late_result(com, target) == result
    released(com, parent)
    for obj in objects:
        assert call(com, obj, "Counter") == commsg.i4(2)
        released(com, obj)
    if server == LOCAL:
        assert wait_for_no_server(com), "the server has an object left"
    assert late_result(com, target) == result
    assert release(com, objects[0]).status == proto.E_BAD_ARGS


def test_the_objects_of_an_array_in_a_late_result_are_no_handles_before_com_result(
    com: Link,
) -> None:
    """The 6 objects of the array take the 6 entries that the table has
    left, before a COM_RESULT has returned their handles."""
    parent = create(com, INPROC)
    children = [
        object_handle(call(com, parent, "Child"))
        for _ in range(proto.COM_MAX_HANDLES - 1 - 6)
    ]
    target = start(
        com,
        parent,
        "MakeMixed",
        commsg.i4(3),
        commsg.i4(0),
        commsg.i4(0),
        commsg.i4(1000),
        timeout_ms=SHORT_MS,
    )
    expect_timeout(com, target)
    wait_for_return(com)
    assert invoke(com, parent, "Child").status == proto.E_TOO_LARGE
    objects = [
        object_handle(item) for item in items_of(result_value(collect(com, target)))
    ]
    assert len({parent, *children, *objects}) == proto.COM_MAX_HANDLES
    for obj in objects:
        assert call(com, obj, "Counter") == commsg.i4(1)
    # The end of the session releases the 1024 objects.


def test_a_late_result_with_an_array_that_is_replaced_unread_releases_its_objects(
    com: Link,
) -> None:
    parent = create(com, LOCAL)
    first = start(
        com,
        parent,
        "MakeMixed",
        commsg.i4(3),
        commsg.i4(1),
        commsg.i4(3),
        commsg.i4(1000),
        timeout_ms=SHORT_MS,
    )
    expect_timeout(com, first)
    wait_for_return(com)
    second = start(com, parent, "Sleep", commsg.i4(1000), timeout_ms=SHORT_MS)
    expect_timeout(com, second)
    assert result_value(collect(com, second)) == commsg.empty()
    assert late_result(com, first) == commsg.LateResult(
        proto.COM_RES_OTHER, second, proto.COM_INVOKE
    )
    # The 6 objects of the first result were released with it: the
    # parent is the last object of the server.
    released(com, parent)
    assert wait_for_no_server(com), "an object of the replaced result is held"


def test_a_late_result_ends_with_its_session(
    com: Link, open_link: OpenLink, secret: bytes
) -> None:
    parent = create(com, LOCAL)
    target = start(com, parent, "Child", commsg.i4(1000), timeout_ms=SHORT_MS)
    expect_timeout(com, target)
    wait_for_return(com)

    # The login of a second connection ends the session.
    second = open_link()
    second.timeout = ANSWER_S
    second.login(secret)
    com.read_until_closed(10.0)
    # The request is run after the worker has dropped the late result of
    # the ended session.
    assert late_result(second, target) == NO_RESULT
    assert late_result(second) == NO_RESULT
    assert com_bits(second) == 0
    # The parent and the object that nobody had seen are released.
    assert wait_for_no_server(second), "an object of the ended session is held"


def test_a_session_that_ends_during_a_call_leaves_no_late_result(
    com: Link, open_link: OpenLink, secret: bytes
) -> None:
    handle = create(com, LOCAL)
    start(com, handle, "Child", commsg.i4(3000), timeout_ms=ANSWER_MS)
    # The com thread has taken the request by then.
    time.sleep(0.5)
    second = open_link()
    second.timeout = ANSWER_S
    second.login(secret)
    com.read_until_closed(10.0)

    # The call goes on, and the worker is occupied until it has returned
    # and the objects of the ended session are released.
    assert com_bits(second) == proto.HEALTH_COM_BUSY
    answer = second.call(proto.COM_RESULT, commsg.pack_result(0), ANSWER_MS)
    assert answer.status == proto.E_BUSY, answer.describe()
    answer = not_busy(second, proto.COM_RESULT, commsg.pack_result(0))
    assert answer.status == proto.OK, answer.describe()
    assert commsg.parse_result(answer.payload) == NO_RESULT
    assert com_bits(second) == 0
    # The object that the call returned was released as well.
    assert wait_for_no_server(second), "an object of the ended session is held"
    released(second, create(second, INPROC))


def test_a_request_sent_with_the_login_is_refused_while_a_call_of_the_session_before_runs(
    com: Link, open_link: OpenLink, secret: bytes
) -> None:
    """SYS_AUTH and a COM request arrive in one read of the net thread.

    The login ends a session whose call still runs. The daemon abandons
    the jobs of that session before it decides about the request, so the
    request is refused at once, as one that arrives after the login is.
    Queued, it would be answered when the call has returned.
    """
    handle = create(com, LOCAL)
    start(com, handle, "Child", commsg.i4(3000), timeout_ms=ANSWER_MS)
    # The com thread has taken the request by then.
    time.sleep(0.5)
    second = open_link()
    second.timeout = ANSWER_S
    assert second.say_hello().status == proto.OK
    assert second.hello is not None
    proof = auth.client_proof(secret, second.client_nonce, second.hello.nonce)
    sent = time.monotonic()
    login, target = send_together(
        second,
        [
            (proto.SYS_AUTH, proof, 0),
            (proto.COM_RESULT, commsg.pack_result(0), ANSWER_MS),
        ],
    )
    first, answer = responses(second, 2)
    took = time.monotonic() - sent
    assert (first.req_id, first.status) == (login, proto.OK), first.describe()
    assert (answer.req_id, answer.cmd_id) == (target, proto.COM_RESULT), (
        answer.describe()
    )
    assert answer.status == proto.E_BUSY, answer.describe()
    # The call lasts 2.5 s more.
    assert took < 1.5, f"answered after {took:.1f} s"
    com.read_until_closed(10.0)
    answer = not_busy(second, proto.COM_RESULT, commsg.pack_result(0))
    assert answer.status == proto.OK, answer.describe()
    assert commsg.parse_result(answer.payload) == NO_RESULT
    assert com_bits(second) == 0
    assert wait_for_no_server(second), "an object of the ended session is held"


# ---- the first request after the end of a session -------------------------

# docs/PROTOCOL.md, COM, "Deadlines and the late result": a COM request
# waits while the com worker releases the objects of an ended session.
# With this many objects of the local server the first request of the
# next session was refused in every round before the daemon let it wait
# (docs/TESTING.md, "The first COM request of a session").
OBJECTS_BEFORE = 256


def health_counts(link: Link) -> tuple[int, int]:
    """The COM bits of `flags` and `jobs_abandoned` of SYS_HEALTH."""
    answer = link.call(proto.SYS_HEALTH)
    assert answer.status == proto.OK, answer.describe()
    (abandoned,) = struct.unpack_from("<I", answer.payload, 12)
    (flags,) = struct.unpack_from("<I", answer.payload, 20)
    return int(flags) & COM_BITS, int(abandoned)


@pytest.mark.parametrize("end", ["closed", "replaced"])
def test_the_first_request_of_a_session_waits_for_the_objects_of_the_session_before(
    com: Link, open_link: OpenLink, secret: bytes, end: str
) -> None:
    link = com
    for attempt in range(2):
        for _ in range(OBJECTS_BEFORE):
            create(link, LOCAL)
        assert len(server_pids(link)) == 1
        if end == "closed":
            link.close()
        # "replaced": the login of the second connection ends the session.
        second = open_link()
        second.timeout = ANSWER_S
        second.login(secret)
        answer = second.call(proto.COM_CREATE, create_request(INPROC), ANSWER_MS)
        assert answer.status == proto.OK, f"round {attempt}: {answer.describe()}"
        # The worker made the release before it started the request.
        assert health_counts(second) == (0, 0), f"round {attempt}"
        if end == "replaced":
            link.read_until_closed(10.0)
        assert wait_for_no_server(second), "an object of the ended session is held"
        released(second, U32.unpack(answer.payload)[0])
        link = second


def session_after_a_lingering_object(
    com: Link, open_link: OpenLink, secret: bytes, linger_ms: int
) -> Link:
    """Ends the session of `com` with an object that sleeps in its Release.

    Returns the session of a second connection, whose login ended the
    first: the com worker releases the object of the first, and that
    Release takes `linger_ms`. No call runs meanwhile.
    """
    handle = create(com, INPROC)
    assert call(com, handle, "Linger", commsg.i4(linger_ms)) == commsg.empty()
    second = open_link()
    second.timeout = ANSWER_S
    second.login(secret)
    com.read_until_closed(10.0)
    return second


def test_a_request_waits_while_the_release_for_an_ended_session_lasts(
    com: Link, open_link: OpenLink, secret: bytes
) -> None:
    linger_ms = 2000
    before = guest_tick(com)
    second = session_after_a_lingering_object(com, open_link, secret, linger_ms)
    target = second.send_request(proto.COM_CREATE, create_request(INPROC), ANSWER_MS)
    # The worker counts as occupied, by no call, and the request waits.
    assert health_counts(second) == (proto.HEALTH_COM_BUSY, 0)
    answer = second.recv_response(target)
    took = (guest_tick(second) - before) & 0xFFFFFFFF
    assert answer.status == proto.OK, answer.describe()
    # Sleep() can return some milliseconds early by the tick count.
    assert took >= linger_ms - 50, f"answered {took} ms after the session ended"
    assert health_counts(second) == (0, 0)
    released(second, U32.unpack(answer.payload)[0])


def test_a_request_whose_deadline_passes_during_such_a_release_is_not_run(
    com: Link, open_link: OpenLink, secret: bytes
) -> None:
    second = session_after_a_lingering_object(com, open_link, secret, 2500)
    before = guest_tick(second)
    # A creation that ran would start the local server.
    answer = second.call(proto.COM_CREATE, create_request(LOCAL), 300)
    took = (guest_tick(second) - before) & 0xFFFFFFFF
    # Not E_TIMEOUT: the request was not started, and nothing of it is
    # left.
    assert answer.status == proto.E_BUSY, answer.describe()
    assert answer.payload == b""
    # At the deadline: not at once, and not when the release had ended.
    assert 300 <= took < 1500, f"answered after {took} ms"
    assert health_counts(second) == (proto.HEALTH_COM_BUSY, 0)
    end = time.monotonic() + ANSWER_S
    while com_bits(second) & proto.HEALTH_COM_BUSY:
        assert time.monotonic() < end, "the com worker is occupied"
        time.sleep(0.05)
    assert late_result(second) == NO_RESULT
    assert com_bits(second) == 0
    assert not server_pids(second)
    released(second, create(second, INPROC))


def test_a_request_cancelled_during_such_a_release_is_not_run(
    com: Link, open_link: OpenLink, secret: bytes
) -> None:
    second = session_after_a_lingering_object(com, open_link, secret, 2000)
    # A creation that ran would start the local server.
    target = second.send_request(proto.COM_CREATE, create_request(LOCAL), ANSWER_MS)
    cancel = second.send_request(proto.SYS_CANCEL, U32.pack(target))
    answer, found = responses(second, 2)
    assert (answer.req_id, answer.cmd_id) == (target, proto.COM_CREATE)
    assert (answer.status, answer.payload) == (proto.E_CANCELLED, b"")
    assert (found.req_id, found.status) == (cancel, proto.OK)
    assert found.payload == U32.pack(1)
    # The release lasts, and the cancelled request is no call that
    # occupies the worker.
    assert health_counts(second) == (proto.HEALTH_COM_BUSY, 0)
    end = time.monotonic() + ANSWER_S
    while com_bits(second) & proto.HEALTH_COM_BUSY:
        assert time.monotonic() < end, "the com worker is occupied"
        time.sleep(0.05)
    # The com thread has taken the cancelled request from its queue by
    # the time it answers the next one.
    assert late_result(second) == NO_RESULT
    assert health_counts(second) == (0, 0)
    assert not server_pids(second)
    # The count of the calls that occupy the worker is as before: a call
    # that outlasts its deadline is counted once, and no more when it has
    # returned.
    handle = create(second, INPROC)
    running = start(second, handle, "Sleep", commsg.i4(1000), timeout_ms=SHORT_MS)
    expect_timeout(second, running)
    assert health_counts(second) == (proto.HEALTH_COM_BUSY, 1)
    assert result_value(collect(second, running)) == commsg.empty()
    assert health_counts(second) == (0, 0)
    released(second, handle)


def test_a_request_that_waits_for_such_a_release_when_its_deadline_passes_in_a_stall(
    com: Link, open_link: OpenLink, secret: bytes
) -> None:
    """Times in ms after DBG_PULSE_HOLD: the stall begins at about 1000 and
    ends at about 4000; the deadline is at 2000; the release, which began
    some milliseconds before the hold, ends at about 3000.
    """
    need_debug(com)
    second = session_after_a_lingering_object(com, open_link, secret, 3000)
    assert second.call(proto.DBG_PULSE_HOLD, U32.pack(4000)).status == proto.OK
    # Sent before the stall is reported, so the request is queued. A
    # creation that ran would start the local server.
    target = second.send_request(proto.COM_CREATE, create_request(LOCAL), 2000)
    answer = second.recv_response(target)
    # The status of a request that was not started, not E_TIMEOUT.
    assert answer.status == proto.E_UI_STALLED, answer.describe()
    assert answer.payload == b""
    assert answer.ui_stalled
    assert health_counts(second) == (proto.HEALTH_COM_BUSY, 0)
    assert second.wait_until_idle(15.0), "the stall or the release did not end"
    assert late_result(second) == NO_RESULT
    assert health_counts(second) == (0, 0)
    assert not server_pids(second)
    released(second, create(second, INPROC))


def test_a_request_queued_during_a_hold_of_win16mutex_runs_after_the_release(
    com: Link, com_servers: ComServers, open_link: OpenLink, secret: bytes
) -> None:
    """HANG16.EXE 1 4 waits 1 s and then holds Win16Mutex for 4 s.

    The login that ends a session and the COM_CREATE of the next session
    arrive in one write, about 0.3 s into the hold. The com thread, which
    the end of the session wakes, goes on only when the hold ends
    (docs/TESTING.md, "The order of the release and of the request"), and
    finds the end of the session and the request together. It releases
    the object of the ended session, which takes 1 s, and then starts the
    request.

    A round shows that order only when the write arrived inside the hold
    and before the stall was reported, which is 0.75 to 1 s into the
    hold. The test makes up to three rounds.
    """
    need_windows_9x(com, "Win16Mutex exists on Windows 9x only")
    delay_ms, hold_ms, linger_ms = 1000, 4000, 1000
    link = com
    seen = []
    for _ in range(3):
        handle = create(link, INPROC)
        assert call(link, handle, "Linger", commsg.i4(linger_ms)) == commsg.empty()
        # The hello before the hold: one write is left for the hold.
        second = open_link()
        second.timeout = ANSWER_S
        assert second.say_hello().status == proto.OK
        assert second.hello is not None
        proof = auth.client_proof(secret, second.client_nonce, second.hello.nonce)
        payload = procmsg.pack_proc_exec(
            0,
            0,
            0,
            f"{com_servers.path('HANG16.EXE')} 1 4",
            com_servers.directory,
            com_servers.codec,
        )
        started = link.call(proto.PROC_EXEC, payload, ANSWER_MS)
        assert started.status == proto.OK, started.describe()
        zero = guest_tick(link)
        while (guest_tick(link) - zero) & 0xFFFFFFFF < delay_ms + 300:
            time.sleep(0.01)
        login, target = send_together(
            second,
            [
                (proto.SYS_AUTH, proof, 0),
                (proto.COM_CREATE, create_request(INPROC), ANSWER_MS),
            ],
        )
        first, answer = responses(second, 2)
        took = (guest_tick(second) - zero) & 0xFFFFFFFF
        assert (first.req_id, first.status) == (login, proto.OK), first.describe()
        assert answer.req_id == target, answer.describe()
        link.read_until_closed(10.0)
        if answer.status == proto.E_UI_STALLED:
            seen.append(f"refused for the stall {took} ms after HANG16.EXE started")
        else:
            assert answer.status == proto.OK, answer.describe()
            # In either order of the arrival: when the request has run,
            # the object of the session before is released.
            assert health_counts(second) == (0, 0), f"answered after {took} ms"
            released(second, U32.unpack(answer.payload)[0])
            if took >= delay_ms + hold_ms + linger_ms - 100:
                # The release came after the hold and before the answer.
                seen_in_this_run(
                    f"answered {took} ms after HANG16.EXE started; results of "
                    f"the earlier rounds: {seen}"
                )
                return
            seen.append(f"answered {took} ms after HANG16.EXE started")
        assert second.wait_until_idle(30.0), "the stall of HANG16.EXE did not end"
        link = second
    pytest.fail("no round had the request queued inside the hold: " + "; ".join(seen))


def health_number(health: dict[str, object], name: str) -> int:
    value = health[name]
    assert isinstance(value, int)
    return value


def test_a_tool_of_the_bridge_waits_for_such_a_release_after_its_session_was_replaced(
    guest_run: GuestRun, com_servers: ComServers, open_link: OpenLink, secret: bytes
) -> None:
    """The bridge and the daemon, without a model of either: the session
    of the bridge ends while it holds an object that sleeps 2 s in its
    Release, and the next tool makes the bridge open a session and send
    the request of the tool while that release lasts.
    """
    linger_ms = 2000

    async def scenario(guest: Guest) -> None:
        held = await guest.call("com_create", class_name=INPROC)
        await guest.call(
            "com_call", handle=held["handle"], member="Linger", args=[linger_ms]
        )
        before = health_number(await guest.client.health(), "tick")
        # The login of another connection ends the session of the bridge.
        other = open_link()
        other.timeout = ANSWER_S
        other.login(secret)
        end = time.monotonic() + 10.0
        while guest.client.connected:
            assert time.monotonic() < end, "the bridge has its ended session"
            await asyncio.sleep(0.01)
        tool = asyncio.ensure_future(guest.call("com_create", class_name=INPROC))
        # The request of the tool waits in the daemon: no call occupies
        # the worker, and the tool has no answer.
        while True:
            health = await guest.client.health()
            if tool.done() or health_number(health, "jobs_pending"):
                break
            assert time.monotonic() < end, "the request of the tool was not sent"
            await asyncio.sleep(0.01)
        assert not tool.done(), tool.exception() or tool.result()
        assert health_number(health, "flags") & COM_BITS == proto.HEALTH_COM_BUSY
        assert health_number(health, "jobs_abandoned") == 0
        made = await tool
        took = (
            health_number(await guest.client.health(), "tick") - before
        ) & 0xFFFFFFFF
        # Sleep() can return some milliseconds early by the tick count.
        assert took >= linger_ms - 50, f"answered {took} ms after the session ended"
        assert guest.client.reconnects == 1
        # The handle of the session before is refused by the bridge, and
        # the new one works.
        assert "handle" in await guest.error("com_release", handle=held["handle"])
        await guest.call("com_release", handle=made["handle"])
        other.close()

    guest_run(scenario)


def test_a_release_that_outlasts_its_deadline(com: Link) -> None:
    parent = create(com, INPROC)
    child = object_handle(call(com, parent, "Child"))
    # The object sleeps in its last Release.
    assert call(com, child, "Linger", commsg.i4(1000)) == commsg.empty()
    target = com.send_request(proto.COM_RELEASE, U32.pack(child), SHORT_MS)
    expect_timeout(com, target)
    result = collect(com, target, proto.COM_RELEASE)
    assert (result.status, result.payload) == (proto.OK, b"")
    # The command took the handle when it started.
    assert release(com, child).status == proto.E_BAD_ARGS
    released(com, parent)


def test_a_creation_that_outlasts_its_deadline(com: Link) -> None:
    # The first object of the local server needs the start of a process.
    # Without other frames the net thread looks at the deadlines every
    # 200 ms, and with a deadline of 100 ms the server had started by
    # then on both guests of the minimal test set. The pings make the
    # thread look every few milliseconds, as in test_jobs.py.
    for _ in range(5):
        target = com.send_request(proto.COM_CREATE, create_request(LOCAL), 50)
        pings = []
        frames: list[Frame] = []
        end = time.monotonic() + ANSWER_S
        while not any(frame.req_id == target for frame in frames):
            assert time.monotonic() < end, "the request got no answer"
            pings.append(com.send_request(proto.SYS_PING))
            frames += frames_within(com, PING_GAP_S)
        last = com.send_request(proto.SYS_PING)
        while not any(frame.req_id == last for frame in frames):
            frames.append(com.recv_frame())
        assert sorted(frame.req_id for frame in frames) == sorted(
            [target, *pings, last]
        )
        (answer,) = [frame for frame in frames if frame.req_id == target]
        assert answer.cmd_id == proto.COM_CREATE, answer.describe()
        if answer.status != proto.E_BUSY:
            break
        # The com thread had not taken the request within 50 ms. Such a
        # request is never run, and the client sends it again.
        assert answer.payload == b""
        assert not server_pids(com)
        seen_in_this_run(
            "answered with E_BUSY: the request was not started within its deadline"
        )
    if answer.status == proto.E_TIMEOUT:
        assert answer.payload == b""
        result = collect(com, target, proto.COM_CREATE)
        assert result.status == proto.OK, result
        payload = result.payload
        how = "answered with E_TIMEOUT; the handle was in the late result"
    else:
        assert answer.status == proto.OK, answer.describe()
        payload = answer.payload
        how = "answered with the handle, not with E_TIMEOUT"
    (handle,) = U32.unpack(payload)
    # The summary of the run shows which of the two happened.
    seen_in_this_run(how)
    assert call(com, handle, "Counter") == commsg.i4(1)
    released(com, handle)
    assert wait_for_no_server(com), "the server has an object left"


# ---- what a call can wait for ---------------------------------------------

NO_FILTER = "Wine does not ask the message filter of the server"


def test_a_rejected_call_is_made_again_until_the_server_takes_it(com: Link) -> None:
    need_windows_9x(com, NO_FILTER)
    handle = create(com, LOCAL)
    assert call(com, handle, "Counter") == commsg.i4(1)
    before = guest_tick(com)
    assert call(com, handle, "Reject", commsg.i4(1500)) == commsg.empty()
    # The deadline of this request is far: the daemon has OLE repeat the
    # call until the server takes it.
    assert call(com, handle, "Counter") == commsg.i4(2)
    assert (guest_tick(com) - before) & 0xFFFFFFFF >= 1400
    assert late_result(com) == NO_RESULT
    released(com, handle)


def rejection_line(late: bool, took: int) -> str:
    """The line of the run summary for a request with a deadline of 1.5 s
    that was rejected until that deadline."""
    if late:
        return (
            f"answered with E_TIMEOUT within {took} ms of the guest (deadline "
            "1500 ms); the rejection was the late result"
        )
    return (
        "the rejection was the answer to the request, within "
        f"{took} ms of the guest (deadline 1500 ms)"
    )


def test_a_call_that_is_rejected_until_its_deadline_ends_as_rejected(
    com: Link,
) -> None:
    need_windows_9x(com, NO_FILTER)
    handle = create(com, LOCAL)
    assert call(com, handle, "Counter") == commsg.i4(1)
    assert call(com, handle, "Reject", commsg.i4(4000)) == commsg.empty()
    before = guest_tick(com)
    target = start(com, handle, "Counter", timeout_ms=1500)
    answer = com.recv_response(target)
    took = (guest_tick(com) - before) & 0xFFFFFFFF
    # The last call that the daemon asks for comes at most 0.1 s before
    # the deadline, and its rejection up to 0.14 s later (M4): the
    # response of the worker comes shortly before the deadline or after
    # it. It is the late result when the net thread has answered the
    # request with E_TIMEOUT before it, at a deadline check.
    late = answer.status == proto.E_TIMEOUT
    if late:
        assert answer.payload == b""
        result = collect(com, target)
        status, payload = result.status, result.payload
    else:
        status, payload = answer.status, answer.payload
    assert 1200 <= took < 2500, f"answered after {took} ms"
    assert status == proto.E_HRESULT
    failure = commsg.parse_failure(payload)
    # The first call of the request asks the object for the id of the name.
    assert (failure.hresult, failure.step) == (RPC_E_CALL_REJECTED, proto.COM_STEP_NAME)
    seen_in_this_run(rejection_line(late, took))
    # No call of the request reached the object. This call is repeated
    # until the server takes calls again.
    assert call(com, handle, "Counter") == commsg.i4(2)
    released(com, handle)


def test_a_cancel_ends_the_repeating_of_a_rejected_call(com: Link) -> None:
    need_windows_9x(com, NO_FILTER)
    handle = create(com, LOCAL)
    assert call(com, handle, "Counter") == commsg.i4(1)
    assert call(com, handle, "Reject", commsg.i4(6000)) == commsg.empty()
    before = guest_tick(com)
    target = start(com, handle, "Counter", timeout_ms=ANSWER_MS)
    # The daemon has OLE repeat the call by then.
    time.sleep(0.7)
    cancel = com.send_request(proto.SYS_CANCEL, U32.pack(target))
    answer, found = responses(com, 2)
    assert (answer.req_id, answer.cmd_id) == (target, proto.COM_INVOKE)
    assert (answer.status, answer.payload) == (proto.E_TIMEOUT, b"")
    assert (found.req_id, found.status) == (cancel, proto.OK)
    assert found.payload == U32.pack(1)
    # Nobody waits for the call any more. The daemon asks for no further
    # call, and the worker is free long before the server takes calls
    # again and before the deadline of the request.
    result = collect(com, target)
    took = (guest_tick(com) - before) & 0xFFFFFFFF
    assert took < 3000, f"the worker was free after {took} ms"
    assert result.status == proto.E_HRESULT, result
    failure = commsg.parse_failure(result.payload)
    assert (failure.hresult, failure.step) == (RPC_E_CALL_REJECTED, proto.COM_STEP_NAME)
    # No call of the request reached the object.
    assert call(com, handle, "Counter") == commsg.i4(2)
    released(com, handle)


def test_the_end_of_a_session_ends_the_repeating_of_a_rejected_call(
    com: Link, open_link: OpenLink, secret: bytes
) -> None:
    need_windows_9x(com, NO_FILTER)
    handle = create(com, LOCAL)
    assert call(com, handle, "Reject", commsg.i4(8000)) == commsg.empty()
    before = guest_tick(com)
    start(com, handle, "Counter", timeout_ms=ANSWER_MS)
    # The daemon has OLE repeat the call by then.
    time.sleep(0.7)
    # The login of a second connection ends the session.
    second = open_link()
    second.timeout = ANSWER_S
    second.login(secret)
    com.read_until_closed(10.0)
    # The call ends, and the worker releases the object of the ended
    # session, long before the server takes calls again and before the
    # deadline of the request.
    end = time.monotonic() + ANSWER_S
    while com_bits(second) & proto.HEALTH_COM_BUSY:
        assert time.monotonic() < end, "the com worker is occupied"
        time.sleep(0.05)
    took = (guest_tick(second) - before) & 0xFFFFFFFF
    assert took < 4000, f"the worker was free after {took} ms"
    assert late_result(second) == NO_RESULT
    assert wait_for_no_server(second), "the object of the ended session is held"
    assert (guest_tick(second) - before) & 0xFFFFFFFF < 6000


def test_a_call_that_the_server_refuses_for_good_is_not_made_again(
    com: Link,
) -> None:
    need_windows_9x(com, NO_FILTER)
    handle = create(com, LOCAL)
    assert call(com, handle, "Counter") == commsg.i4(1)
    # Mode 1: the server answers SERVERCALL_REJECTED.
    rejecting = call(com, handle, "Reject", commsg.i4(2500), commsg.i4(1))
    assert rejecting == commsg.empty()
    before = guest_tick(com)
    failure = invoke_failure(invoke(com, handle, "Counter"))
    assert (failure.hresult, failure.step) == (RPC_E_CALL_REJECTED, proto.COM_STEP_NAME)
    assert (guest_tick(com) - before) & 0xFFFFFFFF < 1000
    assert late_result(com) == NO_RESULT
    while (guest_tick(com) - before) & 0xFFFFFFFF < 2700:
        time.sleep(0.2)
    assert call(com, handle, "Counter") == commsg.i4(2)
    released(com, handle)


def test_a_release_reaches_a_server_that_rejects_calls(com: Link) -> None:
    need_windows_9x(com, NO_FILTER)
    parent = create(com, LOCAL)
    child = object_handle(call(com, parent, "Child"))
    assert call(com, parent, "Reject", commsg.i4(8000)) == commsg.empty()
    before = guest_tick(com)
    # Neither release waits for the end of the rejection, and both
    # arrive while it lasts: the server ends with its last object.
    released(com, child)
    released(com, parent)
    assert (guest_tick(com) - before) & 0xFFFFFFFF < 1500
    assert wait_for_no_server(com), "the server has an object left"
    took = (guest_tick(com) - before) & 0xFFFFFFFF
    seen_in_this_run(f"no server process was left {took} ms after Reject(8000)")
    assert took < 5000
    assert late_result(com) == NO_RESULT


def test_a_call_in_progress_during_a_stall_of_a_16_bit_task(
    com: Link, com_servers: ComServers
) -> None:
    """HANG16.EXE 2 8 waits 2 s and then holds Win16Mutex for 8 s. The call
    to the local server would take 4 s; it returns when the hold ends
    (docs/TESTING.md, M5), after its deadline of 6 s.
    """
    need_windows_9x(com, "Win16Mutex exists on Windows 9x only")
    handle = create(com, LOCAL)
    payload = procmsg.pack_proc_exec(
        0,
        0,
        0,
        f"{com_servers.path('HANG16.EXE')} 2 8",
        com_servers.directory,
        com_servers.codec,
    )
    started = com.call(proto.PROC_EXEC, payload, ANSWER_MS)
    assert started.status == proto.OK, started.describe()
    target = start(com, handle, "Sleep", commsg.i4(4000), timeout_ms=6000)
    answer = expect_timeout(com, target)
    assert answer.ui_stalled
    for cmd_id, payload in (
        (proto.COM_INVOKE, invoke_request(handle, "Counter")),
        (proto.COM_RESULT, commsg.pack_result(target)),
    ):
        answer = com.call(cmd_id, payload, ANSWER_MS)
        assert answer.status == proto.E_UI_STALLED, answer.describe()
        assert answer.payload == b""
    assert com.wait_until_idle(30.0), "the stall of HANG16.EXE did not end"
    assert result_value(collect(com, target)) == commsg.empty()
    assert call(com, handle, "Counter") == commsg.i4(1)
    released(com, handle)


def test_a_server_that_is_ended_during_a_call(com: Link) -> None:
    # Windows 9x only: under Wine the class of a server that PROC_KILL
    # has ended cannot be created for a time (see
    # test_get_active_attaches_to_a_running_server).
    need_windows_9x(com, "the HRESULTs are those of the OLE of Windows 9x")
    need_a_system_for_a_forced_end(com)
    handle = create(com, LOCAL)
    (pid,) = server_pids(com)
    target = start(com, handle, "Sleep", commsg.i4(20000), timeout_ms=1000)
    expect_timeout(com, target)
    killed = com.call(proto.PROC_KILL, procmsg.pack_proc_kill(pid, 99), ANSWER_MS)
    assert killed.status == proto.OK, killed.describe()
    # The call returns: within 1 s on Windows 95, 3 to 4 s after the end
    # of the process on Windows 98, 98 SE and Me (M11).
    result = collect(com, target)
    assert result.status == proto.E_HRESULT, result
    failure = commsg.parse_failure(result.payload)
    assert (failure.hresult, failure.step) == (RPC_S_CALL_FAILED, proto.COM_STEP_INVOKE)
    # The handle is still one; a call through it fails at once, and its
    # release does not wait.
    failure = invoke_failure(invoke(com, handle, "Counter"))
    assert (failure.hresult, failure.step) == (
        RPC_S_SERVER_UNAVAILABLE,
        proto.COM_STEP_NAME,
    )
    released(com, handle)
    # The ended server is gone, and a new object starts a new one. The
    # process id does not tell the two apart: on Windows 95 retail and
    # Windows 98 SE the new server had the id of the ended one in most
    # runs (docs/TESTING.md, "The deadlines of COM requests and the late
    # result").
    assert not server_pids(com)
    again = create(com, LOCAL)
    assert len(server_pids(com)) == 1
    assert call(com, again, "Counter") == commsg.i4(1)
    released(com, again)


@pytest.mark.parametrize(
    "inside_a_call", [False, True], ids=["object held", "inside a call"]
)
def test_a_local_server_outlives_the_worker_that_was_its_client(
    com: Link, next_worker: NextWorker, inside_a_call: bool
) -> None:
    """The worker of the daemon ends by an exception while it holds an
    object of the local server, or while it is inside a call to it
    (PLAN.md, section 10, item 9). Nobody releases that object, and the
    daemon ends no server: the test does, with PROC_KILL.
    """
    need_debug(com)
    # Under Wine the class of a server that PROC_KILL has ended cannot be
    # created for a time (see test_get_active_attaches_to_a_running_server).
    need_windows_9x(com, "the test ends the server with PROC_KILL")
    need_a_system_for_a_forced_end(com)
    handle = create(com, LOCAL)
    assert call(com, handle, "Counter") == commsg.i4(1)
    (pid,) = server_pids(com)
    restarts, _ = worker_restarts(com)
    if inside_a_call:
        start(com, handle, "Sleep", commsg.i4(4000), timeout_ms=ANSWER_MS)
        # The com thread has taken the request by then.
        time.sleep(0.5)
    com.send_request(proto.DBG_CRASH)
    com.read_until_closed(15.0)
    link = worker_after(next_worker, restarts)
    try:
        assert worker_restarts(link)[1] == EXIT_FAULT
        # The server runs on, and the next worker gets its objects from
        # that process: a new object, not the one of the worker before.
        # On Windows Me one of 25 creations got its object from a second
        # server process, which OLE had started for it, while the first
        # still ran (docs/TESTING.md, "Windows Me: two tests"). Whether
        # the second process ends with the release below was not seen:
        # that run ended at the comparison of the two ids. The test
        # adds a line to the summary of the run that says which process
        # served the new object.
        assert server_pids(link) == [pid]
        new = create(link, LOCAL)
        served = get(link, new, "ProcessId").value
        assert isinstance(served, int)
        served &= 0xFFFFFFFF
        if served != pid:
            seen_in_this_run(
                "the next worker got its object from a second server process, "
                f"with the id {served}; the id of the first is {pid}"
            )
            assert link.hello is not None
            assert link.hello.os_minor == 90, (served, pid)
            assert sorted(server_pids(link)) == sorted([pid, served])
        else:
            seen_in_this_run(
                "the next worker got its object from the server process that "
                f"was already running, with the id {pid}"
            )
        assert call(link, new, "Counter") == commsg.i4(1)
        released(link, new)
        # The object of the worker that ended is still counted: the
        # server does not end with the last object of this session.
        time.sleep(3.0)
        assert server_pids(link) == [pid]
    finally:
        # Nobody can release the object of the worker that ended, so
        # PROC_KILL ends its server. A second server process is ended too
        # when it still runs, which it does only after a failure above.
        for left in server_pids(link):
            link.call(proto.PROC_KILL, procmsg.pack_proc_kill(left, 99), ANSWER_MS)
        wait_for_no_server(link)


# ---- COM_MEMBERS ----------------------------------------------------------

TKIND_DISPATCH = 4
VT_HRESULT = 25
E_NOTIMPL = 0x80004001
RPC_S_CALL_FAILED_DNE = 0x800706BF
DISPID_HIDDEN = 19
DISPID_LASTPUT = 6
DISPID_TAG = 7
# MODALSRV.EXE /regserver registers the type library of the test object;
# the default value of this key is the path of MODALSRV.TLB.
TYPELIB_KEY = "TypeLib\\{9ECA9FDA-676A-45AF-821E-E590E4F0B988}\\1.0\\0\\win32"

_METHOD, _GET = proto.COM_METHOD, proto.COM_GET
_PUT, _PUTREF = proto.COM_PUT, proto.COM_PUTREF
_I4, _BSTR, _DISPATCH, _VARIANT, _VOID = 3, 8, 9, 12, 24

# What COM_MEMBERS lists for the test object (g_testobj_funcs and
# g_testobj_vars of src/fixtures/testobj.c): the functions without Hidden,
# which has the restricted flag, and without Release, which has the id of
# IUnknown::Release, then the variables. The type library has names of
# parameters for the methods only.
TEST_MEMBERS = (
    commsg.Member(1, _METHOD, _VARIANT, 1, 0, ("Echo", "what")),
    commsg.Member(2, _METHOD, _I4, 1, 0, ("ShowModal", "text")),
    commsg.Member(3, _METHOD, _VOID, 1, 0, ("Sleep", "ms")),
    commsg.Member(4, _METHOD, _I4, 0, 0, ("Counter",)),
    commsg.Member(5, _GET, _VARIANT, 0, 0, ("Value",)),
    commsg.Member(5, _PUT, _VOID, 1, 0, ("Value",)),
    commsg.Member(5, _PUTREF, _VOID, 1, 0, ("Value",)),
    commsg.Member(8, _METHOD, _VOID, 3, 1, ("Raise", "code", "text", "deferred")),
    commsg.Member(9, _METHOD, _DISPATCH, 1, 1, ("Child", "ms")),
    commsg.Member(10, _METHOD, _I4, 2, 1, ("Opt", "a", "b")),
    commsg.Member(11, _METHOD, _VARIANT, 2, 0, ("MakeArray", "rows", "cols")),
    commsg.Member(12, _METHOD, _VARIANT, 1, 0, ("MakeObjects", "n")),
    commsg.Member(13, _METHOD, _VOID, 2, 1, ("Reject", "ms", "mode")),
    commsg.Member(14, _METHOD, _VOID, 0, 0, ("Crash",)),
    commsg.Member(15, _METHOD, _VOID, 0, 0, ("Quit",)),
    commsg.Member(16, _GET, _I4, 0, 0, ("ProcessId",)),
    commsg.Member(17, _GET, _I4, 0, 0, ("ThreadId",)),
    commsg.Member(18, _METHOD, _VARIANT, 1, 0, ("Exotic", "kind")),
    commsg.Member(20, _METHOD, _VOID, 1, 0, ("Linger", "ms")),
    commsg.Member(21, _METHOD, _BSTR, 1, 0, ("Describe", "what")),
    commsg.Member(
        22, _METHOD, _VARIANT, 4, 2, ("MakeTyped", "vt", "n", "lower", "label")
    ),
    commsg.Member(23, _METHOD, _VARIANT, 1, 0, ("MakeNested", "levels")),
    commsg.Member(24, _METHOD, _VARIANT, 1, 0, ("MakeGrid", "dims")),
    commsg.Member(
        25, _METHOD, _VARIANT, 4, 1, ("MakeMixed", "objects", "texts", "chars", "ms")
    ),
    commsg.Member(DISPID_TAG, _GET | _PUT, _VARIANT, 0, 0, ("Tag",)),
    commsg.Member(DISPID_LASTPUT, _GET, _I4, 0, 0, ("LastPut",)),
)
# Hidden and Release are the last two functions of the type: with this
# limit the list ends before them, and the variables follow them.
FUNCTIONS_LISTED = 24


def members_request(
    link: Link, handle: int, max_items: int = 0, timeout_ms: int = ANSWER_MS
) -> Frame:
    return link.call(
        proto.COM_MEMBERS, commsg.pack_members(handle, max_items), timeout_ms
    )


def members(link: Link, handle: int, max_items: int = 0) -> commsg.Members:
    """COM_MEMBERS that must succeed."""
    answer = members_request(link, handle, max_items)
    assert answer.status == proto.OK, answer.describe()
    return commsg.parse_members(answer.payload)


@SERVERS
def test_the_members_of_the_test_object(com: Link, server: str) -> None:
    # Wine counts 7 functions more for this type than it describes
    # (docs/TESTING.md, "The fixtures"): there this test also shows that
    # the daemon leaves out what GetFuncDesc does not find.
    handle = create(com, server)
    assert members(com, handle) == commsg.Members(
        False, TKIND_DISPATCH, "ITestObj", TEST_MEMBERS
    )
    # The list is read from the type information: no member was called.
    assert call(com, handle, "Counter") == commsg.i4(1)
    assert late_result(com) == NO_RESULT
    released(com, handle)


def test_a_restricted_function_is_no_member(com: Link) -> None:
    handle = create(com, INPROC)
    # The object has the function, and Invoke calls it.
    assert call(com, handle, "Hidden") == commsg.i4(7)
    assert call(com, handle, DISPID_HIDDEN) == commsg.i4(7)
    listed = members(com, handle).members
    assert DISPID_HIDDEN not in [member.id for member in listed]
    assert "Hidden" not in [member.names[0] for member in listed]
    released(com, handle)


def test_a_function_with_the_id_of_a_function_of_iunknown_is_no_member(
    com: Link,
) -> None:
    handle = create(com, INPROC)
    listed = members(com, handle).members
    assert not [member for member in listed if member.id in BASE_IDS]
    assert "Release" not in [member.names[0] for member in listed]
    # Neither it nor Hidden counts as a member that a cut list lacks: the
    # variables after them do.
    cut = members(com, handle, FUNCTIONS_LISTED)
    assert cut.truncated
    assert [member.id for member in cut.members][-1] == 25
    whole = members(com, handle, len(TEST_MEMBERS))
    assert not whole.truncated
    released(com, handle)


def test_a_read_only_variable_is_listed_without_put(com: Link) -> None:
    handle = create(com, INPROC)
    kinds = {
        member.names[0]: member.kinds
        for member in members(com, handle).members
        if member.id in (DISPID_TAG, DISPID_LASTPUT)
    }
    assert kinds == {"Tag": _GET | _PUT, "LastPut": _GET}
    released(com, handle)


def test_max_items_cuts_the_list_of_members(com: Link) -> None:
    handle = create(com, INPROC)
    count = len(TEST_MEMBERS)
    # The type has two entries more than the list, the restricted Hidden
    # and Release with the id of IUnknown::Release: neither is a member
    # that a list of `count` lacks.
    for limit, truncated in (
        (count + 1, False),
        (count, False),
        (count - 1, True),
        (FUNCTIONS_LISTED, True),
        (1, True),
    ):
        found = members(com, handle, limit)
        assert found.truncated is truncated, limit
        assert found.members == TEST_MEMBERS[:limit], limit
        assert (found.type_kind, found.type_name) == (TKIND_DISPATCH, "ITestObj")
    released(com, handle)


def test_members_of_no_handle_of_the_session(com: Link) -> None:
    handle = create(com, INPROC)
    released(com, handle)
    for value in (handle, 0, 0x12345):
        answer = members_request(com, value)
        assert answer.status == proto.E_BAD_ARGS, answer.describe()
        assert answer.payload == b""


@pytest.mark.parametrize(
    "payload",
    [b"", U32.pack(1), U32.pack(1) + b"\x00" * 3, U32.pack(1) + U32.pack(0) + b"\x00"],
    ids=["empty", "handle-only", "short", "byte-after"],
)
def test_members_requests_that_are_not_valid(com: Link, payload: bytes) -> None:
    answer = com.call(proto.COM_MEMBERS, payload, ANSWER_MS)
    assert answer.status == proto.E_BAD_ARGS, answer.describe()
    assert answer.payload == b""


@SERVERS
def test_an_object_that_reports_no_type_information(com: Link, server: str) -> None:
    """The test object loads its type information from the registered
    type library at each call. While the registered path names no file,
    its GetTypeInfoCount reports 0 and its GetTypeInfo fails.
    """
    codec = codec_of(com)
    root = regmsg.root_value("HKCR")
    value = regmsg.pack_reg_value_ref(root, TYPELIB_KEY, "", codec)
    registered = com.call(proto.REG_GET, value)
    assert registered.status == proto.OK, registered.describe()
    value_type, data = regmsg.parse_reg_get(registered.payload)
    handle = create(com, server)
    assert members(com, handle).members == TEST_MEMBERS
    nowhere = regmsg.encode_value(regmsg.REG_SZ, "C:\\NOSUCH.TLB", codec)
    try:
        changed = com.call(
            proto.REG_SET,
            regmsg.pack_reg_set(root, TYPELIB_KEY, "", regmsg.REG_SZ, nowhere, codec),
        )
        assert changed.status == proto.OK, changed.describe()
        # The daemon answers for the count of 0 and does not ask further:
        # GetTypeInfo of the object would give the HRESULT of
        # LoadRegTypeLib.
        assert failure(members_request(com, handle)) == (
            E_NOTIMPL,
            proto.COM_STEP_TYPEINFO,
        )
    finally:
        restored = com.call(
            proto.REG_SET,
            regmsg.pack_reg_set(root, TYPELIB_KEY, "", value_type, data, codec),
        )
        assert restored.status == proto.OK, restored.describe()
    assert members(com, handle).members == TEST_MEMBERS
    released(com, handle)


def test_the_members_of_an_object_whose_server_is_gone(com: Link) -> None:
    # Windows 9x only, as test_a_server_that_is_ended_during_a_call.
    need_windows_9x(com, "the HRESULTs are those of the OLE of Windows 9x")
    need_a_system_for_a_forced_end(com)
    handle = create(com, LOCAL)
    (pid,) = server_pids(com)
    killed = com.call(proto.PROC_KILL, procmsg.pack_proc_kill(pid, 99), ANSWER_MS)
    assert killed.status == proto.OK, killed.describe()
    # GetTypeInfoCount fails as every call to this object does, and the
    # daemon then answers with the HRESULT of GetTypeInfo: 0x800706BA on
    # Windows 98 SE, 0x800706BF on Windows 95 retail, at once.
    answer = members_request(com, handle)
    hresult, step = failure(answer)
    assert step == proto.COM_STEP_TYPEINFO
    assert hresult in (RPC_S_SERVER_UNAVAILABLE, RPC_S_CALL_FAILED_DNE)
    called = invoke_failure(invoke(com, handle, "Counter"))
    assert (called.hresult, called.step) == (hresult, proto.COM_STEP_NAME)
    seen_in_this_run(f"COM_MEMBERS and COM_INVOKE failed with {hresult:#010x}")
    released(com, handle)
    assert not server_pids(com)


def test_members_wait_until_a_server_that_rejects_calls_takes_them(com: Link) -> None:
    need_windows_9x(com, NO_FILTER)
    handle = create(com, LOCAL)
    before = guest_tick(com)
    assert call(com, handle, "Reject", commsg.i4(1500)) == commsg.empty()
    # GetTypeInfoCount and GetTypeInfo are calls to the object: the
    # daemon has OLE repeat them as it does a call of a member.
    assert members(com, handle).members == TEST_MEMBERS
    assert (guest_tick(com) - before) & 0xFFFFFFFF >= 1400
    assert late_result(com) == NO_RESULT
    released(com, handle)


def test_members_that_are_rejected_until_the_deadline(com: Link) -> None:
    need_windows_9x(com, NO_FILTER)
    handle = create(com, LOCAL)
    assert call(com, handle, "Reject", commsg.i4(4000)) == commsg.empty()
    before = guest_tick(com)
    target = com.send_request(proto.COM_MEMBERS, commsg.pack_members(handle, 0), 1500)
    answer = com.recv_response(target)
    took = (guest_tick(com) - before) & 0xFFFFFFFF
    # As for a call of a member
    # (test_a_call_that_is_rejected_until_its_deadline_ends_as_rejected):
    # the rejection is the answer to the request, or the late result
    # after an answer E_TIMEOUT.
    late = answer.status == proto.E_TIMEOUT
    if late:
        assert answer.payload == b""
        result = collect(com, target, proto.COM_MEMBERS)
        status, payload = result.status, result.payload
    else:
        status, payload = answer.status, answer.payload
        assert late_result(com) == NO_RESULT
    assert 1200 <= took < 2500, f"answered after {took} ms"
    assert status == proto.E_HRESULT
    found = commsg.parse_failure(payload)
    assert (found.hresult, found.step) == (
        RPC_E_CALL_REJECTED,
        proto.COM_STEP_TYPEINFO,
    )
    seen_in_this_run(rejection_line(late, took))
    # The next request is repeated until the server takes calls again.
    assert members(com, handle).members == TEST_MEMBERS
    released(com, handle)


def probe_runs(link: Link, pid: int) -> bool:
    answer = link.call(proto.PROC_LIST)
    assert answer.status == proto.OK, answer.describe()
    return any(
        int(str(process["pid"])) == pid
        and ("\\" + str(process["exe"]).upper()).endswith("\\COMPROBE.EXE")
        for process in procmsg.parse_proc_list(answer.payload, codec_of(link))
    )


def test_members_of_a_server_that_another_client_keeps_in_a_call(
    com: Link, com_servers: ComServers
) -> None:
    """COMPROBE.EXE sleepcall 4000 creates an object of the running local
    server and calls its Sleep(4000). The server takes no other call
    meanwhile: the calls of COM_MEMBERS wait, the request is answered at
    its deadline, and the list is the late result.
    """
    handle = create(com, LOCAL)
    direct = members_request(com, handle)
    assert direct.status == proto.OK, direct.describe()
    report = com_servers.path("PROBE.TXT")
    payload = procmsg.pack_proc_exec(
        0,
        0,
        0,
        f"{com_servers.path('COMPROBE.EXE')} {report} sleepcall 4000",
        com_servers.directory,
        com_servers.codec,
    )
    started = com.call(proto.PROC_EXEC, payload, ANSWER_MS)
    assert started.status == proto.OK, started.describe()
    pid = int(str(procmsg.parse_proc_exec(started.payload)["pid"]))
    try:
        # Until the probe is inside its call, the list comes at once.
        at_once = 0
        end = time.monotonic() + 15.0
        while True:
            assert time.monotonic() < end, "no request waited for the server"
            target = com.send_request(
                proto.COM_MEMBERS, commsg.pack_members(handle, 0), 500
            )
            answer = com.recv_response(target)
            if answer.status == proto.OK:
                assert answer.payload == direct.payload
                at_once += 1
            elif answer.status == proto.E_BUSY:
                # The com thread had not taken the request within its
                # deadline, while the probe started. Such a request is
                # never run, and the client sends it again.
                assert answer.payload == b""
                seen_in_this_run(
                    "answered with E_BUSY: the request was not started within "
                    "its deadline"
                )
            else:
                break
            time.sleep(0.1)
        assert answer.status == proto.E_TIMEOUT, answer.describe()
        assert answer.payload == b""
        assert health_counts(com) == (proto.HEALTH_COM_BUSY, 1)
        busy = members_request(com, handle)
        assert busy.status == proto.E_BUSY, busy.describe()
        result = collect(com, target, proto.COM_MEMBERS)
        assert (result.status, result.payload) == (proto.OK, direct.payload)
        assert health_counts(com) == (0, 0)
        # The files of the fixture are removed after the module: the
        # probe must have ended by then.
        end = time.monotonic() + 15.0
        while probe_runs(com, pid):
            assert time.monotonic() < end, "COMPROBE.EXE still runs"
            time.sleep(0.25)
    finally:
        if probe_runs(com, pid):
            com.call(proto.PROC_KILL, procmsg.pack_proc_kill(pid, 99), ANSWER_MS)
        com.call(proto.FS_DELETE, fsmsg.pack_path(report, com_servers.codec))
    released(com, handle)
    seen_in_this_run(
        f"requests answered with the list before the call of the probe: {at_once}"
    )


# In-process classes of Windows; which of them a system has is in
# docs/TESTING.md, "Stock classes". Windows 95 retail has none.
STOCK_CLASSES = (
    "Scripting.Dictionary",
    "Scripting.FileSystemObject",
    "WScript.Shell",
    "Shell.Application",
)


@pytest.mark.parametrize("progid", STOCK_CLASSES)
def test_the_members_of_a_stock_class_are_those_that_invoke_takes(
    com: Link, progid: str
) -> None:
    """GetTypeInfo of WScript.Shell and of Shell.Application of Windows
    98 SE gives the description of the dual interface, in which every
    function returns an HRESULT and has its result as a parameter. The
    daemon lists the dispatch view of such a type.
    """
    answer = com.call(proto.COM_CREATE, create_request(progid), ANSWER_MS)
    if answer.status == proto.E_HRESULT:
        _, step = failure(answer)
        if step == proto.COM_STEP_CLASS:
            pytest.skip(f"{progid} is not registered")
    assert answer.status == proto.OK, answer.describe()
    (handle,) = U32.unpack(answer.payload)
    found = members(com, handle)
    seen_in_this_run(f"{found.type_name}: {len(found.members)} members")
    assert found.type_kind == TKIND_DISPATCH
    assert not found.truncated
    assert found.members
    for member in found.members:
        assert member.vt != VT_HRESULT, member
        assert member.names[0], member
        assert len(member.names) <= member.nparams + 1, member
        # The dispatch view of WScript.Shell of Windows 98 SE has the
        # functions of IUnknown and IDispatch without the restricted flag.
        assert member.id not in BASE_IDS, member
    released(com, handle)


@pytest.mark.parametrize("progid", STOCK_CLASSES)
def test_addref_and_release_of_a_stock_class_are_not_called(
    com: Link, progid: str
) -> None:
    """Invoke of WScript.Shell of Windows 98 SE calls AddRef and Release
    of the object for these names (docs/TESTING.md, "COM_MEMBERS"). The
    daemon refuses the id that an object gives for such a name.
    """
    answer = com.call(proto.COM_CREATE, create_request(progid), ANSWER_MS)
    if answer.status == proto.E_HRESULT:
        _, step = failure(answer)
        if step == proto.COM_STEP_CLASS:
            pytest.skip(f"{progid} is not registered")
    assert answer.status == proto.OK, answer.describe()
    (handle,) = U32.unpack(answer.payload)
    # AddRef first: a daemon that called the members would fail here,
    # before the Release that takes the reference of the handle.
    for member in ("AddRef", "Release"):
        answer = invoke(com, handle, member)
        if answer.status == proto.E_HRESULT:
            # The object has no id for the name.
            hresult, step = failure(answer)
            assert step == proto.COM_STEP_NAME, answer.describe()
            seen_in_this_run(f"{member}: the object gave no id, 0x{hresult:08X}")
        else:
            assert answer.status == proto.E_BAD_ARGS, answer.describe()
            seen_in_this_run(f"{member}: the daemon refused the id with E_BAD_ARGS")
    for dispid in BASE_IDS:
        assert invoke(com, handle, dispid).status == proto.E_BAD_ARGS, hex(dispid)
    # The object is as before.
    assert members(com, handle).members
    released(com, handle)


# ---- COM_GET_ACTIVE -------------------------------------------------------


def test_get_active_without_an_active_object(com: Link) -> None:
    for name in (LOCAL, INPROC):
        answer = com.call(proto.COM_GET_ACTIVE, class_field(name), ANSWER_MS)
        hresult, step = failure(answer)
        assert step == proto.COM_STEP_CREATE
        assert hresult == MK_E_UNAVAILABLE
    answer = com.call(proto.COM_GET_ACTIVE, class_field("MCP9X.NoSuchClass"), ANSWER_MS)
    _, step = failure(answer)
    assert step == proto.COM_STEP_CLASS


@pytest.mark.parametrize(
    "payload",
    [b"", class_field(""), class_field(LOCAL) + b"\x00", create_request(LOCAL)],
    ids=["empty", "empty-class", "byte-after", "context-after"],
)
def test_get_active_requests_that_are_not_valid(com: Link, payload: bytes) -> None:
    answer = com.call(proto.COM_GET_ACTIVE, payload, ANSWER_MS)
    assert answer.status == proto.E_BAD_ARGS, answer.describe()


def test_get_active_attaches_to_a_running_server(
    com: Link, com_servers: ComServers
) -> None:
    # MODALSRV.EXE /active makes one object, registers it as the active
    # object of its class and runs until a client calls Quit. When the
    # test fails before that call, PROC_KILL ends the server. Under Wine
    # the class of a server that was ended that way could not be created
    # in the 12 s that a check tried (0x800706BA); on Windows 95 retail
    # and Windows 98 SE the next COM_CREATE made an object
    # (docs/TESTING.md, "The unload of in-process servers by the
    # worker"). This is the last test of the file, so that no test of
    # the file creates the local server after it. The tests of
    # test_com_tools.py and test_scenarios.py do: under Wine they fail
    # after a failure of this test.
    payload = procmsg.pack_proc_exec(
        0,
        0,
        0,
        f"{com_servers.path('MODALSRV.EXE')} /active",
        com_servers.directory,
        com_servers.codec,
    )
    started = com.call(proto.PROC_EXEC, payload, ANSWER_MS)
    assert started.status == proto.OK, started.describe()
    pid = int(str(procmsg.parse_proc_exec(started.payload)["pid"]))
    try:
        deadline = time.monotonic() + 20.0
        while True:
            answer = com.call(proto.COM_GET_ACTIVE, class_field(LOCAL), ANSWER_MS)
            if answer.status == proto.OK:
                break
            hresult, step = failure(answer)
            assert (hresult, step) == (MK_E_UNAVAILABLE, proto.COM_STEP_CREATE)
            assert time.monotonic() < deadline, "no active object after 20 s"
            time.sleep(0.25)
        (handle,) = U32.unpack(answer.payload)
        assert handle != 0
        answer = com.call(proto.COM_GET_ACTIVE, class_field(LOCAL), ANSWER_MS)
        assert answer.status == proto.OK, answer.describe()
        (again,) = U32.unpack(answer.payload)
        assert again not in (0, handle)
        # Both handles are the one object of the server, in its process.
        assert call(com, handle, "Counter") == commsg.i4(1)
        assert call(com, again, "Counter") == commsg.i4(2)
        # A process id of Windows 9x has its highest bit set, and the
        # member returns it as a VT_I4.
        assert get(com, handle, "ProcessId") == commsg.i4(
            pid - 0x100000000 if pid & 0x80000000 else pid
        )
        released(com, handle)
        # The server holds its object itself and still runs.
        assert server_pids(com) == [pid]
        # After Quit the server ends with the last object of a client.
        assert call(com, again, "Quit") == commsg.empty()
        assert server_pids(com) == [pid]
        released(com, again)
        assert wait_for_no_server(com), "MODALSRV.EXE /active still runs after Quit"
    finally:
        # This ends only a server that still runs after a failure:
        # Windows can have given the id of an ended process to another
        # process.
        if pid in server_pids(com):
            com.call(proto.PROC_KILL, procmsg.pack_proc_kill(pid, 99), ANSWER_MS)
            wait_for_no_server(com)
