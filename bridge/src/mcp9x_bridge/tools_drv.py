"""Tools that need the driver of the Full profile (MCP9X.VXD on the guest):
hw_physmem_read, hw_physmem_write, hw_kernmem_read, hw_io_seq, hw_disk_info,
hw_disk_read, hw_disk_write, hw_disk_lock and hw_disk_unlock.

A call on a guest whose hello lacks the capability of the tool gets the
status "profile", and nothing is sent. The three memory tools and hw_io_seq
have daemon commands (docs/PROTOCOL.md, "HW (with the driver)"). Phase 4 of
PLAN.md adds those of the disk tools: until then a call on a guest that
reports the capability fails with NO_COMMAND_YET after its arguments were
checked.

Two more calls need the driver: hw_port_read and hw_port_write with
`ring0` true (tools_hw), and sys_reset with the mode 'hard' (tools_sys).
"""

from __future__ import annotations

import base64
import binascii
from typing import Any

from mcp.server.mcpserver import MCPServer

from . import hwmsg, proto
from .hwmsg import MEMORY_MAX
from .runtime import (
    CHANGES,
    DESTRUCTIVE,
    NO_COMMAND_YET,
    READ_ONLY,
    Bridge,
    Guest,
    Refusal,
    ToolFailure,
    in_range,
    number,
)
from .tools_hw import READ_SECTORS_MAX, port_of, sector_bytes

# hw_kernmem_read takes addresses from here up: the arena of the system.
KERNEL_BASE = 0xC0000000
# Largest number of steps of one hw_io_seq call (PLAN.md, 4.2.3).
IO_STEPS_MAX = proto.IO_STEPS_MAX
# Hard disks are numbered from 0; the BIOS numbers them from 0x80.
DISK_MAX = 127
# The driver refuses sectors from 2^28 on (PLAN.md, 4.2.4).
LBA_END = 1 << 28

_FULL = "Needs the Full profile: the driver MCP9X.VXD on the guest."
_STEP_KEYS = {"op", "port", "width", "value"}
_PHYS_READ_HINTS = {
    proto.E_VXD: (
        "487: the range has a page that can belong to a device: one of "
        "A0000h to EFFFFh, or one above 10FFFFh that is not RAM that Windows "
        "knows. Such a page is read only with `device` true. 8: Windows did "
        "not map or lock a page; the call can be repeated. 170: another "
        "program uses the driver at this moment."
    ),
}
_PHYS_WRITE_HINTS = {
    proto.E_VXD: (
        "8: Windows did not map or lock a page; the call can be repeated. "
        "170: another program uses the driver at this moment."
    ),
}
_KERN_READ_HINTS = {
    proto.E_VXD: (
        "998: a page of the range has no memory. 487: a page of the range is "
        "the memory of a device, which this tool does not read. 8: Windows "
        "did not lock a page, or moved it during the read; the call can be "
        "repeated. 170: another program uses the driver at this moment."
    ),
}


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
            # changes: a lost connection does not send the read of a device
            # again.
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
            # changes: a lost connection does not send the list again, because
            # the read of a port can change the state of its device too.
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
            "sectors and whether the BIOS supports the calls that address a "
            "sector by its number (LBA). "
            "`disk` is the number of one hard disk, 0 for the first (the "
            "BIOS drive 80h); without it the result has every hard disk. "
            "A disk here is a whole physical disk, which includes its "
            "partition table, and not a volume on it: the tool takes no "
            "drive letter such as C:. " + _FULL
        ),
        annotations=READ_ONLY,
    )
    async def hw_disk_info(disk: int | None = None) -> dict[str, Any]:
        async def body(_guest: Guest) -> dict[str, Any]:
            if disk is not None:
                disk_of(disk)
            raise ToolFailure(NO_COMMAND_YET)

        return await bridge.run(
            "hw_disk_info", {"disk": disk}, body, caps=proto.CAP_HW_DISK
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
        async def body(_guest: Guest) -> dict[str, Any]:
            disk_of(disk)
            in_range(count, 1, READ_SECTORS_MAX, "count")
            in_range(lba, 0, LBA_END - count, "lba")
            check_encoding(encoding)
            raise ToolFailure(NO_COMMAND_YET)

        arguments = {
            "disk": disk,
            "lba": lba,
            "count": count,
            "encoding": encoding,
            "flush": flush,
        }
        return await bridge.run("hw_disk_read", arguments, body, caps=proto.CAP_HW_DISK)

    @server.tool(
        description=(
            "Write sectors of a whole hard disk of the guest machine, "
            "independently of its partitions: writing to a wrong sector can "
            "destroy the partition table, a volume or the whole disk. `disk` "
            "is the number of the hard disk (0 is the first) and `lba` is the "
            "first sector, counted from the start of the disk. `data` is the "
            "content as hexadecimal text (`encoding` 'hex') or as base64; "
            "spaces and line breaks between the bytes are skipped. The "
            "content must be whole sectors of 512 bytes, at most 2048 "
            "sectors. The session must hold the lock of the disk: call "
            "hw_disk_lock first and hw_disk_unlock afterwards. To write a "
            "sector of a mounted volume, the session must also hold the lock "
            "of that volume. Read the sectors back with hw_disk_read to "
            "verify. " + _FULL + " Needs the write class sector, which is off "
            "by default on the bridge and on the daemon."
        ),
        annotations=DESTRUCTIVE,
    )
    async def hw_disk_write(
        disk: int, lba: int, data: str, encoding: str = "hex"
    ) -> dict[str, Any]:
        async def body(_guest: Guest) -> dict[str, Any]:
            disk_of(disk)
            raw = sector_bytes(data, encoding)
            in_range(lba, 0, LBA_END - len(raw) // hwmsg.SECTOR_SIZE, "lba")
            raise ToolFailure(NO_COMMAND_YET)

        return await bridge.run(
            "hw_disk_write",
            {"disk": disk, "lba": lba, "data": data, "encoding": encoding},
            body,
            changes=True,
            write_class=proto.W_SECTOR,
            caps=proto.CAP_HW_DISK,
        )

    @server.tool(
        description=(
            "Lock a hard disk of the guest machine for hw_disk_write, with "
            "the physical drive lock of Windows 9x. `disk` is the number of "
            "the hard disk (0 is the first). Release the lock with "
            "hw_disk_unlock as soon as the write is done. The daemon releases "
            "it when the session ends. " + _FULL + " Needs the write class sector."
        ),
        annotations=CHANGES,
    )
    async def hw_disk_lock(disk: int) -> dict[str, Any]:
        async def body(_guest: Guest) -> dict[str, Any]:
            disk_of(disk)
            raise ToolFailure(NO_COMMAND_YET)

        return await bridge.run(
            "hw_disk_lock",
            {"disk": disk},
            body,
            changes=True,
            write_class=proto.W_SECTOR,
            caps=proto.CAP_HW_DISK,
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
        async def body(_guest: Guest) -> dict[str, Any]:
            disk_of(disk)
            raise ToolFailure(NO_COMMAND_YET)

        return await bridge.run(
            "hw_disk_unlock",
            {"disk": disk},
            body,
            changes=True,
            write_class=proto.W_SECTOR,
            caps=proto.CAP_HW_DISK,
        )
