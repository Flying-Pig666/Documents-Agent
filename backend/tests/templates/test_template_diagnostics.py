# pyright: basic

import zipfile
from pathlib import Path
from xml.etree import ElementTree

from app.templates.diagnostics import diagnose_template
from app.templates.parser import inspect_template
from docx import Document
from openpyxl import Workbook


def test_diagnostics_block_unclosed_expression_duplicate_and_external_link(
    tmp_path: Path,
) -> None:
    source = tmp_path / 'unsafe.docx'
    document = Document()
    document.add_paragraph(
        '{{name}} {{name}} {{unsupported | upper}} {{#each items}}'
    )
    document.save(str(source))
    _add_external_relationship(source, 'word/_rels/document.xml.rels')
    manifest = inspect_template(source, tmp_path)

    diagnostics = diagnose_template(
        manifest,
        available_fields=frozenset({'name', 'items'}),
    )

    codes = {diagnostic.code for diagnostic in diagnostics}
    assert 'TEMPLATE_MARKER_DUPLICATE' in codes
    assert 'TEMPLATE_MARKER_UNCLOSED' in codes
    assert 'TEMPLATE_EXPRESSION_UNSUPPORTED' in codes
    assert 'TEMPLATE_EXTERNAL_RELATION_UNSAFE' in codes
    assert all(diagnostic.locator for diagnostic in diagnostics)
    assert all(diagnostic.suggestion for diagnostic in diagnostics)
    assert all(
        diagnostic.blocks_generation
        for diagnostic in diagnostics
        if diagnostic.code != 'TEMPLATE_MARKER_DUPLICATE'
    )


def test_diagnostics_detect_crossed_control_blocks(tmp_path: Path) -> None:
    source = tmp_path / 'crossed.docx'
    document = Document()
    document.add_paragraph('{{#if flag}}{{#each items}}{{/if}}{{/each}}')
    document.save(str(source))
    manifest = inspect_template(source, tmp_path)

    diagnostics = diagnose_template(
        manifest,
        available_fields=frozenset({'flag', 'items'}),
    )

    codes = {diagnostic.code for diagnostic in diagnostics}
    assert 'TEMPLATE_OPTIONAL_UNIT_INVALID' in codes
    assert 'TEMPLATE_REPEAT_UNIT_INVALID' in codes


def test_diagnostics_reject_single_row_xlsx_repeat_unit(tmp_path: Path) -> None:
    source = tmp_path / 'unsafe.xlsx'
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet['A1'] = '{{#each items}}{{/each}}'
    workbook.save(source)
    manifest = inspect_template(source, tmp_path)

    diagnostics = diagnose_template(manifest, available_fields=frozenset({'items'}))

    assert any(
        diagnostic.code == 'TEMPLATE_REPEAT_UNIT_INVALID'
        and diagnostic.locator.as_dict().get('row_number') == 1
        for diagnostic in diagnostics
    )


def test_diagnostics_report_missing_fields_only_when_data_set_is_supplied(
    tmp_path: Path,
) -> None:
    source = tmp_path / 'fields.docx'
    document = Document()
    document.add_paragraph('Customer: {{customer}}')
    document.save(str(source))
    manifest = inspect_template(source, tmp_path)

    assert not any(
        item.code == 'TEMPLATE_FIELD_MISSING' for item in diagnose_template(manifest)
    )
    diagnostics = diagnose_template(manifest, available_fields=frozenset())
    assert any(item.code == 'TEMPLATE_FIELD_MISSING' for item in diagnostics)


def _add_external_relationship(path: Path, relationship_part: str) -> None:
    temporary = path.with_suffix('.rewrite.docx')
    namespace = 'http://schemas.openxmlformats.org/package/2006/relationships'
    with zipfile.ZipFile(path, 'r') as source_zip, zipfile.ZipFile(
        temporary,
        'w',
        compression=zipfile.ZIP_DEFLATED,
    ) as target_zip:
        for item in source_zip.infolist():
            data = source_zip.read(item.filename)
            if item.filename == relationship_part:
                root = ElementTree.fromstring(data)
                ElementTree.SubElement(
                    root,
                    f'{{{namespace}}}Relationship',
                    {
                        'Id': 'rIdExternal',
                        'Type': (
                            'http://schemas.openxmlformats.org/officeDocument/2006/'
                            'relationships/hyperlink'
                        ),
                        'Target': 'https://example.invalid/template',
                        'TargetMode': 'External',
                    },
                )
                data = ElementTree.tostring(root, encoding='utf-8', xml_declaration=True)
            target_zip.writestr(item, data)
    temporary.replace(path)
