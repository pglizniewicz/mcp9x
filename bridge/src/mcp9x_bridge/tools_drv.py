"""Tools that need the driver of the Full profile (MCP9X.VXD on the guest):
hw_physmem_read, hw_physmem_write, hw_kernmem_read, hw_io_seq, hw_disk_info,
hw_disk_read, hw_disk_write, hw_disk_lock and hw_disk_unlock.

A call on a guest whose hello lacks the capability of the tool gets the
status "profile", and nothing is sent. The daemon commands are in
docs/PROTOCOL.md, "HW (with the driver)".

Two more calls need the driver: hw_port_read and hw_port_write with
`ring0` true (tools_hw), and sys_reset with the mode 'hard' (tools_sys).
"""

from __future__ import annotations

import base64
import binascii
from typing import Any

from mcp.server.mcpserver import MCPServer

from . import hwmsg, proto
from .errors import BridgeError, GuestError
from .hwmsg import MEMORY_MAX
from .runtime import (
    CHANGES,
    DESTRUCTIVE,
    READ_ONLY,
    Bridge,
    Guest,
    OutcomeUnknown,
    Refusal,
    explain,
    in_range,
    number,
)
from .tools_hw import READ_SECTORS_MAX, port_of, sector_bytes, sectors_of

# hw_kernmem_read takes addresses from here up: the arena of the system.
KERNEL_BASE = 0xC0000000
# Largest number of steps of one hw_io_seq call (PLAN.md, 4.2.3).
IO_STEPS_MAX = proto.IO_STEPS_MAX
# Hard disks are numbered from 0; the BIOS numbers them from 0x80.
DISK_MAX = 127
# The time for a request that first writes the cached data of every volume.
# Such a write took up to 22.3 s for one volume (PLAN.md 4.2.3).
FLUSH_MS = 60000
# The driver refuses sectors from 2^28 on (PLAN.md, 4.2.4).
LBA_END = 1 << 28

_FULL = "Needs the Full profile: the driver MCP9X.VXD on the guest."
_STEP_KEYS = {"op", "port", "width", "value"}
_STUCK = (
    "Error 31 means that Windows did not remove a mapping of the driver. The "
    "memory tools then fail until the driver is loaded again."
)
_PHYS_READ_HINTS = {
    proto.E_VXD: (
        "Error 487 means that the range has a page that can be device "
        "memory (A0000h to EFFFFh, or above 10FFFFh when Windows does not "
        "know the page as RAM). Such a page is read only with `device` true. "
        "Error 8 means that Windows did not map or lock a page; the call can "
        "be repeated. Error 170 means that another program uses the driver at "
        "this moment. " + _STUCK
    ),
}
_PHYS_WRITE_HINTS = {
    proto.E_VXD: (
        "Error 8 means that Windows did not map or lock a page; the call can "
        "be repeated. Error 170 means that another program uses the driver at "
        "this moment. " + _STUCK
    ),
}
_KERN_READ_HINTS = {
    proto.E_VXD: (
        "Error 998 means that a page of the range has no memory. Error 487 "
        "means that a page of the range is the memory of a device, which this "
        "tool does not read. Error 8 means that Windows did not lock a page, "
        "or moved it during the read; the call can be repeated. Error 170 "
        "means that another program uses the driver at this moment. " + _STUCK
    ),
}
_DISK_HINTS = {
    proto.E_VXD: (
        "Error 20 means that the guest has no hard disk with this number. "
        "Error 27 means that a sector is past the end of the disk. Error 50 "
        "means that the disk has no size that the driver can use, that its "
        "sectors do not have 512 bytes, or that the driver could not confirm "
        "that the BIOS returns the right sectors after the geometry of the "
        "disk. Error 30 means that the BIOS read "
        "fewer sectors than the driver asked for. Error 8 means that Windows "
        "had no memory for the call; the call can be repeated. Error 170 "
        "means that another program reads a disk through the driver at this "
        "moment."
    ),
    proto.E_WIN32: (
        "Windows did not write the cached data of a volume to the disk. Error "
        "40 means that a program has locked the volume at level 0."
    ),
}


