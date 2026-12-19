#!/usr/bin/env python3
"""Runs the COM measurements of Phase 3 on a guest (docs/TESTING.md).

    uv run --project bridge python tools/comprobe_run.py \
        --guest 10.0.9.98 --label win98se setup modalcli m1 m3

The tool runs where the guest is reachable; for the test VMs that is
under `vmnet.sh exec` of 86box-vm-tools. It talks to the daemon of the
guest, starts the fixtures there (COMPROBE.EXE, MODALSRV.EXE,
MODALCLI.EXE, HANG16.EXE), and copies every file that a fixture wrote to
records/comprobe/<label>/ on the host, a directory that `make clean`
leaves alone. What it prints is the record of the run: the steps it
took, what it observed from outside (processes, windows, health of the
daemon) and the text of each file.

Steps, run in the order given:

    setup     copy the fixtures to the guest and register the servers
    modalcli  MODALCLI with the message box closed from here, then the
              /active run
    m1        COMPROBE basic, without and with an active object
    m2        COMPROBE basic from RunServices: restarts Windows
    m2fetch   the end of m2 alone (removes the RunServices value, reads the
              file), after a run of m2 that was interrupted
    m3        a blocked ShowModal under each answer of the message filter
    m4        a server that rejects calls
    m5        calls while HANG16 holds Win16Mutex
    m5b       HANG16 starts during a call, and before a call
    m6        the client process ends with an object held, and in a call
    m6long    as m6 with an object held; watches the server for 8 minutes
    m6watch   as m6long, for 30 minutes, with the tick count of the guest
    m7        Release and a call while the server is busy
    m8        Crash in the in-process server and in the local server
    m9        type information; which stock classes have a type library
    m9stock   the type information of the stock in-process classes that
              are registered, each read by a COMPROBE of its own, with
              the dispatch view where the class describes a dual
              interface. Copies COMPROBE.EXE first and needs no `setup`.
    m10       apichk for the OLE32 and OLEAUT32 functions of Phase 3
    m11       the server process is ended during a call
    m12       when OLE unloads the in-process server, for each
              ThreadingModel; up to 13 minutes of the guest for each
    m13       the in-process server raises an exception when OLE unloads
              it
    allowed   apichk for tools/allowed-imports.txt. The APICHK.OUT of a
              Windows 95 retail guest replaces tools/apichk-win95rtm.txt.
              Give the run a label of its own, because m10 writes a file
              of the same name.
    values    calls COM_INVOKE of the daemon (COMPROBE is not used) and
              prints the results, for the local and for the in-process
              server: the kinds of Exotic (8 and 9 in-process only),
              Raise with and without a deferred fill-in and with a
              wrong argument, Crash, and an object passed to the other
              server. Without CAP_WIN9X the deferred Raise and Crash
              are called in-process only. Needs a daemon with
              COM_INVOKE and the servers of `setup`.
    cleanup   unregister the servers

The measurement itself is in src/fixtures/comprobe.c. The daemon serves
one session: no bridge and no test run may use the guest meanwhile.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import struct
import sys
import time
from pathlib import Path

from deploy import read_file, write_file
from mcp9x_bridge import commsg, fsmsg, procmsg, proto, regmsg, uimsg
from mcp9x_bridge.client import GuestClient
from mcp9x_bridge.errors import BridgeError, GuestError

ROOT = Path(__file__).resolve().parent.parent
CODEC = "cp1252"
WM_COMMAND = 0x0111
# The InprocServer32 key of the class of TESTSRV.DLL, under HKEY_CLASSES_ROOT.
INPROC_KEY = "CLSID\\{C62DC525-ECFC-4EBB-86B5-8D6F8E9D09FD}\\InprocServer32"
RUNSERVICES = "Software\\Microsoft\\Windows\\CurrentVersion\\RunServices"

# Functions that the com thread of the daemon is planned to import, and
# after them those that only the fixtures use.
OLE_FUNCTIONS = """
ole32!CoInitialize
ole32!CoUninitialize
ole32!CoCreateInstance
ole32!CoGetClassObject
ole32!CoRegisterMessageFilter
ole32!CLSIDFromProgID
ole32!CLSIDFromString
ole32!StringFromGUID2
ole32!CoTaskMemFree
oleaut32!VariantInit
oleaut32!VariantClear
oleaut32!VariantCopy
oleaut32!VariantCopyInd
oleaut32!VariantChangeType
oleaut32!VariantChangeTypeEx
oleaut32!SysAllocString
oleaut32!SysAllocStringLen
oleaut32!SysAllocStringByteLen
oleaut32!SysFreeString
oleaut32!SysStringLen
oleaut32!SysStringByteLen
oleaut32!SafeArrayCreate
oleaut32!SafeArrayDestroy
oleaut32!SafeArrayGetDim
oleaut32!SafeArrayGetLBound
oleaut32!SafeArrayGetUBound
oleaut32!SafeArrayGetElement
oleaut32!SafeArrayPutElement
oleaut32!SafeArrayAccessData
oleaut32!SafeArrayUnaccessData
oleaut32!SafeArrayPtrOfIndex
oleaut32!SafeArrayLock
oleaut32!SafeArrayUnlock
oleaut32!SafeArrayGetElemsize
oleaut32!SafeArrayCopy
oleaut32!SafeArrayAllocDescriptor
oleaut32!SafeArrayAllocData
oleaut32!SafeArrayDestroyData
oleaut32!SafeArrayDestroyDescriptor
oleaut32!SafeArrayRedim
oleaut32!GetActiveObject
oleaut32!RegisterActiveObject
oleaut32!RevokeActiveObject
oleaut32!CreateTypeLib
oleaut32!LoadTypeLib
oleaut32!LoadRegTypeLib
oleaut32!RegisterTypeLib
oleaut32!CreateDispTypeInfo
ole32!CoRegisterClassObject
ole32!CoRevokeClassObject
ole32!CoInitializeEx
"""

# ProgIDs looked up in the registry by m9; none of them is created.
STOCK_PROGIDS = (
    "InternetExplorer.Application",
    "Shell.Application",
    "Scripting.FileSystemObject",
    "Scripting.Dictionary",
    "WScript.Shell",
    "htmlfile",
    "Word.Basic",
    "Word.Application",
    "Excel.Application",
    "Wordpad.Document.1",
    "Paint.Picture",
    "SoundRec",
    "MSGraph.Application",
)
# The stock classes that m9stock creates, in a COMPROBE and not in the
# daemon: each has an in-process server where it is registered.
STOCK_INPROC = (
    "Scripting.Dictionary",
    "Scripting.FileSystemObject",
    "WScript.Shell",
    "Shell.Application",
)


def say(text: str) -> None:
    print(text, flush=True)


class Run:
    def __init__(self, client: GuestClient, args: argparse.Namespace) -> None:
        self.client = client
        self.dir: str = args.dir
        self.out = ROOT / "records" / "comprobe" / args.label
        self.out.mkdir(parents=True, exist_ok=True)

    def path(self, name: str) -> str:
        return f"{self.dir}\\{name}"

    # -- commands of the daemon ---------------------------------------

    async def exec(self, command: str, wait_ms: int = 0) -> dict[str, object]:
        """Starts a program; with wait_ms waits for its exit code."""
        flags = proto.EXEC_WAIT if wait_ms else 0
        payload = procmsg.pack_proc_exec(flags, wait_ms, 0, command, self.dir, CODEC)
        answer = await self.client.request(
            proto.PROC_EXEC, payload, timeout_ms=wait_ms + 10000
        )
        result = procmsg.parse_proc_exec(answer)
        say(
            f"  exec {command!r}: pid {result['pid']}, exited {result['exited']}, "
            f"exit code {result['exit_code']}"
        )
        return result

    async def pids(self, exe: str) -> list[int]:
        answer = await self.client.request(proto.PROC_LIST)
        wanted = "\\" + exe.upper()
        return [
            int(str(p["pid"]))
            for p in procmsg.parse_proc_list(answer, CODEC)
            if ("\\" + str(p["exe"]).upper()).endswith(wanted)
        ]

    async def kill(self, exe: str) -> None:
        for pid in await self.pids(exe):
            try:
                await self.client.request(proto.PROC_KILL, procmsg.pack_proc_kill(pid, 99))
                say(f"  ended {exe} (pid {pid}) with PROC_KILL")
            except GuestError as exc:
                say(f"  PROC_KILL of {exe} (pid {pid}) failed: {exc}")

    async def wait_gone(self, exe: str, seconds: float) -> float | None:
        """Seconds until no process of the program is left, None when one stays."""
        started = time.monotonic()
        while True:
            try:
                if not await self.pids(exe):
                    return time.monotonic() - started
            except GuestError as exc:
                say(f"  PROC_LIST failed: {exc}")
            if time.monotonic() - started >= seconds:
                return None
            await asyncio.sleep(0.5)

    async def windows(self, class_filter: str = "", depth: int = 0) -> list[dict[str, object]]:
        payload = uimsg.pack_window_tree(
            0, depth, proto.UI_TREE_VISIBLE_ONLY, 500, 200, 300, class_filter, "", CODEC
        )
        answer = await self.client.request(proto.UI_WINDOW_TREE, payload)
        return uimsg.parse_window_tree(answer, CODEC)[0]

    async def children(self, hwnd: int) -> list[dict[str, object]]:
        payload = uimsg.pack_window_tree(hwnd, 2, 0, 100, 400, 300, "", "", CODEC)
        answer = await self.client.request(proto.UI_WINDOW_TREE, payload)
        return uimsg.parse_window_tree(answer, CODEC)[0]

    async def post(self, hwnd: int, msg: int, wparam: int, lparam: int = 0) -> None:
        payload = uimsg.pack_messages([uimsg.msg_post(hwnd, msg, wparam, lparam)], 1000)
        await self.client.request(proto.UI_MESSAGES, payload)

    async def box(self, seconds: float) -> dict[str, object] | None:
        """The message box of ShowModal, once it is in the window tree."""
        started = time.monotonic()
        while True:
            for node in await self.windows("#32770"):
                if node["text"] == "MODALSRV":
                    say(
                        f"  the message box {node['hwnd']:#x} (pid {node['pid']}) is "
                        f"there after {time.monotonic() - started:.1f} s"
                    )
                    return node
            if time.monotonic() - started >= seconds:
                say(f"  no message box after {seconds:g} s")
                return None
            await asyncio.sleep(0.5)

    async def click_ok(self, box: dict[str, object]) -> None:
        hwnd = int(str(box["hwnd"]))
        button = 0
        for node in await self.children(hwnd):
            if node["id"] == 1 and node["hwnd"] != hwnd:
                button = int(str(node["hwnd"]))
        say(f"  posting WM_COMMAND IDOK to the box (button {button:#x})")
        await self.post(hwnd, WM_COMMAND, 1, button)

    async def fetch(self, name: str) -> str:
        """Copies a file of the guest to the host and prints it."""
        try:
            data = await read_file(self.client, self.path(name))
        except GuestError as exc:
            say(f"  {name}: cannot read ({exc})")
            return ""
        (self.out / name).write_bytes(data)
        text = data.decode(CODEC, "replace")
        say(f"----- {name} ({len(data)} bytes)")
        say(text.rstrip("\r\n").replace("\r\n", "\n"))
        say("-----")
        return text

    async def delete(self, name: str) -> None:
        try:
            await self.client.request(proto.FS_DELETE, fsmsg.pack_path(self.path(name), CODEC))
        except GuestError:
            pass

    # -- the fixtures --------------------------------------------------

    async def no_server_left(self, note: str) -> None:
        """Each measurement starts without a MODALSRV process."""
        gone = await self.wait_gone("MODALSRV.EXE", 10)
        if gone is None:
            say(f"  MODALSRV.EXE still runs 10 s after {note}")
            await self.kill("MODALSRV.EXE")
            await self.wait_gone("MODALSRV.EXE", 10)

    async def probe_start(self, name: str, words: str) -> int:
        await self.delete(name)
        result = await self.exec(f"{self.path('COMPROBE.EXE')} {self.path(name)} {words}")
        return int(str(result["pid"]))

    async def probe_end(self, name: str, seconds: float) -> str:
        gone = await self.wait_gone("COMPROBE.EXE", seconds)
        if gone is None:
            say(f"  COMPROBE.EXE still runs after {seconds:g} s")
            await self.kill("COMPROBE.EXE")
        return await self.fetch(name)

    async def probe(self, name: str, words: str, seconds: float = 60) -> str:
        say(f"=== COMPROBE {words}")
        await self.probe_start(name, words)
        text = await self.probe_end(name, seconds)
        await self.no_server_left(f"COMPROBE {words}")
        return text


# -- steps ----------------------------------------------------------------


async def step_setup(run: Run) -> None:
    for exe in ("COMPROBE.EXE", "MODALCLI.EXE", "MODALSRV.EXE", "HANG16.EXE"):
        await run.kill(exe)
    for name in ("MODALSRV.EXE", "MODALCLI.EXE", "TESTSRV.DLL", "COMPROBE.EXE", "HANG16.EXE"):
        data = (ROOT / "build" / "fixtures" / name).read_bytes()
        await write_file(run.client, run.path(name), data)
        say(f"  {name}: {len(data)} bytes written")
    result = await run.exec(f"{run.path('MODALSRV.EXE')} /regserver", 30000)
    listing = fsmsg.parse_fs_list(
        await run.client.request(
            proto.FS_LIST, fsmsg.pack_fs_list(run.dir, "MODALSRV.*", 20, CODEC)
        ),
        CODEC,
    )
    say(f"  /regserver exit code {result['exit_code']}; files: {listing}")


async def step_cleanup(run: Run) -> None:
    for exe in ("COMPROBE.EXE", "MODALCLI.EXE", "MODALSRV.EXE", "HANG16.EXE"):
        await run.kill(exe)
    await run.exec(f"{run.path('MODALSRV.EXE')} /unregserver", 30000)


async def step_modalcli(run: Run) -> None:
    say("=== MODALCLI, the message box closed from the host")
    await run.delete("MODALCLI.TXT")
    await run.exec(f"{run.path('MODALCLI.EXE')} {run.path('MODALCLI.TXT')}")
    box = await run.box(60)
    if box:
        await asyncio.sleep(3)
        await run.click_ok(box)
    gone = await run.wait_gone("MODALCLI.EXE", 90)
    say(f"  MODALCLI.EXE ended after {gone} s")
    await run.fetch("MODALCLI.TXT")
    await run.no_server_left("MODALCLI")

    say("=== MODALSRV /active and MODALCLI /active")
    await run.exec(f"{run.path('MODALSRV.EXE')} /active")
    await asyncio.sleep(3)
    await run.delete("ACTIVE.TXT")
    await run.exec(f"{run.path('MODALCLI.EXE')} {run.path('ACTIVE.TXT')} /active", 60000)
    await run.fetch("ACTIVE.TXT")
    say(f"  MODALSRV.EXE gone after {await run.wait_gone('MODALSRV.EXE', 15)} s")
    await run.no_server_left("MODALCLI /active")


async def step_m1(run: Run) -> None:
    await run.probe("M1.TXT", "basic")
    say("=== COMPROBE basic with MODALSRV /active running")
    await run.exec(f"{run.path('MODALSRV.EXE')} /active")
    await asyncio.sleep(3)
    await run.probe_start("M1A.TXT", "basic")
    await run.probe_end("M1A.TXT", 60)
    await run.exec(f"{run.path('MODALCLI.EXE')} {run.path('M1Q.TXT')} /active", 60000)
    await run.no_server_left("the /active run")


async def step_m2(run: Run) -> None:
    say("=== COMPROBE basic from RunServices; Windows restarts")
    command = f"{run.path('COMPROBE.EXE')} {run.path('M2.TXT')} basic"
    await run.delete("M2.TXT")
    await run.client.request(
        proto.REG_SET,
        regmsg.pack_reg_set(
            regmsg.root_value("HKLM"), RUNSERVICES, "COMPROBE", regmsg.REG_SZ,
            command.encode(CODEC) + b"\0", CODEC,
        ),
    )
    before = await run.client.health()
    say(f"  health before: {before}")
    await run.client.request(proto.SYS_RESET, struct.pack("<IB", 0, 1))
    # Windows may take minutes to end the daemon. The new start shows as a
    # tick count below the one before; 60 s of it give COMPROBE its time.
    started = time.monotonic()
    while True:
        await asyncio.sleep(2)
        try:
            if not run.client.connected:
                await run.client.connect(force=True)
            health = await run.client.health()
        except BridgeError as exc:
            if time.monotonic() - started > 600:
                raise SystemExit(f"no new start 600 s after SYS_RESET: {exc}") from exc
            continue
        if 60000 <= int(str(health["tick"])) < int(str(before["tick"])):
            break
    say(f"  {time.monotonic() - started:.0f} s after SYS_RESET, health: {health}")
    await step_m2fetch(run)


async def step_m2fetch(run: Run) -> None:
    """The end of m2, also for a run of m2 that was interrupted."""
    await run.client.request(
        proto.REG_DELETE_VALUE,
        regmsg.pack_reg_value_ref(regmsg.root_value("HKLM"), RUNSERVICES, "COMPROBE", CODEC),
    )
    await run.probe_end("M2.TXT", 60)
    await run.no_server_left("the RunServices run")


async def step_m3(run: Run) -> None:
    for name, words, click_here in (
        ("M3A.TXT", "modal local click wait", False),
        ("M3B.TXT", "modal local click nowait", False),
        ("M3C.TXT", "modal local click wait 0 post", False),
        ("M3D.TXT", "modal local click wait 0 post drain", False),
        ("M3E.TXT", "modal local noclick cancel 4000 post", True),
        ("M3F.TXT", "modal local noclick cancel 4000", True),
        ("M3G.TXT", "modal inproc click wait", False),
        ("M3H.TXT", "modal inproc noclick wait", True),
    ):
        say(f"=== COMPROBE {words}")
        await run.probe_start(name, words)
        if click_here:
            box = await run.box(30)
            await asyncio.sleep(12)
            say(f"  COMPROBE processes 12 s later: {await run.pids('COMPROBE.EXE')}")
            if box:
                await run.click_ok(box)
        await run.probe_end(name, 90)
        box = await run.box(1)
        if box:
            say("  the message box is still there after the probe ended")
            await run.click_ok(box)
        await run.no_server_left(f"COMPROBE {words}")


async def step_m4(run: Run) -> None:
    for name, words in (
        ("M4A.TXT", "reject 3000 0 retry 1500"),
        ("M4B.TXT", "reject 3000 0 retry 8000"),
        ("M4C.TXT", "reject 3000 0 giveup"),
        ("M4D.TXT", "reject 3000 0 nofilter"),
        ("M4E.TXT", "reject 3000 1 retry 1500"),
        ("M4F.TXT", "reject 3000 1 nofilter"),
    ):
        say(f"=== COMPROBE {words}")
        await run.probe_start(name, words)
        await asyncio.sleep(6)
        for node in await run.windows():
            if node["class"] == "#32770":
                say(f"  dialog during the run: {node['hwnd']:#x} {node['text']!r}")
        await run.probe_end(name, 60)
        await run.no_server_left(f"COMPROBE {words}")


async def step_m5(run: Run) -> None:
    for name, where in (("M5L.TXT", "local"), ("M5I.TXT", "inproc")):
        say(f"=== COMPROBE stall {where} 30000 with HANG16 0 12")
        await run.probe_start(name, f"stall {where} 30000")
        await asyncio.sleep(5)
        await stall_watch(run, 22)
        await run.probe_end(name, 90)
        await run.no_server_left(f"stall {where}")
        await run.wait_gone("HANG16.EXE", 30)


async def stall_watch(run: Run, seconds: float) -> None:
    """Starts HANG16 0 12 and writes the health of the daemon meanwhile."""
    await run.exec(f"{run.path('HANG16.EXE')} 0 12")
    started = time.monotonic()
    while time.monotonic() - started < seconds:
        health = await run.client.health()
        say(
            f"  {time.monotonic() - started:5.1f} s: tick {health['tick']}, "
            f"ui_stall_ms {health['ui_stall_ms']}"
        )
        await asyncio.sleep(2)


async def step_m5b(run: Run) -> None:
    say("=== COMPROBE sleepcall 6000; HANG16 0 12 starts 2 s later, during the call")
    await run.probe_start("M5S.TXT", "sleepcall 6000")
    await asyncio.sleep(2)
    await stall_watch(run, 16)
    await run.probe_end("M5S.TXT", 60)
    await run.no_server_left("sleepcall with a stall")
    await run.wait_gone("HANG16.EXE", 30)

    say("=== COMPROBE busycall 6000; HANG16 0 12 starts 3 s later, before the call")
    await run.probe_start("M5C.TXT", "busycall 6000")
    await asyncio.sleep(3)
    await stall_watch(run, 16)
    await run.probe_end("M5C.TXT", 60)
    await run.no_server_left("busycall with a stall")
    await run.wait_gone("HANG16.EXE", 30)


async def step_m6(run: Run) -> None:
    for name, how, seconds in (("M6H.TXT", "held", 40), ("M6C.TXT", "incall", 60)):
        say(f"=== COMPROBE die {how}")
        await run.probe_start(name, f"die {how}")
        gone = await run.wait_gone("COMPROBE.EXE", 30)
        say(f"  COMPROBE.EXE ended after {gone} s; MODALSRV: {await run.pids('MODALSRV.EXE')}")
        gone = await run.wait_gone("MODALSRV.EXE", seconds)
        if gone is None:
            say(f"  MODALSRV.EXE still runs {seconds} s after its client ended")
        else:
            say(f"  MODALSRV.EXE ended {gone:.1f} s after its client")
        await run.fetch(name)
        cli = f"M6{how[0].upper()}CLI.TXT"
        await run.delete(cli)
        await run.exec(f"{run.path('MODALCLI.EXE')} {run.path(cli)} /nomodal", 90000)
        await run.fetch(cli)
        say(f"  MODALSRV after the next client: {await run.pids('MODALSRV.EXE')}")
        await run.no_server_left(f"die {how}")


async def step_m7(run: Run) -> None:
    for name, other, words in (
        ("M7R.TXT", "M7RS.TXT", "release 6000"),
        ("M7B.TXT", "M7BS.TXT", "busycall 6000"),
    ):
        say(f"=== COMPROBE {words}; 2 s later another COMPROBE runs sleepcall 15000")
        await run.delete(name)
        await run.exec(f"{run.path('COMPROBE.EXE')} {run.path(name)} {words}")
        await asyncio.sleep(2)
        await run.delete(other)
        await run.exec(f"{run.path('COMPROBE.EXE')} {run.path(other)} sleepcall 15000")
        gone = await run.wait_gone("COMPROBE.EXE", 90)
        say(f"  both COMPROBE processes ended after {gone} s")
        await run.fetch(name)
        await run.fetch(other)
        await run.no_server_left(words)


async def step_m6long(run: Run) -> None:
    say("=== COMPROBE die held; the server is watched for 8 minutes")
    await run.probe_start("M6L.TXT", "die held")
    gone = await run.wait_gone("COMPROBE.EXE", 30)
    say(f"  COMPROBE.EXE ended after {gone} s; MODALSRV: {await run.pids('MODALSRV.EXE')}")
    gone = await run.wait_gone("MODALSRV.EXE", 480)
    if gone is None:
        say("  MODALSRV.EXE still runs 480 s after its client ended")
    else:
        say(f"  MODALSRV.EXE ended {gone:.1f} s after its client")
    await run.no_server_left("die held")


async def step_m6watch(run: Run) -> None:
    """The time is that of the guest: its clock runs slower than the host's."""
    say("=== COMPROBE die held; the server is watched for 30 minutes")
    await run.probe_start("M6W.TXT", "die held")
    await run.wait_gone("COMPROBE.EXE", 30)
    first = int(str((await run.client.health())["tick"]))
    started = time.monotonic()
    say(f"  COMPROBE.EXE ended; tick {first}; MODALSRV: {await run.pids('MODALSRV.EXE')}")
    last = first
    report = 0.0
    while True:
        try:
            pids = await run.pids("MODALSRV.EXE")
            tick = int(str((await run.client.health())["tick"]))
        except GuestError as exc:
            say(f"  request failed: {exc}")
            pids, tick = [0], last
        host = time.monotonic() - started
        if not pids:
            say(
                f"  MODALSRV.EXE ended between {(last - first) / 1000:.1f} s and "
                f"{(tick - first) / 1000:.1f} s of the guest after its client "
                f"({host:.0f} s of the host)"
            )
            break
        last = tick
        if host >= report:
            say(f"  {host:6.0f} s of the host, {(tick - first) / 1000:7.1f} s of the guest: it runs")
            report += 60
        if host >= 1800:
            say(
                f"  MODALSRV.EXE still runs {(tick - first) / 1000:.1f} s of the guest "
                f"after its client ({host:.0f} s of the host)"
            )
            break
        await asyncio.sleep(2)
    await run.no_server_left("die held")


