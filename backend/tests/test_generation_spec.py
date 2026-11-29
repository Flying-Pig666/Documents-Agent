# pyright: basic
"""T57 tests: GenerationSpec validation and from-scratch planning."""

from __future__ import annotations

from typing import Any, cast
from uuid import uuid4

import pytest
from app.agent.intent import Intent
from app.agent.roles import detect_role_candidates
from app.api.errors import ErrorCode
from app.api.schemas.tasks import JobType
from app.api.schemas.uploads import FileRole, SupportedFormat
from app.scheduling.capabilities import StaticCapabilityDirectory
from app.scheduling.compiler import CompileInput, PlanCompiler
from app.scheduling.errors import PlanValidationError
from app.scheduling.generation import parse_generation_spec
from pydantic import ValidationError

from backend.tests.support.agent_fixtures import intent_payload, profile

SECTION = {
    "heading": "执行摘要",
    "paragraphs": ["本季度收入同比增长 12%。"],
}


def _spec(**overrides: object) -> dict[str, Any]:
    spec: dict[str, Any] = {
        "title": "季度经营报告",
        "target_format": "docx",
        "sections": [SECTION],
    }
    spec.update(overrides)
    return spec


def _compile(payload: dict[str, Any], files: tuple = (), roles: dict | None = None):
    intent = Intent.model_validate(payload)
    return PlanCompiler(capabilities=StaticCapabilityDirectory.m1_default()).compile(
        CompileInput(intent=intent, files=files, roles=roles or {}),
    )


def test_valid_spec_is_parsed() -> None:
    spec = parse_generation_spec(cast("dict[str, Any]", _spec()))

    assert spec.title == "季度经营报告"
    assert spec.target_format is SupportedFormat.DOCX
    assert len(spec.sections) == 1


def test_design_document_generation_spec_is_accepted() -> None:
    spec = parse_generation_spec(
        cast(
            "dict[str, Any]",
            {
                "target_format": "docx",
                "title": "Quarterly business review",
                "source_refs": ["summary-1", "image-1"],
                "structure": {
                    "sections": [
                        {
                            "heading": "Overview",
                            "required_facts": ["Revenue grew 12%"],
                        },
                    ],
                    "tables": [],
                    "slides": None,
                },
                "images": [
                    {
                        "source_ref": "image-1",
                        "placement": "after_overview",
                    },
                ],
                "theme": {"name": "plain_business"},
                "constraints": ["At most 8 pages", "Cite numeric sources"],
                "verification_assertions": [
                    "All source numbers are traceable",
                    "No placeholder text remains",
                ],
            },
        ),
    )

    assert spec.source_refs == ["summary-1", "image-1"]
    assert spec.structure.sections[0].required_facts == ["Revenue grew 12%"]
    assert spec.structure.tables == []
    assert spec.structure.slides is None
    assert spec.images[0]["source_ref"] == "image-1"
    assert spec.theme.name == "plain_business"
    assert spec.constraints == ["At most 8 pages", "Cite numeric sources"]


def test_missing_structure_is_rejected() -> None:
    with pytest.raises(PlanValidationError) as excinfo:
        parse_generation_spec(None)

    assert excinfo.value.code is ErrorCode.GENERATION_SPEC_INVALID
    assert excinfo.value.details["problem"] == "structure_missing"


def test_empty_sections_are_rejected() -> None:
    with pytest.raises(PlanValidationError) as excinfo:
        parse_generation_spec(cast("dict[str, Any]", _spec(sections=[])))

    assert excinfo.value.code is ErrorCode.GENERATION_SPEC_INVALID
    assert excinfo.value.details["problems"]


def test_duplicate_headings_are_rejected() -> None:
    with pytest.raises(PlanValidationError) as excinfo:
        parse_generation_spec(
            cast("dict[str, Any]", _spec(sections=[SECTION, SECTION])),
        )

    assert excinfo.value.code is ErrorCode.GENERATION_SPEC_INVALID


def test_table_row_width_must_match_columns() -> None:
    bad_table = {
        "columns": ["部门", "金额"],
        "rows": [["销售部", "1000", "多余列"]],
    }
    with pytest.raises(PlanValidationError) as excinfo:
        parse_generation_spec(
            cast(
                "dict[str, Any]",
                _spec(sections=[{"heading": "指标表", "table": bad_table}]),
            ),
        )

    assert excinfo.value.code is ErrorCode.GENERATION_SPEC_INVALID


def test_section_without_content_is_rejected() -> None:
    with pytest.raises(PlanValidationError) as excinfo:
        parse_generation_spec(
            cast("dict[str, Any]", _spec(sections=[{"heading": "空章节"}])),
        )

    assert excinfo.value.code is ErrorCode.GENERATION_SPEC_INVALID


def test_blank_bullet_is_rejected_as_missing_section_content() -> None:
    with pytest.raises(PlanValidationError) as excinfo:
        parse_generation_spec(
            cast(
                "dict[str, Any]",
                _spec(sections=[{"heading": "Summary", "bullets": [""]}]),
            ),
        )

    assert excinfo.value.code is ErrorCode.GENERATION_SPEC_INVALID
    assert excinfo.value.details["problems"]


def test_unbuildable_target_format_is_rejected() -> None:
    payload = intent_payload(
        task_kinds=("generate_from_scratch",),
        outputs=[{"label": "封面图", "format": "png"}],
        generation={
            "requested": True,
            "source_file_ids": [],
            "structure": _spec(target_format="png"),
        },
    )

    with pytest.raises(PlanValidationError) as excinfo:
        _compile(payload)

    assert excinfo.value.code is ErrorCode.GENERATION_SPEC_INVALID


