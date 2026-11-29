# pyright: basic, reportAttributeAccessIssue=false, reportArgumentType=false, reportGeneralTypeIssues=false, reportOptionalMemberAccess=false
"""T47 acceptance workflows using the repository's fixed document fixtures."""

from __future__ import annotations

import csv
import hashlib
import shutil
from pathlib import Path
from typing import cast

import openpyxl
import pytest
from app.api.schemas.uploads import SupportedFormat
from app.conversion.engine import ConversionRequest, convert_document
from app.documents.excel.editor import (
    ExcelOperation,
    ExcelTransformPlan,
    transform_excel_document,
)
from app.documents.pdf.reader import PdfReadError, read_pdf_snapshot
from app.documents.ppt.editor import (
    PowerPointEditOperation,
    PowerPointEditPlan,
    edit_powerpoint_document,
)
from app.documents.ppt.reader import read_powerpoint_snapshot
from app.documents.tables.csv_adapter import parse_csv_document
from app.documents.tables.csv_transform import (
    CsvFilter,
    CsvGroupSummary,
    CsvSort,
    CsvTransformRules,
    serialize_csv_result,
    transform_csv_document,
)
from app.documents.word.editor import (
    WordEditOperation,
    WordEditPlan,
    edit_word_document,
)
from app.documents.word.reader import read_word_snapshot
from docx import Document
from docx.enum.text import WD_PARAGRAPH_ALIGNMENT
from PIL import Image
from pptx import Presentation

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = ROOT / "data" / "fixture" / "samples"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _copy_sample(name: str, tmp_path: Path) -> Path:
    target = tmp_path / name
    shutil.copy2(SAMPLES / name, target)
    return target


def test_ac006_and_ac011_word_formatting_preserves_source_and_complex_content(
    tmp_path: Path,
) -> None:
    source = _copy_sample("docx-minimal-v02.docx", tmp_path)
    output = tmp_path / "formatted.docx"
    source_hash = _sha256(source)
    snapshot = read_word_snapshot(source)
    heading = next(block for block in snapshot.blocks if block.kind == "heading")
    paragraph = next(block for block in snapshot.blocks if block.kind == "paragraph")

    result = edit_word_document(
        source,
        output,
        workspace_root=tmp_path,
        plan=WordEditPlan(
            operations=[
                WordEditOperation(
                    operation="format_paragraph",
                    locator=heading.locator,
                    font_name="SimHei",
                    font_size_pt=26,
                    bold=True,
                    alignment="center",
                ),
                WordEditOperation(
                    operation="format_paragraph",
                    locator=paragraph.locator,
                    font_name="SimSun",
                    font_size_pt=12,
                    line_spacing=1.5,
                ),
            ],
        ),
    )

    assert _sha256(source) == source_hash
    assert result.change_count == 2
    assert output.is_file()
    formatted = Document(str(output))
    heading_index = int(heading.locator["paragraph_index"])
    paragraph_index = int(paragraph.locator["paragraph_index"])
    assert (
        formatted.paragraphs[heading_index].alignment
        == WD_PARAGRAPH_ALIGNMENT.CENTER
    )
    assert formatted.paragraphs[heading_index].runs[0].font.name == "SimHei"
    assert formatted.paragraphs[paragraph_index].paragraph_format.line_spacing == 1.5
    assert formatted.paragraphs[paragraph_index].runs[0].font.name == "SimSun"
    assert formatted.element.xml.count("<w:drawing") == (
        Document(str(source)).element.xml.count("<w:drawing")
    )
    assert "DOCX_UNSUPPORTED_OBJECT" in result.warnings


