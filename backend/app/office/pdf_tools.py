# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportAttributeAccessIssue=false
"""BE3 PDF 文档适配工具（基于 PyMuPDF）。

提取文本、坐标、阅读顺序，并进行文件哈希校验。
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pymupdf
from pydantic import BaseModel, Field

from ..infrastructure.paths import PathForbiddenError, ensure_within
from .common import (
    CODE_FILE_NOT_FOUND,
    CODE_INVALID_ARGUMENT,
    CODE_PROCESSING_ERROR,
    CODE_UNSUPPORTED_FORMAT,
    ToolMeta,
    fail,
    make_result,
)


# ---------------------------------------------------------------------------
# 内部工具函数
# ---------------------------------------------------------------------------
def _calculate_sha256(file_path: Path) -> str:
    """计算文件的 SHA-256 哈希值。"""
    sha256_hash = hashlib.sha256()
    with open(file_path, "rb") as f:
        for byte_block in iter(lambda: f.read(4096), b""):
            sha256_hash.update(byte_block)
    return sha256_hash.hexdigest()


# ---------------------------------------------------------------------------
# 参数模型
# ---------------------------------------------------------------------------
class PdfTextExtractParams(BaseModel):
    """PDF 全文/分页文本提取参数。"""

    pdf_path: str = Field(..., description="staging 中 PDF 文件的路径字符串")
    page_indices: list[int] | None = Field(
        default=None,
        description="要提取的页索引列表（0-based）。不传则提取全部页。",
    )


class PdfRenderPageParams(BaseModel):
    """PDF 指定页渲染为 PNG 的参数。"""

    pdf_path: str = Field(..., description="staging 中 PDF 文件的路径字符串")
    page_index: int = Field(..., ge=0, description="要渲染的页索引，0-based")
    output_path: str = Field(
        ...,
        description="渲染图片输出路径（PNG）。必须与源文件不同。",
    )
    staging_root: str = Field(
        ...,
        description="允许读写 staging 根目录；源路径和输出路径都必须位于其中。",
    )
    scale: float = Field(
        default=2.0,
        gt=0,
        le=10,
        description="渲染缩放倍数，2.0 约等于 144 DPI。",
    )


# ---------------------------------------------------------------------------
# 工具元信息
# ---------------------------------------------------------------------------
PDF_EXTRACT_TEXT_META = ToolMeta(
    name="pdf_extract_text",
    description="提取 PDF 文本内容（含坐标与阅读顺序），并返回文件哈希校验值。",
    parameters_schema=PdfTextExtractParams.model_json_schema(),
)

PDF_RENDER_PAGE_META = ToolMeta(
    name="pdf_render_page",
    description="将 PDF 的指定页渲染为 PNG 图片，写入新路径，源文件不变。",
    parameters_schema=PdfRenderPageParams.model_json_schema(),
)


# ---------------------------------------------------------------------------
# 业务函数
# ---------------------------------------------------------------------------
def pdf_extract_text(
    pdf_path: str,
    page_indices: list[int] | None = None,
) -> dict[str, Any]:
    """提取 PDF 文本、坐标、阅读顺序，并校验原文件哈希不变。"""
    path = Path(pdf_path)
    if not path.exists():
        return fail(CODE_FILE_NOT_FOUND, f"PDF 文件不存在: {pdf_path}")
    if path.suffix.lower() != ".pdf":
        return fail(CODE_UNSUPPORTED_FORMAT, f"不是 PDF 文件: {pdf_path}")

    try:
        # 1. 提取前的哈希
        hash_before = _calculate_sha256(path)

        doc = pymupdf.open(str(path))
        total = len(doc)

        if page_indices is not None:
            if any(i < 0 or i >= total for i in page_indices):
                doc.close()
                return fail(
                    CODE_INVALID_ARGUMENT,
                    f"page_indices 越界；总页数={total}，收到={page_indices}",
                )
            indices = page_indices
        else:
            indices = list(range(total))

        pages: list[dict[str, Any]] = []
        for idx in indices:
            page = doc.load_page(idx)
            # sort=True 会按坐标自动进行阅读顺序排序
            text_dict = page.get_text("dict", sort=True)

            blocks_data = []
            for block in text_dict.get("blocks", []):
                if block.get("type") == 0:  # 纯文本块
                    for line in block.get("lines", []):
                        for span in line.get("spans", []):
                            text = span.get("text", "").strip()
                            if text:
                                blocks_data.append(
                                    {
                                        "text": text,
                                        "bbox": [round(x, 2) for x in span.get("bbox", [])],
                                    }
                                )

            pages.append({"page_index": idx, "blocks": blocks_data})

        # 2. 提取后的哈希
        hash_after = _calculate_sha256(path)
        doc.close()

        if hash_before != hash_after:
            return fail(CODE_PROCESSING_ERROR, "原 PDF 文件哈希发生变化，可能存在意外修改！")

        return make_result(
            data={
                "total_pages": total,
                "file_hash": hash_before,
                "pages": pages,
            }
        )
    except Exception as exc:  # noqa: BLE001
        return fail(CODE_PROCESSING_ERROR, f"PDF 文本提取失败: {exc}")


def pdf_render_page(
    pdf_path: str,
    page_index: int,
    output_path: str,
    staging_root: str,
    scale: float = 2.0,
) -> dict[str, Any]:
    """将 PDF 指定页渲染为 PNG，源文件只读。"""
    src = Path(pdf_path)
    dst = Path(output_path)
    root = Path(staging_root)

    if not src.exists():
        return fail(CODE_FILE_NOT_FOUND, f"PDF 文件不存在: {pdf_path}")
    if src.suffix.lower() != ".pdf":
        return fail(CODE_UNSUPPORTED_FORMAT, f"不是 PDF 文件: {pdf_path}")
    if scale <= 0 or scale > 10:
        return fail(CODE_INVALID_ARGUMENT, "scale 必须在 (0, 10] 范围内")
    if not dst.is_absolute():
        dst = root / dst
    try:
        src = ensure_within(root, src)
        dst = ensure_within(root, dst)
    except PathForbiddenError:
        return fail(CODE_INVALID_ARGUMENT, "源文件和输出文件必须位于 staging 根目录")
    if src == dst:
        return fail(CODE_INVALID_ARGUMENT, "输出路径不能与源文件相同")
    if dst.suffix.lower() != ".png":
        return fail(CODE_INVALID_ARGUMENT, "输出路径必须为 .png")
    if dst.exists():
        return fail(CODE_INVALID_ARGUMENT, "输出路径已存在，拒绝覆盖")

    try:
        hash_before = _calculate_sha256(src)
        with pymupdf.open(str(src)) as doc:
            if page_index < 0 or page_index >= len(doc):
                return fail(
                    CODE_INVALID_ARGUMENT,
                    f"page_index 越界；总页数={len(doc)}，收到={page_index}",
                )

            page = doc.load_page(page_index)
            matrix = pymupdf.Matrix(scale, scale)
            pix = page.get_pixmap(matrix=matrix, alpha=False)

            dst.parent.mkdir(parents=True, exist_ok=True)
            pix.save(str(dst))

        hash_after = _calculate_sha256(src)

        if hash_before != hash_after:
            return fail(CODE_PROCESSING_ERROR, "原 PDF 文件哈希发生变化！")

        return make_result(
            data={
                "output_path": str(dst),
                "page_index": page_index,
                "scale": scale,
                "file_hash": hash_before,
                "size_bytes": dst.stat().st_size,
            }
        )
    except Exception as exc:  # noqa: BLE001
        return fail(CODE_PROCESSING_ERROR, f"PDF 渲染失败: {exc}")
