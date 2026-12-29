"""Live tests of the memory commands of the driver (hw_physmem_*,
hw_kernmem_read; docs/PROTOCOL.md, "HW (with the driver)").

They need a guest whose daemon has loaded MCP9X.VXD; without it the tests
are skipped. The tests write 16 bytes at the physical address 4F0h, the
area that the BIOS reserves for programs, and put back what it held.
tools/physmem_run.py compares the commands with the memory of the emulator.
"""

from __future__ import annotations

import struct
import time
from typing import TYPE_CHECKING

import pytest
from mcp9x_bridge import hwmsg, procmsg, proto

if TYPE_CHECKING:
    from conftest import ComServers, Guest, GuestRun, Link

BIOS = 0xF0000
VIDEO = 0xA0000
CARDS = 0xC0000
# The intra-application communication area of the BIOS data area.
FREE_AREA = 0x4F0
# Longest answer of the net thread during a stall, in seconds.
STALL_ANSWER_S = 1.0


def need(caps: int) -> None:
    if not caps & proto.CAP_HW_PHYSMEM:
        pytest.skip("the daemon has no driver (no CAP_HW_PHYSMEM)")


def test_the_rom_of_the_bios_is_read(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        need(guest.session.caps)
        rom = await guest.call("hw_physmem_read", address=BIOS, length=65536)
        data = bytes.fromhex(rom["hex"])
        # The processor starts at FFFF0h, with a far jump.
        assert data[0xFFF0] == 0xEA
        # 65535 bytes from an odd address need four mappings of the window,
        # and the first part is one byte shorter than the window.
        odd = await guest.call("hw_physmem_read", address=BIOS + 1, length=65535)
        assert bytes.fromhex(odd["hex"]) == data[1:]
        for length in (1, 2, 3, 4, 7, 4097):
            part = await guest.call(
                "hw_physmem_read", address=BIOS + 0xEFF, length=length
            )
            assert bytes.fromhex(part["hex"]) == data[0xEFF : 0xEFF + length]

    guest_run(scenario)


def test_device_memory_is_read_only_with_device(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        need(guest.session.caps)
        for address, length in ((VIDEO, 1), (VIDEO - 1, 2), (0xFFFFFFFF, 1)):
            text = await guest.error("hw_physmem_read", address=address, length=length)
            assert "E_VXD 487" in text
        # C0000h to EFFFFh has the ROMs of cards and can have their registers.
        # A video BIOS begins at C0000h with 55h, AAh and its length in units
        # of 512 bytes. The length depends on the video BIOS. It is 40h on
        # every guest of the bench. The test reads 32 KB, the whole video
        # BIOS of such a guest.
        text = await guest.error("hw_physmem_read", address=CARDS, length=1)
        assert "E_VXD 487" in text
        rom = await guest.call(
            "hw_physmem_read", address=CARDS, length=0x8000, device=True
        )
        assert rom["hex"].startswith("55aa")
        assert int(rom["hex"][4:6], 16) != 0
        last = await guest.call("hw_physmem_read", address=VIDEO - 1, length=1)
        assert last["bytes"] == 1
        video = await guest.call(
            "hw_physmem_read", address=VIDEO, length=4096, device=True
        )
        assert video["bytes"] == 4096

    guest_run(scenario)


def test_physical_memory_is_written(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        need(guest.session.caps)
        if not guest.session.write_classes & proto.W_PHYSMEM:
            pytest.skip("the daemon has the write class physmem off (MCP9X.INI)")
        first = await guest.call("hw_physmem_read", address=FREE_AREA, length=16)

        async def put_back() -> None:
            await guest.mcp_client.call_tool(
                "hw_physmem_write", {"address": FREE_AREA, "data": first["hex"]}
            )

        guest.later(put_back)
        model = bytearray(bytes.fromhex(first["hex"]))
        for offset, length in ((0, 16), (1, 1), (3, 2), (5, 3), (8, 4)):
            data = bytes((0x5A + 16 * length + i) & 0xFF for i in range(length))
            done = await guest.call(
                "hw_physmem_write", address=FREE_AREA + offset, data=data.hex()
            )
            assert done["ok"] is True
            model[offset : offset + length] = data
            now = await guest.call("hw_physmem_read", address=FREE_AREA, length=16)
            assert bytes.fromhex(now["hex"]) == bytes(model)

    guest_run(scenario)


def test_the_memory_of_the_system_is_read(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        need(guest.session.caps)
        # The VMM has its code at the start of the arena of the system.
        page = await guest.call("hw_kernmem_read", address=0xC0001000, length=4096)
        data = bytes.fromhex(page["hex"])
        assert any(data)
        part = await guest.call("hw_kernmem_read", address=0xC0001FFF, length=1)
        assert bytes.fromhex(part["hex"]) == data[4095:]
        text = await guest.error("hw_kernmem_read", address=0xBFFFFFFF, length=1)
        assert "address must be from" in text

    guest_run(scenario)


def test_the_memory_commands_answer_during_a_stall(
    session: Link, com_servers: ComServers
) -> None:
    """HANG16.EXE 1 5 waits 1 s and then holds Win16Mutex for 5 s. The net
    thread calls the driver, so the call must return during the hold."""
    link = session
    need(link.hello.caps)
    payload = procmsg.pack_proc_exec(
        0,
        0,
        0,
        f"{com_servers.path('HANG16.EXE')} 1 5",
        com_servers.directory,
        com_servers.codec,
    )
    started = link.call(proto.PROC_EXEC, payload)
    assert started.status == proto.OK, started.describe()
    deadline = time.monotonic() + 15.0
    while not link.call(proto.SYS_PING).ui_stalled:
        assert time.monotonic() < deadline, "HANG16.EXE gave no stall"
        time.sleep(0.1)
    calls = (
        # A longer answer comes in several frames, and `link` reads one.
        (proto.HW_PHYS_READ, hwmsg.pack_phys_read(BIOS, 16384, False), proto.OK),
        (proto.HW_PHYS_READ, hwmsg.pack_phys_read(0x200000, 4096, False), proto.OK),
        (proto.HW_PHYS_READ, hwmsg.pack_phys_read(VIDEO, 1, False), proto.E_VXD),
        (proto.HW_KERN_READ, hwmsg.pack_kern_read(0xC0001000, 4096), proto.OK),
    )
    for cmd_id, payload, status in calls:
        began = time.monotonic()
        answer = link.call(cmd_id, payload)
        took = time.monotonic() - began
        assert answer.status == status, answer.describe()
        assert answer.ui_stalled, "the hold ended before the last call"
        assert took < STALL_ANSWER_S
        if status == proto.E_VXD:
            assert struct.unpack("<I", answer.payload) == (487,)
    assert link.wait_until_idle(30.0), "the stall of HANG16.EXE did not end"
