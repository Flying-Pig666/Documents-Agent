/**
 * 预览契约类型（Design.md §6.12 预览、§9.8 预览与下载响应）。
 *
 * 契约状态：`GET /artifacts/{artifact_id}/preview` 与
 * `GET /artifacts/{artifact_id}/preview/pages/{page}` 由 BE3 在 T40 交付，
 * 目前 `backend/openapi.json` 还没有这两个端点，所以这里按设计文档声明形状，
 * 并在 `previewApi.ts` 中做防御式归一化。
 *
 * 待 T40 合并后：重新生成 `schema.d.ts`，用生成类型替换本文件的 DTO 部分，
 * 只保留前端辅助类型（不要出现第二套枚举来源）。
 */

export const PREVIEW_KINDS = ['pages', 'table', 'text', 'image'] as const;
export type PreviewKind = (typeof PREVIEW_KINDS)[number];

export type WarningSeverity = 'info' | 'warning' | 'error';

export interface PreviewWarning {
  code: string;
  message: string;
  severity: WarningSeverity;
}

export interface PreviewPageEntry {
  /** 1 起始页码 */
  page: number;
  label: string;
  /** 服务端下发的缩略图 URL，缓存键含产物哈希；前端不得自行拼接 */
  thumbnailUrl: string;
  width: number | null;
  height: number | null;
}

export interface PreviewSheetSummary {
  name: string;
  index: number;
  rowCount: number;
  columnCount: number;
}

export type TextBlockKind =
  | 'heading'
  | 'paragraph'
  | 'list_item'
  | 'code'
  | 'quote'
  | 'divider';

export interface PreviewTextBlock {
  blockId: string;
  kind: TextBlockKind;
  level: number | null;
  /** 服务端清洗后的纯文本；前端始终按文本节点渲染，不再解析 HTML */
  text: string;
  /** 源码行号，用于「源码位置」展示 */
  sourceLine: number;
}

export type TableCellType = 'text' | 'number' | 'date' | 'boolean' | 'empty';

export interface PreviewTableCell {
  text: string;
  type: TableCellType;
  /** 服务端标记的危险公式/外部链接；前端还会自行复核一次 */
  formulaRisk: boolean;
  linkRisk: boolean;
}

export interface PreviewTableColumn {
  key: string;
  title: string;
  type: TableCellType;
}

export interface PreviewTablePage {
  columns: PreviewTableColumn[];
  rows: PreviewTableCell[][];
  page: number;
  pageSize: number;
  totalRows: number | null;
  nextCursor: string | null;
  sheetName: string | null;
  headerTruncated: boolean;
}

export interface PreviewOcrRegion {
  text: string;
  confidence: number;
  /** 归一化坐标 0..1，前端按容器尺寸换算，避免依赖原图像素 */
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface PreviewImageMeta {
  thumbnailUrl: string;
  largeUrl: string | null;
  logicalWidth: number;
  logicalHeight: number;
  sourceWidth: number | null;
  sourceHeight: number | null;
  orientation: number | null;
  colorMode: string | null;
  hasAlpha: boolean | null;
  ocrRegions: PreviewOcrRegion[];
}

export interface PreviewConversionNote {
  sourceFormat: string;
  targetFormat: string;
  fidelity: string | null;
  losses: string[];
}

export interface PreviewManifest {
  artifactId: string;
  kind: PreviewKind;
  /** 预览必须绑定产物哈希，避免展示旧预览（Design.md §6.11 第 7 条） */
  contentSha256: string;
  pageCount: number | null;
  pages: PreviewPageEntry[];
  sheets: PreviewSheetSummary[];
  textBlocks: PreviewTextBlock[];
  table: PreviewTablePage | null;
  image: PreviewImageMeta | null;
  warnings: PreviewWarning[];
  conversion: PreviewConversionNote | null;
}

export type PreviewFailureReason =
  | 'invalid_artifact_id'
  | 'not_available'
  | 'forbidden'
  | 'deleted'
  | 'malformed'
  | 'network'
  | 'server';

export interface PreviewFailure {
  reason: PreviewFailureReason;
  /** 稳定、可读的用户提示（不泄露路径与正文） */
  message: string;
  /** 可执行的下一步建议 */
  suggestion: string;
  code: string | null;
  requestId: string | null;
}
