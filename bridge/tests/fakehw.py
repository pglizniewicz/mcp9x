"""Model of the HW commands for the fake daemon: ports and lists of port
accesses, sectors of logical volumes, volume locks, memory and whole hard
disks (docs/PROTOCOL.md, HW).

The model decodes the requests by itself, without the codecs of the bridge.
It follows the order of the checks of the daemon: the form of the request,
the write class, the feature of the guest, then the state.
"""

from __future__ import annotations

import struct
from typing import Protocol

from mcp9x_bridge import proto

SECTOR = 512
SECTORS_MAX = 64
DISK_PART = 7
ERROR_ACCESS_DENIED = 5
ERROR_INVALID_DRIVE = 15
ERROR_BAD_UNIT = 20
ERROR_SECTOR_NOT_FOUND = 27
ERROR_INVALID_ADDRESS = 487
ERROR_NOACCESS = 998
PAGE = 4096
MEMORY_MAX = 0x10000
KERNEL_BASE = 0xC0000000


class HwRefused(Exception):
    """An answer with a status other than OK."""

    def __init__(self, status: int, payload: bytes = b"") -> None:
        super().__init__(status)
        self.status = status
        self.payload = payload


def _win32(code: int) -> HwRefused:
    return HwRefused(proto.E_WIN32, struct.pack("<I", code))


def _vxd(code: int) -> HwRefused:
    return HwRefused(proto.E_VXD, struct.pack("<I", code))


class Owner(Protocol):
    """What the model reads from the fake daemon."""

    caps: int
    write_classes: int


class Volume:
    """A logical volume: sectors that were never written read as zero."""

    def __init__(self, sectors: int, *, open_files: bool = False) -> None:
        self.sectors = sectors
        # A volume with open files refuses the exclusive lock (level 0).
        self.open_files = open_files
        self.data: dict[int, bytes] = {}

    def read(self, sector: int, count: int) -> bytes:
        if sector + count > self.sectors:
            raise _win32(ERROR_SECTOR_NOT_FOUND)
        return b"".join(
            self.data.get(index, bytes(SECTOR))
            for index in range(sector, sector + count)
        )

    def write(self, sector: int, data: bytes) -> None:
        count = len(data) // SECTOR
        if sector + count > self.sectors:
            raise _win32(ERROR_SECTOR_NOT_FOUND)
        for index in range(count):
            self.data[sector + index] = data[index * SECTOR : (index + 1) * SECTOR]


