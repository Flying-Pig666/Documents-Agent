from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import Field

from app.api.schemas.common import ContractModel

PreviewKind = Literal["pages", "table", "text", "image"]
WarningSeverity = Literal["info", "warning", "error"]
TableCellType = Literal["text", "number", "date", "boolean", "empty"]
TextBlockKind = Literal[
    "heading",
    "paragraph",
    "list_item",
    "code",
    "quote",
    "divider",
]


class PreviewWarning(ContractModel):
    code: str
    message: str
    severity: WarningSeverity


class PreviewPageEntry(ContractModel):
    page: int = Field(ge=1)
    label: str
    thumbnail_url: str
    width: int | None = Field(default=None, ge=1)
    height: int | None = Field(default=None, ge=1)


class PreviewSheetSummary(ContractModel):
    name: str
    index: int = Field(ge=0)
    row_count: int = Field(ge=0)
    column_count: int = Field(ge=0)


class PreviewTextBlock(ContractModel):
    block_id: str
    kind: TextBlockKind
    level: int | None = Field(default=None, ge=1, le=6)
    text: str
    source_line: int = Field(ge=1)


class PreviewTableColumn(ContractModel):
    key: str
    title: str
    type: TableCellType


class PreviewColumnStatistics(ContractModel):
    key: str
    title: str
    type: TableCellType
    non_empty_count: int = Field(ge=0)
    missing_count: int = Field(ge=0)
    numeric_count: int = Field(ge=0)
    min: float | None = None
    max: float | None = None
    sum: float | None = None
    average: float | None = None


class PreviewTableStatistics(ContractModel):
    row_count: int = Field(ge=0)
    column_count: int = Field(ge=0)
    filled_cell_count: int = Field(ge=0)
    empty_cell_count: int = Field(ge=0)
    numeric_cell_count: int = Field(ge=0)
    columns: list[PreviewColumnStatistics] = Field(
        default_factory=list[PreviewColumnStatistics],
    )


class PreviewTablePage(ContractModel):
    columns: list[PreviewTableColumn]
    rows: list[list[str]]
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    total_rows: int = Field(ge=0)
    next_cursor: str | None = None
    sheet_name: str | None = None
    header_truncated: bool = False
    statistics: PreviewTableStatistics


class PreviewOcrRegion(ContractModel):
    text: str
    confidence: float = Field(ge=0.0, le=1.0)
    x: float = Field(ge=0.0, le=1.0)
    y: float = Field(ge=0.0, le=1.0)
    width: float = Field(ge=0.0, le=1.0)
    height: float = Field(ge=0.0, le=1.0)


class PreviewImageMeta(ContractModel):
    thumbnail_url: str
    large_url: str | None = None
    logical_width: int = Field(ge=1)
    logical_height: int = Field(ge=1)
    source_width: int | None = Field(default=None, ge=1)
    source_height: int | None = Field(default=None, ge=1)
    orientation: int | None = None
    color_mode: str | None = None
    has_alpha: bool | None = None
    ocr_regions: list[PreviewOcrRegion] = Field(
        default_factory=list[PreviewOcrRegion],
    )


class PreviewConversionNote(ContractModel):
    source_format: str
    target_format: str
    fidelity: str | None = None
    losses: list[str] = Field(default_factory=list[str])


class PreviewManifest(ContractModel):
    artifact_id: UUID
    kind: PreviewKind
    content_sha256: str
    page_count: int | None = Field(default=None, ge=0)
    pages: list[PreviewPageEntry] = Field(default_factory=list[PreviewPageEntry])
    sheets: list[PreviewSheetSummary] = Field(
        default_factory=list[PreviewSheetSummary],
    )
    text_blocks: list[PreviewTextBlock] = Field(
        default_factory=list[PreviewTextBlock],
    )
    table: PreviewTablePage | None = None
    image: PreviewImageMeta | None = None
    warnings: list[PreviewWarning] = Field(default_factory=list[PreviewWarning])
    conversion: PreviewConversionNote | None = None
