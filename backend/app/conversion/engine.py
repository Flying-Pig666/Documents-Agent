from __future__ import annotations

import hashlib
import shutil
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from app.api.schemas.uploads import SupportedFormat
from app.conversion.registry import ConversionRegistry, default_conversion_registry
from app.infrastructure.paths import PathForbiddenError, ensure_within

if TYPE_CHECKING:
    from app.conversion.pdf import OfficePdfGate


@dataclass(frozen=True, slots=True)
class ConversionRequest:
    source_path: Path
    output_path: Path
    workspace_root: Path
    source_paths: tuple[Path, ...] = ()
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
    office_gate: OfficePdfGate | None = None,
) -> ConversionResult:
    active_registry = registry or default_conversion_registry()
    sources = _all_sources(request)
    source = _require_within(request.workspace_root, request.source_path, "source")
    output = _require_within(request.workspace_root, request.output_path, "output")
    if output in sources:
        raise FileExistsError("conversion output must not replace its source")
    if output.exists():
        raise FileExistsError(output)

    source_format = request.resolved_source_format()
    target_format = request.resolved_target_format()
    spec = active_registry.get(source_format, target_format)
    source_hashes = {path: _sha256(path) for path in sources}
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        if source_format in {
            SupportedFormat.TXT,
            SupportedFormat.MD,
            SupportedFormat.CSV,
        } and target_format in {
            SupportedFormat.DOCX,
            SupportedFormat.PPTX,
            SupportedFormat.PDF,
        }:
            from app.conversion.compose import compose_text_or_table

            result = compose_text_or_table(request, spec=spec)
        elif source_format in {
            SupportedFormat.PNG,
            SupportedFormat.JPEG,
            SupportedFormat.WEBP,
        } and target_format in {
            SupportedFormat.PNG,
            SupportedFormat.JPEG,
            SupportedFormat.WEBP,
            SupportedFormat.DOCX,
            SupportedFormat.PPTX,
            SupportedFormat.PDF,
        }:
            from app.conversion.compose import compose_images

            result = compose_images(request, spec=spec)
        elif source_format in {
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
        elif (
            source_format
            in {
                SupportedFormat.DOCX,
                SupportedFormat.XLSX,
                SupportedFormat.PPTX,
            }
            and target_format is SupportedFormat.PDF
        ):
            if office_gate is None:
                raise RuntimeError("Office PDF conversion requires an Office gate")
            from app.conversion.pdf import convert_office_to_pdf

            result = convert_office_to_pdf(request, gate=office_gate, spec=spec)
        elif source_format is SupportedFormat.PDF and target_format in {
            SupportedFormat.TXT,
            SupportedFormat.MD,
            SupportedFormat.CSV,
        }:
            from app.conversion.pdf import pdf_to_csv, pdf_to_text_markdown

            result = (
                pdf_to_csv(request, spec=spec)
                if target_format is SupportedFormat.CSV
                else pdf_to_text_markdown(request, spec=spec)
            )
        elif source_format is SupportedFormat.PDF and target_format in {
            SupportedFormat.PNG,
            SupportedFormat.JPEG,
            SupportedFormat.WEBP,
        }:
            from app.conversion.page_images import pdf_to_page_images

            result = pdf_to_page_images(request, spec=spec)
        else:
            raise NotImplementedError(spec.key.label)
    except Exception:
        _remove_output(output, request.workspace_root)
        raise
    outputs = result.outputs or (output,)
    if not all(path.is_file() for path in outputs):
        raise RuntimeError("conversion did not create its output")
    if _sha256(source) != source_hashes[source] or any(
        _sha256(path) != source_hashes[path] for path in sources
    ):
        _remove_output(output, request.workspace_root)
        raise RuntimeError("source changed during conversion")
    return result


def _all_sources(request: ConversionRequest) -> tuple[Path, ...]:
    paths: list[Path] = []
    seen: set[Path] = set()
    for candidate in (request.source_path, *request.source_paths):
        path = _require_within(request.workspace_root, candidate, 'source')
        if not path.is_file():
            raise FileNotFoundError(path)
        if path not in seen:
            seen.add(path)
            paths.append(path)
    return tuple(paths)


def _remove_output(path: Path, root: Path) -> None:
    try:
        resolved = ensure_within(root, path)
    except PathForbiddenError:
        return
    if resolved.is_file():
        resolved.unlink(missing_ok=True)
    elif resolved.is_dir():
        shutil.rmtree(resolved)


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
