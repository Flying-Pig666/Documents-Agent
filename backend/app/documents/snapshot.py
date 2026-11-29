"""Shared structural snapshot returned by read-only office document adapters."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

DocumentFormat = Literal[
    "docx",
    "xlsx",
    "pptx",
    "pdf",
    "csv",
    "md",
    "txt",
    "png",
    "jpeg",
    "jpg",
    "webp",
]

DocumentBlockKind = Literal[
    "heading",
    "paragraph",
    "table",
    "cell",
    "row",
    "section",
    "slide",
    "shape",
    "page",
    "text_span",
    "image_region",
    "template_marker",
    "header",
    "footer",
    "notes",
]


class DocumentBlock(BaseModel):
    """One deterministically located semantic unit."""

    model_config = ConfigDict(extra="forbid")

    id: str
    kind: DocumentBlockKind
    text: str
    locator: dict[str, Any]
    parent_id: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict[str, Any])


class DocumentTable(BaseModel):
    """Structured table retained alongside the linear block stream."""

    model_config = ConfigDict(extra="forbid")

    id: str
    locator: dict[str, Any]
    rows: list[list[str]]


class DocumentSnapshot(BaseModel):
    """Stable, path-free document view consumed by planning and validation."""

    model_config = ConfigDict(extra="forbid")

    schema_version: int = 1
    source_kind: Literal["artifact", "uploaded_file", "staged_file"] = "staged_file"
    source_id: str | None = None
    format: DocumentFormat
    content_hash: str
    metadata: dict[str, Any] = Field(default_factory=dict[str, Any])
    outline: list[DocumentBlock] = Field(default_factory=list[DocumentBlock])
    blocks: list[DocumentBlock] = Field(default_factory=list[DocumentBlock])
    tables: list[DocumentTable] = Field(default_factory=list[DocumentTable])
    warnings: list[str] = Field(default_factory=list[str])


class DocumentToolError(ValueError):
    """Stable error surfaced by BE3 document adapters."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
