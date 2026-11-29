from __future__ import annotations

import hashlib
from pathlib import Path

import pymupdf

from backend.app.documents.pdf.reader import read_pdf_snapshot


def _make_two_page_pdf(path: Path) -> None:
    document = pymupdf.open()
    first = document.new_page(width=300, height=240)
    first.insert_text((48, 64), "Second line", fontsize=12)
    first.insert_text((48, 40), "First line", fontsize=12)
    second = document.new_page(width=300, height=240)
    second.insert_text((36, 72), "Page two", fontsize=12)
    document.save(path)
    document.close()


def test_pdf_snapshot_orders_blocks_with_page_coordinates_and_stable_hash(
    tmp_path: Path,
) -> None:
    path = tmp_path / "source.pdf"
    _make_two_page_pdf(path)
    original = path.read_bytes()

    snapshot = read_pdf_snapshot(path)

    assert snapshot.format == "pdf"
    assert snapshot.content_hash == hashlib.sha256(original).hexdigest()
    assert snapshot.metadata["total_pages"] == 2
    assert path.read_bytes() == original

    first_page = [
        block for block in snapshot.blocks if block.locator["page_number"] == 1
    ]
    assert [block.text for block in first_page] == ["First line", "Second line"]
    assert [block.locator["reading_order"] for block in first_page] == [0, 1]
    assert all(len(block.locator["bbox"]) == 4 for block in first_page)

    second_page = [
        block for block in snapshot.blocks if block.locator["page_number"] == 2
    ]
    assert [block.text for block in second_page] == ["Page two"]