def test_direct_docx_generation_plans_one_job() -> None:
    payload = intent_payload(
        task_kinds=("generate_from_scratch",),
        outputs=[{"label": "季度报告", "format": "docx"}],
        generation={
            "requested": True,
            "source_file_ids": [],
            "structure": _spec(),
        },
    )

    plan = _compile(payload)

    assert plan.order == ("generate-1",)
    job = plan.dag.by_id()["generate-1"]
    assert job.job_type is JobType.GENERATE_FROM_SCRATCH
    spec_argument = job.operation.arguments["generation_spec"]
    assert isinstance(spec_argument, dict)
    assert spec_argument["section_count"] == 1


def test_pdf_target_splits_into_generate_then_convert() -> None:
    payload = intent_payload(
        task_kinds=("generate_from_scratch",),
        outputs=[{"label": "季度报告打印版", "format": "pdf"}],
        generation={
            "requested": True,
            "source_file_ids": [],
            "structure": _spec(target_format="pdf"),
        },
    )

    plan = _compile(payload)

    assert plan.order == ("generate-1", "convert-1")
    generate = plan.dag.by_id()["generate-1"]
    convert = plan.dag.by_id()["convert-1"]
    assert generate.output is not None
    assert generate.output.format is SupportedFormat.DOCX
    generation_spec = generate.operation.arguments["generation_spec"]
    assert isinstance(generation_spec, dict)
    assert generation_spec["target_format"] == "docx"
    assert generate.operation.arguments["requested_target_format"] == "pdf"
    assert convert.output is not None
    assert convert.output.format is SupportedFormat.PDF


def test_multiple_generation_outputs_create_independent_jobs() -> None:
    payload = intent_payload(
        task_kinds=("generate_from_scratch",),
        outputs=[
            {"label": "Report DOCX", "format": "docx"},
            {"label": "Report XLSX", "format": "xlsx"},
            {"label": "Report PDF", "format": "pdf"},
        ],
        generation={
            "requested": True,
            "source_file_ids": [],
            "structure": _spec(target_format="docx"),
        },
    )

    plan = _compile(payload)
    jobs = plan.dag.jobs
    generated = [job for job in jobs if job.job_type is JobType.GENERATE_FROM_SCRATCH]
    converted = [job for job in jobs if job.job_type is JobType.CONVERT]

    assert plan.order == ("generate-1", "generate-2", "generate-3", "convert-3")
    assert [job.output.format for job in generated if job.output is not None] == [
        SupportedFormat.DOCX,
        SupportedFormat.XLSX,
        SupportedFormat.DOCX,
    ]
    assert [job.operation.arguments["output_label"] for job in generated] == [
        "Report DOCX",
        "Report XLSX",
        "Report PDF",
    ]
    assert len(converted) == 1
    assert converted[0].output is not None
    assert converted[0].output.format is SupportedFormat.PDF


def test_spec_and_output_format_must_agree() -> None:
    payload = intent_payload(
        task_kinds=("generate_from_scratch",),
        outputs=[{"label": "报告", "format": "docx"}],
        generation={
            "requested": True,
            "source_file_ids": [],
            "structure": _spec(target_format="xlsx"),
        },
    )

    with pytest.raises(PlanValidationError) as excinfo:
        _compile(payload)

    assert excinfo.value.code is ErrorCode.GENERATION_SPEC_INVALID
    assert excinfo.value.details["output_format"] == "docx"


def test_multiple_sources_are_planned_as_inputs() -> None:
    first = profile(name="a.csv", file_format="csv")
    second = profile(name="b.csv", file_format="csv")
    roles = {
        first.file_id: detect_role_candidates(first)[0].role,
        second.file_id: detect_role_candidates(second)[0].role,
    }
    payload = intent_payload(
        file_ids=(first.file_id, second.file_id),
        task_kinds=("generate_from_scratch",),
        outputs=[{"label": "汇总报告", "format": "docx"}],
        generation={
            "requested": True,
            "source_file_ids": [str(first.file_id), str(second.file_id)],
            "structure": _spec(source_file_ids=[str(first.file_id), str(second.file_id)]),
        },
    )

    plan = _compile(payload, (first, second), roles)

    job = plan.dag.by_id()["generate-1"]
    assert {ref.id for ref in job.input_refs} == {
        str(first.file_id),
        str(second.file_id),
    }
    assert {ref.role for ref in job.input_refs} == {FileRole.DATA_SOURCE}


def test_source_missing_from_the_request_is_rejected() -> None:
    """The intent may name a file that is no longer among the compiled inputs."""

    missing = uuid4()
    payload = intent_payload(
        file_ids=(missing,),
        task_kinds=("generate_from_scratch",),
        outputs=[{"label": "报告", "format": "docx"}],
        generation={
            "requested": True,
            "source_file_ids": [str(missing)],
            "structure": _spec(source_file_ids=[str(missing)]),
        },
    )

    with pytest.raises(PlanValidationError) as excinfo:
        _compile(payload)

    assert excinfo.value.code is ErrorCode.JOB_INPUT_UNAVAILABLE
    assert excinfo.value.details["unknown_file_ids"] == [str(missing)]


def test_undeclared_source_is_rejected_when_the_intent_is_validated() -> None:
    """Intent validation already rejects sources that were never declared."""

    with pytest.raises(ValidationError):
        Intent.model_validate(
            intent_payload(
                task_kinds=("generate_from_scratch",),
                outputs=[{"label": "报告", "format": "docx"}],
                generation={
                    "requested": True,
                    "source_file_ids": [str(uuid4())],
                    "structure": _spec(),
                },
            ),
        )
