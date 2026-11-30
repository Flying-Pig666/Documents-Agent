# pyright: basic
"""Offline integrity checks for the shared document fixtures."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import TypedDict, cast

import pytest

FIXTURE_ROOT = Path(__file__).resolve().parents[2] / "data" / "fixture"
SAMPLES_ROOT = FIXTURE_ROOT / "samples"
EXPECTED_ROOT = FIXTURE_ROOT / "expected"
MANIFEST_PATH = FIXTURE_ROOT / "hash-manifest.csv"
EXPECTED_MANIFEST_PATH = EXPECTED_ROOT / "expected-manifest.csv"

ACTIVE_NORMAL_FILES = {
    "txt-minimal-v02.txt",
    "csv-minimal-v02.csv",
    "docx-minimal-v02.docx",
    "xlsx-minimal-v02.xlsx",
    "pptx-minimal-v02.pptx",
    "pdf-minimal-v02.pdf",
    "png-minimal-v02.png",
    "md-minimal-v01.md",
}

LEGACY_NORMAL_HASHES = {
    "txt-minimal-v01.txt": "2192fb42a30403987ab9b7ae3d47e197d0fc0fb73dd4923e24dc7242480e4926",
    "csv-minimal-v01.csv": "83d39e65e443ae98dfff3619a85929e6ebffbcaa6003e2b34f45ea7a0177cb0c",
    "docx-minimal-v01.docx": "d433385c4386aab7aaa1f2fd2d2b50f4ed0f1346595c443e7eccdf3716be7b29",
    "xlsx-minimal-v01.xlsx": "338d10a1ab4d4b24db600fb3f8613e4e29d58f13a516bb515fb10b2f26c7fb38",
    "pptx-minimal-v01.pptx": "5d5cdecd205353d7dc032d4b43ff833ea717a7290cd42354216a4f00439ccf00",
    "pdf-minimal-v01.pdf": "7d60f02f7fa46d8c0c8fd9281f59fe97b624fdbd9c153b0431dc2cc1c53f2055",
    "png-minimal-v01.png": "d5a5125db7e9d0c670b335f48310b7f1463cdcaf895dc80eee292da8cf2113cb",
}

RISK_EXPECTATIONS = {
    "txt-gbk-v01.txt": "UNSUPPORTED_ENCODING",
    "md-gbk-v01.md": "UNSUPPORTED_ENCODING",
    "csv-broken-v01.csv": "MALFORMED_CSV",
    "docx-broken-v01.docx": "INVALID_OOXML",
    "xlsx-broken-v01.xlsx": "INVALID_OOXML",
    "pptx-broken-v01.pptx": "INVALID_OOXML",
    "pdf-broken-v01.pdf": "INVALID_PDF",
    "png-broken-v01.png": "INVALID_PNG",
}

EXPECTED_FILES = ACTIVE_NORMAL_FILES | set(LEGACY_NORMAL_HASHES) | set(
    RISK_EXPECTATIONS
)

FIXTURE_TYPES = {"txt", "csv", "docx", "xlsx", "pptx", "pdf", "png", "md"}
CLASSIFICATIONS = {"normal", "risk"}

REQUIRED_COLUMNS = {
    "file_path",
    "file_name",
    "sha256_hash",
    "file_size",
    "format",
    "fixture_type",
    "classification",
    "expected_outcome",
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


class Snapshot(TypedDict):
    fixture: str
    format: str
    classification: str
    expectedOutcome: str
    locatorSchemaVersion: int
    fileSize: int
    fileSha256: str
    assertions: dict[str, object]
    locators: list[dict[str, object]]


def _manifest_rows() -> list[dict[str, str]]:
    with MANIFEST_PATH.open(encoding="utf-8", newline="") as manifest:
        return list(csv.DictReader(manifest))


def _sample_path(row: dict[str, str]) -> Path:
    relative = Path(row["file_path"])
    assert not relative.is_absolute()
    assert ".." not in relative.parts
    return FIXTURE_ROOT / relative


def _expected_path(file_name: str) -> Path:
    return EXPECTED_ROOT / f"{Path(file_name).stem}.expected.json"


def _expected_snapshot(file_name: str) -> Snapshot:
    path = _expected_path(file_name)
    assert path.is_file(), f"Missing expected snapshot: {path.name}"
    return cast("Snapshot", json.loads(path.read_text(encoding="utf-8")))


def _risk_evidence(path: Path, fixture_type: str) -> str | None:
    if fixture_type in {"txt", "md"}:
        try:
            path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return "UNSUPPORTED_ENCODING"
        return None

    if fixture_type == "csv":
        try:
            rows = list(
                csv.reader(
                    io.StringIO(path.read_text(encoding="utf-8")),
                    strict=True,
                )
            )
        except csv.Error:
            return "MALFORMED_CSV"
        if not rows or any(len(row) != len(rows[0]) for row in rows[1:]):
            return "MALFORMED_CSV"
        return None

    if fixture_type in {"docx", "xlsx", "pptx"}:
        return None if zipfile.is_zipfile(path) else "INVALID_OOXML"

    if fixture_type == "pdf":
        content = path.read_bytes()
        valid = content.startswith(b"%PDF-") and content.rstrip().endswith(b"%%EOF")
        return None if valid else "INVALID_PDF"

    if fixture_type == "png":
        content = path.read_bytes()
        valid = content.startswith(b"\x89PNG\r\n\x1a\n") and content[12:16] == b"IHDR"
        return None if valid else "INVALID_PNG"

    return None


def test_manifest_describes_the_complete_fixture_set() -> None:
    rows = _manifest_rows()

    assert rows
    assert set(rows[0]) == REQUIRED_COLUMNS
    assert {row["file_name"] for row in rows} == EXPECTED_FILES
    assert {
        path.name for path in SAMPLES_ROOT.rglob("*") if path.is_file()
    } == EXPECTED_FILES

    for row in rows:
        assert all(row[column].strip() for column in REQUIRED_COLUMNS)
        assert row["file_path"].startswith("samples/")
        assert row["file_path"].endswith(f"/{row['file_name']}")
        assert row["fixture_type"] in FIXTURE_TYPES
        assert row["classification"] in CLASSIFICATIONS
        assert row["version"] in {"v01", "v02"}
        assert re.fullmatch(r"[0-9a-f]{64}", row["sha256_hash"])
        assert int(row["file_size"]) > 0

        if row["classification"] == "normal":
            assert row["expected_outcome"] == "PARSED"
        else:
            assert row["expected_outcome"] != "PARSED"


def test_each_fixture_type_has_normal_and_risk_coverage() -> None:
    coverage: dict[str, set[str]] = defaultdict(set)
    for row in _manifest_rows():
        coverage[row["fixture_type"]].add(row["classification"])

    assert set(coverage) == FIXTURE_TYPES
    assert all(value == CLASSIFICATIONS for value in coverage.values())


def test_manifest_hashes_and_sizes_match_fixture_bytes() -> None:
    for row in _manifest_rows():
        content = _sample_path(row).read_bytes()

        assert len(content) == int(row["file_size"]), row["file_name"]
        assert hashlib.sha256(content).hexdigest() == row["sha256_hash"], row[
            "file_name"
        ]


def test_legacy_v01_fixtures_remain_byte_identical() -> None:
    hashes = {row["file_name"]: row["sha256_hash"] for row in _manifest_rows()}

    for file_name, expected_hash in LEGACY_NORMAL_HASHES.items():
        assert hashes[file_name] == expected_hash


def test_expected_snapshots_match_normal_fixture_bytes() -> None:
    normal_rows = [
        row for row in _manifest_rows() if row["classification"] == "normal"
    ]

    for row in normal_rows:
        snapshot = _expected_snapshot(row["file_name"])
        content = _sample_path(row).read_bytes()

        assert snapshot["fixture"] == row["file_name"]
        assert snapshot["format"] == row["fixture_type"]
        assert snapshot["fileSize"] == len(content)
        assert snapshot["fileSha256"] == hashlib.sha256(content).hexdigest()
        assert snapshot["assertions"]
        assert "generatedAt" not in snapshot


def test_every_fixture_snapshot_has_status_and_locators() -> None:
    for row in _manifest_rows():
        snapshot = _expected_snapshot(row["file_name"])

        assert snapshot["fixture"] == row["file_name"]
        assert snapshot["format"] == row["fixture_type"]
        assert snapshot["classification"] == row["classification"]
        assert snapshot["expectedOutcome"] == row["expected_outcome"]
        assert snapshot["locatorSchemaVersion"] == 1
        assert snapshot["locators"]
        assert all(locator.get("kind") for locator in snapshot["locators"])


def test_legacy_xlsx_snapshot_contains_sheet_metadata() -> None:
    assertions = _expected_snapshot("xlsx-minimal-v01.xlsx")["assertions"]

    assert assertions["sheets"] == 1
    assert assertions["sheetNames"] == "Sheet1"
    assert assertions["dimension"] == "A1:A1"


def test_expected_manifest_matches_committed_snapshots() -> None:
    with EXPECTED_MANIFEST_PATH.open(encoding="utf-8", newline="") as manifest:
        rows = list(csv.DictReader(manifest))

    fixture_rows = _manifest_rows()
    assert {row["fixture_file"] for row in rows} == {
        row["file_name"] for row in fixture_rows
    }

    for row in rows:
        snapshot = _expected_snapshot(row["fixture_file"])
        fixture_row = next(
            item for item in fixture_rows if item["file_name"] == row["fixture_file"]
        )
        assert row["expected_json"] == _expected_path(row["fixture_file"]).name
        assert row["fixture_type"] == snapshot["format"]
        assert row["classification"] == fixture_row["classification"]
        assert row["expected_outcome"] == fixture_row["expected_outcome"]
        assert int(row["file_size"]) == snapshot["fileSize"]
        assert row["file_sha256"] == snapshot["fileSha256"]
        assert int(row["locator_count"]) == len(snapshot["locators"])
        assert row["assertions"]


def test_risk_fixtures_have_the_declared_rejection_evidence() -> None:
    risk_rows = [
        row for row in _manifest_rows() if row["classification"] == "risk"
    ]

    assert {row["file_name"] for row in risk_rows} == set(RISK_EXPECTATIONS)
    for row in risk_rows:
        evidence = _risk_evidence(_sample_path(row), row["fixture_type"])
        assert evidence == RISK_EXPECTATIONS[row["file_name"]]
        assert row["expected_outcome"] == evidence


def test_expected_text_artifacts_use_lf() -> None:
    text_artifacts = [
        path
        for path in EXPECTED_ROOT.iterdir()
        if path.is_file() and path.suffix in {".csv", ".json", ".ps1"}
    ]

    assert text_artifacts
    for path in text_artifacts:
        assert b"\r\n" not in path.read_bytes(), path.name


@pytest.mark.parametrize(
    ("file_name", "required_parts"),
    [
        ("docx-minimal-v02.docx", OOXML_REQUIRED_PARTS[".docx"]),
        ("xlsx-minimal-v02.xlsx", OOXML_REQUIRED_PARTS[".xlsx"]),
        ("pptx-minimal-v02.pptx", OOXML_REQUIRED_PARTS[".pptx"]),
    ],
)
def test_normal_ooxml_fixtures_are_valid_zip_packages(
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
