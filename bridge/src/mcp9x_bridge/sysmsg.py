"""Payloads of the SYS commands (docs/PROTOCOL.md, section SYS)."""

from __future__ import annotations

import struct
from dataclasses import asdict, dataclass

from . import proto
from .errors import ProtocolError
from .text import Cursor, PayloadError, codec_or_fallback

# ver_min, ver_max, reserved, max_payload, nonce
_HELLO_REQUEST = struct.Struct(f"<BBHI{proto.NONCE_SIZE}s")
# version, platform, os_major, os_minor, os_build, ansi_cp, oem_cp,
# daemon_version, max_payload, max_response, caps, write_classes, reserved, nonce
_HELLO_RESPONSE = struct.Struct(f"<BBBBHHHHIIIII{proto.NONCE_SIZE}s")

HELLO_REQUEST_SIZE = _HELLO_REQUEST.size
HELLO_RESPONSE_SIZE = _HELLO_RESPONSE.size

HEALTH_FIELDS = (
    "uptime_ms",
    "ui_stall_ms",
    "jobs_pending",
    "jobs_abandoned",
    "restarts",
    "flags",
    "sessions",
    "tick",
    "last_exit",
)
HEALTH_SIZE = 4 * len(HEALTH_FIELDS)

SYSINFO_INT_FIELDS = (
    "platform",
    "os_major",
    "os_minor",
    "os_build",
    "ansi_cp",
    "oem_cp",
    "processor_type",
    "processors",
    "mem_total_kb",
    "page_size",
)
SYSINFO_STR_FIELDS = ("csd", "computer", "windows_dir", "system_dir", "exe_path")

PLATFORM_WIN9X = 1
PLATFORM_NT = 2
_PLATFORM_NAMES = {PLATFORM_WIN9X: "Windows 9x", PLATFORM_NT: "Windows NT"}

# (os_minor, os_build) of the Windows 9x releases.
_WIN9X_NAMES = {
    (0, 950): "Windows 95",
    (0, 1111): "Windows 95 OSR2",
    (10, 1998): "Windows 98",
    (10, 2222): "Windows 98 SE",
    (90, 3000): "Windows Me",
}
_WIN9X_FAMILIES = {0: "Windows 95", 10: "Windows 98", 90: "Windows Me"}


def _bit_names(prefix: str) -> dict[int, str]:
    """Maps the bits of one constant table of proto.py to their names."""
    return {
        value: name
        for name, value in vars(proto).items()
        if name.startswith(prefix) and isinstance(value, int)
    }


CAP_NAMES = _bit_names("CAP_")
WRITE_CLASS_NAMES = _bit_names("W_")
HEALTH_FLAG_NAMES = _bit_names("HEALTH_")


def names_of(bitmap: int, table: dict[int, str]) -> list[str]:
    """Returns the names of the set bits; a bit without a name as hex."""
    names = []
    bit = 1
    while bit <= bitmap:
        if bitmap & bit:
            names.append(table.get(bit, f"0x{bit:X}"))
        bit <<= 1
    return names


def os_name(platform: int, os_major: int, os_minor: int, os_build: int) -> str:
    """Returns a readable name of the guest system."""
    if platform == PLATFORM_WIN9X and os_major == 4:
        exact = _WIN9X_NAMES.get((os_minor, os_build))
        if exact is not None:
            return exact
        family = _WIN9X_FAMILIES.get(os_minor)
        if family is not None:
            return f"{family} (build {os_build})"
    family = _PLATFORM_NAMES.get(platform, f"platform {platform}")
    return f"{family} {os_major}.{os_minor} (build {os_build})"


