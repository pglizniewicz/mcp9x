"""Live tests of the disk commands of the driver (hw_disk_info,
hw_disk_read; docs/PROTOCOL.md, "HW (with the driver)").

They need a guest whose daemon has loaded MCP9X.VXD; without it the tests
are skipped. No test writes a sector. hw_sector_read, which reads a volume
through another part of Windows, is the comparison: the partition table says
where on the disk the volume is. tools/disk_run.py compares the commands with
the images of the disks on the host.
"""

from __future__ import annotations

import os
import struct
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import pytest
from conftest import seen_in_this_run
from mcp9x_bridge import fsmsg, proto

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
