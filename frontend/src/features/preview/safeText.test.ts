import { describe, expect, it } from 'vitest';

import { parseInline, parseSafeText, buildTextOutline, sanitizeHref } from './safeText';

describe('安全文本解析（T24：Markdown 白名单清洗）', () => {
  it('标题、段落、列表、引用、代码块都解析成块并保留源码行号', () => {
    const source = [
      '# 季度报告',
      '',
      '正文第一段。',
      '仍然是第一段。',
      '',
      '- 列表项一',
      '1. 列表项二',
      '',
      '> 引用内容',
      '',
      '```',
      'const a = 1;',
      '```',
    ].join('\n');

    const blocks = parseSafeText(source, 'md');
    expect(blocks.map((block) => block.kind)).toEqual([
      'heading',
      'paragraph',
      'list_item',
      'list_item',
      'quote',
      'code',
    ]);
    expect(blocks[0].level).toBe(1);
    expect(blocks[0].sourceLine).toBe(1);
    expect(blocks[1].raw).toBe('正文第一段。\n仍然是第一段。');
    expect(blocks[1].sourceLine).toBe(3);
    expect(blocks[2].sourceLine).toBe(6);
    expect(blocks[3].sourceLine).toBe(7);
    expect(blocks[5].raw).toBe('const a = 1;');
  });

  it('HTML 标签原样作为文本，不产生任何标记结构', () => {
    const blocks = parseSafeText(
      '<script>alert("xss")</script>\n\n<img src=x onerror="alert(1)">',
      'md',
    );
    const text = blocks.map((block) => block.raw).join('\n');
    expect(text).toContain('<script>alert("xss")</script>');
    expect(text).toContain('onerror');
    // 行内解析只输出 text 段，永远不会产出 html/image 段
    const kinds = blocks.flatMap((block) => block.segments.map((segment) => segment.kind));
    expect(kinds.every((kind) => kind === 'text')).toBe(true);
  });

  it('图片语法不会渲染成图片，只留下省略提示', () => {
    const segments = parseInline('前 ![图表](https://evil.example/x.png) 后');
    expect(segments.some((segment) => segment.text.includes('已省略外部图片'))).toBe(true);
    expect(segments.some((segment) => segment.text.includes('evil.example'))).toBe(false);
  });

  it('只放行 http/https 链接，其它协议降级为文本', () => {
    expect(sanitizeHref('https://example.com/a')).toBe('https://example.com/a');
    // 归一化会补上末尾斜杠，这是 URL 规范行为，不影响安全判定
    expect(sanitizeHref('http://example.com')).toBe('http://example.com/');
    expect(sanitizeHref('javascript:alert(1)')).toBeNull();
    expect(sanitizeHref('data:text/html;base64,PHNjcmlwdD4=')).toBeNull();
    expect(sanitizeHref('file:///C:/secret.txt')).toBeNull();
    expect(sanitizeHref('/relative/path')).toBeNull();

    const segments = parseInline('[点我](javascript:alert(1))');
    expect(segments.every((segment) => segment.kind !== 'link')).toBe(true);
    expect(segments.map((segment) => segment.text).join('')).toContain('链接已禁用');
  });

  it('纯文本模式不做 Markdown 解释', () => {
    const blocks = parseSafeText('# 这是标题\n- 这是列表', 'txt');
    expect(blocks).toHaveLength(1);
    expect(blocks[0].kind).toBe('paragraph');
    expect(blocks[0].raw).toBe('# 这是标题\n- 这是列表');
  });

  it('标题导航按层级和行号输出', () => {
    const blocks = parseSafeText('# 一级\n\n## 二级\n\n正文', 'md');
    const outline = buildTextOutline(blocks);
    expect(outline.map((entry) => [entry.level, entry.text, entry.sourceLine])).toEqual([
      [1, '一级', 1],
      [2, '二级', 3],
    ]);
  });

  it('解析未闭合标记时不抛错，按文本处理', () => {
    expect(() => parseSafeText('**未闭合 和 `未闭合', 'md')).not.toThrow();
    const blocks = parseSafeText('**未闭合', 'md');
    expect(blocks[0].segments.map((segment) => segment.text).join('')).toBe('**未闭合');
  });
});
