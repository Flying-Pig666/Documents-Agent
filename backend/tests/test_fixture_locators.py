from __future__ import annotations

import csv
import io
import json
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, cast

import pytest
from app.documents.excel.reader import read_excel_snapshot
from app.documents.pdf.reader import read_pdf_snapshot
from app.documents.ppt.reader import read_powerpoint_snapshot
from app.documents.text.markdown import parse_markdown_document
from app.documents.word.reader import read_word_snapshot
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = ROOT / "data" / "fixture"
SAMPLES_ROOT = FIXTURE_ROOT / "samples"
EXPECTED_ROOT = FIXTURE_ROOT / "expected"
MANIFEST_PATH = FIXTURE_ROOT / "hash-manifest.csv"

NORMAL_FILES = {
    "txt-minimal-v01.txt",
    "txt-minimal-v02.txt",
    "csv-minimal-v01.csv",
    "csv-minimal-v02.csv",
    "docx-minimal-v01.docx",
    "docx-minimal-v02.docx",
    "xlsx-minimal-v01.xlsx",
    "xlsx-minimal-v02.xlsx",
    "pptx-minimal-v01.pptx",
    "pptx-minimal-v02.pptx",
    "pdf-minimal-v01.pdf",
    "pdf-minimal-v02.pdf",
    "png-minimal-v01.png",
    "png-minimal-v02.png",
    "md-minimal-v01.md",
}

RISK_FILES = {
    "txt-gbk-v01.txt",
    "md-gbk-v01.md",
    "csv-broken-v01.csv",
    "docx-broken-v01.docx",
    "xlsx-broken-v01.xlsx",
    "pptx-broken-v01.pptx",
    "pdf-broken-v01.pdf",
    "png-broken-v01.png",
}


def _manifest_rows() -> dict[str, dict[str, str]]:
    with MANIFEST_PATH.open(encoding="utf-8", newline="") as manifest:
        return {row["file_name"]: row for row in csv.DictReader(manifest)}


def _snapshot(file_name: str) -> dict[str, Any]:
    path = EXPECTED_ROOT / f"{Path(file_name).stem}.expected.json"
    return cast("dict[str, Any]", json.loads(path.read_text(encoding="utf-8")))


def _sample_path(file_name: str) -> Path:
    return FIXTURE_ROOT / _manifest_rows()[file_name]["file_path"]


@pytest.mark.parametrize("file_name", sorted(NORMAL_FILES))
def test_normal_locators_match_real_fixture_content(file_name: str) -> None:
    snapshot = _snapshot(file_name)
    path = _sample_path(file_name)
    rows = _manifest_rows()
    fixture_type = rows[file_name]["fixture_type"]
    locators = cast("list[dict[str, Any]]", snapshot["locators"])

    if fixture_type == "txt":
        assert _txt_locator_matches(path, locators)
    elif fixture_type == "csv":
        assert _csv_locator_matches(path, locators)
    elif fixture_type == "md":
        assert _markdown_locator_matches(path, locators)
    elif fixture_type == "png":
        assert _png_locator_matches(path, locators)
    elif fixture_type == "docx":
        snapshot_value = read_word_snapshot(path)
        paragraph = locators[0]
        assert _block_locator_matches(snapshot_value.blocks, paragraph["locator"])
        assert _docx_xml_path_exists(path, paragraph["xml_path"])
        if len(locators) > 1:
            table_locator = locators[1]
            assert any(
                table.locator == table_locator["locator"]
                for table in snapshot_value.tables
            )
    elif fixture_type == "xlsx":
        snapshot_value = read_excel_snapshot(path)
        assert any(
            block.locator == locators[0]["locator"]
            for block in snapshot_value.blocks
        )
        range_locator = cast("dict[str, Any]", locators[1]["locator"])
        assert snapshot_value.metadata["sheets"][0]["dimensions"] == (
            range_locator["range"]
        )
    elif fixture_type == "pptx":
        snapshot_value = read_powerpoint_snapshot(path)
        assert any(
            block.locator == locators[0]["locator"]
            for block in snapshot_value.blocks
        )
        assert any(
            block.locator == locators[1]["locator"]
            for block in snapshot_value.blocks
        )
        notes_locator = locators[2]
        slide = next(
            item
            for item in snapshot_value.metadata["slides"]
            if item["slide_number"] == notes_locator["locator"]["slide_number"]
        )
        assert len(slide["notes"]) == notes_locator["text_length"]
    elif fixture_type == "pdf":
        snapshot_value = read_pdf_snapshot(path)
        assert any(
            block.locator == locators[0]["locator"]
            for block in snapshot_value.blocks
        )
    else:
        raise AssertionError(f"Unhandled fixture type: {fixture_type}")


