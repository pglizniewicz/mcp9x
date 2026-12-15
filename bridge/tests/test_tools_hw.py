"""The hardware tools, through an MCP client in process and the fake daemon."""

from __future__ import annotations

import base64
from typing import TYPE_CHECKING

from mcp9x_bridge import proto, tools_hw
from mcp9x_bridge.audit import AuditLog
from mcp9x_bridge.errors import GuestUnavailable
from support import audit_lines, sent, tool_commands, tools_for

if TYPE_CHECKING:
    from pathlib import Path

    from fakeguest import FakeGuest

ALL = proto.W_GENERAL | proto.W_PORT | proto.W_SECTOR
C_DRIVE = 2
D_DRIVE = 3


async def test_port_read_and_write(guest: FakeGuest) -> None:
    guest.write_classes = ALL
    async with tools_for(guest, write_classes=ALL) as tools:
        unset = await tools.call("hw_port_read", port="0x80")
        done = await tools.call("hw_port_write", port=0x80, value="0x5A")
        one = await tools.call("hw_port_read", port=128)
        await tools.call("hw_port_write", port="0x3F8", value=0x11223344, width=4)
        wide = await tools.call("hw_port_read", port=0x3F8, width=4)
        word = await tools.call("hw_port_read", port=0x3FA, width=2)
    assert unset == {"port": 0x80, "width": 1, "value": 0xFF, "hex": "0xFF"}
    assert done == {"port": 0x80, "width": 1, "value": 0x5A, "ok": True}
    assert one == {"port": 0x80, "width": 1, "value": 0x5A, "hex": "0x5A"}
    assert wide["hex"] == "0x11223344"
    assert word == {"port": 0x3FA, "width": 2, "value": 0x1122, "hex": "0x1122"}
    assert guest.hw.port_log == [
        ("in", 0x80, 1, 0xFF),
        ("out", 0x80, 1, 0x5A),
        ("in", 0x80, 1, 0x5A),
        ("out", 0x3F8, 4, 0x11223344),
        ("in", 0x3F8, 4, 0x11223344),
        ("in", 0x3FA, 2, 0x1122),
    ]


async def test_port_arguments_are_checked_before_sending(guest: FakeGuest) -> None:
    guest.write_classes = ALL
    async with tools_for(guest, write_classes=ALL) as tools:
        width = await tools.error("hw_port_read", port=0x80, width=3)
        high = await tools.error("hw_port_read", port=65536)
        text = await tools.error("hw_port_read", port="port")
        value = await tools.error("hw_port_write", port=0x80, value=256)
        fits = await tools.call("hw_port_write", port=0x80, value=256, width=2)
    assert "width must be 1, 2 or 4 (bytes)" in width
    assert "port must be from 0 to 65535; it is 65536" in high
    assert "port is not a number: 'port'" in text
    assert "value must be from 0 to 255; it is 256" in value
    assert fits["value"] == 256
    assert tool_commands(guest) == [proto.HW_PORT_WRITE]


async def test_port_write_needs_the_class_on_both_sides(
    guest: FakeGuest, tmp_path: Path
) -> None:
    log = tmp_path / "audit.jsonl"
    async with tools_for(guest) as tools:
        bridge_off = await tools.error("hw_port_write", port=0x80, value=1)
    assert "write class port is off in the configuration of the bridge" in bridge_off
    assert guest.connections == 0

    async with tools_for(guest, audit=AuditLog(log), write_classes=ALL) as tools:
        daemon_off = await tools.error("hw_port_write", port=0x80, value=1)
        # A read needs no write class.
        read = await tools.call("hw_port_read", port=0x80)
    assert "write class port is off on the daemon" in daemon_off
    assert "key Port" in daemon_off
    assert read["value"] == 0xFF
    assert tool_commands(guest) == [proto.HW_PORT_READ]
    assert guest.hw.ports == {}
    assert [(line["tool"], line["status"]) for line in audit_lines(log)] == [
        ("hw_port_write", "refused")
    ]


