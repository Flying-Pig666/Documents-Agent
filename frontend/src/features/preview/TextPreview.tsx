import { Fragment, useMemo } from 'react';
import type { ReactNode } from 'react';

import {
  buildTextOutline,
  parseSafeText,
  toSafeBlocksFromManifest,
  type SafeInlineSegment,
  type SafeTextBlock,
} from './safeText';
import type { PreviewTextBlock } from './previewTypes';

export interface TextPreviewProps {
  /** 前端安全解析的原始文本（Markdown 或 TXT） */
  source?: string;
  format: 'md' | 'txt';
  /** 后端下发的结构化块（Design.md §6.12 第 8 条），优先于 source */
  blocks?: PreviewTextBlock[];
  /** 展示源码行号（源码定位） */
  showSourceLines?: boolean;
}

/**
 * 行内白名单渲染：只有加粗/斜体/行内代码/安全链接四种元素，
 * 其余一律作为文本节点输出，因此不存在 HTML 注入路径。
 */
function InlineSegments({ segments }: { segments: SafeInlineSegment[] }): ReactNode {
  return (
    <>
      {segments.map((segment, index) => {
        const key = `${index}-${segment.kind}`;
        switch (segment.kind) {
          case 'strong':
            return <strong key={key}>{segment.text}</strong>;
          case 'em':
            return <em key={key}>{segment.text}</em>;
          case 'code':
            return (
              <code key={key} className="text-inline-code">
                {segment.text}
              </code>
            );
          case 'link':
            return (
              <a
                key={key}
                className="text-inline-link"
                href={segment.href}
                target="_blank"
                rel="noopener noreferrer nofollow"
              >
                {segment.text}
              </a>
            );
          default:
            return <Fragment key={key}>{segment.text}</Fragment>;
        }
      })}
    </>
  );
}

function SourceMarker({ line }: { line: number }): ReactNode {
  return (
    <span className="source-line" aria-label={`源码第 ${line} 行`}>
      {line}
    </span>
  );
}

function renderBlock(
  block: SafeTextBlock,
  showSourceLines: boolean,
): ReactNode {
  const content = <InlineSegments segments={block.segments} />;
  const shared = { id: block.key, 'data-source-line': block.sourceLine };

  switch (block.kind) {
    case 'heading': {
      const level = Math.min(6, Math.max(1, block.level ?? 2));
      const Tag = `h${Math.min(6, level + 2)}` as 'h3';
      return (
        <Tag
          key={block.key}
          {...shared}
          className={`text-block text-block-heading level-${level}`}
          data-block="heading"
        >
          {showSourceLines ? <SourceMarker line={block.sourceLine} /> : null}
          {content}
        </Tag>
      );
    }
    case 'code':
      return (
        <pre key={block.key} {...shared} className="text-block text-block-code" data-block="code">
          <code>{block.raw}</code>
        </pre>
      );
    case 'quote':
      return (
        <blockquote
          key={block.key}
          {...shared}
          className="text-block text-block-quote"
          data-block="quote"
        >
          {content}
        </blockquote>
      );
    case 'divider':
      return (
        <hr
          key={block.key}
          {...shared}
          className="text-block text-block-divider"
          data-block="divider"
        />
      );
    case 'list_item':
      return (
        <ul
          key={block.key}
          {...shared}
          className="text-block text-block-list"
          data-block="list_item"
        >
          <li>
            {showSourceLines ? <SourceMarker line={block.sourceLine} /> : null}
            {content}
          </li>
        </ul>
      );
    default:
      return (
        <p
          key={block.key}
          {...shared}
          className="text-block text-block-paragraph"
          data-block="paragraph"
        >
          {showSourceLines ? <SourceMarker line={block.sourceLine} /> : null}
          {content}
        </p>
      );
  }
}

/**
 * 安全文本预览（T24）：Markdown/TXT 只渲染白名单块，危险 HTML 一律作为文本显示。
 * 标题导航来自 heading 块，位置来自后端或解析得到的源码行号。
 */
export function TextPreview({
  source = '',
  format,
  blocks,
  showSourceLines = true,
}: TextPreviewProps) {
  const safeBlocks = useMemo(() => {
    if (blocks !== undefined && blocks.length > 0) {
      return toSafeBlocksFromManifest(blocks);
    }
    return parseSafeText(source, format);
  }, [blocks, source, format]);

  const outline = useMemo(() => buildTextOutline(safeBlocks), [safeBlocks]);

  if (safeBlocks.length === 0) {
    return (
      <div className="text-preview text-preview-empty" data-testid="text-preview">
        <p>该文件没有可显示的文本内容。</p>
      </div>
    );
  }

  return (
    <div className="text-preview" data-testid="text-preview">
      {outline.length > 0 ? (
        <nav className="text-preview-outline" aria-label="标题导航">
          <div className="text-preview-outline-title">标题导航</div>
          <ol>
            {outline.map((entry) => (
              <li key={entry.blockKey} className={`outline-level-${entry.level}`}>
                <a href={`#${entry.blockKey}`}>
                  <span className="outline-text">{entry.text === '' ? '（空标题）' : entry.text}</span>
                  <span className="outline-line">L{entry.sourceLine}</span>
                </a>
              </li>
            ))}
          </ol>
        </nav>
      ) : null}
      <div className="text-preview-body" data-format={format}>
        {safeBlocks.map((block) => renderBlock(block, showSourceLines))}
      </div>
    </div>
  );
}