async def step_m8(run: Run) -> None:
    await run.probe("M8I.TXT", "crash inproc")
    say("=== COMPROBE crash local")
    before = {node["hwnd"] for node in await run.windows()}
    await run.probe_start("M8L.TXT", "crash local")
    started = time.monotonic()
    seen: set[object] = set()
    while time.monotonic() - started < 25:
        for node in await run.windows():
            if node["hwnd"] in before or node["hwnd"] in seen:
                continue
            seen.add(node["hwnd"])
            say(
                f"  {time.monotonic() - started:5.1f} s: new window {node['hwnd']:#x} "
                f"class {node['class']!r} text {node['text']!r} pid {node['pid']}"
            )
            if node["class"] != "#32770":
                continue
            button = None
            for child in await run.children(int(str(node["hwnd"]))):
                say(
                    f"      child id {child['id']} class {child['class']!r} "
                    f"text {child['text']!r}"
                )
                if child["class"] == "Button" and button is None:
                    button = child
            if button is not None:
                say(f"  posting WM_COMMAND {button['id']} to that dialog")
                await run.post(
                    int(str(node["hwnd"])), WM_COMMAND, int(str(button["id"])),
                    int(str(button["hwnd"])),
                )
        await asyncio.sleep(1)
    await run.probe_end("M8L.TXT", 60)
    await run.no_server_left("crash local")