async def test_hardware_tools_need_windows_9x(guest: FakeGuest) -> None:
    guest.caps &= ~(proto.CAP_HW_PORT | proto.CAP_HW_VOLUME)
    guest.write_classes = ALL
    async with tools_for(guest, write_classes=ALL) as tools:
        port = await tools.error("hw_port_read", port=0x80)
        out = await tools.error("hw_port_write", port=0x80, value=1)
        read = await tools.error("hw_sector_read", drive="C", sector=0)
        write = await tools.error(
            "hw_sector_write", drive="D", sector=1, data="00" * 512
        )
        lock = await tools.error("hw_volume_lock", drive="D")
        unlock = await tools.error("hw_volume_unlock", drive="D")
    for text in (port, out):
        assert "CAP_HW_PORT" in text
        assert "Windows 9x only" in text
    for text in (read, write, lock, unlock):
        assert "CAP_HW_VOLUME" in text
        assert "Nothing was sent" in text
    assert tool_commands(guest) == []


def sector_pattern(sector: int) -> bytes:
    """Content of one sector that no other sector has."""
    return sector.to_bytes(4, "little") * 128


async def test_sector_read(guest: FakeGuest) -> None:
    # Every sector differs, so a request that reads another place shows.
    for index in range(10, 140):
        guest.hw.volumes[D_DRIVE].data[index] = sector_pattern(index)
    async with tools_for(guest) as tools:
        boot = await tools.call("hw_sector_read", drive="C", sector=0)
        many = await tools.call(
            "hw_sector_read", drive="d:", sector=10, count=130, encoding="base64"
        )
        beyond = await tools.error("hw_sector_read", drive="D", sector=65536)
        no_drive = await tools.error("hw_sector_read", drive="E", sector=0)
        letter = await tools.error("hw_sector_read", drive="CD", sector=0)
        count = await tools.error("hw_sector_read", drive="C", sector=0, count=0)
    assert (boot["drive"], boot["sector"], boot["count"], boot["bytes"]) == (
        "C",
        0,
        1,
        512,
    )
    assert boot["hex"].startswith("eb3c90")
    assert boot["hex"].endswith("55aa")
    data = base64.b64decode(many["base64"])
    assert (many["drive"], many["bytes"], len(data)) == ("D", 130 * 512, 130 * 512)
    assert data == b"".join(sector_pattern(index) for index in range(10, 140))
    # 1 sector, then 130 sectors in requests of at most 64, then two refusals.
    assert sent(guest, proto.HW_SECTOR_READ) == 1 + 3 + 2
    assert "E_WIN32 27" in beyond
    assert "E_WIN32 15" in no_drive
    assert "drive must be one letter" in letter
    assert "count must be from 1 to 2048; it is 0" in count


