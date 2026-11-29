"""Execution-time input materialisation and warning inheritance (T59).

``Design.md`` 5.9 items 3-5 require three things the plan alone cannot express:

1. a successor may only run once its predecessors published a verified artifact;
2. the successor's input hash is frozen from that published artifact, not from a
   path or a re-read of the file;
3. predecessor warnings travel into the successor's input metadata and are never
   cleared by later aggregation.

``materialize_job_inputs`` performs all three in one short transaction so the
scheduler never has to remember anything in memory.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.schemas.tasks import ArtifactState
from app.infrastructure.db.models.artifact import Artifact
from app.infrastructure.db.models.job import Job, JobDependency, JobInput
from app.infrastructure.db.models.task import TaskTurn

PLAN_JOB_ARTIFACT_INPUTS = "job_artifact_inputs"


@dataclass(frozen=True, slots=True)
class InputMaterialization:
    """Result of preparing one job's execution inputs."""

    job_row_id: str
    created_input_ids: tuple[str, ...] = ()
    inherited_warning_codes: tuple[str, ...] = ()
    blocked_reason: str | None = None

    @property
    def ready(self) -> bool:
        return self.blocked_reason is None


def plan_job_row_ids(session: Session, turn_id: str) -> dict[str, str]:
    """Map plan-local job ids to persisted job row ids for one turn."""

    turn = session.get(TaskTurn, turn_id)
    if turn is None or turn.plan_json is None:
        return {}
    raw = dict(turn.plan_json).get("job_row_ids")
    mapping = _as_object_dict(raw)
    if mapping is None:
        return {}
    return {str(plan_id): str(row_id) for plan_id, row_id in mapping.items()}


def _as_object_dict(value: object) -> dict[object, object] | None:
    """Narrow a stored JSON value to a plain mapping without trusting its keys."""

    if not isinstance(value, dict):
        return None
    return cast("dict[object, object]", value)


def _as_entry(value: object) -> dict[str, object] | None:
    """Narrow one stored JSON entry into a string-keyed mapping."""

    narrowed = _as_object_dict(value)
    if narrowed is None:
        return None
    return {str(key): item for key, item in narrowed.items()}


def published_artifact(session: Session, artifact_id: str | None) -> Artifact | None:
    """The artifact a predecessor published, or ``None`` when unusable."""

    if not artifact_id:
        return None
    artifact = session.get(Artifact, artifact_id)
    if artifact is None or artifact.state != ArtifactState.PUBLISHED.value:
        return None
    return artifact


def materialize_job_inputs(
    session: Session,
    *,
    job: Job,
    row_ids: dict[str, str],
) -> InputMaterialization:
    """Freeze predecessor artifacts as this job's inputs, or report why not."""

    spec = dict(job.execution_spec_json)
    raw_declared = spec.get(PLAN_JOB_ARTIFACT_INPUTS)
    declared: list[object] = (
        cast("list[object]", raw_declared) if isinstance(raw_declared, list) else []
    )

    created: list[str] = []
    inherited: set[str] = set()
    dependencies = session.scalars(
        select(JobDependency).where(JobDependency.job_id == job.id),
    ).all()
    for dependency in dependencies:
        predecessor = session.get(Job, dependency.depends_on_job_id)
        if predecessor is not None:
            inherited.update(str(code) for code in predecessor.warning_codes_json)

    existing_inputs = list(
        session.scalars(
            select(JobInput).where(
                JobInput.job_id == job.id,
                JobInput.input_kind == "artifact",
            ),
        ).all(),
    )
    existing_by_identity: dict[tuple[str, str, int], JobInput] = {}
    for existing_input in existing_inputs:
        metadata = _as_entry(existing_input.metadata_json)
        if metadata is None:
            continue
        identity = (
            str(metadata.get("plan_job_id", "")),
            existing_input.role,
            existing_input.ordinal,
        )
        existing_by_identity[identity] = existing_input

    for raw_entry in declared:
        entry = _as_entry(raw_entry)
        if entry is None:
            continue
        plan_job_id = str(entry.get("job_id", ""))
        predecessor_row_id = row_ids.get(plan_job_id)
        if predecessor_row_id is None:
            return InputMaterialization(
                job_row_id=job.id,
                blocked_reason=f"前驱 Job 未落库：{plan_job_id}",
            )
        predecessor = session.get(Job, predecessor_row_id)
        if predecessor is None:
            return InputMaterialization(
                job_row_id=job.id,
                blocked_reason=f"前驱 Job 不存在：{plan_job_id}",
            )
        artifact = published_artifact(session, predecessor.result_artifact_id)
        if artifact is None:
            return InputMaterialization(
                job_row_id=job.id,
                blocked_reason=f"前驱 {plan_job_id} 的产物未发布或不可用",
            )

        inherited.update(str(code) for code in predecessor.warning_codes_json)
        role = str(entry.get("role", "conversion_input"))
        ordinal_raw = entry.get("ordinal", 0)
        ordinal = ordinal_raw if isinstance(ordinal_raw, int) else 0

        identity = (plan_job_id, role, ordinal)
        existing = existing_by_identity.get(identity)
        if existing is not None:
            # A retry reuses the frozen row instead of re-freezing a new hash.
            existing.metadata_json = {
                **dict(existing.metadata_json),
                "inherited_warning_codes": sorted(inherited),
            }
            continue
        row = JobInput(
            job_id=job.id,
            input_kind="artifact",
            input_id=artifact.id,
            role=role,
            ordinal=ordinal,
            frozen_sha256=artifact.sha256,
            metadata_json={
                "plan_job_id": plan_job_id,
                "predecessor_job_row_id": predecessor.id,
                "inherited_warning_codes": sorted(inherited),
            },
        )
        session.add(row)
        session.flush()
        created.append(row.id)
        existing_by_identity[identity] = row

    if inherited:
        job.warning_codes_json = sorted({*job.warning_codes_json, *inherited})

    return InputMaterialization(
        job_row_id=job.id,
        created_input_ids=tuple(created),
        inherited_warning_codes=tuple(sorted(inherited)),
    )
