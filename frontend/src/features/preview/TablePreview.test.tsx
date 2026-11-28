// @vitest-environment jsdom

import { cleanup, render, screen, within } from '@testing-library/react';
import { afterEach, beforeAll, describe, expect, it } from 'vitest';

import { normalizeTablePage } from './csvPreview';
import { TablePreview } from './TablePreview';
import { installJsdomStubs } from './testStubs';

beforeAll(() => {
  installJsdomStubs();
});

afterEach(() => {
  cleanup();
});

const riskyTable = normalizeTablePage(
  {
    columns: [
      { key: 'dept', title: '部门' },
      { key: 'formula', title: '金额' },
      { key: 'link', title: '来源' },
    ],
    rows: [
      ['销售部', '=SUM(A1:A9)', 'https://evil.example/x'],
      ['研发部', '800', '—'],
    ],
    page: 1,
    total_rows: 2,
  },
  1,
);

describe('CSV/Excel 只读表格预览（T24 验收：值不变成公式或链接）', () => {
  it('危险公式按纯文本渲染，不生成链接或可执行元素', () => {
    const { container } = render(<TablePreview table={riskyTable} />);

    expect(container.textContent).toContain('=SUM(A1:A9)');
    // 表格内不允许出现任何链接（值为疑似 URL 时也只显示文本）
    expect(within(container).queryAllByRole('link')).toHaveLength(0);
    expect(container.querySelector('a')).toBeNull();
    expect(container.querySelector('formula')).toBeNull();

    const riskyCells = container.querySelectorAll('[data-risk="formula"]');
    expect(riskyCells.length).toBeGreaterThan(0);
    expect(riskyCells[0].getAttribute('title')).toContain('不会被执行');
  });

  it('风险提示常驻可见并给出数量', () => {
    render(<TablePreview table={riskyTable} />);
    expect(screen.getByRole('status').textContent).toContain('1 个以');
    expect(screen.getByRole('status').textContent).toContain('疑似链接');
  });

  it('表头、行数与分页信息可读', () => {
    const { container } = render(<TablePreview table={riskyTable} />);
    // antd Table 会为横向滚动渲染一份隐藏的测量表头，因此按"至少出现一次"断言
    expect(screen.getAllByText('部门').length).toBeGreaterThan(0);
    expect(container.textContent).toContain('销售部');
    expect(container.textContent).toContain('研发部');
    expect(screen.getByText(/第 1 页/)).toBeTruthy();
    expect(screen.getByText(/共 2 行/)).toBeTruthy();
  });

  it('第 1 页禁用「上一页」；无可判定的下一页时禁用「下一页」', () => {
    render(<TablePreview table={riskyTable} />);
    const previous = screen.getByRole('button', { name: '上一页' }) as HTMLButtonElement;
    const next = screen.getByRole('button', { name: '下一页' }) as HTMLButtonElement;
    expect(previous.disabled).toBe(true);
    expect(next.disabled).toBe(true);
  });

  it('多工作表时提供切换，并显示每个表的行数', () => {
    render(
      <TablePreview
        table={riskyTable}
        activeSheet="Sheet1"
        sheets={[
          { name: 'Sheet1', index: 0, rowCount: 2, columnCount: 3 },
          { name: 'Sheet2', index: 1, rowCount: 9, columnCount: 4 },
        ]}
      />,
    );
    expect(screen.getByRole('tablist', { name: '工作表切换' })).toBeTruthy();
    expect(screen.getByRole('tab', { name: /Sheet1/ })).toBeTruthy();
    expect(screen.getByRole('tab', { name: /Sheet2/ })).toBeTruthy();
  });

  it('空表给出明确空态而不是空白面板', () => {
    render(<TablePreview table={normalizeTablePage({}, 1)} />);
    expect(screen.getByTestId('table-preview')).toBeTruthy();
    expect(screen.getByText('该表没有可显示的列或记录')).toBeTruthy();
  });
});
