"""GenerationSpec contract for ``generate_from_scratch`` jobs (T57).

The model never hands the builder free-form text. It returns a structured spec
that this module validates; the compiler then decides whether the target format
can be built directly or must be split into a generation job plus a conversion
job (``Design.md`` 6.10).
"""

from __future__ import annotations

from typing import Self, cast
from uuid import UUID

from pydantic import (
    Field,
    JsonValue,
    TypeAdapter,
    ValidationError,
    field_validator,
    model_validator,
)

from app.api.errors import ErrorCode
from app.api.schemas.common import ContractModel
from app.api.schemas.uploads import SupportedFormat
from app.scheduling.errors import PlanValidationError

MAX_SECTIONS = 40
MAX_TABLE_COLUMNS = 30
MAX_COLLECTION_ITEMS = 100


class GenerationTable(ContractModel):
    columns: list[str] = Field(min_length=1, max_length=MAX_TABLE_COLUMNS)
    rows: list[list[str]] = Field(default_factory=list[list[str]])

    @field_validator("columns")
    @classmethod
    def _columns_must_not_be_blank(cls, value: list[str]) -> list[str]:
        if any(not item.strip() for item in value):
            raise ValueError("table columns must not be blank")
        return value

    @model_validator(mode="after")
    def _row_width_matches_columns(self) -> Self:
        width = len(self.columns)
        for index, row in enumerate(self.rows):
            if len(row) != width:
                raise ValueError(
                    f"table row {index + 1} has {len(row)} cells; expected {width}",
                )
        return self


class GenerationSection(ContractModel):
    heading: str = Field(min_length=1, max_length=200)
    level: int = Field(default=1, ge=1, le=3)
    required_facts: list[str] = Field(default_factory=list[str])
    paragraphs: list[str] = Field(default_factory=list[str])
    bullets: list[str] = Field(default_factory=list[str])
    table: GenerationTable | None = None

    @model_validator(mode="after")
    def _section_has_content(self) -> Self:
        text_items = (
            *self.required_facts,
            *self.paragraphs,
            *self.bullets,
        )
        if any(not item.strip() for item in text_items):
            raise ValueError("section text items must not be blank")
        if not any(item.strip() for item in text_items) and self.table is None:
            raise ValueError("section requires a fact, paragraph, bullet, or table")
        return self


class GenerationStructure(ContractModel):
    sections: list[GenerationSection] = Field(
        default_factory=list[GenerationSection],
        max_length=MAX_SECTIONS,
    )
    tables: list[GenerationTable] = Field(
        default_factory=list[GenerationTable],
        max_length=MAX_COLLECTION_ITEMS,
    )
    slides: list[dict[str, JsonValue]] | None = Field(
        default=None,
        max_length=MAX_COLLECTION_ITEMS,
    )

    @model_validator(mode="after")
    def _structure_has_content_and_unique_headings(self) -> Self:
        headings = [section.heading for section in self.sections]
        if len(set(headings)) != len(headings):
            raise ValueError("section headings must be unique")
        if not self.sections and not self.tables and not self.slides:
            raise ValueError("generation structure must contain content")
        return self


class GenerationTheme(ContractModel):
    name: str = Field(default="plain_business", min_length=1, max_length=100)


