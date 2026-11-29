# pyright: basic

import hashlib
from pathlib import Path

import pytest
from app.templates.generator import (
    TemplateFieldMapping,
    TemplateGenerationError,
    TemplateGenerationRequest,
    generate_from_template,
)
from app.templates.parser import inspect_template
from docx import Document
from openpyxl import Workbook, load_workbook
from PIL import Image
from pptx import Presentation
from pptx.util import Inches


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_docx_generation_replaces_scalars_optional_blocks_and_images(
    tmp_path: Path,
) -> None:
    template = tmp_path / 'template.docx'
    document = Document()
    document.add_paragraph('Hello {{customer}}')
    document.add_paragraph('{{#if featured}}Featured customer{{/if}}')
    document.add_paragraph('{{image:logo}}')
    document.save(str(template))
    image = tmp_path / 'logo.png'
    Image.new('RGB', (40, 20), 'blue').save(image)
    output = tmp_path / 'result.docx'
    manifest = inspect_template(template, tmp_path)
    before = _sha256(template)

    result = generate_from_template(
        TemplateGenerationRequest(
            template_path=template,
            output_path=output,
            workspace_root=tmp_path,
            manifest=manifest,
            mapping=(
                TemplateFieldMapping('customer', 'crm', 'name'),
                TemplateFieldMapping('featured', 'flags', 'featured'),
                TemplateFieldMapping('logo', 'assets', 'logo'),
            ),
            data={
                'crm': {'name': 'Ada'},
                'flags': {'featured': True},
                'assets': {'logo': str(image)},
            },
        )
    )

    rendered = Document(str(output))
    text = '\n'.join(paragraph.text for paragraph in rendered.paragraphs)
    assert 'Hello Ada' in text
    assert 'Featured customer' in text
    assert '{{' not in text
    assert len(rendered.inline_shapes) == 1
    assert result.output_hash == _sha256(output)
    assert _sha256(template) == before


def test_xlsx_generation_repeats_full_rows(tmp_path: Path) -> None:
    template = tmp_path / 'template.xlsx'
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = 'Report'
    sheet['A1'] = 'Customer: {{customer}}'
    sheet['A2'] = '{{#each items}}'
    sheet['A3'] = '{{name}}'
    sheet['B3'] = '{{amount}}'
    sheet['A4'] = '{{/each}}'
    workbook.save(template)
    output = tmp_path / 'result.xlsx'
    manifest = inspect_template(template, tmp_path)

    generate_from_template(
        TemplateGenerationRequest(
            template_path=template,
            output_path=output,
            workspace_root=tmp_path,
            manifest=manifest,
            mapping=(
                TemplateFieldMapping('customer', 'report', 'customer'),
                TemplateFieldMapping('items', 'report', 'items'),
            ),
            data={
                'report': {
                    'customer': 'Acme',
                    'items': [
                        {'name': 'East', 'amount': 10},
                        {'name': 'West', 'amount': 20},
                    ],
                }
            },
        )
    )

    rendered = load_workbook(output, data_only=False)
    rendered_sheet = rendered['Report']
    assert rendered_sheet['A1'].value == 'Customer: Acme'
    assert rendered_sheet['A2'].value == 'East'
    assert rendered_sheet['B2'].value == 10
    assert rendered_sheet['A3'].value == 'West'
    assert rendered_sheet['B3'].value == 20
    assert rendered_sheet.max_row == 3
    rendered.close()


def test_pptx_generation_replaces_scalars_and_removes_false_optional_blocks(
    tmp_path: Path,
) -> None:
    template = tmp_path / 'template.pptx'
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    shape = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(8), Inches(2))
    shape.text_frame.text = '{{title}} {{#if featured}}Featured{{/if}}'
    presentation.save(str(template))
    output = tmp_path / 'result.pptx'
    manifest = inspect_template(template, tmp_path)

    generate_from_template(
        TemplateGenerationRequest(
            template_path=template,
            output_path=output,
            workspace_root=tmp_path,
            manifest=manifest,
            mapping=(
                TemplateFieldMapping('title', 'deck', 'title'),
                TemplateFieldMapping('featured', 'deck', 'featured'),
            ),
            data={'deck': {'title': 'Quarterly', 'featured': False}},
        )
    )

    rendered = Presentation(str(output))
    text = '\n'.join(
        str(getattr(shape, 'text', ''))
        for slide in rendered.slides
        for shape in slide.shapes
        if getattr(shape, 'has_text_frame', False)
    )
    assert text == 'Quarterly'


def test_generation_requires_every_template_mapping(tmp_path: Path) -> None:
    template = tmp_path / 'missing.docx'
    document = Document()
    document.add_paragraph('Hello {{customer}}')
    document.save(str(template))
    output = tmp_path / 'missing-result.docx'
    manifest = inspect_template(template, tmp_path)

    with pytest.raises(TemplateGenerationError) as error:
        generate_from_template(
            TemplateGenerationRequest(
                template_path=template,
                output_path=output,
                workspace_root=tmp_path,
                manifest=manifest,
                mapping=(),
                data={},
            )
        )

    assert error.value.code == 'TEMPLATE_MAPPING_REQUIRED'
    assert not output.exists()


def test_generation_blocks_on_template_diagnostics(tmp_path: Path) -> None:
    template = tmp_path / 'unsafe.docx'
    document = Document()
    document.add_paragraph('{{unsupported | upper}}')
    document.save(str(template))
    output = tmp_path / 'unsafe-result.docx'
    manifest = inspect_template(template, tmp_path)

    with pytest.raises(TemplateGenerationError) as error:
        generate_from_template(
            TemplateGenerationRequest(
                template_path=template,
                output_path=output,
                workspace_root=tmp_path,
                manifest=manifest,
                mapping=(),
                data={},
            )
        )

    assert error.value.code == 'TEMPLATE_DIAGNOSTICS_BLOCKED'
    assert not output.exists()
