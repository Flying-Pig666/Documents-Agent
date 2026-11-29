# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

from __future__ import annotations

import csv
import io
from collections.abc import Mapping
from pathlib import Path
from typing import Protocol

import pymupdf

from app.api.schemas.uploads import SupportedFormat
from app.conversion.engine import ConversionRequest, ConversionResult, sha256_file
from app.conversion.registry import ConversionSpec
from app.documents.pdf.reader import read_pdf_snapshot
from app.documents.snapshot import DocumentBlock


class OfficePdfGate(Protocol):
    def render_word_to_pdf(
        self,
        source_path: str | Path,
        output_path: str | Path,
        workspace_root: str | Path,
    ) -> Path: ...

    def render_excel_to_pdf(
        self,
        source_path: str | Path,
        output_path: str | Path,
        workspace_root: str | Path,
    ) -> Path: ...

    def render_powerpoint_to_pdf(
        self,
        source_path: str | Path,
        output_path: str | Path,
        workspace_root: str | Path,
    ) -> Path: ...


def convert_office_to_pdf(
    request: ConversionRequest,
    *,
    gate: OfficePdfGate,
    spec: ConversionSpec,
) -> ConversionResult:
    source = request.source_path.resolve()
    output = request.output_path.resolve()
    source_format = request.resolved_source_format()
    if source_format is SupportedFormat.DOCX:
        gate.render_word_to_pdf(source, output, request.workspace_root)
    elif source_format is SupportedFormat.XLSX:
        gate.render_excel_to_pdf(source, output, request.workspace_root)
    elif source_format is SupportedFormat.PPTX:
        gate.render_powerpoint_to_pdf(source, output, request.workspace_root)
    else:
        raise NotImplementedError(spec.key.label)
    with pymupdf.open(output) as document:
        if len(document) < 1:
            raise ValueError("Office PDF conversion produced an empty document")
    return ConversionResult(
        output_path=output,
        source_hash=sha256_file(source),
        output_hash=sha256_file(output),
        fidelity=spec.fidelity,
        warnings=(),
        outputs=(output,),
    )


def pdf_to_text_markdown(
    request: ConversionRequest,
    *,
    spec: ConversionSpec,
) -> ConversionResult:
    source = request.source_path.resolve()
    output = request.output_path.resolve()
    target_format = request.resolved_target_format()
    snapshot = read_pdf_snapshot(source)
    page_text = _page_text(snapshot.blocks)
    sections: list[str] = []
    for page_number in range(1, _as_int(snapshot.metadata.get("total_pages")) + 1):
        text = page_text.get(page_number, "").strip()
        if not text:
            continue
        heading = (
            f"## Page {page_number}"
            if target_format is SupportedFormat.MD
            else f"Page {page_number}"
        )
        sections.append(f"{heading}\n{text}")
    with output.open("xb") as destination:
        destination.write(("\n\n".join(sections).rstrip() + "\n").encode("utf-8"))
    warnings = tuple(snapshot.warnings) + ("PDF_LAYOUT_NOT_PRESERVED",)
    return ConversionResult(
        output_path=output,
        source_hash=sha256_file(source),
        output_hash=sha256_file(output),
        fidelity=spec.fidelity,
        warnings=warnings,
        outputs=(output,),
    )


def pdf_to_csv(
    request: ConversionRequest,
    *,
    spec: ConversionSpec,
) -> ConversionResult:
    source = request.source_path.resolve()
    output = request.output_path.resolve()
    snapshot = read_pdf_snapshot(source)
    rows, warned = _pdf_rows(
        source,
        snapshot.metadata,
        _page_text(snapshot.blocks),
    )
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    for row in rows:
        writer.writerow([_formula_safe(value) for value in row])
    with output.open("xb") as destination:
        destination.write(stream.getvalue().encode("utf-8"))
    warnings = tuple(snapshot.warnings)
    if warned:
        warnings += ("PDF_TABLE_STRUCTURE_APPROXIMATED",)
    return ConversionResult(
        output_path=output,
        source_hash=sha256_file(source),
        output_hash=sha256_file(output),
        fidelity=spec.fidelity,
        warnings=tuple(dict.fromkeys(warnings)),
        outputs=(output,),
    )


def _page_text(blocks: list[DocumentBlock]) -> dict[int, str]:
    grouped: dict[int, list[str]] = {}
    for block in blocks:
        page_number = block.locator.get("page_number")
        if isinstance(page_number, int) and block.text.strip():
            grouped.setdefault(page_number, []).append(block.text.strip())
    return {page: "\n".join(parts) for page, parts in grouped.items()}


def _pdf_rows(
    source: Path,
    metadata: Mapping[str, object],
    page_text: dict[int, str],
) -> tuple[list[list[str]], bool]:
    rows: list[list[str]] = []
    with pymupdf.open(source) as document:
        for page_index in range(len(document)):
            page = document.load_page(page_index)
            finder = page.find_tables()
            if finder is None:
                continue
            for table in finder.tables:
                for table_row in table.extract():
                    rows.append([str(value) if value is not None else "" for value in table_row])
    if rows:
        return rows, False
    fallback = [["page", "text"]]
    for page_number in range(1, _as_int(metadata.get("total_pages")) + 1):
        fallback.append([str(page_number), page_text.get(page_number, "")])
    return fallback, True


def _as_int(value: object) -> int:
    return value if isinstance(value, int) else 0


def _formula_safe(value: str) -> str:
    return chr(39) + value if value.startswith(("=", "+", "-", "@")) else value
