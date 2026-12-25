"""Hardware tools that need no driver: hw_port_read, hw_port_write,
hw_sector_read, hw_sector_write, hw_volume_lock and hw_volume_unlock.

The daemon has these commands on Windows 9x only. Port writes need the
write class port, sector writes and volume locks the write class sector,
each in the configuration of the bridge and in MCP9X.INI of the guest.

The two port tools have an argument `ring0`. A call with `ring0` true
needs the driver of the Full profile, as the tools of tools_drv do: on a
guest without CAP_HW_IO_SEQ it gets the status "profile", and on a guest
that has the capability the bridge sends HW_IO_SEQ with one step.
"""

from __future__ import annotations

import base64
import binascii
from typing import Any

from mcp.server.mcpserver import MCPServer

from . import hwmsg, proto
from .errors import BridgeError, GuestError
from .runtime import (
    CHANGES,
    DESTRUCTIVE,
    READ_ONLY,
    Bridge,
    Guest,
    OutcomeUnknown,
    Refusal,
    in_range,
    number,
)
from .text import Cursor, PayloadError

# Largest number of sectors of one hw_sector_read call (1 MiB).
READ_SECTORS_MAX = 2048
# Largest number of sectors of one hw_sector_write call (1 MiB).
WRITE_SECTORS_MAX = 2048
# Bytes of an HW_SECTOR_WRITE request before the data: drive, sector and
# the length of the blob.
_SECTOR_WRITE_HEAD = 9

_NO_PORTS = (
    "This guest cannot run the tool: port I/O from a program exists on "
    "Windows 9x only, and the hello of this guest has no CAP_HW_PORT. "
    "Nothing was sent to the guest."
)
_NO_VOLUMES = (
    "This guest cannot run the tool: the sector and lock calls of the daemon "
    "exist on Windows 9x only, and the hello of this guest has no "
    "CAP_HW_VOLUME. Nothing was sent to the guest."
)
_SECTOR_HINTS = {
    proto.E_BAD_ARGS: "The drive, the sector or the count is out of range.",
    proto.E_UNSUPPORTED: "The guest has no sector calls (VWIN32 is missing).",
    proto.E_WIN32: (
        "Windows refused the call: the drive does not exist or is not ready, "
        "or the sector is behind the end of the volume. The code is a DOS "
        "error code."
    ),
}


def need_ports(guest: Guest) -> None:
    """Refuses the call on a guest without port I/O."""
    if not guest.session.caps & proto.CAP_HW_PORT:
        raise Refusal(_NO_PORTS)


def need_volumes(guest: Guest) -> None:
    """Refuses the call on a guest without the sector and lock calls."""
    if not guest.session.caps & proto.CAP_HW_VOLUME:
        raise Refusal(_NO_VOLUMES)


def drive_of(letter: str) -> int:
    """The drive number of a letter such as 'C' or 'C:'."""
    try:
        return hwmsg.drive_number(letter)
    except ValueError:
        raise Refusal(
            f"drive must be one letter from A to Z, such as 'C'; got {letter!r}."
        ) from None


def port_of(port: int | str, width: int) -> int:
    """Checks a port number and a width; returns the port number."""
    if width not in hwmsg.PORT_WIDTHS:
        raise Refusal("width must be 1, 2 or 4 (bytes).")
    return in_range(number(port, "port"), 0, 0xFFFF, "port")


def sectors_of(answer: bytes, count: int) -> bytes:
    """The data of the response of HW_SECTOR_READ or HW_DISK_READ for `count`
    sectors."""
    cursor = Cursor(answer)
    data = cursor.blob()
    cursor.expect_end()
    if len(data) != count * hwmsg.SECTOR_SIZE:
        raise PayloadError(f"{len(data)} bytes were returned for {count} sectors")
    return data