_DISK_WRITE_HINTS = {
    proto.E_VXD: (
        "Error 158 means that the driver refused a part of the request, "
        "and that part was not written. Either Windows does not have the "
        "daemon as the owner of the lock of the disk, or, for a disk on "
        "which Windows had no drive, Windows now has one or did not answer "
        "for every drive letter. "
        "Release the lock with hw_disk_unlock and take it again. Error 29 "
        "means that the BIOS wrote fewer sectors than the driver asked for. "
        "Error 27 means that a sector is past the end of the disk, and error "
        "20 that the guest has no hard disk with this number. Error 50 means "
        "that the disk has no size that the driver can use, or that the "
        "driver could not confirm that the BIOS addresses the right sectors "
        "after the geometry of the disk. Error 170 means that another "
        "program uses a disk through the driver at this moment. After any "
        "error read the sectors back with hw_disk_read."
    ),
    proto.E_DENIED: (
        "The session holds no lock on the disk, or the write class sector is "
        "off on the daemon. Call hw_disk_lock for the disk first; a lock "
        "that an earlier session took ended with that session."
    ),
}
_DISK_LOCK_HINTS = {
    proto.E_VXD: (
        "The daemon asks the driver for the disk before it takes the lock; "
        "no lock was taken. Error 20 means that the guest has no hard disk "
        "with this number. Error 50 means that the disk has no size that the "
        "driver can use, or that its sectors do not have 512 bytes. Error 170 "
        "means that another program uses a disk through the driver at this "
        "moment; the call can be repeated."
    ),
    proto.E_WIN32: (
        "Windows refused the lock of the disk. It returns error 5 while a "
        "program has a file open on a volume of the disk, which is always "
        "the case for the disk that Windows runs from, and while another "
        "program holds the lock of the disk. The disk that Windows runs "
        "from can therefore not be locked, and hw_disk_write cannot write "
        "it while Windows runs. For another disk, close the programs that "
        "use its volumes and call the tool again."
    ),
    proto.E_BUSY: (
        "The daemon holds locks of volumes or locks of disks, not both at a "
        "time. Either this disk is "
        "locked already, by this session or by an earlier one whose unlock "
        "call Windows has refused so far (the log of the daemon has 'an "
        "unlock call failed'), or a session holds the lock of a volume. "
        "Release that lock first."
    ),
}
_DISK_UNLOCK_HINTS = {
    proto.E_BAD_ARGS: "The session holds no lock on this disk.",
    proto.E_WIN32: (
        "Windows refused an unlock call. The lock stays recorded for the "
        "session: call the tool again. The unlock is two calls; when the "
        "first of them succeeded, hw_disk_write returns E_DENIED until the "
        "disk is unlocked and locked again. The daemon also makes the call "
        "again when the session ends."
    ),
}
# Bytes of an HW_DISK_WRITE request before the data: disk, sector and the
# length of the blob.
_DISK_WRITE_HEAD = 9
# The statuses with which the daemon refuses an HW_DISK_WRITE request before
# it passes the first part to the driver.
_DISK_WRITE_REFUSED = (
    proto.E_BAD_ARGS,
    proto.E_DENIED,
    proto.E_UNSUPPORTED,
    proto.E_BUSY,
)


# The error of the driver for a sector past the end of the disk.
_PAST_THE_END = 27


