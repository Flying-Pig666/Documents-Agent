# pyright: reportMissingTypeStubs=false, reportAttributeAccessIssue=false, reportOptionalMemberAccess=false, reportGeneralTypeIssues=false, reportArgumentType=false, reportCallIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

import hashlib
from pathlib import Path

import openpyxl
import pytest
from openpyxl.chart import BarChart, Reference

from backend.app.documents.excel.reader import ExcelReadError, read_excel_snapshot


def _make_workbook(path: Path) -> None:
    workbook = openpyxl.Workbook()
    orders = workbook.active
    assert orders is not None
    orders.title = "Orders"
    orders.append(["order_id", "department", "amount", "double_amount"])
    orders.append(["A-1", "Sales", 10, "=C2*2"])
    orders.append(["A-2", "Ops", 20, "=C3*2"])

    summary = workbook.create_sheet("Summary")
    summary.append(["department", "amount"])
    summary.append(["Sales", "=SUMIF(Orders!B2:B3,A2,Orders!C2:C3)"])

    chart = BarChart()
    chart.title = "Amount by order"
    chart.add_data(Reference(orders, min_col=3, min_row=1, max_row=3), titles_from_data=True)
    chart.set_categories(Reference(orders, min_col=1, min_row=2, max_row=3))
    orders.add_chart(chart, "F2")
    workbook.save(path)
    workbook.close()


def test_excel_snapshot_locates_sheets_cells_formulas_and_charts(
    tmp_path: Path,
) -> None:
    path = tmp_path / "source.xlsx"
    _make_workbook(path)
    original = path.read_bytes()

    snapshot = read_excel_snapshot(path)

    assert snapshot.format == "xlsx"
    assert snapshot.content_hash == hashlib.sha256(original).hexdigest()
    assert snapshot.metadata["sheet_count"] == 2
    assert path.read_bytes() == original

    sheets = snapshot.metadata["sheets"]
    orders_meta = next(item for item in sheets if item["name"] == "Orders")
    assert orders_meta["max_row"] == 3
    assert orders_meta["max_column"] == 4
    assert orders_meta["chart_count"] == 1
    assert orders_meta["charts"][0]["title"] == "Amount by order"
    assert (
        orders_meta["charts"][0]["series"][0]["category_ref"]
        == "'Orders'!$A$2:$A$3"
    )
    assert orders_meta["formula_cells"] == [
        {"cell": "D2", "formula": "=C2*2", "cached_value": None},
        {"cell": "D3", "formula": "=C3*2", "cached_value": None},
    ]

    cell = next(
        block
        for block in snapshot.blocks
        if block.locator.get("sheet") == "Orders"
        and block.locator.get("cell") == "C2"
    )
    assert cell.text == "10"
    assert cell.locator == {
        "sheet": "Orders",
        "cell": "C2",
        "row": 2,
        "column": 3,
    }
    assert cell.attributes["value_type"] == "n"

    orders_table = next(
        table for table in snapshot.tables if table.locator["sheet"] == "Orders"
    )
    assert orders_table.rows[0] == [
        "order_id",
        "department",
        "amount",
        "double_amount",
    ]
    assert orders_table.rows[1][3] == "=C2*2"

    assert read_excel_snapshot(path) == snapshot


def test_excel_reader_rejects_workbooks_above_total_row_limit(
    tmp_path: Path,
) -> None:
    path = tmp_path / "too-large.xlsx"
    workbook = openpyxl.Workbook()
    worksheet = workbook.active
    assert worksheet is not None
    worksheet.cell(row=100_001, column=1, value="last")
    workbook.save(path)
    workbook.close()

    with pytest.raises(ExcelReadError) as error:
        read_excel_snapshot(path)

    assert error.value.code == "EXCEL_ROW_LIMIT"

