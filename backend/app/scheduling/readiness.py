"""Recompute dependency state from persisted facts (``Design.md`` 5.9 item 2).

The function is pure with respect to the database session: it reads jobs and
dependency edges, then returns the transitions that changed. Callers persist the
transitions and emit the matching events, so the scheduler never holds state in
process memory.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.schemas.tasks import DependencyState, JobStatus
from app.infrastructure.db.models.job import Job, JobDependency

TERMINAL_JOB_STATUSES = frozenset(
    {
        JobStatus.SUCCEEDED.value,
        JobStatus.WARNING.value,
        JobStatus.FAILED.value,
        JobStatus.BLOCKED.value,
        JobStatus.INTERRUPTED.value,
    },
)
SUCCESS_JOB_STATUSES = frozenset(
    {JobStatus.SUCCEEDED.value, JobStatus.WARNING.value},
)
FAILURE_JOB_STATUSES = frozenset(
    {
        JobStatus.FAILED.value,
        JobStatus.BLOCKED.value,
        JobStatus.INTERRUPTED.value,
    },
)


@dataclass(frozen=True, slots=True)
class ReadinessUpdate:
    job_row_id: str
    job_type: str
    previous_status: JobStatus
    status: JobStatus
    dependency_state: DependencyState
    blocked_reason: str | None


def read_turn_jobs(session: Session, turn_id: str) -> list[Job]:
    return list(
        session.scalars(
            select(Job)
            .where(Job.turn_id == turn_id)
            .order_by(Job.plan_index.asc()),
        ).all(),
    )


def read_dependencies(session: Session, turn_id: str) -> dict[str, tuple[str, ...]]:
    rows = session.execute(
        select(JobDependency.job_id, JobDependency.depends_on_job_id).join(
            Job,
            Job.id == JobDependency.job_id,
        ).where(Job.turn_id == turn_id),
    ).all()
    edges: dict[str, list[str]] = {}
    for job_id, depends_on_job_id in rows:
        edges.setdefault(job_id, []).append(depends_on_job_id)
    return {job_id: tuple(sorted(parents)) for job_id, parents in edges.items()}


def recompute_readiness(
    session: Session,
    *,
    turn_id: str,
) -> tuple[ReadinessUpdate, ...]:
    """Return the dependency-state transitions for a turn."""

    jobs = read_turn_jobs(session, turn_id)
    if not jobs:
        return ()
    dependencies = read_dependencies(session, turn_id)
    statuses = {job.id: job.status for job in jobs}
    updates: list[ReadinessUpdate] = []

    for job in jobs:
        if job.status in TERMINAL_JOB_STATUSES:
            continue
        parents = dependencies.get(job.id, ())
        parent_states = [
            (parent, statuses[parent]) for parent in parents if parent in statuses
        ]
        parent_statuses = [status for _, status in parent_states]

        blocked = [
            parent
            for parent, status in parent_states
            if status in FAILURE_JOB_STATUSES
        ]
        if blocked:
            dependency_state = DependencyState.BLOCKED
            status = JobStatus.BLOCKED
            reason = "必要前驱失败或产物不可用"
        elif not parent_statuses or all(
            status in SUCCESS_JOB_STATUSES for status in parent_statuses
        ):
            dependency_state = DependencyState.READY
            status = JobStatus.PLANNED
            reason = None
        else:
            dependency_state = DependencyState.WAITING
            status = JobStatus.WAITING_DEPENDENCY
            reason = None

        if (
            job.dependency_state == dependency_state.value
            and job.status == status.value
        ):
            continue
        updates.append(
            ReadinessUpdate(
                job_row_id=job.id,
                job_type=job.job_type,
                previous_status=JobStatus(job.status),
                status=status,
                dependency_state=dependency_state,
                blocked_reason=reason,
            ),
        )
        job.dependency_state = dependency_state.value
        job.status = status.value
    return tuple(updates)


def ready_jobs(session: Session, turn_id: str) -> tuple[Job, ...]:
    """Ready, not-yet-executed jobs in deterministic plan order."""

    return tuple(
        job
        for job in read_turn_jobs(session, turn_id)
        if job.dependency_state == DependencyState.READY.value
        and job.status == JobStatus.PLANNED.value
    )
