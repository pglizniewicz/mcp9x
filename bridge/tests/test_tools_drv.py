"""The tools and the arguments that need the driver of the Full profile,
through an MCP client in process and the fake daemon.

The tests cover the refusal on a guest without the driver, the order of
the checks, the checks of the arguments and the requests of each tool.
"""

from __future__ import annotations

import base64
import json
import re
from typing import TYPE_CHECKING, Any, cast

import fakehw
import pytest
from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp9x_bridge import proto, tools_drv
from mcp9x_bridge.audit import AuditLog
from mcp9x_bridge.errors import GuestError
from mcp9x_bridge.runtime import FULL_PROFILE_CAPS
from mcp9x_bridge.tools_sys import WAIT_HARD_S
from support import Tools, audit_lines, audit_summaries, tool_commands, tools_for

if TYPE_CHECKING:
    from pathlib import Path

    from fakeguest import FakeGuest
    from mcp9x_bridge.runtime import Bridge

DRIVER = (
    proto.CAP_VXD_DYNAMIC
    | proto.CAP_HW_PHYSMEM
    | proto.CAP_HW_DISK
    | proto.CAP_HW_IO_SEQ
    | proto.CAP_HARD_RESET
)
ALL = proto.W_GENERAL | proto.W_PORT | proto.W_PHYSMEM | proto.W_SECTOR
SECTOR_HEX = "00" * 512
CMOS_STEPS = [{"op": "out", "port": "0x70", "value": 0x0A}, {"op": "in", "port": 0x71}]

# One valid call of every tool and of every argument that needs the
# driver: the tool, its arguments, the capability, and the key of its
# write class in the configuration of the bridge ("" for a call that
# needs no class).
CALLS: list[tuple[str, dict[str, Any], str, str]] = [
    ("hw_physmem_read", {"address": "0xC0000", "length": 16}, "CAP_HW_PHYSMEM", ""),
    (
        "hw_physmem_write",
        {"address": 0xB8000, "data": "41 07"},
        "CAP_HW_PHYSMEM",
        "physmem",
    ),
    ("hw_kernmem_read", {"address": "0xC0001000"}, "CAP_HW_PHYSMEM", ""),
    ("hw_io_seq", {"steps": CMOS_STEPS}, "CAP_HW_IO_SEQ", "port"),
    ("hw_disk_info", {}, "CAP_HW_DISK", ""),
    ("hw_disk_read", {"disk": 0, "lba": 0}, "CAP_HW_DISK", ""),
    (
        "hw_disk_write",
        {"disk": 0, "lba": 1, "data": SECTOR_HEX},
        "CAP_HW_DISK",
        "sector",
    ),
    ("hw_disk_lock", {"disk": 0}, "CAP_HW_DISK", "sector"),
    ("hw_disk_unlock", {"disk": 0}, "CAP_HW_DISK", "sector"),
    ("hw_port_read", {"port": 0x21, "ring0": True}, "CAP_HW_IO_SEQ", ""),
    (
        "hw_port_write",
        {"port": 0x80, "value": 1, "ring0": True},
        "CAP_HW_IO_SEQ",
        "port",
    ),
    ("sys_reset", {"mode": "hard"}, "CAP_HARD_RESET", "general"),
]
TOOLS = [tool for tool, _arguments, _cap, _key in CALLS]


async def error_of(tools: Tools, tool: str, arguments: dict[str, Any]) -> str:
    """Calls a tool that must fail; returns the error without the SDK's prefix."""
    text = await tools.error(tool, **arguments)
    prefix = f"Error executing tool {tool}: "
    assert text.startswith(prefix), text
    return text[len(prefix) :]


async def tools_of_tools_drv() -> set[str]:
    """The names of the tools that tools_drv.py adds to a server: every
    call of them needs the driver."""
    bare = MCPServer("driver tools")
    tools_drv.register(bare, cast("Bridge", None))
    async with Client(bare) as mcp_client:
        return {tool.name for tool in (await mcp_client.list_tools()).tools}


async def test_the_description_of_a_driver_tool_names_no_tool_of_the_minimal_profile(
    guest: FakeGuest,
) -> None:
    """docs/AUDIT.md counts the calls that need the driver on a guest
    without it, so the description of such a tool names no tool of the
    Minimal profile, which an agent could call in place of the refused
    one. The descriptions of its arguments are part of the check."""
    driver_tools = await tools_of_tools_drv()
    assert "hw_disk_read" in driver_tools
    async with tools_for(guest) as tools:
        listed = (await tools.mcp_client.list_tools()).tools
    others = {tool.name for tool in listed} - driver_tools
    assert "hw_sector_read" in others
    found: dict[str, list[str]] = {}
    for tool in listed:
        if tool.name in driver_tools:
            text = f"{tool.description} {json.dumps(tool.input_schema)}"
            named = sorted(n for n in others if re.search(rf"\b{n}\b", text))
            if named:
                found[tool.name] = named
    assert found == {}


