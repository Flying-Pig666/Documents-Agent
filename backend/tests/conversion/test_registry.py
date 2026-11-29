from __future__ import annotations

import pytest
from app.api.errors import ErrorCode
from app.api.schemas.uploads import SupportedFormat as F
from app.conversion.registry import (
    ConversionKey,
    ConversionRegistry,
    ConversionSpec,
    UnsupportedConversionError,
    default_conversion_registry,
)

MATRIX = (
    "csv:xlsx xlsx:csv txt:md md:txt docx:pdf xlsx:pdf pptx:pdf "
    "docx:txt docx:md pptx:txt pptx:md pdf:txt pdf:md pdf:csv "
    "pdf:png pdf:jpeg pdf:webp txt:docx txt:pptx txt:pdf "
    "md:docx md:pptx md:pdf csv:docx csv:pptx csv:pdf "
    "png:docx png:pptx png:pdf png:jpeg png:webp "
    "jpeg:docx jpeg:pptx jpeg:pdf jpeg:png jpeg:webp "
    "webp:docx webp:pptx webp:pdf webp:png webp:jpeg"
)


def test_default_registry_contains_the_complete_p0_matrix() -> None:
    registry = default_conversion_registry()
    expected = {
        (F(source), F(target)) for source, target in (item.split(":") for item in MATRIX.split())
    }

    assert {spec.key.as_tuple() for spec in registry.list_specs()} == expected
    assert registry.list_specs() == tuple(
        sorted(registry.list_specs(), key=lambda item: item.sort_key)
    )


def test_conversion_specs_expose_fidelity_rules_and_validators() -> None:
    spec = default_conversion_registry().get(F.MD, F.TXT)
    assert spec.key == ConversionKey(F.MD, F.TXT)
    assert spec.key.label == "md->txt"
    assert spec.fidelity in {"lossless", "lossy", "visual"}
    assert spec.input_rules and spec.validators and spec.version >= 1


def test_unsupported_matrix_pairs_fail_stably() -> None:
    registry = default_conversion_registry()
    assert registry.supports_conversion(F.PDF, F.DOCX) is False
    with pytest.raises(UnsupportedConversionError) as caught:
        registry.get(F.PDF, F.DOCX)
    assert caught.value.code is ErrorCode.UNSUPPORTED_CONVERSION
    assert caught.value.details["source_format"] == "pdf"
    assert caught.value.details["target_format"] == "docx"


def test_registry_rejects_duplicate_keys() -> None:
    key = ConversionKey(F.TXT, F.MD)
    first = ConversionSpec(key=key, fidelity="lossless", validators=("text",))
    second = ConversionSpec(key=key, fidelity="lossy", validators=("text",))
    with pytest.raises(ValueError, match="duplicate conversion key"):
        ConversionRegistry((first, second))
