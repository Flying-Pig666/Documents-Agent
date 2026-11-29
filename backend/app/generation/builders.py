from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, cast

from docx import Document
from openpyxl import Workbook
from openpyxl.drawing.image import Image as ExcelImage
from openpyxl.styles import Font
from pptx import Presentation
from pptx.util import Inches as PptxInches
from pptx.util import Pt as PptxPt

from app.documents.tables.csv_adapter import (
    CsvDialectInfo,
    CsvDocument,
    CsvRecord,
)
from app.documents.tables.csv_transform import serialize_csv_document
from app.documents.text.decoder import DecodedText
from app.generation.engine import BuiltContent
from app.scheduling.generation import GenerationSection, GenerationSpec, GenerationTable

_FORMULA_PREFIXES = ("=", "+", "-", "@")


def build_docx(
    spec: GenerationSpec,
    output: Path,
    images: Mapping[str, Path],
) -> BuiltContent:
    document = Document()
    normal = cast(Any, document.styles["Normal"])
    normal.font.name = "Arial"
    normal.font.size = 10.5
    document.core_properties.title = spec.title
    document.add_heading(spec.title, level=0)
    tables: list[GenerationTable] = []
    for section in spec.sections:
        document.add_heading(section.heading, level=max(2, min(section.level, 4)))
        for fact in section.required_facts:
            document.add_paragraph(fact)
        for paragraph in section.paragraphs:
            document.add_paragraph(paragraph)
        for bullet in section.bullets:
            document.add_paragraph(bullet, style="List Bullet")
        if section.table is not None:
            _add_docx_table(document, section.table)
            tables.append(section.table)
    for table in spec.structure.tables:
        _add_docx_table(document, table)
        tables.append(table)
    embedded = 0
    for item in spec.images:
        source_ref = _string_value(item.get("source_ref"))
        image = images.get(source_ref) if source_ref is not None else None
        if image is None:
            continue
        document.add_picture(str(image), width=cast(Any, 5.8 * 914400))
        embedded += 1
    document.save(str(output))
    return BuiltContent(
        table_count=len(tables),
        embedded_images=embedded,
    )


def _add_docx_table(document: Any, source: GenerationTable) -> None:
    table = document.add_table(rows=len(source.rows) + 1, cols=len(source.columns))
    table.style = "Table Grid"
    table.autofit = False
    for column, value in enumerate(source.columns):
        cell = table.cell(0, column)
        cell.text = value
        cell.width = cast(Any, int(6.5 / len(source.columns) * 914400))
    for row_index, row in enumerate(source.rows, start=1):
        for column, value in enumerate(row):
            cell = table.cell(row_index, column)
            cell.text = value
            cell.width = cast(Any, int(6.5 / len(source.columns) * 914400))


def build_xlsx(
    spec: GenerationSpec,
    output: Path,
    images: Mapping[str, Path],
) -> BuiltContent:
    workbook = Workbook()
    default_sheet = workbook.active
    if default_sheet is not None:
        workbook.remove(default_sheet)
    named_tables = _xlsx_tables(spec)
    if not named_tables:
        named_tables = [("Content", _content_table(spec))]
    warnings: list[str] = []
    worksheets: dict[str, Any] = {}
    for index, (proposed_name, source) in enumerate(named_tables, start=1):
        name = _unique_sheet_name(
            workbook.sheetnames,
            _safe_sheet_name(proposed_name or f"Table {index}"),
        )
        worksheet = workbook.create_sheet(name)
        worksheets[name] = worksheet
        for column, value in enumerate(source.columns, start=1):
            cell = worksheet.cell(row=1, column=column, value=value)
            cell.font = Font(bold=True)
        for row_index, row in enumerate(source.rows, start=2):
            for column, value in enumerate(row, start=1):
                safe_value = _safe_spreadsheet_value(value, warnings)
                worksheet.cell(row=row_index, column=column, value=safe_value)
        worksheet.freeze_panes = "A2"
    embedded = 0
    for item in spec.images:
        source_ref = _string_value(item.get("source_ref"))
        image_path = images.get(source_ref) if source_ref is not None else None
        if image_path is None:
            continue
        requested_sheet = _string_value(item.get("sheet"))
        worksheet = (
            worksheets.get(requested_sheet)
            if requested_sheet is not None
            else None
        )
        if worksheet is None:
            worksheet = next(iter(worksheets.values()))
        excel_image = ExcelImage(str(image_path))
        excel_image.width = min(int(excel_image.width or 80), 320)
        excel_image.height = min(int(excel_image.height or 50), 200)
        row = max(3, int(worksheet.max_row) + 2)
        worksheet.add_image(excel_image, f"A{row}")
        embedded += 1
    workbook.save(output)
    warning_codes = tuple(dict.fromkeys(warnings))
    return BuiltContent(
        warning_codes=warning_codes,
        table_count=len(named_tables),
        embedded_images=embedded,
    )


