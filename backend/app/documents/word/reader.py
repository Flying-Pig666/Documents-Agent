# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportAttributeAccessIssue=false, reportGeneralTypeIssues=false, reportOptionalMemberAccess=false, reportPrivateUsage=false, reportUnnecessaryComparison=false
"""Stable DOCX structure extraction."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Literal, cast

from docx import Document
from docx.document import Document as DocumentObject
from docx.enum.text import WD_PARAGRAPH_ALIGNMENT
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.documents.snapshot import (
    DocumentBlock,
    DocumentBlockKind,
    DocumentSnapshot,
    DocumentTable,
    DocumentToolError,
)


class WordReadError(DocumentToolError):
    """Raised when a DOCX cannot be read safely."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _iter_body_items(document: DocumentObject) -> list[Paragraph | Table]:
    items: list[Paragraph | Table] = []
    for child in document.element.body.iterchildren():
        if child.tag == qn("w:p"):
            items.append(Paragraph(child, document))
        elif child.tag == qn("w:tbl"):
            items.append(Table(child, document))
    return items


def _alignment_name(value: WD_PARAGRAPH_ALIGNMENT | None) -> str | None:
    return value.name if value is not None else None


def _number_or_none(value: object) -> float | int | None:
    if isinstance(value, (int, float)):
        return value
    length = getattr(value, "pt", None)
    return float(length) if isinstance(length, (int, float)) else None


def _run_attributes(paragraph: Paragraph) -> list[dict[str, Any]]:
    runs: list[dict[str, Any]] = []
    for run in paragraph.runs:
        size = run.font.size
        color = run.font.color
        runs.append(
            {
                "text": run.text,
                "bold": run.bold,
                "italic": run.italic,
                "underline": run.underline,
                "font_name": run.font.name,
                "size_pt": float(size.pt) if size is not None else None,
                "color_rgb": (
                    str(color.rgb)
                    if color is not None and color.rgb is not None
                    else None
                ),
            },
        )
    return runs


def _word_warnings(document: DocumentObject) -> list[str]:
    xml = document.element.xml
    warnings: list[str] = []
    if "<w:drawing" in xml or "<w:object" in xml or "<w:pict" in xml:
        warnings.append("DOCX_UNSUPPORTED_OBJECT")
    if "<m:oMath" in xml:
        warnings.append("DOCX_FORMULA_PRESERVED")
    if "<w:fldSimple" in xml or "<w:instrText" in xml:
        warnings.append("DOCX_FIELD_PRESERVED")
    return warnings


def _paragraph_attributes(paragraph: Paragraph) -> dict[str, Any]:
    style = paragraph.style
    style_name = style.name if style is not None else None
    style_id = style.style_id if style is not None else None
    paragraph_format = paragraph.paragraph_format
    return {
        "style_name": style_name,
        "style_id": style_id,
        "alignment": _alignment_name(paragraph.alignment),
        "line_spacing": _number_or_none(paragraph_format.line_spacing),
        "space_before_pt": (
            float(paragraph_format.space_before.pt)
            if paragraph_format.space_before is not None
            else None
        ),
        "space_after_pt": (
            float(paragraph_format.space_after.pt)
            if paragraph_format.space_after is not None
            else None
        ),
        "runs": _run_attributes(paragraph),
        "is_toc": bool(style_name and style_name.upper().startswith("TOC")),
    }


def read_word_snapshot(path: str | Path) -> DocumentSnapshot:
    """Read DOCX body, tables, headers, footers, and deterministic locators."""
    source = Path(path)
    if not source.is_file():
        raise WordReadError(
            "FILE_NOT_FOUND",
            f"DOCX file does not exist: {source.name}",
        )
    if source.suffix.lower() != ".docx":
        raise WordReadError("UNSUPPORTED_FORMAT", "Expected a .docx file")

    hash_before = _sha256(source)
    try:
        document = Document(str(source))
        blocks: list[DocumentBlock] = []
        outline: list[DocumentBlock] = []
        tables: list[DocumentTable] = []
        paragraph_cursor = 0
        table_cursor = 0
        for item in _iter_body_items(document):
            if isinstance(item, Paragraph):
                paragraph_index = paragraph_cursor
                paragraph_cursor += 1
                text = item.text.strip()
                if not text:
                    continue
                attributes = _paragraph_attributes(item)
                style_name = attributes.get("style_name")
                is_heading = isinstance(style_name, str) and style_name.lower().startswith(
                    "heading",
                )
                kind: Literal["heading", "paragraph"] = (
                    "heading" if is_heading else "paragraph"
                )
                block = DocumentBlock(
                    id=f"body-p-{paragraph_index}",
                    kind=kind,
                    text=text,
                    locator={
                        "part": "body",
                        "paragraph_index": paragraph_index,
                    },
                    attributes=attributes,
                )
                blocks.append(block)
                if kind == "heading":
                    outline.append(block)
                continue

            table_index = table_cursor
            table_cursor += 1
            rows = [
                [cell.text.strip() for cell in row.cells]
                for row in item.rows
            ]
            blocks.append(
                DocumentBlock(
                    id=f"body-table-{table_index}",
                    kind="table",
                    text="\n".join("\t".join(row) for row in rows),
                    locator={"part": "body", "table_index": table_index},
                    attributes={"row_count": len(rows)},
                ),
            )
            tables.append(
                DocumentTable(
                    id=f"body-table-{table_index}",
                    locator={"part": "body", "table_index": table_index},
                    rows=rows,
                ),
            )

        section_metadata: list[dict[str, Any]] = []
        for section_index, section in enumerate(document.sections):
            section_metadata.append(
                {
                    "section_index": section_index,
                    "page_width_pt": float(section.page_width.pt),
                    "page_height_pt": float(section.page_height.pt),
                    "margins_pt": {
                        "top": float(section.top_margin.pt),
                        "right": float(section.right_margin.pt),
                        "bottom": float(section.bottom_margin.pt),
                        "left": float(section.left_margin.pt),
                    },
                },
            )
            for part_name, part, part_kind in (
                ("header", section.header, "header"),
                ("footer", section.footer, "footer"),
            ):
                part_block_kind = cast(DocumentBlockKind, part_kind)
                for paragraph_index, paragraph in enumerate(part.paragraphs):
                    text = paragraph.text.strip()
                    if not text:
                        continue
                    blocks.append(
                        DocumentBlock(
                            id=(
                                f"section-{section_index}-{part_name}-"
                                f"{paragraph_index}"
                            ),
                            kind=part_block_kind,
                            text=text,
                            locator={
                                "part": part_name,
                                "section_index": section_index,
                                "paragraph_index": paragraph_index,
                            },
                            attributes=_paragraph_attributes(paragraph),
                        ),
                    )
    except Exception as exc:
        raise WordReadError(
            "DOCX_READ_FAILED",
            f"DOCX extraction failed: {exc}",
        ) from exc

    if _sha256(source) != hash_before:
        raise WordReadError("SOURCE_CHANGED", "DOCX source changed during read")

    return DocumentSnapshot(
        format="docx",
        content_hash=hash_before,
        metadata={
            "paragraph_count": len(document.paragraphs),
            "table_count": len(document.tables),
            "section_count": len(document.sections),
            "sections": section_metadata,
        },
        outline=outline,
        blocks=blocks,
        tables=tables,
        warnings=_word_warnings(document),
    )