@pytest.mark.parametrize("file_name", sorted(RISK_FILES))
def test_risk_locators_match_the_declared_failure_evidence(file_name: str) -> None:
    snapshot = _snapshot(file_name)
    path = _sample_path(file_name)
    row = _manifest_rows()[file_name]
    locator_entry = cast("list[dict[str, Any]]", snapshot["locators"])[0]
    locator = cast("dict[str, Any]", locator_entry["locator"])

    assert snapshot["classification"] == "risk"
    assert snapshot["expectedOutcome"] == row["expected_outcome"]

    if row["fixture_type"] in {"txt", "md"}:
        payload = path.read_bytes()
        with pytest.raises(UnicodeDecodeError):
            payload[locator["start"] : locator["end"]].decode("utf-8")
    elif row["fixture_type"] == "csv":
        payload = path.read_bytes()
        assert payload[locator["char_start"] : locator["char_start"] + 1] == b'"'
    else:
        payload = path.read_bytes()
        assert payload[locator["start"] : locator["end"]]


def _txt_locator_matches(path: Path, locators: list[dict[str, Any]]) -> bool:
    line = locators[0]
    locator = cast("dict[str, Any]", line["locator"])
    text = path.read_text(encoding="utf-8")
    source_line = cast("str", text.splitlines()[locator["line"] - 1])
    return bool(source_line[
        locator["char_start"] : locator["char_end"]
    ].startswith(
        cast("str", line["preview"])
    ))


def _csv_locator_matches(path: Path, locators: list[dict[str, Any]]) -> bool:
    text = path.read_text(encoding="utf-8")
    rows = list(csv.reader(io.StringIO(text), skipinitialspace=True))
    header = locators[0]
    record = locators[1]
    header_locator = cast("dict[str, Any]", header["locator"])
    record_locator = cast("dict[str, Any]", record["locator"])
    header_column = cast("int", header_locator["column_index"])
    record_index = cast("int", record_locator["record_index"])
    record_column = cast("int", record_locator["column_index"])
    header_value = cast("str", header["value"])
    record_value = cast("str", record["value"])
    return bool(
        rows[0][header_column - 1] == header_value
        and rows[record_index][record_column - 1] == record_value
        and text.find(record_value) == cast("int", record_locator["char_start"])
    )


def _markdown_locator_matches(
    path: Path,
    locators: list[dict[str, Any]],
) -> bool:
    document = parse_markdown_document(path.read_text(encoding="utf-8"))
    locator = cast("dict[str, Any]", locators[0]["locator"])
    block = cast("Any", document.blocks[locator["block_index"]])
    return (
        block.kind == "heading"
        and block.text == locators[0]["text"]
        and block.start_line == locator["source_start_line"]
        and block.end_line == locator["source_end_line"]
        and locators[0]["heading_path"] == ["Fixture Markdown"]
    )


def _png_locator_matches(path: Path, locators: list[dict[str, Any]]) -> bool:
    entry = locators[0]
    region = cast("dict[str, Any]", entry["locator"])
    with Image.open(path) as image:
        width, height = image.size
    return (
        entry["kind"] == "image_region"
        and region["width"] == width
        and region["height"] == height
    )


def _block_locator_matches(blocks: list[Any], locator: dict[str, Any]) -> bool:
    return any(block.locator == locator for block in blocks)


def _docx_xml_path_exists(path: Path, xml_path: str) -> bool:
    with zipfile.ZipFile(path) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
    namespace = {
        "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    }
    expected = "/w:document/w:body/w:p[1]"
    return xml_path == expected and root.find("w:body/w:p[1]", namespace) is not None