def _xlsx_tables(spec: GenerationSpec) -> list[tuple[str, GenerationTable]]:
    named: list[tuple[str, GenerationTable]] = []
    for index, table in enumerate(spec.structure.tables, start=1):
        named.append((f"Table {index}", table))
    for section in spec.sections:
        if section.table is not None:
            named.append((section.heading, section.table))
    return named


def _content_table(spec: GenerationSpec) -> GenerationTable:
    rows: list[list[str]] = []
    for section in spec.sections:
        rows.append([section.heading, " ".join((*section.required_facts, *section.paragraphs))])
        rows.extend([["", bullet] for bullet in section.bullets])
    if not rows:
        rows = [["Document", spec.title]]
    return GenerationTable(columns=["Section", "Content"], rows=rows)


def _safe_spreadsheet_value(value: str, warnings: list[str]) -> str:
    if value.startswith(_FORMULA_PREFIXES):
        warnings.append("XLSX_FORMULA_INJECTION_ESCAPED")
        return "'" + value
    return value


def _safe_sheet_name(value: str) -> str:
    cleaned = "".join(
        "_" if character in "[]:*?/\\" else character
        for character in value.strip()
    )
    return (cleaned or "Sheet")[:31]


def _unique_sheet_name(existing: Sequence[str], proposed: str) -> str:
    if proposed not in existing:
        return proposed
    for index in range(2, 1000):
        suffix = f" ({index})"
        candidate = proposed[: 31 - len(suffix)] + suffix
        if candidate not in existing:
            return candidate
    raise ValueError("could not create a unique worksheet name")


def build_pptx(
    spec: GenerationSpec,
    output: Path,
    images: Mapping[str, Path],
) -> BuiltContent:
    presentation = Presentation()
    presentation.slide_width = PptxInches(13.333)
    presentation.slide_height = PptxInches(7.5)
    embedded_refs: set[str] = set()
    if spec.structure.slides is not None:
        for index, item in enumerate(spec.structure.slides, start=1):
            slide = presentation.slides.add_slide(presentation.slide_layouts[6])
            title = _string_value(item.get("title")) or (
                _string_value(item.get("heading")) or f"Slide {index}"
            )
            _add_pptx_title(slide, title)
            _add_pptx_body(slide, item)
            image_ref = _string_value(item.get("image"))
            if image_ref is not None and image_ref in images:
                _add_pptx_image(slide, images[image_ref])
                embedded_refs.add(image_ref)
    elif spec.sections:
        for section in spec.sections:
            slide = presentation.slides.add_slide(presentation.slide_layouts[6])
            _add_pptx_title(slide, section.heading)
            _add_section_to_pptx(slide, section)
    else:
        slide = presentation.slides.add_slide(presentation.slide_layouts[6])
        _add_pptx_title(slide, spec.title)
        _add_textbox(slide, spec.title, 1.5, 14)

    embedded = len(embedded_refs)
    for item in spec.images:
        source_ref = _string_value(item.get("source_ref"))
        image = images.get(source_ref) if source_ref is not None else None
        if source_ref is None or image is None or source_ref in embedded_refs:
            continue
        slide = presentation.slides[_pptx_slide_index(item, len(presentation.slides))]
        _add_pptx_image(slide, image)
        embedded_refs.add(source_ref)
        embedded += 1
    presentation.core_properties.title = spec.title
    presentation.save(str(output))
    return BuiltContent(
        table_count=sum(
            1
            for item in spec.structure.slides or []
            if isinstance(item.get("table"), dict)
        )
        + sum(1 for section in spec.sections if section.table is not None),
        slide_count=len(presentation.slides),
        embedded_images=embedded,
    )


