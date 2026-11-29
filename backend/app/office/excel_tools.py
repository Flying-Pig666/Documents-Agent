# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportAttributeAccessIssue=false, reportGeneralTypeIssues=false, reportOptionalMemberAccess=false, reportOperatorIssue=false
"""BE3 Excel 文档适配工具。

提取工作表/区域定位、图表信息、哈希校验，并增加行数限制。
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.utils import get_column_letter
from pydantic import BaseModel, Field

from .common import (
    CODE_FILE_NOT_FOUND,
    CODE_INVALID_ARGUMENT,
    CODE_PROCESSING_ERROR,
    CODE_UNSUPPORTED_FORMAT,
    ToolMeta,
    fail,
    make_result,
)

MAX_ROWS_LIMIT = 100_000


def _calculate_sha256(file_path: Path) -> str:
    """计算文件的 SHA-256 哈希值。"""
    sha256_hash = hashlib.sha256()
    with open(file_path, "rb") as f:
        for byte_block in iter(lambda: f.read(4096), b""):
            sha256_hash.update(byte_block)
    return sha256_hash.hexdigest()


class ExcelReadSummaryParams(BaseModel):
    """Excel 工作簿摘要读取参数。"""

    xlsx_path: str = Field(..., description="staging 中 .xlsx 文件的路径字符串")


EXCEL_READ_SUMMARY_META = ToolMeta(
    name="excel_read_summary",
    description="读取 Excel 工作簿的 sheet、维度、公式单元格、图表关系和文件哈希，限制最大行数。",
    parameters_schema=ExcelReadSummaryParams.model_json_schema(),
)


def _chart_title_text(chart: Any) -> str | None:
    title = getattr(chart, "title", None)
    if title is None:
        return None
    if isinstance(title, str):
        return title or None
    rich = getattr(getattr(title, "tx", None), "rich", None)
    paragraphs = getattr(rich, "p", None) or []
    text = "".join(
        run.t or "" for paragraph in paragraphs for run in (getattr(paragraph, "r", None) or [])
    )
    return text or None


def _reference_formula(reference: Any) -> str | None:
    if reference is None:
        return None
    return getattr(reference, "f", None)


def _series_summary(series: Any) -> dict[str, str | None]:
    label = getattr(series, "tx", None)
    category = getattr(series, "cat", None)
    value = getattr(series, "val", None)
    return {
        "name_ref": _reference_formula(getattr(label, "strRef", None)),
        "category_ref": _reference_formula(
            getattr(category, "numRef", None) or getattr(category, "strRef", None),
        ),
        "value_ref": _reference_formula(getattr(value, "numRef", None)),
    }


def _chart_summary(chart: Any) -> dict[str, Any]:
    return {
        "chart_type": type(chart).__name__,
        "title": _chart_title_text(chart),
        "series": [_series_summary(series) for series in getattr(chart, "series", [])],
    }


def excel_read_summary(xlsx_path: str) -> dict[str, Any]:
    """只读读取工作簿摘要、区域维度和图表。"""
    path = Path(xlsx_path)
    if not path.exists():
        return fail(CODE_FILE_NOT_FOUND, f"Excel 文件不存在: {xlsx_path}")
    if path.suffix.lower() != ".xlsx":
        return fail(CODE_UNSUPPORTED_FORMAT, f"不是 .xlsx 文件: {xlsx_path}")

    workbook: openpyxl.Workbook | None = None
    cached_workbook: openpyxl.Workbook | None = None
    try:
        hash_before = _calculate_sha256(path)
        dimensions_workbook = openpyxl.load_workbook(
            str(path),
            read_only=True,
            data_only=False,
        )
        dimensions: dict[str, tuple[int, int]] = {}
        total_rows = 0
        try:
            for ws in dimensions_workbook.worksheets:
                max_r = ws.max_row or 0
                max_c = ws.max_column or 0
                total_rows += max_r
                if total_rows > MAX_ROWS_LIMIT:
                    return fail(
                        CODE_INVALID_ARGUMENT,
                        f"总行数超过限制 {MAX_ROWS_LIMIT}",
                    )
                dimensions[ws.title] = (max_r, max_c)
        finally:
            dimensions_workbook.close()

        workbook = openpyxl.load_workbook(str(path), data_only=False)
        cached_workbook = openpyxl.load_workbook(str(path), data_only=True)
        sheets_info: list[dict[str, Any]] = []
        for ws in workbook.worksheets:
            max_r, max_c = dimensions.get(ws.title, (0, 0))
            dims = f"A1:{get_column_letter(max_c)}{max_r}" if max_r > 0 and max_c > 0 else "A1:A1"
            charts = [_chart_summary(chart) for chart in getattr(ws, "_charts", [])]
            cached_ws = cached_workbook[ws.title]
            formula_cells = [
                {
                    "cell": cell.coordinate,
                    "formula": cell.value,
                    "cached_value": cached_ws[cell.coordinate].value,
                }
                for row in ws.iter_rows()
                for cell in row
                if cell.data_type == "f"
            ]
            sheets_info.append(
                {
                    "name": ws.title,
                    "dimensions": dims,
                    "max_row": max_r,
                    "max_column": max_c,
                    "chart_count": len(charts),
                    "charts": charts,
                    "formula_cells": formula_cells,
                },
            )

        hash_after = _calculate_sha256(path)

        if hash_before != hash_after:
            return fail(CODE_PROCESSING_ERROR, "原 Excel 文件哈希发生变化！")

        return make_result(
            data={
                "file_hash": hash_before,
                "total_sheets": len(sheets_info),
                "sheets": sheets_info,
            }
        )
    except Exception as exc:  # noqa: BLE001
        return fail(CODE_PROCESSING_ERROR, f"Excel 读取失败: {exc}")
    finally:
        if workbook is not None:
            workbook.close()
        if cached_workbook is not None:
            cached_workbook.close()
