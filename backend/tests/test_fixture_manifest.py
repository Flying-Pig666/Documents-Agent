# pyright: basic
"""Offline integrity checks for the shared document fixtures."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import struct
import zipfile
from pathlib import Path
from typing import TypedDict, cast

import pytest

FIXTURE_ROOT = Path(__file__).resolve().parents[2] / "data" / "fixture"
SAMPLES_ROOT = FIXTURE_ROOT / "samples"
EXPECTED_ROOT = FIXTURE_ROOT / "expected"
MANIFEST_PATH = FIXTURE_ROOT / "hash-manifest.csv"

EXPECTED_FILES = {
    "txt-minimal-v01.txt",
    "csv-minimal-v01.csv",
    "docx-minimal-v01.docx",
    "xlsx-minimal-v01.xlsx",
    "pptx-minimal-v01.pptx",
    "pdf-minimal-v01.pdf",
    "png-minimal-v01.png",
}

REQUIRED_COLUMNS = {
    "file_path",
    "file_name",
    "sha256_hash",
    "file_size",
    "format",
    "source",
    "scale",
    "version",
    "target",
}

OOXML_REQUIRED_PARTS = {
    ".docx": {"[Content_Types].xml", "word/document.xml"},
    ".xlsx": {"[Content_Types].xml", "xl/workbook.xml", "xl/worksheets/sheet1.xml"},
    ".pptx": {"[Content_Types].xml", "ppt/presentation.xml", "ppt/slides/slide1.xml"},
}


def _manifest_rows() -> list[dict[str, str]]:
    with MANIFEST_PATH.open(encoding="utf-8", newline="") as manifest:
        return list(csv.DictReader(manifest))


def _sample_path(row: dict[str, str]) -> Path:
    relative = Path(row["file_path"])
    assert not relative.is_absolute()
    assert ".." not in relative.parts
    return FIXTURE_ROOT / relative


class TxtAssertions(TypedDict):
    lines: int
    textLength: int
    textSha256: str
    preview: str


class CsvAssertions(TypedDict):
    dataRows: int
    columns: int
    headerNames: str
    firstRowHash: str


class PdfAssertions(TypedDict):
    pages: int
    hasTextOperators: bool
    isEncrypted: bool
    hasImages: bool


class PngAssertions(TypedDict):
    width: int
    height: int
    pixelFormat: str


class Snapshot(TypedDict):
    fixture: str
    format: str
    fileSize: int
    fileSha256: str
    generatedAt: str
    assertions: dict[str, object]


def _expected(file_name: str) -> Snapshot:
    """读取 expected/ 下的预期结果基准，夹具与基准必须成对存在。"""
    stem = Path(file_name).stem
    path = EXPECTED_ROOT / f"{stem}.expected.json"
    assert path.is_file(), f"缺少预期结果基准：{path.name}"
    return cast("Snapshot", json.loads(path.read_text(encoding="utf-8")))


def test_manifest_describes_the_complete_fixture_set() -> None:
    rows = _manifest_rows()
    assert rows
    assert set(rows[0]) == REQUIRED_COLUMNS
    assert {row["file_name"] for row in rows} == EXPECTED_FILES
    assert {path.name for path in SAMPLES_ROOT.iterdir() if path.is_file()} == EXPECTED_FILES
    for row in rows:
        assert all(row[column].strip() for column in REQUIRED_COLUMNS)
        assert row["file_path"] == f"samples/{row['file_name']}"
        assert row["version"] == "v01"
        assert re.fullmatch(r"[0-9a-f]{64}", row["sha256_hash"])
        assert int(row["file_size"]) > 0


def test_manifest_hashes_and_sizes_match_fixture_bytes() -> None:
    for row in _manifest_rows():
        content = _sample_path(row).read_bytes()
        assert len(content) == int(row["file_size"]), row["file_name"]
        assert hashlib.sha256(content).hexdigest() == row["sha256_hash"], row["file_name"]


def test_every_fixture_has_expected_snapshot() -> None:
    for file_name in EXPECTED_FILES:
        snapshot = _expected(file_name)
        assert snapshot["fixture"] == file_name
        assert snapshot["fileSize"] == (SAMPLES_ROOT / file_name).stat().st_size
        assert isinstance(snapshot["assertions"], dict) and snapshot["assertions"]


def test_text_fixtures_are_utf8_and_match_expected() -> None:
    txt = (SAMPLES_ROOT / "txt-minimal-v01.txt").read_text(encoding="utf-8")
    txt_expected = cast("TxtAssertions", _expected("txt-minimal-v01.txt")["assertions"])
    assert txt.strip(), "txt 夹具不能为空"
    assert txt_expected["preview"] in txt, "txt 首行与预期预览不一致"

    csv_text = (SAMPLES_ROOT / "csv-minimal-v01.csv").read_text(encoding="utf-8")
    rows = list(csv.reader(io.StringIO(csv_text), skipinitialspace=True))
    csv_expected = cast("CsvAssertions", _expected("csv-minimal-v01.csv")["assertions"])
    assert rows[0] == csv_expected["headerNames"].split("|"), "csv 表头与预期不一致"
    assert len(rows) - 1 == csv_expected["dataRows"], "csv 数据行数与预期不一致"


@pytest.mark.parametrize(
    ("file_name", "required_parts"),
    [
        ("docx-minimal-v01.docx", OOXML_REQUIRED_PARTS[".docx"]),
        ("xlsx-minimal-v01.xlsx", OOXML_REQUIRED_PARTS[".xlsx"]),
        ("pptx-minimal-v01.pptx", OOXML_REQUIRED_PARTS[".pptx"]),
    ],
)
def test_ooxml_fixtures_are_valid_zip_packages(
    file_name: str,
    required_parts: set[str],
) -> None:
    path = SAMPLES_ROOT / file_name
    assert zipfile.is_zipfile(path)
    with zipfile.ZipFile(path) as archive:
        assert archive.testzip() is None
        names = set(archive.namelist())
        assert required_parts <= names
        assert not any(name.lower().endswith("vbaproject.bin") for name in names)
        for relationship in (name for name in names if name.endswith(".rels")):
            assert b'TargetMode="External"' not in archive.read(relationship)


def test_pdf_fixture_is_a_single_page_pdf() -> None:
    content = (SAMPLES_ROOT / "pdf-minimal-v01.pdf").read_bytes()
    assert content.startswith(b"%PDF-")
    assert content.rstrip().endswith(b"%%EOF")
    pages = len(re.findall(rb"/Type\s*/Page\b", content))
    pdf_expected = cast("PdfAssertions", _expected("pdf-minimal-v01.pdf")["assertions"])
    assert pages == pdf_expected["pages"]


def test_png_fixture_has_the_declared_dimensions() -> None:
    content = (SAMPLES_ROOT / "png-minimal-v01.png").read_bytes()
    assert content[:8] == b"\x89PNG\r\n\x1a\n"
    assert content[12:16] == b"IHDR"
    width, height, bit_depth, color_type = struct.unpack(">IIBB", content[16:26])
    png_expected = cast("PngAssertions", _expected("png-minimal-v01.png")["assertions"])
    assert (width, height) == (png_expected["width"], png_expected["height"])
    assert (bit_depth, color_type) == (8, 2)
