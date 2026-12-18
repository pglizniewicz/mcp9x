"""Live tests of the COM commands (docs/PROTOCOL.md, COM) at the level of
the protocol: frames over a Link, no tools of the bridge.

They need the two test servers that the fixture `com_servers` registers:
MCP9X.ModalSrv (MODALSRV.EXE, a local server that ends with its last
object) and MCP9X.TestSrv (TESTSRV.DLL, an in-process server).

No test here lets a deadline pass or stalls the ui. The statuses of a COM
request at its deadline are tested with the late result.

The members of the test object are described at the top of
src/fixtures/testobj.c.
"""

from __future__ import annotations

import contextlib
import struct
import time
from typing import TYPE_CHECKING

import pytest
from conftest import LinkClosed
from mcp9x_bridge import commsg, fsmsg, procmsg, proto, regmsg, sysmsg
from mcp9x_bridge.text import codec_for_codepage

if TYPE_CHECKING:
    from collections.abc import Iterator

    from conftest import ComServers, Link, NextWorker, OpenLink
    from mcp9x_bridge.commsg import Value
    from mcp9x_bridge.frame import Frame

LOCAL = "MCP9X.ModalSrv"
INPROC = "MCP9X.TestSrv"
INPROC_CLSID = "{C62DC525-ECFC-4EBB-86B5-8D6F8E9D09FD}"

MK_E_UNAVAILABLE = 0x800401E3
E_INVALIDARG = 0x80070057
RPC_E_SERVERFAULT = 0x80010105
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
    assert not health_flags(com) & proto.HEALTH_COM_BUSY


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
    answer = com.call(
        proto.COM_CREATE, create_request("MCP9X.NoSuchClass"), ANSWER_MS
    )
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

    The com worker is occupied from the end of a session until it has
    released the objects of that session.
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
    for handle in (local, inproc):
        answer = not_busy(second, proto.COM_RELEASE, U32.pack(handle))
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
    answer = not_busy(second, proto.COM_CREATE, create_request(INPROC))
    assert answer.status == proto.OK, answer.describe()
    released(second, U32.unpack(answer.payload)[0])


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
                pytest.fail("the file of a loaded DLL was renamed: no test of the unload")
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
        payload = regmsg.pack_reg_set(root, INPROC_KEY, name, regmsg.REG_SZ, data, codec)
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


def file_size(link: Link, path: str) -> int:
    answer = link.call(proto.FS_STAT, fsmsg.pack_path(path, codec_of(link)))
    assert answer.status == proto.OK, answer.describe()
    return int(str(fsmsg.parse_fs_stat(answer.payload)["size"]))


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
    log = daemon_log(com)
    log_start = file_size(com, log)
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
        text = read_from(link, log, log_start).decode(codec_of(link), "replace")
        assert "worker: unhandled exception 0xC0000005" in text
        assert f"the module there is {dll}".upper() in text.upper()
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
    log = daemon_log(com)
    log_start = file_size(com, log)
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
        text = read_from(link, log, log_start).decode(codec_of(link), "replace")
        assert "worker: unhandled exception 0xC0000005" in text
        assert f"the module there is {dll}".upper() in text.upper()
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
            seen.append((spent, proto.STATUS_NAMES.get(answer.status, str(answer.status))))
            if answer.status == proto.OK:
                back = move(com, parked, dll)
                assert back.status == proto.OK, back.describe()
                break
            assert spent < UNLOAD_AGAIN_MS + 60000, f"the DLL is still loaded: {seen}"
            time.sleep(20.0)
    finally:
        set_inproc_value(com, "ThreadingModel", None)
    print(f"renames of TESTSRV.DLL (ms of the guest after the release, status): {seen}")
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
    link: Link, handle: int, member: str | int, *args: Value, flags: int = proto.COM_METHOD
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


SERVERS = pytest.mark.parametrize("server", [LOCAL, INPROC], ids=["local", "in-process"])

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


@SERVERS
def test_the_arguments_arrive_in_the_order_of_the_request(com: Link, server: str) -> None:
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
    failure = invoke_failure(invoke(com, handle, "Raise", commsg.i4(1), commsg.missing()))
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

    assert call(com, handle, "Value", commsg.i4(5), flags=proto.COM_PUT) == commsg.empty()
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
    assert call(com, handle, "Tag", commsg.bstr("t"), flags=proto.COM_PUT) == commsg.empty()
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
def test_an_exception_of_a_member_comes_with_its_excepinfo(com: Link, server: str) -> None:
    handle = create(com, server)
    wanted = commsg.ExcepInfo(0, 0x800A03EC, "MCP9X.TestObj", "what failed", "mcp9x.hlp", 42)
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
        assert (failure.hresult, failure.fault, failure.arg) == (DISP_E_EXCEPTION, 0, None)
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
    return {(0, 950): False, (10, 2222): True}.get(
        (link.hello.os_minor, link.hello.os_build)
    )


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
    if measured is not None:
        assert converted[0] == measured
    assert call(com, handle, "Counter") == commsg.i4(1)
    released(com, handle)


def test_values_that_cannot_be_sent(com: Link) -> None:
    # In-process only, as in MODALCLI: Exotic(8) is a VT_BYREF | VT_I4 that
    # points into the server, Exotic(9) has a type number that OLE does
    # not convert.
    handle = create(com, INPROC)
    assert call(com, handle, "Exotic", commsg.i4(8)) == commsg.unsupported(VT_BYREF_I4)
    assert call(com, handle, "Exotic", commsg.i4(9)) == commsg.unsupported(VT_USERDEFINED)
    # The daemon does not convert arrays.
    made = call(com, handle, "MakeArray", commsg.i4(2), commsg.i4(0))
    assert made == commsg.unsupported(VT_ARRAY_VARIANT)
    answer = invoke(com, handle, "Echo", commsg.array([commsg.i4(1)]))
    assert answer.status == proto.E_UNSUPPORTED, answer.describe()
    assert call(com, handle, "Counter") == commsg.i4(1)
    released(com, handle)


def name16(name: str) -> bytes:
    data = name.encode("utf-16-le")
    return struct.pack("<H", len(data)) + data


def raw_invoke(handle: int, flags: int, name: bytes, nargs: int, values: bytes) -> bytes:
    return struct.pack("<IHIi", handle, flags, 0, 0) + name + struct.pack("<H", nargs) + values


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


# ---- COM_GET_ACTIVE -------------------------------------------------------


def test_get_active_without_an_active_object(com: Link) -> None:
    for name in (LOCAL, INPROC):
        answer = com.call(proto.COM_GET_ACTIVE, class_field(name), ANSWER_MS)
        hresult, step = failure(answer)
        assert step == proto.COM_STEP_CREATE
        assert hresult == MK_E_UNAVAILABLE
    answer = com.call(
        proto.COM_GET_ACTIVE, class_field("MCP9X.NoSuchClass"), ANSWER_MS
    )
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
    # and Windows 98 SE the next COM_CREATE made an object. This is the
    # last test of the file, so that no test creates the local server
    # after it (docs/TESTING.md, "The unload of in-process servers by the
    # worker").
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
        com.call(proto.PROC_KILL, procmsg.pack_proc_kill(pid, 99), ANSWER_MS)
        wait_for_no_server(com)