def test_the_calls_cover_every_capability_that_a_tool_needs() -> None:
    # The capabilities that a tool can need. The other bits of the Full
    # profile name how the driver was loaded and the serial transport.
    named = {cap for _tool, _arguments, cap, _key in CALLS}
    assert named == {
        "CAP_HW_PHYSMEM",
        "CAP_HW_DISK",
        "CAP_HW_IO_SEQ",
        "CAP_HARD_RESET",
    }
    for name in named:
        assert getattr(proto, name) & FULL_PROFILE_CAPS, name


@pytest.mark.parametrize("bridge_classes", [0, ALL], ids=["classes-off", "classes-on"])
async def test_without_the_driver_every_call_gets_the_status_profile(
    guest: FakeGuest, tmp_path: Path, bridge_classes: int
) -> None:
    """The hello of the fake daemon has the capabilities of the Minimal profile.

    The status is "profile" whatever the write classes are: the measure of
    docs/AUDIT.md counts the calls that need the driver, and a call that
    the bridge refused for its class first would not be counted.
    """
    log = tmp_path / "audit.jsonl"
    guest.write_classes = bridge_classes
    async with tools_for(
        guest, audit=AuditLog(log), write_classes=bridge_classes
    ) as tools:
        for tool, arguments, cap, _key in CALLS:
            text = await error_of(tools, tool, arguments)
            assert text == (
                "This guest cannot run the call: the call needs the Full "
                "profile (the driver MCP9X.VXD on the guest), and the hello of "
                f"the daemon lacks {cap}. Nothing was sent to the guest."
            ), tool
    assert tool_commands(guest) == []
    assert guest.resets == []
    assert [(line["tool"], line["status"]) for line in audit_lines(log)] == [
        (tool, "profile") for tool in TOOLS
    ]
    (summary,) = audit_summaries(log)
    assert summary["calls"] == len(CALLS)
    assert summary["by_status"] == {"profile": len(CALLS)}
    assert summary["profile"] == dict.fromkeys(TOOLS, 1)


async def test_the_argument_that_needs_the_driver_is_in_the_audit_line(
    guest: FakeGuest, tmp_path: Path
) -> None:
    # The counter of the status "profile" has the name of the tool only;
    # the line shows whether a call of hw_port_read had ring0.
    log = tmp_path / "audit.jsonl"
    async with tools_for(guest, audit=AuditLog(log)) as tools:
        served = await tools.call("hw_port_read", port=0x80)
        await tools.error("hw_port_read", port=0x80, ring0=True)
        await tools.error("sys_reset", mode="hard")
    assert served["value"] == 0xFF
    assert tool_commands(guest) == [proto.HW_PORT_READ]
    assert [(line["tool"], line["arguments"]) for line in audit_lines(log)] == [
        ("hw_port_read", {"port": 0x80, "width": 1, "ring0": True}),
        ("sys_reset", {"mode": "hard", "force": False, "wait_s": WAIT_HARD_S}),
    ]
    (summary,) = audit_summaries(log)
    assert summary["by_status"] == {"OK": 1, "profile": 2}
    assert summary["profile"] == {"hw_port_read": 1, "sys_reset": 1}


async def test_with_the_driver_the_write_class_is_checked(guest: FakeGuest) -> None:
    guest.caps |= DRIVER
    guest.write_classes = ALL
    # The classes are off in the configuration of the bridge.
    async with tools_for(guest, write_classes=0) as tools:
        for tool, arguments, _cap, key in CALLS:
            if not key:
                continue
            text = await error_of(tools, tool, arguments)
            assert "is off in the configuration of the bridge" in text, tool
            assert f"(key {key} of the table [write])" in text, tool
    # The classes are on in the bridge and off on the daemon.
    guest.write_classes = 0
    async with tools_for(guest, write_classes=ALL) as tools:
        for tool, arguments, _cap, key in CALLS:
            if not key:
                continue
            text = await error_of(tools, tool, arguments)
            assert "is off on the daemon" in text, tool
    assert tool_commands(guest) == []


async def test_io_seq_needs_the_class_port_for_a_list_with_an_out_step(
    guest: FakeGuest, tmp_path: Path
) -> None:
    log = tmp_path / "audit.jsonl"
    guest.caps |= DRIVER
    reads = [{"op": "in", "port": 0x3DA}, {"op": "in", "port": "0x3C1", "width": 1}]
    async with tools_for(guest, audit=AuditLog(log), write_classes=0) as tools:
        read = await tools.call("hw_io_seq", steps=reads)
        write = await error_of(tools, "hw_io_seq", {"steps": CMOS_STEPS})
    assert [step["hex"] for step in read["steps"]] == ["0xFF", "0xFF"]
    assert "The write class port is off in the configuration of the bridge" in write
    # A list without a write is no destructive call: it has no audit line.
    assert [(line["status"], line["destructive"]) for line in audit_lines(log)] == [
        ("refused", True)
    ]


