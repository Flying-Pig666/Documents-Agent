import { Button, Empty, Table, Tag } from 'antd';
import type { TableColumnsType } from 'antd';
import { useMemo } from 'react';

import {
  formatCellText,
  isTextOnlyCell,
  summarizeTableStatistics,
  summarizeTableRisks,
} from './csvPreview';
import type {
  PreviewSheetSummary,
  PreviewTableCell,
  PreviewTablePage,
} from './previewTypes';

interface TableRow {
  key: string;
  cells: PreviewTableCell[];
}

export interface TablePreviewProps {
  table: PreviewTablePage;
  loading?: boolean;
  /** Excel 多工作表切换 */
  sheets?: PreviewSheetSummary[];
  activeSheet?: string | null;
  onSheetChange?: (sheetName: string) => void;
  onPageChange?: (page: number) => void;
  /** 总页数；未知时只提供「下一页」 */
  pageCount?: number | null;
}

const RISK_TITLE = '该单元格以公式起始字符开头，仅按文本显示，不会被执行';

function statisticNumber(value: number | null): string {
  if (value === null) return '—';
  return new Intl.NumberFormat('zh-CN', {
    maximumFractionDigits: 2,
  }).format(value);
}

/**
 * 只读表格预览（T24 / T41）。
 *
 * Design.md §12.4 要求用 Ant Design Table 的只读封装；
 * Design.md §14.4 要求 CSV/XLSX 值始终作为文本单元格渲染：
 * 因此这里所有单元格都渲染成 `<span>` 文本，绝不出现 `<a>`、`<formula>` 或 HTML。
 */
export function TablePreview({
  table,
  loading = false,
  sheets,
  activeSheet,
  onSheetChange,
  onPageChange,
  pageCount = null,
}: TablePreviewProps) {
  const risks = useMemo(() => summarizeTableRisks(table), [table]);
  const statistics = useMemo(
    () => table.statistics ?? summarizeTableStatistics(table.columns, table.rows, table.totalRows),
    [table],
  );
  const numericColumns = statistics.columns
    .filter((column) => column.numericCount > 0)
    .slice(0, 4);

  const dataSource: TableRow[] = useMemo(
    () =>
      table.rows.map((cells, index) => ({
        key: `row-${table.page}-${index}`,
        cells,
      })),
    [table.rows, table.page],
  );

  const columns: TableColumnsType<TableRow> = useMemo(
    () =>
      table.columns.map((column, columnIndex) => ({
        title: <span className="preview-th">{column.title}</span>,
        key: column.key === '' ? `col-${columnIndex}` : column.key,
        width: 148,
        render: (_value: unknown, row: TableRow) => {
          const cell = row.cells[columnIndex];
          if (cell === undefined) return <span className="preview-cell preview-cell-empty">—</span>;
          const textOnly = isTextOnlyCell(cell);
          return (
            <span
              className={textOnly ? 'preview-cell preview-cell-risky' : 'preview-cell'}
              title={cell.formulaRisk ? RISK_TITLE : formatCellText(cell)}
              data-risk={cell.formulaRisk ? 'formula' : cell.linkRisk ? 'link' : undefined}
            >
              {formatCellText(cell)}
            </span>
          );
        },
      })),
    [table.columns],
  );

  if (table.columns.length === 0) {
    return (
      <div className="table-preview" data-testid="table-preview">
        <Empty
          image={Empty.PRESENTED_IMAGE_SIMPLE}
          description="该表没有可显示的列或记录"
        />
      </div>
    );
  }

  const hasRisk = risks.formulaCells > 0 || risks.linkCells > 0;

  return (
    <div className="table-preview" data-testid="table-preview">
      {sheets !== undefined && sheets.length > 1 ? (
        <div className="table-preview-sheets" role="tablist" aria-label="工作表切换">
          {sheets.map((sheet) => {
            const active = activeSheet === sheet.name;
            return (
              <button
                key={sheet.name}
                type="button"
                role="tab"
                aria-selected={active}
                className={active ? 'sheet-tab active' : 'sheet-tab'}
                onClick={() => onSheetChange?.(sheet.name)}
              >
                {sheet.name}
                <span className="sheet-tab-count">{sheet.rowCount} 行</span>
              </button>
            );
          })}
        </div>
      ) : null}

      {/* 危险公式与疑似链接常驻提示：值可以看，但风险必须持续可见 */}
      {hasRisk ? (
        <div className="table-preview-risk" role="status">
          <Tag color="warning">文本模式</Tag>
          <span>
            本页有 {risks.formulaCells} 个以 <code>= + - @</code> 开头的单元格
            {risks.linkCells > 0 ? `、${risks.linkCells} 个疑似链接` : ''}
            ，全部按纯文本显示，不会被执行或打开。
          </span>
        </div>
      ) : null}

      <section className="table-preview-stats" aria-label="表格统计摘要">
        <div className="table-preview-stat-summary">
          <span>{statistics.rowCount} 行</span>
          <span>{statistics.columnCount} 列</span>
          <span>已填 {statistics.filledCellCount}</span>
          <span>缺失 {statistics.emptyCellCount}</span>
        </div>
        {numericColumns.length > 0 ? (
          <div className="table-preview-stat-columns">
            {numericColumns.map((column) => (
              <span key={column.key} className="table-preview-stat-column">
                <strong>{column.title}</strong>
                合计 {statisticNumber(column.sum)}
                {' · '}均值 {statisticNumber(column.average)}
                {column.min === null || column.max === null
                  ? ''
                  : ` · 范围 ${statisticNumber(column.min)}–${statisticNumber(column.max)}`}
              </span>
            ))}
          </div>
        ) : null}
      </section>

      <div className="table-preview-grid">
        <Table<TableRow>
          size="small"
          bordered
          loading={loading}
          columns={columns}
          dataSource={dataSource}
          pagination={false}
          scroll={{ x: 'max-content' }}
          rowClassName={() => 'preview-row'}
          locale={{ emptyText: '该页没有记录' }}
        />
      </div>

      <div className="table-preview-pager">
        <span className="table-preview-count">
          {table.sheetName === null ? '' : `${table.sheetName} · `}
          第 {table.page} 页
          {table.totalRows === null ? '' : ` · 共 ${table.totalRows} 行`}
          {table.rows.length === 0 ? '' : ` · 本页 ${table.rows.length} 行`}
        </span>
        <span className="table-preview-pager-actions">
          <Button
            size="small"
            disabled={loading || table.page <= 1}
            onClick={() => onPageChange?.(Math.max(1, table.page - 1))}
          >
            上一页
          </Button>
          <Button
            size="small"
            disabled={
              loading ||
              (table.nextCursor === null &&
                (pageCount === null || table.page >= pageCount))
            }
            onClick={() => onPageChange?.(table.page + 1)}
          >
            下一页
          </Button>
        </span>
      </div>
      {table.headerTruncated ? (
        <p className="table-preview-note">表头或列数已按展示上限截断，完整数据请下载文件查看。</p>
      ) : null}
    </div>
  );
}
