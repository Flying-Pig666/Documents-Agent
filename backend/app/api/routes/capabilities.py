from __future__ import annotations

from fastapi import APIRouter

from app.api.schemas.capabilities import (
    ConversionCapabilities,
    ConversionCapabilityItem,
)
from app.conversion.registry import default_conversion_registry

router = APIRouter(prefix="/api/v1/capabilities", tags=["capabilities"])


@router.get("/conversions", response_model=ConversionCapabilities)
async def list_conversions() -> ConversionCapabilities:
    registry = default_conversion_registry()
    return ConversionCapabilities(
        version=registry.version,
        items=[
            ConversionCapabilityItem(
                source=spec.key.source,
                target=spec.key.target,
                fidelity=spec.fidelity,
                input_rules=list(spec.input_rules),
                output_rules=list(spec.output_rules),
                validators=list(spec.validators),
                version=spec.version,
            )
            for spec in registry.list_specs()
        ],
    )