BAD_ARGUMENTS: list[tuple[str, dict[str, Any], str]] = [
    ("hw_physmem_read", {"address": "x"}, "address is not a number: 'x'"),
    ("hw_physmem_read", {"address": -1}, "address must be from 0 to 4294967295"),
    ("hw_physmem_read", {"address": 0, "length": 0}, "length must be from 1 to 65536"),
    (
        "hw_physmem_read",
        {"address": 0, "length": 65537},
        "length must be from 1 to 65536",
    ),
    (
        "hw_physmem_read",
        {"address": "0xFFFFFFF0", "length": 17},
        "address and length reach past 0xFFFFFFFF: 0xFFFFFFF0 + 17.",
    ),
    (
        "hw_physmem_read",
        {"address": 0, "encoding": "raw"},
        "encoding must be 'hex' or 'base64'.",
    ),
    (
        "hw_physmem_write",
        {"address": 0, "data": "4"},
        "data is not valid hex text.",
    ),
    (
        "hw_physmem_write",
        {"address": 0, "data": "!", "encoding": "base64"},
        "data is not valid base64 text.",
    ),
    ("hw_physmem_write", {"address": 0, "data": ""}, "data is empty."),
    (
        "hw_physmem_write",
        {"address": 0, "data": "00" * 65537},
        "data has more than 65536 bytes.",
    ),
    (
        "hw_physmem_write",
        {"address": "0xFFFFFFFF", "data": "0000"},
        "address and length reach past 0xFFFFFFFF: 0xFFFFFFFF + 2.",
    ),
    (
        "hw_kernmem_read",
        {"address": "0xBFFFFFFF"},
        "address must be from 3221225472 to 4294967295; it is 3221225471",
    ),
    ("hw_io_seq", {"steps": []}, "steps must be a list of 1 to 64 steps."),
    (
        "hw_io_seq",
        {"steps": [{"op": "in", "port": 0x71}] * 65},
        "steps must be a list of 1 to 64 steps.",
    ),
    (
        "hw_io_seq",
        {"steps": [{"op": "in", "port": 0x71}, {"op": "read", "port": 0x71}]},
        "op of step 1 must be 'in' or 'out'.",
    ),
    ("hw_io_seq", {"steps": [{"op": "in"}]}, "step 0 has no port."),
    (
        "hw_io_seq",
        {"steps": [{"op": "in", "port": 0x71, "size": 1}]},
        "step 0 has the unknown key 'size'.",
    ),
    (
        "hw_io_seq",
        {"steps": [{"op": "in", "port": 0x71, "width": 3}]},
        "width must be 1, 2 or 4 (bytes)",
    ),
    (
        "hw_io_seq",
        {"steps": [{"op": "in", "port": 0x71, "width": "2"}]},
        "width of step 0 must be 1, 2 or 4 (bytes).",
    ),
    (
        "hw_io_seq",
        {"steps": [{"op": "in", "port": 65536}]},
        "port must be from 0 to 65535; it is 65536",
    ),
    (
        "hw_io_seq",
        {"steps": [{"op": "out", "port": 0x70}]},
        "step 0 is an 'out' and has no value.",
    ),
    (
        "hw_io_seq",
        {"steps": [{"op": "out", "port": 0x70, "value": 256}]},
        "value of step 0 must be from 0 to 255; it is 256",
    ),
    (
        "hw_io_seq",
        {"steps": [{"op": "in", "port": 0x71, "value": 0}]},
        "step 0 is an 'in' and has a value.",
    ),
    ("hw_disk_info", {"disk": 128}, "disk must be from 0 to 127; it is 128"),
    ("hw_disk_read", {"disk": -1, "lba": 0}, "disk must be from 0 to 127; it is -1"),
    (
        "hw_disk_read",
        {"disk": 0, "lba": 0, "count": 2049},
        "count must be from 1 to 2048; it is 2049",
    ),
    (
        "hw_disk_read",
        {"disk": 0, "lba": (1 << 28) - 1, "count": 2},
        "lba must be from 0 to 268435454; it is 268435455",
    ),
    (
        "hw_disk_read",
        {"disk": 0, "lba": 0, "encoding": "raw"},
        "encoding must be 'hex' or 'base64'.",
    ),
    (
        "hw_disk_write",
        {"disk": 0, "lba": 0, "data": "00" * 511},
        "512",
    ),
    (
        "hw_disk_write",
        {"disk": 0, "lba": 1 << 28, "data": SECTOR_HEX},
        "lba must be from 0 to 268435455; it is 268435456",
    ),
    (
        "hw_disk_write",
        {"disk": 8, "lba": 0, "data": SECTOR_HEX},
        "disk must be from 0 to 7; it is 8",
    ),
    ("hw_disk_lock", {"disk": 8}, "disk must be from 0 to 7; it is 8"),
    ("hw_disk_unlock", {"disk": -1}, "disk must be from 0 to 7; it is -1"),
    ("hw_port_read", {"port": 0x80, "width": 3, "ring0": True}, "width must be 1, 2"),
    (
        "hw_port_write",
        {"port": 0x80, "value": 256, "ring0": True},
        "value must be from 0 to 255; it is 256",
    ),
    (
        "sys_reset",
        {"mode": "cold"},
        "mode must be 'restart', 'shutdown', 'logoff' or 'hard'.",
    ),
    (
        "sys_reset",
        {"mode": "hard", "wait_s": -1},
        "wait_s must be from 0 to",
    ),
]


