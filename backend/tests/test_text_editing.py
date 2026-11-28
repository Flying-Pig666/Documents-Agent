from __future__ import annotations

from app.documents.text.document import parse_text_document
from app.documents.text.editor import concatenate_text, rewrite_text


def test_rewrite_text_preserves_crlf_and_untouched_ranges() -> None:
    document = parse_text_document("alpha\r\nbeta\r\ngamma\r\n")

    edited = rewrite_text(document, 7, 11, "BETA\nsecond line")

    assert edited.text == "alpha\r\nBETA\r\nsecond line\r\ngamma\r\n"
    assert edited.document.lines[1].text == "BETA"
    assert edited.document.lines[2].text == "second line"
    assert edited.location.start_line == 2
    assert edited.location.end_line == 2


def test_concatenate_text_normalizes_newlines_and_keeps_order() -> None:
    result = concatenate_text(("first\n", "second\r\n"), newline_style="lf")

    assert result.text == "first\nsecond\n"
    assert result.newline_style == "lf"