async def reg_value(run: Run, path: str, name: str) -> str | None:
    try:
        answer = await run.client.request(
            proto.REG_GET,
            regmsg.pack_reg_value_ref(regmsg.root_value("HKCR"), path, name, CODEC),
        )
    except GuestError:
        return None
    return str(regmsg.decode_value(*regmsg.parse_reg_get(answer), CODEC))


async def reg_default(run: Run, path: str) -> str | None:
    return await reg_value(run, path, "")


async def step_m9(run: Run) -> None:
    await run.probe("M9L.TXT", "typeinfo MCP9X.ModalSrv local")
    await run.probe("M9I.TXT", "typeinfo MCP9X.TestSrv inproc")
    say("=== stock classes in the registry (none is created)")
    for progid in STOCK_PROGIDS:
        clsid = await reg_default(run, f"{progid}\\CLSID")
        if clsid is None:
            say(f"  {progid}: not registered")
            continue
        facts = []
        for sub in ("LocalServer32", "InprocServer32", "TypeLib"):
            value = await reg_default(run, f"CLSID\\{clsid}\\{sub}")
            if value is not None:
                facts.append(f"{sub} = {value!r}")
        say(f"  {progid}: {clsid} {'; '.join(facts)}")


async def step_m9stock(run: Run) -> None:
    # The step needs the probe alone and no registered test server.
    data = (ROOT / "build" / "fixtures" / "COMPROBE.EXE").read_bytes()
    await write_file(run.client, run.path("COMPROBE.EXE"), data)
    say(f"  COMPROBE.EXE: {len(data)} bytes written")
    for number, progid in enumerate(STOCK_INPROC):
        clsid = await reg_default(run, f"{progid}\\CLSID")
        if clsid is None:
            say(f"  {progid}: not registered")
            continue
        if await reg_default(run, f"CLSID\\{clsid}\\InprocServer32") is None:
            say(f"  {progid}: no in-process server")
            continue
        await run.probe(f"M9S{number}.TXT", f"typeinfo {progid} inproc")


