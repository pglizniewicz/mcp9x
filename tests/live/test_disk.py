"""Live tests of the disk commands of the driver (hw_disk_info,
hw_disk_read, hw_disk_lock, hw_disk_write, hw_disk_unlock; docs/PROTOCOL.md,
"HW (with the driver)").

They need a guest whose daemon has loaded MCP9X.VXD; without it the tests
are skipped. hw_sector_read, which reads a volume through another part of
Windows, is the comparison for the reads: the partition table says where on
the disk the volume is. tools/disk_run.py compares the read commands with
the images of the disks on the host, and tools/diskwrite_run.py compares
the write commands.

The write tests change sectors of the second hard disk only, the disk of
the volume D:. One writes a sector between the partition table and the
volume and puts the old content back; the other writes the first sector of
a file that it has made and deletes the file.
"""

from __future__ import annotations

import os
import struct
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import pytest
from conftest import seen_in_this_run
from mcp9x_bridge import fsmsg, hwmsg, proto
from mcp9x_bridge.errors import GuestError

if TYPE_CHECKING:
    from conftest import Guest, GuestRun

SECTOR = 512
# The largest count of one call: 32 requests of 64 sectors, and 10 calls of the
# driver for each of them.
MOST = 2048
# The bytes of one FS_WRITE.
PART = 16384


@dataclass(frozen=True)
class Volume:
    """The first partition of a hard disk, and the letter that it has."""

    disk: int
    letter: str
    start: int
    sectors: int


def need(guest: Guest) -> None:
    if not guest.session.caps & proto.CAP_HW_DISK:
        pytest.skip("the daemon has no driver (no CAP_HW_DISK)")


async def sectors(guest: Guest, disk: int, lba: int, count: int, **more: Any) -> bytes:
    result = await guest.call("hw_disk_read", disk=disk, lba=lba, count=count, **more)
    assert result["bytes"] == count * SECTOR
    return bytes.fromhex(result["hex"])


async def volume_of(guest: Guest, disk: int, letter: str) -> Volume:
    """The first entry of the partition table of a disk."""
    table = await sectors(guest, disk, 0, 1)
    assert table[510:] == b"\x55\xaa"
    start, count = struct.unpack_from("<II", table, 446 + 8)
    assert start > 0
    return Volume(disk, letter, start, count)


async def of_volume(guest: Guest, volume: Volume, sector: int, count: int) -> bytes:
    """The same sectors through the logical volume."""
    result = await guest.call(
        "hw_sector_read", drive=volume.letter, sector=sector, count=count
    )
    return bytes.fromhex(result["hex"])


