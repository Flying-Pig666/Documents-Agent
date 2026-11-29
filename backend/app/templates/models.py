from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal

from app.api.schemas.uploads import SupportedFormat


class TemplateMarkerKind(StrEnum):
    FIELD = 'field'
    REPEAT = 'repeat'
    OPTIONAL = 'optional'
    IMAGE = 'image'


MarkerRole = Literal['value', 'start', 'end']


@dataclass(frozen=True, slots=True)
class TemplateLocator:
    part: str
    paragraph_index: int | None = None
    run_start: int | None = None
    run_end: int | None = None
    char_start: int | None = None
    char_end: int | None = None
    table_index: int | None = None
    row_index: int | None = None
    cell_index: int | None = None
    sheet_name: str | None = None
    row_number: int | None = None
    column_number: int | None = None
    unit_start_row: int | None = None
    unit_end_row: int | None = None
    slide_index: int | None = None
    slide_number: int | None = None
    shape_id: int | None = None
    shape_name: str | None = None
    shape_path: tuple[int, ...] = ()

    def as_dict(self) -> dict[str, object]:
        values: dict[str, object] = {'part': self.part}
        for key in (
            'paragraph_index',
            'run_start',
            'run_end',
            'char_start',
            'char_end',
            'table_index',
            'row_index',
            'cell_index',
            'sheet_name',
            'row_number',
            'column_number',
            'unit_start_row',
            'unit_end_row',
            'slide_index',
            'slide_number',
            'shape_id',
            'shape_name',
        ):
            value = getattr(self, key)
            if value is not None:
                values[key] = value
        if self.shape_path:
            values['shape_path'] = list(self.shape_path)
        return values


@dataclass(frozen=True, slots=True)
class TemplateMarker:
    id: str
    kind: TemplateMarkerKind
    name: str
    raw: str
    role: MarkerRole
    locator: TemplateLocator
    unit: str
    attributes: dict[str, object] = field(default_factory=dict[str, object])


@dataclass(frozen=True, slots=True)
class TemplateRelationship:
    part: str
    relationship_id: str
    relationship_type: str
    target: str
    target_mode: str


@dataclass(frozen=True, slots=True)
class TemplateSyntaxIssue:
    code: str
    raw: str
    locator: TemplateLocator


@dataclass(frozen=True, slots=True)
class TemplateManifest:
    format: SupportedFormat
    content_hash: str
    markers: tuple[TemplateMarker, ...]
    marker_counts: dict[str, int]
    warnings: tuple[str, ...] = ()
    relationships: tuple[TemplateRelationship, ...] = ()
    syntax_issues: tuple[TemplateSyntaxIssue, ...] = ()
    schema_version: int = 1