async def test_sector_write_needs_a_lock(guest: FakeGuest, tmp_path: Path) -> None:
    guest.write_classes = ALL
    log = tmp_path / "audit.jsonl"
    data = bytes(range(256)) * 2 + b"\x01" * 512
    arguments = {"drive": "D", "sector": 60000, "data": data.hex()}
    async with tools_for(guest, audit=AuditLog(log), write_classes=ALL) as tools:
        unlocked = await tools.error("hw_sector_write", **arguments)
        lock = await tools.call("hw_volume_lock", drive="D")
        twice = await tools.error("hw_volume_lock", drive="D")
        written = await tools.call("hw_sector_write", **arguments)
        back = await tools.call("hw_sector_read", drive="D", sector=60000, count=2)
        unlock = await tools.call("hw_volume_unlock", drive="D")
        again = await tools.error("hw_volume_unlock", drive="D")
        late = await tools.error("hw_sector_write", **arguments)
        windows = await tools.error("hw_volume_lock", drive="C")
    assert "E_DENIED" in unlocked
    assert "Call hw_volume_lock for the drive first" in unlocked
    assert lock == {"drive": "D", "level": 0, "locked": True}
    # The hint names the causes of E_BUSY; two of them are checked here.
    assert "E_BUSY" in twice
    assert "The session holds a lock on this drive already" in twice
    assert "is still in an earlier request" in twice
    assert written == {
        "drive": "D",
        "sector": 60000,
        "sectors_written": 2,
        "bytes_written": 1024,
        "ok": True,
    }
    assert back["hex"] == data.hex()
    assert unlock == {"drive": "D", "locked": False}
    assert "E_BAD_ARGS" in again
    assert "holds no lock" in again
    assert "E_DENIED" in late
    assert "E_WIN32 5" in windows
    assert "open file" in windows
    assert guest.hw.locks == {}
    assert guest.hw.volumes[D_DRIVE].data[60001] == b"\x01" * 512
    statuses = [(line["tool"], line["status"]) for line in audit_lines(log)]
    assert statuses == [
        ("hw_sector_write", "E_DENIED"),
        ("hw_volume_lock", "OK"),
        ("hw_volume_lock", "E_BUSY"),
        ("hw_sector_write", "OK"),
        ("hw_volume_unlock", "OK"),
        ("hw_volume_unlock", "E_BAD_ARGS"),
        ("hw_sector_write", "E_DENIED"),
        ("hw_volume_lock", "E_WIN32"),
    ]


async def test_sector_write_splits_data_into_requests(guest: FakeGuest) -> None:
    guest.write_classes = ALL
    data = bytes(index % 251 for index in range(150 * 512))
    async with tools_for(guest, write_classes=ALL) as tools:
        await tools.call("hw_volume_lock", drive="D")
        written = await tools.call(
            "hw_sector_write",
            drive="D",
            sector=100,
            data=base64.b64encode(data).decode("ascii"),
            encoding="base64",
        )
        await tools.call("hw_volume_unlock", drive="D")
    assert written["sectors_written"] == 150
    assert sent(guest, proto.HW_SECTOR_WRITE) == 3
    assert guest.hw.volumes[D_DRIVE].read(100, 150) == data


async def test_sector_write_takes_text_with_line_breaks(guest: FakeGuest) -> None:
    guest.write_classes = ALL
    data = bytes(index % 249 for index in range(2 * 512))
    # Lines of 76 characters, as base64 tools write them, and indented ones.
    wrapped = base64.encodebytes(data).decode("ascii")
    assert wrapped.count("\n") > 10
    spaced = "\r\n  ".join(data.hex()[at : at + 64] for at in range(0, 2048, 64))
    async with tools_for(guest, write_classes=ALL) as tools:
        await tools.call("hw_volume_lock", drive="D")
        first = await tools.call(
            "hw_sector_write", drive="D", sector=200, data=wrapped, encoding="base64"
        )
        second = await tools.call("hw_sector_write", drive="D", sector=300, data=spaced)
        broken = await tools.error(
            "hw_sector_write", drive="D", sector=400, data="AB\nC", encoding="base64"
        )
    assert (first["sectors_written"], second["sectors_written"]) == (2, 2)
    assert guest.hw.volumes[D_DRIVE].read(200, 2) == data
    assert guest.hw.volumes[D_DRIVE].read(300, 2) == data
    assert "data is not valid base64 text" in broken
    assert sent(guest, proto.HW_SECTOR_WRITE) == 2


