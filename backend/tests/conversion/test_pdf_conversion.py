# pyright: basic

import hashlib
from pathlib import Path

import pymupdf
import pytest
from app.api.errors import AppError
from app.api.schemas.uploads import SupportedFormat as F
from app.conversion.engine import ConversionRequest, convert_document


def _write_pdf(path: Path, pages: list[str]) -> None:
    document = pymupdf.open()
    for text in pages:
        page = document.new_page()
        page.insert_text((72, 72), text)
    document.save(str(path))
    document.close()


class FakeOfficeGate:
    def __init__(self) -> None:
        self.calls: list[tuple[str, Path]] = []

    def _render(self, application: str, source: Path, output: Path) -> Path:
        self.calls.append((application, source))
        _write_pdf(output, [f"{application} rendered"])
        return output

    def render_word_to_pdf(self, source_path, output_path, workspace_root) -> Path:
        return self._render("word", Path(source_path), Path(output_path))

    def render_excel_to_pdf(self, source_path, output_path, workspace_root) -> Path:
        return self._render("excel", Path(source_path), Path(output_path))

    def render_powerpoint_to_pdf(self, source_path, output_path, workspace_root) -> Path:
        return self._render("powerpoint", Path(source_path), Path(output_path))


@pytest.mark.parametrize(
    "extension,application", [("docx", "word"), ("xlsx", "excel"), ("pptx", "powerpoint")]
)
def test_office_to_pdf_uses_the_matching_gate_method(
    tmp_path: Path,
    extension: str,
    application: str,
) -> None:
    source = tmp_path / f"source.{extension}"
    source.write_bytes(b"fake office source")
    target = tmp_path / "output.pdf"
    gate = FakeOfficeGate()

    result = convert_document(
        ConversionRequest(source_path=source, output_path=target, workspace_root=tmp_path),
        office_gate=gate,
    )

    assert gate.calls == [(application, source.resolve())]
    assert pymupdf.open(target).page_count == 1
    assert result.outputs == (target.resolve(),)


def test_pdf_to_markdown_preserves_page_order_and_source(tmp_path: Path) -> None:
    source = tmp_path / "source.pdf"
    _write_pdf(source, ["Quarterly report", "Appendix"])
    original = source.read_bytes()
    target = tmp_path / "source.md"

    result = convert_document(
        ConversionRequest(source_path=source, output_path=target, workspace_root=tmp_path)
    )

    content = target.read_text(encoding="utf-8")
    assert content.index("Quarterly report") < content.index("Appendix")
    assert source.read_bytes() == original
    assert result.source_hash == hashlib.sha256(original).hexdigest()


def test_pdf_to_csv_discloses_approximation_when_no_table_exists(tmp_path: Path) -> None:
    source = tmp_path / "source.pdf"
    _write_pdf(source, ["Region Revenue\nEast 1200"])
    target = tmp_path / "source.csv"

    result = convert_document(
        ConversionRequest(source_path=source, output_path=target, workspace_root=tmp_path)
    )

    assert "page,text" in target.read_text(encoding="utf-8")
    assert "PDF_TABLE_STRUCTURE_APPROXIMATED" in result.warnings


def test_pdf_to_office_is_rejected_before_gate_execution(tmp_path: Path) -> None:
    source = tmp_path / "source.pdf"
    _write_pdf(source, ["Read only"])
    target = tmp_path / "source.docx"
    gate = FakeOfficeGate()

    with pytest.raises(AppError):
        convert_document(
            ConversionRequest(
                source_path=source,
                output_path=target,
                workspace_root=tmp_path,
                target_format=F.DOCX,
            ),
            office_gate=gate,
        )

    assert gate.calls == []
    assert not target.exists()
