from __future__ import annotations

import argparse
import base64
import io
import json
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps, UnidentifiedImageError

from app.api.errors import ErrorCode
from app.api.schemas.uploads import SupportedFormat
from app.documents.images.models import (
    DecodedImage,
    ImageInspectionError,
    ImageLimits,
    ImageProbe,
)

_FORMATS = {
    "PNG": SupportedFormat.PNG,
    "JPEG": SupportedFormat.JPEG,
    "WEBP": SupportedFormat.WEBP,
}


def decode_image_in_process(
    path: Path,
    limits: ImageLimits,
) -> DecodedImage:
    try:
        with Image.open(path) as image:
            image_format = image.format
            if image_format not in _FORMATS:
                raise ImageInspectionError(
                    ErrorCode.UNSUPPORTED_FILE_TYPE,
                    "图片格式不受支持",
                    details={"detected_format": image_format},
                )

            source_width, source_height = image.size
            _check_dimensions(source_width, source_height, limits)
            frame_count = int(getattr(image, "n_frames", 1))
            if frame_count > limits.max_frames:
                raise ImageInspectionError(
                    ErrorCode.IMAGE_DECODE_FAILED,
                    "暂不支持多帧图片",
                    details={"frame_count": frame_count},
                )

            image.load()
            orientation = _orientation(image)
            color_mode = image.mode
            has_alpha = _has_alpha(image)
            logical = ImageOps.exif_transpose(image)
            logical_width, logical_height = logical.size
            thumbnail, thumbnail_width, thumbnail_height = _thumbnail(
                logical,
                limits,
            )
    except ImageInspectionError:
        raise
    except (OSError, ValueError, UnidentifiedImageError) as exc:
        raise ImageInspectionError(
            ErrorCode.IMAGE_DECODE_FAILED,
            "图片无法解码",
            details={"error_type": type(exc).__name__},
        ) from exc

    target_format = _FORMATS[image_format]
    return DecodedImage(
        probe=ImageProbe(
            format=target_format,
            mime_type=Image.MIME.get(image_format, f"image/{target_format.value}"),
            source_width=source_width,
            source_height=source_height,
            logical_width=logical_width,
            logical_height=logical_height,
            orientation=orientation,
            color_mode=color_mode,
            has_alpha=has_alpha,
            frame_count=frame_count,
        ),
        thumbnail=thumbnail,
        thumbnail_width=thumbnail_width,
        thumbnail_height=thumbnail_height,
    )


def _check_dimensions(
    width: int,
    height: int,
    limits: ImageLimits,
) -> None:
    pixels = width * height
    if pixels > limits.max_pixels:
        raise ImageInspectionError(
            ErrorCode.IMAGE_PIXEL_LIMIT_EXCEEDED,
            "图片像素总量超过限制",
            details={"pixels": pixels, "max_pixels": limits.max_pixels},
        )
    if max(width, height) > limits.max_side:
        raise ImageInspectionError(
            ErrorCode.IMAGE_DIMENSION_LIMIT_EXCEEDED,
            "图片边长超过限制",
            details={
                "source_width": width,
                "source_height": height,
                "max_side": limits.max_side,
            },
        )


def _orientation(image: Image.Image) -> int:
    value = image.getexif().get(274, 1)
    return value if isinstance(value, int) else 1


def _has_alpha(image: Image.Image) -> bool:
    return image.mode in {"RGBA", "LA"} or "transparency" in image.info


def _thumbnail(
    image: Image.Image,
    limits: ImageLimits,
) -> tuple[bytes, int, int]:
    thumbnail = image.copy()
    thumbnail.thumbnail(
        (limits.max_thumbnail_width, limits.max_thumbnail_height),
        Image.Resampling.LANCZOS,
    )
    if thumbnail.mode not in {"RGB", "RGBA"}:
        thumbnail = thumbnail.convert("RGBA" if _has_alpha(thumbnail) else "RGB")
    output = io.BytesIO()
    thumbnail.save(output, format="PNG")
    return output.getvalue(), thumbnail.width, thumbnail.height


def _payload(result: DecodedImage) -> dict[str, Any]:
    return {
        "status": "ok",
        "probe": {
            "format": result.probe.format.value,
            "mime_type": result.probe.mime_type,
            "source_width": result.probe.source_width,
            "source_height": result.probe.source_height,
            "logical_width": result.probe.logical_width,
            "logical_height": result.probe.logical_height,
            "orientation": result.probe.orientation,
            "color_mode": result.probe.color_mode,
            "has_alpha": result.probe.has_alpha,
            "frame_count": result.probe.frame_count,
        },
        "thumbnail_base64": base64.b64encode(result.thumbnail).decode("ascii"),
        "thumbnail_width": result.thumbnail_width,
        "thumbnail_height": result.thumbnail_height,
    }


def _error_payload(error: ImageInspectionError) -> dict[str, Any]:
    return {
        "status": "error",
        "code": error.code.value,
        "message": error.message,
        "details": error.details,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--path", required=True)
    parser.add_argument("--max-pixels", type=int, required=True)
    parser.add_argument("--max-side", type=int, required=True)
    parser.add_argument("--max-frames", type=int, required=True)
    parser.add_argument("--max-thumbnail-width", type=int, required=True)
    parser.add_argument("--max-thumbnail-height", type=int, required=True)
    args = parser.parse_args(argv)

    try:
        result = decode_image_in_process(
            Path(args.path),
            ImageLimits(
                max_pixels=args.max_pixels,
                max_side=args.max_side,
                max_frames=args.max_frames,
                max_thumbnail_width=args.max_thumbnail_width,
                max_thumbnail_height=args.max_thumbnail_height,
            ),
        )
        print(json.dumps(_payload(result), ensure_ascii=False))
    except ImageInspectionError as exc:
        print(json.dumps(_error_payload(exc), ensure_ascii=False))
    except Exception as exc:
        print(
            json.dumps(
                {
                    "status": "error",
                    "code": ErrorCode.IMAGE_DECODE_FAILED.value,
                    "message": "图片解码失败",
                    "details": {"error_type": type(exc).__name__},
                },
                ensure_ascii=False,
            ),
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