async def step_m10(run: Run) -> None:
    say("=== apichk for the OLE32 and OLEAUT32 functions")
    data = (ROOT / "build" / "apichk.exe").read_bytes()
    await write_file(run.client, run.path("APICHK.EXE"), data)
    listing = OLE_FUNCTIONS.strip().replace("\n", "\r\n") + "\r\n"
    await write_file(run.client, run.path("ALLOWED.TXT"), listing.encode("ascii"))
    await run.delete("APICHK.OUT")
    await run.exec(run.path("APICHK.EXE"), 60000)
    await run.fetch("APICHK.OUT")
    # The kit's copy of the list comes back for a later APICHK.BAT run.
    allowed = (ROOT / "tools" / "allowed-imports.txt").read_bytes()
    await write_file(
        run.client, run.path("ALLOWED.TXT"),
        allowed.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"),
    )


async def step_m11(run: Run) -> None:
    await run.probe("M11S.TXT", "kill sleep", 90)
    await run.probe("M11S4.TXT", "kill sleep 4000", 90)
    await run.probe("M11M.TXT", "kill modal", 90)
    box = await run.box(1)
    if box:
        say("  the message box outlived its process list entry")
        await run.click_ok(box)


async def registration_again(run: Run) -> None:
    """Registers the servers again, without the values that COMPROBE wrote."""
    await run.kill("COMPROBE.EXE")
    for switch in ("/unregserver", "/regserver"):
        result = await run.exec(f"{run.path('MODALSRV.EXE')} {switch}", 30000)
        say(f"  MODALSRV.EXE {switch}: exit code {result['exit_code']}")
    for name in ("", "ThreadingModel", "UnloadFault"):
        value = await reg_value(run, INPROC_KEY, name)
        say(f"  InprocServer32, value {name or '(default)'!r}: {value!r}")