class GenerationSpec(ContractModel):
    """A complete, self-contained description of a document built from zero."""

    title: str = Field(min_length=1, max_length=200)
    target_format: SupportedFormat
    source_refs: list[str] = Field(
        default_factory=list[str],
        max_length=MAX_COLLECTION_ITEMS,
    )
    structure: GenerationStructure
    images: list[dict[str, JsonValue]] = Field(
        default_factory=list[dict[str, JsonValue]],
        max_length=MAX_COLLECTION_ITEMS,
    )
    theme: GenerationTheme = Field(default_factory=GenerationTheme)
    constraints: list[str] = Field(
        default_factory=list[str],
        max_length=MAX_COLLECTION_ITEMS,
    )
    verification_assertions: list[str] = Field(
        default_factory=list[str],
        max_length=MAX_COLLECTION_ITEMS,
    )

    # Compatibility fields remain available to compiler inputs emitted by the
    # earlier flat draft, while the serialized builder contract uses Design 6.10.
    source_file_ids: list[UUID] = Field(default_factory=list[UUID])
    style: str | None = Field(default=None, max_length=100)

    @model_validator(mode="before")
    @classmethod
    def _normalize_flat_draft(cls, value: object) -> object:
        if not isinstance(value, dict):
            return value
        data: dict[str, object] = dict(cast("dict[str, object]", value))
        if "structure" not in data and "sections" in data:
            data["structure"] = {"sections": data.pop("sections")}
        if "source_refs" not in data and "source_file_ids" in data:
            source_ids = data["source_file_ids"]
            if isinstance(source_ids, list):
                data["source_refs"] = [
                    str(item) for item in cast("list[object]", source_ids)
                ]
        if "source_file_ids" not in data and isinstance(data.get("source_refs"), list):
            parsed_ids: list[str] = []
            source_refs = cast("list[object]", data["source_refs"])
            for item in source_refs:
                try:
                    parsed_ids.append(str(UUID(str(item))))
                except (TypeError, ValueError):
                    continue
            data["source_file_ids"] = parsed_ids
        if "theme" not in data and isinstance(data.get("style"), str):
            data["theme"] = {"name": data["style"]}
        return data

    @field_validator("source_refs", "constraints", "verification_assertions")
    @classmethod
    def _items_must_not_be_blank(cls, value: list[str]) -> list[str]:
        if any(not item.strip() for item in value):
            raise ValueError("generation text items must not be blank")
        return value

    @property
    def sections(self) -> list[GenerationSection]:
        return self.structure.sections


def _problems(exc: ValidationError) -> list[str]:
    return [
        f"{'.'.join(str(part) for part in error['loc']) or '<root>'}:{error['type']}"
        for error in exc.errors(include_input=False, include_url=False)
    ]


def parse_generation_spec(
    structure: dict[str, JsonValue] | None,
) -> GenerationSpec:
    """Validate a raw generation structure, mapping every failure to one code."""

    if structure is None:
        raise PlanValidationError(
            ErrorCode.GENERATION_SPEC_INVALID,
            "generation spec is required",
            details={"problem": "structure_missing"},
        )
    try:
        return GenerationSpec.model_validate(structure)
    except ValidationError as exc:
        raise PlanValidationError(
            ErrorCode.GENERATION_SPEC_INVALID,
            "generation spec does not match the contract",
            details={"problems": _problems(exc)},
        ) from exc


def spec_is_buildable(spec: GenerationSpec) -> bool:
    """Whether the target format can be built directly, without a conversion."""

    from app.scheduling.compiler import DIRECT_GENERATION_FORMATS

    return spec.target_format in DIRECT_GENERATION_FORMATS


_JSON_OBJECT: TypeAdapter[dict[str, JsonValue]] = TypeAdapter(
    dict[str, JsonValue],
)


def spec_payload(
    spec: GenerationSpec,
    *,
    target_format: SupportedFormat | None = None,
) -> dict[str, JsonValue]:
    """Deterministic, path-free representation handed to the builder."""

    payload: dict[str, object] = {
        "title": spec.title,
        "target_format": (target_format or spec.target_format).value,
        "source_refs": spec.source_refs,
        "structure": {
            "sections": [
                section.model_dump(mode="json") for section in spec.structure.sections
            ],
            "tables": [
                table.model_dump(mode="json") for table in spec.structure.tables
            ],
            "slides": spec.structure.slides,
        },
        "images": spec.images,
        "theme": spec.theme.model_dump(mode="json"),
        "constraints": spec.constraints,
        "verification_assertions": spec.verification_assertions,
        "section_count": len(spec.structure.sections),
    }
    return _JSON_OBJECT.validate_python(payload)
