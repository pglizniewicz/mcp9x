"""The tools and the arguments that need the driver of the Full profile,
through an MCP client in process and the fake daemon.

The bridge has no command for them yet (tools_drv.py), so the tests cover
the refusal on a guest without the driver, the order of the checks and
the checks of the arguments.
"""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any, cast

import pytest
from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp9x_bridge import proto, tools_drv
from mcp9x_bridge.audit import AuditLog
from mcp9x_bridge.runtime import FULL_PROFILE_CAPS, NO_COMMAND_YET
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


async def test_with_the_driver_every_call_fails_for_lack_of_a_command(
    guest: FakeGuest, tmp_path: Path
) -> None:
    log = tmp_path / "audit.jsonl"
    guest.caps |= DRIVER
    guest.write_classes = ALL
    async with tools_for(guest, audit=AuditLog(log), write_classes=ALL) as tools:
        for tool, arguments, _cap, _key in CALLS:
            assert await error_of(tools, tool, arguments) == NO_COMMAND_YET, tool
    assert tool_commands(guest) == []
    assert guest.resets == []
    (summary,) = audit_summaries(log)
    assert summary["by_status"] == {"failed": len(CALLS)}
    assert summary["profile"] == {}


async def test_with_the_driver_the_write_class_is_checked(guest: FakeGuest) -> None:
    guest.caps |= DRIVER
    guest.write_classes = ALL
    # The classes are off in the configuration of the bridge.
    async with tools_for(guest, write_classes=0) as tools:
        for tool, arguments, _cap, key in CALLS:
            text = await error_of(tools, tool, arguments)
            if key:
                assert "is off in the configuration of the bridge" in text, tool
                assert f"(key {key} of the table [write])" in text, tool
            else:
                assert text == NO_COMMAND_YET, tool
    # The classes are on in the bridge and off on the daemon.
    guest.write_classes = 0
    async with tools_for(guest, write_classes=ALL) as tools:
        for tool, arguments, _cap, key in CALLS:
            text = await error_of(tools, tool, arguments)
            if key:
                assert "is off on the daemon" in text, tool
            else:
                assert text == NO_COMMAND_YET, tool
    assert tool_commands(guest) == []


async def test_io_seq_needs_the_class_port_for_a_list_with_an_out_step(
    guest: FakeGuest, tmp_path: Path
) -> None:
    log = tmp_path / "audit.jsonl"
    guest.caps |= DRIVER
    reads = [{"op": "in", "port": 0x3DA}, {"op": "in", "port": "0x3C1", "width": 1}]
    async with tools_for(guest, audit=AuditLog(log), write_classes=0) as tools:
        read = await error_of(tools, "hw_io_seq", {"steps": reads})
        write = await error_of(tools, "hw_io_seq", {"steps": CMOS_STEPS})
    assert read == NO_COMMAND_YET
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
    ("hw_disk_lock", {"disk": 128}, "disk must be from 0 to 127; it is 128"),
    ("hw_disk_unlock", {"disk": 128}, "disk must be from 0 to 127; it is 128"),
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


async def test_arguments_are_checked_before_the_missing_command_is_named(
    guest: FakeGuest,
) -> None:
    guest.caps |= DRIVER
    guest.write_classes = ALL
    async with tools_for(guest, write_classes=ALL) as tools:
        for tool, arguments, expected in BAD_ARGUMENTS:
            text = await error_of(tools, tool, arguments)
            assert expected in text, (tool, arguments, text)
            assert text != NO_COMMAND_YET, (tool, arguments)
        # The last valid values of the ranges.
        ends: list[tuple[str, dict[str, Any]]] = [
            ("hw_physmem_read", {"address": "0xFFFF0000", "length": 65536}),
            ("hw_kernmem_read", {"address": 0xC0000000, "length": 1}),
            ("hw_io_seq", {"steps": [{"op": "in", "port": 0xFFFC, "width": 4}] * 64}),
            ("hw_disk_read", {"disk": 127, "lba": (1 << 28) - 2048, "count": 2048}),
            ("hw_disk_write", {"disk": 0, "lba": (1 << 28) - 1, "data": SECTOR_HEX}),
            ("hw_physmem_write", {"address": 0, "data": "QQ==", "encoding": "base64"}),
        ]
        for tool, arguments in ends:
            assert await error_of(tools, tool, arguments) == NO_COMMAND_YET, tool
    assert tool_commands(guest) == []
