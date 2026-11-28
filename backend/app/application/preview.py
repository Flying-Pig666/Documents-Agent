from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast
from uuid import UUID

from sqlalchemy.orm import Session

from app.api.errors import ErrorCode
from app.api.schemas.preview import (
    PreviewColumnStatistics,
    PreviewImageMeta,
    PreviewManifest,
    PreviewPageEntry,
    PreviewTableColumn,
    PreviewTablePage,
    PreviewTableStatistics,
    PreviewTextBlock,
    PreviewWarning,
    TableCellType,
)
from app.documents.images.models import (
    DecodedImage,
    ImageInspectionError,
    ImageLimits,
)
from app.documents.images.worker import decode_image_in_process
from app.documents.tables.csv_adapter import (
    CsvDialectUncertainError,
    CsvDocument,
    parse_csv_document,
)
from app.documents.text.decoder import TextDecodingError, decode_text
from app.documents.text.document import parse_text_document
from app.documents.text.markdown import parse_markdown_document
from app.infrastructure.db.models.artifact import Artifact
from app.infrastructure.paths import PathForbiddenError, resolve_relative_path
from app.settings import AppSettings

_PREVIEWABLE_KINDS = frozenset(
    {"result", "intermediate", "page_image", "preview", "export"},
)
_IMAGE_FORMATS = frozenset({"png", "jpeg", "jpg", "webp"})
_TABLE_PAGE_SIZE = 100
_BOOLEAN_VALUES = frozenset({"true", "false", "yes", "no", "是", "否"})


class PreviewArtifactNotFoundError(LookupError):
    pass


class PreviewArtifactDeletedError(LookupError):
    pass


class PreviewArtifactUnavailableError(LookupError):
    pass


class PreviewUnsupportedError(LookupError):
    pass


class PreviewPageNotFoundError(LookupError):
    pass


class PreviewContentError(ValueError):
    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        details: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


@dataclass(frozen=True, slots=True)
class PreviewPageContent:
    content: bytes
    media_type: str
    sha256: str


@dataclass(frozen=True, slots=True)
class _ResolvedArtifact:
    artifact_id: UUID
    artifact_format: str
    content_sha256: str
    path: Path


