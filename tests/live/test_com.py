"""Live tests of the COM commands (docs/PROTOCOL.md, COM) at the level of
the protocol: frames over a Link, no tools of the bridge.

They need the two test servers that the fixture `com_servers` registers:
MCP9X.ModalSrv (MODALSRV.EXE, a local server that ends with its last
object) and MCP9X.TestSrv (TESTSRV.DLL, an in-process server).

No test here lets a deadline pass or stalls the ui. The statuses of a COM
request at its deadline are tested with the late result.
"""

from __future__ import annotations

import contextlib
import struct
import time
from typing import TYPE_CHECKING

import pytest
from conftest import LinkClosed
from mcp9x_bridge import fsmsg, procmsg, proto, regmsg, sysmsg
from mcp9x_bridge.text import codec_for_codepage

if TYPE_CHECKING:
    from collections.abc import Iterator

    from conftest import ComServers, Link, NextWorker, OpenLink
    from mcp9x_bridge.frame import Frame

LOCAL = "MCP9X.ModalSrv"
INPROC = "MCP9X.TestSrv"
INPROC_CLSID = "{C62DC525-ECFC-4EBB-86B5-8D6F8E9D09FD}"

MK_E_UNAVAILABLE = 0x800401E3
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
    # object of its class and runs until a client calls Quit. The daemon
    # has no command that calls a method, so PROC_KILL ends the server.
    # Under Wine the class of a server that was ended that way could not
    # be created in the 12 s that a check tried (0x800706BA); on Windows
    # 95 retail and Windows 98 SE the next COM_CREATE made an object. This
    # is the last test of the file, so that no test creates the local
    # server after it (docs/TESTING.md, "The unload of in-process servers
    # by the worker").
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
        released(com, handle)
        released(com, again)
        # The server holds its object itself: it runs on.
        assert server_pids(com) == [pid]
    finally:
        com.call(proto.PROC_KILL, procmsg.pack_proc_kill(pid, 99), ANSWER_MS)
        wait_for_no_server(com)
