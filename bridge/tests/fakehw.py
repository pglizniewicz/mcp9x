"""Model of the HW commands for the fake daemon: ports, sectors of logical
volumes and volume locks (docs/PROTOCOL.md, HW).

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
ERROR_ACCESS_DENIED = 5
ERROR_INVALID_DRIVE = 15
ERROR_SECTOR_NOT_FOUND = 27


class HwRefused(Exception):
    """An answer with a status other than OK."""

    def __init__(self, status: int, payload: bytes = b"") -> None:
        super().__init__(status)
        self.status = status
        self.payload = payload


def _win32(code: int) -> HwRefused:
    return HwRefused(proto.E_WIN32, struct.pack("<I", code))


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
        }

    def release(self, conn_key: int) -> None:
        """Releases the locks of a connection that ended."""
        for drive in [d for d, (_level, key) in self.locks.items() if key == conn_key]:
            del self.locks[drive]

    def handle(self, conn_key: int, cmd_id: int, payload: bytes) -> bytes | None:
        """Answers one request; None when it is no HW command of this guest.

        Raises HwRefused for a status other than OK.
        """
        if cmd_id in (proto.HW_PORT_READ, proto.HW_PORT_WRITE):
            return self._port(cmd_id, payload)
        handlers = {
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

    # -- ports -----------------------------------------------------------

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
        if drive in self.locks:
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