async def test_sector_write_reports_what_was_written_before_a_refusal(
    guest: FakeGuest, tmp_path: Path
) -> None:
    guest.write_classes = ALL
    log = tmp_path / "audit.jsonl"
    volume = guest.hw.volumes[D_DRIVE]
    # 150 sectors that end 50 sectors behind the end of the volume: the
    # second request of 64 sectors crosses the end.
    start = volume.sectors - 100
    data = b"".join(sector_pattern(start + index) for index in range(150))
    async with tools_for(guest, audit=AuditLog(log), write_classes=ALL) as tools:
        await tools.call("hw_volume_lock", drive="D")
        failed = await tools.error(
            "hw_sector_write", drive="D", sector=start, data=data.hex()
        )
        # A failure of the first request has nothing to report.
        at_once = await tools.error(
            "hw_sector_write", drive="D", sector=volume.sectors, data=data.hex()
        )
    assert "E_WIN32 27" in failed
    assert (
        f"64 sectors from sector {start} on were written (sectors {start} to "
        f"{start + 63}) before the request that the daemon refused, which held "
        f"the 64 sectors from sector {start + 64} on. No sector behind those "
        "was written." in failed
    )
    assert volume.read(start, 64) == data[: 64 * 512]
    assert volume.read(start + 64, 36) == bytes(36 * 512)
    assert sent(guest, proto.HW_SECTOR_WRITE) == 2 + 1
    assert "E_WIN32 27" in at_once
    assert "were written" not in at_once
    lines = [line for line in audit_lines(log) if line["tool"] == "hw_sector_write"]
    assert [line["status"] for line in lines] == ["E_WIN32", "E_WIN32"]
    assert f"64 sectors from sector {start} on were written" in lines[0]["detail"]
    assert "detail" not in lines[1]


async def test_sector_write_reports_what_was_written_before_a_lost_connection(
    guest: FakeGuest,
) -> None:
    guest.write_classes = ALL
    data = b"".join(sector_pattern(1000 + index) for index in range(150))
    volume = guest.hw.volumes[D_DRIVE]
    async with tools_for(guest, write_classes=ALL) as tools:
        await tools.call("hw_volume_lock", drive="D")
        # The connection ends in place of the answer to the second request
        # of the write: one more frame is sent, the one after it is not.
        guest.drop_after_frames = len(guest.requests) + 1
        lost = await tools.error(
            "hw_sector_write", drive="D", sector=1000, data=data.hex()
        )
    assert "It is unknown whether the guest made the change" in lost
    assert (
        "64 sectors from sector 1000 on were written (sectors 1000 to 1063) "
        "before the request that got no answer, which held the 64 sectors from "
        "sector 1064 on: whether those were written is unknown. No sector "
        "behind those was written." in lost
    )
    assert "The lock on the volume ended with the session" in lost
    assert "hw_volume_lock" in lost
    # The model wrote the second part before the connection ended; the
    # third part was never sent.
    assert sent(guest, proto.HW_SECTOR_WRITE) == 2
    assert volume.read(1000, 128) == data[: 128 * 512]
    assert volume.read(1128, 22) == bytes(22 * 512)
    assert guest.hw.locks == {}


def test_note_of_a_sector_write_whose_next_request_was_not_sent() -> None:
    # No session could be opened for the request after the first 64 sectors.
    note = tools_hw.written_note(
        500, 64, 36, GuestUnavailable("unreachable", "connection refused")
    )
    assert (
        "64 sectors from sector 500 on were written (sectors 500 to 563) before "
        "this failure. The request for the 36 sectors from sector 564 on was "
        "not sent, and no sector behind those was written." in note
    )
    assert "hw_volume_lock" in note


async def test_sector_write_takes_whole_sectors_only(guest: FakeGuest) -> None:
    guest.write_classes = ALL
    async with tools_for(guest, write_classes=ALL) as tools:
        part = await tools.error(
            "hw_sector_write", drive="D", sector=1, data="00" * 100
        )
        empty = await tools.error("hw_sector_write", drive="D", sector=1, data="")
        text = await tools.error("hw_sector_write", drive="D", sector=1, data="xyz")
        coding = await tools.error(
            "hw_sector_write", drive="D", sector=1, data="00", encoding="text"
        )
    assert "whole sectors of 512 bytes; it has 100 bytes" in part
    assert "whole sectors of 512 bytes; it has 0 bytes" in empty
    assert "not valid hex text" in text
    assert "encoding must be 'hex' or 'base64'" in coding
    assert tool_commands(guest) == []


