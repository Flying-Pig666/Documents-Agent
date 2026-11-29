from __future__ import annotations

from collections.abc import Iterable, Sequence

from app.validation.models import (
    ValidationCheck,
    ValidationContext,
    ValidationReport,
    Validator,
)


class ValidationPipeline:
    def __init__(
        self,
        validators: Iterable[Validator] = (),
        *,
        required_validators: Sequence[str] = (),
    ) -> None:
        self._validators = tuple(validators)
        self._required = tuple(dict.fromkeys(required_validators))

    def run(self, context: ValidationContext) -> ValidationReport:
        checks: list[ValidationCheck] = []
        completed_names: set[str] = set()
        for validator in self._validators:
            if not validator.supports(context.file_format):
                continue
            try:
                result = validator.validate(context)
                normalized = _normalize(result)
            except Exception as exc:
                checks.append(
                    ValidationCheck(
                        validator=validator.name,
                        status="failed",
                        severity="error",
                        summary=f"validator raised {type(exc).__name__}",
                        code="VALIDATOR_EXCEPTION",
                        evidence={"error_type": type(exc).__name__},
                        suggested_action="Fix the validator before publishing this artifact.",
                    ),
                )
            else:
                checks.extend(normalized)
                completed_names.add(validator.name)

        for name in self._required:
            if name not in completed_names:
                checks.append(_missing_check(name))
        if not any(validator.supports(context.file_format) for validator in self._validators):
            checks.append(_missing_check("applicable_validator"))
        return ValidationReport(checks=tuple(checks))


def _normalize(
    value: ValidationCheck | Sequence[ValidationCheck],
) -> tuple[ValidationCheck, ...]:
    if isinstance(value, ValidationCheck):
        return (value,)
    return tuple(value)


def _missing_check(name: str) -> ValidationCheck:
    return ValidationCheck(
        validator="validation_pipeline",
        status="failed",
        severity="error",
        summary=f"required validator is missing: {name}",
        code="VALIDATOR_MISSING",
        evidence={"missing_validator": name},
        suggested_action="Register and run the validator before publication.",
    )