async def test_arguments_are_checked_before_a_request_is_sent(
    guest: FakeGuest,
) -> None:
    guest.caps |= DRIVER
    guest.write_classes = ALL
    async with tools_for(guest, write_classes=ALL) as tools:
        for tool, arguments, expected in BAD_ARGUMENTS:
            text = await error_of(tools, tool, arguments)
            assert expected in text, (tool, arguments, text)
        assert tool_commands(guest) == []
        steps = [{"op": "in", "port": 0xFFFC, "width": 4}] * 64
        longest = await tools.call("hw_io_seq", steps=steps)
        last = await tools.call(
            "hw_physmem_read", address="0xFFFF0000", length=65536, device=True
        )
        first = await tools.call("hw_kernmem_read", address=0xC0000000, length=1)
        text = await tools.call(
            "hw_physmem_write", address=0, data="QQ==", encoding="base64"
        )
    assert (last["bytes"], first["bytes"], text["bytes"]) == (65536, 1, 1)
    assert [step["value"] for step in longest["steps"]] == [0xFFFFFFFF] * 64


async def test_a_list_of_port_steps_is_one_request(guest: FakeGuest) -> None:
    guest.caps |= DRIVER
    guest.write_classes = ALL
    guest.hw.ports.update({0x71: 0x26, 0xCFC: 0x86, 0xCFD: 0x80, 0xCFE: 0x30})
    steps = [
        *CMOS_STEPS,
        {"op": "out", "port": "0xCF8", "width": 4, "value": "0x80000000"},
        {"op": "in", "port": 0xCFC, "width": 4},
        {"op": "in", "port": 0xCFD, "width": 2},
    ]
    async with tools_for(guest, write_classes=ALL) as tools:
        result = await tools.call("hw_io_seq", steps=steps)
    assert result == {
        "steps": [
            {"op": "out", "port": 0x70, "width": 1, "value": 10, "hex": "0x0A"},
            {"op": "in", "port": 0x71, "width": 1, "value": 0x26, "hex": "0x26"},
            {
                "op": "out",
                "port": 0xCF8,
                "width": 4,
                "value": 0x80000000,
                "hex": "0x80000000",
            },
            {
                "op": "in",
                "port": 0xCFC,
                "width": 4,
                "value": 0xFF308086,
                "hex": "0xFF308086",
            },
            {"op": "in", "port": 0xCFD, "width": 2, "value": 0x3080, "hex": "0x3080"},
        ]
    }
    assert tool_commands(guest) == [proto.HW_IO_SEQ]
    assert guest.hw.ports[0x70] == 0x0A


async def test_a_port_access_with_ring0_is_a_list_of_one_step(
    guest: FakeGuest,
) -> None:
    guest.caps |= DRIVER
    guest.write_classes = ALL
    guest.hw.ports[0x21] = 0xB8
    async with tools_for(guest, write_classes=ALL) as tools:
        read = await tools.call("hw_port_read", port=0x21, ring0=True)
        written = await tools.call(
            "hw_port_write", port=0x80, value=0x1234, width=2, ring0=True
        )
        ring3 = await tools.call("hw_port_read", port=0x21)
    assert read == {"port": 0x21, "width": 1, "value": 0xB8, "hex": "0xB8"}
    assert ring3 == read
    assert written == {"port": 0x80, "width": 2, "value": 0x1234, "ok": True}
    assert (guest.hw.ports[0x80], guest.hw.ports[0x81]) == (0x34, 0x12)
    assert guest.hw.seq_log == [("in", 0x21, 1), ("out", 0x80, 2)]
    assert guest.hw.port_log == [("in", 0x21, 1, 0xB8)]
    assert tool_commands(guest) == [
        proto.HW_IO_SEQ,
        proto.HW_IO_SEQ,
        proto.HW_PORT_READ,
    ]