def test_ac007_excel_group_summary_reopens_with_recomputed_values_and_chart(
    tmp_path: Path,
) -> None:
    source = _copy_sample("xlsx-minimal-v02.xlsx", tmp_path)
    output = tmp_path / "summary.xlsx"
    source_hash = _sha256(source)

    source_workbook = openpyxl.load_workbook(source, data_only=True)
    source_sheet = source_workbook.active
    assert source_sheet is not None
    expected: dict[str, tuple[float, int]] = {}
    for name, _, value in source_sheet.iter_rows(
        min_row=2,
        min_col=3,
        max_col=5,
        values_only=True,
    ):
        if not isinstance(name, str) or not isinstance(value, (int, float)):
            continue
        total, count = expected.get(name, (0.0, 0))
        expected[name] = (total + float(value), count + 1)
    source_workbook.close()
    first_count = next(iter(expected.values()))[1]

    result = transform_excel_document(
        source,
        output,
        workspace_root=tmp_path,
        plan=ExcelTransformPlan(
            operations=[
                ExcelOperation(operation="clean_whitespace", sheet="Sheet1"),
                ExcelOperation(
                    operation="group_summary",
                    sheet="Sheet1",
                    group_by=["Sales_Rep_Name"],
                    aggregations={"Value": ["sum", "count"]},
                    output_sheet="RepSummary",
                ),
                ExcelOperation(
                    operation="add_bar_chart",
                    sheet="RepSummary",
                    title="Sales by representative",
                    category_column="Sales_Rep_Name",
                    value_columns=["Value_sum"],
                    anchor="E2",
                ),
            ],
        ),
    )

    assert _sha256(source) == source_hash
    assert output.is_file()
    assert result.change_count == 3
    transformed = openpyxl.load_workbook(output, data_only=False)
    summary = transformed["RepSummary"]
    rows = {
        str(row[0]): (float(str(row[1])), int(str(row[2])))
        for row in summary.iter_rows(min_row=2, values_only=True)
        if row[0] is not None and row[1] is not None and row[2] is not None
    }
    assert rows.keys() == expected.keys()
    for name, (total, count) in expected.items():
        assert rows[name][0] == pytest.approx(total)
        assert rows[name][1] == count
    assert len(getattr(summary, "_charts", [])) == 1
    assert first_count > 0
    transformed.close()


def test_ac008_ppt_style_notes_and_slide_order_are_written_to_new_artifact(
    tmp_path: Path,
) -> None:
    source = _copy_sample("pptx-minimal-v02.pptx", tmp_path)
    output = tmp_path / "edited.pptx"
    source_hash = _sha256(source)
    snapshot = read_powerpoint_snapshot(source)
    title = next(
        block
        for block in snapshot.blocks
        if block.kind == "shape"
        and block.locator.get("slide_index") == 0
    )

    result = edit_powerpoint_document(
        source,
        output,
        workspace_root=tmp_path,
        plan=PowerPointEditPlan(
            operations=[
                PowerPointEditOperation(
                    operation="replace_shape_text",
                    slide_index=0,
                    shape_id=int(title.locator["shape_id"]),
                    text="T47 updated title",
                ),
                PowerPointEditOperation(
                    operation="format_shape",
                    slide_index=0,
                    shape_id=int(title.locator["shape_id"]),
                    font_name="Aptos",
                    font_size_pt=24,
                    bold=True,
                    alignment="center",
                ),
                PowerPointEditOperation(
                    operation="set_notes",
                    slide_index=0,
                    text="T47 speaker note",
                ),
                PowerPointEditOperation(
                    operation="reorder_slides",
                    slide_order=[1, 0],
                ),
            ],
        ),
    )

    assert _sha256(source) == source_hash
    assert result.change_count == 4
    presentation = Presentation(str(output))
    assert len(presentation.slides) == 2
    assert "Slide With" in "\n".join(
        shape.text_frame.text
        for shape in presentation.slides[0].shapes
        if getattr(shape, "has_text_frame", False)
    )
    edited_title = next(
        shape
        for shape in presentation.slides[1].shapes
        if getattr(shape, "has_text_frame", False)
        and shape.text_frame.text == "T47 updated title"
    )
    assert edited_title.text_frame.paragraphs[0].alignment is not None
    assert edited_title.text_frame.paragraphs[0].alignment.name == "CENTER"
    assert edited_title.text_frame.paragraphs[0].runs[0].font.name == "Aptos"
    assert presentation.slides[1].has_notes_slide
    notes_frame = presentation.slides[1].notes_slide.notes_text_frame
    assert notes_frame is not None
    assert notes_frame.text == "T47 speaker note"


