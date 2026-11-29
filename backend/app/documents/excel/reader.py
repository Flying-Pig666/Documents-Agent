# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportAttributeAccessIssue=false, reportGeneralTypeIssues=false
"""Stable XLSX structure, formula, and chart extraction."""

from __future__ import annotations

import hashlib
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.utils import get_column_letter

from app.documents.snapshot import (
    DocumentBlock,
    DocumentSnapshot,
    DocumentTable,
    DocumentToolError,
)

MAX_EXCEL_ROWS = 100_000


class ExcelReadError(DocumentToolError):
    """Raised when an XLSX workbook cannot be read safely."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _reference_formula(reference: Any) -> str | None:
    if reference is None:
        return None
    value = getattr(reference, "f", None)
    return str(value) if value is not None else None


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


def _chart_title(chart: Any) -> str | None:
    title = getattr(chart, "title", None)
    if title is None:
        return None
    if isinstance(title, str):
        return title or None
    rich = getattr(getattr(title, "tx", None), "rich", None)
    paragraphs = getattr(rich, "p", None) or []
    text = "".join(
        run.t or ""
        for paragraph in paragraphs
        for run in (getattr(paragraph, "r", None) or [])
    )
    return text or None


def _chart_summary(chart: Any) -> dict[str, Any]:
    return {
        "chart_type": type(chart).__name__,
        "title": _chart_title(chart),
        "series": [_series_summary(series) for series in getattr(chart, "series", [])],
    }


def _display_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    return str(value)


def read_excel_snapshot(path: str | Path) -> DocumentSnapshot:
    """Read workbook structure and deterministic cell locators within row limits."""
    source = Path(path)
    if not source.is_file():
        raise ExcelReadError(
            "FILE_NOT_FOUND",
            f"XLSX file does not exist: {source.name}",
        )
    if source.suffix.lower() != ".xlsx":
        raise ExcelReadError("UNSUPPORTED_FORMAT", "Expected an .xlsx file")

    hash_before = _sha256(source)
    dimensions_book: openpyxl.Workbook | None = None
    formula_book: openpyxl.Workbook | None = None
    cached_book: openpyxl.Workbook | None = None
    try:
        dimensions_book = openpyxl.load_workbook(
            source,
            read_only=True,
            data_only=False,
        )
        total_rows = 0
        dimensions: dict[str, tuple[int, int]] = {}
        for worksheet in dimensions_book.worksheets:
            max_row = worksheet.max_row or 0
            max_column = worksheet.max_column or 0
            total_rows += max_row
            dimensions[worksheet.title] = (max_row, max_column)
            if total_rows > MAX_EXCEL_ROWS:
                raise ExcelReadError(
                    "EXCEL_ROW_LIMIT",
                    f"Workbook exceeds the {MAX_EXCEL_ROWS} total row limit",
                )
        dimensions_book.close()
        dimensions_book = None

        formula_book = openpyxl.load_workbook(source, data_only=False)
        cached_book = openpyxl.load_workbook(source, data_only=True)
        blocks: list[DocumentBlock] = []
        tables: list[DocumentTable] = []
        sheet_metadata: list[dict[str, Any]] = []

        for sheet_index, worksheet in enumerate(formula_book.worksheets):
            max_row, max_column = dimensions[worksheet.title]
            cached_sheet = cached_book[worksheet.title]
            blocks.append(
                DocumentBlock(
                    id=f"sheet-{sheet_index}",
                    kind="section",
                    text=worksheet.title,
                    locator={"sheet": worksheet.title, "sheet_index": sheet_index},
                    attributes={
                        "max_row": max_row,
                        "max_column": max_column,
                        "state": worksheet.sheet_state,
                    },
                ),
            )

            table_rows: list[list[str]] = []
            formula_cells: list[dict[str, Any]] = []
            for row in worksheet.iter_rows(
                min_row=1,
                max_row=max_row,
                min_col=1,
                max_col=max_column,
            ):
                row_values = [_display_value(cell.value) for cell in row]
                table_rows.append(row_values)
                for cell in row:
                    if cell.value is None:
                        continue
                    cached_value = cached_sheet[cell.coordinate].value
                    if cell.data_type == "f":
                        formula_cells.append(
                            {
                                "cell": cell.coordinate,
                                "formula": cell.value,
                                "cached_value": cached_value,
                            },
                        )
                    blocks.append(
                        DocumentBlock(
                            id=f"sheet-{sheet_index}-{cell.coordinate}",
                            kind="cell",
                            text=_display_value(cell.value),
                            locator={
                                "sheet": worksheet.title,
                                "cell": cell.coordinate,
                                "row": cell.row,
                                "column": cell.column,
                            },
                            parent_id=f"sheet-{sheet_index}",
                            attributes={
                                "value_type": cell.data_type,
                                "number_format": cell.number_format,
                                "cached_value": cached_value,
                                "is_merged": any(
                                    cell.coordinate in merged_range
                                    for merged_range in worksheet.merged_cells.ranges
                                ),
                            },
                        ),
                    )

            charts = [
                _chart_summary(chart)
                for chart in getattr(worksheet, "_charts", [])
            ]
            dimensions_label = (
                f"A1:{get_column_letter(max_column)}{max_row}"
                if max_row > 0 and max_column > 0
                else "A1:A1"
            )
            sheet_metadata.append(
                {
                    "name": worksheet.title,
                    "index": sheet_index,
                    "state": worksheet.sheet_state,
                    "dimensions": dimensions_label,
                    "max_row": max_row,
                    "max_column": max_column,
                    "chart_count": len(charts),
                    "charts": charts,
                    "formula_cells": formula_cells,
                    "merged_ranges": [
                        str(merged_range)
                        for merged_range in worksheet.merged_cells.ranges
                    ],
                },
            )
            tables.append(
                DocumentTable(
                    id=f"sheet-{sheet_index}-table",
                    locator={"sheet": worksheet.title, "sheet_index": sheet_index},
                    rows=table_rows,
                ),
            )
    except ExcelReadError:
        raise
    except Exception as exc:
        raise ExcelReadError(
            "XLSX_READ_FAILED",
            f"XLSX extraction failed: {exc}",
        ) from exc
    finally:
        if dimensions_book is not None:
            dimensions_book.close()
        if formula_book is not None:
            formula_book.close()
        if cached_book is not None:
            cached_book.close()

    if _sha256(source) != hash_before:
        raise ExcelReadError("SOURCE_CHANGED", "XLSX source changed during read")

    return DocumentSnapshot(
        format="xlsx",
        content_hash=hash_before,
        metadata={
            "sheet_count": len(sheet_metadata),
            "sheets": sheet_metadata,
            "total_rows": total_rows,
        },
        blocks=blocks,
        tables=tables,
    )