def disk_written_note(lba: int, done: int, part: int, exc: BridgeError) -> str:
    """What a hw_disk_write call had written when a request failed.

    `done` sectors from `lba` on were written by the requests before; the
    request that failed held the next `part` sectors.
    """
    failed = lba + done
    before = (
        f"{done} sectors from sector {lba} on were written (sectors {lba} to "
        f"{failed - 1}) before "
        if done
        else "No sector was written before "
    )
    if isinstance(exc, OutcomeUnknown):
        return before + (
            f"the request that got no answer, which held the {part} sectors "
            f"from sector {failed} on: whether those were written is unknown. "
            "No sector behind those was written. The lock of the disk ended "
            "with the session: take it again with hw_disk_lock, then read "
            "the sectors back with hw_disk_read."
        )
    if isinstance(exc, GuestError):
        text = before + (
            f"the request that failed, which held the {part} sectors from "
            f"sector {failed} on. "
        )
        if exc.status in _DISK_WRITE_REFUSED:
            return text + "The daemon refused it, and it wrote none of them."
        if exc.status != proto.E_VXD or len(exc.payload) < 8:
            return text + (
                "With this status the daemon does not report how many of "
                "them were written: a request that runs past its deadline "
                "is answered while the driver may still write. Read the "
                "sectors back with hw_disk_read. No sector behind those was "
                "written."
            )
        inside = int.from_bytes(exc.payload[4:8], "little")
        if exc.code == _PAST_THE_END and inside == 0:
            return text + (
                "The request goes past the size of the disk that hw_disk_info "
                "reports. The daemon compares the whole request with that "
                "size before it writes, and it wrote none of these sectors."
            )
        if inside == 0:
            # The daemon asks the driver for the size of the disk before
            # the first part, and the response of the daemon does not show
            # which of the two calls failed.
            first = min(part, hwmsg.DISK_PART)
            if first == 1:
                those, maybe = f"the sector {failed}", "that sector"
            else:
                those = f"the first {first} sectors from {failed} on"
                maybe = "some of those sectors"
            return text + (
                "The daemon counts none of them as written. The call of the "
                "driver that failed was either the one that asks for the "
                "size of the disk, which the daemon makes before it writes, "
                f"or the first write call, for {those}. If it was the write "
                "call and the driver passed it to the BIOS, the BIOS may "
                f"have written {maybe}. No sector behind those of this "
                "request was written."
            )
        return text + (
            f"The driver writes at most {hwmsg.DISK_PART} sectors in one call "
            f"of the BIOS: of this request the first {inside} sectors were "
            f"written, the call for the sectors from {failed + inside} on "
            f"failed, and the BIOS may have written some of the at most "
            f"{hwmsg.DISK_PART} sectors of that call. No sector behind those "
            "was written."
        )
    return before + (
        f"this failure. The request for the {part} sectors from sector "
        f"{failed} on was not sent, and no sector behind those was written. "
        "A lock of the disk ends with its session: take it again with "
        "hw_disk_lock before you write the rest."
    )


def bios_note(error: GuestError) -> None:
    """Adds the status of interrupt 13h to an error that contains one."""
    code = error.code or 0
    if error.status == proto.E_VXD and code & ~0xFF == proto.DISK_BIOS_ERROR:
        error.add_note(
            f"This code has the status {code & 0xFF:02X}h, which the BIOS "
            f"interface (Int 13h) returned for the disk."
        )


def check_encoding(encoding: str) -> None:
    if encoding not in ("hex", "base64"):
        raise Refusal("encoding must be 'hex' or 'base64'.")


def memory_range(address: int | str, length: int, low: int = 0) -> int:
    """Checks an address and a length of a memory call; returns the address."""
    start = in_range(number(address, "address"), low, 0xFFFFFFFF, "address")
    in_range(length, 1, MEMORY_MAX, "length")
    if start + length > 0x100000000:
        raise Refusal(
            f"address and length reach past 0xFFFFFFFF: 0x{start:X} + {length}."
        )
    return start


def memory_bytes(data: str, encoding: str) -> bytes:
    """Decodes the data of hw_physmem_write.

    Spaces and line breaks are skipped: in hexadecimal text between the
    bytes, in base64 anywhere.
    """
    check_encoding(encoding)
    try:
        if encoding == "hex":
            raw = bytes.fromhex(data)
        else:
            raw = base64.b64decode("".join(data.split()), validate=True)
    except (ValueError, binascii.Error):
        raise Refusal(f"data is not valid {encoding} text.") from None
    if not raw:
        raise Refusal("data is empty.")
    if len(raw) > MEMORY_MAX:
        raise Refusal(f"data has more than {MEMORY_MAX} bytes.")
    return raw


def memory_result(address: int, data: bytes, encoding: str) -> dict[str, Any]:
    """The result of a tool that has read memory."""
    text = data.hex() if encoding == "hex" else base64.b64encode(data).decode("ascii")
    return {
        "address": f"0x{address:08X}",
        "bytes": len(data),
        "encoding": encoding,
        encoding: text,
    }


