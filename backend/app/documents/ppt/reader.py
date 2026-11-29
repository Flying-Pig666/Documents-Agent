# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportAttributeAccessIssue=false, reportGeneralTypeIssues=false, reportOptionalMemberAccess=false
"""Stable PPTX structure extraction."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from pptx import Presentation
from pptx.shapes.base import BaseShape
from pptx.shapes.group import GroupShape

from app.documents.snapshot import (
    DocumentBlock,
    DocumentSnapshot,
    DocumentTable,
    DocumentToolError,
)


class PowerPointReadError(DocumentToolError):
    """Raised when a PPTX cannot be read safely."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _shape_text(shape: BaseShape) -> str:
    if not getattr(shape, "has_text_frame", False):
        return ""
    paragraphs = [
        paragraph.text.strip()
        for paragraph in shape.text_frame.paragraphs
        if paragraph.text.strip()
    ]
    return "\n".join(paragraphs)


def _shape_attributes(shape: BaseShape, z_order: int) -> dict[str, Any]:
    return {
        "name": shape.name,
        "shape_type": str(shape.shape_type),
        "left": int(shape.left),
        "top": int(shape.top),
        "width": int(shape.width),
        "height": int(shape.height),
        "z_order": z_order,
    }


def _walk_shapes(
    shapes: Any,
    *,
    slide_index: int,
    slide_number: int,
    slide_id: int,
    blocks: list[DocumentBlock],
    tables: list[DocumentTable],
    parent_id: str,
    group_path: tuple[int, ...] = (),
) -> None:
    for z_order, shape in enumerate(shapes):
        text = _shape_text(shape)
        path = (*group_path, z_order)
        block_id = (
            f"slide-{slide_index}-shape-"
            + "-".join(str(value) for value in path)
        )
        attributes = _shape_attributes(shape, z_order)
        attributes["shape_path"] = list(path)
        if text:
            blocks.append(
                DocumentBlock(
                    id=block_id,
                    kind="shape",
                    text=text,
                    locator={
                        "slide_index": slide_index,
                        "slide_number": slide_number,
                        "slide_id": slide_id,
                        "shape_id": int(shape.shape_id),
                    },
                    parent_id=parent_id,
                    attributes=attributes,
                ),
            )
        if getattr(shape, "has_table", False):
            rows = [
                [cell.text.strip() for cell in row.cells]
                for row in shape.table.rows
            ]
            tables.append(
                DocumentTable(
                    id=f"{block_id}-table",
                    locator={
                        "slide_index": slide_index,
                        "slide_number": slide_number,
                        "shape_id": int(shape.shape_id),
                    },
                    rows=rows,
                ),
            )
        if isinstance(shape, GroupShape):
            _walk_shapes(
                shape.shapes,
                slide_index=slide_index,
                slide_number=slide_number,
                slide_id=slide_id,
                blocks=blocks,
                tables=tables,
                parent_id=block_id,
                group_path=path,
            )


def _presentation_warnings(presentation: Presentation) -> list[str]:
    warnings: set[str] = set()
    for slide in presentation.slides:
        slide_xml = slide.element.xml
        if "<dgm:" in slide_xml or "dgm:relIds" in slide_xml:
            warnings.add("PPTX_SMARTART_UNVERIFIED")
        if "<p:timing" in slide_xml:
            warnings.add("PPTX_ANIMATION_UNVERIFIED")
        if "<p:video" in slide_xml or "<p:audio" in slide_xml:
            warnings.add("PPTX_MEDIA_UNVERIFIED")
        if "<p:oleObj" in slide_xml or "oleObj" in slide_xml:
            warnings.add("PPTX_EMBEDDED_OBJECT_UNVERIFIED")
    return sorted(warnings)


def read_powerpoint_snapshot(path: str | Path) -> DocumentSnapshot:
    """Extract slides, shape locators, tables, notes, and complex-object warnings."""
    source = Path(path)
    if not source.is_file():
        raise PowerPointReadError(
            "FILE_NOT_FOUND",
            f"PPTX file does not exist: {source.name}",
        )
    if source.suffix.lower() != ".pptx":
        raise PowerPointReadError("UNSUPPORTED_FORMAT", "Expected a .pptx file")

    hash_before = _sha256(source)
    blocks: list[DocumentBlock] = []
    tables: list[DocumentTable] = []
    try:
        presentation = Presentation(str(source))
        slide_metadata: list[dict[str, Any]] = []
        for slide_index, slide in enumerate(presentation.slides):
            slide_id = int(slide.slide_id)
            notes = ""
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes = slide.notes_slide.notes_text_frame.text.strip()
            slide_texts = [
                _shape_text(shape)
                for shape in slide.shapes
                if _shape_text(shape)
            ]
            slide_block_id = f"slide-{slide_index}"
            blocks.append(
                DocumentBlock(
                    id=slide_block_id,
                    kind="slide",
                    text="\n".join([*slide_texts, *([notes] if notes else [])]),
                    locator={
                        "slide_index": slide_index,
                        "slide_number": slide_index + 1,
                        "slide_id": slide_id,
                    },
                    attributes={
                        "layout_name": slide.slide_layout.name,
                        "shape_count": len(slide.shapes),
                    },
                ),
            )
            _walk_shapes(
                slide.shapes,
                slide_index=slide_index,
                slide_number=slide_index + 1,
                slide_id=slide_id,
                blocks=blocks,
                tables=tables,
                parent_id=slide_block_id,
            )
            if notes:
                blocks.append(
                    DocumentBlock(
                        id=f"slide-{slide_index}-notes",
                        kind="notes",
                        text=notes,
                        locator={
                            "slide_index": slide_index,
                            "slide_number": slide_index + 1,
                            "slide_id": slide_id,
                        },
                        parent_id=slide_block_id,
                    ),
                )
            slide_metadata.append(
                {
                    "slide_index": slide_index,
                    "slide_number": slide_index + 1,
                    "slide_id": slide_id,
                    "layout_name": slide.slide_layout.name,
                    "shape_count": len(slide.shapes),
                    "notes": notes,
                    "has_timing": "<p:timing" in slide.element.xml,
                    "has_smartart": "dgm:" in slide.element.xml,
                },
            )
    except Exception as exc:
        raise PowerPointReadError(
            "PPTX_READ_FAILED",
            f"PPTX extraction failed: {exc}",
        ) from exc

    if _sha256(source) != hash_before:
        raise PowerPointReadError(
            "SOURCE_CHANGED",
            "PPTX source changed during read",
        )

    return DocumentSnapshot(
        format="pptx",
        content_hash=hash_before,
        metadata={
            "slide_count": len(presentation.slides),
            "slide_width": int(presentation.slide_width or 0),
            "slide_height": int(presentation.slide_height or 0),
            "slides": slide_metadata,
        },
        blocks=blocks,
        tables=tables,
        warnings=_presentation_warnings(presentation),
    )
