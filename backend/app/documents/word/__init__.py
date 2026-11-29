"""Word document adapters."""

from .editor import (
    WordEditError,
    WordEditOperation,
    WordEditPlan,
    WordEditResult,
    edit_word_document,
    format_word_document,
)
from .reader import WordReadError, read_word_snapshot

__all__ = [
    "WordEditError",
    "WordEditOperation",
    "WordEditPlan",
    "WordEditResult",
    "WordReadError",
    "edit_word_document",
    "format_word_document",
    "read_word_snapshot",
]
