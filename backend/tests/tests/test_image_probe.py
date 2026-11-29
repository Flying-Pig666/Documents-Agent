from __future__ import annotations

import json
from pathlib import Path

import pytest
from PIL import Image

from app.api.schemas.uploads import SupportedFormat
from app.documents.images.probe import (
    ImageInspectionError,
    ImageLimits,
    decode_image,
)

FIXTURE_ROOT = Path(__file__).resolve().parents[2] / "data" / "fixture"
EXPECTED_ROOT = FIXTURE_ROOT / "expected"


def _expected_png() -> dict[str, object]:
    """夹具尺寸以 expected/ 基准为准，避免样例替换后测试写死过时数值。"""
    path = EXPECTED_ROOT / "png-minimal-v01.expected.json"
    assert path.is_file(), f"缺少预期结果基准：{path.name}"
    return json.loads(path.read_text(encoding="utf-8"))["assertions"]


def test_decode_png_returns_probe_metadata_and_png_thumbnail() -> None:
    snapshot = _expected_png()
    result = decode_image(
        FIXTURE_ROOT / "samples" / "png-minimal-v01.png",
        limits=ImageLimits(
            max_pixels=40_000_000,
            max_side=20_000,
            max_thumbnail_width=80,
            max_thumbnail_height=80,
        ),
    )
    assert result.probe.format is SupportedFormat.PNG
    assert result.probe.mime_type == "image/png"
    assert result.probe.source_width == snapshot["width"]
    assert result.probe.source_height == snapshot["height"]
    assert result.probe.logical_width == snapshot["width"]
    assert result.probe.logical_height == snapshot["height"]
    assert result.probe.has_alpha is False
    assert result.thumbnail.startswith(b"\x89PNG\r\n\x1a\n")
    assert result.thumbnail_width <= 80
    assert result.thumbnail_height <= 80


def test_decode_image_reports_alpha_mode(tmp_path: Path) -> None:
    path = tmp_path / "alpha.png"
    Image.new("RGBA", (20, 10), (255, 0, 0, 128)).save(path)
    result = decode_image(path)
    assert result.probe.has_alpha is True
    assert result.probe.color_mode == "RGBA"


def test_decode_image_applies_exif_orientation_to_logical_dimensions(
    tmp_path: Path,
) -> None:
    path = tmp_path / "oriented.jpg"
    exif = Image.Exif()
    exif[274] = 6
    Image.new("RGB", (40, 20), "red").save(path, exif=exif)
    result = decode_image(path)
    assert result.probe.source_width == 40
    assert result.probe.source_height == 20
    assert result.probe.orientation == 6
    assert result.probe.logical_width == 20
    assert result.probe.logical_height == 40


def test_decode_image_rejects_pixel_limit_before_loading_pixels(
    tmp_path: Path,
) -> None:
    path = tmp_path / "large.png"
    Image.new("RGB", (20, 20), "white").save(path)
    with pytest.raises(ImageInspectionError) as error:
        decode_image(path, limits=ImageLimits(max_pixels=100))
    assert error.value.code == "IMAGE_PIXEL_LIMIT_EXCEEDED"
    assert error.value.details["pixels"] == 400


def test_decode_image_rejects_dimension_limit(tmp_path: Path) -> None:
    path = tmp_path / "wide.png"
    Image.new("RGB", (30, 10), "white").save(path)
    with pytest.raises(ImageInspectionError) as error:
        decode_image(path, limits=ImageLimits(max_side=20))
    assert error.value.code == "IMAGE_DIMENSION_LIMIT_EXCEEDED"
    assert error.value.details["source_width"] == 30


def test_decode_image_rejects_corrupt_stream(tmp_path: Path) -> None:
    path = tmp_path / "broken.png"
    path.write_bytes(b"\x89PNG\r\n\x1a\nnot-a-real-image")
    with pytest.raises(ImageInspectionError) as error:
        decode_image(path)
    assert error.value.code == "IMAGE_DECODE_FAILED"


def test_decode_image_rejects_unsupported_pillow_format(tmp_path: Path) -> None:
    path = tmp_path / "image.gif"
    Image.new("RGB", (10, 10), "white").save(path, format="GIF")
    with pytest.raises(ImageInspectionError) as error:
        decode_image(path)
    assert error.value.code == "UNSUPPORTED_FILE_TYPE"


def test_decode_image_rejects_multiple_frames(tmp_path: Path) -> None:
    path = tmp_path / "animated.webp"
    first = Image.new("RGB", (10, 10), "red")
    second = Image.new("RGB", (10, 10), "blue")
    first.save(
        path,
        format="WEBP",
        save_all=True,
        append_images=[second],
        duration=100,
        loop=0,
    )
    with pytest.raises(ImageInspectionError) as error:
        decode_image(path)
    assert error.value.code == "IMAGE_DECODE_FAILED"
    assert error.value.details["frame_count"] == 2
