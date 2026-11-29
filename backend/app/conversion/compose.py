# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any, Literal, cast

import pymupdf
from docx import Document
from docx.enum.text import WD_BREAK
from docx.shared import Inches, Pt
from markdown_it import MarkdownIt
from PIL import Image, ImageOps
from pptx import Presentation
from pptx.slide import Slide
from pptx.util import Inches as PptxInches
from pptx.util import Pt as PptxPt

from app.api.schemas.uploads import SupportedFormat
from app.conversion.engine import ConversionRequest, ConversionResult, sha256_file
from app.conversion.registry import ConversionSpec
from app.documents.images.probe import decode_image
from app.documents.tables.csv_adapter import parse_csv_document
from app.documents.text.decoder import decode_text

_IMAGE_FORMATS = {SupportedFormat.PNG, SupportedFormat.JPEG, SupportedFormat.WEBP}
_PIL_FORMATS = {
    SupportedFormat.PNG: 'PNG',
    SupportedFormat.JPEG: 'JPEG',
    SupportedFormat.WEBP: 'WEBP',
}
_NATURAL_PART = re.compile(r'(\d+)')
_WIDE_TABLE_COLUMNS = 8


@dataclass(frozen=True, slots=True)
class _ContentBlock:
    kind: Literal['heading', 'paragraph', 'bullet', 'table']
    text: str = ''
    level: int = 1
    rows: tuple[tuple[str, ...], ...] = ()


def compose_text_or_table(
    request: ConversionRequest,
    *,
    spec: ConversionSpec,
) -> ConversionResult:
    source = request.source_path.resolve()
    output = request.output_path.resolve()
    source_format = request.resolved_source_format()
    target_format = request.resolved_target_format()
    blocks = _read_content_blocks(source, source_format)
    title = _title_for(source, blocks)
    wide_table = any(len(block.rows[0]) > _WIDE_TABLE_COLUMNS for block in blocks if block.rows)

    if target_format is SupportedFormat.DOCX:
        _write_docx(output, title, blocks)
    elif target_format is SupportedFormat.PPTX:
        _write_pptx(output, title, blocks)
    elif target_format is SupportedFormat.PDF:
        _write_content_pdf(output, title, blocks)
    else:
        raise NotImplementedError(spec.key.label)

    warnings = ('WIDE_TABLE_SCALED',) if wide_table else ()
    return ConversionResult(
        output_path=output,
        source_hash=sha256_file(source),
        output_hash=sha256_file(output),
        fidelity=spec.fidelity,
        warnings=warnings,
        outputs=(output,),
    )


def compose_images(
    request: ConversionRequest,
    *,
    spec: ConversionSpec,
) -> ConversionResult:
    source = request.source_path.resolve()
    output = request.output_path.resolve()
    source_format = request.resolved_source_format()
    target_format = request.resolved_target_format()

    if source_format not in _IMAGE_FORMATS:
        raise ValueError(f'unsupported image source format: {source_format.value}')
    if target_format in _IMAGE_FORMATS and not request.source_paths:
        warnings, manifest, _transparent = _convert_single_image(request, source, output)
        return ConversionResult(
            output_path=output,
            source_hash=sha256_file(source),
            output_hash=sha256_file(output),
            fidelity=spec.fidelity,
            warnings=warnings,
            manifest=manifest,
            outputs=(output,),
        )
    if target_format not in {SupportedFormat.DOCX, SupportedFormat.PPTX, SupportedFormat.PDF}:
        raise NotImplementedError(spec.key.label)

    sources, order_warnings = _ordered_image_sources(request)
    for path in sources:
        if path.suffix.lower().lstrip('.') not in {'png', 'jpg', 'jpeg', 'webp'}:
            raise ValueError(f'all image inputs must be images: {path.name}')
        decode_image(path)

    manifest_items, transparent = _compose_image_target(output, target_format, sources)
    warnings = list(order_warnings)
    if transparent and target_format is not SupportedFormat.PDF:
        warnings.append('TRANSPARENT_BACKGROUND_FLATTENED')
    return ConversionResult(
        output_path=output,
        source_hash=_combined_source_hash(sources),
        output_hash=sha256_file(output),
        fidelity=spec.fidelity,
        warnings=tuple(dict.fromkeys(warnings)),
        manifest={'items': manifest_items},
        outputs=(output,),
    )