class FakeHardware:
    """Ports, volumes and locks of the fake guest."""

    def __init__(self, owner: Owner) -> None:
        self.owner = owner
        # One byte per port; a port that was never written reads as 0xFF.
        self.ports: dict[int, int] = {}
        # Every port access in order: ("in" or "out", port, width, value).
        self.port_log: list[tuple[str, int, int, int]] = []
        # The steps of HW_IO_SEQ: operation, port, width.
        self.seq_log: list[tuple[str, int, int]] = []
        # Drive number (2 = C:) to volume. C: is the drive of Windows.
        self.volumes: dict[int, Volume] = {
            2: Volume(409600, open_files=True),
            3: Volume(65536),
        }
        boot = bytearray(SECTOR)
        boot[0:3] = b"\xeb\x3c\x90"
        boot[3:11] = b"MSWIN4.1"
        boot[510:512] = b"\x55\xaa"
        for volume in self.volumes.values():
            volume.data[0] = bytes(boot)
        # Drive number to (level, key of the connection that took the lock).
        self.locks: dict[int, tuple[int, int]] = {}
        # True models a system other than Windows 98 SE: the daemon offers
        # no lock level 1 there.
        self.no_lock_levels = False
        # (drive, level, permissions) of every lock that was granted.
        self.granted: list[tuple[int, int, int]] = []
        # Physical memory: 8 MB of RAM with a hole for the video memory.
        self.memory = bytearray(0x800000)
        self.device_pages = set(range(0xA0, 0xF0))
        # The first linear page of the system is physical page 0x110, and
        # the third is a page of the video memory; the second has no memory.
        self.kernel_pages = {0xC0000: 0x110, 0xC0002: 0xB8}
        # Two hard disks: the number of sectors, and whether it comes
        # from function 48h. The content of a sector follows from its number
        # (disk_sector).
        self.disks: list[tuple[int, bool]] = [(2096640, True), (96768, False)]
        # (disk, sector) to the status of interrupt 13h for that sector.
        self.bad_sectors: dict[tuple[int, int], int] = {}
        # (disk, sector, count, flags) of every HW_DISK_READ.
        self.disk_log: list[tuple[int, int, int, int]] = []
        # The sectors that HW_DISK_WRITE wrote, and (disk, sector, count) of
        # every request that passed the checks of the daemon.
        self.disk_written: dict[tuple[int, int], bytes] = {}
        self.disk_write_log: list[tuple[int, int, int]] = []
        # Disk to the key of the connection that holds its lock. A volume
        # of disk 0 has open files: it is the disk that Windows runs from.
        self.disk_locks: dict[int, int] = {}
        self.busy_disks = {0}

    def snapshot(self) -> dict[str, object]:
        """Ports, sectors and locks, for a comparison."""
        return {
            "ports": dict(self.ports),
            # A sector of zero bytes is the same as one never written.
            "sectors": {
                drive: {index: data for index, data in volume.data.items() if any(data)}
                for drive, volume in self.volumes.items()
            },
            "locks": dict(self.locks),
            "disk_locks": dict(self.disk_locks),
            "disk_written": dict(self.disk_written),
        }

    def release(self, conn_key: int) -> None:
        """Releases the locks of a connection that ended."""
        for drive in [d for d, (_level, key) in self.locks.items() if key == conn_key]:
            del self.locks[drive]
        for disk in [d for d, key in self.disk_locks.items() if key == conn_key]:
            del self.disk_locks[disk]

    def handle(self, conn_key: int, cmd_id: int, payload: bytes) -> bytes | None:
        """Answers one request; None when it is no HW command of this guest.

        Raises HwRefused for a status other than OK.
        """
        if cmd_id in (proto.HW_PORT_READ, proto.HW_PORT_WRITE):
            return self._port(cmd_id, payload)
        if cmd_id == proto.HW_IO_SEQ:
            return self._io_seq(payload)
        if cmd_id in (proto.HW_PHYS_READ, proto.HW_PHYS_WRITE, proto.HW_KERN_READ):
            return self._memory(cmd_id, payload)
        if cmd_id in (proto.HW_DISK_INFO, proto.HW_DISK_READ):
            return self._disk(cmd_id, payload)
        handlers = {
            proto.HW_DISK_WRITE: self._disk_write,
            proto.HW_DISK_LOCK: self._disk_lock,
            proto.HW_DISK_UNLOCK: self._disk_unlock,
            proto.HW_SECTOR_READ: self._sector_read,
            proto.HW_SECTOR_WRITE: self._sector_write,
            proto.HW_VOL_LOCK: self._lock,
            proto.HW_VOL_UNLOCK: self._unlock,
        }
        handler = handlers.get(cmd_id)
        if handler is None:
            return None
        return handler(conn_key, payload)

    def _allowed(self, write_class: int) -> None:
        if not self.owner.write_classes & write_class:
            raise HwRefused(proto.E_DENIED)

    # -- hard disks --------------------------------------------------------

    @staticmethod
    def disk_sector(disk: int, sector: int) -> bytes:
        return struct.pack("<II", disk, sector) * (SECTOR // 8)

    def _disk(self, cmd_id: int, payload: bytes) -> bytes:
        if not self.owner.caps & proto.CAP_HW_DISK:
            raise HwRefused(proto.E_UNSUPPORTED)
        read = cmd_id == proto.HW_DISK_READ
        if len(payload) != (8 if read else 1) or payload[0] > 127:
            raise HwRefused(proto.E_BAD_ARGS)
        disk = payload[0]
        if disk >= len(self.disks):
            raise _vxd(ERROR_BAD_UNIT)
        sectors, extended = self.disks[disk]
        if not read:
            flags = proto.DISK_EXTENDED if extended else 0
            cylinders = min(sectors // (16 * 63), 1024)
            return struct.pack(
                "<BBIHHB", len(self.disks), flags, sectors, cylinders, 16, 63
            )
        first, count, flags = struct.unpack_from("<IHB", payload, 1)
        if not 1 <= count <= 64 or flags & ~proto.DISK_FLUSH:
            raise HwRefused(proto.E_BAD_ARGS)
        self.disk_log.append((disk, first, count, flags))
        if first + count > sectors:
            raise _vxd(ERROR_SECTOR_NOT_FOUND)
        for sector in range(first, first + count):
            if (disk, sector) in self.bad_sectors:
                status = self.bad_sectors[disk, sector]
                raise _vxd(proto.DISK_BIOS_ERROR + status)
        data = b"".join(
            self.disk_written.get((disk, first + i), self.disk_sector(disk, first + i))
            for i in range(count)
        )
        return struct.pack("<I", len(data)) + data

    def _disk_write(self, conn_key: int, payload: bytes) -> bytes:
        if not self.owner.caps & proto.CAP_HW_DISK:
            raise HwRefused(proto.E_UNSUPPORTED)
        if len(payload) < 9:
            raise HwRefused(proto.E_BAD_ARGS)
        disk, first, length = struct.unpack_from("<BII", payload)
        data = payload[9:]
        count = length // SECTOR
        if (
            len(data) != length
            or disk > 127
            or length == 0
            or length % SECTOR
            or count > SECTORS_MAX
        ):
            raise HwRefused(proto.E_BAD_ARGS)
        self._allowed(proto.W_SECTOR)
        if self.disk_locks.get(disk) != conn_key:
            raise HwRefused(proto.E_DENIED)
        self.disk_write_log.append((disk, first, count))
        sectors = self.disks[disk][0]
        # The daemon compares the whole request with the size of the disk
        # before the first part.
        if count > sectors or first > sectors - count:
            raise HwRefused(proto.E_VXD, struct.pack("<II", ERROR_SECTOR_NOT_FOUND, 0))
        # The driver writes parts of at most 7 sectors; a part that it has
        # written stays written when a later part fails.
        for done in range(0, count, DISK_PART):
            part = range(first + done, first + min(done + DISK_PART, count))
            failed = 0
            for sector in part:
                if not failed and (disk, sector) in self.bad_sectors:
                    failed = proto.DISK_BIOS_ERROR + self.bad_sectors[disk, sector]
            if failed:
                raise HwRefused(proto.E_VXD, struct.pack("<II", failed, done))
            for sector in part:
                at = (sector - first) * SECTOR
                self.disk_written[disk, sector] = data[at : at + SECTOR]
        return b""

    def _disk_lock(self, conn_key: int, payload: bytes) -> bytes:
        if not self.owner.caps & proto.CAP_HW_DISK:
            raise HwRefused(proto.E_UNSUPPORTED)
        if len(payload) != 1 or payload[0] >= proto.DISK_LOCKS:
            raise HwRefused(proto.E_BAD_ARGS)
        disk = payload[0]
        self._allowed(proto.W_SECTOR)
        if disk in self.disk_locks or self.locks:
            raise HwRefused(proto.E_BUSY)
        # The daemon asks the driver for the disk before the lock call.
        if disk >= len(self.disks):
            raise _vxd(ERROR_BAD_UNIT)
        if disk in self.busy_disks:
            raise _win32(ERROR_ACCESS_DENIED)
        self.disk_locks[disk] = conn_key
        return b""

    def _disk_unlock(self, conn_key: int, payload: bytes) -> bytes:
        if len(payload) != 1 or payload[0] >= proto.DISK_LOCKS:
            raise HwRefused(proto.E_BAD_ARGS)
        if self.disk_locks.get(payload[0]) != conn_key:
            raise HwRefused(proto.E_BAD_ARGS)
        del self.disk_locks[payload[0]]
        return b""

    # -- ports -----------------------------------------------------------

    def _memory(self, cmd_id: int, payload: bytes) -> bytes:
        if not self.owner.caps & proto.CAP_HW_PHYSMEM:
            raise HwRefused(proto.E_UNSUPPORTED)
        if len(payload) < 8:
            raise HwRefused(proto.E_BAD_ARGS)
        address, length = struct.unpack_from("<II", payload)
        rest = payload[8:]
        if not 1 <= length <= MEMORY_MAX or address + length > 1 << 32:
            raise HwRefused(proto.E_BAD_ARGS)
        if cmd_id == proto.HW_PHYS_WRITE:
            if len(rest) != length:
                raise HwRefused(proto.E_BAD_ARGS)
            if not self.owner.write_classes & proto.W_PHYSMEM:
                raise HwRefused(proto.E_DENIED)
            self.memory[address : address + length] = rest
            return b""
        pages = range(address // PAGE, (address + length - 1) // PAGE + 1)
        if cmd_id == proto.HW_KERN_READ:
            if rest or address < KERNEL_BASE:
                raise HwRefused(proto.E_BAD_ARGS)
            if any(page not in self.kernel_pages for page in pages):
                raise _vxd(ERROR_NOACCESS)
            frames = [self.kernel_pages[page] for page in pages]
            device = False
        else:
            if rest not in (b"\0", bytes([proto.PHYS_DEVICE])):
                raise HwRefused(proto.E_BAD_ARGS)
            frames = list(pages)
            device = rest != b"\0"
        if not device and any(self._is_device(frame) for frame in frames):
            raise _vxd(ERROR_INVALID_ADDRESS)
        data = b"".join(self._page(frame) for frame in frames)
        start = address % PAGE
        return struct.pack("<I", length) + data[start : start + length]

    def _is_device(self, frame: int) -> bool:
        return frame in self.device_pages or frame * PAGE >= len(self.memory)

    def _page(self, frame: int) -> bytes:
        """One page. An address without memory reads as FFh."""
        data = bytes(self.memory[frame * PAGE : (frame + 1) * PAGE])
        return data or b"\xff" * PAGE

    def _port(self, cmd_id: int, payload: bytes) -> bytes:
        if not self.owner.caps & proto.CAP_WIN9X:
            raise HwRefused(proto.E_UNSUPPORTED)
        read = cmd_id == proto.HW_PORT_READ
        if len(payload) != (3 if read else 7):
            raise HwRefused(proto.E_BAD_ARGS)
        port, width = struct.unpack_from("<HB", payload)
        if width not in (1, 2, 4):
            raise HwRefused(proto.E_BAD_ARGS)
        if read:
            value = 0
            for index in range(width):
                byte = self.ports.get((port + index) & 0xFFFF, 0xFF)
                value |= byte << (8 * index)
            self.port_log.append(("in", port, width, value))
            return struct.pack("<I", value)
        self._allowed(proto.W_PORT)
        (value,) = struct.unpack_from("<I", payload, 3)
        value &= (1 << (8 * width)) - 1
        for index in range(width):
            self.ports[(port + index) & 0xFFFF] = (value >> (8 * index)) & 0xFF
        self.port_log.append(("out", port, width, value))
        return b""

    def _io_seq(self, payload: bytes) -> bytes:
        if not self.owner.caps & proto.CAP_HW_IO_SEQ:
            raise HwRefused(proto.E_UNSUPPORTED)
        if (
            not payload
            or not 1 <= payload[0] <= 64
            or len(payload) != 1 + 8 * payload[0]
        ):
            raise HwRefused(proto.E_BAD_ARGS)
        steps = list(struct.iter_unpack("<BBHI", payload[1:]))
        for op, width, port, _value in steps:
            if op > 1 or width not in (1, 2, 4) or port + width > 0x10000:
                raise HwRefused(proto.E_BAD_ARGS)
        if any(op for op, *_rest in steps):
            self._allowed(proto.W_PORT)
        answer = b""
        for op, width, port, value in steps:
            if op:
                written = value.to_bytes(4, "little")[:width]
                self.ports.update({port + i: byte for i, byte in enumerate(written)})
                value = 0
            else:
                read = bytes(self.ports.get(port + i, 0xFF) for i in range(width))
                value = int.from_bytes(read, "little")
            self.seq_log.append(("out" if op else "in", port, width))
            answer += struct.pack("<I", value)
        return answer

    # -- sectors and locks -------------------------------------------------

    def _volumes_exist(self) -> None:
        if not self.owner.caps & proto.CAP_WIN9X:
            raise HwRefused(proto.E_UNSUPPORTED)

    def _volume(self, drive: int) -> Volume:
        volume = self.volumes.get(drive)
        if volume is None:
            raise _win32(ERROR_INVALID_DRIVE)
        return volume

    def _sector_read(self, _conn_key: int, payload: bytes) -> bytes:
        if len(payload) != 7:
            raise HwRefused(proto.E_BAD_ARGS)
        drive, sector, count = struct.unpack("<BIH", payload)
        if drive > 25 or count == 0 or count > SECTORS_MAX:
            raise HwRefused(proto.E_BAD_ARGS)
        self._volumes_exist()
        data = self._volume(drive).read(sector, count)
        return struct.pack("<I", len(data)) + data

    def _sector_write(self, conn_key: int, payload: bytes) -> bytes:
        if len(payload) < 9:
            raise HwRefused(proto.E_BAD_ARGS)
        drive, sector, length = struct.unpack_from("<BII", payload)
        data = payload[9:]
        if (
            len(data) != length
            or drive > 25
            or length == 0
            or length % SECTOR
            or length > SECTORS_MAX * SECTOR
        ):
            raise HwRefused(proto.E_BAD_ARGS)
        self._allowed(proto.W_SECTOR)
        self._volumes_exist()
        lock = self.locks.get(drive)
        if lock is None or lock[1] != conn_key:
            raise HwRefused(proto.E_DENIED)
        self._volume(drive).write(sector, data)
        return b""

    def _lock(self, conn_key: int, payload: bytes) -> bytes:
        if len(payload) != 4:
            raise HwRefused(proto.E_BAD_ARGS)
        drive, level, permissions = struct.unpack("<BBH", payload)
        # The daemon holds levels 2 and 3 only inside a sector write.
        if drive > 25 or level > 1:
            raise HwRefused(proto.E_BAD_ARGS)
        self._allowed(proto.W_SECTOR)
        self._volumes_exist()
        if level > 0 and self.no_lock_levels:
            raise HwRefused(proto.E_UNSUPPORTED)
        if drive in self.locks or self.disk_locks:
            raise HwRefused(proto.E_BUSY)
        volume = self._volume(drive)
        if level == 0 and volume.open_files:
            raise _win32(ERROR_ACCESS_DENIED)
        self.locks[drive] = (level, conn_key)
        self.granted.append((drive, level, permissions))
        return b""

    def _unlock(self, conn_key: int, payload: bytes) -> bytes:
        if len(payload) != 1:
            raise HwRefused(proto.E_BAD_ARGS)
        drive = payload[0]
        lock = self.locks.get(drive)
        if drive > 25 or lock is None or lock[1] != conn_key:
            raise HwRefused(proto.E_BAD_ARGS)
        del self.locks[drive]
        return b""
