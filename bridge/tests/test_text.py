"""Code pages, the `str` field type and the payload cursor."""

from __future__ import annotations

import struct

import pytest
from mcp9x_bridge import text


@pytest.mark.parametrize(
    ("codepage", "codec"),
    [
        (437, "cp437"),
        (850, "cp850"),
        (852, "cp852"),
        (866, "cp866"),
        (874, "cp874"),
        (932, "cp932"),
        (936, "gbk"),
        (949, "cp949"),
        (950, "cp950"),
        (1250, "cp1250"),
        (1251, "cp1251"),
        (1252, "cp1252"),
        (1253, "cp1253"),
        (1254, "cp1254"),
        (1255, "cp1255"),
        (1256, "cp1256"),
        (1257, "cp1257"),
        (1258, "cp1258"),
        (1200, "utf-16-le"),
        (20127, "ascii"),
        (20866, "koi8-r"),
        (28591, "iso8859-1"),
        (28592, "iso8859-2"),
        (65001, "utf-8"),
    ],
)
def test_codec_for_codepage(codepage: int, codec: str) -> None:
    assert text.codec_for_codepage(codepage) == codec


def test_every_special_codepage_has_a_python_codec() -> None:
    for codepage in text._CODEPAGE_CODECS:
        assert text.codec_for_codepage(codepage)


def test_unknown_codepage_raises_lookup_error() -> None:
    with pytest.raises(LookupError, match="code page 12345"):
        text.codec_for_codepage(12345)


def test_unknown_codepage_falls_back_to_a_lossless_codec() -> None:
    codec = text.codec_or_fallback(12345)
    assert codec == text.FALLBACK_CODEC
    every_byte = bytes(range(256))
    assert text.decode_text(every_byte, codec).encode(codec) == every_byte
    assert text.codec_or_fallback(1250) == "cp1250"


def test_polish_text_in_ansi_and_oem_code_pages() -> None:
    word = "Zażółć gęślą jaźń"
    ansi = text.encode_text(word, text.codec_for_codepage(1250))
    oem = text.encode_text(word, text.codec_for_codepage(852))
    assert ansi != oem
    assert len(ansi) == len(oem) == len(word)
    assert text.decode_text(ansi, "cp1250") == word
    assert text.decode_text(oem, "cp852") == word


def test_japanese_text_in_code_page_932() -> None:
    codec = text.codec_for_codepage(932)
    data = text.encode_text("表示", codec)
    # The trail byte of the first character is 0x5C, the backslash.
    assert data[1] == 0x5C
    assert text.decode_text(data, codec) == "表示"


def test_decode_replaces_bytes_that_the_code_page_lacks() -> None:
    assert text.decode_text(b"a\x81b", "cp1252") == "a\ufffdb"


def test_encode_raises_for_a_character_that_the_code_page_lacks() -> None:
    with pytest.raises(UnicodeEncodeError):
        text.encode_text("ż", "cp1252")


def test_pack_str_is_u16_length_then_bytes() -> None:
    assert text.pack_str(b"") == b"\x00\x00"
    assert text.pack_str(b"abc") == b"\x03\x00abc"
    assert text.pack_text("ż", "cp1250") == b"\x01\x00\xbf"


def test_pack_str_rejects_more_than_65535_bytes() -> None:
    assert len(text.pack_str(bytes(text.STR_MAX))) == text.STR_MAX + 2
    with pytest.raises(text.PayloadError, match="exceeds"):
        text.pack_str(bytes(text.STR_MAX + 1))


def test_pack_integers_are_little_endian() -> None:
    assert text.pack_u8(0x12) == b"\x12"
    assert text.pack_u16(0x1234) == b"\x34\x12"
    assert text.pack_u32(0x12345678) == b"\x78\x56\x34\x12"


def test_cursor_reads_fields_in_order() -> None:
    payload = (
        struct.pack("<BHI", 7, 0x1234, 0xDEADBEEF)
        + text.pack_text("Żółw", "cp1250")
        + text.pack_str(b"raw")
        + b"tail"
    )
    cursor = text.Cursor(payload)
    assert cursor.u8() == 7
    assert cursor.u16() == 0x1234
    assert cursor.u32() == 0xDEADBEEF
    assert cursor.offset == 7
    assert cursor.text("cp1250") == "Żółw"
    assert cursor.str_bytes() == b"raw"
    assert cursor.remaining == 4
    assert not cursor.at_end()
    assert cursor.take(2) == b"ta"
    assert cursor.rest() == b"il"
    assert cursor.at_end()
    cursor.expect_end()


def test_cursor_raises_when_the_payload_ends_inside_a_field() -> None:
    with pytest.raises(text.PayloadError, match="4 bytes needed at offset 0"):
        text.Cursor(b"\x01\x02\x03").u32()
    cursor = text.Cursor(b"\x05\x00abc")
    with pytest.raises(text.PayloadError, match="5 bytes needed at offset 2"):
        cursor.str_bytes()
    with pytest.raises(text.PayloadError):
        text.Cursor(b"").u8()


def test_cursor_expect_end_raises_for_leftover_bytes() -> None:
    cursor = text.Cursor(b"\x01\x02")
    cursor.u8()
    with pytest.raises(text.PayloadError, match="1 unexpected"):
        cursor.expect_end()


def test_cursor_take_rejects_a_negative_count() -> None:
    with pytest.raises(text.PayloadError):
        text.Cursor(b"abc").take(-1)