def _read_content_blocks(source: Path, source_format: SupportedFormat) -> list[_ContentBlock]:
    if source_format is SupportedFormat.CSV:
        document = parse_csv_document(source.read_bytes())
        rows = [document.column_names]
        rows.extend(record.values for record in document.records)
        return [_ContentBlock(kind='table', rows=tuple(tuple(row) for row in rows))]
    decoded = decode_text(source.read_bytes())
    if source_format is SupportedFormat.MD:
        return _parse_markdown(decoded.text)
    return _parse_plain_text(decoded.text)


def _parse_plain_text(text: str) -> list[_ContentBlock]:
    blocks: list[_ContentBlock] = []
    for part in re.split(r'\n\s*\n', text.strip()):
        normalized = ' '.join(line.strip() for line in part.splitlines() if line.strip())
        if normalized:
            blocks.append(_ContentBlock(kind='paragraph', text=normalized))
    if not blocks:
        raise ValueError('text source has no content')
    return blocks


def _parse_markdown(text: str) -> list[_ContentBlock]:
    parser = MarkdownIt('commonmark').enable('table')
    tokens = parser.parse(text)
    blocks: list[_ContentBlock] = []
    list_depth = 0
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token.type == 'bullet_list_open':
            list_depth += 1
        elif token.type == 'bullet_list_close':
            list_depth = max(0, list_depth - 1)
        elif token.type == 'heading_open' and index + 1 < len(tokens):
            level = int(token.tag[1:]) if token.tag.startswith('h') else 1
            blocks.append(
                _ContentBlock(
                    kind='heading',
                    text=_inline_text(tokens[index + 1]),
                    level=max(1, min(level, 3)),
                )
            )
            index += 2
        elif token.type == 'paragraph_open' and index + 1 < len(tokens):
            value = _inline_text(tokens[index + 1])
            if value:
                blocks.append(
                    _ContentBlock(kind='bullet' if list_depth else 'paragraph', text=value)
                )
            index += 2
        elif token.type == 'fence' and token.content.strip():
            blocks.append(_ContentBlock(kind='paragraph', text=token.content.rstrip()))
        elif token.type == 'table_open':
            table_rows: list[tuple[str, ...]] = []
            index += 1
            while index < len(tokens) and tokens[index].type != 'table_close':
                if tokens[index].type == 'tr_open':
                    row: list[str] = []
                    index += 1
                    while index < len(tokens) and tokens[index].type != 'tr_close':
                        if tokens[index].type == 'inline':
                            row.append(_inline_text(tokens[index]))
                        index += 1
                    if row:
                        table_rows.append(tuple(row))
                index += 1
            if table_rows:
                width = max(len(row) for row in table_rows)
                blocks.append(
                    _ContentBlock(
                        kind='table',
                        rows=tuple(row + ('',) * (width - len(row)) for row in table_rows),
                    )
                )
        index += 1
    if not blocks:
        raise ValueError('Markdown source has no content')
    return blocks


def _inline_text(token: object) -> str:
    children = getattr(token, 'children', None)
    if not children:
        return str(getattr(token, 'content', '')).strip()
    pieces: list[str] = []
    for child in children:
        child_type = getattr(child, 'type', '')
        if child_type in {'text', 'code_inline'}:
            pieces.append(str(getattr(child, 'content', '')))
        elif child_type in {'softbreak', 'hardbreak'}:
            pieces.append(' ')
        elif child_type == 'image':
            pieces.append(str(getattr(child, 'content', '')))
    return ' '.join(''.join(pieces).split())


def _title_for(source: Path, blocks: list[_ContentBlock]) -> str:
    for block in blocks:
        if block.kind == 'heading' and block.text:
            return block.text
        if block.kind == 'paragraph' and block.text:
            return block.text[:120]
        if block.kind == 'table' and block.rows and block.rows[0]:
            return ', '.join(block.rows[0][:3])
    return source.stem.replace('_', ' ').replace('-', ' ')


def _write_docx(path: Path, title: str, blocks: list[_ContentBlock]) -> None:
    document = Document()
    normal = cast(Any, document.styles['Normal'])
    normal.font.name = 'Arial'
    normal.font.size = Pt(10.5)
    document.add_heading(title, level=1)
    for block in blocks:
        if block.kind == 'heading':
            if block.text != title:
                document.add_heading(block.text, level=min(block.level + 1, 4))
        elif block.kind == 'bullet':
            document.add_paragraph(block.text, style='List Bullet')
        elif block.kind == 'table' and block.rows:
            table = document.add_table(rows=len(block.rows), cols=len(block.rows[0]))
            table.style = 'Table Grid'
            for row_index, values in enumerate(block.rows):
                for column_index, value in enumerate(values):
                    table.cell(row_index, column_index).text = value
        elif block.text:
            document.add_paragraph(block.text)
    document.save(str(path))


