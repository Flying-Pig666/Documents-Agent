# pyright: basic
"""T18 tests: Kahn validation of cycles, depth, dangling refs and slots."""

from __future__ import annotations

import pytest
from app.api.errors import ErrorCode
from app.api.schemas.tasks import JobType
from app.api.schemas.uploads import FileRole, SupportedFormat
from app.scheduling.capabilities import StaticCapabilityDirectory
from app.scheduling.errors import PlanValidationError
from app.scheduling.plan import (
    JobDag,
    PlanInputRef,
    PlanJob,
    PlanLimits,
    PlanOperation,
    PlanOutput,
)
from app.scheduling.validation import validate_plan
from pydantic import ValidationError


def _job(
    job_id: str,
    *,
    depends_on: tuple[str, ...] = (),
    slot: str | None = None,
    job_type: JobType = JobType.CONVERT,
    tool: str = "document.convert",
    source_format: str = "docx",
    target_format: str = "pdf",
    output_format: str | None = None,
    artifact_ref: str | None = None,
    upload_ref: str = "file-1",
) -> PlanJob:
    inputs: list[PlanInputRef] = []
    if artifact_ref is not None:
        inputs.append(
            PlanInputRef(
                kind="job_artifact",
                id=artifact_ref,
                role=FileRole.CONVERSION_INPUT,
                ordinal=0,
            ),
        )
    else:
        inputs.append(
            PlanInputRef(
                kind="uploaded_file",
                id=upload_ref,
                role=FileRole.SOURCE_FILE,
                ordinal=0,
            ),
        )
    return PlanJob(
        job_id=job_id,
        job_type=job_type,
        goal=f"{job_id} 的目标",
        input_refs=inputs,
        depends_on=list(depends_on),
        output=(
            PlanOutput(
                format=SupportedFormat(output_format or target_format),
                artifact_slot=slot,
            )
            if slot is not None
            else None
        ),
        operation=PlanOperation(
            tool=tool,
            arguments={
                "source_format": source_format,
                "target_format": target_format,
            },
            expected_effect="产出目标格式文件",
        ),
    )


def _validate(jobs: list[PlanJob], limits: PlanLimits | None = None):
    return validate_plan(
        JobDag(jobs=jobs),
        limits=limits or PlanLimits(),
        capabilities=StaticCapabilityDirectory.m1_default(),
    )


def test_linear_chain_is_valid_and_ordered() -> None:
    plan = _validate(
        [
            _job(
                "convert-1",
                slot="convert-1-output",
                source_format="docx",
                target_format="txt",
            ),
            _job(
                "convert-2",
                depends_on=("convert-1",),
                slot="convert-2-output",
                source_format="txt",
                target_format="md",
                artifact_ref="convert-1",
            ),
        ],
    )

    assert plan.order == ("convert-1", "convert-2")
    assert plan.depths == {"convert-1": 0, "convert-2": 1}


def test_job_limit_is_enforced() -> None:
    jobs = [
        _job(f"convert-{index}", slot=f"convert-{index}-output")
        for index in range(21)
    ]

    with pytest.raises(PlanValidationError) as excinfo:
        _validate(jobs)

    assert excinfo.value.code is ErrorCode.JOB_LIMIT_EXCEEDED
    assert excinfo.value.details == {"actual": 21, "limit": 20}


def test_empty_plan_is_rejected() -> None:
    with pytest.raises(PlanValidationError) as excinfo:
        _validate([])

    assert excinfo.value.code is ErrorCode.JOB_LIMIT_EXCEEDED


def test_cycle_is_rejected_by_kahn_traversal() -> None:
    jobs = [
        _job("convert-1", depends_on=("convert-3",), slot="convert-1-output"),
        _job("convert-2", depends_on=("convert-1",), slot="convert-2-output"),
        _job("convert-3", depends_on=("convert-2",), slot="convert-3-output"),
    ]

    with pytest.raises(PlanValidationError) as excinfo:
        _validate(jobs)

    assert excinfo.value.code is ErrorCode.JOB_DEPENDENCY_CYCLE
    cycle_job_ids = excinfo.value.details["job_ids"]
    assert isinstance(cycle_job_ids, list)
    assert sorted(cycle_job_ids) == [
        "convert-1",
        "convert-2",
        "convert-3",
    ]


