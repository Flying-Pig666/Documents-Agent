# pyright: basic

from pathlib import Path
from typing import cast

import pymupdf
import pytest
from app.api.schemas.uploads import SupportedFormat as F
from app.conversion.engine import ConversionRequest, ConversionResult, convert_document
from docx import Document
from PIL import Image
from pptx import Presentation


def _convert(source: Path, target: Path, root: Path) -> ConversionResult:
    return convert_document(
        ConversionRequest(
            source_path=source,
            output_path=target,
            workspace_root=root,
        )
    )


def _manifest_items(result: ConversionResult) -> list[dict[str, object]]:
    raw = result.manifest.get('items')
    assert isinstance(raw, list)
    return [cast(dict[str, object], item) for item in raw if isinstance(item, dict)]


def test_markdown_composes_into_structured_docx_and_pptx(tmp_path: Path) -> None:
    source = tmp_path / 'outline.md'
    source.write_text(
        '# Summary\nIntro paragraph\n- First point\n- Second point\n\n'
        '| City | Amount |\n| --- | --- |\n| East | 10 |\n',
        encoding='utf-8',
    )
    docx_path = tmp_path / 'outline.docx'
    pptx_path = tmp_path / 'outline.pptx'

    _convert(source, docx_path, tmp_path)
    _convert(source, pptx_path, tmp_path)

    document = Document(str(docx_path))
    text = '\n'.join(paragraph.text for paragraph in document.paragraphs)
    assert 'Summary' in text
    assert 'First point' in text
    assert len(document.tables) == 1
    presentation = Presentation(str(pptx_path))
    assert len(presentation.slides) >= 2


def test_wide_csv_to_pdf_warns_and_reopens(tmp_path: Path) -> None:
    source = tmp_path / 'wide.csv'
    columns = ','.join(f'c{index}' for index in range(12))
    values = ','.join(str(index) for index in range(12))
    source.write_text(f'{columns}\n{values}\n', encoding='utf-8')
    target = tmp_path / 'wide.pdf'

    result = _convert(source, target, tmp_path)

    assert 'WIDE_TABLE_SCALED' in result.warnings
    with pymupdf.open(target) as document:
        assert len(document) >= 1


def test_multiple_images_compose_in_natural_order(tmp_path: Path) -> None:
    first = tmp_path / '01-blue.png'
    second = tmp_path / '02-red.png'
    Image.new('RGB', (120, 80), 'blue').save(first)
    Image.new('RGB', (120, 80), 'red').save(second)
    target = tmp_path / 'images.pdf'

    result = convert_document(
        ConversionRequest(
            source_path=second,
            source_paths=(first,),
            output_path=target,
            workspace_root=tmp_path,
            target_format=F.PDF,
        )
    )

    with pymupdf.open(target) as document:
        assert len(document) == 2
    items = _manifest_items(result)
    assert [item['display_name'] for item in items] == ['01-blue.png', '02-red.png']
    assert 'IMAGE_ORDER_NATURAL_SORT' in result.warnings


def test_transparent_png_to_jpeg_flattens_on_white(tmp_path: Path) -> None:
    source = tmp_path / 'transparent.png'
    image = Image.new('RGBA', (20, 20), (255, 0, 0, 0))
    image.putpixel((10, 10), (0, 255, 0, 255))
    image.save(source)
    target = tmp_path / 'transparent.jpg'

    result = convert_document(
        ConversionRequest(source_path=source, output_path=target, workspace_root=tmp_path)
    )

    with Image.open(target) as rendered:
        pixel = cast(tuple[int, int, int], rendered.convert('RGB').getpixel((0, 0)))
    assert all(channel > 240 for channel in pixel)
    assert 'TRANSPARENT_BACKGROUND_FLATTENED' in result.warnings


