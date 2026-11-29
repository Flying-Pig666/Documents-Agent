# pyright: basic
"""T60 tests for persisted validation evidence."""

from __future__ import annotations

from pathlib import Path

from app.infrastructure.db.models.artifact import Artifact
from app.infrastructure.db.models.job import Job, JobAttempt, ValidationResult
from app.validation import (
    ValidationAssertion,
    ValidationCheck,
    ValidationReport,
    ValidationStore,
)

from backend.tests.support.agent_fixtures import create_task_with_turn, prepare_database


def test_store_writes_one_row_per_check_with_structured_evidence(tmp_path: Path) -> None:
    database = prepare_database(tmp_path)
    task_id, turn_id, _ = create_task_with_turn(database.sessions)
    with database.sessions() as session:
        job = Job(
            task_id=task_id,
            turn_id=turn_id,
            plan_index=1,
            job_type="generate_from_scratch",
            goal="Generate a report",
            target_format="txt",
        )
        session.add(job)
        session.flush()
        attempt = JobAttempt(job_id=job.id, attempt_no=1)
        session.add(attempt)
        session.flush()
        artifact = Artifact(
            task_id=task_id,
            turn_id=turn_id,
            job_id=job.id,
            kind="output",
            format="txt",
            relative_path=f"tasks/{task_id}/output/result.txt",
            sha256="a" * 64,
            size_bytes=12,
            state="staged",
        )
        session.add(artifact)
        session.flush()
        report = ValidationReport(
            checks=(
                ValidationCheck(
                    validator="text_encoding",
                    status="passed",
                    severity="info",
                    summary="UTF-8 decoded strictly",
                    code="TEXT_ENCODING",
                    evidence={"encoding": "utf-8"},
                    locator="file:1",
                    suggested_action=None,
                    assertions=(
                        ValidationAssertion(
                            code="strict_decode",
                            status="passed",
                            expected="supported encoding",
                            observed="utf-8",
                        ),
                    ),
                ),
                ValidationCheck(
                    validator="text_structure",
                    status="warning",
                    severity="warning",
                    summary="No document heading",
                    code="MD_HEADING_MISSING",
                    evidence={"heading_count": 0},
                    locator="document:1",
                    suggested_action="Add a heading before publication.",
                ),
            ),
        )

        rows = ValidationStore.persist(
            session,
            task_id=task_id,
            turn_id=turn_id,
            job_id=job.id,
            job_attempt_id=attempt.id,
            artifact_id=artifact.id,
            report=report,
        )
        session.commit()

    assert len(rows) == 2
    assert [row.validator for row in rows] == ["text_encoding", "text_structure"]
    assert rows[0].artifact_id is not None
    assert rows[0].evidence_json["code"] == "TEXT_ENCODING"
    assert rows[0].evidence_json["locator"] == "file:1"
    assert rows[0].evidence_json["assertions"][0]["code"] == "strict_decode"
    assert rows[1].status == "warning"
    assert rows[1].evidence_json["suggested_action"] == "Add a heading before publication."
    with database.sessions() as session:
        stored = session.query(ValidationResult).all()
        assert len(stored) == 2
