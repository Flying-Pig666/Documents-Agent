# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportAttributeAccessIssue=false, reportGeneralTypeIssues=false, reportOptionalMemberAccess=false, reportOperatorIssue=false
"""Read-only DOCX extraction adapters."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from docx import Document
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


class WordExtractTextParams(BaseModel):
    docx_path: str = Field(..., description="staging 中 .docx 文件的路径字符串")


WORD_EXTRACT_TEXT_META = ToolMeta(
    name="word_extract_text",
    description="提取 Word 文档的段落文本、样式、表格、页眉页脚和目录内容。",
    parameters_schema=WordExtractTextParams.model_json_schema(),
)


def word_extract_text(docx_path: str) -> dict[str, Any]:
    """Extract DOCX paragraphs, styles, tables, TOC markers, and headers."""
    path = Path(docx_path)
    if not path.exists():
        return fail(CODE_FILE_NOT_FOUND, f"Word 文件不存在: {docx_path}")
    if path.suffix.lower() != ".docx":
        return fail(CODE_UNSUPPORTED_FORMAT, f"不是 .docx 文件: {docx_path}")

    try:
        hash_before = _calculate_sha256(path)
        document = Document(str(path))

        paragraphs_data: list[dict[str, Any]] = []
        for index, paragraph in enumerate(document.paragraphs):
            text = paragraph.text.strip()
            if not text:
                continue
            style_name = (
                str(paragraph.style.name) if paragraph.style and paragraph.style.name else "Normal"
            )
            paragraphs_data.append(
                {
                    "index": index,
                    "text": text,
                    "style": style_name,
                    "is_toc": "TOC" in style_name,
                    "alignment": str(paragraph.alignment),
                },
            )

        tables_data: list[dict[str, Any]] = []
        for table_index, table in enumerate(document.tables):
            rows = [
                [
                    {
                        "row": row_index,
                        "column": column_index,
                        "text": cell.text,
                    }
                    for column_index, cell in enumerate(row.cells)
                ]
                for row_index, row in enumerate(table.rows)
            ]
            tables_data.append(
                {
                    "table_index": table_index,
                    "rows": rows,
                },
            )

        headers_footers: list[dict[str, Any]] = []
        for section_index, section in enumerate(document.sections):
            header_text = "\n".join(
                paragraph.text for paragraph in section.header.paragraphs if paragraph.text.strip()
            )
            footer_text = "\n".join(
                paragraph.text for paragraph in section.footer.paragraphs if paragraph.text.strip()
            )
            headers_footers.append(
                {
                    "section_index": section_index,
                    "header": header_text,
                    "footer": footer_text,
                },
            )

        hash_after = _calculate_sha256(path)
        if hash_before != hash_after:
            return fail(CODE_PROCESSING_ERROR, "原 Word 文件哈希发生变化！")

        return make_result(
            data={
                "file_hash": hash_before,
                "paragraphs": paragraphs_data,
                "tables": tables_data,
                "headers_footers": headers_footers,
                "paragraph_count": len(paragraphs_data),
                "table_count": len(tables_data),
            },
        )
    except Exception as exc:  # noqa: BLE001
        return fail(CODE_PROCESSING_ERROR, f"Word 读取失败: {exc}")
