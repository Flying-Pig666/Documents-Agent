/**
 * 表格预览模型与单元格风险判定（T24 / T41）。
 *
 * Design.md §6.12 第 7 条：CSV 返回表头和记录分页，危险公式只作为文本展示；
 * Design.md §14.4：CSV/XLSX 值始终作为文本单元格渲染，
 * 不把不可信值变成可点击公式、链接或 HTML。
 *
 * 因此这里只做「判定 + 归一化」，不解析 CSV 原文
 * （方言/编码解析属于 BE4 的 T20/T38，前端不写第二套）。
 */

import type {
  PreviewColumnStatistics,
  PreviewTableColumn,
  PreviewTableCell,
  PreviewTablePage,
  PreviewTableStatistics,
  TableCellType,
} from './previewTypes';

/** Excel/CSV 公式注入的起始字符（含控制字符变体）。 */
export const FORMULA_PREFIXES = ['=', '+', '-', '@', '\t', '\r'] as const;

const FORMULA_PATTERN = /^[=+\-@\t\r]/;
const LINK_PATTERN =
  /^(?:https?:\/\/|ftp:\/\/|file:\/\/|www\.|\\\\|\/\/)/i;
const BOOLEAN_PATTERN = /^(?:true|false|yes|no|是|否)$/i;
const DATE_PATTERN =
  /^\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:[ T]\d{1,2}:\d{2}(?::\d{2})?)?$/;

export function isFormulaRisk(value: string): boolean {
  const candidate = value.replace(/^[\s\u00a0\u200b]*/, '');
  return FORMULA_PATTERN.test(candidate) || FORMULA_PATTERN.test(value);
}

export function isLinkRisk(value: string): boolean {
  return LINK_PATTERN.test(value.trim());
}

/** 单列类型推断：任一非空值不匹配即降级为 text。 */
export function inferCellType(value: string): TableCellType {
  const trimmed = value.trim();
  if (trimmed === '') return 'empty';
  if (BOOLEAN_PATTERN.test(trimmed)) return 'boolean';
  if (DATE_PATTERN.test(trimmed)) return 'date';
  if (Number.isFinite(Number(trimmed.replace(/,/g, '')))) return 'number';
  return 'text';
}

export function classifyCell(raw: unknown): PreviewTableCell {
  const text = typeof raw === 'string' ? raw : raw === null || raw === undefined ? '' : String(raw);
  return {
    text,
    type: inferCellType(text),
    formulaRisk: isFormulaRisk(text),
    linkRisk: isLinkRisk(text),
  };
}

/** 需要恒定为文本渲染的单元格（危险公式或疑似链接）。 */
export function isTextOnlyCell(cell: PreviewTableCell): boolean {
  return cell.formulaRisk || cell.linkRisk;
}

function toRecord(value: unknown): Record<string, unknown> {
  return typeof value === 'object' && value !== null
    ? (value as Record<string, unknown>)
    : {};
}

function toStringOr(value: unknown, fallback: string): string {
  return typeof value === 'string' ? value : fallback;
}

