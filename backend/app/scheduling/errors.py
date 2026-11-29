"""Stable, user-readable domain errors for the Agent and Scheduler layers.

Every error carries an ``ErrorCode`` from ``app.api.errors`` so the worker can
persist a diagnosable failure without inventing a second error vocabulary
(``Design.md`` 9.9).
"""

from __future__ import annotations

from app.api.errors import ErrorCode


class DomainError(Exception):
    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        details: dict[str, object] | None = None,
    ) -> None:
        super().__init__(f"{code.value}: {message}")
        self.code = code
        self.message = message
        self.details = details or {}


class PlanValidationError(DomainError):
    """A plan cannot be persisted because it violates DAG rules."""


class ClarificationRequired(DomainError):
    """The turn must ask the user before a plan can be compiled."""

    def __init__(
        self,
        message: str,
        *,
        details: dict[str, object] | None = None,
    ) -> None:
        super().__init__(ErrorCode.TASK_NOT_READY, message, details=details)
