from __future__ import annotations

from backend.app.documents.tools import DOCUMENT_TOOL_SPECS


def test_be3_p0_tool_specs_are_exposed_for_registry_integration() -> None:
    expected = {
        "pdf.read",
        "word.read",
        "word.edit",
        "word.format",
        "excel.read",
        "excel.transform",
        "ppt.read",
        "ppt.edit",
        "ppt.layout",
    }

    assert expected == set(DOCUMENT_TOOL_SPECS)
    for name in expected:
        spec = DOCUMENT_TOOL_SPECS[name]
        assert spec.name == name
        assert spec.request_schema["type"] == "object"
        assert spec.description
        properties = spec.request_schema["properties"]
        assert "source_path" not in properties
        assert "workspace_root" not in properties
        assert "output_path" not in properties

