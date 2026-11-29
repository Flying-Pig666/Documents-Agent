"""PowerPoint presentation adapters."""

from .editor import (
    PowerPointEditError,
    PowerPointEditOperation,
    PowerPointEditPlan,
    PowerPointEditResult,
    edit_powerpoint_document,
)
from .reader import PowerPointReadError, read_powerpoint_snapshot

__all__ = [
    "PowerPointEditError",
    "PowerPointEditOperation",
    "PowerPointEditPlan",
    "PowerPointEditResult",
    "PowerPointReadError",
    "edit_powerpoint_document",
    "read_powerpoint_snapshot",
]
