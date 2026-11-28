// @vitest-environment jsdom

import { cleanup, render, screen } from '@testing-library/react';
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

describe('table statistics summary', () => {
  it('renders row, column, missing-value and numeric statistics', () => {
    const table = normalizeTablePage(
      {
        columns: [
          { key: 'name', title: '名称' },
          { key: 'amount', title: '金额' },
        ],
        rows: [
          ['A', '10'],
          ['B', '20'],
          ['C', ''],
        ],
        page: 1,
        total_rows: 3,
      },
      1,
    );

    render(<TablePreview table={table} />);

    const stats = screen.getByLabelText('表格统计摘要');
    expect(stats.textContent).toContain('3 行');
    expect(stats.textContent).toContain('2 列');
    expect(stats.textContent).toContain('缺失 1');
    expect(stats.textContent).toContain('金额');
    expect(stats.textContent).toContain('合计 30');
    expect(stats.textContent).toContain('均值 15');
  });
});
