from __future__ import annotations

from dataclasses import dataclass

from app.api.errors import ErrorCode


class TextDecodingError(ValueError):
    def __init__(
        self,
        message: str,
        *,
        details: dict[str, object] | None = None,
        code: ErrorCode = ErrorCode.INVALID_TEXT_ENCODING,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.details = details or {}


class TextEncodingUncertainError(TextDecodingError):
    def __init__(
        self,
        message: str,
        *,
        details: dict[str, object] | None = None,
    ) -> None:
        super().__init__(
            message,
            details=details,
            code=ErrorCode.TEXT_ENCODING_UNCERTAIN,
        )


@dataclass(frozen=True, slots=True)
class DecodedText:
    text: str
    encoding: str
    confidence: float
    has_bom: bool
    requires_confirmation: bool
    warnings: tuple[str, ...] = ()


_BOMS: tuple[tuple[bytes, str], ...] = (
    (b"\xef\xbb\xbf", "utf-8-sig"),
    (b"\xff\xfe", "utf-16-le"),
    (b"\xfe\xff", "utf-16-be"),
)


def decode_text(data: bytes) -> DecodedText:
    """Decode supported text bytes without replacement characters.

    UTF-8 is preferred after a BOM. GB18030 is accepted only when strict UTF-8
    decoding fails and its decoded characters pass the control-character gate.
    """

    for marker, encoding in _BOMS:
        if data.startswith(marker):
            text = _strict_decode(data[len(marker) :], encoding)
            _ensure_no_disallowed_controls(text, encoding)
            return DecodedText(
                text=text,
                encoding=encoding,
                confidence=1.0,
                has_bom=True,
                requires_confirmation=False,
            )

    utf8_error: UnicodeDecodeError | None = None
    try:
        text = data.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        utf8_error = exc
    else:
        _ensure_no_disallowed_controls(text, "utf-8")
        return DecodedText(
            text=text,
            encoding="utf-8",
            confidence=1.0 if not data else 0.99,
            has_bom=False,
            requires_confirmation=False,
        )

    try:
        text = data.decode("gb18030", errors="strict")
    except UnicodeDecodeError as exc:
        raise TextDecodingError(
            "文件无法按受支持编码严格解码",
            details={
                "candidate_encodings": ["utf-8", "gb18030"],
                "utf8_error": utf8_error.reason,
                "gb18030_error": exc.reason,
            },
        ) from exc

    _ensure_no_disallowed_controls(text, "gb18030")
    return DecodedText(
        text=text,
        encoding="gb18030",
        confidence=0.75,
        has_bom=False,
        requires_confirmation=False,
        warnings=("gb18030_fallback",),
    )


def _strict_decode(data: bytes, encoding: str) -> str:
    try:
        return data.decode(encoding, errors="strict")
    except UnicodeDecodeError as exc:
        raise TextDecodingError(
            "文件无法按检测到的编码严格解码",
            details={
                "candidate_encoding": encoding,
                "error": exc.reason,
            },
        ) from exc


def _ensure_no_disallowed_controls(text: str, encoding: str) -> None:
    if any(ord(char) < 32 and char not in "\t\n\r" for char in text):
        raise TextEncodingUncertainError(
            "文本包含异常控制字符，需要用户确认编码",
            details={"candidate_encoding": encoding},
        )
