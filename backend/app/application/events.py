from __future__ import annotations

from datetime import UTC, datetime
from typing import cast

from pydantic import BaseModel, TypeAdapter
from sqlalchemy.orm import Session

from app.api.schemas.events import ExecutionEvent
from app.infrastructure.db.models.event import ExecutionEvent as ExecutionEventRecord
from app.infrastructure.db.time import as_utc
from app.infrastructure.observability import redact_for_logging

_EVENT_ADAPTER: TypeAdapter[ExecutionEvent] = TypeAdapter(ExecutionEvent)


def append_event(
    session: Session,
    *,
    task_id: str,
    turn_id: str | None,
    job_id: str | None,
    event_type: str,
    severity: str,
    message: str,
    data: BaseModel,
    created_at: datetime | None = None,
) -> ExecutionEvent:
    redacted_message = redact_for_logging(message)
    redacted_payload = redact_for_logging(data.model_dump(mode="json"))
    if not isinstance(redacted_message, str) or not isinstance(redacted_payload, dict):
        raise TypeError("event message and payload must redact to serializable values")
    record = ExecutionEventRecord(
        task_id=task_id,
        turn_id=turn_id,
        job_id=job_id,
        type=event_type,
        severity=severity,
        message=redacted_message,
        payload_json=cast(dict[str, object], redacted_payload),
        created_at=created_at or datetime.now(UTC),
    )
    session.add(record)
    session.flush()
    return record_to_execution_event(record)


def record_to_execution_event(record: ExecutionEventRecord) -> ExecutionEvent:
    return _EVENT_ADAPTER.validate_python(
        {
            "seq": record.id,
            "type": record.type,
            "task_id": record.task_id,
            "turn_id": record.turn_id,
            "job_id": record.job_id,
            "timestamp": as_utc(record.created_at),
            "data": record.payload_json,
        }
    )
