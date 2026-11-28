// @vitest-environment jsdom

import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';

import { TextPreview } from './TextPreview';

afterEach(() => {
  cleanup();
});

describe('安全文本预览（T24 验收：MD/HTML 白名单清洗）', () => {
  it('不渲染任何 HTML 元素，危险标记作为文本显示', () => {
    const { container } = render(
      <TextPreview
        format="md"
        source={'# 标题\n\n<script>alert("xss")</script>\n\n<img src=x onerror="alert(1)">\n\n<iframe src="https://evil.example"></iframe>'}
      />,
    );

    expect(container.querySelectorAll('script')).toHaveLength(0);
    expect(container.querySelectorAll('img')).toHaveLength(0);
    expect(container.querySelectorAll('iframe')).toHaveLength(0);
    // 危险属性只以文本形式存在，DOM 上不存在任何 onerror 属性
    expect(container.querySelector('[onerror]')).toBeNull();
    expect(container.textContent).toContain('<script>alert("xss")</script>');
    expect(container.textContent).toContain('onerror="alert(1)"');
  });

  it('Markdown 图片语法不产生 <img>，只显示省略提示', () => {
    const { container } = render(
      <TextPreview format="md" source={'正文 ![外部图](https://evil.example/a.png) 结束'} />,
    );
    expect(container.querySelectorAll('img')).toHaveLength(0);
    expect(container.textContent).toContain('已省略外部图片');
  });

  it('只把 http/https 链接渲染成 <a>，且带 noopener', () => {
    const { container } = render(
      <TextPreview
        format="md"
        source={'[安全链接](https://example.com/a) 和 [危险链接](javascript:alert(1))'}
      />,
    );
    const anchors = Array.from(container.querySelectorAll('a'));
    expect(anchors).toHaveLength(1);
    expect(anchors[0].getAttribute('href')).toBe('https://example.com/a');
    expect(anchors[0].getAttribute('rel')).toContain('noopener');
    expect(container.querySelector('a[href^="javascript"]')).toBeNull();
    expect(container.textContent).toContain('链接已禁用');
  });

  it('渲染标题层级、源码行号与标题导航', () => {
    render(<TextPreview format="md" source={'# 一级标题\n\n正文\n\n## 二级标题'} />);
    expect(screen.getByRole('heading', { name: /一级标题/ })).toBeTruthy();
    expect(screen.getByRole('navigation', { name: '标题导航' })).toBeTruthy();
    expect(screen.getAllByLabelText(/源码第 \d+ 行/).length).toBeGreaterThan(0);
  });

  it('纯文本模式不解释 Markdown 语法', () => {
    const { container } = render(<TextPreview format="txt" source={'# 不是标题'} />);
    expect(container.querySelectorAll('h1, h2, h3, h4, h5, h6')).toHaveLength(0);
    expect(container.textContent).toContain('# 不是标题');
  });

  it('使用后端结构化块时同样按文本渲染', () => {
    const { container } = render(
      <TextPreview
        format="md"
        blocks={[
          {
            blockId: 'b1',
            kind: 'paragraph',
            level: null,
            text: '<b>加粗</b><script>alert(1)</script>',
            sourceLine: 3,
          },
        ]}
      />,
    );
    expect(container.querySelectorAll('script')).toHaveLength(0);
    expect(container.querySelectorAll('b')).toHaveLength(0);
    expect(container.textContent).toContain('<b>加粗</b>');
  });

  it('空内容给出明确的空态', () => {
    render(<TextPreview format="md" source={'   \n\n  '} />);
    expect(screen.getByTestId('text-preview')).toBeTruthy();
    expect(screen.getByText('该文件没有可显示的文本内容。')).toBeTruthy();
  });
});
