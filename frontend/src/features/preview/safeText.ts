/**
 * 安全文本预览模型（T24）：Markdown/TXT 只做「白名单块级 + 白名单行内」解析。
 *
 * Design.md §14.4 前端安全：
 * - Markdown 内容只允许白名单格式，禁用内联脚本和外部资源；
 * - 用户文档内容展示时进行转义；
 * - 不把本地路径渲染到 DOM。
 *
 * 因此这里有三条硬规则：
 * 1. 永远不产生 HTML 字符串，输出交给 React 以文本节点渲染（无 dangerouslySetInnerHTML）；
 * 2. HTML 标签、`<script>`、事件处理属性一律当普通字符显示；
 * 3. 图片语法不渲染 `<img>`（会自动请求外部资源），链接只放行 http/https。
 */

import type { PreviewTextBlock, TextBlockKind } from './previewTypes';

export type InlineKind = 'text' | 'strong' | 'em' | 'code' | 'link';

export interface SafeInlineSegment {
  kind: InlineKind;
  text: string;
  /** 只有 kind === 'link' 且协议安全时存在 */
  href?: string;
}

export interface SafeTextBlock {
  key: string;
  kind: TextBlockKind;
  level: number | null;
  sourceLine: number;
  segments: SafeInlineSegment[];
  /** 用于「复制/源码定位」的原始行文本（仍是纯文本） */
  raw: string;
}

const SAFE_LINK_PROTOCOLS = new Set(['http:', 'https:']);
const HEADING_PATTERN = /^(#{1,6})\s+(.*)$/;
const UL_PATTERN = /^[-*+]\s+(.*)$/;
const OL_PATTERN = /^\d{1,9}[.)]\s+(.*)$/;
const QUOTE_PATTERN = /^>\s?(.*)$/;
const FENCE_PATTERN = /^```(.*)$/;
const DIVIDER_PATTERN = /^(-{3,}|\*{3,}|_{3,})$/;

/** 链接白名单：仅 http/https；其余协议（javascript:、data:、file:、vbscript:）一律降级为文本。 */
export function sanitizeHref(url: string): string | null {
  const trimmed = url.trim();
  if (trimmed === '') return null;
  let parsed: URL;
  try {
    parsed = new URL(trimmed, 'https://relative.invalid');
  } catch {
    return null;
  }
  if (!SAFE_LINK_PROTOCOLS.has(parsed.protocol)) return null;
  // 相对地址没有 host，会被上面的 base 解析出来，这里仍然禁止当作外链
  if (/^[a-z][a-z0-9+.-]*:/i.test(trimmed) === false) return null;
  return parsed.toString();
}

function pushText(segments: SafeInlineSegment[], text: string): void {
  if (text === '') return;
  const last = segments[segments.length - 1];
  if (last !== undefined && last.kind === 'text') {
    last.text += text;
    return;
  }
  segments.push({ kind: 'text', text });
}

/**
 * 行内白名单解析：加粗（双星号）、斜体（星号或下划线）、行内代码（反引号）、
 * 链接语法 `[文本](地址)` 与图片语法 `![说明](地址)`。
 * 解析失败时按普通文本处理，绝不抛错、绝不回退到 HTML 渲染。
 */
export function parseInline(line: string): SafeInlineSegment[] {
  const segments: SafeInlineSegment[] = [];
  let index = 0;

  const findClosing = (start: number, marker: string): number => {
    const found = line.indexOf(marker, start);
    return found === -1 ? -1 : found;
  };

  while (index < line.length) {
    const rest = line.slice(index);

    // 图片：不渲染 <img>，只提示已省略，避免任何外部资源请求
    const image = /^!\[([^\]]*)\]\(([^)]*)\)/.exec(rest);
    if (image !== null) {
      const alt = image[1];
      pushText(
        segments,
        alt === '' ? '〔已省略外部图片〕' : `〔已省略外部图片：${alt}〕`,
      );
      index += image[0].length;
      continue;
    }

    const link = /^\[([^\]]*)\]\(([^)]*)\)/.exec(rest);
    if (link !== null) {
      const label = link[1] === '' ? link[2] : link[1];
      const href = sanitizeHref(link[2]);
      if (href === null) {
        pushText(segments, `${label}（链接已禁用：${link[2].trim()}）`);
      } else {
        segments.push({ kind: 'link', text: label, href });
      }
      index += link[0].length;
      continue;
    }

    if (rest.startsWith('**')) {
      const end = findClosing(index + 2, '**');
      if (end !== -1) {
        segments.push({ kind: 'strong', text: line.slice(index + 2, end) });
        index = end + 2;
        continue;
      }
    }

    if (rest.startsWith('`')) {
      const end = findClosing(index + 1, '`');
      if (end !== -1) {
        segments.push({ kind: 'code', text: line.slice(index + 1, end) });
        index = end + 1;
        continue;
      }
    }

    if (rest.startsWith('*') || rest.startsWith('_')) {
      const marker = rest[0];
      const end = findClosing(index + 1, marker);
      if (end !== -1 && end > index + 1) {
        segments.push({ kind: 'em', text: line.slice(index + 1, end) });
        index = end + 1;
        continue;
      }
    }

    pushText(segments, line[index]);
    index += 1;
  }

  return segments;
}

