from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

from app.api.errors import ErrorCode
from app.api.schemas.uploads import SupportedFormat
from app.documents.images.models import (
    DecodedImage,
    ImageInspectionError,
    ImageLimits,
    ImageProbe,
)


def decode_image(
    path: Path,
    *,
    limits: ImageLimits | None = None,
    timeout_seconds: int = 15,
) -> DecodedImage:
    resolved_limits = limits or ImageLimits()
    if not path.is_file():
        raise ImageInspectionError(
            ErrorCode.IMAGE_DECODE_FAILED,
            "图片文件不存在",
        )

    backend_root = Path(__file__).resolve().parents[3]
    command = [
        sys.executable,
        "-m",
        "app.documents.images.worker",
        "--path",
        str(path),
        "--max-pixels",
        str(resolved_limits.max_pixels),
        "--max-side",
        str(resolved_limits.max_side),
        "--max-frames",
        str(resolved_limits.max_frames),
        "--max-thumbnail-width",
        str(resolved_limits.max_thumbnail_width),
        "--max-thumbnail-height",
        str(resolved_limits.max_thumbnail_height),
    ]
    environment = os.environ.copy()
    environment["PYTHONIOENCODING"] = "utf-8"
    existing_pythonpath = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = (
        str(backend_root)
        if not existing_pythonpath
        else str(backend_root) + os.pathsep + existing_pythonpath
    )
    try:
        completed = subprocess.run(
            command,
            cwd=backend_root,
            env=environment,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ImageInspectionError(
            ErrorCode.TOOL_TIMEOUT,
            "图片解码超时",
        ) from exc

    payload = _parse_payload(completed.stdout)
    if payload.get("status") != "ok":
        code_value = payload.get("code")
        try:
            code = ErrorCode(code_value) if isinstance(code_value, str) else (
                ErrorCode.IMAGE_DECODE_FAILED
            )
        except ValueError:
            code = ErrorCode.IMAGE_DECODE_FAILED
        raise ImageInspectionError(
            code,
            str(payload.get("message", "图片解码失败")),
            details=_object_dict(payload.get("details")),
        )

    probe_data = _object_dict(payload.get("probe"))
    thumbnail_value = payload.get("thumbnail_base64")
    if not probe_data or not isinstance(thumbnail_value, str):
        raise ImageInspectionError(
            ErrorCode.IMAGE_DECODE_FAILED,
            "图片解码结果无效",
        )
    try:
        probe = ImageProbe(
            format=SupportedFormat(str(probe_data["format"])),
            mime_type=str(probe_data["mime_type"]),
            source_width=int(cast(Any, probe_data["source_width"])),
            source_height=int(cast(Any, probe_data["source_height"])),
            logical_width=int(cast(Any, probe_data["logical_width"])),
            logical_height=int(cast(Any, probe_data["logical_height"])),
            orientation=int(cast(Any, probe_data["orientation"])),
            color_mode=str(probe_data["color_mode"]),
            has_alpha=bool(probe_data["has_alpha"]),
            frame_count=int(cast(Any, probe_data["frame_count"])),
        )
        thumbnail = base64.b64decode(thumbnail_value, validate=True)
        thumbnail_width = int(cast(Any, payload["thumbnail_width"]))
        thumbnail_height = int(cast(Any, payload["thumbnail_height"]))
    except (KeyError, TypeError, ValueError) as exc:
        raise ImageInspectionError(
            ErrorCode.IMAGE_DECODE_FAILED,
            "图片解码结果无效",
        ) from exc

    return DecodedImage(
        probe=probe,
        thumbnail=thumbnail,
        thumbnail_width=thumbnail_width,
        thumbnail_height=thumbnail_height,
    )


def _parse_payload(stdout: str) -> dict[str, object]:
    try:
        value: object = json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise ImageInspectionError(
            ErrorCode.IMAGE_DECODE_FAILED,
            "图片解码进程未返回有效结果",
        ) from exc
    if not isinstance(value, dict):
        raise ImageInspectionError(
            ErrorCode.IMAGE_DECODE_FAILED,
            "图片解码进程未返回有效结果",
        )
    return cast(dict[str, object], value)


def _object_dict(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return cast(dict[str, object], value)
