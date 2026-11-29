# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportAttributeAccessIssue=false, reportGeneralTypeIssues=false, reportOptionalMemberAccess=false, reportOperatorIssue=false
"""Read-only PPTX extraction adapters."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from pptx import Presentation
from pydantic import BaseModel, Field

from .common import (
    CODE_FILE_NOT_FOUND,
    CODE_PROCESSING_ERROR,
    CODE_UNSUPPORTED_FORMAT,
    ToolMeta,
    fail,
    make_result,
)


def _calculate_sha256(file_path: Path) -> str:
    sha256_hash = hashlib.sha256()
    with open(file_path, "rb") as file_handle:
        for byte_block in iter(lambda: file_handle.read(4096), b""):
            sha256_hash.update(byte_block)
    return sha256_hash.hexdigest()


class PptExtractTextParams(BaseModel):
    pptx_path: str = Field(..., description="staging 中 .pptx 文件的路径字符串")


PPT_EXTRACT_TEXT_META = ToolMeta(
    name="ppt_extract_text",
    description="提取 PPT 每页的文本、表格、形状坐标、备注，并检测 SmartArt/动画。",
    parameters_schema=PptExtractTextParams.model_json_schema(),
)


def ppt_extract_text(pptx_path: str) -> dict[str, Any]:
    """Extract slide text, tables, stable IDs, notes, and warnings."""
    path = Path(pptx_path)
    if not path.exists():
        return fail(CODE_FILE_NOT_FOUND, f"PPT 文件不存在: {pptx_path}")
    if path.suffix.lower() != ".pptx":
        return fail(CODE_UNSUPPORTED_FORMAT, f"不是 .pptx 文件: {pptx_path}")

    try:
        hash_before = _calculate_sha256(path)
        presentation = Presentation(str(path))
        slides_data: list[dict[str, Any]] = []
        warnings: list[str] = []

        for slide_index, slide in enumerate(presentation.slides):
            texts: list[str] = []
            shapes_data: list[dict[str, Any]] = []
            tables: list[dict[str, Any]] = []

            notes_text = ""
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes_text = slide.notes_slide.notes_text_frame.text.strip()

            slide_xml = slide.element.xml
            if "dgm" in slide_xml:
                warnings.append(
                    f"第 {slide_index} 页包含 SmartArt 图形，无法完全确认渲染效果。",
                )
            if "<p:timing>" in slide_xml:
                warnings.append(
                    f"第 {slide_index} 页包含动画效果，无法确认最终播放状态。",
                )

            for shape in slide.shapes:
                shapes_data.append(
                    {
                        "shape_id": shape.shape_id,
                        "name": shape.name,
                        "shape_type": str(shape.shape_type),
                        "left": shape.left,
                        "top": shape.top,
                        "width": shape.width,
                        "height": shape.height,
                    },
                )

                if getattr(shape, "has_text_frame", False):
                    for paragraph in shape.text_frame.paragraphs:
                        text = paragraph.text.strip()
                        if text:
                            texts.append(text)

                if getattr(shape, "has_table", False):
                    rows = [[cell.text.strip() for cell in row.cells] for row in shape.table.rows]
                    tables.append(
                        {
                            "shape_id": shape.shape_id,
                            "rows": rows,
                        },
                    )
                    texts.extend(cell for row in rows for cell in row if cell)

            slides_data.append(
                {
                    "slide_index": slide_index,
                    "slide_id": slide.slide_id,
                    "texts": texts,
                    "notes": notes_text,
                    "shapes": shapes_data,
                    "tables": tables,
                },
            )

        hash_after = _calculate_sha256(path)
        if hash_before != hash_after:
            return fail(CODE_PROCESSING_ERROR, "原 PPT 文件哈希发生变化！")

        return make_result(
            data={
                "file_hash": hash_before,
                "slide_count": len(slides_data),
                "slides": slides_data,
                "warnings": warnings,
            },
        )
    except Exception as exc:  # noqa: BLE001
        return fail(CODE_PROCESSING_ERROR, f"PPT 读取失败: {exc}")
