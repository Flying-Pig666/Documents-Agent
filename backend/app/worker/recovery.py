from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.schemas.events import (
    JobStatusEventData,
    TaskFinishedEventData,
    TurnFinishedEventData,
)
from app.api.schemas.tasks import (
    DependencyState,
    JobStatus,
    TaskStatus,
    TurnStatus,
)
from app.application.events import append_event
from app.infrastructure.db.models.job import Job
from app.worker.lease import RecoveredTask


def append_recovery_events(session: Session, task: RecoveredTask) -> None:
    """Append interruption events without committing the surrounding transaction."""

    if task.job_ids:
        jobs = session.scalars(
            select(Job)
            .where(Job.id.in_(task.job_ids))
            .order_by(Job.plan_index.asc(), Job.id.asc())
        ).all()
        for job in jobs:
            append_event(
                session,
                task_id=task.task_id,
                turn_id=job.turn_id,
                job_id=job.id,
                event_type="job.status",
                severity="warning",
                message="Job 因 Worker 中断被标记为 interrupted",
                data=JobStatusEventData(
                    status=JobStatus.INTERRUPTED,
                    dependency_state=DependencyState(job.dependency_state),
                ),
                created_at=task.recovered_at,
            )
    for turn_id in task.turn_ids:
        append_event(
            session,
            task_id=task.task_id,
            turn_id=turn_id,
            job_id=None,
            event_type="turn.finished",
            severity="warning",
            message="轮次因 Worker 中断被标记为 interrupted",
            data=TurnFinishedEventData(turn_status=TurnStatus.INTERRUPTED),
            created_at=task.recovered_at,
        )
    append_event(
        session,
        task_id=task.task_id,
        turn_id=task.turn_ids[-1] if task.turn_ids else None,
        job_id=None,
        event_type="task.finished",
        severity="warning",
        message="任务因 Worker 中断被标记为 interrupted",
        data=TaskFinishedEventData(task_status=TaskStatus.INTERRUPTED),
        created_at=task.recovered_at,
    )