async def test_physical_memory_is_read_and_written(guest: FakeGuest) -> None:
    guest.caps |= DRIVER
    guest.write_classes = ALL
    data = bytes(range(256)) * 200  # more than one HW_PHYS_WRITE holds
    async with tools_for(guest, write_classes=ALL) as tools:
        written = await tools.call(
            "hw_physmem_write", address="0x200FF0", data=data.hex()
        )
        read = await tools.call(
            "hw_physmem_read", address=0x200FF0, length=len(data), encoding="base64"
        )
        short = await tools.call("hw_physmem_read", address="0x200FF1", length=2)
    assert written == {"address": "0x00200FF0", "bytes": len(data), "ok": True}
    assert base64.b64decode(read.pop("base64")) == data
    assert read == {"address": "0x00200FF0", "bytes": len(data), "encoding": "base64"}
    assert short["hex"] == "0102"
    assert tool_commands(guest) == [
        proto.HW_PHYS_WRITE,
        proto.HW_PHYS_WRITE,
        proto.HW_PHYS_READ,
        proto.HW_PHYS_READ,
    ]
    assert guest.hw.memory[0x200FF0 : 0x200FF0 + len(data)] == data


async def test_a_write_fits_into_the_frames_of_the_session(guest: FakeGuest) -> None:
    """MaxPayload in MCP9X.INI can make the frames smaller than 32 KB."""
    guest.caps |= DRIVER
    guest.write_classes = ALL
    guest.max_payload = 8192
    data = bytes(range(256)) * 64
    async with tools_for(guest, write_classes=ALL) as tools:
        written = await tools.call(
            "hw_physmem_write", address=0x200000, data=data.hex()
        )
    assert written["bytes"] == len(data)
    assert tool_commands(guest) == [proto.HW_PHYS_WRITE] * 3
    assert guest.hw.memory[0x200000 : 0x200000 + len(data)] == data


async def test_device_memory_is_read_only_with_device(guest: FakeGuest) -> None:
    guest.caps |= DRIVER
    guest.hw.memory[0xB8000:0xB8002] = b"A\x07"
    async with tools_for(guest) as tools:
        # The range begins in RAM and ends in the video memory.
        refused = await tools.error("hw_physmem_read", address=0x9FFFF, length=2)
        read = await tools.call(
            "hw_physmem_read", address=0xB8000, length=2, device=True
        )
        # A ROM can be there, but also the memory of a card.
        card = await tools.error("hw_physmem_read", address=0xC0000, length=16)
        bios = await tools.call("hw_physmem_read", address=0xF0000, length=16)
    assert "E_VXD 487" in refused
    assert "only with `device` true" in refused
    assert read["hex"] == "4107"
    assert "E_VXD 487" in card
    assert bios["bytes"] == 16


async def test_kernel_memory_is_read_by_its_linear_address(guest: FakeGuest) -> None:
    guest.caps |= DRIVER
    guest.hw.memory[0x110FFE:0x111000] = b"\x12\x34"
    async with tools_for(guest) as tools:
        read = await tools.call("hw_kernmem_read", address=0xC0000FFE, length=2)
        no_memory = await tools.error("hw_kernmem_read", address=0xC0000FFF, length=2)
        device = await tools.error("hw_kernmem_read", address=0xC0002000, length=1)
    assert read == {
        "address": "0xC0000FFE",
        "bytes": 2,
        "encoding": "hex",
        "hex": "1234",
    }
    assert "E_VXD 998" in no_memory
    assert "has no memory" in no_memory
    assert "E_VXD 487" in device


async def test_the_hard_disks_are_listed(guest: FakeGuest) -> None:
    guest.caps |= DRIVER
    async with tools_for(guest) as tools:
        every = await tools.call("hw_disk_info")
        second = await tools.call("hw_disk_info", disk=1)
        missing = await tools.error("hw_disk_info", disk=2)
    assert every["hard_disks"] == 2
    assert [entry["disk"] for entry in every["disks"]] == [0, 1]
    assert every["disks"][0] == {
        "disk": 0,
        "sectors": 2096640,
        "bytes": 2096640 * 512,
        "lba": True,
        "geometry": {"cylinders": 1024, "heads": 16, "sectors_per_track": 63},
    }
    assert second["disks"] == every["disks"][1:]
    assert second["disks"][0]["lba"] is False
    assert "E_VXD 20" in missing
    assert "no hard disk with this number" in missing
    assert tool_commands(guest) == [proto.HW_DISK_INFO] * 4


def fail_disk_info(
    guest: FakeGuest,
    monkeypatch: pytest.MonkeyPatch,
    disks: set[int],
    code: int = 50,
) -> None:
    """HW_DISK_INFO gives E_VXD with this code for these disks."""
    answer = guest.hw.handle

    def handle(conn: int, cmd_id: int, payload: bytes) -> bytes | None:
        if cmd_id == proto.HW_DISK_INFO and payload[0] in disks:
            raise fakehw.HwRefused(proto.E_VXD, code.to_bytes(4, "little"))
        return answer(conn, cmd_id, payload)

    monkeypatch.setattr(guest.hw, "handle", handle)