async def step_m12(run: Run) -> None:
    try:
        for model in ("none", "Apartment", "Both", "Free"):
            await run.probe(f"M12{model[0].upper()}.TXT", f"unload {model}", 1800)
    finally:
        await registration_again(run)


async def step_m13(run: Run) -> None:
    try:
        for kind in ("1", "2"):
            before = {node["hwnd"] for node in await run.windows()}
            await run.probe(f"M13K{kind}.TXT", f"unloadfault {kind}", 150)
            for node in await run.windows():
                if node["hwnd"] not in before:
                    say(
                        f"  window left after the run: {node['hwnd']:#x} class "
                        f"{node['class']!r} text {node['text']!r} pid {node['pid']}"
                    )
    finally:
        await registration_again(run)


async def step_allowed(run: Run) -> None:
    say("=== apichk for the import allow-list of the daemon")
    data = (ROOT / "build" / "apichk.exe").read_bytes()
    await write_file(run.client, run.path("APICHK.EXE"), data)
    allowed = (ROOT / "tools" / "allowed-imports.txt").read_bytes()
    await write_file(
        run.client, run.path("ALLOWED.TXT"),
        allowed.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"),
    )
    await run.delete("APICHK.OUT")
    await run.exec(run.path("APICHK.EXE"), 60000)
    await run.fetch("APICHK.OUT")


