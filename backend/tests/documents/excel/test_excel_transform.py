# pyright: reportMissingTypeStubs=false, reportAttributeAccessIssue=false, reportOptionalMemberAccess=false, reportGeneralTypeIssues=false, reportArgumentType=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

import hashlib
from pathlib import Path

import openpyxl
import xlsxwriter

from backend.app.documents.excel.editor import (
    ExcelOperation,
    ExcelTransformPlan,
    transform_excel_document,
)


def _make_orders(path: Path) -> None:
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "Orders"
    sheet.append(["order_id", "department", "amount"])
    sheet.append([1, " Sales ", " 10 "])
    sheet.append([1, "Sales", "10"])
    sheet.append([2, "Ops", None])
    sheet.append([3, "Ops", 30])
    sheet.append([4, "Sales", 40])
    workbook.save(path)
    workbook.close()


def test_excel_transform_deduplicates_cleans_filters_sorts_summarizes_and_charts(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.xlsx"
    output = tmp_path / "transformed.xlsx"
    _make_orders(source)
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()

    result = transform_excel_document(
        source,
        output,
        workspace_root=tmp_path,
        plan=ExcelTransformPlan(
            operations=[
                ExcelOperation(operation="clean_whitespace", sheet="Orders"),
                ExcelOperation(
                    operation="drop_duplicates",
                    sheet="Orders",
                    columns=["order_id"],
                ),
                ExcelOperation(
                    operation="fill_missing",
                    sheet="Orders",
                    column="amount",
                    value=0,
                ),
                ExcelOperation(
                    operation="filter_rows",
                    sheet="Orders",
                    column="amount",
                    operator="ge",
                    value=10,
                ),
                ExcelOperation(
                    operation="sort_rows",
                    sheet="Orders",
                    columns=["amount"],
                    ascending=[False],
                ),
                ExcelOperation(
                    operation="group_summary",
                    sheet="Orders",
                    group_by=["department"],
                    aggregations={"amount": ["sum", "count"]},
                    output_sheet="DepartmentSummary",
                ),
                ExcelOperation(
                    operation="add_bar_chart",
                    sheet="DepartmentSummary",
                    title="Department totals",
                    category_column="department",
                    value_columns=["amount_sum"],
                    anchor="D2",
                ),
            ],
            expected_cells={"DepartmentSummary!B2": 50},
        ),
    )

    assert output.is_file()
    assert hashlib.sha256(source.read_bytes()).hexdigest() == source_hash
    assert result.change_count == 7
    assert result.formula_cache_verified is False

    workbook = openpyxl.load_workbook(output, data_only=False)
    orders = workbook["Orders"]
    assert [orders.cell(row=row, column=1).value for row in range(2, 5)] == [4, 3, 1]
    assert [orders.cell(row=row, column=3).value for row in range(2, 5)] == [
        40,
        30,
        "10",
    ]
    assert orders.cell(row=2, column=2).value == "Sales"

    summary = workbook["DepartmentSummary"]
    assert [summary.cell(row=1, column=column).value for column in range(1, 4)] == [
        "department",
        "amount_sum",
        "amount_count",
    ]
    assert [summary.cell(row=row, column=1).value for row in range(2, 4)] == [
        "Sales",
        "Ops",
    ]
    assert [summary.cell(row=row, column=2).value for row in range(2, 4)] == [50, 30]
    assert [summary.cell(row=row, column=3).value for row in range(2, 4)] == [2, 1]
    assert len(summary._charts) == 1
    assert summary._charts[0].title is not None
    workbook.close()


def test_excel_recalculation_verifies_formula_cache_and_expected_cells(
    tmp_path: Path,
) -> None:
    source = tmp_path / "formula.xlsx"
    output = tmp_path / "recalculated.xlsx"
    edited_inputs: list[Path] = []

    workbook = openpyxl.Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "Calc"
    sheet["A1"] = 1
    sheet["B1"] = "=A1+1"
    workbook.save(source)
    workbook.close()

    def recalculate(edited: Path, destination: Path) -> None:
        edited_inputs.append(edited)
        recalculated = xlsxwriter.Workbook(destination)
        worksheet = recalculated.add_worksheet("Calc")
        worksheet.write_number("A1", 1)
        worksheet.write_formula("B1", "=A1+1", None, 2)
        recalculated.close()

    result = transform_excel_document(
        source,
        output,
        workspace_root=tmp_path,
        plan=ExcelTransformPlan(
            operations=[
                ExcelOperation(
                    operation="clean_whitespace",
                    sheet="Calc",
                ),
            ],
            expected_cells={"Calc!B1": 2},
        ),
        recalculate=True,
        recalculator=recalculate,
    )

    assert result.formula_cache_verified is True
    assert result.warnings == []
    assert len(edited_inputs) == 1
    assert output.is_file()