def disk_entry(disk: int, info: hwmsg.DiskInfo) -> dict[str, Any]:
    """The entry of one hard disk in the result of hw_disk_info."""
    geometry = None
    if info.per_track:
        geometry = {
            "cylinders": info.cylinders,
            "heads": info.heads,
            "sectors_per_track": info.per_track,
        }
    return {
        "disk": disk,
        "sectors": info.sectors,
        "bytes": info.sectors * hwmsg.SECTOR_SIZE,
        "lba": info.extended,
        "geometry": geometry,
    }


def has_out_step(steps: object) -> bool:
    """True when a list of hw_io_seq steps names a write.

    The returned value decides the write class of the call before the
    steps are checked, so the function accepts any input.
    """
    if not isinstance(steps, list):
        return False
    return any(isinstance(step, dict) and step.get("op") == "out" for step in steps)


def io_steps(steps: list[dict[str, Any]]) -> list[tuple[str, int, int, int]]:
    """Checks the steps of hw_io_seq.

    Returns one tuple (op, port, width, value) for each step; the value of
    an 'in' step is 0.
    """
    if not 1 <= len(steps) <= IO_STEPS_MAX:
        raise Refusal(f"steps must be a list of 1 to {IO_STEPS_MAX} steps.")
    checked = []
    for index, step in enumerate(steps):
        what = f"step {index}"
        if not isinstance(step, dict):
            raise Refusal(f"{what} must be an object with op, port, width and value.")
        unknown = sorted(set(step) - _STEP_KEYS)
        if unknown:
            raise Refusal(f"{what} has the unknown key {unknown[0]!r}.")
        op = step.get("op")
        if op not in ("in", "out"):
            raise Refusal(f"op of {what} must be 'in' or 'out'.")
        if "port" not in step:
            raise Refusal(f"{what} has no port.")
        width = step.get("width", 1)
        if isinstance(width, bool) or not isinstance(width, int):
            raise Refusal(f"width of {what} must be 1, 2 or 4 (bytes).")
        port = port_of(step["port"], width)
        value = 0
        if op == "out":
            if "value" not in step:
                raise Refusal(f"{what} is an 'out' and has no value.")
            value = in_range(
                number(step["value"], f"value of {what}"),
                0,
                (1 << (8 * width)) - 1,
                f"value of {what}",
            )
        elif "value" in step:
            raise Refusal(f"{what} is an 'in' and has a value.")
        checked.append((op, port, width, value))
    return checked


def step_result(step: tuple[str, int, int, int], value: int) -> dict[str, Any]:
    """One entry of the result of hw_io_seq."""
    op, port, width, written = step
    if op == "out":
        value = written
    return {
        "op": op,
        "port": port,
        "width": width,
        "value": value,
        "hex": f"0x{value:0{2 * width}X}",
    }


def disk_of(disk: int) -> int:
    """Checks the number of a hard disk."""
    return in_range(disk, 0, DISK_MAX, "disk")


def locked_disk_of(disk: int) -> int:
    """Checks the number of a disk for the tools that need its lock: Windows
    keeps the owner of a lock for the first disks only."""
    return in_range(disk, 0, proto.DISK_LOCKS - 1, "disk")


def disk_result(number: int, locked: bool) -> dict[str, Any]:
    return {"disk": number, "locked": locked}