LOCAL = "MCP9X.ModalSrv"
INPROC = "MCP9X.TestSrv"


def value_text(value: commsg.Value) -> str:
    name = commsg.TAG_NAMES[value.tag]
    if value.tag == proto.COM_V_COERCED:
        return f"{name} vt {value.vt} {value.value!r}"
    if value.tag == proto.COM_V_UNSUPPORTED:
        return f"{name} vt {value.vt}"
    if value.value is None:
        return name
    return f"{name} {value.value!r}"


async def invoke(
    run: Run, handle: int, member: str, *args: commsg.Value, flags: int = proto.COM_METHOD
) -> commsg.Value | None:
    """Calls a member through COM_INVOKE and writes a line with the
    outcome. Returns the result, or None when the call failed."""
    words = ", ".join(value_text(arg) for arg in args)
    try:
        answer = await run.client.request(
            proto.COM_INVOKE,
            commsg.pack_invoke(handle, flags, member, args),
            timeout_ms=20000,
        )
    except GuestError as exc:
        if exc.status == proto.E_HRESULT:
            failure = commsg.parse_failure(exc.payload)
            say(
                f"    {member}({words}): E_HRESULT 0x{failure.hresult:08X} step "
                f"{failure.step} fault 0x{failure.fault:08X} arg {failure.arg} "
                f"info {failure.info}"
            )
        else:
            say(f"    {member}({words}): {exc.status_name}")
        return None
    _dispid, value = commsg.parse_invoke(answer)
    say(f"    {member}({words}): {value_text(value)}")
    return value


