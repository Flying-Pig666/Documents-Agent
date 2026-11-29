"""Office integration infrastructure."""

from .gate import (
    OfficeComError,
    OfficeComGate,
    OfficeComTimeoutError,
    OfficeUnavailableError,
)
from .status import OfficeDependencyStatus, detect_office_status

__all__ = [
    "OfficeComError",
    "OfficeComGate",
    "OfficeComTimeoutError",
    "OfficeDependencyStatus",
    "OfficeUnavailableError",
    "detect_office_status",
]
