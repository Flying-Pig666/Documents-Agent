# pyright: basic
"""T60 tests for validator aggregation and missing-check semantics."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from app.api.schemas.uploads import SupportedFormat
from app.validation import (
    ValidationCheck,
    ValidationContext,
    ValidationPipeline,
    ValidationReport,
)

Status = Literal["passed", "warning", "failed"]


def _check(name: str, status: Status, *, code: str) -> ValidationCheck:
    severity = "error" if status == "failed" else "warning" if status == "warning" else "info"
    return ValidationCheck(
        validator=name,
        status=status,
        severity=severity,
        summary=f"{name} {status}",
        code=code,
    )


@dataclass(frozen=True)
class _StaticValidator:
    name: str
    check: ValidationCheck

    def supports(self, file_format: SupportedFormat) -> bool:
        return file_format is SupportedFormat.TXT

    def validate(self, context: ValidationContext) -> tuple[ValidationCheck, ...]:
        del context
        return (self.check,)


@dataclass(frozen=True)
class _RaisingValidator:
    name: str = "raising"

    def supports(self, file_format: SupportedFormat) -> bool:
        return file_format is SupportedFormat.TXT

    def validate(self, context: ValidationContext) -> tuple[ValidationCheck, ...]:
        del context
        raise RuntimeError("validator exploded")


def _context(tmp_path: Path) -> ValidationContext:
    source = tmp_path / "input.txt"
    source.write_text("content", encoding="utf-8")
    return ValidationContext(path=source, file_format=SupportedFormat.TXT)


def test_report_aggregates_failed_over_warning_over_passed(tmp_path: Path) -> None:
    pipeline = ValidationPipeline(
        (
            _StaticValidator("pass", _check("pass", "passed", code="PASS")),
            _StaticValidator("warn", _check("warn", "warning", code="WARN")),
            _StaticValidator("fail", _check("fail", "failed", code="FAIL")),
        ),
    )

    report = pipeline.run(_context(tmp_path))

    assert report.status == "failed"
    assert [check.code for check in report.checks] == ["PASS", "WARN", "FAIL"]
    assert report.counts == {"passed": 1, "warning": 1, "failed": 1}


def test_empty_registry_emits_validator_missing_failure(tmp_path: Path) -> None:
    report = ValidationPipeline(()).run(_context(tmp_path))

    assert report.status == "failed"
    assert report.checks[0].code == "VALIDATOR_MISSING"
    assert report.checks[0].status == "failed"


def test_required_validator_missing_is_a_failure(tmp_path: Path) -> None:
    pipeline = ValidationPipeline(
        (_StaticValidator("pass", _check("pass", "passed", code="PASS")),),
        required_validators=("csv_structure",),
    )

    report = pipeline.run(_context(tmp_path))

    missing = [check for check in report.checks if check.code == "VALIDATOR_MISSING"]
    assert report.status == "failed"
    assert len(missing) == 1
    assert missing[0].evidence["missing_validator"] == "csv_structure"


def test_validator_exception_becomes_failed_check(tmp_path: Path) -> None:
    report = ValidationPipeline((_RaisingValidator(),)).run(_context(tmp_path))

    assert report.status == "failed"
    assert report.checks[0].code == "VALIDATOR_EXCEPTION"
    assert report.checks[0].evidence["error_type"] == "RuntimeError"


def test_report_accepts_no_checks_without_claiming_success() -> None:
    report = ValidationReport(checks=())

    assert report.status == "failed"
