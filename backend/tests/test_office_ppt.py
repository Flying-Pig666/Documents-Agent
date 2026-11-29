# pyright: reportMissingTypeStubs=false, reportAttributeAccessIssue=false, reportOptionalMemberAccess=false, reportGeneralTypeIssues=false, reportArgumentType=false, reportUnusedFunction=false
"""BE3 PPT 工具单元测试。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pptx import Presentation

from backend.app.office.ppt_tools import ppt_extract_text

ROOT = Path(__file__).resolve().parents[2]
FIXTURE_PPTX = ROOT / "data" / "fixture" / "samples" / "pptx-minimal-v02.pptx"
EXPECTED_PPTX = ROOT / "data" / "fixture" / "expected" / "pptx-minimal-v02.expected.json"


def _expected_pptx() -> dict[str, object]:
    """幻灯片数以 expected/ 基准为准，避免样例替换后测试写死页数。"""
    assert EXPECTED_PPTX.is_file(), f"缺少预期结果基准：{EXPECTED_PPTX.name}"
    return json.loads(EXPECTED_PPTX.read_text(encoding="utf-8"))["assertions"]


@pytest.fixture()
def pptx_path(tmp_path: Path) -> Path:
    p = tmp_path / "sample.pptx"
    prs = Presentation()
    # 添加一页带备注的幻灯片
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "测试标题"
    slide.notes_slide.notes_text_frame.text = "这是演讲者备注"
    # 插入一个形状以测试坐标提取
    txBox = slide.shapes.add_textbox(100, 100, 200, 50)
    txBox.text_frame.text = "形状内的文字"
    table = slide.shapes.add_table(2, 2, 100, 200, 300, 100).table
    table.cell(0, 0).text = "表头"
    table.cell(0, 1).text = "数值"
    table.cell(1, 0).text = "行一"
    table.cell(1, 1).text = "42"
    prs.save(str(p))
    return p


def test_extract_text_success(pptx_path: Path) -> None:
    result = ppt_extract_text(str(pptx_path))
    assert result["code"] == 0, f"报错信息: {result['msg']}"
    data = result["data"]
    # 验证哈希
    assert "file_hash" in data
    assert len(data["file_hash"]) == 64
    # 验证幻灯片数据
    slides = data["slides"]
    assert len(slides) == 1
    slide = slides[0]
    assert isinstance(slide["slide_id"], int)
    # 验证文本
    assert "测试标题" in slide["texts"]
    assert "形状内的文字" in slide["texts"]
    assert "表头" in slide["texts"]
    # 验证备注
    assert slide["notes"] == "这是演讲者备注"
    # 验证坐标
    shapes = slide["shapes"]
    assert len(shapes) > 0
    assert all(isinstance(shape["shape_id"], int) for shape in shapes)
    assert "left" in shapes[0]
    assert "top" in shapes[0]
    assert slide["tables"] == [
        {
            "shape_id": slide["tables"][0]["shape_id"],
            "rows": [["表头", "数值"], ["行一", "42"]],
        },
    ]


def test_extract_text_uses_shared_fixture() -> None:
    result = ppt_extract_text(str(FIXTURE_PPTX))
    expected = json.loads(EXPECTED_PPTX.read_text(encoding="utf-8"))
    assert result["code"] == 0, result["msg"]
    assert result["data"]["file_hash"] == expected["fileSha256"]
    assert result["data"]["slide_count"] == expected["assertions"]["slides"]


def test_extract_text_missing_file(tmp_path: Path) -> None:
    result = ppt_extract_text(str(tmp_path / "nope.pptx"))
    assert result["code"] != 0
