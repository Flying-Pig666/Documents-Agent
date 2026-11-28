from __future__ import annotations

from app.documents.text.markdown import (
    parse_markdown_document,
    render_safe_markdown_html,
    replace_markdown_block,
)

SOURCE = """# 标题

段落包含[链接](https://example.com/page)。

| 字段 | 值 |
| --- | --- |
| 数量 | 3 |

- 第一项
- 第二项

```python
print("ok")
```
"""


def test_parse_markdown_document_tracks_blocks_and_references() -> None:
    document = parse_markdown_document(SOURCE)

    assert [block.kind for block in document.blocks] == [
        "heading",
        "paragraph",
        "table",
        "list",
        "fence",
    ]
    assert document.blocks[0].start_line == 1
    assert document.blocks[0].end_line == 1
    assert document.blocks[0].text == "标题"
    assert document.blocks[2].start_line == 5
    assert document.blocks[2].end_line == 7
    assert {"字段", "值", "数量", "3"} <= set(document.blocks[2].text.splitlines())
    assert {"第一项", "第二项"} <= set(document.blocks[3].text.splitlines())
    assert [(link.label, link.target) for link in document.links] == [
        ("链接", "https://example.com/page")
    ]
    assert all(block.source in SOURCE for block in document.blocks)


def test_replace_markdown_block_preserves_unmodified_source() -> None:
    document = parse_markdown_document(SOURCE)
    paragraph = next(block for block in document.blocks if block.kind == "paragraph")

    edited = replace_markdown_block(
        document,
        paragraph.id,
        "新的段落，保留其余内容。",
    )

    assert edited.text.startswith("# 标题\n\n新的段落，保留其余内容。\n\n")
    assert edited.text.endswith(SOURCE[SOURCE.index("| 字段"):])
    assert "段落包含[链接]" not in edited.text
    assert edited.document.blocks[1].text == "新的段落，保留其余内容。"


def test_render_safe_markdown_html_escapes_html_and_remote_images() -> None:
    html = render_safe_markdown_html(
        '<script>alert(1)</script>\n\n![远程图](https://example.com/a.png)\n'
    )

    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "<img" not in html
    assert "https://example.com/a.png" not in html
    assert "远程图" in html

