from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from app.api.schemas.uploads import SupportedFormat
from app.conversion.registry import ConversionRegistry, default_conversion_registry
from app.infrastructure.paths import PathForbiddenError, ensure_within


@dataclass(frozen=True, slots=True)
class ConversionRequest:
    source_path: Path
    output_path: Path
    workspace_root: Path
    arguments: Mapping[str, object] = field(default_factory=dict[str, object])
    source_format: SupportedFormat | None = None
    target_format: SupportedFormat | None = None

    def resolved_source_format(self) -> SupportedFormat:
        return self.source_format or _format_from_path(self.source_path)

    def resolved_target_format(self) -> SupportedFormat:
        return self.target_format or _format_from_path(self.output_path)


@dataclass(frozen=True, slots=True)
class ConversionResult:
    output_path: Path
    source_hash: str
    output_hash: str
    fidelity: str
    warnings: tuple[str, ...]
    manifest: dict[str, object] = field(default_factory=dict[str, object])
    outputs: tuple[Path, ...] = ()


def convert_document(
    request: ConversionRequest,
    *,
    registry: ConversionRegistry | None = None,
) -> ConversionResult:
    active_registry = registry or default_conversion_registry()
    source = _require_within(request.workspace_root, request.source_path, "source")
    output = _require_within(request.workspace_root, request.output_path, "output")
    if not source.is_file():
        raise FileNotFoundError(source)
    if output == source:
        raise FileExistsError("conversion output must not replace its source")
    if output.exists():
        raise FileExistsError(output)

    source_format = request.resolved_source_format()
    target_format = request.resolved_target_format()
    spec = active_registry.get(source_format, target_format)
    source_hash = _sha256(source)
    output.parent.mkdir(parents=True, exist_ok=True)
    created = False
    try:
        if source_format in {
            SupportedFormat.CSV,
            SupportedFormat.XLSX,
            SupportedFormat.TXT,
            SupportedFormat.MD,
        } and target_format in {
            SupportedFormat.CSV,
            SupportedFormat.XLSX,
            SupportedFormat.TXT,
            SupportedFormat.MD,
        }:
            from app.conversion.text_table import convert_text_table

            result = convert_text_table(request, spec=spec)
        elif source_format in {SupportedFormat.DOCX, SupportedFormat.PPTX} and target_format in {
            SupportedFormat.TXT,
            SupportedFormat.MD,
        }:
            from app.conversion.office_extract import convert_office_to_text

            result = convert_office_to_text(request, spec=spec)
        else:
            raise NotImplementedError(spec.key.label)
        created = True
    except Exception:
        output.unlink(missing_ok=True)
        raise
    if not created or not output.is_file():
        raise RuntimeError("conversion did not create its output")
    if _sha256(source) != source_hash:
        output.unlink(missing_ok=True)
        raise RuntimeError("source changed during conversion")
    return result


def _require_within(root: Path, candidate: Path, label: str) -> Path:
    try:
        return ensure_within(root, candidate)
    except PathForbiddenError as exc:
        raise ValueError(f"{label} is outside workspace") from exc


def _format_from_path(path: Path) -> SupportedFormat:
    suffix = path.suffix.lower().lstrip(".")
    if suffix == "jpg":
        suffix = "jpeg"
    return SupportedFormat(suffix)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256(path: Path) -> str:
    return sha256_file(path)
