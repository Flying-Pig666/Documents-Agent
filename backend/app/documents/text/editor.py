from __future__ import annotations

from dataclasses import dataclass

from app.documents.text.document import TextDocument, TextLocation, parse_text_document

_NEWLINE_BY_STYLE = {
    "crlf": "\r\n",
    "lf": "\n",
    "cr": "\r",
}


@dataclass(frozen=True, slots=True)
class TextEditResult:
    text: str
    document: TextDocument
    location: TextLocation


@dataclass(frozen=True, slots=True)
class TextConcatenationResult:
    text: str
    newline_style: str
    document: TextDocument


def rewrite_text(
    document: TextDocument,
    start_offset: int,
    end_offset: int,
    replacement: str,
) -> TextEditResult:
    location = document.locate(start_offset, end_offset)
    normalized = normalize_newlines(replacement, document.newline_style)
    text = document.text[:start_offset] + normalized + document.text[end_offset:]
    return TextEditResult(
        text=text,
        document=parse_text_document(text),
        location=location,
    )


def concatenate_text(
    parts: tuple[str, ...],
    *,
    newline_style: str = "lf",
) -> TextConcatenationResult:
    if newline_style not in _NEWLINE_BY_STYLE:
        raise ValueError("newline_style 必须是 crlf、lf 或 cr")
    text = "".join(normalize_newlines(part, newline_style) for part in parts)
    return TextConcatenationResult(
        text=text,
        newline_style=newline_style,
        document=parse_text_document(text),
    )


def normalize_newlines(text: str, newline_style: str) -> str:
    if newline_style == "mixed":
        return text.replace("\r\n", "\n").replace("\r", "\n")
    newline = _NEWLINE_BY_STYLE.get(newline_style, "\n")
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", newline)