def sector_bytes(data: str, encoding: str) -> bytes:
    """Decodes the data of hw_sector_write; whole sectors only.

    Spaces and line breaks in the text are skipped, in both encodings.
    """
    if encoding not in ("hex", "base64"):
        raise Refusal("encoding must be 'hex' or 'base64'.")
    try:
        if encoding == "hex":
            raw = bytes.fromhex(data)
        else:
            raw = base64.b64decode("".join(data.split()), validate=True)
    except (ValueError, binascii.Error):
        raise Refusal(f"data is not valid {encoding} text.") from None
    if not raw or len(raw) % hwmsg.SECTOR_SIZE:
        raise Refusal(
            f"data must be whole sectors of {hwmsg.SECTOR_SIZE} bytes; it has "
            f"{len(raw)} bytes."
        )
    if len(raw) > WRITE_SECTORS_MAX * hwmsg.SECTOR_SIZE:
        raise Refusal(f"data has more than {WRITE_SECTORS_MAX} sectors.")
    return raw


def written_note(sector: int, done: int, part: int, exc: BridgeError) -> str:
    """What a hw_sector_write call had written when a later request failed.

    `done` sectors from `sector` on were written; the request that failed
    held the next `part` sectors.
    """
    failed = sector + done
    text = (
        f"The data went in several requests. {done} sectors from sector "
        f"{sector} on were written (sectors {sector} to {failed - 1}) before "
    )
    if isinstance(exc, OutcomeUnknown):
        return text + (
            f"the request that got no answer, which held the {part} sectors "
            f"from sector {failed} on: whether those were written is unknown. "
            "No sector behind those was written. The lock on the volume ended "
            "with the session: take it again with hw_volume_lock, then read "
            "the sectors back with hw_sector_read."
        )
    if isinstance(exc, GuestError):
        return text + (
            f"the request that the daemon refused, which held the {part} "
            f"sectors from sector {failed} on. No sector behind those was "
            "written."
        )
    return text + (
        f"this failure. The request for the {part} sectors from sector "
        f"{failed} on was not sent, and no sector behind those was written. "
        "A lock on the volume ends with its session: take it again with "
        "hw_volume_lock before you write the rest."
    )


async def ring0_step(guest: Guest, step: tuple[str, int, int, int]) -> int:
    """Makes one port access in the driver, as a list of one step."""
    answer = await guest.request(
        proto.HW_IO_SEQ, hwmsg.pack_io_seq([step]), changes=True
    )
    (value,) = hwmsg.parse_io_seq(answer, 1)
    return value


def port_result(port: int, width: int, value: int) -> dict[str, Any]:
    return {
        "port": port,
        "width": width,
        "value": value,
        "hex": f"0x{value:0{2 * width}X}",
    }