def _add_pptx_title(slide: Any, title: str) -> None:
    shape = slide.shapes.add_textbox(
        PptxInches(0.65),
        PptxInches(0.4),
        PptxInches(12.0),
        PptxInches(0.75),
    )
    frame = shape.text_frame
    frame.text = title
    run = frame.paragraphs[0].runs[0]
    run.font.size = PptxPt(28)
    run.font.bold = True


def _add_pptx_body(slide: Any, item: Mapping[str, Any]) -> None:
    paragraphs = _string_list(item.get("paragraphs"))
    bullets = _string_list(item.get("bullets"))
    content = _string_list(item.get("content"))
    lines = [*paragraphs, *content, *(f"- {bullet}" for bullet in bullets)]
    if lines:
        _add_textbox(slide, "\n".join(lines), 1.35, 14)
    table_value = item.get("table")
    if isinstance(table_value, dict):
        _add_pptx_table(slide, GenerationTable.model_validate(table_value), 4.1)


def _add_section_to_pptx(slide: Any, section: GenerationSection) -> None:
    lines = [
        *section.required_facts,
        *section.paragraphs,
        *(f"- {bullet}" for bullet in section.bullets),
    ]
    if lines:
        _add_textbox(slide, "\n".join(lines), 1.35, 14)
    if section.table is not None:
        _add_pptx_table(slide, section.table, 4.1)


def _add_textbox(slide: Any, text: str, top: float, font_size: int) -> None:
    shape = slide.shapes.add_textbox(
        PptxInches(0.8),
        PptxInches(top),
        PptxInches(11.7),
        PptxInches(2.4),
    )
    frame = shape.text_frame
    frame.word_wrap = True
    frame.text = text
    for paragraph in frame.paragraphs:
        for run in paragraph.runs:
            run.font.size = PptxPt(font_size)


def _add_pptx_table(slide: Any, source: GenerationTable, top: float) -> None:
    row_count = len(source.rows) + 1
    shape = slide.shapes.add_table(
        row_count,
        len(source.columns),
        PptxInches(0.8),
        PptxInches(top),
        PptxInches(11.7),
        PptxInches(min(2.6, 0.35 * row_count)),
    )
    table = shape.table
    for column, value in enumerate(source.columns):
        table.cell(0, column).text = value
    for row_index, row in enumerate(source.rows, start=1):
        for column, value in enumerate(row):
            table.cell(row_index, column).text = value


def _pptx_slide_index(item: Mapping[str, Any], slide_count: int) -> int:
    placement = _string_value(item.get("placement"))
    if placement is not None and placement.startswith("slide:"):
        try:
            requested = int(placement.split(":", 1)[1])
        except ValueError:
            requested = 1
        return max(0, min(slide_count - 1, requested - 1))
    return 0


def _add_pptx_image(slide: Any, path: Path) -> None:
    from PIL import Image

    with Image.open(path) as image:
        ratio = image.height / image.width if image.width else 0.625
    width = 3.8
    height = max(0.8, min(4.2, width * ratio))
    slide.shapes.add_picture(
        str(path),
        PptxInches(8.65),
        PptxInches(1.35),
        width=PptxInches(width),
        height=PptxInches(height),
    )