@pytest.mark.parametrize(
    ('suffix', 'content', 'target'),
    [
        ('.txt', 'Plain title\nA paragraph with content.\n', F.DOCX),
        ('.txt', 'Plain title\nA paragraph with content.\n', F.PPTX),
        ('.txt', 'Plain title\nA paragraph with content.\n', F.PDF),
        ('.md', '# Markdown title\nA paragraph with content.\n', F.DOCX),
        ('.md', '# Markdown title\nA paragraph with content.\n', F.PPTX),
        ('.md', '# Markdown title\nA paragraph with content.\n', F.PDF),
        ('.csv', 'City,Amount\nEast,10\nWest,20\n', F.DOCX),
        ('.csv', 'City,Amount\nEast,10\nWest,20\n', F.PPTX),
        ('.csv', 'City,Amount\nEast,10\nWest,20\n', F.PDF),
    ],
)
def test_text_and_table_sources_compose_to_office_and_pdf(
    tmp_path: Path,
    suffix: str,
    content: str,
    target: F,
) -> None:
    source = tmp_path / f'source{suffix}'
    source.write_text(content, encoding='utf-8')
    output = tmp_path / f'result.{target.value}'

    result = convert_document(
        ConversionRequest(
            source_path=source,
            output_path=output,
            workspace_root=tmp_path,
            target_format=target,
        )
    )

    assert output.is_file()
    assert result.output_hash
    if target is F.DOCX:
        assert Document(str(output)).paragraphs
    elif target is F.PPTX:
        assert len(Presentation(str(output)).slides) >= 1
    else:
        with pymupdf.open(output) as document:
            assert len(document) >= 1


@pytest.mark.parametrize('target', [F.DOCX, F.PPTX])
def test_multiple_images_compose_into_office_documents(
    tmp_path: Path,
    target: F,
) -> None:
    first = tmp_path / '01-blue.png'
    second = tmp_path / '02-red.png'
    Image.new('RGB', (80, 50), 'blue').save(first)
    Image.new('RGB', (80, 50), 'red').save(second)
    output = tmp_path / f'images.{target.value}'

    result = convert_document(
        ConversionRequest(
            source_path=second,
            source_paths=(first,),
            output_path=output,
            workspace_root=tmp_path,
            target_format=target,
        )
    )

    items = _manifest_items(result)
    assert [item['display_name'] for item in items] == ['01-blue.png', '02-red.png']
    assert 'IMAGE_ORDER_NATURAL_SORT' in result.warnings
    if target is F.DOCX:
        assert len(Document(str(output)).inline_shapes) == 2
    else:
        assert len(Presentation(str(output)).slides) == 2


def test_png_to_webp_preserves_alpha(tmp_path: Path) -> None:
    source = tmp_path / 'alpha.png'
    Image.new('RGBA', (20, 20), (10, 20, 30, 64)).save(source)
    target = tmp_path / 'alpha.webp'

    result = convert_document(
        ConversionRequest(source_path=source, output_path=target, workspace_root=tmp_path)
    )

    with Image.open(target) as rendered:
        assert rendered.mode in {'RGBA', 'LA'}
        pixel = cast(tuple[int, int, int, int], rendered.convert('RGBA').getpixel((0, 0)))
        assert pixel[3] == 64
    assert 'TRANSPARENT_BACKGROUND_FLATTENED' not in result.warnings


def test_transparent_png_to_jpeg_uses_requested_background(tmp_path: Path) -> None:
    source = tmp_path / 'transparent-green.png'
    Image.new('RGBA', (20, 20), (255, 0, 0, 0)).save(source)
    target = tmp_path / 'transparent-green.jpg'

    result = convert_document(
        ConversionRequest(
            source_path=source,
            output_path=target,
            workspace_root=tmp_path,
            arguments={'jpeg_background': '#00ff00'},
        )
    )

    with Image.open(target) as rendered:
        red, green, blue = cast(
            tuple[int, int, int], rendered.convert('RGB').getpixel((0, 0))
        )
    assert green > 240
    assert red < 15
    assert blue < 15
    assert result.manifest['background_color'] == '#00ff00'