def _write_pptx(path: Path, title: str, blocks: list[_ContentBlock]) -> None:
    presentation = Presentation()
    presentation.slide_width = PptxInches(13.333)
    presentation.slide_height = PptxInches(7.5)
    title_slide = presentation.slides.add_slide(presentation.slide_layouts[0])
    title_shape = title_slide.shapes.title
    if title_shape is None:
        raise RuntimeError('title slide is missing its title placeholder')
    title_shape.text = title
    cast(Any, title_slide.placeholders[1]).text = 'Converted document'

    content_slide = _new_content_slide(presentation, title)
    top = 1.45
    for block in blocks:
        if block.kind == 'heading' and block.text != title:
            content_slide = _new_content_slide(presentation, block.text)
            top = 1.45
            continue
        if block.kind == 'table' and block.rows:
            row_count = len(block.rows)
            column_count = len(block.rows[0])
            height = min(4.8, max(0.5, row_count * 0.36))
            shape = content_slide.shapes.add_table(
                row_count,
                column_count,
                PptxInches(0.7),
                PptxInches(top),
                PptxInches(11.9),
                PptxInches(height),
            )
            table = shape.table
            for row_index, values in enumerate(block.rows):
                for column_index, value in enumerate(values):
                    cell = table.cell(row_index, column_index)
                    cell.text = value
                    for paragraph in cell.text_frame.paragraphs:
                        for run in paragraph.runs:
                            run.font.size = PptxPt(10)
            top += height + 0.25
            continue
        if block.text and top < 6.8:
            shape = content_slide.shapes.add_textbox(
                PptxInches(0.8),
                PptxInches(top),
                PptxInches(11.7),
                PptxInches(0.55),
            )
            frame = shape.text_frame
            frame.word_wrap = True
            paragraph = frame.paragraphs[0]
            paragraph.text = f'- {block.text}' if block.kind == 'bullet' else block.text
            paragraph.font.size = PptxPt(16)
            top += 0.65
    presentation.save(str(path))


def _new_content_slide(presentation: Any, heading: str) -> Slide:
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    title_box = slide.shapes.add_textbox(
        PptxInches(0.65),
        PptxInches(0.45),
        PptxInches(12.0),
        PptxInches(0.7),
    )
    title_box.text_frame.text = heading
    run = title_box.text_frame.paragraphs[0].runs[0]
    run.font.size = PptxPt(28)
    run.font.bold = True
    return slide


def _write_content_pdf(path: Path, title: str, blocks: list[_ContentBlock]) -> None:
    document = pymupdf.open()
    page = document.new_page(width=595, height=842)
    page.insert_textbox(
        pymupdf.Rect(50, 45, 545, 105),
        title,
        fontsize=20,
        fontname='helv',
        align=pymupdf.TEXT_ALIGN_LEFT,
    )
    y = 120.0
    for block in blocks:
        if block.kind == 'table' and block.rows:
            y = _draw_pdf_table(document, document[-1], block.rows, y)
            continue
        if y > 760:
            document.new_page(width=595, height=842)
            y = 50
        page = document[-1]
        font_size = 15 if block.kind == 'heading' else 10.5
        text = f'- {block.text}' if block.kind == 'bullet' else block.text
        remaining = page.insert_textbox(
            pymupdf.Rect(50, y, 545, min(y + 160, 810)),
            text,
            fontsize=font_size,
            fontname='helv',
            lineheight=1.25,
        )
        if remaining < 0:
            page = document.new_page(width=595, height=842)
            page.insert_textbox(
                pymupdf.Rect(50, 50, 545, 800),
                text,
                fontsize=font_size,
                fontname='helv',
            )
            y = 170
        else:
            y += max(34, 120 - remaining + 14)
    document.save(str(path))
    document.close()


