"""Text and payload helpers: code pages, the `str` field type, a parse cursor.

docs/PROTOCOL.md defines the field types. All integers are little-endian
and unaligned. A `str` field is a u16 byte length followed by that many
bytes, without a terminator.
"""

from __future__ import annotations

import codecs
import struct

_U8 = struct.Struct("<B")
_U16 = struct.Struct("<H")
_U32 = struct.Struct("<I")

STR_MAX = 0xFFFF  # largest byte length a `str` field can carry

# Windows code pages whose Python codec is not named "cp<N>".
_CODEPAGE_CODECS = {
    1200: "utf-16-le",
    1201: "utf-16-be",
    1361: "johab",
    10000: "mac-roman",
    10006: "mac-greek",
    10007: "mac-cyrillic",
    10029: "mac-latin2",
    10079: "mac-iceland",
    10081: "mac-turkish",
    20127: "ascii",
    20866: "koi8-r",
    21866: "koi8-u",
    28591: "iso8859-1",
    28592: "iso8859-2",
    28593: "iso8859-3",
    28594: "iso8859-4",
    28595: "iso8859-5",
    28596: "iso8859-6",
    28597: "iso8859-7",
    28598: "iso8859-8",
    28599: "iso8859-9",
    28605: "iso8859-15",
    65001: "utf-8",
}

# Codec used for a code page that Python cannot decode. It maps every byte
# to the code point of the same number, so no byte is lost.
FALLBACK_CODEC = "latin-1"


class PayloadError(ValueError):
    """A payload is shorter than its layout, or a field does not fit."""


def codec_for_codepage(codepage: int) -> str:
    """Returns the Python codec name of a Windows code page number.

    Raises LookupError when Python has no codec for the code page.
    """
    name = _CODEPAGE_CODECS.get(codepage, f"cp{codepage}")
    try:
        return codecs.lookup(name).name
    except LookupError:
        raise LookupError(f"no Python codec for Windows code page {codepage}") from None


def codec_or_fallback(codepage: int) -> str:
    """Like codec_for_codepage, but returns FALLBACK_CODEC for an unknown one."""
    try:
        return codec_for_codepage(codepage)
    except LookupError:
        return FALLBACK_CODEC


def decode_text(data: bytes, codec: str) -> str:
    """Decodes guest text; bytes that the codec does not define become U+FFFD."""
    return data.decode(codec, errors="replace")


def encode_text(text: str, codec: str) -> bytes:
    """Encodes text for the guest.

    Raises UnicodeEncodeError when the code page lacks one of the characters.
    """
    return text.encode(codec)


def pack_u8(value: int) -> bytes:
    return _U8.pack(value)


def pack_u16(value: int) -> bytes:
    return _U16.pack(value)


def pack_u32(value: int) -> bytes:
    return _U32.pack(value)


def pack_str(data: bytes) -> bytes:
    """Packs the bytes of a `str` field: u16 length, then the bytes."""
    if len(data) > STR_MAX:
        raise PayloadError(f"str field of {len(data)} bytes exceeds {STR_MAX}")
    return _U16.pack(len(data)) + data


def pack_text(text: str, codec: str) -> bytes:
    """Encodes text with the codec and packs it as a `str` field."""
    return pack_str(encode_text(text, codec))


def pack_blob(data: bytes) -> bytes:
    """Packs a `blob` field: u32 length, then the bytes."""
    return _U32.pack(len(data)) + data


class Cursor:
    """Reads the fields of a payload in order.

    Every read raises PayloadError when the payload ends before the field.
    """

    def __init__(self, data: bytes, offset: int = 0) -> None:
        self._data = bytes(data)
        self._pos = offset

    @property
    def offset(self) -> int:
        """Number of bytes read so far."""
        return self._pos

    @property
    def remaining(self) -> int:
        """Number of bytes not read yet."""
        return len(self._data) - self._pos

    def at_end(self) -> bool:
        return self._pos >= len(self._data)

    def take(self, count: int) -> bytes:
        """Returns the next `count` raw bytes."""
        if count < 0 or count > self.remaining:
            raise PayloadError(
                f"payload ends at byte {len(self._data)}: "
                f"{count} bytes needed at offset {self._pos}"
            )
        chunk = self._data[self._pos : self._pos + count]
        self._pos += count
        return chunk

    def rest(self) -> bytes:
        """Returns every byte not read yet."""
        return self.take(self.remaining)

    def u8(self) -> int:
        return self.take(1)[0]

    def u16(self) -> int:
        return _U16.unpack(self.take(2))[0]

    def u32(self) -> int:
        return _U32.unpack(self.take(4))[0]

    def str_bytes(self) -> bytes:
        """Returns the raw bytes of a `str` field."""
        return self.take(self.u16())

    def text(self, codec: str) -> str:
        """Reads a `str` field and decodes it with the codec."""
        return decode_text(self.str_bytes(), codec)

    def blob(self) -> bytes:
        """Returns the bytes of a `blob` field (u32 length, then the bytes)."""
        return self.take(self.u32())

    def i32(self) -> int:
        """Reads a signed 32-bit integer."""
        value = self.u32()
        return value - 0x100000000 if value & 0x80000000 else value

    def expect_end(self) -> None:
        """Raises PayloadError when bytes are left after the last field."""
        if not self.at_end():
            raise PayloadError(
                f"{self.remaining} unexpected bytes after the last field"
            )