class PreviewService:
    def __init__(self, session: Session, settings: AppSettings) -> None:
        self._session = session
        self._settings = settings

    def manifest(self, artifact_id: UUID) -> PreviewManifest:
        resolved = self._resolve_artifact(artifact_id)
        artifact_format = resolved.artifact_format

        if artifact_format == "csv":
            table = self._table_page(resolved, page=1)
            page_count = max(1, math.ceil(table.total_rows / table.page_size))
            return PreviewManifest(
                artifact_id=resolved.artifact_id,
                kind="table",
                content_sha256=resolved.content_sha256,
                page_count=page_count,
                table=table,
            )

        if artifact_format in _IMAGE_FORMATS:
            decoded = self._decode_image(resolved)
            page_url = self._page_url(resolved.artifact_id, 1)
            return PreviewManifest(
                artifact_id=resolved.artifact_id,
                kind="image",
                content_sha256=resolved.content_sha256,
                page_count=1,
                pages=[
                    PreviewPageEntry(
                        page=1,
                        label="原图",
                        thumbnail_url=page_url,
                        width=decoded.thumbnail_width,
                        height=decoded.thumbnail_height,
                    ),
                ],
                image=PreviewImageMeta(
                    thumbnail_url=page_url,
                    large_url=None,
                    logical_width=decoded.probe.logical_width,
                    logical_height=decoded.probe.logical_height,
                    source_width=decoded.probe.source_width,
                    source_height=decoded.probe.source_height,
                    orientation=decoded.probe.orientation,
                    color_mode=decoded.probe.color_mode,
                    has_alpha=decoded.probe.has_alpha,
                ),
            )

        if artifact_format in {"md", "txt"}:
            return self._text_manifest(resolved)

        raise PreviewUnsupportedError(artifact_format)

    def page(
        self,
        artifact_id: UUID,
        page: int,
        *,
        sheet: str | None = None,
    ) -> PreviewTablePage | PreviewPageContent:
        del sheet
        resolved = self._resolve_artifact(artifact_id)
        if resolved.artifact_format == "csv":
            return self._table_page(resolved, page=page)
        if resolved.artifact_format in _IMAGE_FORMATS:
            if page != 1:
                raise PreviewPageNotFoundError(str(page))
            decoded = self._decode_image(resolved)
            return PreviewPageContent(
                content=decoded.thumbnail,
                media_type="image/png",
                sha256=resolved.content_sha256,
            )
        raise PreviewUnsupportedError(resolved.artifact_format)

    def _resolve_artifact(self, artifact_id: UUID) -> _ResolvedArtifact:
        artifact = self._session.get(Artifact, str(artifact_id))
        if artifact is None:
            raise PreviewArtifactNotFoundError(str(artifact_id))
        if artifact.state == "deleted":
            raise PreviewArtifactDeletedError(str(artifact_id))
        if artifact.state != "published" or artifact.kind not in _PREVIEWABLE_KINDS:
            raise PreviewArtifactUnavailableError(str(artifact_id))
        try:
            path = resolve_relative_path(
                self._settings.data_dir,
                artifact.relative_path,
            )
        except PathForbiddenError as exc:
            raise PreviewArtifactUnavailableError(str(artifact_id)) from exc
        self._verify_file(path, artifact.sha256, artifact.size_bytes)
        return _ResolvedArtifact(
            artifact_id=UUID(artifact.id),
            artifact_format=artifact.format.lower(),
            content_sha256=artifact.sha256,
            path=path,
        )

    @staticmethod
    def _verify_file(path: Path, expected_sha256: str, expected_size: int) -> None:
        try:
            digest = hashlib.sha256()
            size = 0
            with path.open("rb") as source:
                while chunk := source.read(1024 * 1024):
                    size += len(chunk)
                    digest.update(chunk)
        except OSError as exc:
            raise PreviewArtifactUnavailableError(str(path)) from exc
        if size != expected_size or digest.hexdigest() != expected_sha256:
            raise PreviewArtifactUnavailableError(str(path))

    def _table_page(
        self,
        resolved: _ResolvedArtifact,
        *,
        page: int,
    ) -> PreviewTablePage:
        if page < 1:
            raise PreviewPageNotFoundError(str(page))
        try:
            document = parse_csv_document(resolved.path.read_bytes())
        except (OSError, CsvDialectUncertainError) as exc:
            raise PreviewContentError(
                ErrorCode.MALFORMED_FILE,
                "CSV 无法安全解析",
                details=getattr(exc, "details", {}),
            ) from exc

        columns, statistics = self._table_statistics(document)
        start = (page - 1) * _TABLE_PAGE_SIZE
        stop = start + _TABLE_PAGE_SIZE
        rows = [list(record.values) for record in document.records[start:stop]]
        return PreviewTablePage(
            columns=columns,
            rows=rows,
            page=page,
            page_size=_TABLE_PAGE_SIZE,
            total_rows=len(document.records),
            next_cursor=str(page + 1) if stop < len(document.records) else None,
            header_truncated=False,
            statistics=statistics,
        )

    @staticmethod
    def _table_statistics(
        document: CsvDocument,
    ) -> tuple[list[PreviewTableColumn], PreviewTableStatistics]:
        column_stats: list[PreviewColumnStatistics] = []
        for index, title in enumerate(document.column_names):
            values = [record.values[index] for record in document.records]
            non_empty = [value for value in values if value.strip() != ""]
            numbers = [
                number
                for value in non_empty
                if (number := _number_value(value)) is not None
            ]
            key = f"column_{index + 1}"
            column_stats.append(
                PreviewColumnStatistics(
                    key=key,
                    title=title,
                    type=_column_type(non_empty, numbers),
                    non_empty_count=len(non_empty),
                    missing_count=len(values) - len(non_empty),
                    numeric_count=len(numbers),
                    min=min(numbers) if numbers else None,
                    max=max(numbers) if numbers else None,
                    sum=sum(numbers) if numbers else None,
                    average=sum(numbers) / len(numbers) if numbers else None,
                ),
            )

        return (
            [
                PreviewTableColumn(key=item.key, title=item.title, type=item.type)
                for item in column_stats
            ],
            PreviewTableStatistics(
                row_count=len(document.records),
                column_count=len(document.column_names),
                filled_cell_count=sum(item.non_empty_count for item in column_stats),
                empty_cell_count=sum(item.missing_count for item in column_stats),
                numeric_cell_count=sum(item.numeric_count for item in column_stats),
                columns=column_stats,
            ),
        )

    def _text_manifest(self, resolved: _ResolvedArtifact) -> PreviewManifest:
        try:
            decoded = decode_text(resolved.path.read_bytes())
        except (OSError, TextDecodingError) as exc:
            raise PreviewContentError(
                getattr(exc, "code", ErrorCode.MALFORMED_FILE),
                "文本无法安全解码",
                details=getattr(exc, "details", {}),
            ) from exc

        warnings = [
            PreviewWarning(
                code="TEXT_ENCODING_FALLBACK",
                message=f"文本使用 {decoded.encoding} 解码，请核对特殊字符。",
                severity="warning",
            )
            for warning in decoded.warnings
            if warning == "gb18030_fallback"
        ]
        blocks = (
            _markdown_blocks(decoded.text)
            if resolved.artifact_format == "md"
            else _text_blocks(decoded.text)
        )
        return PreviewManifest(
            artifact_id=resolved.artifact_id,
            kind="text",
            content_sha256=resolved.content_sha256,
            text_blocks=blocks,
            warnings=warnings,
        )

    @staticmethod
    def _decode_image(resolved: _ResolvedArtifact) -> DecodedImage:
        try:
            return decode_image_in_process(resolved.path, ImageLimits())
        except ImageInspectionError as exc:
            raise PreviewContentError(
                exc.code,
                exc.message,
                details=exc.details,
            ) from exc

    @staticmethod
    def _page_url(artifact_id: UUID, page: int) -> str:
        return f"/api/v1/artifacts/{artifact_id}/preview/pages/{page}"


