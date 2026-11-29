# pyright: basic

import hashlib
from pathlib import Path

from app.conversion.engine import ConversionRequest, convert_document
from docx import Document
from pptx import Presentation


def test_docx_to_markdown_keeps_headings_paragraphs_and_tables(tmp_path: Path) -> None:
    source = tmp_path / "report.docx"
    document = Document()
    document.add_heading("Quarterly report", level=1)
    document.add_paragraph("Revenue increased by 12 percent.")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Region"
    table.cell(0, 1).text = "Revenue"
    table.cell(1, 0).text = "East"
    table.cell(1, 1).text = "1200"
    document.save(str(source))
    original = source.read_bytes()
    target = tmp_path / "report.md"

    result = convert_document(
        ConversionRequest(source_path=source, output_path=target, workspace_root=tmp_path)
    )

    content = target.read_text(encoding="utf-8")
    assert "# Quarterly report" in content
    assert "Revenue increased by 12 percent." in content
    assert "| Region | Revenue |" in content
    assert result.source_hash == hashlib.sha256(original).hexdigest()
    assert source.read_bytes() == original


def test_pptx_to_text_keeps_slide_order_and_notes(tmp_path: Path) -> None:
    source = tmp_path / "deck.pptx"
    presentation = Presentation()
    first = presentation.slides.add_slide(presentation.slide_layouts[5])
    assert first.shapes.title is not None
    first.shapes.title.text = "Opening"
    second = presentation.slides.add_slide(presentation.slide_layouts[5])
    assert second.shapes.title is not None
    second.shapes.title.text = "Closing"
    notes = second.notes_slide.notes_text_frame
    assert notes is not None
    notes.text = "Remember the next step."
    presentation.save(str(source))
    target = tmp_path / "deck.txt"

    convert_document(
        ConversionRequest(source_path=source, output_path=target, workspace_root=tmp_path)
    )

    content = target.read_text(encoding="utf-8")
    assert content.index("Opening") < content.index("Closing")
    assert "Remember the next step." in content