def test_depth_limit_is_enforced() -> None:
    jobs = [_job("convert-1", slot="convert-1-output", tool="document.read")]
    for index in range(2, 6):
        jobs.append(
            _job(
                f"convert-{index}",
                depends_on=(f"convert-{index - 1}",),
                slot=f"convert-{index}-output",
                artifact_ref=f"convert-{index - 1}",
            ),
        )

    with pytest.raises(PlanValidationError) as excinfo:
        _validate(jobs)

    assert excinfo.value.code is ErrorCode.JOB_DEPENDENCY_DEPTH_EXCEEDED
    assert excinfo.value.details["limit"] == 3
    assert excinfo.value.details["actual"] == 4


def test_depth_of_three_is_still_allowed() -> None:
    jobs = [
        _job(
            "convert-1",
            slot="convert-1-output",
            source_format="docx",
            target_format="txt",
        ),
    ]
    chain = [
        ("txt", "md"),
        ("md", "txt"),
        ("txt", "md"),
    ]
    for index, (source, target) in enumerate(chain, start=2):
        jobs.append(
            _job(
                f"convert-{index}",
                depends_on=(f"convert-{index - 1}",),
                slot=f"convert-{index}-output",
                source_format=source,
                target_format=target,
                artifact_ref=f"convert-{index - 1}",
            ),
        )

    plan = _validate(jobs)

    assert plan.depths["convert-4"] == 3


def test_dangling_dependency_is_rejected() -> None:
    jobs = [
        _job("convert-1", depends_on=("missing-job",), slot="convert-1-output"),
    ]

    with pytest.raises(PlanValidationError) as excinfo:
        _validate(jobs)

    assert excinfo.value.code is ErrorCode.JOB_INPUT_UNAVAILABLE
    assert excinfo.value.details["dangling_dependencies"] == [
        {"job_id": "convert-1", "depends_on": "missing-job"},
    ]


def test_duplicate_artifact_slots_are_rejected() -> None:
    jobs = [
        _job("convert-1", slot="shared-slot"),
        _job("convert-2", slot="shared-slot"),
    ]

    with pytest.raises(PlanValidationError) as excinfo:
        _validate(jobs)

    assert excinfo.value.code is ErrorCode.VALIDATION_FAILED
    assert excinfo.value.details["duplicate_artifact_slots"]


def test_read_job_must_not_publish_an_artifact() -> None:
    job = PlanJob(
        job_id="read-1",
        job_type=JobType.READ,
        goal="读取文件",
        input_refs=[
            PlanInputRef(
                kind="uploaded_file",
                id="file-1",
                role=FileRole.SOURCE_FILE,
                ordinal=0,
            ),
        ],
        operation=PlanOperation(
            tool="document.read",
            arguments={},
            expected_effect="产出回答",
        ),
        output=PlanOutput(format=SupportedFormat.PDF, artifact_slot="read-1-output"),
    )

    with pytest.raises(PlanValidationError) as excinfo:
        _validate([job])

    assert excinfo.value.code is ErrorCode.VALIDATION_FAILED


def test_delivery_job_requires_an_output_slot() -> None:
    jobs = [_job("convert-1", tool="document.read")]

    with pytest.raises(PlanValidationError) as excinfo:
        _validate(jobs)

    assert excinfo.value.code is ErrorCode.VALIDATION_FAILED


def test_unregistered_tool_is_rejected() -> None:
    jobs = [_job("convert-1", slot="convert-1-output", tool="document.unknown")]

    with pytest.raises(PlanValidationError) as excinfo:
        _validate(jobs)

    assert excinfo.value.code is ErrorCode.UNSUPPORTED_CONVERSION


