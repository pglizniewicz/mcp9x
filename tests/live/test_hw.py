"""Live tests of the HW commands through the MCP tools (hw_*).

They need Windows 9x and, for the writes, the write classes port and
sector in MCP9X.INI of the guest; without them the tests are skipped. The
sector tests write sector 60000 of drive D:, under an exclusive lock and
under a level 1 lock, and put back what it held. No test writes a sector
of C:; the level 1 test locks C: and writes no sector there.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from mcp9x_bridge import proto

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from conftest import Guest, GuestRun

# The POST code port: a write to it does not change the machine.
POST_PORT = 0x80
# A sector of drive D: that no file of the test guests uses.
SECTOR = 60000
# The system on which the daemon offers lock level 1, Windows 98 SE, as
# (os_major, os_minor, os_build).
LEVEL_1_SYSTEM = (4, 10, 2222)


def need(guest: Guest, cap: int, write_class: int, what: str) -> None:
    """Skips the test on a guest without the capability or the class."""
    if not guest.session.caps & cap:
        pytest.skip(f"{what} needs Windows 9x (the hello lacks the capability)")
    if not guest.session.write_classes & write_class:
        pytest.skip(f"the daemon has the write class for {what} off (MCP9X.INI)")


def test_port_write_and_read(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        need(guest, proto.CAP_HW_PORT, proto.W_PORT, "port I/O")
        done = await guest.call("hw_port_write", port="0x80", value=0x5A)
        assert done == {"port": POST_PORT, "width": 1, "value": 0x5A, "ok": True}
        byte = await guest.call("hw_port_read", port=POST_PORT)
        assert 0 <= byte["value"] <= 0xFF
        assert byte["hex"] == f"0x{byte['value']:02X}"
        word = await guest.call("hw_port_read", port=POST_PORT, width=2)
        assert 0 <= word["value"] <= 0xFFFF
        assert (await guest.call("sys_ping", data="after the ports"))["ok"] is True

    guest_run(scenario)


def test_sectors_are_written_under_a_lock_and_put_back(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        need(guest, proto.CAP_HW_VOLUME, proto.W_SECTOR, "sector I/O")
        boot = await guest.call("hw_sector_read", drive="C", sector=0)
        assert boot["bytes"] == 512
        assert boot["hex"].endswith("55aa")
        probe = await guest.mcp_client.call_tool(
            "hw_sector_read", {"drive": "D", "sector": SECTOR, "count": 1}
        )
        if probe.is_error or probe.structured_content is None:
            pytest.skip("the guest has no drive D: with sector 60000")
        original = probe.structured_content["hex"]
        pattern = (b"MCP9X live test ".ljust(256, b"\xa5") + bytes(range(256))).hex()

        no_lock = await guest.error(
            "hw_sector_write", drive="D", sector=SECTOR, data=pattern
        )
        assert "E_DENIED" in no_lock
        assert "hw_volume_lock" in no_lock

        async def unlock() -> None:
            await guest.mcp_client.call_tool("hw_volume_unlock", {"drive": "D"})

        locked = await guest.call("hw_volume_lock", drive="D")
        guest.later(unlock)
        assert locked == {"drive": "D", "level": 0, "locked": True}
        busy = await guest.error("hw_volume_lock", drive="D")
        assert "E_BUSY" in busy
        try:
            written = await guest.call(
                "hw_sector_write", drive="D", sector=SECTOR, data=pattern
            )
            assert written["sectors_written"] == 1
            back = await guest.call("hw_sector_read", drive="D", sector=SECTOR, count=1)
            assert back["hex"] == pattern
        finally:
            await guest.mcp_client.call_tool(
                "hw_sector_write", {"drive": "D", "sector": SECTOR, "data": original}
            )
        restored = await guest.call("hw_sector_read", drive="D", sector=SECTOR, count=1)
        assert restored["hex"] == original

        assert await guest.call("hw_volume_unlock", drive="D") == {
            "drive": "D",
            "locked": False,
        }
        again = await guest.error("hw_volume_unlock", drive="D")
        assert "E_BAD_ARGS" in again
        late = await guest.error(
            "hw_sector_write", drive="D", sector=SECTOR, data=pattern
        )
        assert "E_DENIED" in late
        unchanged = await guest.call(
            "hw_sector_read", drive="D", sector=SECTOR, count=1
        )
        assert unchanged["hex"] == original

    guest_run(scenario)


def test_level_1_lock_on_volumes_in_use(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        need(guest, proto.CAP_HW_VOLUME, proto.W_SECTOR, "sector I/O")
        version = (
            int(guest.system["os_major"]),
            int(guest.system["os_minor"]),
            int(guest.system["os_build"]) & 0xFFFF,
        )
        if version != LEVEL_1_SYSTEM:
            refused = await guest.error("hw_volume_lock", drive="C", level=1)
            assert "E_UNSUPPORTED" in refused
            return
        probe = await guest.mcp_client.call_tool(
            "hw_sector_read", {"drive": "D", "sector": SECTOR, "count": 1}
        )
        if probe.is_error or probe.structured_content is None:
            pytest.skip("the guest has no drive D: with sector 60000")
        original = probe.structured_content["hex"]
        pattern = (
            b"MCP9X level 1 ".ljust(256, b"\x5a") + bytes(range(255, -1, -1))
        ).hex()

        def unlock(drive: str) -> Callable[[], Awaitable[object]]:
            async def call() -> None:
                await guest.mcp_client.call_tool("hw_volume_unlock", {"drive": drive})

            return call

        # On drive D: the daemon takes levels 2 and 3 inside the write
        # request and is back at level 1 when it answers.
        locked = await guest.call("hw_volume_lock", drive="D", level=1)
        guest.later(unlock("D"))
        assert locked == {"drive": "D", "level": 1, "locked": True}
        busy = await guest.error("hw_volume_lock", drive="D", level=1)
        assert "E_BUSY" in busy
        try:
            written = await guest.call(
                "hw_sector_write", drive="D", sector=SECTOR, data=pattern
            )
            assert written["sectors_written"] == 1
            back = await guest.call("hw_sector_read", drive="D", sector=SECTOR, count=1)
            assert back["hex"] == pattern
        finally:
            await guest.mcp_client.call_tool(
                "hw_sector_write", {"drive": "D", "sector": SECTOR, "data": original}
            )
        restored = await guest.call("hw_sector_read", drive="D", sector=SECTOR, count=1)
        assert restored["hex"] == original
        outside = await guest.error(
            "hw_sector_write", drive="D", sector=0xFFFFFF00, data=pattern
        )
        assert "E_WIN32" in outside
        await guest.call("hw_volume_unlock", drive="D")
        # No level of the hierarchy is left: the exclusive lock is granted.
        await guest.call("hw_volume_lock", drive="D")
        await guest.call("hw_volume_unlock", drive="D")

        # On the drive that Windows runs from the test takes the lock and
        # writes no sector. With the default permissions another program
        # writes a file there while the lock is held.
        directory = await guest.scratch_dir()
        system = directory[:1]
        source = str(guest.system["windows_dir"]) + "\\WIN.INI"
        held = await guest.call("hw_volume_lock", drive=system, level=1)
        guest.later(unlock(system))
        assert held == {"drive": system, "level": 1, "locked": True}
        copy = await guest.call(
            "proc_exec",
            command=f"copy {source} {directory}\\LOCKED.TMP",
            capture_output=True,
        )
        assert copy["exited"] is True
        assert await guest.exists(directory + "\\LOCKED.TMP")
        await guest.call("hw_volume_unlock", drive=system)
        assert (await guest.call("sys_ping", data="after the locks"))["ok"] is True

    guest_run(scenario)
