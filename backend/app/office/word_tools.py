# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportAttributeAccessIssue=false, reportGeneralTypeIssues=false, reportOptionalMemberAccess=false, reportOperatorIssue=false
"""BE3 Word 文档适配工具。

提取正文（含样式）、页眉页脚、目录，并进行原文件哈希校验。
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from docx import Document
from pydantic import BaseModel, Field

from backend.app.office.common import (
    CODE_FILE_NOT_FOUND,
    CODE_INVALID_ARGUMENT,
    CODE_PROCESSING_ERROR,
    CODE_UNSUPPORTED_FORMAT,
    ToolMeta,
    fail,
    make_result,
)


def _calculate_sha256(file_path: Path) -> str:
    """计算文件的 SHA-256 哈希值。"""
    sha256_hash = hashlib.sha256()
    with open(file_path, "rb") as f:
        for byte_block in iter(lambda: f.read(4096), b""):
            sha256_hash.update(byte_block)
    return sha256_hash.hexdigest()


class WordExtractTextParams(BaseModel):
    """Word 文本、样式、页眉页脚提取参数。"""
    docx_path: str = Field(..., description="staging 中 .docx 文件的路径字符串")


class WordGenerateFromTextParams(BaseModel):
    """从标题和正文段落生成新 Word 的参数。"""
    output_path: str = Field(..., description="新 .docx 输出路径，不能与源文件相同")
    title: str = Field(..., min_length=1, description="文档标题")
    paragraphs: list[str] = Field(
        default_factory=list,
        description="正文段落列表，按顺序写入",
    )


WORD_EXTRACT_TEXT_META = ToolMeta(
    name="word_extract_text",
    description="提取 Word 文档的段落文本、样式、页眉页脚和目录内容，返回文件哈希校验值。",
    parameters_schema=WordExtractTextParams.model_json_schema(),
)

WORD_GENERATE_FROM_TEXT_META = ToolMeta(
    name="word_generate_from_text",
    description="根据标题和段落列表生成新的 .docx 文件，源文件不被修改。",
    parameters_schema=WordGenerateFromTextParams.model_json_schema(),
)


def word_extract_text(docx_path: str) -> dict[str, Any]:
    """提取 Word 段落、样式、页眉页脚和目录。"""
    path = Path(docx_path)
    if not path.exists():
        return fail(CODE_FILE_NOT_FOUND, f"Word 文件不存在: {docx_path}")
    if path.suffix.lower() != ".docx":
        return fail(CODE_UNSUPPORTED_FORMAT, f"不是 .docx 文件: {docx_path}")

    try:
        hash_before = _calculate_sha256(path)
        doc = Document(str(path))

        # 1. 提取正文及样式，识别目录 (TOC)
        paragraphs_data: list[dict[str, Any]] = []
        for i, p in enumerate(doc.paragraphs):
            text = p.text.strip()
            if not text:
                continue
            
            # 强制转成字符串防止 None，并提取样式名
            style_name = str(p.style.name) if p.style and p.style.name else "Normal"
            # Word 自动生成的目录通常是 "TOC 1", "TOC 2" 等样式
            is_toc = style_name.startswith("TOC") or "TOC" in style_name

            paragraphs_data.append({
                "index": i,
                "text": text,
                "style": style_name,
                "is_toc": is_toc,
                "alignment": str(p.alignment)
            })

        # 2. 提取表格
        tables_data: list[dict[str, Any]] = []
        for t_idx, table in enumerate(doc.tables):
            rows = [[cell.text for cell in row.cells] for row in table.rows]
            tables_data.append({"table_index": t_idx, "rows": rows})

        # 3. 提取页眉和页脚
        # 这里改成 list[dict[str, Any]]，因为里面包含了 int 和 str
        headers_footers: list[dict[str, Any]] = []
        for sec_idx, section in enumerate(doc.sections):
            header_text = "\n".join(p.text for p in section.header.paragraphs if p.text.strip())
            footer_text = "\n".join(p.text for p in section.footer.paragraphs if p.text.strip())
            headers_footers.append({
                "section_index": sec_idx,
                "header": header_text,
                "footer": footer_text
            })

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
            }
        )
    except Exception as exc:  # noqa: BLE001
        return fail(CODE_PROCESSING_ERROR, f"Word 读取失败: {exc}")


def word_generate_from_text(
    output_path: str,
    title: str,
    paragraphs: list[str] | None = None,
) -> dict[str, Any]:
    """生成新的 Word 文件。"""
    dst = Path(output_path)
    if dst.suffix.lower() != ".docx":
        return fail(CODE_INVALID_ARGUMENT, "输出路径必须为 .docx")

    paragraphs = paragraphs or []

    try:
        doc = Document()
        doc.add_heading(title, level=1)
        for text in paragraphs:
            doc.add_paragraph(text)

        dst.parent.mkdir(parents=True, exist_ok=True)
        doc.save(str(dst))

        return make_result(
            data={
                "output_path": str(dst),
                "title": title,
                "paragraph_count": len(paragraphs),
                "size_bytes": dst.stat().st_size,
            }
        )
    except Exception as exc:  # noqa: BLE001
        return fail(CODE_PROCESSING_ERROR, f"Word 生成失败: {exc}")