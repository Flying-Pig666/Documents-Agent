from __future__ import annotations

from dataclasses import dataclass, field

from markdown_it import MarkdownIt
from markdown_it.token import Token

from app.documents.text.document import parse_text_document
from app.documents.text.editor import normalize_newlines

_PARSER = MarkdownIt(
    "commonmark",
    {
        "html": False,
        "linkify": False,
        "typographer": False,
    },
).enable("table")

_BLOCK_KINDS = {
    "heading_open": "heading",
    "paragraph_open": "paragraph",
    "table_open": "table",
    "bullet_list_open": "list",
    "ordered_list_open": "list",
    "blockquote_open": "blockquote",
    "fence": "fence",
    "code_block": "code_block",
    "hr": "thematic_break",
}


@dataclass(frozen=True, slots=True)
class MarkdownReference:
    kind: str
    label: str
    target: str
    start_line: int
    end_line: int


@dataclass(frozen=True, slots=True)
class MarkdownBlock:
    id: str
    kind: str
    text: str
    source: str
    start_line: int
    end_line: int
    attributes: dict[str, str | int | bool] = field(
        default_factory=dict[str, str | int | bool],
    )


@dataclass(frozen=True, slots=True)
class MarkdownDocument:
    source: str
    blocks: tuple[MarkdownBlock, ...]
    links: tuple[MarkdownReference, ...]
    images: tuple[MarkdownReference, ...]

    def block(self, block_id: str) -> MarkdownBlock:
        for block in self.blocks:
            if block.id == block_id:
                return block
        raise ValueError(f"Markdown 块不存在: {block_id}")


@dataclass(frozen=True, slots=True)
class MarkdownEditResult:
    text: str
    document: MarkdownDocument
    replaced_block_id: str


def parse_markdown_document(source: str) -> MarkdownDocument:
    tokens = _PARSER.parse(source)
    lines = source.splitlines(keepends=True)
    blocks: list[MarkdownBlock] = []
    for index, token in enumerate(tokens):
        if token.level != 0 or token.map is None:
            continue
        kind = _BLOCK_KINDS.get(token.type)
        if kind is None:
            continue
        start_line = token.map[0] + 1
        end_line = token.map[1]
        blocks.append(
            MarkdownBlock(
                id=f"block-{len(blocks) + 1}-{kind}",
                kind=kind,
                text=_token_text(tokens, index, token),
                source="".join(lines[start_line - 1 : end_line]),
                start_line=start_line,
                end_line=end_line,
                attributes=_token_attributes(token),
            ),
        )

    links, images = _references(tokens)
    return MarkdownDocument(
        source=source,
        blocks=tuple(blocks),
        links=tuple(links),
        images=tuple(images),
    )


def replace_markdown_block(
    document: MarkdownDocument,
    block_id: str,
    replacement: str,
) -> MarkdownEditResult:
    block = document.block(block_id)
    newline_style = parse_text_document(document.source).newline_style
    normalized = normalize_newlines(replacement, newline_style)
    normalized = _match_trailing_newline(normalized, block.source)

    offsets = _line_offsets(document.source)
    start = offsets[block.start_line - 1]
    end = offsets[block.end_line] if block.end_line < len(offsets) else len(document.source)
    text = document.source[:start] + normalized + document.source[end:]
    return MarkdownEditResult(
        text=text,
        document=parse_markdown_document(text),
        replaced_block_id=block_id,
    )


def render_safe_markdown_html(source: str) -> str:
    tokens = _PARSER.parse(source)
    for token in tokens:
        for child in token.children or ():
            if child.type == "image":
                child.type = "text"
                child.attrs = {}
    return _PARSER.renderer.render(tokens, _PARSER.options, {})


def _token_text(tokens: list[Token], index: int, token: Token) -> str:
    if token.type in {"fence", "code_block"}:
        return token.content.rstrip("\n")
    parts: list[str] = []
    for candidate in tokens[index + 1 :]:
        if candidate.level == 0 and candidate.map is not None:
            break
        if candidate.type == "inline":
            parts.append(candidate.content)
    return "\n".join(parts)


def _token_attributes(token: Token) -> dict[str, str | int | bool]:
    attributes: dict[str, str | int | bool] = {}
    if token.type == "heading_open":
        attributes["level"] = int(token.tag.removeprefix("h"))
    elif token.type in {"bullet_list_open", "ordered_list_open"}:
        attributes["ordered"] = token.type == "ordered_list_open"
    elif token.type == "fence":
        attributes["info"] = token.info.strip()
    return attributes


def _references(
    tokens: list[Token],
) -> tuple[list[MarkdownReference], list[MarkdownReference]]:
    links: list[MarkdownReference] = []
    images: list[MarkdownReference] = []
    for token in tokens:
        if not token.children or token.map is None:
            continue
        children = token.children
        for index, child in enumerate(children):
            if child.type == "link_open":
                raw_href = child.attrGet("href")
                href = raw_href if isinstance(raw_href, str) else ""
                label = _next_text(children, index + 1)
                links.append(
                    MarkdownReference(
                        kind="link",
                        label=label,
                        target=href,
                        start_line=token.map[0] + 1,
                        end_line=token.map[1],
                    ),
                )
            elif child.type == "image":
                raw_src = child.attrGet("src")
                images.append(
                    MarkdownReference(
                        kind="image",
                        label=child.content,
                        target=raw_src if isinstance(raw_src, str) else "",
                        start_line=token.map[0] + 1,
                        end_line=token.map[1],
                    ),
                )
    return links, images


def _next_text(children: list[Token], start: int) -> str:
    for child in children[start:]:
        if child.type == "text":
            return child.content
        if child.type == "link_close":
            break
    return ""


def _line_offsets(source: str) -> list[int]:
    offsets = [0]
    for index, char in enumerate(source):
        if char == "\n" or (
            char == "\r" and (index + 1 == len(source) or source[index + 1] != "\n")
        ):
            offsets.append(index + 1)
    return offsets


def _match_trailing_newline(replacement: str, original: str) -> str:
    original_has_newline = original.endswith(("\n", "\r"))
    replacement_has_newline = replacement.endswith(("\n", "\r"))
    if original_has_newline and not replacement_has_newline:
        newline = "\r\n" if "\r\n" in original else "\r" if "\r" in original else "\n"
        return replacement + newline
    if not original_has_newline and replacement_has_newline:
        return replacement.rstrip("\r\n")
    return replacement