def _draw_pdf_table(
    document: pymupdf.Document,
    page: pymupdf.Page,
    rows: tuple[tuple[str, ...], ...],
    y: float,
) -> float:
    column_count = len(rows[0])
    font_size = max(5.0, min(9.0, 440 / max(column_count * 5, 1)))
    row_height = 22.0
    cell_width = 495 / column_count
    for row in rows:
        if y + row_height > 815:
            page = document.new_page(width=595, height=842)
            y = 45
        for column_index, value in enumerate(row):
            rect = pymupdf.Rect(
                50 + column_index * cell_width,
                y,
                50 + (column_index + 1) * cell_width,
                y + row_height,
            )
            page.draw_rect(rect, color=(0.55, 0.55, 0.55), width=0.5)
            page.insert_textbox(
                pymupdf.Rect(rect.x0 + 2, rect.y0 + 3, rect.x1 - 2, rect.y1 - 2),
                value,
                fontsize=font_size,
                fontname='helv',
            )
        y += row_height
    return y + 14


def _ordered_image_sources(request: ConversionRequest) -> tuple[list[Path], tuple[str, ...]]:
    sources = _unique_paths((request.source_path, *request.source_paths))
    ordinals = request.arguments.get('image_ordinals')
    if _is_integer_sequence(ordinals, len(sources)):
        indexed = list(zip(cast(Sequence[int], ordinals), sources, strict=True))
        indexed.sort(key=lambda item: (item[0], str(item[1]).casefold()))
        return [path for _ordinal, path in indexed], ()
    ordered = sorted(sources, key=lambda path: _natural_key(path.name))
    warnings = ('IMAGE_ORDER_NATURAL_SORT',) if len(ordered) > 1 else ()
    return ordered, warnings


def _is_integer_sequence(value: object, expected_length: int) -> bool:
    return (
        isinstance(value, Sequence)
        and not isinstance(value, (str, bytes, bytearray))
        and len(value) == expected_length
        and all(isinstance(item, int) and not isinstance(item, bool) for item in value)
    )


def _unique_paths(paths: tuple[Path, ...]) -> list[Path]:
    result: list[Path] = []
    seen: set[Path] = set()
    for path in paths:
        resolved = path.resolve()
        if resolved not in seen:
            seen.add(resolved)
            result.append(resolved)
    return result


def _natural_key(value: str) -> tuple[object, ...]:
    return tuple(
        int(part) if part.isdigit() else part.casefold()
        for part in _NATURAL_PART.split(value)
    )


def _compose_image_target(
    output: Path,
    target_format: SupportedFormat,
    sources: list[Path],
) -> tuple[list[dict[str, object]], bool]:
    if target_format is SupportedFormat.PDF:
        return _compose_images_to_pdf(output, sources)
    if target_format is SupportedFormat.DOCX:
        return _compose_images_to_docx(output, sources)
    if target_format is SupportedFormat.PPTX:
        return _compose_images_to_pptx(output, sources)
    raise NotImplementedError(target_format.value)


def _image_manifest_item(
    source: Path,
    ordinal: int,
    format_value: str,
    mime_type: str,
) -> dict[str, object]:
    digest = sha256_file(source)
    return {
        'ordinal': ordinal,
        'page_number': ordinal,
        'display_name': source.name,
        'format': format_value,
        'mime_type': mime_type,
        'sha256': digest,
        'source_hash': digest,
    }


def _combined_source_hash(sources: list[Path]) -> str:
    digest = hashlib.sha256()
    for source in sources:
        digest.update(bytes.fromhex(sha256_file(source)))
    return digest.hexdigest()


def _compose_images_to_pdf(
    output: Path,
    sources: list[Path],
) -> tuple[list[dict[str, object]], bool]:
    rendered: list[Image.Image] = []
    items: list[dict[str, object]] = []
    any_transparency = False
    try:
        for ordinal, source in enumerate(sources, start=1):
            image, transparent = _flatten_image(source, (255, 255, 255))
            rendered.append(image)
            any_transparency = any_transparency or transparent
            items.append(_image_manifest_item(source, ordinal, 'pdf', 'application/pdf'))
        first, *remaining = rendered
        first.save(
            str(output),
            format='PDF',
            save_all=True,
            append_images=remaining,
            resolution=144,
        )
    finally:
        for image in rendered:
            image.close()
    return items, any_transparency


