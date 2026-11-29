# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportAttributeAccessIssue=false
"""PyMuPDF-backed electronic PDF extraction."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pymupdf

from app.documents.snapshot import (
    DocumentBlock,
    DocumentSnapshot,
    DocumentToolError,
)

MAX_PDF_PAGES = 200


class PdfReadError(DocumentToolError):
    """Raised when a PDF cannot be read safely."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _block_text(block: dict[str, Any]) -> str:
    lines = block.get("lines", [])
    line_texts: list[str] = []
    for line in lines:
        spans = line.get("spans", [])
        text = "".join(str(span.get("text", "")) for span in spans).strip()
        if text:
            line_texts.append(text)
    return "\n".join(line_texts)


def read_pdf_snapshot(path: str | Path) -> DocumentSnapshot:
    """Extract page-aware text blocks in PyMuPDF's deterministic reading order."""
    source = Path(path)
    if not source.is_file():
        raise PdfReadError("FILE_NOT_FOUND", f"PDF file does not exist: {source.name}")
    if source.suffix.lower() != ".pdf":
        raise PdfReadError("UNSUPPORTED_FORMAT", "Expected a .pdf file")

    hash_before = _sha256(source)
    blocks: list[DocumentBlock] = []
    warnings: list[str] = []
    page_sizes: list[dict[str, float]] = []
    try:
        with pymupdf.open(source) as document:
            page_count = len(document)
            if page_count > MAX_PDF_PAGES:
                raise PdfReadError(
                    "PDF_PAGE_LIMIT",
                    f"PDF has {page_count} pages; maximum is {MAX_PDF_PAGES}",
                )

            for page_index in range(page_count):
                page = document.load_page(page_index)
                rect = page.rect
                page_sizes.append(
                    {
                        "page": page_index + 1,
                        "width": round(rect.width, 2),
                        "height": round(rect.height, 2),
                        "rotation": page.rotation,
                    },
                )
                page_dict = page.get_text("dict", sort=True)
                reading_order = 0
                for raw_block in page_dict.get("blocks", []):
                    if int(raw_block.get("type", -1)) != 0:
                        continue
                    text = _block_text(raw_block)
                    if not text:
                        continue
                    bbox = [round(float(value), 2) for value in raw_block.get("bbox", [])]
                    blocks.append(
                        DocumentBlock(
                            id=f"page-{page_index + 1}-block-{reading_order}",
                            kind="text_span",
                            text=text,
                            locator={
                                "page_number": page_index + 1,
                                "page_index": page_index,
                                "bbox": bbox,
                                "reading_order": reading_order,
                            },
                        ),
                    )
                    reading_order += 1
                if reading_order == 0:
                    warnings.append(f"NO_TEXT_PAGE:{page_index + 1}")
    except PdfReadError:
        raise
    except Exception as exc:
        raise PdfReadError("PDF_READ_FAILED", f"PDF extraction failed: {exc}") from exc

    if _sha256(source) != hash_before:
        raise PdfReadError("SOURCE_CHANGED", "PDF source changed while it was being read")

    return DocumentSnapshot(
        format="pdf",
        content_hash=hash_before,
        metadata={
            "total_pages": page_count,
            "page_sizes": page_sizes,
            "read_only": True,
        },
        blocks=blocks,
        warnings=warnings,
    )
