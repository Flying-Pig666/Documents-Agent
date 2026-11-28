# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
"""BE3 PDF 工具单元测试。使用 PyMuPDF 自建临时 PDF。"""

from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

from backend.app.office.pdf_tools import pdf_extract_text, pdf_render_page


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
    assert result["code"] != 0


def test_render_page_writes_new_png(pdf_path: Path, tmp_path: Path) -> None:
    out = tmp_path / "page.png"
    result = pdf_render_page(str(pdf_path), 0, str(out))
    assert result["code"] == 0
    assert out.exists()
    assert out.suffix == ".png"


def test_render_page_rejects_same_output(pdf_path: Path) -> None:
    result = pdf_render_page(str(pdf_path), 0, str(pdf_path))
    assert result["code"] != 0