def test_ac009_pdf_answers_retain_page_locators_and_export_reopens(
    tmp_path: Path,
) -> None:
    source = _copy_sample("pdf-minimal-v02.pdf", tmp_path)
    source_hash = _sha256(source)

    snapshot = read_pdf_snapshot(source)

    assert snapshot.metadata["total_pages"] == 1
    assert snapshot.blocks
    assert all("page_number" in block.locator for block in snapshot.blocks)
    assert _sha256(source) == source_hash

    output = tmp_path / "questions.csv"
    result = convert_document(
        ConversionRequest(
            source_path=source,
            output_path=output,
            workspace_root=tmp_path,
            target_format=SupportedFormat.CSV,
        ),
    )
    with output.open(encoding="utf-8", newline="") as exported:
        rows = list(csv.reader(exported))
    assert rows[0] == ["page", "text"]
    assert len(rows) > 1
    assert "PDF_TABLE_STRUCTURE_APPROXIMATED" in result.warnings
    assert _sha256(source) == source_hash


def test_ac010_unreadable_scan_fails_explicitly_without_fabricated_text(
    tmp_path: Path,
) -> None:
    source = tmp_path / "broken-scan.pdf"
    shutil.copy2(SAMPLES / "badcases" / "pdf-broken-v01.pdf", source)

    with pytest.raises(PdfReadError) as error:
        read_pdf_snapshot(source)

    assert error.value.code == "PDF_READ_FAILED"


def test_ac025_csv_transform_is_recomputable_and_reopens(
    tmp_path: Path,
) -> None:
    source = _copy_sample("csv-minimal-v02.csv", tmp_path)
    source_hash = _sha256(source)
    document = parse_csv_document(source.read_bytes())

    result = transform_csv_document(
        document,
        CsvTransformRules(
            fill_missing=(("Age", "0"),),
            deduplicate_columns=("Name", "Team"),
            filters=(CsvFilter(column="Age", operator="gte", value="20"),),
            sort=CsvSort(column="Age", descending=True, numeric=True),
            group_summary=CsvGroupSummary(
                group_by="Team",
                value_column="Age",
                operation="mean",
            ),
        ),
    )

    assert _sha256(source) == source_hash
    assert result.stats.input_rows == 1034
    assert result.stats.output_rows == len(result.rows)
    assert all(float(row[5]) >= 20 for row in result.rows)
    assert result.group_summary
    assert sum(item.count for item in result.group_summary) == len(result.rows)

    serialized = serialize_csv_result(result)
    output = tmp_path / "transformed.csv"
    output.write_bytes(serialized.text.encode("utf-8"))
    reopened = parse_csv_document(output.read_bytes())
    assert reopened.column_names == document.column_names
    assert len(reopened.records) == len(result.rows)


def test_ac026_and_ac027_text_and_image_conversions_are_reopenable(
    tmp_path: Path,
) -> None:
    markdown = _copy_sample("md-minimal-v01.md", tmp_path)
    markdown_hash = _sha256(markdown)
    docx_output = tmp_path / "markdown.docx"
    convert_document(
        ConversionRequest(
            source_path=markdown,
            output_path=docx_output,
            workspace_root=tmp_path,
            target_format=SupportedFormat.DOCX,
        ),
    )
    document = Document(str(docx_output))
    assert any(paragraph.text == "Fixture Markdown" for paragraph in document.paragraphs)
    assert _sha256(markdown) == markdown_hash

    transparent = tmp_path / "transparent.png"
    Image.new("RGBA", (24, 24), (255, 0, 0, 0)).save(transparent)
    png_hash = _sha256(transparent)
    jpeg_output = tmp_path / "flattened.jpg"
    result = convert_document(
        ConversionRequest(
            source_path=transparent,
            output_path=jpeg_output,
            workspace_root=tmp_path,
        ),
    )
    with Image.open(jpeg_output) as rendered:
        pixel = cast(tuple[int, int, int], rendered.convert("RGB").getpixel((0, 0)))
        red, green, blue = pixel
    assert min(red, green, blue) > 240
    assert "TRANSPARENT_BACKGROUND_FLATTENED" in result.warnings
    assert _sha256(transparent) == png_hash