async def step_values(run: Run) -> None:
    session = await run.client.connect()
    win9x = bool(session.caps & proto.CAP_WIN9X)
    handles = {}
    for where, name in (("local", LOCAL), ("in-process", INPROC)):
        say(f"=== COM_INVOKE, the {where} server")
        handle = commsg.parse_handle(
            await run.client.request(
                proto.COM_CREATE, commsg.pack_create(name), timeout_ms=20000
            )
        )
        handles[where] = handle
        for kind in range(1, 11):
            if where == "local" and kind in (8, 9):
                # A result that points into the server, and one of a type
                # that OLE cannot send. MODALCLI calls both in-process
                # only too.
                continue
            value = await invoke(run, handle, "Exotic", commsg.i4(kind))
            if value is not None and value.tag == proto.COM_V_DISPATCH and value.value:
                await invoke(run, int(str(value.value)), "Counter")
                await run.client.request(
                    proto.COM_RELEASE, commsg.pack_handle(int(str(value.value)))
                )
        await invoke(run, handle, "Raise", commsg.i4(-2146827284), commsg.bstr("text"))
        if win9x or where == "in-process":
            await invoke(
                run, handle, "Raise", commsg.i4(5), commsg.bstr("later"), commsg.boolean(True)
            )
        else:
            # Wine gives the client the address that the fill-in function
            # has in the server process (docs/TESTING.md); the daemon
            # would call that address in its own process.
            say("    the deferred Raise is not called: no Windows 9x")
        await invoke(run, handle, "Raise", commsg.bstr("abc"), commsg.bstr("text"))
        await invoke(run, handle, "Raise", commsg.i4(1), commsg.missing())
        if win9x or where == "in-process":
            await invoke(run, handle, "Crash")
            await invoke(run, handle, "Counter")
        else:
            say("    Crash is not called: no Windows 9x")
    say("=== an object of one server as the argument of the other")
    for holder, guest_object in (("local", "in-process"), ("in-process", "local")):
        say(f"  the {holder} server gets the object of the {guest_object} server")
        value = await invoke(
            run, handles[holder], "Echo", commsg.dispatch(handles[guest_object])
        )
        if value is not None and value.tag == proto.COM_V_DISPATCH and value.value:
            await invoke(run, int(str(value.value)), "ProcessId", flags=proto.COM_GET)
            await run.client.request(
                proto.COM_RELEASE, commsg.pack_handle(int(str(value.value)))
            )
        await invoke(run, handles[guest_object], "ProcessId", flags=proto.COM_GET)
    for handle in handles.values():
        await run.client.request(proto.COM_RELEASE, commsg.pack_handle(handle))
    await run.no_server_left("after the releases")


