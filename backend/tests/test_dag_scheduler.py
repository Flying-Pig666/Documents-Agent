# pyright: basic
"""T59 tests: the complete Job DAG scheduler.

Acceptance from ``tasks.md``: cycles/depth/dangling references are rejected, an
unrelated branch keeps running when another branch fails, warnings travel along
the chain, and a retry never overwrites an already published artifact.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import pytest
from app.api.errors import ErrorCode
from app.api.schemas.tasks import (
    DependencyState,
    JobStatus,
    JobType,
    TaskStatus,
    TurnStatus,
)
from app.api.schemas.uploads import FileRole, SupportedFormat
from app.infrastructure.db.models.artifact import Artifact
from app.infrastructure.db.models.job import Job, JobAttempt, JobDependency, JobInput
from app.infrastructure.db.models.task import Task, TaskTurn
from app.infrastructure.model_gateway import FakeModelGateway
from app.scheduling.errors import PlanValidationError
from app.scheduling.inputs import materialize_job_inputs, plan_job_row_ids
from app.worker.executor import JobExecutionOutcome, JobExecutionRequest
from app.worker.lease import LeaseManager
from app.worker.runner import WorkerRunner
from sqlalchemy import select

from backend.tests.support.agent_fixtures import (
    FIXED_NOW,
    fixed_clock,
    intent_payload,
    prepare_database,
)


@dataclass(frozen=True, slots=True)
class JobSpec:
    plan_job_id: str
    job_type: str = "convert"
    depends_on: tuple[str, ...] = ()
    artifact_inputs: tuple[str, ...] = ()
    artifact_slot: str | None = None


def seed_turn(database, specs: list[JobSpec]) -> tuple[str, str, dict[str, str]]:
    """Persist a turn whose jobs and dependency edges match ``specs``."""

    task_id = str(uuid4())
    turn_id = str(uuid4())
    now = FIXED_NOW
    row_ids: dict[str, str] = {}
    with database.sessions() as session:
        session.add(
            Task(
                id=task_id,
                title="DAG 测试任务",
                status="queued",
                current_turn_id=turn_id,
                aggregate_json={},
                created_at=now,
                updated_at=now,
            ),
        )
        session.flush()
        session.add(
            TaskTurn(
                id=turn_id,
                task_id=task_id,
                sequence=1,
                instruction="生成报告并转换",
                task_kinds=[],
                status="running",
                constraints_json={
                    "intent": intent_payload(
                        task_kinds=("convert",),
                        outputs=[{"label": "转换结果", "format": "pdf"}],
                    ),
                },
                created_at=now,
            ),
        )
        session.flush()
        for index, spec in enumerate(specs):
            job = Job(
                task_id=task_id,
                turn_id=turn_id,
                plan_index=index,
                job_type=spec.job_type,
                goal=spec.plan_job_id,
                status=JobStatus.PLANNED.value,
                dependency_state=(
                    DependencyState.READY.value
                    if not spec.depends_on
                    else DependencyState.WAITING.value
                ),
                artifact_slot=spec.artifact_slot,
                target_format="pdf",
                execution_spec_json={
                    "plan_job_id": spec.plan_job_id,
                    "job_artifact_inputs": [
                        {"job_id": plan_id, "role": "conversion_input", "ordinal": 0}
                        for plan_id in spec.artifact_inputs
                    ],
                },
            )
            session.add(job)
            session.flush()
            row_ids[spec.plan_job_id] = job.id
        for spec in specs:
            for parent in spec.depends_on:
                session.add(
                    JobDependency(
                        job_id=row_ids[spec.plan_job_id],
                        depends_on_job_id=row_ids[parent],
                        required_status="published_success_or_warning",
                        created_at=now,
                    ),
                )
        turn = session.get(TaskTurn, turn_id)
        assert turn is not None
        turn.plan_json = {
            "schema_version": 1,
            "job_row_ids": dict(row_ids),
            "jobs": [
                {
                    "job_id": spec.plan_job_id,
                    "job_type": spec.job_type,
                    "goal": spec.plan_job_id,
                    "input_refs": [
                        {
                            "kind": "job_artifact",
                            "id": plan_id,
                            "role": "conversion_input",
                            "ordinal": 0,
                        }
                        for plan_id in spec.artifact_inputs
                    ],
                    "depends_on": list(spec.depends_on),
                    "output": (
                        {"format": "pdf", "artifact_slot": spec.artifact_slot}
                        if spec.artifact_slot
                        else None
                    ),
                    "operation": {
                        "tool": "document.convert",
                        "arguments": {},
                        "expected_effect": "产出文件",
                    },
                    "verification_checks": [],
                }
                for spec in specs
            ],
        }
        session.commit()
    return task_id, turn_id, row_ids


class ScriptedExecutor:
    """Executor that publishes artifacts and returns scripted outcomes."""

    def __init__(
        self,
        database,
        script: dict[str, JobExecutionOutcome],
        *,
        publish: bool = True,
    ) -> None:
        self._database = database
        self._script = script
        self._publish_enabled = publish
        self.requests: list[JobExecutionRequest] = []
        self.published: dict[str, str] = {}

    def publish(self, request: JobExecutionRequest, sha: str) -> str:
        now = FIXED_NOW
        with self._database.sessions() as session:
            artifact = Artifact(
                task_id=request.task_id,
                turn_id=request.turn_id,
                job_id=request.job_id,
                kind="result",
                format=request.target_format or "docx",
                relative_path=f"tasks/{request.task_id}/artifacts/{uuid4()}.bin",
                sha256=sha,
                size_bytes=10,
                state="published",
                is_latest_working=False,
                metadata_json={},
                created_at=now,
                published_at=now,
            )
            session.add(artifact)
            session.flush()
            job = session.get(Job, request.job_id)
            assert job is not None
            job.result_artifact_id = artifact.id
            session.commit()
            self.published[request.plan_job_id] = artifact.id
            return artifact.id

    async def execute(self, request: JobExecutionRequest) -> JobExecutionOutcome:
        self.requests.append(request)
        outcome = self._script.get(
            request.plan_job_id,
            JobExecutionOutcome.succeeded(f"{request.plan_job_id} 完成"),
        )
        if (
            self._publish_enabled
            and request.plan_job_id == "generate-1"
            and outcome.status != "failed"
        ):
            self.publish(request, "d" * 64)
        return outcome


def runner_for(database, clock, executor) -> WorkerRunner:
    return WorkerRunner(
        session_factory=database.sessions,
        clock=clock,
        # Planning is bypassed: the seeded turn already carries its plan, so the
        # orchestrator never reaches the gateway. An empty FakeModelGateway keeps
        # the dependency real without describing a second planning path.
        gateway=FakeModelGateway(responses={}),
        lease=LeaseManager(database.sessions, clock, worker_id="w-dag"),
        executor=executor,
        idle_sleep_seconds=0.0,
    )


@pytest.mark.asyncio
async def test_successor_inputs_are_frozen_from_the_published_artifact(
    tmp_path: Path,
) -> None:
    database = prepare_database(tmp_path)
    _, turn_id, row_ids = seed_turn(
        database,
        [
            JobSpec("generate-1", job_type="generate_from_scratch", artifact_slot="gen"),
            JobSpec(
                "convert-1",
                depends_on=("generate-1",),
                artifact_inputs=("generate-1",),
                artifact_slot="pdf",
            ),
        ],
    )

    # Before the predecessor publishes, the successor cannot be materialised.
    with database.sessions() as session:
        generate = session.get(Job, row_ids["generate-1"])
        assert generate is not None
        generate.status = JobStatus.SUCCEEDED.value
        session.commit()
    with database.sessions() as session:
        blocked = materialize_job_inputs(
            session,
            job=session.get(Job, row_ids["convert-1"]),  # type: ignore[arg-type]
            row_ids=plan_job_row_ids(session, turn_id),
        )
        session.commit()
    assert blocked.ready is False

    # After publication, the input hash is frozen from the artifact itself.
    with database.sessions() as session:
        artifact = Artifact(
            task_id=generate.task_id,
            turn_id=turn_id,
            job_id=row_ids["generate-1"],
            kind="result",
            format="docx",
            relative_path="tasks/x/artifacts/a.docx",
            sha256="d" * 64,
            size_bytes=10,
            state="published",
            is_latest_working=False,
            metadata_json={},
        )
        session.add(artifact)
        session.flush()
        published_id = artifact.id
        generate_row = session.get(Job, row_ids["generate-1"])
        assert generate_row is not None
        generate_row.result_artifact_id = published_id
        session.commit()

    with database.sessions() as session:
        result = materialize_job_inputs(
            session,
            job=session.get(Job, row_ids["convert-1"]),  # type: ignore[arg-type]
            row_ids=plan_job_row_ids(session, turn_id),
        )
        session.commit()
        inputs = session.scalars(
            select(JobInput).where(JobInput.job_id == row_ids["convert-1"]),
        ).all()

    assert result.ready is True
    assert len(inputs) == 1
    assert inputs[0].input_kind == "artifact"
    assert inputs[0].input_id == published_id
    assert inputs[0].frozen_sha256 == "d" * 64
    assert inputs[0].metadata_json["plan_job_id"] == "generate-1"


@pytest.mark.asyncio
async def test_retry_keeps_successor_input_frozen_to_the_first_published_artifact(
    tmp_path: Path,
) -> None:
    database = prepare_database(tmp_path)
    _, turn_id, row_ids = seed_turn(
        database,
        [
            JobSpec("generate-1", job_type="generate_from_scratch", artifact_slot="gen"),
            JobSpec(
                "convert-1",
                depends_on=("generate-1",),
                artifact_inputs=("generate-1",),
                artifact_slot="pdf",
            ),
        ],
    )

    with database.sessions() as session:
        generate = session.get(Job, row_ids["generate-1"])
        assert generate is not None
        first_artifact = Artifact(
            task_id=generate.task_id,
            turn_id=turn_id,
            job_id=generate.id,
            kind="result",
            format="docx",
            relative_path="tasks/x/artifacts/first.docx",
            sha256="1" * 64,
            size_bytes=10,
            state="published",
            is_latest_working=False,
            metadata_json={},
        )
        session.add(first_artifact)
        session.flush()
        first_artifact_id = first_artifact.id
        generate.result_artifact_id = first_artifact_id
        session.commit()

    with database.sessions() as session:
        materialize_job_inputs(
            session,
            job=session.get(Job, row_ids["convert-1"]),  # type: ignore[arg-type]
            row_ids=plan_job_row_ids(session, turn_id),
        )
        session.commit()

    with database.sessions() as session:
        generate = session.get(Job, row_ids["generate-1"])
        assert generate is not None
        second_artifact = Artifact(
            task_id=generate.task_id,
            turn_id=turn_id,
            job_id=generate.id,
            kind="result",
            format="docx",
            relative_path="tasks/x/artifacts/retry.docx",
            sha256="2" * 64,
            size_bytes=10,
            state="published",
            is_latest_working=False,
            metadata_json={},
        )
        session.add(second_artifact)
        session.flush()
        generate.result_artifact_id = second_artifact.id
        session.commit()

    with database.sessions() as session:
        result = materialize_job_inputs(
            session,
            job=session.get(Job, row_ids["convert-1"]),  # type: ignore[arg-type]
            row_ids=plan_job_row_ids(session, turn_id),
        )
        session.commit()
        inputs = session.scalars(
            select(JobInput).where(JobInput.job_id == row_ids["convert-1"]),
        ).all()

    assert result.ready is True
    assert result.created_input_ids == ()
    assert len(inputs) == 1
    assert inputs[0].input_id == first_artifact_id
    assert inputs[0].frozen_sha256 == "1" * 64


@pytest.mark.asyncio
async def test_materialisation_blocks_when_the_predecessor_published_nothing(
    tmp_path: Path,
) -> None:
    database = prepare_database(tmp_path)
    _, turn_id, row_ids = seed_turn(
        database,
        [
            JobSpec("generate-1", job_type="generate_from_scratch", artifact_slot="gen"),
            JobSpec(
                "convert-1",
                depends_on=("generate-1",),
                artifact_inputs=("generate-1",),
                artifact_slot="pdf",
            ),
        ],
    )
    with database.sessions() as session:
        job = session.get(Job, row_ids["generate-1"])
        assert job is not None
        job.status = JobStatus.SUCCEEDED.value
        session.commit()

    with database.sessions() as session:
        result = materialize_job_inputs(
            session,
            job=session.get(Job, row_ids["convert-1"]),  # type: ignore[arg-type]
            row_ids=plan_job_row_ids(session, turn_id),
        )
        session.commit()

    assert result.ready is False
    assert result.blocked_reason is not None
    assert "产物未发布" in result.blocked_reason


@pytest.mark.asyncio
async def test_predecessor_warning_is_inherited_into_successor_inputs(
    tmp_path: Path,
) -> None:
    database = prepare_database(tmp_path)
    _, turn_id, row_ids = seed_turn(
        database,
        [
            JobSpec("generate-1", job_type="generate_from_scratch", artifact_slot="gen"),
            JobSpec(
                "convert-1",
                depends_on=("generate-1",),
                artifact_inputs=("generate-1",),
                artifact_slot="pdf",
            ),
        ],
    )
    with database.sessions() as session:
        job = session.get(Job, row_ids["generate-1"])
        assert job is not None
        artifact = Artifact(
            task_id=job.task_id,
            turn_id=turn_id,
            job_id=job.id,
            kind="result",
            format="docx",
            relative_path="tasks/x/artifacts/warn.docx",
            sha256="e" * 64,
            size_bytes=10,
            state="published",
            is_latest_working=False,
            metadata_json={},
        )
        session.add(artifact)
        session.flush()
        job.result_artifact_id = artifact.id
        job.status = JobStatus.WARNING.value
        job.warning_codes_json = ["TEMPLATE_FALLBACK"]
        session.commit()

    with database.sessions() as session:
        result = materialize_job_inputs(
            session,
            job=session.get(Job, row_ids["convert-1"]),  # type: ignore[arg-type]
            row_ids=plan_job_row_ids(session, turn_id),
        )
        session.commit()
        successor = session.get(Job, row_ids["convert-1"])
        inputs = session.scalars(
            select(JobInput).where(JobInput.job_id == row_ids["convert-1"]),
        ).all()

    assert result.inherited_warning_codes == ("TEMPLATE_FALLBACK",)
    assert successor is not None
    assert "TEMPLATE_FALLBACK" in successor.warning_codes_json
    assert inputs[0].metadata_json["inherited_warning_codes"] == ["TEMPLATE_FALLBACK"]


@pytest.mark.asyncio
async def test_dependency_warning_is_inherited_without_an_artifact_input(
    tmp_path: Path,
) -> None:
    database = prepare_database(tmp_path)
    _, turn_id, row_ids = seed_turn(
        database,
        [
            JobSpec("read-1", job_type="read"),
            JobSpec(
                "generate-1",
                job_type="generate_from_scratch",
                depends_on=("read-1",),
                artifact_slot="gen",
            ),
        ],
    )
    with database.sessions() as session:
        read = session.get(Job, row_ids["read-1"])
        assert read is not None
        read.status = JobStatus.WARNING.value
        read.warning_codes_json = ["EMPTY_DOCUMENT"]
        session.commit()

    with database.sessions() as session:
        result = materialize_job_inputs(
            session,
            job=session.get(Job, row_ids["generate-1"]),  # type: ignore[arg-type]
            row_ids=plan_job_row_ids(session, turn_id),
        )
        session.commit()
        successor = session.get(Job, row_ids["generate-1"])

    assert result.inherited_warning_codes == ("EMPTY_DOCUMENT",)
    assert successor is not None
    assert successor.warning_codes_json == ["EMPTY_DOCUMENT"]


@pytest.mark.asyncio
async def test_unrelated_branch_keeps_running_when_another_branch_fails(
    tmp_path: Path,
) -> None:
    database = prepare_database(tmp_path)
    clock = fixed_clock()
    _, _, row_ids = seed_turn(
        database,
        [
            JobSpec("generate-1", job_type="generate_from_scratch", artifact_slot="gen"),
            JobSpec("read-1", job_type="read"),
            JobSpec("convert-1", depends_on=("generate-1",), artifact_slot="pdf"),
        ],
    )
    executor = ScriptedExecutor(
        database,
        {"generate-1": JobExecutionOutcome.failed("TOOL_FAILED", "生成失败")},
    )

    result = await runner_for(database, clock, executor).run_once()

    assert result.turn_status is TurnStatus.PARTIAL_SUCCESS
    assert result.task_status is TaskStatus.PARTIAL_SUCCESS
    executed = {request.plan_job_id for request in executor.requests}
    assert executed == {"generate-1", "read-1"}
    with database.sessions() as session:
        blocked = session.get(Job, row_ids["convert-1"])
        independent = session.get(Job, row_ids["read-1"])
    assert blocked is not None and blocked.status == JobStatus.BLOCKED.value
    assert independent is not None and independent.status == JobStatus.SUCCEEDED.value


@pytest.mark.asyncio
async def test_successor_is_blocked_after_execution_when_output_is_missing(
    tmp_path: Path,
) -> None:
    database = prepare_database(tmp_path)
    clock = fixed_clock()
    _, _, row_ids = seed_turn(
        database,
        [
            JobSpec("generate-1", job_type="generate_from_scratch", artifact_slot="gen"),
            JobSpec(
                "convert-1",
                depends_on=("generate-1",),
                artifact_inputs=("generate-1",),
                artifact_slot="pdf",
            ),
        ],
    )
    # generate-1 scripted to succeed but publishes nothing, so convert-1 cannot run.
    executor = ScriptedExecutor(database, {}, publish=False)

    result = await runner_for(database, clock, executor).run_once()

    assert [request.plan_job_id for request in executor.requests] == ["generate-1"]
    with database.sessions() as session:
        convert = session.get(Job, row_ids["convert-1"])
    assert convert is not None
    assert convert.status == JobStatus.BLOCKED.value
    assert convert.error_json is not None
    assert convert.error_json["code"] == "JOB_INPUT_UNAVAILABLE"
    assert result.turn_status is TurnStatus.PARTIAL_SUCCESS


@pytest.mark.asyncio
async def test_retry_opens_a_new_attempt_and_keeps_the_previous_artifact(
    tmp_path: Path,
) -> None:
    database = prepare_database(tmp_path)
    clock = fixed_clock()
    _, _, row_ids = seed_turn(
        database,
        [JobSpec("generate-1", job_type="generate_from_scratch", artifact_slot="gen")],
    )
    executor = ScriptedExecutor(database, {})
    runner = runner_for(database, clock, executor)

    await runner.run_once()
    with database.sessions() as session:
        first_artifact = session.scalars(
            select(Artifact).where(Artifact.job_id == row_ids["generate-1"]),
        ).one()
        first_artifact_id = first_artifact.id
        job = session.get(Job, row_ids["generate-1"])
        assert job is not None
        # Simulate a retry decision: the job becomes schedulable again.
        job.status = JobStatus.PLANNED.value
        job.dependency_state = DependencyState.READY.value
        task = session.get(Task, job.task_id)
        assert task is not None
        task.status = "queued"
        session.commit()

    await runner.run_once()

    with database.sessions() as session:
        attempts = session.scalars(
            select(JobAttempt)
            .where(JobAttempt.job_id == row_ids["generate-1"])
            .order_by(JobAttempt.attempt_no.asc()),
        ).all()
        job = session.get(Job, row_ids["generate-1"])
        artifacts = session.scalars(
            select(Artifact).where(Artifact.job_id == row_ids["generate-1"]),
        ).all()
    assert [attempt.attempt_no for attempt in attempts] == [1, 2]
    assert all(attempt.status == "succeeded" for attempt in attempts)
    assert job is not None and job.attempt_count == 2
    # The first published artifact is never overwritten or deleted by the retry.
    assert first_artifact_id in {artifact.id for artifact in artifacts}
    assert all(artifact.state == "published" for artifact in artifacts)


def test_cyclic_plan_is_rejected_before_any_row_is_written() -> None:
    from app.scheduling.capabilities import StaticCapabilityDirectory
    from app.scheduling.plan import (
        JobDag,
        PlanInputRef,
        PlanJob,
        PlanLimits,
        PlanOperation,
        PlanOutput,
    )
    from app.scheduling.validation import validate_plan

    def job(job_id: str, depends_on: tuple[str, ...]) -> PlanJob:
        return PlanJob(
            job_id=job_id,
            job_type=JobType.CONVERT,
            goal=job_id,
            input_refs=[
                PlanInputRef(
                    kind="job_artifact",
                    id=depends_on[0],
                    role=FileRole.CONVERSION_INPUT,
                    ordinal=0,
                ),
            ],
            depends_on=list(depends_on),
            output=PlanOutput(
                format=SupportedFormat.PDF,
                artifact_slot=f"{job_id}-out",
            ),
            operation=PlanOperation(
                tool="document.read",
                arguments={},
                expected_effect="产出",
            ),
        )

    with pytest.raises(PlanValidationError) as excinfo:
        validate_plan(
            JobDag(jobs=[job("convert-1", ("convert-2",)), job("convert-2", ("convert-1",))]),
            limits=PlanLimits(),
            capabilities=StaticCapabilityDirectory.m1_default(),
        )

    assert excinfo.value.code is ErrorCode.JOB_DEPENDENCY_CYCLE
