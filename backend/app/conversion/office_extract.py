from __future__ import annotations

from app.api.schemas.uploads import SupportedFormat
from app.conversion.engine import ConversionRequest, ConversionResult, sha256_file
from app.conversion.registry import ConversionSpec
from app.documents.ppt.reader import read_powerpoint_snapshot
from app.documents.snapshot import DocumentBlock, DocumentSnapshot
from app.documents.word.reader import read_word_snapshot


def convert_office_to_text(
    request: ConversionRequest,
    *,
    spec: ConversionSpec,
) -> ConversionResult:
    source = request.source_path.resolve()
    output = request.output_path.resolve()
    source_format = request.resolved_source_format()
    target_format = request.resolved_target_format()
    if source_format is SupportedFormat.DOCX:
        snapshot = read_word_snapshot(source)
        content = _word_content(snapshot, target_format)
        warnings = tuple(snapshot.warnings) + ("DOCX_FORMATTING_NOT_PRESERVED",)
    elif source_format is SupportedFormat.PPTX:
        snapshot = read_powerpoint_snapshot(source)
        content = _powerpoint_content(snapshot, target_format)
        warnings = tuple(snapshot.warnings) + ("PPTX_LAYOUT_NOT_PRESERVED",)
    else:
        raise NotImplementedError(spec.key.label)
    with output.open("xb") as destination:
        destination.write(content.encode("utf-8"))
    return ConversionResult(
        output_path=output,
        source_hash=sha256_file(source),
        output_hash=sha256_file(output),
        fidelity=spec.fidelity,
        warnings=tuple(dict.fromkeys(warnings)),
        outputs=(output,),
    )


def _word_content(
    snapshot: DocumentSnapshot,
    target_format: SupportedFormat,
) -> str:
    lines: list[str] = []
    table_index = 0
    for block in snapshot.blocks:
        if block.kind in {"header", "footer"}:
            lines.append(block.text)
        elif block.kind == "heading":
            level = _heading_level(block)
            prefix = "#" * level + " " if target_format is SupportedFormat.MD else ""
            lines.append(prefix + block.text)
        elif block.kind == "paragraph":
            lines.append(block.text)
        elif block.kind == "table" and table_index < len(snapshot.tables):
            lines.extend(_markdown_table(snapshot.tables[table_index].rows))
            table_index += 1
    return "\n\n".join(line for line in lines if line).rstrip() + "\n"


def _powerpoint_content(
    snapshot: DocumentSnapshot,
    target_format: SupportedFormat,
) -> str:
    sections: list[str] = []
    for block in snapshot.blocks:
        if block.kind != "slide":
            continue
        number = block.locator.get("slide_number", 0)
        heading = f"## Slide {number}" if target_format is SupportedFormat.MD else f"Slide {number}"
        sections.append(heading + "\n" + block.text.strip())
    return "\n\n".join(sections).rstrip() + "\n"


def _heading_level(block: DocumentBlock) -> int:
    style = block.attributes.get("style_name")
    if isinstance(style, str):
        for character in reversed(style):
            if character.isdigit():
                return min(max(int(character), 1), 6)
    return 1


def _markdown_table(rows: list[list[str]]) -> list[str]:
    if not rows:
        return []
    width = len(rows[0])
    if width == 0:
        return []
    header = rows[0]
    body = rows[1:]
    output = ["| " + " | ".join(header) + " |"]
    output.append("| " + " | ".join("---" for _ in range(width)) + " |")
    output.extend("| " + " | ".join(row) + " |" for row in body)
    return output
