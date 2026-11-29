"""Excel workbook adapters."""

from .editor import (
    ExcelOperation,
    ExcelTransformError,
    ExcelTransformPlan,
    ExcelTransformResult,
    transform_excel_document,
)
from .reader import ExcelReadError, read_excel_snapshot

__all__ = [
    "ExcelOperation",
    "ExcelReadError",
    "ExcelTransformError",
    "ExcelTransformPlan",
    "ExcelTransformResult",
    "read_excel_snapshot",
    "transform_excel_document",
]