@pytest.mark.parametrize("bad", [0, 1, 2])
async def test_a_disk_without_a_size_does_not_hide_the_others(
    guest: FakeGuest, monkeypatch: pytest.MonkeyPatch, bad: int
) -> None:
    guest.caps |= DRIVER
    guest.hw.disks.append((512, True))
    fail_disk_info(guest, monkeypatch, {bad})
    async with tools_for(guest) as tools:
        result = await tools.call("hw_disk_info")
    assert result["hard_disks"] == 3
    assert [entry["disk"] for entry in result["disks"]] == [0, 1, 2]
    for entry in result["disks"]:
        assert ("E_VXD 50" in entry.get("error", "")) == (entry["disk"] == bad)
        assert ("sectors" in entry) == (entry["disk"] != bad)


async def test_disks_without_a_size_are_an_error(
    guest: FakeGuest, monkeypatch: pytest.MonkeyPatch
) -> None:
    guest.caps |= DRIVER
    fail_disk_info(guest, monkeypatch, {0, 1})
    async with tools_for(guest) as tools:
        text = await tools.error("hw_disk_info")
    assert "E_VXD 50" in text


async def test_the_status_of_the_bios_is_named_for_the_size(
    guest: FakeGuest, monkeypatch: pytest.MonkeyPatch
) -> None:
    guest.caps |= DRIVER
    fail_disk_info(guest, monkeypatch, {1}, proto.DISK_BIOS_ERROR + 0x80)
    named = "the status 80h, which the BIOS interface (Int 13h) returned"
    async with tools_for(guest) as tools:
        result = await tools.call("hw_disk_info")
        text = await tools.error("hw_disk_info", disk=1)
    assert "sectors" in result["disks"][0]
    assert named in result["disks"][1]["error"]
    assert named in text


async def test_a_wrong_number_of_disks_ends_the_list(guest: FakeGuest) -> None:
    """The BIOS returns the number in 8 bits, and disks from 128 on have no
    number in Int 13h."""
    guest.caps |= DRIVER
    guest.hw.disks = [(512, True)] * 200
    async with tools_for(guest) as tools:
        result = await tools.call("hw_disk_info")
    assert result["hard_disks"] == 200
    assert len(result["disks"]) == 128


async def test_the_last_sector_that_the_driver_can_address(guest: FakeGuest) -> None:
    guest.caps |= DRIVER
    guest.hw.disks = [(1 << 28, True)]
    async with tools_for(guest) as tools:
        first = (1 << 28) - 2048
        result = await tools.call("hw_disk_read", disk=0, lba=first, count=2048)
    assert result["bytes"] == 2048 * 512
    assert guest.hw.disk_log[-1] == (0, (1 << 28) - 64, 64, 0)


async def test_sectors_of_a_hard_disk_are_read(guest: FakeGuest) -> None:
    guest.caps |= DRIVER
    async with tools_for(guest) as tools:
        one = await tools.call("hw_disk_read", disk=1, lba=63)
        many = await tools.call(
            "hw_disk_read", disk=0, lba=1000, count=130, encoding="base64", flush=True
        )
        last = await tools.call("hw_disk_read", disk=1, lba=96767)
        behind = await tools.error("hw_disk_read", disk=1, lba=96767, count=2)
    assert one == {
        "disk": 1,
        "lba": 63,
        "count": 1,
        "bytes": 512,
        "encoding": "hex",
        "hex": guest.hw.disk_sector(1, 63).hex(),
    }
    expected = b"".join(guest.hw.disk_sector(0, 1000 + i) for i in range(130))
    assert base64.b64decode(many["base64"]) == expected
    assert last["bytes"] == 512
    assert "E_VXD 27" in behind
    assert "past the end of the disk" in behind
    # The cached data is written once, before the first sectors are read.
    assert guest.hw.disk_log[1:4] == [
        (0, 1000, 64, proto.DISK_FLUSH),
        (0, 1064, 64, 0),
        (0, 1128, 2, 0),
    ]


async def test_the_status_of_the_bios_is_named(guest: FakeGuest) -> None:
    guest.caps |= DRIVER
    guest.hw.bad_sectors[0, 70] = 0x10
    async with tools_for(guest) as tools:
        text = await tools.error("hw_disk_read", disk=0, lba=64, count=8)
        good = await tools.call("hw_disk_read", disk=0, lba=64, count=6)
    assert "the status 10h, which the BIOS interface (Int 13h) returned" in text
    assert good["bytes"] == 6 * 512


def pattern(sectors: int, tag: int) -> bytes:
    return b"".join(bytes([tag, n & 0xFF]) * 256 for n in range(sectors))


