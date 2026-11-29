# pyright: reportMissingTypeStubs=false, reportAttributeAccessIssue=false, reportOptionalMemberAccess=false, reportGeneralTypeIssues=false, reportArgumentType=false, reportUnknownMemberType=false, reportCallIssue=false
"""BE3 Excel 工具单元测试。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import openpyxl
import pytest
from openpyxl.chart import BarChart, Reference

from backend.app.office.excel_tools import excel_read_summary

ROOT = Path(__file__).resolve().parents[2]
FIXTURE_XLSX = ROOT / "data" / "fixture" / "samples" / "xlsx-minimal-v02.xlsx"
EXPECTED_XLSX = ROOT / "data" / "fixture" / "expected" / "xlsx-minimal-v02.expected.json"


def _expected_xlsx() -> dict[str, Any]:
    return json.loads(EXPECTED_XLSX.read_text(encoding="utf-8"))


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


def test_read_summary_uses_shared_fixture() -> None:
    result = excel_read_summary(str(FIXTURE_XLSX))
    expected = _expected_xlsx()
    assertions = expected["assertions"]

    assert result["code"] == 0, result["msg"]
    data = result["data"]
    assert data["file_hash"] == expected["fileSha256"]
    assert data["total_sheets"] == assertions["sheets"]
    assert [sheet["name"] for sheet in data["sheets"]] == assertions[
        "sheetNames"
    ].split("|")
    assert data["sheets"][0]["dimensions"] == assertions["dimension"]


def test_read_summary_reports_charts_and_formula_cells(tmp_path: Path) -> None:
    path = tmp_path / "chart.xlsx"
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.append(["category", "value"])
    sheet.append(["A", 1])
    sheet.append(["B", 2])
    sheet["C1"] = "=SUM(B2:B3)"
    chart = BarChart()
    chart.title = "Scores"
    chart.add_data(
        Reference(sheet, min_col=2, min_row=1, max_row=3),
        titles_from_data=True,
    )
    chart.set_categories(Reference(sheet, min_col=1, min_row=2, max_row=3))
    sheet.add_chart(chart, "E2")
    workbook.save(path)
    workbook.close()

    result = excel_read_summary(str(path))

    assert result["code"] == 0, result["msg"]
    summary = result["data"]["sheets"][0]
    assert summary["chart_count"] == 1
    assert summary["charts"][0]["chart_type"] == "BarChart"
    assert summary["charts"][0]["title"] == "Scores"
    assert summary["charts"][0]["series"][0]["value_ref"] == "'Sheet'!$B$2:$B$3"
    assert summary["formula_cells"] == [
        {
            "cell": "C1",
            "formula": "=SUM(B2:B3)",
            "cached_value": None,
        },
    ]


def test_read_summary_missing_file(tmp_path: Path) -> None:
    result = excel_read_summary(str(tmp_path / "nope.xlsx"))
    # 找不到文件应该报错，返回的 code 应该是 1002，不是 0
    assert result["code"] != 0
