from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Literal

from app.templates.models import (
    TemplateLocator,
    TemplateManifest,
    TemplateMarker,
    TemplateMarkerKind,
)

DiagnosticSeverity = Literal['warning', 'error']


@dataclass(frozen=True, slots=True)
class TemplateDiagnostic:
    code: str
    severity: DiagnosticSeverity
    message: str
    locator: TemplateLocator
    suggestion: str
    blocks_generation: bool


def diagnose_template(
    manifest: TemplateManifest,
    *,
    available_fields: frozenset[str] | None = None,
) -> tuple[TemplateDiagnostic, ...]:
    diagnostics: list[TemplateDiagnostic] = []
    diagnostics.extend(_syntax_diagnostics(manifest))
    diagnostics.extend(_relationship_diagnostics(manifest))
    diagnostics.extend(_duplicate_field_diagnostics(manifest))
    if available_fields is not None:
        diagnostics.extend(_missing_field_diagnostics(manifest, available_fields))
    diagnostics.extend(_control_unit_diagnostics(manifest))
    unique: dict[tuple[str, tuple[tuple[str, str], ...]], TemplateDiagnostic] = {}
    for diagnostic in diagnostics:
        locator_key = tuple(
            sorted((key, str(value)) for key, value in diagnostic.locator.as_dict().items())
        )
        unique[(diagnostic.code, locator_key)] = diagnostic
    return tuple(sorted(unique.values(), key=_diagnostic_sort_key))


def _syntax_diagnostics(manifest: TemplateManifest) -> list[TemplateDiagnostic]:
    diagnostics: list[TemplateDiagnostic] = []
    for issue in manifest.syntax_issues:
        if issue.code == 'TEMPLATE_MARKER_UNCLOSED':
            diagnostics.append(
                _diagnostic(
                    'TEMPLATE_MARKER_UNCLOSED',
                    issue.locator,
                    'Template contains an unclosed marker.',
                    'Close the marker with }} or remove it from the template.',
                )
            )
        else:
            diagnostics.append(
                _diagnostic(
                    'TEMPLATE_EXPRESSION_UNSUPPORTED',
                    issue.locator,
                    'Template contains syntax outside the supported marker set.',
                    'Use only named fields, #each, #if, and image markers.',
                )
            )
    return diagnostics


def _relationship_diagnostics(manifest: TemplateManifest) -> list[TemplateDiagnostic]:
    return [
        _diagnostic(
            'TEMPLATE_EXTERNAL_RELATION_UNSAFE',
            TemplateLocator(part=relationship.part),
            f'Template contains an external relation: {relationship.target}',
            'Remove external relationships or replace them with local package resources.',
        )
        for relationship in manifest.relationships
        if relationship.target_mode == 'External'
    ]


def _duplicate_field_diagnostics(manifest: TemplateManifest) -> list[TemplateDiagnostic]:
    fields = [marker for marker in manifest.markers if marker.kind is TemplateMarkerKind.FIELD]
    counts = Counter(marker.name for marker in fields)
    diagnostics: list[TemplateDiagnostic] = []
    for marker in fields:
        if counts[marker.name] <= 1:
            continue
        diagnostics.append(
            TemplateDiagnostic(
                code='TEMPLATE_MARKER_DUPLICATE',
                severity='warning',
                message=f'Field {marker.name} is mapped more than once.',
                locator=marker.locator,
                suggestion='Confirm that every occurrence should use the same source field.',
                blocks_generation=False,
            )
        )
    return diagnostics


def _missing_field_diagnostics(
    manifest: TemplateManifest,
    available_fields: frozenset[str],
) -> list[TemplateDiagnostic]:
    diagnostics: list[TemplateDiagnostic] = []
    for marker in manifest.markers:
        if marker.role == 'end' or not marker.name:
            continue
        if _field_available(marker.name, available_fields):
            continue
        diagnostics.append(
            _diagnostic(
                'TEMPLATE_FIELD_MISSING',
                marker.locator,
                f'No data source supplies template field {marker.name}.',
                'Map the field to an available data source or make its block optional.',
            )
        )
    return diagnostics


def _control_unit_diagnostics(manifest: TemplateManifest) -> list[TemplateDiagnostic]:
    diagnostics: list[TemplateDiagnostic] = []
    stack: list[TemplateMarker] = []
    for marker in manifest.markers:
        if marker.role == 'start':
            stack.append(marker)
            if (
                marker.unit == 'worksheet_row'
                and marker.locator.unit_start_row is not None
                and marker.locator.unit_start_row == marker.locator.unit_end_row
            ):
                diagnostics.append(_invalid_unit(marker))
            continue
        if marker.role != 'end':
            continue
        if not stack:
            diagnostics.append(_invalid_unit(marker, unmatched=True))
            continue
        top = stack[-1]
        if top.kind is marker.kind:
            stack.pop()
            continue
        matching_index = next(
            (
                index
                for index in range(len(stack) - 1, -1, -1)
                if stack[index].kind is marker.kind
            ),
            None,
        )
        if matching_index is None:
            diagnostics.append(_invalid_unit(marker, unmatched=True))
            continue
        crossing = stack[matching_index]
        diagnostics.append(_invalid_unit(crossing))
        diagnostics.append(_invalid_unit(marker, unmatched=True))
        for item in stack[matching_index + 1 :]:
            diagnostics.append(_invalid_unit(item))
        stack = stack[:matching_index]
    for marker in stack:
        diagnostics.append(
            _diagnostic(
                'TEMPLATE_MARKER_UNCLOSED',
                marker.locator,
                f'Template control block {marker.name or marker.kind.value} is not closed.',
                'Add the matching closing marker before the end of its unit.',
            )
        )
    return diagnostics


def _field_available(name: str, available_fields: frozenset[str]) -> bool:
    if name in available_fields:
        return True
    root = name.split('.', maxsplit=1)[0]
    return root in available_fields


def _invalid_unit(
    marker: TemplateMarker,
    *,
    unmatched: bool = False,
) -> TemplateDiagnostic:
    code = (
        'TEMPLATE_OPTIONAL_UNIT_INVALID'
        if marker.kind is TemplateMarkerKind.OPTIONAL
        else 'TEMPLATE_REPEAT_UNIT_INVALID'
    )
    detail = (
        'is not matched inside a complete supported unit'
        if unmatched
        else 'has an unsafe boundary'
    )
    return _diagnostic(
        code,
        marker.locator,
        f'Template control block {marker.name or marker.kind.value} {detail}.',
        'Keep each control block within one paragraph, row, or slide shape.',
    )


def _diagnostic(
    code: str,
    locator: TemplateLocator,
    message: str,
    suggestion: str,
) -> TemplateDiagnostic:
    return TemplateDiagnostic(
        code=code,
        severity='error',
        message=message,
        locator=locator,
        suggestion=suggestion,
        blocks_generation=True,
    )


def _diagnostic_sort_key(diagnostic: TemplateDiagnostic) -> tuple[object, ...]:
    locator = diagnostic.locator
    return (
        locator.part,
        locator.slide_index if locator.slide_index is not None else -1,
        locator.shape_path,
        locator.sheet_name or '',
        locator.row_number if locator.row_number is not None else -1,
        locator.column_number if locator.column_number is not None else -1,
        locator.paragraph_index if locator.paragraph_index is not None else -1,
        locator.char_start if locator.char_start is not None else -1,
        diagnostic.code,
    )
