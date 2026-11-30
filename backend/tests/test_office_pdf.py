# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
"""BE3 PDF 工具单元测试。使用 PyMuPDF 自建临时 PDF。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pymupdf
import pytest

from backend.app.office.pdf_tools import pdf_extract_text, pdf_render_page

ROOT = Path(__file__).resolve().parents[2]
FIXTURE_PDF = ROOT / "data" / "fixture" / "samples" / "pdf-minimal-v02.pdf"
EXPECTED_PDF = ROOT / "data" / "fixture" / "expected" / "pdf-minimal-v02.expected.json"


def _expected_pdf() -> dict[str, Any]:
    return json.loads(EXPECTED_PDF.read_text(encoding="utf-8"))


def _make_minimal_pdf(path: Path) -> None:
    """用 PyMuPDF 新建一页带文本的 PDF 并保存。"""
    doc = pymupdf.open()
    page = doc.new_page(width=200, height=200)
    page.insert_text((50, 50), "Hello PDF")
    doc.save(str(path))
    doc.close()


@pytest.fixture()
def pdf_path(tmp_path: Path) -> Path:
    p = tmp_path / "sample.pdf"
    _make_minimal_pdf(p)
    return p


def test_extract_text_success(pdf_path: Path) -> None:
    result = pdf_extract_text(str(pdf_path))
    assert result["code"] == 0
    assert "file_hash" in result["data"]
    assert len(result["data"]["file_hash"]) == 64  # SHA-256 长度

    pages = result["data"]["pages"]
    assert len(pages) > 0
    # 检查坐标和文本提取
    blocks = pages[0]["blocks"]
    assert any("Hello" in b["text"] for b in blocks)
    assert len(blocks[0]["bbox"]) == 4  # 坐标数组长度


def test_extract_text_missing_file(tmp_path: Path) -> None:
    result = pdf_extract_text(str(tmp_path / "nope.pdf"))
    assert result["code"] == 1002


def test_extract_text_uses_shared_fixture() -> None:
    result = pdf_extract_text(str(FIXTURE_PDF))
    expected = _expected_pdf()
    assertions = expected["assertions"]

    assert result["code"] == 0, result["msg"]
    data = result["data"]
    assert data["file_hash"] == expected["fileSha256"]
    assert data["total_pages"] == assertions["pages"]
    if assertions["hasTextOperators"]:
        assert any(block["text"] for page in data["pages"] for block in page["blocks"])


def test_render_page_writes_new_png(pdf_path: Path, tmp_path: Path) -> None:
    out = tmp_path / "staging" / "page.png"
    result = pdf_render_page(
        str(pdf_path),
        0,
        str(out),
        staging_root=str(tmp_path),
    )
    assert result["code"] == 0
    assert out.exists()
    assert out.suffix == ".png"


def test_render_page_rejects_same_output(pdf_path: Path) -> None:
    result = pdf_render_page(
        str(pdf_path),
        0,
        str(pdf_path),
        staging_root=str(pdf_path.parent),
    )
    assert result["code"] == 1001


def test_render_page_rejects_output_outside_staging_root(
    pdf_path: Path,
    tmp_path: Path,
) -> None:
    result = pdf_render_page(
        str(pdf_path),
        0,
        str(tmp_path / "outside.png"),
        staging_root=str(tmp_path / "staging"),
    )

    assert result["code"] == 1001
    assert not (tmp_path / "outside.png").exists()


def test_render_page_rejects_source_outside_staging_root(
    pdf_path: Path,
    tmp_path: Path,
) -> None:
    staging = tmp_path / "staging"
    output = staging / "page.png"

    result = pdf_render_page(
        str(pdf_path),
        0,
        str(output),
        staging_root=str(staging),
    )

    assert result["code"] == 1001
    assert not output.exists()


def test_render_page_rejects_invalid_scale(
    pdf_path: Path,
    tmp_path: Path,
) -> None:
    staging = tmp_path / "staging"
    output = staging / "page.png"

    result = pdf_render_page(
        str(pdf_path),
        0,
        str(output),
        staging_root=str(tmp_path),
        scale=0,
    )

    assert result["code"] != 0
    assert not output.exists()


def test_render_page_refuses_to_overwrite_existing_output(
    pdf_path: Path,
    tmp_path: Path,
) -> None:
    staging = tmp_path / "staging"
    staging.mkdir()
    output = staging / "page.png"
    output.write_bytes(b"keep-me")

    result = pdf_render_page(
        str(pdf_path),
        0,
        str(output),
        staging_root=str(staging),
    )

    assert result["code"] != 0
    assert output.read_bytes() == b"keep-me"
