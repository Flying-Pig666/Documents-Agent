# pyright: reportMissingTypeStubs=false, reportAttributeAccessIssue=false, reportOptionalMemberAccess=false, reportGeneralTypeIssues=false, reportArgumentType=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

import hashlib
from pathlib import Path

from pptx import Presentation
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls

from backend.app.documents.ppt.reader import read_powerpoint_snapshot


def _make_presentation(path: Path) -> None:
    presentation = Presentation()
    first = presentation.slides.add_slide(presentation.slide_layouts[1])
    first.shapes.title.text = "Roadmap"
    first.notes_slide.notes_text_frame.text = "Speaker note"
    box = first.shapes.add_textbox(100, 240, 300, 80)
    box.text_frame.text = "First phase"
    table = first.shapes.add_table(2, 2, 100, 380, 300, 100).table
    table.cell(0, 0).text = "Quarter"
    table.cell(0, 1).text = "Goal"
    table.cell(1, 0).text = "Q1"
    table.cell(1, 1).text = "Launch"
    first.element.append(parse_xml(f"<p:timing {nsdecls('p')}></p:timing>"))
    first.element.append(
        parse_xml(
            '<dgm:relIds '
            'xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
            'r:dm="rId1" r:lo="rId2" r:qs="rId3" r:cs="rId4"/>',
        ),
    )

    second = presentation.slides.add_slide(presentation.slide_layouts[5])
    second.shapes.title.text = "Closing"
    presentation.save(path)


def test_ppt_snapshot_locates_slides_shapes_tables_notes_and_warnings(
    tmp_path: Path,
) -> None:
    path = tmp_path / "source.pptx"
    _make_presentation(path)
    original = path.read_bytes()

    snapshot = read_powerpoint_snapshot(path)

    assert snapshot.format == "pptx"
    assert snapshot.content_hash == hashlib.sha256(original).hexdigest()
    assert snapshot.metadata["slide_count"] == 2
    assert path.read_bytes() == original

    slide_blocks = [block for block in snapshot.blocks if block.kind == "slide"]
    assert [block.locator["slide_number"] for block in slide_blocks] == [1, 2]
    assert "Roadmap" in slide_blocks[0].text
    assert "Speaker note" in slide_blocks[0].text

    text_shape = next(
        block
        for block in snapshot.blocks
        if block.kind == "shape" and block.text == "First phase"
    )
    assert text_shape.locator["slide_index"] == 0
    assert text_shape.locator["slide_number"] == 1
    assert isinstance(text_shape.locator["shape_id"], int)
    assert text_shape.attributes["left"] == 100
    assert text_shape.attributes["top"] == 240

    assert snapshot.tables[0].rows == [
        ["Quarter", "Goal"],
        ["Q1", "Launch"],
    ]
    assert "PPTX_ANIMATION_UNVERIFIED" in snapshot.warnings
    assert "PPTX_SMARTART_UNVERIFIED" in snapshot.warnings
    assert read_powerpoint_snapshot(path) == snapshot