STEPS = {
    "setup": step_setup,
    "modalcli": step_modalcli,
    "m1": step_m1,
    "m2": step_m2,
    "m2fetch": step_m2fetch,
    "m3": step_m3,
    "m4": step_m4,
    "m5": step_m5,
    "m5b": step_m5b,
    "m6": step_m6,
    "m6long": step_m6long,
    "m6watch": step_m6watch,
    "m7": step_m7,
    "m8": step_m8,
    "m9": step_m9,
    "m9stock": step_m9stock,
    "m10": step_m10,
    "allowed": step_allowed,
    "m11": step_m11,
    "m12": step_m12,
    "m13": step_m13,
    "values": step_values,
    "cleanup": step_cleanup,
}


async def press_keys(vm: str) -> None:
    """Windows 95 suspends after some minutes without a key press."""
    while True:
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-I", str(ROOT / "tools" / "vmctl.py"), vm, "keys", "shift",
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )
        await process.wait()
        await asyncio.sleep(150)


async def main_async(args: argparse.Namespace) -> None:
    keys = asyncio.create_task(press_keys(args.keys)) if args.keys else None
    client = GuestClient(
        args.guest,
        args.port,
        args.secret.encode(),
        connect_timeout=3.0,
        backoff_initial=0.3,
        backoff_max=1.0,
    )
    try:
        started = time.monotonic()
        while True:
            try:
                session = await client.connect(force=True)
                break
            except BridgeError as exc:
                if time.monotonic() - started >= args.wait:
                    raise SystemExit(f"the daemon of {args.guest} does not answer: {exc}") from exc
                await asyncio.sleep(2)
        say(
            f"guest {args.guest} ({args.label}): Windows {session.os_major}."
            f"{session.os_minor} build {session.os_build}, ANSI code page {session.ansi_cp}"
        )
        run = Run(client, args)
        for name in args.steps:
            say(f"##### {name}")
            await STEPS[name](run)
    finally:
        if keys:
            keys.cancel()
        await client.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("steps", nargs="+", choices=sorted(STEPS), metavar="STEP")
    parser.add_argument("--guest", required=True, metavar="HOST", help="address of the daemon")
    parser.add_argument("--label", required=True, help="directory name under records/comprobe")
    parser.add_argument("--port", type=int, default=proto.TCP_PORT)
    parser.add_argument("--secret", default="test-secret", help="shared secret of the daemon")
    parser.add_argument("--dir", default="C:\\MCP9X", help="directory of the fixtures on the guest")
    parser.add_argument(
        "--wait", type=float, default=0, metavar="SECONDS",
        help="keep trying this long until the daemon answers (after a start of the guest)",
    )
    parser.add_argument(
        "--keys", metavar="VM",
        help="press Shift on this VM of start-auto.sh every 150 s (for Windows 95 guests)",
    )
    logging.getLogger("mcp9x_bridge").setLevel(logging.ERROR)
    asyncio.run(main_async(parser.parse_args()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