async def test_a_disk_is_written_under_its_lock(guest: FakeGuest) -> None:
    guest.caps |= DRIVER
    guest.write_classes = ALL
    data = pattern(130, 0xA5)
    arguments = {"disk": 1, "lba": 100, "data": base64.b64encode(data).decode()}
    async with tools_for(guest, write_classes=ALL) as tools:
        unlocked = await tools.error("hw_disk_write", encoding="base64", **arguments)
        lock = await tools.call("hw_disk_lock", disk=1)
        twice = await tools.error("hw_disk_lock", disk=1)
        written = await tools.call("hw_disk_write", encoding="base64", **arguments)
        back = await tools.call(
            "hw_disk_read", disk=1, lba=99, count=132, encoding="base64"
        )
        last = await tools.call("hw_disk_write", disk=1, lba=96767, data=SECTOR_HEX)
        unlock = await tools.call("hw_disk_unlock", disk=1)
        again = await tools.error("hw_disk_unlock", disk=1)
        late = await tools.error("hw_disk_write", disk=1, lba=5, data=SECTOR_HEX)
    assert "E_DENIED" in unlocked
    assert "Call hw_disk_lock for the disk first" in unlocked
    assert lock == {"disk": 1, "locked": True}
    assert "E_BUSY" in twice
    assert written == {
        "disk": 1,
        "lba": 100,
        "sectors_written": 130,
        "bytes_written": 130 * 512,
        "ok": True,
    }
    assert base64.b64decode(back["base64"]) == (
        guest.hw.disk_sector(1, 99) + data + guest.hw.disk_sector(1, 230)
    )
    assert last["sectors_written"] == 1
    assert unlock == {"disk": 1, "locked": False}
    assert "E_BAD_ARGS" in again
    assert "The session holds no lock on this disk." in again
    assert "E_DENIED" in late
    # A request has at most 64 sectors. Nothing reached the disk without
    # the lock.
    assert guest.hw.disk_write_log == [
        (1, 100, 64),
        (1, 164, 64),
        (1, 228, 2),
        (1, 96767, 1),
    ]
    assert sorted(guest.hw.disk_written) == [(1, n) for n in (*range(100, 230), 96767)]
    assert guest.hw.disk_locks == {}


async def test_a_disk_that_the_guest_does_not_have_is_not_locked(
    guest: FakeGuest,
) -> None:
    guest.caps |= DRIVER
    guest.write_classes = ALL
    async with tools_for(guest, write_classes=ALL) as tools:
        text = await tools.error("hw_disk_lock", disk=2)
        # No record of a lock is left: the lock of a volume is possible.
        await tools.call("hw_volume_lock", drive="D")
    assert "E_VXD 20" in text
    assert "no hard disk with this number" in text
    assert guest.hw.disk_locks == {}


async def test_the_disk_that_windows_runs_from_is_not_locked(guest: FakeGuest) -> None:
    guest.caps |= DRIVER
    guest.write_classes = ALL
    async with tools_for(guest, write_classes=ALL) as tools:
        text = await tools.error("hw_disk_lock", disk=0)
        write = await tools.error("hw_disk_write", disk=0, lba=0, data=SECTOR_HEX)
    assert "E_WIN32 5" in text
    assert "the disk that Windows runs from" in text
    assert "E_DENIED" in write
    assert guest.hw.disk_written == {}


async def test_the_daemon_holds_locks_of_one_kind(guest: FakeGuest) -> None:
    guest.caps |= DRIVER
    guest.write_classes = ALL
    async with tools_for(guest, write_classes=ALL) as tools:
        await tools.call("hw_volume_lock", drive="D")
        disk = await tools.error("hw_disk_lock", disk=1)
        await tools.call("hw_volume_unlock", drive="D")
        await tools.call("hw_disk_lock", disk=1)
        volume = await tools.error("hw_volume_lock", drive="D")
        await tools.call("hw_disk_unlock", disk=1)
        await tools.call("hw_volume_lock", drive="D")
    assert "E_BUSY" in disk
    assert "a session holds the lock of a volume" in disk
    assert "E_BUSY" in volume


async def test_the_error_of_a_failed_part_states_what_was_written(
    guest: FakeGuest,
) -> None:
    guest.caps |= DRIVER
    guest.write_classes = ALL
    # The second request holds the sectors 164 to 227; the driver writes
    # them in parts of 7, and sector 174 is in the second part.
    guest.hw.bad_sectors[1, 174] = 0x04
    data = pattern(130, 0x5A)
    async with tools_for(guest, write_classes=ALL) as tools:
        await tools.call("hw_disk_lock", disk=1)
        text = await tools.error("hw_disk_write", disk=1, lba=100, data=data.hex())
        first = await tools.error("hw_disk_write", disk=1, lba=174, data=SECTOR_HEX)
        behind = await tools.error("hw_disk_write", disk=1, lba=96767, data="00" * 1024)
    assert "the status 04h, which the BIOS interface (Int 13h) returned" in text
    assert (
        "64 sectors from sector 100 on were written (sectors 100 to 163) before "
        "the request that failed, which held the 64 sectors from sector 164 on."
    ) in text
    assert (
        "of this request the first 7 sectors were written, the call for the "
        "sectors from 171 on failed"
    ) in text
    assert sorted(guest.hw.disk_written) == [(1, n) for n in range(100, 171)]
    assert "No sector was written before the request that failed" in first
    assert "The daemon counts none of them as written." in first
    assert "the first write call, for the sector 174." in first
    assert "the BIOS may have written that sector." in first
    # The bridge compares the whole call with the size of the disk.
    assert "the 2 sectors from sector 96767 on go past the end of disk 1" in behind
    assert "which has 96768 sectors (0 to 96767); no sector was written" in behind
    assert sorted(guest.hw.disk_written) == [(1, n) for n in range(100, 171)]


