# pyright: reportMissingTypeStubs=false, reportAttributeAccessIssue=false, reportOptionalMemberAccess=false, reportGeneralTypeIssues=false, reportArgumentType=false
"""BE3 Excel 工具单元测试。"""

from __future__ import annotations

from pathlib import Path

import openpyxl
import pytest

from backend.app.office.excel_tools import excel_read_summary, excel_write_cell


@pytest.fixture()
def xlsx_path(tmp_path: Path) -> Path:
    p = tmp_path / "sample.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Sheet1"
    ws["A1"] = "姓名"
    ws["B1"] = "分数"
    ws["A2"] = "张三"
    ws["B2"] = 90
    wb.save(str(p))
    wb.close()
    return p


def test_read_summary_success(xlsx_path: Path) -> None:
    result = excel_read_summary(str(xlsx_path))
    # 打印具体的错误信息，方便排错
    assert result["code"] == 0, f"报错信息: {result['msg']}"
    data = result["data"]
    
    assert "file_hash" in data
    assert data["total_sheets"] == 1
    
    sheet = data["sheets"][0]
    assert sheet["name"] == "Sheet1"
    assert sheet["dimensions"] == "A1:B2"  # 区域定位测试
    assert sheet["max_row"] >= 2


def test_read_summary_missing_file(tmp_path: Path) -> None:
    result = excel_read_summary(str(tmp_path / "nope.xlsx"))
    # 找不到文件应该报错，返回的 code 应该是 1002，不是 0
    assert result["code"] != 0


def test_write_cell_keeps_source_unchanged(
    xlsx_path: Path, tmp_path: Path
) -> None:
    out = tmp_path / "modified.xlsx"
    result = excel_write_cell(
        str(xlsx_path),
        str(out),
        "Sheet1",
        "C3",
        "新增",
    )
    assert result["code"] == 0, f"报错信息: {result['msg']}"
    assert out.exists()

    # 验证源文件保持不变
    src_wb = openpyxl.load_workbook(str(xlsx_path), read_only=True)
    src_ws = src_wb["Sheet1"]
    assert src_ws["C3"].value is None
    src_wb.close()

    # 验证新文件已经成功写入
    out_wb = openpyxl.load_workbook(str(out), read_only=True)
    out_ws = out_wb["Sheet1"]
    assert out_ws["C3"].value == "新增"
    out_wb.close()