@dataclass(frozen=True)
class SessionInfo:
    """What the daemon reported in the SYS_HELLO response."""

    version: int
    platform: int
    os_major: int
    os_minor: int
    os_build: int
    ansi_cp: int
    oem_cp: int
    daemon_version: int
    max_payload: int
    max_response: int
    caps: int
    write_classes: int

    @property
    def cap_names(self) -> list[str]:
        """The names of the capabilities, for example ["CAP_WIN9X", "CAP_UI"]."""
        return names_of(self.caps, CAP_NAMES)

    @property
    def write_class_names(self) -> list[str]:
        """The names of the write classes enabled on the daemon."""
        return names_of(self.write_classes, WRITE_CLASS_NAMES)

    @property
    def ansi_codec(self) -> str:
        """Python codec of the ANSI code page of the guest."""
        return codec_or_fallback(self.ansi_cp)

    @property
    def oem_codec(self) -> str:
        """Python codec of the OEM code page of the guest."""
        return codec_or_fallback(self.oem_cp)

    @property
    def os_name(self) -> str:
        return os_name(self.platform, self.os_major, self.os_minor, self.os_build)

    @property
    def daemon_version_text(self) -> str:
        """The daemon version as "major.minor"."""
        return f"{self.daemon_version >> 8}.{self.daemon_version & 0xFF}"

    def has_cap(self, cap: int) -> bool:
        return bool(self.caps & cap)

    def as_dict(self) -> dict[str, object]:
        """Returns the fields and the derived names as a JSON-ready dict."""
        data: dict[str, object] = asdict(self)
        data["os_name"] = self.os_name
        data["daemon_version_text"] = self.daemon_version_text
        data["ansi_codec"] = self.ansi_codec
        data["oem_codec"] = self.oem_codec
        data["cap_names"] = self.cap_names
        data["write_class_names"] = self.write_class_names
        return data


def pack_hello_request(
    nonce: bytes,
    max_payload: int = proto.MAX_PAYLOAD,
    ver_min: int = proto.PROTO_VERSION,
    ver_max: int = proto.PROTO_VERSION,
) -> bytes:
    """Builds the payload of the SYS_HELLO request."""
    if len(nonce) != proto.NONCE_SIZE:
        raise ValueError(f"a nonce has {proto.NONCE_SIZE} bytes")
    return _HELLO_REQUEST.pack(ver_min, ver_max, 0, max_payload, nonce)


def parse_hello_response(payload: bytes) -> tuple[SessionInfo, bytes]:
    """Parses the SYS_HELLO response; returns the session data and the server nonce."""
    if len(payload) < HELLO_RESPONSE_SIZE:
        raise ProtocolError(
            f"SYS_HELLO response has {len(payload)} bytes, "
            f"{HELLO_RESPONSE_SIZE} expected"
        )
    (
        version,
        platform,
        os_major,
        os_minor,
        os_build,
        ansi_cp,
        oem_cp,
        daemon_version,
        max_payload,
        max_response,
        caps,
        write_classes,
        _reserved,
        nonce,
    ) = _HELLO_RESPONSE.unpack_from(payload)
    info = SessionInfo(
        version=version,
        platform=platform,
        os_major=os_major,
        os_minor=os_minor,
        os_build=os_build,
        ansi_cp=ansi_cp,
        oem_cp=oem_cp,
        daemon_version=daemon_version,
        max_payload=max_payload,
        max_response=max_response,
        caps=caps,
        write_classes=write_classes,
    )
    return info, nonce


def parse_health(payload: bytes) -> dict[str, object]:
    """Parses the SYS_HEALTH response into a dict of its fields.

    Adds `flag_names`, the names of the set HEALTH_* bits.
    """
    if len(payload) < HEALTH_SIZE:
        raise ProtocolError(
            f"SYS_HEALTH response has {len(payload)} bytes, {HEALTH_SIZE} expected"
        )
    cursor = Cursor(payload)
    values = {name: cursor.u32() for name in HEALTH_FIELDS}
    data: dict[str, object] = dict(values)
    data["flag_names"] = names_of(values["flags"], HEALTH_FLAG_NAMES)
    return data


def parse_sysinfo(payload: bytes, ansi_codec: str) -> dict[str, object]:
    """Parses the SYS_SYSINFO response; the strings are decoded with `ansi_codec`."""
    cursor = Cursor(payload)
    try:
        data: dict[str, object] = {name: cursor.u32() for name in SYSINFO_INT_FIELDS}
        for name in SYSINFO_STR_FIELDS:
            data[name] = cursor.text(ansi_codec)
    except PayloadError as exc:
        raise ProtocolError(f"SYS_SYSINFO response: {exc}") from None
    return data
