# pyright: basic

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal

import pytest
from app.api.main import app
from pydantic import BaseModel

from scripts.contracts import generate_frontend_contracts as generator

ROOT = Path(__file__).resolve().parents[3]
OPENAPI_PATH = ROOT / "backend" / "openapi.json"
EVENTS_PATH = ROOT / "frontend" / "src" / "lib" / "api" / "events.generated.ts"


def test_committed_openapi_matches_application_schema() -> None:
    committed = json.loads(OPENAPI_PATH.read_text(encoding="utf-8"))

    assert committed == app.openapi()


def test_generated_event_contract_matches_backend_models() -> None:
    assert EVENTS_PATH.read_text(encoding="utf-8") == generator.render_event_contract()


def test_generated_event_discriminators_are_unique_and_ordered() -> None:
    source = EVENTS_PATH.read_text(encoding="utf-8")
    block = re.search(
        r"EXECUTION_EVENT_TYPES = \[\n(.*?)\n\] as const;",
        source,
        flags=re.DOTALL,
    )
    union = re.search(r"export type ExecutionEvent =\n(.*)", source, flags=re.DOTALL)
    assert block is not None
    assert union is not None

    generated_types = re.findall(r'"([^"]+)"', block.group(1))
    generated_schemas = re.findall(r'schemas"\]\["([^"]+)"\]', union.group(1))
    events = generator._event_classes()

    assert generated_types == [generator._event_type(model) for model in events]
    assert len(generated_types) == len(set(generated_types))
    assert generated_schemas == [model.__name__ for model in events]


class DuplicateFirstEvent(BaseModel):
    type: Literal["duplicate.event"]


class DuplicateSecondEvent(BaseModel):
    type: Literal["duplicate.event"]


def test_event_contract_rejects_duplicate_discriminators(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        generator,
        "_event_classes",
        lambda: [DuplicateFirstEvent, DuplicateSecondEvent],
    )

    with pytest.raises(ValueError, match="SSE 事件判别值重复"):
        generator.render_event_contract()
