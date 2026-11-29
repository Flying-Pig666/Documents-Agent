# pyright: basic
"""T21 tests: the read Job executor for TXT, MD and CSV.

Acceptance from ``tasks.md``: the M1 fixture set completes, the answer carries
source locators, and a read Job publishes no artifact.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, replace
from pathlib import Path

import pytest
from app.api.schemas.events import ExecutionEvent
from app.infrastructure.db.models.artifact import Artifact
from app.infrastructure.db.models.event import ExecutionEvent as EventRow
from app.infrastructure.db.models.job import (
    Job,
    JobAttempt,
    JobInput,
    ToolInvocation,
    ValidationResult,
)
from app.infrastructure.db.models.task import Message
from app.infrastructure.db.models.upload import UploadedFile
from app.infrastructure.db.time import as_utc
from app.worker.executor import JobExecutionRequest
from app.worker.read_executor import ReadJobExecutor
from pydantic import TypeAdapter
from sqlalchemy import select

from backend.tests.support.agent_fixtures import (
    SHA_B,
    create_task_with_turn,
    fixed_clock,
    prepare_database,
)

TXT_BODY = "第一行：季度目标\n第二行：收入增长 12%\n第三行：风险清单\n"
CSV_BODY = "部门,金额\n销售部,1000\n市场部,800\n"


@dataclass(frozen=True, slots=True)
class SeededRead:
    task_id: str
    turn_id: str
    job_id: str
    attempt_id: str
    file_id: str
    content_hash: str


def _seed(
    database,
    *,
    name: str,
    file_format: str,
    body: bytes,
    frozen_hash: str | None = None,
) -> SeededRead:
    """Create a task with one uploaded file and one ready read job."""

    data_dir = database.settings.data_dir
    task_id, turn_id, file_ids = create_task_with_turn(
        database.sessions,
        files=[(name, file_format, {})],
    )
    file_id = str(file_ids[name])
    digest = hashlib.sha256(body).hexdigest()
    with database.sessions() as session:
        uploaded = session.get(UploadedFile, file_id)
        assert uploaded is not None
        stored_name = uploaded.stored_name
        uploaded.sha256 = digest
        session.commit()
    target = data_dir / stored_name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(body)

    with database.sessions() as session:
        job = Job(
            task_id=task_id,
            turn_id=turn_id,
            plan_index=0,
            job_type="read",
            goal="读取文件并总结要点",
            status="planned",
            dependency_state="ready",
            execution_spec_json={"plan_job_id": "read-1", "tool": "document.read"},
        )
        session.add(job)
        session.flush()
        session.add(
            JobInput(
                job_id=job.id,
                input_kind="upload",
                input_id=file_id,
                role="source_file",
                ordinal=0,
                frozen_sha256=frozen_hash or digest,
            ),
        )
        attempt = JobAttempt(job_id=job.id, attempt_no=1, status="running")
        session.add(attempt)
        session.commit()
        return SeededRead(
            task_id=task_id,
            turn_id=turn_id,
            job_id=job.id,
            attempt_id=attempt.id,
            file_id=file_id,
            content_hash=digest,
        )


def _request(seeded: SeededRead, frozen: str | None = None) -> JobExecutionRequest:
    return JobExecutionRequest(
        task_id=seeded.task_id,
        turn_id=seeded.turn_id,
        job_id=seeded.job_id,
        plan_job_id="read-1",
        job_type="read",
        goal="读取文件并总结要点",
        artifact_slot=None,
        target_format=None,
        execution_spec={"tool": "document.read"},
        attempt_id=seeded.attempt_id,
        attempt_no=1,
        frozen_inputs=(
            ("upload", seeded.file_id, "source_file", frozen or seeded.content_hash),
        ),
    )


def _executor(database) -> ReadJobExecutor:
    return ReadJobExecutor(
        session_factory=database.sessions,
        clock=fixed_clock(),
        data_dir=database.settings.data_dir,
    )


@pytest.mark.asyncio
async def test_txt_read_produces_answer_with_locators_and_no_artifact(
    tmp_path: Path,
) -> None:
    database = prepare_database(tmp_path)
    seeded = _seed(database, name="notes.txt", file_format="txt", body=TXT_BODY.encode())

    outcome = await _executor(database).execute(_request(seeded))

    assert outcome.status == "succeeded"
    with database.sessions() as session:
        messages = session.scalars(
            select(Message).where(Message.task_id == seeded.task_id),
        ).all()
        validations = session.scalars(
            select(ValidationResult).where(ValidationResult.job_id == seeded.job_id),
        ).all()
        artifacts = session.scalars(
            select(Artifact).where(Artifact.task_id == seeded.task_id),
        ).all()
    assert len(messages) == 1
    assert messages[0].role == "assistant"
    assert "[notes.txt line:1-" in messages[0].content
    assert "季度目标" in messages[0].content
    assert len(validations) == 1
    assert validations[0].status == "passed"
    assert validations[0].artifact_id is None
    assert validations[0].job_attempt_id == seeded.attempt_id
    assert validations[0].evidence_json["citations"][0]["locator"].startswith("line:")
    assert artifacts == []


@pytest.mark.asyncio
async def test_txt_read_answers_the_requested_line(tmp_path: Path) -> None:
    database = prepare_database(tmp_path)
    body = "\n".join(f"line {number}: value {number}" for number in range(1, 11)) + "\n"
    seeded = _seed(database, name="notes.txt", file_format="txt", body=body.encode())

    outcome = await _executor(database).execute(
        replace(_request(seeded), goal="What is line 8?"),
    )

    assert outcome.status == "succeeded"
    with database.sessions() as session:
        message = session.scalars(
            select(Message).where(Message.task_id == seeded.task_id),
        ).one()
    assert "line 8: value 8" in message.content
    assert "line 1: value 1" not in message.content
    citation = message.metadata_json["evidence"]["citations"][0]
    assert citation["locator"] == "line:8"


@pytest.mark.asyncio
async def test_csv_read_reports_dialect_columns_and_records(tmp_path: Path) -> None:
    database = prepare_database(tmp_path)
    seeded = _seed(database, name="sales.csv", file_format="csv", body=CSV_BODY.encode())

    outcome = await _executor(database).execute(_request(seeded))

    assert outcome.status == "succeeded"
    with database.sessions() as session:
        message = session.scalars(
            select(Message).where(Message.task_id == seeded.task_id),
        ).one()
    assert "部门" in message.content
    assert "2 行记录" in message.content
    assert "[sales.csv line:1-" in message.content


@pytest.mark.asyncio
async def test_csv_read_answers_the_requested_physical_line(tmp_path: Path) -> None:
    database = prepare_database(tmp_path)
    seeded = _seed(database, name="sales.csv", file_format="csv", body=CSV_BODY.encode())

    outcome = await _executor(database).execute(
        replace(_request(seeded), goal="What is line 3?"),
    )

    assert outcome.status == "succeeded"
    with database.sessions() as session:
        message = session.scalars(
            select(Message).where(Message.task_id == seeded.task_id),
        ).one()
    assert "部门: 市场部 | 金额: 800" in message.content
    assert "销售部" not in message.content
    citation = message.metadata_json["evidence"]["citations"][0]
    assert citation["locator"] == "line:3"


@pytest.mark.asyncio
async def test_hash_mismatch_blocks_the_read(tmp_path: Path) -> None:
    database = prepare_database(tmp_path)
    seeded = _seed(
        database,
        name="notes.txt",
        file_format="txt",
        body=TXT_BODY.encode(),
        frozen_hash=SHA_B,
    )

    outcome = await _executor(database).execute(_request(seeded, frozen=SHA_B))

    assert outcome.status == "failed"
    assert outcome.error_code == "JOB_INPUT_UNAVAILABLE"
    with database.sessions() as session:
        assert session.scalars(select(Message)).all() == []
        validation = session.scalars(select(ValidationResult)).one()
        invocation = session.scalars(select(ToolInvocation)).one()
        job = session.get(Job, seeded.job_id)
        attempt = session.get(JobAttempt, seeded.attempt_id)
        event_types = list(
            session.scalars(
                select(EventRow.type)
                .where(EventRow.task_id == seeded.task_id)
                .order_by(EventRow.id.asc()),
            ).all(),
        )
    assert validation.status == "failed"
    assert validation.severity == "error"
    assert validation.job_attempt_id == seeded.attempt_id
    assert validation.artifact_id is None
    assert invocation.status == "failed"
    assert invocation.result_json["error_code"] == "JOB_INPUT_UNAVAILABLE"
    assert job is not None and job.tool_call_count == 1
    assert attempt is not None and attempt.tool_call_count == 1
    assert event_types == [
        "tool.started",
        "tool.finished",
        "validation.finished",
    ]


@pytest.mark.asyncio
async def test_unsupported_format_fails_without_side_effects(tmp_path: Path) -> None:
    database = prepare_database(tmp_path)
    seeded = _seed(
        database,
        name="report.docx",
        file_format="docx",
        body=b"binary-ish",
    )

    outcome = await _executor(database).execute(_request(seeded))

    assert outcome.status == "failed"
    assert outcome.error_code == "UNSUPPORTED_FILE_TYPE"
    with database.sessions() as session:
        assert session.scalars(select(Message)).all() == []


@pytest.mark.asyncio
async def test_read_emits_tool_and_validation_events(tmp_path: Path) -> None:
    database = prepare_database(tmp_path)
    seeded = _seed(database, name="notes.txt", file_format="txt", body=TXT_BODY.encode())

    await _executor(database).execute(_request(seeded))

    with database.sessions() as session:
        rows = session.scalars(
            select(EventRow)
            .where(EventRow.task_id == seeded.task_id)
            .order_by(EventRow.id.asc()),
        ).all()
    adapter: TypeAdapter[ExecutionEvent] = TypeAdapter(ExecutionEvent)
    validated = [adapter.validate_python(_as_event(row)) for row in rows]
    assert [event.type for event in validated] == [
        "tool.started",
        "tool.finished",
        "validation.finished",
    ]

    with database.sessions() as session:
        invocation = session.scalars(select(ToolInvocation)).one()
        job = session.get(Job, seeded.job_id)
        attempt = session.get(JobAttempt, seeded.attempt_id)
    assert invocation.tool_name == "document.read"
    assert invocation.tool_version == 1
    assert invocation.attempt == 1
    assert invocation.status == "succeeded"
    assert invocation.duration_ms >= 0
    assert job is not None and job.tool_call_count == 1
    assert attempt is not None and attempt.tool_call_count == 1


def _as_event(row: EventRow) -> dict[str, object]:
    return {
        "seq": row.id,
        "type": row.type,
        "task_id": row.task_id,
        "turn_id": row.turn_id,
        "job_id": row.job_id,
        "timestamp": as_utc(row.created_at),
        "data": row.payload_json,
    }


@pytest.mark.asyncio
async def test_empty_text_file_warns_and_cites_nothing(tmp_path: Path) -> None:
    """An empty file is readable but must not produce a phantom line locator."""

    database = prepare_database(tmp_path)
    seeded = _seed(database, name="empty.txt", file_format="txt", body=b"   \n\n")

    outcome = await _executor(database).execute(_request(seeded))

    assert outcome.status == "warning"
    assert outcome.warning_codes == ("EMPTY_DOCUMENT",)
    with database.sessions() as session:
        message = session.scalars(
            select(Message).where(Message.task_id == seeded.task_id),
        ).one()
        validation = session.scalars(
            select(ValidationResult).where(ValidationResult.job_id == seeded.job_id),
        ).one()
    assert "line:" not in message.content
    assert "空文本文件" in message.content
    assert message.metadata_json["evidence"]["citations"] == []
    assert validation.status == "warning"
    assert validation.severity == "warning"
    assert validation.artifact_id is None


@pytest.mark.asyncio
async def test_header_only_csv_warns_without_records(tmp_path: Path) -> None:
    database = prepare_database(tmp_path)
    seeded = _seed(
        database,
        name="header.csv",
        file_format="csv",
        body=b"department,amount\n",
    )

    outcome = await _executor(database).execute(_request(seeded))

    assert outcome.status == "warning"
    assert outcome.warning_codes == ("EMPTY_DATASET",)
    with database.sessions() as session:
        message = session.scalars(
            select(Message).where(Message.task_id == seeded.task_id),
        ).one()
    assert "只有表头" in message.content
    assert "行记录" not in message.content


@pytest.mark.asyncio
async def test_undecodable_bytes_fail_without_side_effects(tmp_path: Path) -> None:
    database = prepare_database(tmp_path)
    seeded = _seed(
        database,
        name="broken.txt",
        file_format="txt",
        body=b"\xff\xff\xff",
    )

    outcome = await _executor(database).execute(_request(seeded))

    assert outcome.status == "failed"
    assert outcome.error_code == "INVALID_TEXT_ENCODING"
    with database.sessions() as session:
        assert session.scalars(select(Message)).all() == []
        validation = session.scalars(select(ValidationResult)).one()
        invocation = session.scalars(select(ToolInvocation)).one()
    assert validation.status == "failed"
    assert invocation.status == "failed"
    assert invocation.result_json["error_code"] == "INVALID_TEXT_ENCODING"