async def test_lock_levels(guest: FakeGuest) -> None:
    guest.write_classes = ALL
    data = b"\x5a" * 512
    async with tools_for(guest, write_classes=ALL) as tools:
        # Level 1 can be taken while files are open, and a sector write
        # succeeds under it.
        shared = await tools.call("hw_volume_lock", drive="C", level=1)
        written = await tools.call(
            "hw_sector_write", drive="C", sector=9, data=data.hex()
        )
        await tools.call("hw_volume_unlock", drive="C")
        await tools.call("hw_volume_lock", drive="C", level=1, permissions=2)
        await tools.call("hw_volume_unlock", drive="C")
        # The permissions apply to level 1 only: level 0 is sent with permissions 0.
        await tools.call("hw_volume_lock", drive="D", permissions=3)
        await tools.call("hw_volume_unlock", drive="D")
        guest.hw.no_lock_levels = True
        other_system = await tools.error("hw_volume_lock", drive="C", level=1)
        level = await tools.error("hw_volume_lock", drive="C", level=2)
        bits = await tools.error("hw_volume_lock", drive="C", level=1, permissions=4)
    assert shared == {"drive": "C", "level": 1, "locked": True}
    assert written["sectors_written"] == 1
    assert guest.hw.volumes[C_DRIVE].data[9] == data
    assert guest.hw.granted == [(C_DRIVE, 1, 1), (C_DRIVE, 1, 2), (D_DRIVE, 0, 0)]
    assert "E_UNSUPPORTED" in other_system
    assert "level 1 on Windows 98 SE only" in other_system
    assert "level must be from 0 to 1; it is 2" in level
    assert "permissions must be from 0 to 3; it is 4" in bits
    assert sent(guest, proto.HW_VOL_LOCK) == 4
    assert guest.hw.locks == {}


async def test_lock_ends_with_the_session(guest: FakeGuest) -> None:
    guest.write_classes = ALL
    async with tools_for(guest, write_classes=ALL) as tools:
        await tools.call("hw_volume_lock", drive="D")
        assert list(guest.hw.locks) == [D_DRIVE]
    async with tools_for(guest, write_classes=ALL) as tools:
        late = await tools.error(
            "hw_sector_write", drive="D", sector=1, data="00" * 512
        )
        gone = await tools.error("hw_volume_unlock", drive="D")
    assert "E_DENIED" in late
    assert "ended with that session" in late
    assert "E_BAD_ARGS" in gone
    assert guest.hw.locks == {}


async def test_sector_tools_need_the_class_on_both_sides(guest: FakeGuest) -> None:
    arguments = {"drive": "D", "sector": 1, "data": "00" * 512}
    async with tools_for(guest) as tools:
        lock_off = await tools.error("hw_volume_lock", drive="D")
        write_off = await tools.error("hw_sector_write", **arguments)
    assert "write class sector is off in the configuration of the bridge" in lock_off
    assert "write class sector is off in the configuration of the bridge" in write_off
    assert guest.connections == 0
    async with tools_for(guest, write_classes=ALL) as tools:
        lock_daemon = await tools.error("hw_volume_lock", drive="D")
        write_daemon = await tools.error("hw_sector_write", **arguments)
        read = await tools.call("hw_sector_read", drive="D", sector=1)
    assert "write class sector is off on the daemon" in lock_daemon
    assert "key Sector" in write_daemon
    assert read["hex"] == "00" * 512
    assert tool_commands(guest) == [proto.HW_SECTOR_READ]


async def test_hardware_commands_answer_during_a_ui_stall(guest: FakeGuest) -> None:
    guest.write_classes = ALL
    async with tools_for(guest, write_classes=ALL) as tools:
        guest.set_ui_stalled(True)
        port = await tools.call("hw_port_read", port=0x80)
        sector = await tools.call("hw_sector_read", drive="C", sector=0)
    assert port["value"] == 0xFF
    assert sector["bytes"] == 512
