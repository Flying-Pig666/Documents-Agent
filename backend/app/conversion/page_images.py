# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

from __future__ import annotations

import hashlib
from pathlib import Path

import pymupdf
from PIL import Image

from app.api.schemas.uploads import SupportedFormat
from app.conversion.engine import ConversionRequest, ConversionResult, sha256_file
from app.conversion.registry import ConversionSpec

_EXTENSIONS = {
    SupportedFormat.PNG: ("png", "image/png"),
    SupportedFormat.JPEG: ("jpg", "image/jpeg"),
    SupportedFormat.WEBP: ("webp", "image/webp"),
}
_PIL_FORMATS = {
    SupportedFormat.JPEG: "JPEG",
    SupportedFormat.WEBP: "WEBP",
}


def pdf_to_page_images(
    request: ConversionRequest,
    *,
    spec: ConversionSpec,
) -> ConversionResult:
    source = request.source_path.resolve()
    output_directory = request.output_path.resolve()
    target_format = request.resolved_target_format()
    extension, mime_type = _EXTENSIONS[target_format]
    source_hash = sha256_file(source)
    output_directory.mkdir(parents=True)
    outputs: list[Path] = []
    items: list[dict[str, object]] = []
    with pymupdf.open(source) as document:
        for page_index in range(len(document)):
            page = document.load_page(page_index)
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
            output = output_directory / f"page-{page_index + 1:03d}.{extension}"
            _save_pixmap(pixmap, output, target_format)
            outputs.append(output)
            items.append(
                {
                    "ordinal": page_index + 1,
                    "page_number": page_index + 1,
                    "display_name": output.name,
                    "mime_type": mime_type,
                    "sha256": sha256_file(output),
                    "source_hash": source_hash,
                }
            )
    combined = hashlib.sha256()
    for output in outputs:
        combined.update(bytes.fromhex(sha256_file(output)))
    return ConversionResult(
        output_path=output_directory,
        source_hash=source_hash,
        output_hash=combined.hexdigest(),
        fidelity=spec.fidelity,
        warnings=(),
        manifest={"items": items},
        outputs=tuple(outputs),
    )


def _save_pixmap(
    pixmap: pymupdf.Pixmap,
    output: Path,
    target_format: SupportedFormat,
) -> None:
    if target_format is SupportedFormat.PNG:
        pixmap.save(str(output))
        return
    image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
    image.save(str(output), format=_PIL_FORMATS[target_format], quality=90)
