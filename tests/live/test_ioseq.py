"""Live tests of the port access of the driver (hw_io_seq, and hw_port_read
and hw_port_write with ring0; docs/PROTOCOL.md, "HW (with the driver)").

They need a guest whose daemon has loaded MCP9X.VXD; without it the tests
are skipped. They select registers of the CMOS memory and of the PCI
configuration, read the mask of the interrupt controller, and write no
register that is selected through an index port.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

import pytest
from mcp9x_bridge import hwmsg, procmsg, proto

if TYPE_CHECKING:
    from conftest import ComServers, Guest, GuestRun, Link

# The longest time that the net thread may take to respond during a stall,
# in seconds.
STALL_ANSWER_S = 1.0
PCI_INDEX = 0xCF8
PCI_DATA = 0xCFC
# Bit 31 enables the access; bus 0, device 0, register 0 and register 8.
PCI_HOST = 0x80000000
PCI_HOST_CLASS = 0x80000008


def need(guest: Guest) -> None:
    if not guest.session.caps & proto.CAP_HW_IO_SEQ:
        pytest.skip("the daemon has no driver (no CAP_HW_IO_SEQ)")
    if not guest.session.write_classes & proto.W_PORT:
        pytest.skip("the daemon has the write class port off (MCP9X.INI)")


def select(port: int, value: int, data: int, width: int = 1) -> list[dict[str, Any]]:
    """The two steps that read one register selected through an index port."""
    return [
        {"op": "out", "port": port, "width": width, "value": value},
        {"op": "in", "port": data, "width": width},
    ]


def test_the_cmos_memory_is_read_in_one_list(guest_run: GuestRun) -> None:
    """The BIOS keeps in 2Eh and 2Fh the sum of the registers 10h to 2Dh. A
    value from a wrong register or port makes the sum wrong."""

    async def scenario(guest: Guest) -> None:
        need(guest)
        steps = [s for n in range(0x10, 0x30) for s in select(0x70, n, 0x71)]
        assert len(steps) == proto.IO_STEPS_MAX
        result = await guest.call("hw_io_seq", steps=steps)
        values = [step["value"] for step in result["steps"]]
        assert values[0::2] == list(range(0x10, 0x30))
        data = values[1::2]
        assert any(data[:-2])
        assert sum(data[:-2]) & 0xFFFF == data[-2] << 8 | data[-1]

    guest_run(scenario)


def test_the_index_port_of_a_pair_is_restored(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        need(guest)

        async def index() -> int:
            read = await guest.call("hw_port_read", port=PCI_INDEX, width=4, ring0=True)
            return int(read["value"])

        before = await index()

        async def put_back() -> None:
            await guest.mcp_client.call_tool(
                "hw_port_write",
                {"port": PCI_INDEX, "width": 4, "value": before, "ring0": True},
            )

        guest.later(put_back)
        # The value of a single write to the index port persists.
        await guest.call(
            "hw_port_write", port=PCI_INDEX, width=4, value=PCI_HOST_CLASS, ring0=True
        )
        assert await index() == PCI_HOST_CLASS
        listed = await guest.call(
            "hw_io_seq",
            steps=[
                *select(PCI_INDEX, PCI_HOST, PCI_DATA, 4),
                {"op": "in", "port": PCI_INDEX, "width": 4},
            ],
        )
        _, identity, during = (step["value"] for step in listed["steps"])
        # Every guest of the bench has a chipset of Intel.
        assert identity & 0xFFFF == 0x8086
        assert during == PCI_HOST
        assert await index() == PCI_HOST_CLASS
        # The data port then holds the class of a host bridge.
        data = await guest.call("hw_port_read", port=PCI_DATA, width=4, ring0=True)
        assert data["value"] >> 16 == 0x0600

    guest_run(scenario)


def test_the_interrupt_mask_is_the_one_of_the_controller(guest_run: GuestRun) -> None:
    """Windows needs the timer (bit 0) and the cascade of the second
    controller (bit 2), so the controller itself has them enabled."""

    async def scenario(guest: Guest) -> None:
        need(guest)
        mask = await guest.call("hw_port_read", port=0x21, ring0=True)
        assert mask["value"] & 0b101 == 0

    guest_run(scenario)


def test_a_list_is_run_during_a_stall(session: Link, com_servers: ComServers) -> None:
    """HANG16.EXE 1 5 waits 1 s and then holds Win16Mutex for 5 s. The net
    thread calls the driver, so the call must return during the hold."""
    link = session
    if not link.hello.caps & proto.CAP_HW_IO_SEQ:
        pytest.skip("the daemon has no driver (no CAP_HW_IO_SEQ)")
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
    began = time.monotonic()
    answer = link.call(proto.HW_IO_SEQ, hwmsg.pack_io_seq([("in", 0x21, 1, 0)] * 64))
    took = time.monotonic() - began
    assert answer.status == proto.OK, answer.describe()
    assert answer.ui_stalled, "the hold ended before the call"
    assert took < STALL_ANSWER_S
    assert len(hwmsg.parse_io_seq(answer.payload, 64)) == 64
    assert link.wait_until_idle(30.0), "the stall of HANG16.EXE did not end"
