from __future__ import annotations

from app.documents.text.document import parse_text_document


def test_parse_text_document_tracks_crlf_lines_and_character_offsets() -> None:
    document = parse_text_document("第一行\r\nsecond line\r\n")

    assert document.newline_style == "crlf"
    assert document.character_count == 18
    assert len(document.lines) == 2
    assert document.lines[0].number == 1
    assert document.lines[0].text == "第一行"
    assert document.lines[0].start_offset == 0
    assert document.lines[0].end_offset == 3
    assert document.lines[0].newline == "\r\n"
    assert document.lines[1].number == 2
    assert document.lines[1].text == "second line"
    assert document.lines[1].start_offset == 5
    assert document.lines[1].end_offset == 16


def test_parse_text_document_reports_mixed_newlines_without_rewriting() -> None:
    source = "a\nb\r\nc"

    document = parse_text_document(source)

    assert document.text == source
    assert document.newline_style == "mixed"
    assert [line.newline for line in document.lines] == ["\n", "\r\n", ""]


def test_parse_text_document_slices_by_stable_character_range() -> None:
    document = parse_text_document("alpha\nbeta\ngamma")

    located = document.locate(6, 10)

    assert located.text == "beta"
    assert located.start_line == 2
    assert located.end_line == 2
    assert located.start_offset == 6
    assert located.end_offset == 10


def test_parse_text_document_marks_paragraphs_from_blank_lines() -> None:
    document = parse_text_document("first\ncontinued\n\nsecond\n")

    assert [(item.start_line, item.end_line) for item in document.paragraphs] == [
        (1, 2),
        (4, 4),
    ]