async def test_a_disk_write_past_the_end_sends_no_write_request(
    guest: FakeGuest,
) -> None:
    """The sectors of the first two of the three requests of this call are
    on the disk, and the third request goes past its end. The bridge sends
    none of them."""
    guest.caps |= DRIVER
    guest.write_classes = ALL
    data = pattern(130, 0x5A)
    async with tools_for(guest, write_classes=ALL) as tools:
        await tools.call("hw_disk_lock", disk=1)
        text = await tools.error("hw_disk_write", disk=1, lba=96639, data=data.hex())
        after_refusal = sorted(guest.hw.disk_written)
        whole = await tools.call("hw_disk_write", disk=1, lba=96638, data=data.hex())
    assert "the 130 sectors from sector 96639 on go past the end of disk 1" in text
    assert after_refusal == []
    assert whole["sectors_written"] == 130
    assert sorted(guest.hw.disk_written) == [(1, n) for n in range(96638, 96768)]


def test_only_a_refusal_before_the_first_part_means_that_nothing_was_written() -> None:
    """A request that the daemon answers with E_TIMEOUT may have written
    parts: the note must not say that none of its sectors was written."""
    for status in (proto.E_BAD_ARGS, proto.E_DENIED, proto.E_UNSUPPORTED, proto.E_BUSY):
        note = tools_drv.disk_written_note(100, 64, 64, GuestError(status))
        assert "The daemon refused it, and it wrote none of them." in note
    for status in (proto.E_TIMEOUT, proto.E_CANCELLED, proto.E_WIN32):
        note = tools_drv.disk_written_note(100, 64, 64, GuestError(status))
        assert "wrote none" not in note
        assert "does not report how many of them were written" in note
        assert (
            "the request that failed, which held the 64 sectors from sector 164 on"
            in note
        )
        assert "No sector behind those was written." in note
    # E_VXD without the count of the written sectors is not a refusal either.
    short = tools_drv.disk_written_note(
        100, 0, 64, GuestError(proto.E_VXD, b"\x1d\0\0\0")
    )
    assert "wrote none" not in short
    assert "does not report how many of them were written" in short


def test_a_request_past_the_end_of_the_disk_wrote_nothing() -> None:
    """The daemon compares the whole request with the size of the disk
    before its first part and answers E_VXD 27 with 0 sectors written."""
    past = tools_drv.disk_written_note(
        100, 64, 9, GuestError(proto.E_VXD, b"\x1b\0\0\0" + bytes(4))
    )
    assert "64 sectors from sector 100 on were written" in past
    assert "it wrote none of these sectors" in past
    assert "the BIOS may have written" not in past
    # With a daemon that does not compare the whole request, only the
    # driver checks, part by part, and the answer has the number of sectors
    # in the parts before the failed one.
    parts = tools_drv.disk_written_note(
        100, 0, 9, GuestError(proto.E_VXD, b"\x1b\0\0\0\x07\0\0\0")
    )
    assert "the first 7 sectors were written" in parts
    # For another error of the driver with 0 sectors written, the note
    # does not say that the daemon wrote none of the sectors.
    other = tools_drv.disk_written_note(
        100, 0, 9, GuestError(proto.E_VXD, b"\x1d\0\0\0" + bytes(4))
    )
    assert "it wrote none of these sectors" not in other
    assert "the one that asks for the size of the disk" in other
    assert "the first write call, for the first 7 sectors from 100 on." in other
    assert "the BIOS may have written some of those sectors." in other


async def test_the_lock_of_a_disk_ends_with_the_session(guest: FakeGuest) -> None:
    guest.caps |= DRIVER
    guest.write_classes = ALL
    async with tools_for(guest, write_classes=ALL) as tools:
        await tools.call("hw_disk_lock", disk=1)
        assert list(guest.hw.disk_locks) == [1]
    async with tools_for(guest, write_classes=ALL) as tools:
        text = await tools.error("hw_disk_write", disk=1, lba=5, data=SECTOR_HEX)
        await tools.call("hw_disk_lock", disk=1)
    assert "E_DENIED" in text
