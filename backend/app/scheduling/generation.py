"""GenerationSpec contract for ``generate_from_scratch`` jobs (T57).

The model never hands the builder free-form text. It returns a structured spec
that this module validates; the compiler then decides whether the target format
can be built directly or must be split into a generation job plus a conversion
job (``Design.md`` 5.4 item 6).
"""

from __future__ import annotations

from typing import Self
from uuid import UUID

from pydantic import Field, JsonValue, TypeAdapter, ValidationError, model_validator

from app.api.errors import ErrorCode
from app.api.schemas.common import ContractModel
from app.api.schemas.uploads import SupportedFormat
from app.scheduling.errors import PlanValidationError

MAX_SECTIONS = 40
MAX_TABLE_COLUMNS = 30


class GenerationTable(ContractModel):
    columns: list[str] = Field(min_length=1, max_length=MAX_TABLE_COLUMNS)
    rows: list[list[str]] = Field(default_factory=list[list[str]])

    @model_validator(mode="after")
    def _row_width_matches_columns(self) -> Self:
        width = len(self.columns)
        for index, row in enumerate(self.rows):
            if len(row) != width:
                raise ValueError(
                    f"第 {index + 1} 行的列数与 columns 不一致"
                    f"（{len(row)} != {width}）",
                )
        return self


class GenerationSection(ContractModel):
    heading: str = Field(min_length=1, max_length=200)
    level: int = Field(default=1, ge=1, le=3)
    paragraphs: list[str] = Field(default_factory=list[str])
    bullets: list[str] = Field(default_factory=list[str])
    table: GenerationTable | None = None

    @model_validator(mode="after")
    def _section_has_content(self) -> Self:
        has_text = any(item.strip() for item in self.paragraphs) or bool(self.bullets)
        if not has_text and self.table is None:
            raise ValueError("章节必须包含段落、要点或表格中的至少一项")
        return self


class GenerationSpec(ContractModel):
    """A complete, self-contained description of a document built from zero."""

    title: str = Field(min_length=1, max_length=200)
    target_format: SupportedFormat
    sections: list[GenerationSection] = Field(
        min_length=1,
        max_length=MAX_SECTIONS,
    )
    source_file_ids: list[UUID] = Field(default_factory=list[UUID])
    style: str | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def _unique_headings(self) -> Self:
        headings = [section.heading for section in self.sections]
        if len(set(headings)) != len(headings):
            raise ValueError("章节标题不能重复")
        return self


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
            "从零生成缺少结构化生成规格",
            details={"problem": "structure_missing"},
        )
    try:
        return GenerationSpec.model_validate(structure)
    except ValidationError as exc:
        raise PlanValidationError(
            ErrorCode.GENERATION_SPEC_INVALID,
            "从零生成规格不符合要求的结构",
            details={"problems": _problems(exc)},
        ) from exc


def spec_is_buildable(spec: GenerationSpec) -> bool:
    """Whether the target format can be built directly, without a conversion."""

    from app.scheduling.compiler import DIRECT_GENERATION_FORMATS

    return spec.target_format in DIRECT_GENERATION_FORMATS


_JSON_OBJECT: TypeAdapter[dict[str, JsonValue]] = TypeAdapter(
    dict[str, JsonValue],
)


def spec_payload(spec: GenerationSpec) -> dict[str, JsonValue]:
    """Deterministic, path-free representation handed to the builder."""

    payload: dict[str, object] = {
        "title": spec.title,
        "target_format": spec.target_format.value,
        "style": spec.style,
        "section_count": len(spec.sections),
        "sections": [section.model_dump(mode="json") for section in spec.sections],
        "source_file_ids": [str(item) for item in spec.source_file_ids],
    }
    return _JSON_OBJECT.validate_python(payload)
