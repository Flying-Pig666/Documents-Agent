# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportAttributeAccessIssue=false, reportGeneralTypeIssues=false, reportOptionalMemberAccess=false, reportOperatorIssue=false
"""BE3 PPT 文档适配工具。

提取幻灯片、形状坐标、备注，检测 SmartArt/动画并告警，支持哈希校验。
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from pptx import Presentation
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


class PptExtractTextParams(BaseModel):
    """PPT 文本提取参数。"""
    pptx_path: str = Field(..., description="staging 中 .pptx 文件的路径字符串")


class PptGenerateFromOutlineParams(BaseModel):
    """从大纲生成新 PPT 的参数。"""
    output_path: str = Field(..., description="新 .pptx 输出路径")
    title: str = Field(..., min_length=1, description="封面标题")
    slides: list[dict[str, Any]] = Field(
        default_factory=list,
        description=(
            "内容页列表；每页形如 "
            '{"title": "...", "bullets": ["...", "..."]}'
        ),
    )


PPT_EXTRACT_TEXT_META = ToolMeta(
    name="ppt_extract_text",
    description="提取 PPT 每页的文本、形状坐标、备注，以及检测 SmartArt/动画并告警。",
    parameters_schema=PptExtractTextParams.model_json_schema(),
)

PPT_GENERATE_FROM_OUTLINE_META = ToolMeta(
    name="ppt_generate_from_outline",
    description="根据标题和内容页大纲生成新的 .pptx 文件。",
    parameters_schema=PptGenerateFromOutlineParams.model_json_schema(),
)


def ppt_extract_text(pptx_path: str) -> dict[str, Any]:
    """提取 PPT 文本、形状坐标、备注，并检测特殊对象。"""
    path = Path(pptx_path)
    if not path.exists():
        return fail(CODE_FILE_NOT_FOUND, f"PPT 文件不存在: {pptx_path}")
    if path.suffix.lower() != ".pptx":
        return fail(CODE_UNSUPPORTED_FORMAT, f"不是 .pptx 文件: {pptx_path}")

    try:
        hash_before = _calculate_sha256(path)
        prs = Presentation(str(path))
        slides_data: list[dict[str, Any]] = []
        warnings: list[str] = []

        for s_idx, slide in enumerate(prs.slides):
            texts: list[str] = []
            shapes_data: list[dict[str, Any]] = []

            # 获取备注
            notes_text = ""
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes_text = slide.notes_slide.notes_text_frame.text.strip()

            # 检查 XML 中是否包含 SmartArt (dgm 命名空间) 或 动画 (p:timing)
            slide_xml = slide.element.xml
            if "dgm" in slide_xml:
                warnings.append(f"第 {s_idx} 页包含 SmartArt 图形，无法完全确认渲染效果。")
            if "<p:timing>" in slide_xml:
                warnings.append(f"第 {s_idx} 页包含动画效果，无法确认最终播放状态。")

            for shape in slide.shapes:
                # 提取形状坐标和尺寸
                shape_info = {
                    "name": shape.name,
                    "shape_type": str(shape.shape_type),
                    "left": shape.left,
                    "top": shape.top,
                    "width": shape.width,
                    "height": shape.height,
                }
                shapes_data.append(shape_info)

                if getattr(shape, "has_text_frame", False):
                    for para in shape.text_frame.paragraphs:
                        text = para.text.strip()
                        if text:
                            texts.append(text)

            slides_data.append(
                {
                    "slide_index": s_idx,
                    "texts": texts,
                    "notes": notes_text,
                    "shapes": shapes_data,
                }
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
            }
        )
    except Exception as exc:  # noqa: BLE001
        return fail(CODE_PROCESSING_ERROR, f"PPT 读取失败: {exc}")


def ppt_generate_from_outline(
    output_path: str,
    title: str,
    slides: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """从大纲生成新 PPT。"""
    dst = Path(output_path)
    if dst.suffix.lower() != ".pptx":
        return fail(CODE_INVALID_ARGUMENT, "输出路径必须为 .pptx")

    slides = slides or []

    try:
        prs = Presentation()

        # 封面：layout 0 通常是 Title Slide
        cover_layout = prs.slide_layouts[0]
        cover = prs.slides.add_slide(cover_layout)
        if cover.shapes.title:
            cover.shapes.title.text = title

        # 内容页：layout 1 通常是 Title and Content
        content_layout = prs.slide_layouts[1]
        for item in slides:
            s_title = str(item.get("title", ""))
            bullets = item.get("bullets", [])
            if not isinstance(bullets, list):
                bullets = [str(bullets)]

            slide = prs.slides.add_slide(content_layout)
            if slide.shapes.title:
                slide.shapes.title.text = s_title

            if len(slide.placeholders) > 1:
                body = slide.placeholders[1]
                if body.has_text_frame:
                    tf = body.text_frame
                    tf.clear()
                    first = True
                    for bullet in bullets:
                        p = tf.paragraphs[0] if first else tf.add_paragraph()
                        p.text = str(bullet)
                        p.level = 0
                        first = False

        dst.parent.mkdir(parents=True, exist_ok=True)
        prs.save(str(dst))

        return make_result(
            data={
                "output_path": str(dst),
                "title": title,
                "slide_count": 1 + len(slides),
                "size_bytes": dst.stat().st_size,
            }
        )
    except Exception as exc:  # noqa: BLE001
        return fail(CODE_PROCESSING_ERROR, f"PPT 生成失败: {exc}")