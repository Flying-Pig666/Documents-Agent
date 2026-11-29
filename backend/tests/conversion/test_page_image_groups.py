# pyright: basic

from pathlib import Path

import pymupdf
from app.api.schemas.uploads import SupportedFormat as F
from app.conversion.engine import ConversionRequest, convert_document


def _pdf(path: Path) -> None:
    document = pymupdf.open()
    for index, color in enumerate(((1, 0, 0), (0, 1, 0)), start=1):
        page = document.new_page()
        page.insert_text((72, 72), f"Page {index}")
        page.draw_rect(pymupdf.Rect(50, 100, 250, 300), color=color, fill=color)
    document.save(str(path))
    document.close()


def test_pdf_pages_render_to_an_ordered_image_result_group(tmp_path: Path) -> None:
    source = tmp_path / "source.pdf"
    _pdf(source)
    original = source.read_bytes()
    output_directory = tmp_path / "pages"

    result = convert_document(
        ConversionRequest(
            source_path=source,
            output_path=output_directory,
            workspace_root=tmp_path,
            target_format=F.PNG,
        )
    )

    assert source.read_bytes() == original
    assert [path.name for path in result.outputs] == ["page-001.png", "page-002.png"]
    assert all(path.is_file() for path in result.outputs)
    items = result.manifest["items"]
    assert isinstance(items, list)
    assert [item["ordinal"] for item in items] == [1, 2]
    assert [item["page_number"] for item in items] == [1, 2]
    assert all(item["source_hash"] == result.source_hash for item in items)
