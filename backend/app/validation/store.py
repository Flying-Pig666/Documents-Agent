from __future__ import annotations

import json
from typing import cast

from sqlalchemy.orm import Session

from app.infrastructure.db.models.job import ValidationResult
from app.validation.models import ValidationReport


class ValidationStore:
    @staticmethod
    def persist(
        session: Session,
        *,
        task_id: str,
        turn_id: str,
        job_id: str,
        job_attempt_id: str,
        artifact_id: str | None,
        report: ValidationReport,
    ) -> tuple[ValidationResult, ...]:
        rows: list[ValidationResult] = []
        for check in report.checks:
            evidence: dict[str, object] = {
                **check.evidence,
                "code": check.code,
                "assertions": [assertion.as_dict() for assertion in check.assertions],
                "locator": check.locator,
                "suggested_action": check.suggested_action,
            }
            row = ValidationResult(
                task_id=task_id,
                turn_id=turn_id,
                job_id=job_id,
                job_attempt_id=job_attempt_id,
                artifact_id=artifact_id,
                validator=check.validator,
                status=check.status,
                severity=check.severity,
                summary=check.summary,
                evidence_json=_json_object(evidence),
            )
            session.add(row)
            rows.append(row)
        session.flush()
        return tuple(rows)


def _json_object(value: dict[str, object]) -> dict[str, object]:
    encoded = json.dumps(value, ensure_ascii=False, default=str)
    decoded: object = json.loads(encoded)
    if not isinstance(decoded, dict):
        raise TypeError("validation evidence must serialize to an object")
    return cast("dict[str, object]", decoded)