def register(server: MCPServer, bridge: Bridge) -> None:
    """Adds the hardware tools to the server."""

    @server.tool(
        description=(
            "Read an I/O port of the guest machine (the IN instruction). `port` "
            "is the port number from 0 to 65535 (a number, or text such as "
            "'0x70'); `width` is 1, 2 or 4 bytes. The result has `value` and "
            "its hexadecimal form `hex`. Reading a port can change the state of "
            "its device (a status register that is cleared by the read, the "
            "data port of the keyboard); the bridge sends the request once and "
            "does not repeat it. The daemon reads the port from Ring 3, as "
            "any program does: for a port that a virtual device driver of "
            "Windows traps (the interrupt and DMA controllers, the keyboard "
            "controller, the serial and parallel ports, an emulated sound "
            "card) the value is the state that Windows keeps for programs, "
            "not the register of the device. With `ring0` true the driver "
            "MCP9X.VXD reads the port, and no other driver traps that read; "
            "this needs the Full profile on the guest. Windows 9x only."
        ),
        annotations=READ_ONLY,
    )
    async def hw_port_read(
        port: int | str, width: int = 1, ring0: bool = False
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            number_of_port = port_of(port, width)
            if ring0:
                value = await ring0_step(guest, ("in", number_of_port, width, 0))
                return port_result(number_of_port, width, value)
            need_ports(guest)
            # changes=True: a lost connection does not send the read again.
            answer = await guest.request(
                proto.HW_PORT_READ,
                hwmsg.pack_port_read(number_of_port, width),
                changes=True,
            )
            return port_result(number_of_port, width, hwmsg.parse_port_read(answer))

        return await bridge.run(
            "hw_port_read",
            {"port": port, "width": width, "ring0": ring0},
            body,
            caps=proto.CAP_HW_IO_SEQ if ring0 else 0,
        )

    @server.tool(
        description=(
            "Write a value to an I/O port of the guest machine (the OUT "
            "instruction). `port` is the port number from 0 to 65535 and "
            "`value` the value (numbers, or text such as '0x80'); `width` is 1, "
            "2 or 4 bytes. A wrong port or value can stop a device or the whole "
            "guest. Port 0x80 (the POST code port) is harmless. The daemon "
            "writes the port from Ring 3, as any program does: a write to a "
            "port that a virtual device driver of Windows traps goes to that "
            "driver, which decides what reaches the device. With `ring0` true "
            "the driver MCP9X.VXD writes the port, and no other driver traps "
            "that write; this needs the Full profile on the guest. Windows 9x "
            "only. Needs the write class port, which is off by default on the "
            "bridge and on the daemon."
        ),
        annotations=DESTRUCTIVE,
    )
    async def hw_port_write(
        port: int | str, value: int | str, width: int = 1, ring0: bool = False
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            number_of_port = port_of(port, width)
            written = in_range(
                number(value, "value"), 0, (1 << (8 * width)) - 1, "value"
            )
            if ring0:
                await ring0_step(guest, ("out", number_of_port, width, written))
            else:
                need_ports(guest)
                await guest.request(
                    proto.HW_PORT_WRITE,
                    hwmsg.pack_port_write(number_of_port, width, written),
                    changes=True,
                )
            return {
                "port": number_of_port,
                "width": width,
                "value": written,
                "ok": True,
            }

        return await bridge.run(
            "hw_port_write",
            {"port": port, "value": value, "width": width, "ring0": ring0},
            body,
            changes=True,
            write_class=proto.W_PORT,
            caps=proto.CAP_HW_IO_SEQ if ring0 else 0,
        )

    @server.tool(
        description=(
            "Read sectors of a logical volume of the guest, below the file "
            "system. `drive` is the drive letter, `sector` the first sector of "
            "the volume (0 is its boot sector) and `count` the number of "
            "sectors of 512 bytes, at most 2048. `encoding` 'hex' returns "
            "hexadecimal text, 'base64' base64. Needs no lock. Windows 9x only."
        ),
        annotations=READ_ONLY,
    )
    async def hw_sector_read(
        drive: str, sector: int, count: int = 1, encoding: str = "hex"
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            unit = drive_of(drive)
            in_range(count, 1, READ_SECTORS_MAX, "count")
            in_range(sector, 0, 0xFFFFFFFF - count + 1, "sector")
            if encoding not in ("hex", "base64"):
                raise Refusal("encoding must be 'hex' or 'base64'.")
            need_volumes(guest)
            data = bytearray()
            done = 0
            while done < count:
                part = min(count - done, hwmsg.SECTORS_MAX)
                answer = await guest.request(
                    proto.HW_SECTOR_READ,
                    hwmsg.pack_sector_read(unit, sector + done, part),
                )
                data += sectors_of(answer, part)
                done += part
            result: dict[str, Any] = {
                "drive": chr(ord("A") + unit),
                "sector": sector,
                "count": count,
                "bytes": len(data),
                "encoding": encoding,
            }
            if encoding == "hex":
                result["hex"] = data.hex()
            else:
                result["base64"] = base64.b64encode(data).decode("ascii")
            return result

        arguments = {
            "drive": drive,
            "sector": sector,
            "count": count,
            "encoding": encoding,
        }
        return await bridge.run("hw_sector_read", arguments, body, hints=_SECTOR_HINTS)

    @server.tool(
        description=(
            "Write sectors of a logical volume of the guest, below the file "
            "system: a wrong sector destroys files or the whole volume. `drive` "
            "is the drive letter, `sector` the first sector of the volume and "
            "`data` the content as hexadecimal text (`encoding` 'hex') or "
            "base64, where spaces and line breaks are skipped: whole sectors "
            "of 512 bytes, at most 2048. The session must hold a lock on the "
            "volume: call hw_volume_lock first and hw_volume_unlock "
            "afterwards. The lock ends with the session, so after a lost "
            "connection take it again. More than 64 sectors go in several "
            "requests: when one of them fails, the error says how many "
            "sectors from which sector on were written before it. Under a "
            "level 1 lock other programs cannot read the volume while the "
            "daemon writes the sectors of one request; between two requests "
            "they can. Read the "
            "sectors back with hw_sector_read to verify. Windows 9x only. "
            "Needs the write class sector, which is off by default on the "
            "bridge and on the daemon."
        ),
        annotations=DESTRUCTIVE,
    )
    async def hw_sector_write(
        drive: str, sector: int, data: str, encoding: str = "hex"
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            unit = drive_of(drive)
            raw = sector_bytes(data, encoding)
            count = len(raw) // hwmsg.SECTOR_SIZE
            in_range(sector, 0, 0xFFFFFFFF - count + 1, "sector")
            need_volumes(guest)
            # One request holds at most 64 sectors and has to fit a frame.
            room = (guest.max_payload - _SECTOR_WRITE_HEAD) // hwmsg.SECTOR_SIZE
            step = max(1, min(hwmsg.SECTORS_MAX, room))
            done = 0
            while done < count:
                part = raw[done * hwmsg.SECTOR_SIZE : (done + step) * hwmsg.SECTOR_SIZE]
                sectors = len(part) // hwmsg.SECTOR_SIZE
                try:
                    await guest.request(
                        proto.HW_SECTOR_WRITE,
                        hwmsg.pack_sector_write(unit, sector + done, part),
                        changes=True,
                    )
                except BridgeError as exc:
                    if done:
                        exc.add_note(written_note(sector, done, sectors, exc))
                    raise
                done += sectors
            return {
                "drive": chr(ord("A") + unit),
                "sector": sector,
                "sectors_written": done,
                "bytes_written": done * hwmsg.SECTOR_SIZE,
                "ok": True,
            }

        hints = dict(_SECTOR_HINTS)
        hints[proto.E_WIN32] += (
            " Under a level 1 lock there is one more cause: Windows refused "
            "an unlock call that takes the daemon back to level 1, before or "
            "after the write (the log of the daemon has 'an unlock call "
            "failed'). Read the sectors back to see what they hold."
        )
        hints[proto.E_DENIED] = (
            "The session holds no lock on the volume, or the write class sector "
            "is off on the daemon. Call hw_volume_lock for the drive first; a "
            "lock that an earlier session took ended with that session."
        )
        arguments = {
            "drive": drive,
            "sector": sector,
            "data": data,
            "encoding": encoding,
        }
        return await bridge.run(
            "hw_sector_write",
            arguments,
            body,
            changes=True,
            write_class=proto.W_SECTOR,
            hints=hints,
        )

    @server.tool(
        description=(
            "Lock a logical volume of the guest for hw_sector_write. `drive` is "
            "the drive letter. `level` 0 (default) is the exclusive lock: other "
            "programs cannot use the volume while it is held, and it fails "
            "while a program has a file of the volume open, so it cannot be "
            "taken on the drive that Windows runs from. `level` 1 can be "
            "taken on a volume with open files, the drive that Windows runs "
            "from included. The daemon offers level 1 on Windows 98 SE only, "
            "the only system on which it was tested; every other system "
            "gives E_UNSUPPORTED. `permissions` is used with level 1 "
            "only and has two bits (Win32 SDK): value 1 allows the writes of "
            "other programs, value 2 makes their new file mappings fail. "
            "`permissions` 1 (default): other programs go on reading and "
            "writing the volume while the lock is held; their writes wait "
            "while the daemon writes sectors, and they can change the volume "
            "between two calls of the session. Tested on Windows 98 SE with a "
            "program that copied files during the sector writes. "
            "`permissions` 0: Windows fails the writes of other programs to "
            "the volume for as long as the lock is held; in the test on "
            "Windows 98 SE a file copy by another program had not ended "
            "after 4 s and had returned no error, so on the drive that "
            "Windows runs from hold such a lock for the shortest time. "
            "`permissions` 2: as 0, and new file mappings fail too. "
            "`permissions` 3: as 1, but new file mappings fail. 2 and 3 were "
            "not tested. Release the lock with hw_volume_unlock as soon as "
            "the write is done. The daemon releases it when the session "
            "ends. "
            "Windows 9x only. Needs the write class sector."
        ),
        annotations=CHANGES,
    )
    async def hw_volume_lock(
        drive: str, level: int = 0, permissions: int = 1
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            unit = drive_of(drive)
            in_range(level, 0, 1, "level")
            in_range(permissions, 0, 3, "permissions")
            need_volumes(guest)
            await guest.request(
                proto.HW_VOL_LOCK,
                hwmsg.pack_vol_lock(unit, level, permissions if level else 0),
                changes=True,
            )
            return {"drive": chr(ord("A") + unit), "level": level, "locked": True}

        return await bridge.run(
            "hw_volume_lock",
            {"drive": drive, "level": level, "permissions": permissions},
            body,
            changes=True,
            write_class=proto.W_SECTOR,
            hints={
                proto.E_BUSY: (
                    "One of four causes. The session holds a lock on this "
                    "drive already: release it with hw_volume_unlock before "
                    "you take another one. Or an earlier session took the "
                    "lock, and Windows has refused the unlock call of the "
                    "daemon (its log has the error). The daemon makes that "
                    "call again every second, so repeat the call later. Or "
                    "the worker of the daemon is still in an "
                    "earlier request that ran past its deadline: sys_health "
                    "then names a busy worker; repeat the call when it is "
                    "free. Or, on a guest with the driver, a session holds "
                    "the lock of a whole disk: the daemon holds locks of "
                    "volumes or locks of disks, not both at a time."
                ),
                proto.E_UNSUPPORTED: (
                    "The daemon offers level 1 on Windows 98 SE only, the only "
                    "system on which sector writes under it were tested. On "
                    "Windows 95 retail the lock levels can deadlock "
                    "(KB Q176905); on the other systems no test was run. "
                    "Level 0 works on a volume that has no open file."
                ),
                proto.E_WIN32: (
                    "Windows refused the lock. With level 0 the usual cause is "
                    "an open file on the volume; on Windows 98 SE level 1 can "
                    "be taken on such a volume. The code is a DOS error code."
                ),
            },
        )

    @server.tool(
        description=(
            "Release the lock that hw_volume_lock took on a logical volume of "
            "the guest. `drive` is the drive letter. A drive that the session "
            "has not locked gives E_BAD_ARGS. Windows 9x only. Needs the write "
            "class sector."
        ),
        annotations=CHANGES,
    )
    async def hw_volume_unlock(drive: str) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            unit = drive_of(drive)
            need_volumes(guest)
            await guest.request(
                proto.HW_VOL_UNLOCK, hwmsg.pack_vol_unlock(unit), changes=True
            )
            return {"drive": chr(ord("A") + unit), "locked": False}

        return await bridge.run(
            "hw_volume_unlock",
            {"drive": drive},
            body,
            changes=True,
            write_class=proto.W_SECTOR,
            hints={
                proto.E_BAD_ARGS: (
                    "The session holds no lock on this drive: none was taken, "
                    "or it ended with an earlier session."
                )
            },
        )