function normalizeSource(source: string): string[] {
  const withoutBom = source.replace(/^\uFEFF/, '');
  return withoutBom.replace(/\r\n?/g, '\n').split('\n');
}

interface DraftBlock {
  kind: TextBlockKind;
  level: number | null;
  sourceLine: number;
  lines: string[];
}

function flush(drafts: DraftBlock[], block: DraftBlock | null): void {
  if (block !== null && block.lines.length > 0) drafts.push(block);
}

/**
 * 把 Markdown/TXT 解析成安全块模型。
 * `format === 'txt'` 时不做任何 Markdown 解释，整段按段落文本展示。
 */
export function parseSafeText(
  source: string,
  format: 'md' | 'txt' = 'md',
): SafeTextBlock[] {
  const lines = normalizeSource(source);
  const drafts: DraftBlock[] = [];
  let current: DraftBlock | null = null;
  let fence: DraftBlock | null = null;

  for (let cursor = 0; cursor < lines.length; cursor += 1) {
    const line = lines[cursor];
    const sourceLine = cursor + 1;

    if (fence !== null) {
      if (FENCE_PATTERN.test(line)) {
        flush(drafts, fence);
        fence = null;
      } else {
        fence.lines.push(line);
      }
      continue;
    }

    if (format === 'md') {
      const fenceStart = FENCE_PATTERN.exec(line);
      if (fenceStart !== null) {
        flush(drafts, current);
        current = null;
        fence = { kind: 'code', level: null, sourceLine, lines: [] };
        continue;
      }
    }

    if (line.trim() === '') {
      flush(drafts, current);
      current = null;
      continue;
    }

    if (format === 'md') {
      const heading = HEADING_PATTERN.exec(line);
      if (heading !== null) {
        flush(drafts, current);
        drafts.push({
          kind: 'heading',
          level: heading[1].length,
          sourceLine,
          lines: [heading[2]],
        });
        current = null;
        continue;
      }

      if (DIVIDER_PATTERN.test(line.trim())) {
        flush(drafts, current);
        current = null;
        drafts.push({ kind: 'divider', level: null, sourceLine, lines: [] });
        continue;
      }

      const quote = QUOTE_PATTERN.exec(line);
      if (quote !== null) {
        if (current?.kind !== 'quote') {
          flush(drafts, current);
          current = { kind: 'quote', level: null, sourceLine, lines: [] };
        }
        current.lines.push(quote[1]);
        continue;
      }

      const unordered = UL_PATTERN.exec(line);
      const ordered = OL_PATTERN.exec(line);
      if (unordered !== null || ordered !== null) {
        flush(drafts, current);
        current = null;
        drafts.push({
          kind: 'list_item',
          level: null,
          sourceLine,
          lines: [(unordered ?? ordered)?.[1] ?? line],
        });
        continue;
      }
    }

    if (current === null || current.kind !== 'paragraph') {
      flush(drafts, current);
      current = { kind: 'paragraph', level: null, sourceLine, lines: [] };
    }
    current.lines.push(line);
  }

  flush(drafts, current);
  flush(drafts, fence);

  return drafts.map((draft, index) => {
    const raw = draft.lines.join('\n');
    const segments: SafeInlineSegment[] = [];
    if (draft.kind === 'code' || format === 'txt') {
      // 代码块与纯文本不做行内解析，避免误判代码里的星号与反引号
      if (raw !== '') segments.push({ kind: 'text', text: raw });
    } else {
      draft.lines.forEach((line, lineIndex) => {
        if (lineIndex > 0) segments.push({ kind: 'text', text: '\n' });
        segments.push(...parseInline(line));
      });
    }
    return {
      key: `block-${index}-${draft.sourceLine}`,
      kind: draft.kind,
      level: draft.level,
      sourceLine: draft.sourceLine,
      segments,
      raw,
    };
  });
}

export interface TextOutlineEntry {
  blockKey: string;
  level: number;
  text: string;
  sourceLine: number;
}

/** 标题导航：只从 heading 块生成，供右栏「标题导航」。 */
export function buildTextOutline(blocks: SafeTextBlock[]): TextOutlineEntry[] {
  return blocks
    .filter((block) => block.kind === 'heading')
    .map((block) => ({
      blockKey: block.key,
      level: Math.min(6, Math.max(1, block.level ?? 1)),
      text: block.segments.map((segment) => segment.text).join('').trim(),
      sourceLine: block.sourceLine,
    }));
}

/** 把后端下发的结构化文本块（Design.md §6.12 第 8 条）转成同一套安全块模型。 */
export function toSafeBlocksFromManifest(
  blocks: readonly PreviewTextBlock[],
): SafeTextBlock[] {
  return blocks.map((block, index) => ({
    key: block.blockId !== '' ? block.blockId : `manifest-block-${index}`,
    kind: block.kind,
    level: block.level,
    sourceLine: block.sourceLine,
    segments: block.text === '' ? [] : [{ kind: 'text', text: block.text }],
    raw: block.text,
  }));
}