def test_unregistered_conversion_pair_is_rejected() -> None:
    jobs = [
        _job(
            "convert-1",
            slot="convert-1-output",
            tool="document.read",
        ),
    ]
    jobs.append(
        PlanJob(
            job_id="convert-2",
            job_type=JobType.CONVERT,
            goal="把 pdf 转成 docx",
            input_refs=[
                PlanInputRef(
                    kind="job_artifact",
                    id="convert-1",
                    role=FileRole.CONVERSION_INPUT,
                    ordinal=0,
                ),
            ],
            depends_on=["convert-1"],
            output=PlanOutput(format=SupportedFormat.DOCX, artifact_slot="convert-2-output"),
            operation=PlanOperation(
                tool="document.convert",
                arguments={"source_format": "pdf", "target_format": "docx"},
                expected_effect="产出 docx",
            ),
        ),
    )

    with pytest.raises(PlanValidationError) as excinfo:
        _validate(jobs)

    assert excinfo.value.code is ErrorCode.UNSUPPORTED_CONVERSION
    assert excinfo.value.details["source_format"] == "pdf"


def test_conversion_source_must_match_predecessor_output() -> None:
    producer = PlanJob(
        job_id="generate-1",
        job_type=JobType.GENERATE_FROM_SCRATCH,
        goal="生成 DOCX",
        operation=PlanOperation(
            tool="document.generate",
            arguments={},
            expected_effect="生成 DOCX",
        ),
        output=PlanOutput(
            format=SupportedFormat.DOCX,
            artifact_slot="generate-1-output",
        ),
    )
    converter = _job(
        "convert-1",
        depends_on=("generate-1",),
        slot="convert-1-output",
        source_format="txt",
        artifact_ref="generate-1",
    )
    converter.output = PlanOutput(
        format=SupportedFormat.MD,
        artifact_slot="convert-1-output",
    )

    with pytest.raises(PlanValidationError) as excinfo:
        _validate([producer, converter])

    assert excinfo.value.code is ErrorCode.VALIDATION_FAILED
    assert excinfo.value.details["declared_source_format"] == "txt"
    assert excinfo.value.details["actual_source_format"] == "docx"


def test_artifact_reference_must_be_a_declared_dependency() -> None:
    producer = PlanJob(
        job_id="generate-1",
        job_type=JobType.GENERATE_FROM_SCRATCH,
        goal="生成 DOCX",
        operation=PlanOperation(
            tool="document.generate",
            arguments={},
            expected_effect="生成 DOCX",
        ),
        output=PlanOutput(
            format=SupportedFormat.DOCX,
            artifact_slot="generate-1-output",
        ),
    )
    converter = _job(
        "convert-1",
        slot="convert-1-output",
        source_format="docx",
        artifact_ref="generate-1",
    )
    converter.output = PlanOutput(
        format=SupportedFormat.MD,
        artifact_slot="convert-1-output",
    )

    with pytest.raises(PlanValidationError) as excinfo:
        _validate([producer, converter])

    assert excinfo.value.code is ErrorCode.VALIDATION_FAILED
    problems = excinfo.value.details["problems"]
    assert isinstance(problems, list)
    assert {
        "job_id": "convert-1",
        "problem": "job_artifact_ref_must_be_declared_dependency:generate-1",
    } in problems


def test_duplicate_job_ids_are_rejected_by_the_plan_contract() -> None:
    with pytest.raises(ValidationError):
        JobDag(
            jobs=[
                _job("convert-1", slot="a"),
                _job("convert-1", slot="b"),
            ],
        )


def test_self_dependency_is_rejected_by_the_plan_contract() -> None:
    with pytest.raises(ValidationError):
        _job("convert-1", depends_on=("convert-1",), slot="convert-1-output")


def test_branching_plan_executes_in_stable_order() -> None:
    jobs = [
        _job(
            "convert-1",
            slot="convert-1-output",
            source_format="docx",
            target_format="txt",
        ),
        _job(
            "convert-2",
            slot="convert-2-output",
            source_format="docx",
            target_format="md",
        ),
        _job(
            "convert-3",
            depends_on=("convert-1", "convert-2"),
            slot="convert-3-output",
            source_format="txt",
            target_format="md",
            artifact_ref="convert-1",
        ),
    ]

    plan = _validate(jobs)

    assert plan.order == ("convert-1", "convert-2", "convert-3")
    assert plan.depths["convert-3"] == 1
