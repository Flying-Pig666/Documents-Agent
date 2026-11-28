# pyright: basic
"""Offline integrity checks for the shared document fixtures."""

from __future__ import annotations

import csv
import hashlib
import io
import re
import struct
import zipfile
from pathlib import Path

import pytest

FIXTURE_ROOT = Path(__file__).resolve().parents[2] / "data" / "fixture"
SAMPLES_ROOT = FIXTURE_ROOT / "samples"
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


def test_text_fixtures_are_utf8_and_csv_is_parseable() -> None:
    txt = (SAMPLES_ROOT / "txt-minimal-v01.txt").read_text(encoding="utf-8")
    csv_text = (SAMPLES_ROOT / "csv-minimal-v01.csv").read_text(encoding="utf-8")

    assert "Agent" in txt
    rows = list(csv.reader(io.StringIO(csv_text)))
    assert rows[0] == ["id", "name", "remark"]
    assert len(rows) == 2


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
    assert len(re.findall(rb"/Type\s*/Page\b", content)) == 1


def test_png_fixture_has_the_declared_dimensions() -> None:
    content = (SAMPLES_ROOT / "png-minimal-v01.png").read_bytes()

    assert content[:8] == b"\x89PNG\r\n\x1a\n"
    assert content[12:16] == b"IHDR"
    width, height, bit_depth, color_type = struct.unpack(">IIBB", content[16:26])
    assert (width, height, bit_depth, color_type) == (200, 100, 8, 2)