def test_the_hard_disks_have_a_size(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        need(guest)
        every = await guest.call("hw_disk_info")
        assert every["hard_disks"] == len(every["disks"]) >= 1
        for entry in every["disks"]:
            assert entry["bytes"] == entry["sectors"] * SECTOR > 0
            one = await guest.call("hw_disk_info", disk=entry["disk"])
            assert one["disks"] == [entry]
        text = await guest.error("hw_disk_info", disk=every["hard_disks"])
        assert "E_VXD 20" in text
        text = await guest.error("hw_disk_read", disk=every["hard_disks"], lba=0)
        assert "E_VXD 20" in text

    guest_run(scenario)


def test_a_sector_is_the_same_as_through_the_volume(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        need(guest)
        volume = await volume_of(guest, 0, "C")
        boot = await sectors(guest, 0, volume.start, 1)
        assert boot == await of_volume(guest, volume, 0, 1)
        # Places in the whole volume. A program can write to one between the
        # two reads, so a place that differs is read again.
        full = 0
        for part in range(1, 64):
            sector = volume.sectors // 64 * part
            for _ in range(3):
                raw = await sectors(guest, 0, volume.start + sector, 9)
                same = raw == await of_volume(guest, volume, sector, 9)
                if same:
                    break
            assert same, f"sector {sector} of C:"
            full += any(raw)
        seen_in_this_run(f"{full} of 63 places had data")
        assert full >= 5, "a read of empty places cannot show a wrong address"

    guest_run(scenario)


def test_the_longest_read_is_the_same_as_its_parts(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        need(guest)
        disk = (await guest.call("hw_disk_info"))["hard_disks"] - 1
        if disk < 1:
            pytest.skip("the guest has no second hard disk")
        volume = await volume_of(guest, disk, "D")
        first = volume.start - 3
        whole = await sectors(guest, disk, first, MOST)
        # Lengths around the largest number of sectors of one interrupt (7)
        # and around the end of a track (63).
        place = 0
        for count in (1, 6, 7, 8, 13, 14, 15, 63, 64, 65):
            part = await sectors(guest, disk, first + place, count)
            assert part == whole[place * SECTOR : (place + count) * SECTOR], count
            place += count
        assert whole[3 * SECTOR :] == await of_volume(guest, volume, 0, MOST - 3)

    guest_run(scenario)


def test_a_sector_past_the_end_is_refused_at_once(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        need(guest)
        for entry in (await guest.call("hw_disk_info"))["disks"]:
            disk, end = entry["disk"], entry["sectors"]
            assert len(await sectors(guest, disk, end - 1, 1)) == SECTOR
            for lba, count in ((end - 1, 2), (end, 1), ((1 << 28) - 1, 1)):
                text = await guest.error(
                    "hw_disk_read", disk=disk, lba=lba, count=count
                )
                assert "E_VXD 27" in text

    guest_run(scenario)


def test_flush_reads_what_a_program_has_written(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        need(guest)
        disks = (await guest.call("hw_disk_info"))["hard_disks"]
        if disks < 2:
            pytest.skip("the guest has no second hard disk")
        volume = await volume_of(guest, disks - 1, "D")
        path = "D:\\MCP9XRAW.BIN"
        stale = 0
        guest.later(lambda: guest.call("fs_delete", path=path))
        for size in (512, 5000, 40000):
            content = os.urandom(size)
            await put_file(guest, path, content)
            before = await read_raw(guest, volume, "MCP9XRAWBIN", flush=False)
            stale += before != content
            after = await read_raw(guest, volume, "MCP9XRAWBIN", flush=True)
            assert after == content, size
        seen_in_this_run(f"{stale} of 3 files were not on the disk before the flush")
        assert stale, "Windows had written every file already"

    guest_run(scenario)


async def second_disk(guest: Guest) -> Volume:
    """The volume D: of the second hard disk; skips the test without one."""
    need(guest)
    if not guest.session.write_classes & proto.W_SECTOR:
        pytest.skip("the write class sector is off on the daemon")
    disks = (await guest.call("hw_disk_info"))["hard_disks"]
    if disks < 2:
        pytest.skip("the guest has no second hard disk")
    return await volume_of(guest, disks - 1, "D")


def test_a_disk_write_needs_the_lock_of_the_disk(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        volume = await second_disk(guest)
        disk = volume.disk
        # A sector between the partition table and the volume.
        lba = volume.start - 2
        assert lba > 0
        original = (await sectors(guest, disk, lba, 1)).hex()
        pattern = (b"MCP9X disk test ".ljust(256, b"\x5a") + bytes(range(256))).hex()

        no_lock = await guest.error("hw_disk_write", disk=disk, lba=lba, data=pattern)
        assert "E_DENIED" in no_lock
        assert "hw_disk_lock" in no_lock
        assert (await sectors(guest, disk, lba, 1)).hex() == original

        async def unlock() -> None:
            await guest.mcp_client.call_tool("hw_disk_unlock", {"disk": disk})

        locked = await guest.call("hw_disk_lock", disk=disk)
        guest.later(unlock)
        assert locked == {"disk": disk, "locked": True}
        assert "E_BUSY" in await guest.error("hw_disk_lock", disk=disk)
        # The daemon holds locks of one kind.
        assert "E_BUSY" in await guest.error("hw_volume_lock", drive="D")
        try:
            written = await guest.call(
                "hw_disk_write", disk=disk, lba=lba, data=pattern
            )
            assert written["sectors_written"] == 1
            assert (await sectors(guest, disk, lba, 1)).hex() == pattern
        finally:
            await guest.mcp_client.call_tool(
                "hw_disk_write", {"disk": disk, "lba": lba, "data": original}
            )
        assert (await sectors(guest, disk, lba, 1)).hex() == original
        assert await guest.call("hw_disk_unlock", disk=disk) == {
            "disk": disk,
            "locked": False,
        }
        assert "E_BAD_ARGS" in await guest.error("hw_disk_unlock", disk=disk)
        late = await guest.error("hw_disk_write", disk=disk, lba=lba, data=pattern)
        assert "E_DENIED" in late
        assert (await sectors(guest, disk, lba, 1)).hex() == original

    guest_run(scenario)


def test_a_write_that_goes_past_the_end_of_the_disk_writes_nothing(
    guest_run: GuestRun,
) -> None:
    async def scenario(guest: Guest) -> None:
        volume = await second_disk(guest)
        disk = volume.disk
        size = (await guest.call("hw_disk_info", disk=disk))["disks"][0]["sectors"]
        # Nine sectors are two calls of the driver, and only the last sector
        # is past the end. The request carries what the disk holds in the
        # first 8 sectors. A daemon that makes the first call of the driver
        # therefore changes no sector either, and the test detects that call
        # from the answer.
        first = size - 8
        held = await sectors(guest, disk, first, 8)
        data = held + bytes(SECTOR)

        async def unlock() -> None:
            await guest.mcp_client.call_tool("hw_disk_unlock", {"disk": disk})

        await guest.call("hw_disk_lock", disk=disk)
        guest.later(unlock)
        # The bridge compares the call with the size and sends no request.
        text = await guest.error("hw_disk_write", disk=disk, lba=first, data=data.hex())
        assert f"go past the end of disk {disk}" in text
        assert "no sector was written" in text
        # The daemon compares a request with the size before the first call
        # of the driver.
        with pytest.raises(GuestError) as refused:
            await guest.client.request(
                proto.HW_DISK_WRITE, hwmsg.pack_disk_write(disk, first, data)
            )
        answer = refused.value
        assert (answer.status, answer.code) == (proto.E_VXD, 27)
        assert int.from_bytes(answer.payload[4:8], "little") == 0
        assert await sectors(guest, disk, first, 8) == held
        await guest.call("hw_disk_unlock", disk=disk)

    guest_run(scenario)


def test_the_disk_that_windows_runs_from_gets_no_lock(guest_run: GuestRun) -> None:
    async def scenario(guest: Guest) -> None:
        await second_disk(guest)
        table = (await sectors(guest, 0, 0, 1)).hex()
        text = await guest.error("hw_disk_lock", disk=0)
        assert "E_WIN32" in text
        seen_in_this_run(f"hw_disk_lock of disk 0: {text.splitlines()[0][:80]}")
        write = await guest.error("hw_disk_write", disk=0, lba=0, data=table)
        assert "E_DENIED" in write
        # A volume lock is possible afterwards: no record of a disk lock is left.
        await guest.call("hw_volume_lock", drive="D")
        await guest.call("hw_volume_unlock", drive="D")

    guest_run(scenario)


def test_a_disk_that_the_machine_does_not_have_gets_no_lock(
    guest_run: GuestRun,
) -> None:
    """Windows 98 answered the lock call of a disk that the machine does not
    have with 0. The daemon asks the driver for the disk first."""

    async def scenario(guest: Guest) -> None:
        await second_disk(guest)
        disks = (await guest.call("hw_disk_info"))["hard_disks"]
        if disks > 7:
            pytest.skip("every number that can be locked is a disk")
        text = await guest.error("hw_disk_lock", disk=disks)
        assert "E_VXD 20" in text
        # A volume lock is possible afterwards: no record of a disk lock is left.
        await guest.call("hw_volume_lock", drive="D")
        await guest.call("hw_volume_unlock", drive="D")

    guest_run(scenario)


def test_a_file_reads_what_the_disk_holds_after_the_unlock(guest_run: GuestRun) -> None:
    """Windows keeps sectors of a file in its cache. After the lock of the
    disk has ended, a program must read what hw_disk_write wrote."""

    async def scenario(guest: Guest) -> None:
        volume = await second_disk(guest)
        path = "D:\\MCP9XWR.BIN"
        guest.later(lambda: guest.call("fs_delete", path=path))
        content = os.urandom(3 * SECTOR)
        await put_file(guest, path, content)
        # The read puts the file into the cache of Windows.
        assert await file_start(guest, path) == content[:SECTOR]
        place = await first_sector(guest, volume, "MCP9XWR BIN")
        assert (
            await sectors(guest, volume.disk, place, 1, flush=True) == content[:SECTOR]
        )
        new = os.urandom(SECTOR)

        async def unlock() -> None:
            await guest.mcp_client.call_tool("hw_disk_unlock", {"disk": volume.disk})

        await guest.call("hw_disk_lock", disk=volume.disk)
        guest.later(unlock)
        await guest.call("hw_disk_write", disk=volume.disk, lba=place, data=new.hex())
        await guest.call("hw_disk_unlock", disk=volume.disk)
        assert await file_start(guest, path) == new
        assert await sectors(guest, volume.disk, place, 1) == new

    guest_run(scenario)


async def file_start(guest: Guest, path: str) -> bytes:
    payload = fsmsg.pack_fs_read(path, 0, SECTOR, guest.codec)
    return fsmsg.parse_fs_read(await guest.client.request(proto.FS_READ, payload))[1]


async def first_sector(guest: Guest, volume: Volume, name: str) -> int:
    """The sector of the disk with the first cluster of a file in the root
    directory of a FAT16 volume, after Windows has written its cached data."""
    disk, start = volume.disk, volume.start
    boot = await sectors(guest, disk, start, 1, flush=True)
    per_cluster = boot[13]
    reserved, copies, entries = struct.unpack_from("<HBH", boot, 14)
    (fat_size,) = struct.unpack_from("<H", boot, 22)
    root = reserved + copies * fat_size
    table = await sectors(guest, disk, start + root, entries * 32 // SECTOR)
    for at in range(0, len(table), 32):
        if table[at : at + 11] == name.encode("ascii"):
            (cluster,) = struct.unpack_from("<H", table, at + 26)
            assert cluster >= 2
            return start + root + entries * 32 // SECTOR + (cluster - 2) * per_cluster
    raise AssertionError(f"no entry {name!r} in the root directory")


async def put_file(guest: Guest, path: str, content: bytes) -> None:
    flags = proto.FS_WRITE_CREATE
    for offset in range(0, len(content), PART):
        part = content[offset : offset + PART]
        payload = fsmsg.pack_fs_write(path, offset, flags, part, guest.codec)
        answer = await guest.client.request(proto.FS_WRITE, payload)
        assert fsmsg.parse_fs_write(answer) == len(part)
        flags = 0


async def read_raw(guest: Guest, volume: Volume, name: str, *, flush: bool) -> bytes:
    """Reads a file in the root directory of a FAT16 volume from the sectors
    of the disk."""
    disk, start = volume.disk, volume.start
    boot = await sectors(guest, disk, start, 1, flush=flush)
    per_cluster = boot[13]
    reserved, copies, entries = struct.unpack_from("<HBH", boot, 14)
    (fat_size,) = struct.unpack_from("<H", boot, 22)
    root = reserved + copies * fat_size
    data = root + entries * 32 // SECTOR
    table = await sectors(guest, disk, start + root, entries * 32 // SECTOR)
    fat = await sectors(guest, disk, start + reserved, fat_size)
    for at in range(0, len(table), 32):
        if table[at : at + 11] == name.encode("ascii"):
            (cluster,) = struct.unpack_from("<H", table, at + 26)
            (size,) = struct.unpack_from("<I", table, at + 28)
            break
    else:
        return b""
    content = b""
    while 2 <= cluster < 0xFFF8 and len(content) < size:
        place = start + data + (cluster - 2) * per_cluster
        content += await sectors(guest, disk, place, per_cluster)
        (cluster,) = struct.unpack_from("<H", fat, cluster * 2)
    return content[:size]
