from __future__ import annotations

from dataclasses import dataclass

from app.api.errors import ErrorCode
from app.api.schemas.uploads import SupportedFormat


class ImageInspectionError(ValueError):
    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        details: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


@dataclass(frozen=True, slots=True)
class ImageLimits:
    max_pixels: int = 40_000_000
    max_side: int = 20_000
    max_frames: int = 1
    max_thumbnail_width: int = 320
    max_thumbnail_height: int = 320


@dataclass(frozen=True, slots=True)
class ImageProbe:
    format: SupportedFormat
    mime_type: str
    source_width: int
    source_height: int
    logical_width: int
    logical_height: int
    orientation: int
    color_mode: str
    has_alpha: bool
    frame_count: int


@dataclass(frozen=True, slots=True)
class DecodedImage:
    probe: ImageProbe
    thumbnail: bytes
    thumbnail_width: int
    thumbnail_height: int