def register(server: MCPServer, bridge: Bridge) -> None:
    """Adds the tools of the Full profile to the server."""

    @server.tool(
        description=(
            "Read memory of the guest machine by its physical address, "
            "without the page tables of Windows: RAM, the ROMs and the memory "
            "of devices, such as the video buffer. `address` is the physical "
            "address (a number, or text such as '0xF0000') and `length` is "
            "the number of bytes, at most 65536. With `encoding` 'hex' the "
            "result is hexadecimal text, and with 'base64' it is base64 text. "
            "The tool reads device memory only when `device` is true, because "
            "reading a device register can change the state of the device. "
            "The addresses 0xA0000 to 0xEFFFF, with the video buffer and the "
            "video BIOS, always count as device memory. The tool reads the pages of one call one after "
            "another, so memory that Windows uses can change while the call "
            "runs. " + _FULL
        ),
        annotations=READ_ONLY,
    )
    async def hw_physmem_read(
        address: int | str,
        length: int = 256,
        device: bool = False,
        encoding: str = "hex",
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            start = memory_range(address, length)
            check_encoding(encoding)
            # changes: the bridge does not send the read of a device again
            # after a lost connection.
            answer = await guest.request(
                proto.HW_PHYS_READ,
                hwmsg.pack_phys_read(start, length, device),
                changes=device,
            )
            return memory_result(start, hwmsg.parse_memory(answer, length), encoding)

        arguments = {
            "address": address,
            "length": length,
            "device": device,
            "encoding": encoding,
        }
        return await bridge.run(
            "hw_physmem_read",
            arguments,
            body,
            caps=proto.CAP_HW_PHYSMEM,
            hints=_PHYS_READ_HINTS,
        )

    @server.tool(
        description=(
            "Write bytes to memory of the guest machine by its physical "
            "address, without the page tables of Windows. `address` is the "
            "physical address (a number, or text such as '0xB8000'). `data` "
            "holds at most 65536 bytes as hexadecimal text (`encoding` 'hex') "
            "or as base64; spaces and line breaks between the bytes are "
            "skipped. A write to memory that Windows or a program uses can "
            "stop the guest at once or damage its data. " + _FULL + " Needs "
            "the write class physmem, which is off by default on the bridge "
            "and on the daemon."
        ),
        annotations=DESTRUCTIVE,
    )
    async def hw_physmem_write(
        address: int | str, data: str, encoding: str = "hex"
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            raw = memory_bytes(data, encoding)
            start = memory_range(address, len(raw))
            step = min(
                hwmsg.MEMORY_WRITE_MAX,
                guest.session.max_payload - hwmsg.MEMORY_WRITE_HEAD,
            )
            for offset in range(0, len(raw), step):
                part = raw[offset : offset + step]
                await guest.request(
                    proto.HW_PHYS_WRITE,
                    hwmsg.pack_phys_write(start + offset, part),
                    changes=True,
                )
            return {"address": f"0x{start:08X}", "bytes": len(raw), "ok": True}

        return await bridge.run(
            "hw_physmem_write",
            {"address": address, "data": data, "encoding": encoding},
            body,
            changes=True,
            write_class=proto.W_PHYSMEM,
            caps=proto.CAP_HW_PHYSMEM,
            hints=_PHYS_WRITE_HINTS,
        )

    @server.tool(
        description=(
            "Read memory at a linear address of the kernel of Windows 9x: the "
            "code and the data of VMM and of the virtual device drivers, at "
            "0xC0000000 and above. `address` is the linear address (a number, "
            "or text such as '0xC0001000') and `length` is the number of "
            "bytes, at most 65536. With `encoding` 'hex' the result is "
            "hexadecimal text, and with 'base64' it is base64 text. A range "
            "that is not valid is refused. The tool reads the address space "
            "of the system in Ring 0. It does not read the private address "
            "space of a Win32 process. " + _FULL
        ),
        annotations=READ_ONLY,
    )
    async def hw_kernmem_read(
        address: int | str, length: int = 256, encoding: str = "hex"
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            start = memory_range(address, length, KERNEL_BASE)
            check_encoding(encoding)
            answer = await guest.request(
                proto.HW_KERN_READ, hwmsg.pack_kern_read(start, length)
            )
            return memory_result(start, hwmsg.parse_memory(answer, length), encoding)

        return await bridge.run(
            "hw_kernmem_read",
            {"address": address, "length": length, "encoding": encoding},
            body,
            caps=proto.CAP_HW_PHYSMEM,
            hints=_KERN_READ_HINTS,
        )

    @server.tool(
        description=(
            "Run a list of port reads and writes in the driver, in Ring 0 and "
            "with interrupts off: no interrupt handler and no other thread "
            "runs between two steps, and no driver of Windows traps the "
            "ports, so every step reaches the device itself. Use it for "
            "registers that are reached through an index port and a data "
            "port, which a driver of Windows may use at the same time: CMOS "
            "(0x70 and 0x71), PCI configuration (0xCF8 and 0xCFC), VGA. "
            "`steps` has at most 64 steps. Each step is an "
            "object with `op` ('in' or 'out'), `port` (0 to 65535: a number, "
            "or text such as '0x70'), `width` (1, 2 or 4 bytes; 1 when left "
            "out) and, for an 'out', `value`. The result has one entry for "
            "each step; the entry of an 'in' step has the value that was "
            "read. When the list writes 0xCF8 or an index port of the VGA "
            "and also uses the data port of that index port, the driver "
            "writes the former index back at the end. A wrong write can "
            "stop a device or the whole guest. " + _FULL + " Needs the write "
            "class port for a list with an 'out' step; that class is off by "
            "default on the bridge and on the daemon."
        ),
        annotations=DESTRUCTIVE,
    )
    async def hw_io_seq(steps: list[dict[str, Any]]) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            checked = io_steps(steps)
            # changes: the bridge does not send the list again after a lost
            # connection, because the read of a port can change the state of
            # its device too.
            answer = await guest.request(
                proto.HW_IO_SEQ, hwmsg.pack_io_seq(checked), changes=True
            )
            values = hwmsg.parse_io_seq(answer, len(checked))
            return {
                "steps": [step_result(*s) for s in zip(checked, values, strict=True)]
            }

        writes = has_out_step(steps)
        return await bridge.run(
            "hw_io_seq",
            {"steps": steps},
            body,
            changes=writes,
            write_class=proto.W_PORT if writes else 0,
            caps=proto.CAP_HW_IO_SEQ,
        )

    @server.tool(
        description=(
            "Describe the hard disks of the guest machine as its BIOS "
            "interface (Int 13h) reports them: the geometry, the number of "
            "sectors, and whether that number comes from the BIOS function "
            "for large disks (`lba`). "
            "`disk` is the number of one hard disk, 0 for the first (the "
            "BIOS drive 80h); without it the result has every hard disk. "
            "A disk here is a whole physical disk, which includes its "
            "partition table, and not a volume on it: the tool takes no "
            "drive letter such as C:. " + _FULL
        ),
        annotations=READ_ONLY,
    )
    async def hw_disk_info(disk: int | None = None) -> dict[str, Any]:
        async def ask(guest: Guest, number: int) -> hwmsg.DiskInfo:
            request = hwmsg.pack_disk_info(number)
            try:
                return hwmsg.parse_disk_info(
                    await guest.request(proto.HW_DISK_INFO, request)
                )
            except GuestError as error:
                bios_note(error)
                raise

        async def body(guest: Guest) -> dict[str, Any]:
            if disk is not None:
                info = await ask(guest, disk_of(disk))
                return {"hard_disks": info.disks, "disks": [disk_entry(disk, info)]}
            found: list[dict[str, Any]] = []
            total = 0
            failed: GuestError | None = None
            # The answer for each disk has the number of the disks. When the
            # request for the first disk fails, the response for the second
            # disk can still give the number.
            while len(found) < min(total or 2, DISK_MAX + 1):
                number = len(found)
                try:
                    info = await ask(guest, number)
                except GuestError as error:
                    if error.status != proto.E_VXD:
                        raise
                    # The other disks are still of use to the caller.
                    failed = failed or error
                    text = " ".join(
                        (
                            explain(error, _DISK_HINTS),
                            *getattr(error, "__notes__", ()),
                        )
                    )
                    found.append({"disk": number, "error": text})
                else:
                    total = info.disks
                    found.append(disk_entry(number, info))
            if not total and failed is not None:
                raise failed
            return {"hard_disks": total, "disks": found}

        return await bridge.run(
            "hw_disk_info",
            {"disk": disk},
            body,
            caps=proto.CAP_HW_DISK,
            hints=_DISK_HINTS,
        )

    @server.tool(
        description=(
            "Read sectors of a whole hard disk of the guest machine, "
            "independently of its partitions: the partition table in sector "
            "0, boot code, and space outside every partition. `disk` is the "
            "number of the hard disk (0 is the first), `lba` is the first "
            "sector, counted from the start of the disk, and `count` is the "
            "number of sectors of 512 bytes, at most 2048. With `encoding` "
            "'hex' the result is hexadecimal text, and with 'base64' it is "
            "base64 text. Windows holds data that was written to a mounted "
            "volume in memory for a while, so a sector on the disk can still "
            "have its previous content. With `flush` true the tool first asks "
            "Windows to write that data to the volumes. The sectors are "
            "those of a physical disk (0 is the BIOS drive 80h) and not of a "
            "volume, and the tool takes no drive letter such as C:. " + _FULL
        ),
        annotations=READ_ONLY,
    )
    async def hw_disk_read(
        disk: int,
        lba: int,
        count: int = 1,
        encoding: str = "hex",
        flush: bool = False,
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            disk_of(disk)
            in_range(count, 1, READ_SECTORS_MAX, "count")
            in_range(lba, 0, LBA_END - count, "lba")
            check_encoding(encoding)
            data = bytearray()
            for done in range(0, count, hwmsg.SECTORS_MAX):
                part = min(count - done, hwmsg.SECTORS_MAX)
                request = hwmsg.pack_disk_read(
                    disk, lba + done, part, flush and done == 0
                )
                try:
                    answer = await guest.request(
                        proto.HW_DISK_READ,
                        request,
                        timeout_ms=FLUSH_MS if flush and done == 0 else None,
                    )
                except GuestError as error:
                    bios_note(error)
                    raise
                data += sectors_of(answer, part)
            text = (
                data.hex()
                if encoding == "hex"
                else base64.b64encode(data).decode("ascii")
            )
            return {
                "disk": disk,
                "lba": lba,
                "count": count,
                "bytes": len(data),
                "encoding": encoding,
                encoding: text,
            }

        arguments = {
            "disk": disk,
            "lba": lba,
            "count": count,
            "encoding": encoding,
            "flush": flush,
        }
        return await bridge.run(
            "hw_disk_read",
            arguments,
            body,
            caps=proto.CAP_HW_DISK,
            hints=_DISK_HINTS,
        )

    @server.tool(
        description=(
            "Write sectors of a whole hard disk of the guest machine, "
            "independently of its partitions: writing to a wrong sector can "
            "destroy the partition table, a volume or the whole disk. `disk` "
            "is the number of the hard disk, 0 (the first) to 7, and `lba` is "
            "the first sector, counted from the start of the disk. `data` is the "
            "content as hexadecimal text (`encoding` 'hex') or as base64; "
            "spaces and line breaks between the bytes are skipped. The "
            "content must be whole sectors of 512 bytes, at most 2048 "
            "sectors. The session must hold the lock of the disk: call "
            "hw_disk_lock first and hw_disk_unlock afterwards. That lock "
            "covers every sector of the disk, those of its volumes included. "
            "A disk on which Windows has no drive, such as one without a "
            "partition table, needs the same two calls. "
            "Windows gives no lock for a disk with an open file, so the disk "
            "that Windows runs from cannot be written with this tool. If a "
            "call goes past the size of the disk that hw_disk_info reports, "
            "no sector of the call is written. "
            "Read the sectors back with hw_disk_read to verify. " + _FULL + " "
            "Needs the write class sector, which is off by default on the "
            "bridge and on the daemon."
        ),
        annotations=DESTRUCTIVE,
    )
    async def hw_disk_write(
        disk: int, lba: int, data: str, encoding: str = "hex"
    ) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            number = locked_disk_of(disk)
            raw = sector_bytes(data, encoding)
            count = len(raw) // hwmsg.SECTOR_SIZE
            in_range(lba, 0, LBA_END - count, "lba")
            # A call can be several requests, and the daemon compares one
            # request with the size of the disk. The bridge asks for the
            # size and sends no request of a call that goes past it.
            size = hwmsg.parse_disk_info(
                await guest.request(proto.HW_DISK_INFO, hwmsg.pack_disk_info(number))
            ).sectors
            if lba + count > size:
                raise Refusal(
                    f"the {count} sectors from sector {lba} on go past the end "
                    f"of disk {number}, which has {size} sectors (0 to "
                    f"{size - 1}); no sector was written"
                )
            # One request holds at most 64 sectors and has to fit a frame.
            room = (guest.max_payload - _DISK_WRITE_HEAD) // hwmsg.SECTOR_SIZE
            step = max(1, min(hwmsg.SECTORS_MAX, room))
            done = 0
            while done < count:
                part = raw[done * hwmsg.SECTOR_SIZE : (done + step) * hwmsg.SECTOR_SIZE]
                sectors = len(part) // hwmsg.SECTOR_SIZE
                try:
                    await guest.request(
                        proto.HW_DISK_WRITE,
                        hwmsg.pack_disk_write(number, lba + done, part),
                        changes=True,
                    )
                except BridgeError as exc:
                    if isinstance(exc, GuestError):
                        bios_note(exc)
                    exc.add_note(disk_written_note(lba, done, sectors, exc))
                    raise
                done += sectors
            return {
                "disk": number,
                "lba": lba,
                "sectors_written": done,
                "bytes_written": done * hwmsg.SECTOR_SIZE,
                "ok": True,
            }

        return await bridge.run(
            "hw_disk_write",
            {"disk": disk, "lba": lba, "data": data, "encoding": encoding},
            body,
            changes=True,
            write_class=proto.W_SECTOR,
            caps=proto.CAP_HW_DISK,
            hints=_DISK_WRITE_HINTS,
        )

    @server.tool(
        description=(
            "Lock a hard disk of the guest machine for hw_disk_write. `disk` "
            "is the number of the hard disk, 0 (the first) to 7: Windows "
            "reports the owner of a lock of a physical drive only for its "
            "first eight hard disks, and the driver writes a disk with "
            "volumes only for that owner. The lock is the "
            "physical drive lock of Windows 9x at level 0, taken as for "
            "formatting. It covers every volume of the disk. Windows refuses "
            "it while a file is open on one of these volumes, so the disk "
            "that Windows runs from cannot be locked. While the session holds "
            "the lock, no program of the guest can open a file on these "
            "volumes, and the daemon cannot either. After the lock has ended, "
            "a program that reads a file gets what the disk holds, the "
            "written sectors included. "
            "On a disk on which Windows has no drive there is nothing to "
            "lock: the call succeeds, and the driver writes to such a disk "
            "because Windows has no drive on it. "
            "Release the lock with hw_disk_unlock as soon as the writes are "
            "done; the daemon releases it when the session ends. " + _FULL + " "
            "Needs the write class sector."
        ),
        annotations=CHANGES,
    )
    async def hw_disk_lock(disk: int) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            number = locked_disk_of(disk)
            await guest.request(
                proto.HW_DISK_LOCK, hwmsg.pack_disk_lock(number), changes=True
            )
            return disk_result(number, True)

        return await bridge.run(
            "hw_disk_lock",
            {"disk": disk},
            body,
            changes=True,
            write_class=proto.W_SECTOR,
            caps=proto.CAP_HW_DISK,
            hints=_DISK_LOCK_HINTS,
        )

    @server.tool(
        description=(
            "Release the lock that hw_disk_lock took on a hard disk of the "
            "guest machine. `disk` is the number of the hard disk (0 is the "
            "first). " + _FULL + " Needs the write class sector."
        ),
        annotations=CHANGES,
    )
    async def hw_disk_unlock(disk: int) -> dict[str, Any]:
        async def body(guest: Guest) -> dict[str, Any]:
            number = locked_disk_of(disk)
            await guest.request(
                proto.HW_DISK_UNLOCK, hwmsg.pack_disk_lock(number), changes=True
            )
            return disk_result(number, False)

        return await bridge.run(
            "hw_disk_unlock",
            {"disk": disk},
            body,
            changes=True,
            write_class=proto.W_SECTOR,
            caps=proto.CAP_HW_DISK,
            hints=_DISK_UNLOCK_HINTS,
        )
