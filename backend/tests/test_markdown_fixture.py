from __future__ import annotations

import hashlib
import json
from pathlib import Path

from app.documents.text.markdown import parse_markdown_document

ROOT = Path(__file__).resolve().parents[2]
FIXTURE_MD = ROOT / "data" / "fixture" / "samples" / "md-minimal-v01.md"
EXPECTED_MD = ROOT / "data" / "fixture" / "expected" / "md-minimal-v01.expected.json"


def test_parse_shared_markdown_fixture_matches_expected_snapshot() -> None:
    expected = json.loads(EXPECTED_MD.read_text(encoding="utf-8"))
    assertions = expected["assertions"]
    source = FIXTURE_MD.read_text(encoding="utf-8")
    normalized = source.rstrip("\r\n")

    document = parse_markdown_document(source)

    assert document.source == source
    assert len(normalized.splitlines()) == assertions["lines"]
    assert len(normalized) == assertions["textLength"]
    assert hashlib.sha256(normalized.encode()).hexdigest() == assertions[
        "textSha256"
    ]
    assert [block.kind for block in document.blocks] == [
        "heading",
        "paragraph",
        "heading",
        "table",
    ]
    assert document.blocks[0].text == "Fixture Markdown"
