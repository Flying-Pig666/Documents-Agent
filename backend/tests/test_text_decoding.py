from __future__ import annotations

import pytest
from app.documents.text.decoder import (
    TextDecodingError,
    TextEncodingUncertainError,
    decode_text,
    encode_text,
)


def test_decode_text_prefers_utf8_bom_and_strips_the_marker() -> None:
    decoded = decode_text(b"\xef\xbb\xbfhello")

    assert decoded.text == "hello"
    assert decoded.encoding == "utf-8-sig"
    assert decoded.has_bom is True
    assert decoded.requires_confirmation is False


@pytest.mark.parametrize(
    ("content", "encoding"),
    [
        ("中文文本".encode("utf-16-le"), "utf-16-le"),
        ("中文文本".encode("utf-16-be"), "utf-16-be"),
    ],
)
def test_decode_text_uses_utf16_byte_order_markers(
    content: bytes,
    encoding: str,
) -> None:
    marker = b"\xff\xfe" if encoding == "utf-16-le" else b"\xfe\xff"

    decoded = decode_text(marker + content)

    assert decoded.text == "中文文本"
    assert decoded.encoding == encoding
    assert decoded.has_bom is True


def test_decode_text_falls_back_to_strict_gb18030() -> None:
    decoded = decode_text("编号,姓名\n1,张三\n".encode("gb18030"))

    assert decoded.text == "编号,姓名\n1,张三\n"
    assert decoded.encoding == "gb18030"
    assert decoded.requires_confirmation is False
    assert "gb18030_fallback" in decoded.warnings


def test_decode_text_rejects_invalid_bytes_without_replacement() -> None:
    with pytest.raises(TextDecodingError) as error:
        decode_text(b"valid\xff\xff\xff")

    assert error.value.code == "INVALID_TEXT_ENCODING"
    assert "replace" not in str(error.value).lower()


def test_decode_text_requires_confirmation_for_control_characters() -> None:
    with pytest.raises(TextEncodingUncertainError) as error:
        decode_text("第一行\x00第二行".encode("gb18030"))

    assert error.value.code == "TEXT_ENCODING_UNCERTAIN"
    assert error.value.details["candidate_encoding"] == "gb18030"


def test_encode_text_defaults_to_utf8_without_bom() -> None:
    assert encode_text("中文") == "中文".encode()

