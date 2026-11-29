from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class TextLine:
    number: int
    text: str
    start_offset: int
    end_offset: int
    newline: str


@dataclass(frozen=True, slots=True)
class TextParagraph:
    start_line: int
    end_line: int


@dataclass(frozen=True, slots=True)
class TextLocation:
    text: str
    start_offset: int
    end_offset: int
    start_line: int
    end_line: int


@dataclass(frozen=True, slots=True)
class TextDocument:
    text: str
    newline_style: str
    lines: tuple[TextLine, ...]
    paragraphs: tuple[TextParagraph, ...]

    @property
    def character_count(self) -> int:
        return len(self.text)

    def locate(self, start_offset: int, end_offset: int) -> TextLocation:
        if not 0 <= start_offset <= end_offset <= len(self.text):
            raise ValueError("字符区间超出文本范围")
        start_line = self._line_for_offset(start_offset)
        end_line = self._line_for_offset(
            end_offset if end_offset == start_offset else end_offset - 1,
        )
        return TextLocation(
            text=self.text[start_offset:end_offset],
            start_offset=start_offset,
            end_offset=end_offset,
            start_line=start_line,
            end_line=end_line,
        )

    def _line_for_offset(self, offset: int) -> int:
        if not self.lines:
            return 1
        for line in self.lines:
            if offset <= line.end_offset:
                return line.number
        return self.lines[-1].number


_NEWLINE_PATTERN = re.compile(r"\r\n|\r|\n")


def parse_text_document(text: str) -> TextDocument:
    lines: list[TextLine] = []
    line_start = 0
    for match in _NEWLINE_PATTERN.finditer(text):
        lines.append(
            TextLine(
                number=len(lines) + 1,
                text=text[line_start : match.start()],
                start_offset=line_start,
                end_offset=match.start(),
                newline=match.group(),
            ),
        )
        line_start = match.end()
    if line_start < len(text):
        lines.append(
            TextLine(
                number=len(lines) + 1,
                text=text[line_start:],
                start_offset=line_start,
                end_offset=len(text),
                newline="",
            ),
        )

    return TextDocument(
        text=text,
        newline_style=_newline_style(lines),
        lines=tuple(lines),
        paragraphs=_paragraphs(lines),
    )


def _newline_style(lines: tuple[TextLine, ...] | list[TextLine]) -> str:
    newlines = {line.newline for line in lines if line.newline}
    if not newlines:
        return "none"
    if len(newlines) > 1:
        return "mixed"
    return "crlf" if "\r\n" in newlines else "lf" if "\n" in newlines else "cr"


def _paragraphs(
    lines: tuple[TextLine, ...] | list[TextLine],
) -> tuple[TextParagraph, ...]:
    paragraphs: list[TextParagraph] = []
    start_line: int | None = None
    previous_line: int | None = None
    for line in lines:
        if line.text.strip():
            if start_line is None:
                start_line = line.number
            previous_line = line.number
        elif start_line is not None and previous_line is not None:
            paragraphs.append(TextParagraph(start_line, previous_line))
            start_line = None
            previous_line = None
    if start_line is not None and previous_line is not None:
        paragraphs.append(TextParagraph(start_line, previous_line))
    return tuple(paragraphs)
