from __future__ import annotations

import hashlib
import os
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from docx import Document
from openpyxl import load_workbook
from PIL import Image
from pptx import Presentation

from app.api.errors import AppError, ErrorCode
from app.api.schemas.uploads import SupportedFormat
from app.conversion.registry import UnsupportedConversionError
from app.documents.tables.csv_adapter import parse_csv_document
from app.documents.text.decoder import TextDecodingError, decode_text
from app.documents.text.document import parse_text_document
from app.infrastructure.paths import PathForbiddenError, ensure_within
from app.scheduling.generation import GenerationSpec

DIRECT_GENERATION_FORMATS = frozenset(
    {
        SupportedFormat.DOCX,
        SupportedFormat.XLSX,
        SupportedFormat.PPTX,
        SupportedFormat.MD,
        SupportedFormat.TXT,
        SupportedFormat.CSV,
    },
)


class GenerationBuildError(AppError):
    pass


@dataclass(frozen=True, slots=True)
class GenerationBuildRequest:
    spec: GenerationSpec
    output_path: Path
    workspace_root: Path
    image_paths: Mapping[str, Path] = field(default_factory=dict[str, Path])


@dataclass(frozen=True, slots=True)
class GenerationBuildResult:
    output_path: Path
    output_hash: str
    target_format: str
    section_count: int
    table_count: int
    slide_count: int
    warning_codes: tuple[str, ...]
    manifest: dict[str, object]


@dataclass(frozen=True, slots=True)
class BuiltContent:
    warning_codes: tuple[str, ...] = ()
    table_count: int = 0
    slide_count: int = 0
    embedded_images: int = 0


def build_generation(request: GenerationBuildRequest) -> GenerationBuildResult:
    target = request.spec.target_format
    if target is SupportedFormat.PDF:
        raise GenerationBuildError(
            ErrorCode.GENERATION_SPEC_INVALID,
            "PDF generation must use a registered conversion job",
            details={"target_format": target.value, "conversion_required": True},
        )
    if target not in DIRECT_GENERATION_FORMATS:
        raise GenerationBuildError(
            ErrorCode.GENERATION_SPEC_INVALID,
            f"target format cannot be generated directly: {target.value}",
            details={"target_format": target.value},
        )

    output = _contained_path(request.workspace_root, request.output_path, "output")
    if output.suffix.lower() != f".{target.value}":
        raise GenerationBuildError(
            ErrorCode.GENERATION_SPEC_INVALID,
            "output extension does not match the generation target",
            details={"target_format": target.value, "extension": output.suffix},
        )
    if output.exists():
        raise FileExistsError(output)

    resolved_images = _resolve_images(request)
    output.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{output.stem}-",
        suffix=output.suffix,
        dir=output.parent,
    )
    os.close(descriptor)
    temporary = Path(temporary_name)
    temporary.unlink()
    try:
        built = _build_target(request.spec, temporary, resolved_images)
        _reopen_output(temporary, target)
        if output.exists():
            raise FileExistsError(output)
        os.replace(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)

    output_hash = _sha256(output)
    manifest: dict[str, object] = {
        "target_format": target.value,
        "section_count": len(request.spec.sections),
        "table_count": built.table_count,
        "slide_count": built.slide_count,
        "source_count": len(request.spec.source_refs),
        "embedded_images": built.embedded_images,
    }
    return GenerationBuildResult(
        output_path=output,
        output_hash=output_hash,
        target_format=target.value,
        section_count=len(request.spec.sections),
        table_count=built.table_count,
        slide_count=built.slide_count,
        warning_codes=built.warning_codes,
        manifest=manifest,
    )


def _build_target(
    spec: GenerationSpec,
    output: Path,
    images: Mapping[str, Path],
) -> BuiltContent:
    from app.generation.builders import (
        build_csv,
        build_docx,
        build_markdown,
        build_pptx,
        build_text,
        build_xlsx,
    )

    builders = {
        SupportedFormat.DOCX: build_docx,
        SupportedFormat.XLSX: build_xlsx,
        SupportedFormat.PPTX: build_pptx,
        SupportedFormat.MD: build_markdown,
        SupportedFormat.TXT: build_text,
        SupportedFormat.CSV: build_csv,
    }
    try:
        builder = builders[spec.target_format]
    except KeyError as exc:
        raise UnsupportedConversionError(
            SupportedFormat.TXT,
            spec.target_format,
        ) from exc
    return builder(spec, output, images)


def _resolve_images(request: GenerationBuildRequest) -> dict[str, Path]:
    resolved: dict[str, Path] = {}
    used_refs = {
        value
        for item in request.spec.images
        if isinstance((value := item.get("source_ref")), str) and value
    }
    for source_ref in sorted(used_refs):
        candidate = request.image_paths.get(source_ref)
        if candidate is None:
            raise GenerationBuildError(
                ErrorCode.GENERATION_SPEC_INVALID,
                "generation image source is unavailable",
                details={"source_ref": source_ref},
            )
        path = _contained_path(request.workspace_root, candidate, "image")
        if not path.is_file():
            raise GenerationBuildError(
                ErrorCode.GENERATION_SPEC_INVALID,
                "generation image does not exist",
                details={"source_ref": source_ref},
            )
        try:
            with Image.open(path) as image:
                image.verify()
        except Exception as exc:
            raise GenerationBuildError(
                ErrorCode.IMAGE_DECODE_FAILED,
                "generation image cannot be decoded",
                details={"source_ref": source_ref},
            ) from exc
        resolved[source_ref] = path
    return resolved


def _contained_path(root: Path, candidate: Path, label: str) -> Path:
    try:
        return ensure_within(root, candidate)
    except PathForbiddenError as exc:
        raise GenerationBuildError(
            ErrorCode.PATH_FORBIDDEN,
            f"{label} path is outside the workspace",
            details={"path_kind": label},
        ) from exc


def _reopen_output(path: Path, target: SupportedFormat) -> None:
    try:
        if target is SupportedFormat.DOCX:
            document = Document(str(path))
            if not document.paragraphs and not document.tables:
                raise ValueError("DOCX has no content")
        elif target is SupportedFormat.XLSX:
            workbook = load_workbook(path, read_only=True, data_only=False)
            try:
                if not workbook.sheetnames:
                    raise ValueError("XLSX has no worksheets")
            finally:
                workbook.close()
        elif target is SupportedFormat.PPTX:
            presentation = Presentation(str(path))
            if not presentation.slides:
                raise ValueError("PPTX has no slides")
        elif target in {SupportedFormat.MD, SupportedFormat.TXT}:
            decoded = decode_text(path.read_bytes())
            parse_text_document(decoded.text)
        elif target is SupportedFormat.CSV:
            parse_csv_document(path.read_bytes())
    except (OSError, ValueError, TextDecodingError) as exc:
        raise GenerationBuildError(
            ErrorCode.TOOL_FAILED,
            "generated output could not be reopened",
            details={"target_format": target.value},
        ) from exc


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
