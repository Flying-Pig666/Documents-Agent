"""Registry-facing specifications for BE3 document tools."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.documents.excel.editor import ExcelTransformPlan
from app.documents.ppt.editor import PowerPointEditPlan
from app.documents.word.editor import WordEditPlan


class DocumentToolSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    description: str
    request_schema: dict[str, Any]


class ReadToolRequest(BaseModel):
    source_path: str
    workspace_root: str | None = None


class EditToolRequest(BaseModel):
    source_path: str
    output_path: str
    workspace_root: str
    plan: dict[str, Any]


class ExcelTransformToolRequest(EditToolRequest):
    recalculate: bool = False
    recalculator: str | None = Field(
        default=None,
        description="Optional named internal recalculator; not a path.",
    )


def _spec(
    name: str,
    description: str,
    schema: dict[str, Any],
) -> DocumentToolSpec:
    return DocumentToolSpec(
        name=name,
        description=description,
        request_schema=schema,
    )


_WORD_PLAN_SCHEMA = WordEditPlan.model_json_schema()
_EXCEL_PLAN_SCHEMA = ExcelTransformPlan.model_json_schema()
_PPT_PLAN_SCHEMA = PowerPointEditPlan.model_json_schema()

DOCUMENT_TOOL_SPECS: dict[str, DocumentToolSpec] = {
    "pdf.read": _spec(
        "pdf.read",
        "Extract page-aware electronic PDF text and coordinates without modifying the source.",
        ReadToolRequest.model_json_schema(),
    ),
    "word.read": _spec(
        "word.read",
        "Read DOCX body, tables, styles, headers, footers, and TOC locators.",
        ReadToolRequest.model_json_schema(),
    ),
    "word.edit": _spec(
        "word.edit",
        "Apply controlled DOCX text, table, header, and footer replacements to a new file.",
        EditToolRequest.model_json_schema() | {"x-plan-schema": _WORD_PLAN_SCHEMA},
    ),
    "word.format": _spec(
        "word.format",
        "Apply controlled DOCX paragraph, run font, alignment, spacing, and margin formatting.",
        EditToolRequest.model_json_schema() | {"x-plan-schema": _WORD_PLAN_SCHEMA},
    ),
    "excel.read": _spec(
        "excel.read",
        "Read XLSX sheets, cells, formula caches, merged ranges, and chart relationships.",
        ReadToolRequest.model_json_schema(),
    ),
    "excel.transform": _spec(
        "excel.transform",
        "Clean, deduplicate, filter, sort, summarize, chart, and verify a new XLSX workbook.",
        ExcelTransformToolRequest.model_json_schema()
        | {"x-plan-schema": _EXCEL_PLAN_SCHEMA},
    ),
    "ppt.read": _spec(
        "ppt.read",
        "Read PPTX slides, shapes, tables, notes, and complex-object warnings.",
        ReadToolRequest.model_json_schema(),
    ),
    "ppt.edit": _spec(
        "ppt.edit",
        "Edit PPTX text, pictures, notes, and shapes in a new presentation.",
        EditToolRequest.model_json_schema() | {"x-plan-schema": _PPT_PLAN_SCHEMA},
    ),
    "ppt.layout": _spec(
        "ppt.layout",
        "Add, delete, reorder, align, and theme PPTX slides in a new presentation.",
        EditToolRequest.model_json_schema() | {"x-plan-schema": _PPT_PLAN_SCHEMA},
    ),
}
