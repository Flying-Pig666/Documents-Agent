# pyright: basic
"""T58 tests for deterministic direct-format generation builders."""

from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path
from typing import Any

import pytest
from app.api.errors import ErrorCode
from app.generation import GenerationBuildError, GenerationBuildRequest, build_generation
from app.scheduling.generation import GenerationSpec
from docx import Document
from openpyxl import load_workbook
from PIL import Image
from pptx import Presentation


def _spec(payload: dict[str, Any]) -> GenerationSpec:
    return GenerationSpec.model_validate(payload)


def _image(path: Path, *, alpha: bool = False) -> Path:
    mode = "RGBA" if alpha else "RGB"
    color = (36, 99, 235, 128) if alpha else (36, 99, 235)
    with Image.new(mode, (80, 50), color) as image:
        image.save(path, format="PNG")
    return path


def test_docx_builder_reopens_sections_table_and_embedded_image(tmp_path: Path) -> None:
    image = _image(tmp_path / "chart.png")
    output = tmp_path / "report.docx"
    spec = _spec(
        {
            "title": "Quarterly Report",
            "target_format": "docx",
            "source_refs": [],
            "structure": {
                "sections": [
                    {
                        "heading": "Overview",
                        "required_facts": ["Revenue grew 12%"],
                        "paragraphs": ["All figures use the approved ledger."],
                        "bullets": ["North region leads"],
                        "table": {
                            "columns": ["Region", "Revenue"],
                            "rows": [["North", "1200"], ["South", "800"]],
                        },
                    },
                    {
                        "heading": "Next Steps",
                        "paragraphs": ["Review the forecast weekly."],
                    },
                ]
            },
            "images": [{"source_ref": "chart", "placement": "end"}],
        },
    )

    result = build_generation(
        GenerationBuildRequest(
            spec=spec,
            output_path=output,
            workspace_root=tmp_path,
            image_paths={"chart": image},
        ),
    )

    assert result.output_path == output
    assert result.output_hash == hashlib.sha256(output.read_bytes()).hexdigest()
    assert result.target_format == "docx"
    assert result.section_count == 2
    assert result.table_count == 1
    document = Document(str(output))
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    assert "Quarterly Report" in text
    assert "Overview" in text
    assert "Revenue grew 12%" in text
    assert len(document.tables) == 1
    assert document.tables[0].cell(1, 0).text == "North"
    with zipfile.ZipFile(output) as archive:
        assert any(name.startswith("word/media/") for name in archive.namelist())


def test_xlsx_builder_reopens_sheets_columns_rows_and_image(tmp_path: Path) -> None:
    image = _image(tmp_path / "logo.png", alpha=True)
    output = tmp_path / "workbook.xlsx"
    spec = _spec(
        {
            "title": "Budget Workbook",
            "target_format": "xlsx",
            "structure": {
                "sections": [],
                "tables": [
                    {
                        "columns": ["Team", "Budget"],
                        "rows": [["Research", "300"], ["Design", "200"]],
                    },
                    {
                        "columns": ["Month", "Actual"],
                        "rows": [["January", "180"]],
                    },
                ],
            },
            "images": [{"source_ref": "logo", "sheet": "Table 1"}],
        },
    )

    result = build_generation(
        GenerationBuildRequest(
            spec=spec,
            output_path=output,
            workspace_root=tmp_path,
            image_paths={"logo": image},
        ),
    )

    workbook = load_workbook(output, data_only=False)
    assert result.table_count == 2
    assert result.slide_count == 0
    assert workbook.sheetnames == ["Table 1", "Table 2"]
    assert [cell.value for cell in workbook["Table 1"][1]] == ["Team", "Budget"]
    assert workbook["Table 1"]["A3"].value == "Design"
    assert workbook["Table 2"]["B2"].value in {180, "180"}
    with zipfile.ZipFile(output) as archive:
        assert any(name.startswith("xl/media/") for name in archive.namelist())


def test_pptx_builder_reopens_exact_slide_count_and_embedded_image(tmp_path: Path) -> None:
    image = _image(tmp_path / "diagram.png")
    output = tmp_path / "deck.pptx"
    spec = _spec(
        {
            "title": "Roadmap",
            "target_format": "pptx",
            "structure": {
                "sections": [],
                "slides": [
                    {
                        "title": "Vision",
                        "bullets": ["Ship the safe pipeline", "Measure quality"],
                    },
                    {
                        "title": "Architecture",
                        "paragraphs": ["Builders stay deterministic."],
                        "image": "architecture",
                    },
                ],
            },
            "images": [{"source_ref": "architecture", "placement": "slide:2"}],
        },
    )

    result = build_generation(
        GenerationBuildRequest(
            spec=spec,
            output_path=output,
            workspace_root=tmp_path,
            image_paths={"architecture": image},
        ),
    )

    presentation = Presentation(str(output))
    assert result.slide_count == 2
    assert len(presentation.slides) == 2
    slide_text = "\n".join(
        getattr(shape, "text", "")
        for slide in presentation.slides
        for shape in slide.shapes
        if bool(getattr(shape, "has_text_frame", False))
    )
    assert "Vision" in slide_text
    assert "Ship the safe pipeline" in slide_text
    with zipfile.ZipFile(output) as archive:
        assert any(name.startswith("ppt/media/") for name in archive.namelist())