def _number_value(value: str) -> float | None:
    candidate = value.strip().replace(",", "")
    if candidate == "":
        return None
    try:
        parsed = float(candidate)
    except ValueError:
        return None
    return parsed if math.isfinite(parsed) else None


def _column_type(values: list[str], numbers: list[float]) -> TableCellType:
    if not values:
        return "empty"
    if len(numbers) == len(values):
        return "number"
    normalized = [value.strip().lower() for value in values]
    if all(value in _BOOLEAN_VALUES for value in normalized):
        return "boolean"
    if all(_is_date(value) for value in normalized):
        return "date"
    return "text"


def _is_date(value: str) -> bool:
    candidate = value.replace("/", "-").split("T", 1)[0].split(" ", 1)[0]
    parts = candidate.split("-")
    if len(parts) != 3:
        return False
    try:
        year, month, day = (int(part) for part in parts)
    except ValueError:
        return False
    return 1900 <= year <= 9999 and 1 <= month <= 12 and 1 <= day <= 31


def _text_blocks(source: str) -> list[PreviewTextBlock]:
    document = parse_text_document(source)
    lines = {line.number: line.text for line in document.lines}
    blocks: list[PreviewTextBlock] = []
    for paragraph in document.paragraphs:
        text = "\n".join(
            lines.get(line_number, "")
            for line_number in range(paragraph.start_line, paragraph.end_line + 1)
        )
        blocks.append(
            PreviewTextBlock(
                block_id=f"block-{len(blocks) + 1}-paragraph",
                kind="paragraph",
                text=text,
                source_line=paragraph.start_line,
            ),
        )
    return blocks


def _markdown_blocks(source: str) -> list[PreviewTextBlock]:
    document = parse_markdown_document(source)
    blocks: list[PreviewTextBlock] = []
    for block in document.blocks:
        raw_level = block.attributes.get("level")
        level = raw_level if isinstance(raw_level, int) and 1 <= raw_level <= 6 else None
        blocks.append(
            PreviewTextBlock(
                block_id=block.id,
                kind=_markdown_kind(block.kind),
                level=level,
                text=block.text,
                source_line=block.start_line,
            ),
        )
    return blocks


def _markdown_kind(kind: str) -> Literal[
    "heading",
    "paragraph",
    "list_item",
    "code",
    "quote",
    "divider",
]:
    mapped = {
        "heading": "heading",
        "paragraph": "paragraph",
        "list": "list_item",
        "blockquote": "quote",
        "fence": "code",
        "code_block": "code",
        "thematic_break": "divider",
        "table": "paragraph",
    }.get(kind, "paragraph")
    return cast(
        Literal[
            "heading",
            "paragraph",
            "list_item",
            "code",
            "quote",
            "divider",
        ],
        mapped,
    )
