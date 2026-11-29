# pyright: reportMissingTypeStubs=false, reportAttributeAccessIssue=false, reportOptionalMemberAccess=false, reportGeneralTypeIssues=false, reportArgumentType=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

import hashlib
from pathlib import Path

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from PIL import Image

from backend.app.documents.word.reader import read_word_snapshot


def _make_docx(path: Path, image_path: Path) -> None:
    Image.new("RGB", (80, 40), "white").save(image_path)
    document = Document()
    section = document.sections[0]
    section.header.paragraphs[0].text = "Header title"
    section.footer.paragraphs[0].text = "Footer page"

    toc_style = document.styles.add_style("TOC 1", WD_STYLE_TYPE.PARAGRAPH)
    document.add_paragraph("Contents entry").style = toc_style
    document.add_heading("Chapter One", level=1)
    paragraph = document.add_paragraph("Body text")
    paragraph.alignment = 1
    paragraph.paragraph_format.line_spacing = 1.5
    paragraph.add_run(" with ")
    paragraph.add_run("bold").bold = True

    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "A1"
    table.cell(0, 1).text = "B1"
    table.cell(1, 0).text = "A2"
    table.cell(1, 1).text = "B2"
    document.add_paragraph().add_run().add_picture(str(image_path))
    document.save(path)


def test_word_snapshot_locates_body_objects_and_preserves_source(
    tmp_path: Path,
) -> None:
    path = tmp_path / "source.docx"
    _make_docx(path, tmp_path / "pixel.png")
    original = path.read_bytes()

    snapshot = read_word_snapshot(path)

    assert snapshot.format == "docx"
    assert snapshot.content_hash == hashlib.sha256(original).hexdigest()
    assert snapshot.metadata["paragraph_count"] == 4
    assert snapshot.metadata["table_count"] == 1
    assert path.read_bytes() == original

    body_texts = [
        block.text for block in snapshot.blocks if block.locator.get("part") == "body"
    ]
    assert body_texts[:4] == [
        "Contents entry",
        "Chapter One",
        "Body text with bold",
        "A1\tB1\nA2\tB2",
    ]
    assert snapshot.blocks[1].kind == "heading"
    assert [block.text for block in snapshot.outline] == ["Chapter One"]

    heading = snapshot.blocks[1]
    assert heading.locator["paragraph_index"] == 1
    assert heading.attributes["style_name"] == "Heading 1"

    paragraph = snapshot.blocks[2]
    assert paragraph.locator["paragraph_index"] == 2
    assert paragraph.attributes["alignment"] == "CENTER"
    assert paragraph.attributes["line_spacing"] == 1.5
    assert paragraph.attributes["runs"][2]["bold"] is True

    assert snapshot.tables[0].rows == [["A1", "B1"], ["A2", "B2"]]
    assert snapshot.tables[0].locator == {
        "part": "body",
        "table_index": 0,
    }
    assert "Header title" in [
        block.text for block in snapshot.blocks if block.kind == "header"
    ]
    assert "Footer page" in [
        block.text for block in snapshot.blocks if block.kind == "footer"
    ]
    assert "DOCX_UNSUPPORTED_OBJECT" in snapshot.warnings

    reparsed = read_word_snapshot(path)
    assert reparsed == snapshot

