"""Turn and task status aggregation (``Design.md`` 5.9 item 7).

Rules, in priority order:

1. Any interrupted job keeps the turn ``interrupted``; an interrupted run is never
   reported as failed, partially successful or warning.
2. No finished job at all means nothing is deliverable yet.
3. No deliverable terminal job means the turn ``failed``.
4. Deliverable and failed/blocked jobs together mean ``partial_success``.
5. Only warnings means ``warning``; everything clean means ``succeeded``.
"""

from __future__ import annotations

from collections.abc import Iterable

from app.api.schemas.tasks import JobStatus, TaskStatus, TurnStatus
from app.scheduling.readiness import SUCCESS_JOB_STATUSES, TERMINAL_JOB_STATUSES

DELIVERABLE_JOB_STATUSES = SUCCESS_JOB_STATUSES

_TURN_TO_TASK_STATUS = {
    TurnStatus.QUEUED: TaskStatus.QUEUED,
    TurnStatus.PLANNING: TaskStatus.RUNNING,
    TurnStatus.AWAITING_CLARIFICATION: TaskStatus.AWAITING_CLARIFICATION,
    TurnStatus.RUNNING: TaskStatus.RUNNING,
    TurnStatus.WAITING_DEPENDENCY: TaskStatus.WAITING_DEPENDENCY,
    TurnStatus.VALIDATING: TaskStatus.VALIDATING,
    TurnStatus.REPAIRING: TaskStatus.REPAIRING,
    TurnStatus.SUCCEEDED: TaskStatus.SUCCEEDED,
    TurnStatus.PARTIAL_SUCCESS: TaskStatus.PARTIAL_SUCCESS,
    TurnStatus.WARNING: TaskStatus.WARNING,
    TurnStatus.FAILED: TaskStatus.FAILED,
    TurnStatus.INTERRUPTED: TaskStatus.INTERRUPTED,
    TurnStatus.CANCELLED: TaskStatus.FAILED,
}


def aggregate_turn_status(
    job_statuses: Iterable[str],
    *,
    awaiting_executor: bool = False,
) -> TurnStatus:
    statuses = list(job_statuses)
    if not statuses:
        return TurnStatus.FAILED
    if JobStatus.INTERRUPTED.value in statuses:
        return TurnStatus.INTERRUPTED

    terminal = [status for status in statuses if status in TERMINAL_JOB_STATUSES]
    if not terminal:
        return (
            TurnStatus.WAITING_DEPENDENCY if awaiting_executor else TurnStatus.RUNNING
        )
    non_terminal = [
        status for status in statuses if status not in TERMINAL_JOB_STATUSES
    ]
    if non_terminal:
        if awaiting_executor or JobStatus.WAITING_DEPENDENCY.value in non_terminal:
            return TurnStatus.WAITING_DEPENDENCY
        return TurnStatus.RUNNING

    deliverable = [
        status for status in terminal if status in DELIVERABLE_JOB_STATUSES
    ]
    failed = [status for status in terminal if status not in DELIVERABLE_JOB_STATUSES]
    if not deliverable:
        return TurnStatus.FAILED
    if failed:
        return TurnStatus.PARTIAL_SUCCESS
    if all(status == JobStatus.SUCCEEDED.value for status in terminal):
        return TurnStatus.SUCCEEDED
    return TurnStatus.WARNING


def aggregate_task_status(turn_status: TurnStatus) -> TaskStatus:
    """Map a turn outcome onto the task-level status vocabulary."""

    return _TURN_TO_TASK_STATUS[turn_status]


def aggregate_counts(job_statuses: Iterable[str]) -> dict[str, int]:
    """Aggregate counters persisted into ``tasks.aggregate_json``.

    The counter keys match the summary vocabulary already stored by task
    creation: ``succeeded``/``warning``/``failed``/``blocked``.
    """

    counts = {
        "succeeded": 0,
        "warning": 0,
        "failed": 0,
        "blocked": 0,
        "interrupted": 0,
        "pending": 0,
    }
    for status in job_statuses:
        if status in counts:
            counts[status] += 1
        else:
            counts["pending"] += 1
    return counts
