# pyright: reportMissingTypeStubs=false, reportAttributeAccessIssue=false, reportOptionalMemberAccess=false, reportGeneralTypeIssues=false, reportArgumentType=false
"""BE3 PPT 工具单元测试。"""

from __future__ import annotations

from pathlib import Path

import pytest
from pptx import Presentation

from backend.app.office.ppt_tools import ppt_extract_text, ppt_generate_from_outline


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
    
    # 验证文本
    assert "测试标题" in slide["texts"]
    assert "形状内的文字" in slide["texts"]
    
    # 验证备注
    assert slide["notes"] == "这是演讲者备注"
    
    # 验证坐标
    shapes = slide["shapes"]
    assert len(shapes) > 0
    assert "left" in shapes[0]
    assert "top" in shapes[0]


def test_extract_text_missing_file(tmp_path: Path) -> None:
    result = ppt_extract_text(str(tmp_path / "nope.pptx"))
    assert result["code"] != 0


def test_generate_from_outline_creates_file(tmp_path: Path) -> None:
    out = tmp_path / "generated.pptx"
    result = ppt_generate_from_outline(
        str(out),
        title="自动生成封面",
        slides=[
            {"title": "第一页", "bullets": ["A", "B"]},
        ],
    )
    assert result["code"] == 0, f"报错信息: {result['msg']}"
    assert out.exists()
    prs = Presentation(str(out))
    assert len(prs.slides) == 2