def build_markdown(
    spec: GenerationSpec,
    output: Path,
    images: Mapping[str, Path],
) -> BuiltContent:
    parts = [f"# {spec.title}"]
    for section in spec.sections:
        heading = "#" * max(2, min(section.level, 6))
        parts.append(f"{heading} {section.heading}")
        facts = [*section.required_facts, *section.paragraphs]
        if facts:
            parts.append("\n".join(facts))
        if section.bullets:
            parts.append("\n".join(f"- {bullet}" for bullet in section.bullets))
        if section.table is not None:
            parts.append(_markdown_table(section.table))
    for table in spec.structure.tables:
        parts.append(_markdown_table(table))
    for item in spec.images:
        source_ref = _string_value(item.get("source_ref"))
        if source_ref is not None:
            parts.append(f"![{source_ref}]({source_ref})")
    _write_utf8_lf(output, "\n\n".join(parts) + "\n")
    return BuiltContent(table_count=len(_all_tables(spec)), embedded_images=len(images))


def _markdown_table(source: GenerationTable) -> str:
    lines = [
        "| " + " | ".join(source.columns) + " |",
        "| " + " | ".join("---" for _ in source.columns) + " |",
    ]
    lines.extend("| " + " | ".join(row) + " |" for row in source.rows)
    return "\n".join(lines)


def build_text(
    spec: GenerationSpec,
    output: Path,
    images: Mapping[str, Path],
) -> BuiltContent:
    parts = [spec.title]
    for section in spec.sections:
        section_lines = [section.heading]
        section_lines.extend(section.required_facts)
        section_lines.extend(section.paragraphs)
        section_lines.extend(f"- {bullet}" for bullet in section.bullets)
        if section.table is not None:
            section_lines.append(_plain_table(section.table))
        parts.append("\n".join(section_lines))
    for table in spec.structure.tables:
        parts.append(_plain_table(table))
    for item in spec.images:
        source_ref = _string_value(item.get("source_ref"))
        if source_ref is not None:
            parts.append(f"[Image: {source_ref}]")
    _write_utf8_lf(output, "\n\n".join(parts) + "\n")
    return BuiltContent(table_count=len(_all_tables(spec)), embedded_images=len(images))


def _plain_table(source: GenerationTable) -> str:
    return "\n".join(
        ["\t".join(source.columns), *("\t".join(row) for row in source.rows)],
    )


def build_csv(
    spec: GenerationSpec,
    output: Path,
    images: Mapping[str, Path],
) -> BuiltContent:
    del images
    table = _first_table(spec)
    if table is None:
        raise ValueError("CSV generation requires a table definition")
    decoded = DecodedText(
        text="",
        encoding="utf-8",
        confidence=1.0,
        has_bom=False,
        requires_confirmation=False,
    )
    document = CsvDocument(
        decoded=decoded,
        dialect=CsvDialectInfo(delimiter=",", quotechar='"', has_header=True),
        column_names=tuple(table.columns),
        records=tuple(
            CsvRecord(
                values=tuple(row),
                line_start=index + 2,
                line_end=index + 2,
            )
            for index, row in enumerate(table.rows)
        ),
    )
    serialized = serialize_csv_document(document, escape_formulas=True)
    with output.open("xb") as destination:
        destination.write(serialized.text.encode("utf-8"))
    return BuiltContent(warning_codes=serialized.warnings, table_count=1)


def _first_table(spec: GenerationSpec) -> GenerationTable | None:
    for section in spec.sections:
        if section.table is not None:
            return section.table
    return spec.structure.tables[0] if spec.structure.tables else None


def _all_tables(spec: GenerationSpec) -> list[GenerationTable]:
    tables = [section.table for section in spec.sections if section.table is not None]
    tables.extend(spec.structure.tables)
    return tables


def _write_utf8_lf(path: Path, text: str) -> None:
    with path.open("xb") as destination:
        destination.write(text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8"))


def _string_value(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    items = cast("list[object]", value)
    return [item for item in items if isinstance(item, str) and item]