def _compose_images_to_docx(
    output: Path,
    sources: list[Path],
) -> tuple[list[dict[str, object]], bool]:
    document = Document()
    section = document.sections[0]
    section.left_margin = Inches(0.7)
    section.right_margin = Inches(0.7)
    items: list[dict[str, object]] = []
    any_transparency = False
    for ordinal, source in enumerate(sources, start=1):
        image, transparent = _normalized_image(source)
        any_transparency = any_transparency or transparent
        with BytesIO() as stream:
            image.save(stream, format='PNG')
            stream.seek(0)
            document.add_picture(stream, width=Inches(6.9))
        image.close()
        if ordinal < len(sources):
            document.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        items.append(_image_manifest_item(source, ordinal, 'png', 'image/png'))
    document.save(str(output))
    return items, any_transparency


def _compose_images_to_pptx(
    output: Path,
    sources: list[Path],
) -> tuple[list[dict[str, object]], bool]:
    presentation = Presentation()
    presentation.slide_width = PptxInches(13.333)
    presentation.slide_height = PptxInches(7.5)
    items: list[dict[str, object]] = []
    any_transparency = False
    for ordinal, source in enumerate(sources, start=1):
        image, transparent = _normalized_image(source)
        any_transparency = any_transparency or transparent
        slide = presentation.slides.add_slide(presentation.slide_layouts[6])
        with BytesIO() as stream:
            image.save(stream, format='PNG')
            stream.seek(0)
            width, height = image.size
            scale = min(11.9 / width, 6.7 / height)
            picture_width = width * scale
            picture_height = height * scale
            left = (13.333 - picture_width) / 2
            top = (7.5 - picture_height) / 2
            slide.shapes.add_picture(
                stream,
                PptxInches(left),
                PptxInches(top),
                width=PptxInches(picture_width),
                height=PptxInches(picture_height),
            )
        image.close()
        items.append(_image_manifest_item(source, ordinal, 'png', 'image/png'))
    presentation.save(str(output))
    return items, any_transparency


def _convert_single_image(
    request: ConversionRequest,
    source: Path,
    output: Path,
) -> tuple[tuple[str, ...], dict[str, object], bool]:
    target_format = request.resolved_target_format()
    decode_image(source)
    warnings: list[str] = []
    background: str | None = None
    if target_format is SupportedFormat.JPEG:
        background_value = request.arguments.get('jpeg_background', '#ffffff')
        rgb = _parse_hex_color(background_value)
        background = '#{:02x}{:02x}{:02x}'.format(*rgb)
        image, transparent = _flatten_image(source, rgb)
        if transparent:
            warnings.append('TRANSPARENT_BACKGROUND_FLATTENED')
        try:
            image.save(str(output), format='JPEG', quality=92, optimize=True)
        finally:
            image.close()
    else:
        image, transparent = _normalized_image(source)
        try:
            image.save(
                str(output),
                format=_PIL_FORMATS[target_format],
                quality=92,
                method=6,
            )
        finally:
            image.close()
    manifest: dict[str, object] = {
        'source_format': request.resolved_source_format().value,
        'target_format': target_format.value,
        'has_alpha': transparent and target_format is not SupportedFormat.JPEG,
    }
    if background is not None:
        manifest['background_color'] = background
    return tuple(warnings), manifest, transparent


def _normalized_image(source: Path) -> tuple[Image.Image, bool]:
    with Image.open(source) as loaded:
        image = ImageOps.exif_transpose(loaded)
        image.load()
        transparent = _has_transparency(image)
        return image.copy(), transparent


def _flatten_image(source: Path, background: tuple[int, int, int]) -> tuple[Image.Image, bool]:
    image, transparent = _normalized_image(source)
    if not transparent:
        converted = image.convert('RGB')
        image.close()
        return converted, False
    rgba = image.convert('RGBA')
    image.close()
    canvas = Image.new('RGBA', rgba.size, (*background, 255))
    canvas.alpha_composite(rgba)
    rgba.close()
    converted = canvas.convert('RGB')
    canvas.close()
    return converted, True


def _has_transparency(image: Image.Image) -> bool:
    if image.mode in {'RGBA', 'LA'} or 'transparency' in image.info:
        rgba = image.convert('RGBA')
        alpha = rgba.getchannel('A')
        try:
            minimum = alpha.getextrema()[0]
            return isinstance(minimum, int) and minimum < 255
        finally:
            alpha.close()
            rgba.close()
    return False


def _parse_hex_color(value: object) -> tuple[int, int, int]:
    if not isinstance(value, str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', value):
        raise ValueError('jpeg_background must be a #RRGGBB color')
    return int(value[1:3], 16), int(value[3:5], 16), int(value[5:7], 16)
