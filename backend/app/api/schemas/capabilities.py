from __future__ import annotations

from typing import Literal

from pydantic import Field

from app.api.schemas.common import ContractModel
from app.api.schemas.uploads import SupportedFormat


class ConversionCapabilityItem(ContractModel):
    source: SupportedFormat
    target: SupportedFormat
    fidelity: Literal["lossless", "lossy", "visual"]
    input_rules: list[str] = Field(default_factory=list[str])
    output_rules: list[str] = Field(default_factory=list[str])
    validators: list[str] = Field(default_factory=list[str])
    version: int = Field(ge=1)


class ConversionCapabilities(ContractModel):
    version: int = Field(ge=1)
    items: list[ConversionCapabilityItem]