function toNumberOrNull(value: unknown): number | null {
  const parsed = typeof value === 'number' ? value : Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function normalizeColumn(raw: unknown, index: number): PreviewTableColumn {
  const record = toRecord(raw);
  const title = toStringOr(record['title'], toStringOr(record['name'], `列 ${index + 1}`));
  // 列类型默认 text，随后由 refineColumnTypes 按整列取值重新推断
  return {
    key: toStringOr(record['key'], `col-${index}`),
    title,
    type: 'text',
  };
}

/** 列类型按整列取值重新推断，后端给出的列类型只作为兜底。 */
function refineColumnTypes(
  columns: PreviewTableColumn[],
  rows: PreviewTableCell[][],
): PreviewTableColumn[] {
  return columns.map((column, columnIndex) => {
    const types = new Set<TableCellType>();
    rows.forEach((row) => {
      const cell = row[columnIndex];
      if (cell !== undefined && cell.type !== 'empty') types.add(cell.type);
    });
    const type: TableCellType =
      types.size === 1 ? ([...types][0] ?? 'text') : types.size === 0 ? 'empty' : 'text';
    return { ...column, type };
  });
}

function numericValue(value: string): number | null {
  const parsed = Number(value.trim().replace(/,/g, ''));
  return Number.isFinite(parsed) ? parsed : null;
}

export function summarizeTableStatistics(
  columns: PreviewTableColumn[],
  rows: PreviewTableCell[][],
  totalRows: number | null = null,
): PreviewTableStatistics {
  const columnStats: PreviewColumnStatistics[] = columns.map((column, index) => {
    const values = rows
      .map((row) => row[index]?.text ?? '')
      .filter((value) => value.trim() !== '');
    const numbers = values
      .map(numericValue)
      .filter((value): value is number => value !== null);
    const type: TableCellType =
      values.length > 0 && numbers.length === values.length ? 'number' : column.type;
    const missingCount = rows.filter((row) => (row[index]?.text ?? '').trim() === '').length;
    return {
      key: column.key,
      title: column.title,
      type,
      nonEmptyCount: values.length,
      missingCount,
      numericCount: numbers.length,
      min: numbers.length === 0 ? null : Math.min(...numbers),
      max: numbers.length === 0 ? null : Math.max(...numbers),
      sum: numbers.length === 0 ? null : numbers.reduce((sum, value) => sum + value, 0),
      average:
        numbers.length === 0
          ? null
          : numbers.reduce((sum, value) => sum + value, 0) / numbers.length,
    };
  });
  const emptyCellCount = columnStats.reduce((sum, column) => sum + column.missingCount, 0);
  const cellCount = rows.length * columns.length;
  return {
    rowCount: totalRows ?? rows.length,
    columnCount: columns.length,
    filledCellCount: cellCount - emptyCellCount,
    emptyCellCount,
    numericCellCount: columnStats.reduce((sum, column) => sum + column.numericCount, 0),
    columns: columnStats,
  };
}

function normalizeStatistics(
  raw: unknown,
  columns: PreviewTableColumn[],
  rows: PreviewTableCell[][],
  totalRows: number | null,
): PreviewTableStatistics | null {
  const record = toRecord(raw);
  if (Object.keys(record).length === 0) {
    return summarizeTableStatistics(columns, rows, totalRows);
  }
  const rawColumns = Array.isArray(record['columns']) ? record['columns'] : [];
  const normalizedColumns = columns.map((column, index) => {
    const matched = rawColumns
      .map(toRecord)
      .find((item) => item['key'] === column.key || item['title'] === column.title)
      ?? toRecord(rawColumns[index]);
    return {
      key: toStringOr(matched['key'], column.key),
      title: toStringOr(matched['title'], column.title),
      type: toStringOr(matched['type'], column.type) as TableCellType,
      nonEmptyCount:
        toNumberOrNull(matched['non_empty_count'])
        ?? toNumberOrNull(matched['nonEmptyCount'])
        ?? columnFallback(rows, index, false),
      missingCount:
        toNumberOrNull(matched['missing_count'])
        ?? toNumberOrNull(matched['missingCount'])
        ?? columnFallback(rows, index, true),
      numericCount:
        toNumberOrNull(matched['numeric_count'])
        ?? toNumberOrNull(matched['numericCount'])
        ?? 0,
      min: toNumberOrNull(matched['min']),
      max: toNumberOrNull(matched['max']),
      sum: toNumberOrNull(matched['sum']),
      average:
        toNumberOrNull(matched['average'])
        ?? toNumberOrNull(matched['mean']),
    };
  });
  return {
    rowCount:
      toNumberOrNull(record['row_count'])
      ?? toNumberOrNull(record['rowCount'])
      ?? totalRows
      ?? rows.length,
    columnCount:
      toNumberOrNull(record['column_count'])
      ?? toNumberOrNull(record['columnCount'])
      ?? columns.length,
    filledCellCount:
      toNumberOrNull(record['filled_cell_count'])
      ?? toNumberOrNull(record['filledCellCount'])
      ?? 0,
    emptyCellCount:
      toNumberOrNull(record['empty_cell_count'])
      ?? toNumberOrNull(record['emptyCellCount'])
      ?? 0,
    numericCellCount:
      toNumberOrNull(record['numeric_cell_count'])
      ?? toNumberOrNull(record['numericCellCount'])
      ?? 0,
    columns: normalizedColumns,
  };
}

function columnFallback(
  rows: PreviewTableCell[][],
  index: number,
  missing: boolean,
): number {
  return rows.filter((row) => ((row[index]?.text ?? '').trim() === '') === missing).length;
}

/** 把后端表格分页归一化成只读表格模型；垃圾数据不会抛错，只会得到空表。 */
export function normalizeTablePage(
  raw: unknown,
  fallbackPage = 1,
): PreviewTablePage {
  const record = toRecord(raw);
  const rawColumns = Array.isArray(record['columns']) ? record['columns'] : [];
  const rawRows = Array.isArray(record['rows']) ? record['rows'] : [];

  const rows: PreviewTableCell[][] = rawRows.map((row) =>
    Array.isArray(row) ? row.map((cell) => classifyCell(cell)) : [classifyCell(row)],
  );

  let columns: PreviewTableColumn[] =
    rawColumns.length > 0
      ? rawColumns.map((column, index) => normalizeColumn(column, index))
      : (rows[0] ?? []).map((_, index) => ({
          key: `col-${index}`,
          title: `列 ${index + 1}`,
          type: 'text' as TableCellType,
        }));

  columns = refineColumnTypes(columns, rows);

  const page = toNumberOrNull(record['page']) ?? fallbackPage;
  const pageSize = toNumberOrNull(record['page_size']) ?? toNumberOrNull(record['pageSize']) ?? rows.length;
  const totalRows = toNumberOrNull(record['total_rows']) ?? toNumberOrNull(record['totalRows']);

  return {
    columns,
    rows,
    page: page >= 1 ? Math.trunc(page) : 1,
    pageSize: pageSize > 0 ? Math.trunc(pageSize) : rows.length,
    totalRows,
    nextCursor:
      typeof record['next_cursor'] === 'string'
        ? record['next_cursor']
        : typeof record['nextCursor'] === 'string'
          ? record['nextCursor']
          : null,
    sheetName:
      typeof record['sheet_name'] === 'string'
        ? record['sheet_name']
        : typeof record['sheetName'] === 'string'
          ? record['sheetName']
          : null,
    headerTruncated: record['header_truncated'] === true,
    statistics: normalizeStatistics(record['statistics'], columns, rows, totalRows),
  };
}

export interface TableRiskSummary {
  formulaCells: number;
  linkCells: number;
  totalCells: number;
}

/** 风险统计用于常驻警告条：危险值允许查看，但必须让用户持续可见。 */
export function summarizeTableRisks(page: PreviewTablePage): TableRiskSummary {
  let formulaCells = 0;
  let linkCells = 0;
  page.rows.forEach((row) => {
    row.forEach((cell) => {
      if (cell.formulaRisk) formulaCells += 1;
      if (cell.linkRisk) linkCells += 1;
    });
  });
  return {
    formulaCells,
    linkCells,
    totalCells: page.rows.reduce((sum, row) => sum + row.length, 0),
  };
}

/** 表头/单元格显示文本：折叠换行，保留原始字符（不转义、不裁剪成链接）。 */
export function formatCellText(cell: PreviewTableCell, maxLength = 2000): string {
  const single = cell.text.replace(/\r\n?/g, '\n');
  if (single.length <= maxLength) return single;
  return `${single.slice(0, maxLength)}…`;
}
