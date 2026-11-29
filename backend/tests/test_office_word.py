# pyright: reportAttributeAccessIssue=false, reportOptionalMemberAccess=false, reportGeneralTypeIssues=false, reportArgumentType=false, reportUnknownMemberType=false, reportUnknownVariableType=false
"""BE3 Word 工具单元测试。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from docx import Document

from backend.app.office.word_tools import word_extract_text

ROOT = Path(__file__).resolve().parents[2]
FIXTURE_DOCX = ROOT / "data" / "fixture" / "samples" / "docx-minimal-v02.docx"
EXPECTED_DOCX = ROOT / "data" / "fixture" / "expected" / "docx-minimal-v02.expected.json"


def _expected_docx() -> dict[str, Any]:
    return json.loads(EXPECTED_DOCX.read_text(encoding="utf-8"))


@pytest.fixture()
def docx_path(tmp_path: Path) -> Path:
    p = tmp_path / "sample.docx"
    doc = Document()

    # 模拟页眉页脚
    section = doc.sections[0]
    section.header.paragraphs[0].text = "测试页眉"
    section.footer.paragraphs[0].text = "测试页脚"

    # 模拟目录段落（动态创建 TOC 1 样式并应用）
    from docx.enum.style import WD_STYLE_TYPE

    toc_p = doc.add_paragraph("这是目录项")
    toc_style = doc.styles.add_style("TOC 1", WD_STYLE_TYPE.PARAGRAPH)
    toc_p.style = toc_style
    # 正文
    doc.add_heading("测试标题", level=1)
    doc.add_paragraph("第一段正文")

    # 表格
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "A1"
    table.cell(0, 1).text = "B1"

    doc.save(str(p))
    return p


def test_extract_text_success(docx_path: Path) -> None:
    result = word_extract_text(str(docx_path))
    assert result["code"] == 0
    data = result["data"]

    # 验证哈希
    assert "file_hash" in data
    assert len(data["file_hash"]) == 64

    # 验证段落与样式/目录
    paragraphs = data["paragraphs"]
    assert any(p["text"] == "测试标题" for p in paragraphs)

    # 检查目录识别
    toc_items = [p for p in paragraphs if p["is_toc"]]
    assert len(toc_items) > 0
    assert toc_items[0]["text"] == "这是目录项"

    # 验证页眉页脚
    hf = data["headers_footers"]
    assert hf[0]["header"] == "测试页眉"
    assert hf[0]["footer"] == "测试页脚"


def test_extract_text_missing_file(tmp_path: Path) -> None:
    result = word_extract_text(str(tmp_path / "missing.docx"))
    assert result["code"] != 0


def test_extract_text_uses_shared_fixture() -> None:
    result = word_extract_text(str(FIXTURE_DOCX))
    expected = _expected_docx()

    assert result["code"] == 0, result["msg"]
    data = result["data"]
    text = "".join(paragraph["text"] for paragraph in data["paragraphs"])
    assert data["file_hash"] == expected["fileSha256"]
    assert expected["assertions"]["preview"] in text
    assert len(data["paragraphs"]) == data["paragraph_count"]