def test_markdown_and_text_builders_use_utf8_lf_without_bom(tmp_path: Path) -> None:
    payload = {
        "title": "Delivery Notes",
        "source_refs": [],
        "structure": {
            "sections": [
                {
                    "heading": "Status",
                    "level": 2,
                    "paragraphs": ["The pipeline is ready."],
                    "bullets": ["Encoding verified"],
                }
            ]
        },
    }
    markdown_output = tmp_path / "notes.md"
    text_output = tmp_path / "notes.txt"

    markdown_result = build_generation(
        GenerationBuildRequest(
            spec=_spec({**payload, "target_format": "md"}),
            output_path=markdown_output,
            workspace_root=tmp_path,
        ),
    )
    text_result = build_generation(
        GenerationBuildRequest(
            spec=_spec({**payload, "target_format": "txt"}),
            output_path=text_output,
            workspace_root=tmp_path,
        ),
    )

    markdown = markdown_output.read_bytes().decode("utf-8", errors="strict")
    text = text_output.read_bytes().decode("utf-8", errors="strict")
    assert markdown_result.target_format == "md"
    assert text_result.target_format == "txt"
    assert markdown == (
        "# Delivery Notes\n\n## Status\n\nThe pipeline is ready.\n\n"
        "- Encoding verified\n"
    )
    assert not markdown.startswith("\ufeff")
    assert "\r" not in markdown
    assert not text.startswith("\ufeff")
    assert "\r" not in text
    assert "Delivery Notes" in text
    assert "Encoding verified" in text


def test_csv_builder_reopens_columns_and_escapes_formulas(tmp_path: Path) -> None:
    output = tmp_path / "summary.csv"
    spec = _spec(
        {
            "title": "Unsafe Input",
            "target_format": "csv",
            "structure": {
                "sections": [],
                "tables": [
                    {
                        "columns": ["Name", "Value"],
                        "rows": [["Untrusted", "=SUM(A1:A2)"], ["Safe", "42"]],
                    }
                ],
            },
        },
    )

    result = build_generation(
        GenerationBuildRequest(
            spec=spec,
            output_path=output,
            workspace_root=tmp_path,
        ),
    )

    text = output.read_bytes().decode("utf-8", errors="strict")
    assert result.target_format == "csv"
    assert text == "Name,Value\nUntrusted,'=SUM(A1:A2)\nSafe,42\n"
    assert result.warning_codes == ("CSV_FORMULA_INJECTION_ESCAPED",)


def test_builder_allows_source_free_generation(tmp_path: Path) -> None:
    output = tmp_path / "blank.md"
    spec = _spec(
        {
            "title": "Fresh Outline",
            "target_format": "md",
            "source_refs": [],
            "structure": {
                "sections": [
                    {"heading": "Agenda", "paragraphs": ["Generated without source files."]}
                ]
            },
        },
    )

    result = build_generation(
        GenerationBuildRequest(spec=spec, output_path=output, workspace_root=tmp_path),
    )

    assert result.manifest["source_count"] == 0
    assert output.read_text(encoding="utf-8") == (
        "# Fresh Outline\n\n## Agenda\n\nGenerated without source files.\n"
    )


def test_builder_rejects_pdf_target_and_does_not_create_output(tmp_path: Path) -> None:
    output = tmp_path / "report.pdf"
    spec = _spec(
        {
            "title": "PDF must be converted",
            "target_format": "pdf",
            "structure": {
                "sections": [{"heading": "Summary", "paragraphs": ["Not direct."]}]
            },
        },
    )

    with pytest.raises(GenerationBuildError) as excinfo:
        build_generation(
            GenerationBuildRequest(spec=spec, output_path=output, workspace_root=tmp_path),
        )

    assert excinfo.value.code is ErrorCode.GENERATION_SPEC_INVALID
    assert excinfo.value.details["target_format"] == "pdf"
    assert not output.exists()


def test_builder_never_overwrites_existing_output(tmp_path: Path) -> None:
    output = tmp_path / "existing.txt"
    output.write_text("keep me", encoding="utf-8")
    spec = _spec(
        {
            "title": "New",
            "target_format": "txt",
            "structure": {"sections": [{"heading": "Body", "paragraphs": ["New text"]}]},
        },
    )

    with pytest.raises(FileExistsError):
        build_generation(
            GenerationBuildRequest(spec=spec, output_path=output, workspace_root=tmp_path),
        )

    assert output.read_text(encoding="utf-8") == "keep me"
