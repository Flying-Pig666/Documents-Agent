# pyright: basic

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from app.conversion.engine import ConversionRequest, convert_document
from app.documents.tables.csv_adapter import parse_csv_document
from openpyxl import Workbook, load_workbook


def _request(source: Path, target: Path, root: Path) -> ConversionRequest:
    return ConversionRequest(source_path=source, output_path=target, workspace_root=root)


def test_csv_to_xlsx_preserves_multiline_values_and_source(tmp_path: Path) -> None:
    source = tmp_path / "notes.csv"
    quote = chr(34)
    original = f"department,notes\nsales,{quote}line one\nline two{quote}\n".encode()
    source.write_bytes(original)
    target = tmp_path / "notes.xlsx"

    result = convert_document(_request(source, target, tmp_path))

    assert target.is_file()
    assert source.read_bytes() == original
    assert result.source_hash == hashlib.sha256(original).hexdigest()
    workbook = load_workbook(target)
    sheet = workbook.active
    assert sheet is not None
    assert sheet["B2"].value == "line one\nline two"


def test_xlsx_to_csv_reopens_and_preserves_values(tmp_path: Path) -> None:
    source = tmp_path / "book.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.append(["city", "amount"])
    sheet.append(["Shanghai", "1200"])
    workbook.save(str(source))
    target = tmp_path / "book.csv"

    convert_document(_request(source, target, tmp_path))

    parsed = parse_csv_document(target.read_bytes())
    assert parsed.column_names == ("city", "amount")
    assert parsed.records[0].values == ("Shanghai", "1200")


def test_txt_markdown_round_trip_declares_structure_loss(tmp_path: Path) -> None:
    source = tmp_path / "notes.txt"
    source.write_text("First paragraph\nSecond line\n", encoding="utf-8")
    markdown = tmp_path / "notes.md"
    plain = tmp_path / "plain.txt"

    first = convert_document(_request(source, markdown, tmp_path))
    second = convert_document(_request(markdown, plain, tmp_path))

    assert markdown.read_text(encoding="utf-8") == source.read_text(encoding="utf-8")
    assert first.warnings == ("MARKDOWN_STRUCTURE_NOT_INFERRED",)
    assert second.warnings == ("MARKDOWN_FORMATTING_LOST",)
    assert "First paragraph" in plain.read_text(encoding="utf-8")


def test_conversion_refuses_to_overwrite_any_existing_output(tmp_path: Path) -> None:
    source = tmp_path / "source.txt"
    source.write_text("hello", encoding="utf-8")
    target = tmp_path / "target.md"
    target.write_text("do not replace", encoding="utf-8")

    with pytest.raises(FileExistsError):
        convert_document(_request(source, target, tmp_path))

    assert target.read_text(encoding="utf-8") == "do not replace"


def test_conversion_rejects_paths_outside_workspace(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    source = root / "source.txt"
    source.write_text("hello", encoding="utf-8")
    target = tmp_path / "outside.md"

    with pytest.raises(ValueError, match="outside workspace"):
        convert_document(_request(source, target, root))
