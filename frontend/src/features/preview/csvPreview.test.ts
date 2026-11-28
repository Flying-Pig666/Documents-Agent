import { describe, expect, it } from 'vitest';

import {
  classifyCell,
  formatCellText,
  inferCellType,
  isFormulaRisk,
  isLinkRisk,
  isTextOnlyCell,
  normalizeTablePage,
  summarizeTableRisks,
} from './csvPreview';

describe('CSV/表格单元格风险判定（T24：公式注入防护）', () => {
  it('把 =、+、-、@ 以及制表符/回车起始的值判为公式风险', () => {
    ['=SUM(A1:A2)', '+1+1', '-2+3', '@SUM(1)', '\t=cmd', '\r=cmd'].forEach((value) => {
      expect(isFormulaRisk(value)).toBe(true);
    });
    // 前面有空格也要拦住（表格软件会忽略前导空白）
    expect(isFormulaRisk('   =1+1')).toBe(true);
  });

  it('普通文本不会被误判为公式风险', () => {
    ['销售额', '1,234.50', '2026-11-15', '备注：已完成', ''].forEach((value) => {
      expect(isFormulaRisk(value)).toBe(false);
    });
  });

  it('识别疑似外部链接但不把它变成可点击链接', () => {
    ['https://evil.example/x', 'www.example.com', '\\\\server\\share', '//host/path'].forEach(
      (value) => {
        expect(isLinkRisk(value)).toBe(true);
      },
    );
    expect(isLinkRisk('报告.docx')).toBe(false);

    const cell = classifyCell('https://evil.example/x');
    expect(isTextOnlyCell(cell)).toBe(true);
  });

  it('推断列类型：数字、日期、布尔、文本、空值', () => {
    expect(inferCellType('42')).toBe('number');
    expect(inferCellType('1,234.5')).toBe('number');
    expect(inferCellType('2026-11-15')).toBe('date');
    expect(inferCellType('true')).toBe('boolean');
    expect(inferCellType('是')).toBe('boolean');
    expect(inferCellType('销售部')).toBe('text');
    expect(inferCellType('   ')).toBe('empty');
  });
});

describe('表格分页归一化', () => {
  const raw = {
    columns: [{ key: 'a', title: '部门' }, { key: 'b', title: '金额' }],
    rows: [
      ['销售部', '1200'],
      ['研发部', '800'],
    ],
    page: 2,
    page_size: 2,
    total_rows: 10,
    next_cursor: 'c-3',
    sheet_name: 'Sheet1',
  };

  it('归一化列、行、分页与工作表信息', () => {
    const page = normalizeTablePage(raw, 1);
    expect(page.columns.map((column) => column.title)).toEqual(['部门', '金额']);
    expect(page.columns[0].type).toBe('text');
    expect(page.columns[1].type).toBe('number');
    expect(page.rows).toHaveLength(2);
    expect(page.page).toBe(2);
    expect(page.pageSize).toBe(2);
    expect(page.totalRows).toBe(10);
    expect(page.nextCursor).toBe('c-3');
    expect(page.sheetName).toBe('Sheet1');
  });

  it('风险单元格仍然保留原文，只是被标记', () => {
    const page = normalizeTablePage(
      { columns: [{ title: '公式' }], rows: [['=1+1'], ['https://x.example']] },
      1,
    );
    expect(page.rows[0][0].text).toBe('=1+1');
    expect(page.rows[0][0].formulaRisk).toBe(true);
    expect(page.rows[1][0].linkRisk).toBe(true);

    const risks = summarizeTableRisks(page);
    expect(risks).toEqual({ formulaCells: 1, linkCells: 1, totalCells: 2 });
  });

  it('垃圾数据不会抛错，只得到空表', () => {
    expect(() => normalizeTablePage(null, 1)).not.toThrow();
    const empty = normalizeTablePage({ rows: 'not-an-array' }, 1);
    expect(empty.columns).toEqual([]);
    expect(empty.rows).toEqual([]);
    expect(empty.page).toBe(1);
  });

  it('超长单元格按上限截断显示，不破坏表格布局', () => {
    const cell = classifyCell('x'.repeat(4000));
    expect(formatCellText(cell, 100).length).toBe(101);
    expect(formatCellText(classifyCell('短文本'), 100)).toBe('短文本');
  });
});
