/**
 * 预览接口客户端（Design.md §9.8）。
 *
 * 两个预览端点已写入生成契约；本模块仍保留「请求合法、失败可见」的前端边界，
 * 避免历史缓存或异常响应让右栏白屏。
 *
 * 硬约束：
 * - 只接受 UUID（T24 验收）；非 UUID 直接本地拒绝，不发请求；
 * - URL 只能由本模块的 `ARTIFACT_ROUTES` 生成，不使用文件名、路径或哈希拼地址（tasks.md §2.2）；
 * - 后端返回的结构一律先归一化，前端不信任任何字段形状。
 */

import { ARTIFACT_ROUTES } from './artifactRoutes';
import { normalizeTablePage } from './csvPreview';
import { isUuid } from './ids';
import type {
  PreviewConversionNote,
  PreviewFailure,
  PreviewImageMeta,
  PreviewKind,
  PreviewManifest,
  PreviewOcrRegion,
  PreviewPageEntry,
  PreviewSheetSummary,
  PreviewTablePage,
  PreviewTextBlock,
  PreviewWarning,
  TextBlockKind,
  WarningSeverity,
} from './previewTypes';

export class PreviewRequestError extends Error {
  readonly failure: PreviewFailure;

  constructor(failure: PreviewFailure) {
    super(failure.message);
    this.name = 'PreviewRequestError';
    this.failure = failure;
  }
}

const TEXT_BLOCK_KINDS: readonly TextBlockKind[] = [
  'heading',
  'paragraph',
  'list_item',
  'code',
  'quote',
  'divider',
];
const PREVIEW_KIND_VALUES: readonly PreviewKind[] = ['pages', 'table', 'text', 'image'];
const SEVERITY_VALUES: readonly WarningSeverity[] = ['info', 'warning', 'error'];

function recordOf(value: unknown): Record<string, unknown> {
  return typeof value === 'object' && value !== null
    ? (value as Record<string, unknown>)
    : {};
}

function stringOf(value: unknown, fallback = ''): string {
  return typeof value === 'string' ? value : fallback;
}

function numberOf(value: unknown): number | null {
  if (typeof value === 'number' && Number.isFinite(value)) return value;
  if (typeof value === 'string' && value.trim() !== '') {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }
  return null;
}

function booleanOf(value: unknown): boolean | null {
  return typeof value === 'boolean' ? value : null;
}

function arrayOf(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

function normalizePageEntry(raw: unknown, index: number): PreviewPageEntry {
  const record = recordOf(raw);
  const page = numberOf(record['page']) ?? index + 1;
  return {
    page: page >= 1 ? Math.trunc(page) : index + 1,
    label: stringOf(record['label'], `第 ${index + 1} 页`),
    // 只接受服务端下发的相对 URL；空串表示暂无缩略图
    thumbnailUrl: stringOf(record['thumbnail_url'], stringOf(record['thumbnailUrl'])),
    width: numberOf(record['width']),
    height: numberOf(record['height']),
  };
}

function normalizeSheet(raw: unknown, index: number): PreviewSheetSummary {
  const record = recordOf(raw);
  return {
    name: stringOf(record['name'], `工作表 ${index + 1}`),
    index: numberOf(record['index']) ?? index,
    rowCount: numberOf(record['row_count']) ?? numberOf(record['rowCount']) ?? 0,
    columnCount: numberOf(record['column_count']) ?? numberOf(record['columnCount']) ?? 0,
  };
}

function normalizeTextBlock(raw: unknown, index: number): PreviewTextBlock {
  const record = recordOf(raw);
  const kindValue = stringOf(record['kind'], 'paragraph') as TextBlockKind;
  const kind = TEXT_BLOCK_KINDS.includes(kindValue) ? kindValue : 'paragraph';
  return {
    blockId: stringOf(record['block_id'], stringOf(record['blockId'], `block-${index}`)),
    kind,
    level: numberOf(record['level']),
    text: stringOf(record['text']),
    sourceLine: numberOf(record['source_line']) ?? numberOf(record['sourceLine']) ?? index + 1,
  };
}

function normalizeWarning(raw: unknown, index: number): PreviewWarning {
  const record = recordOf(raw);
  const severityValue = stringOf(record['severity'], 'warning') as WarningSeverity;
  return {
    code: stringOf(record['code'], `PREVIEW_WARNING_${index}`),
    message: stringOf(record['message'], '预览存在未说明的风险'),
    severity: SEVERITY_VALUES.includes(severityValue) ? severityValue : 'warning',
  };
}

function normalizeOcrRegion(raw: unknown, index: number): PreviewOcrRegion {
  const record = recordOf(raw);
  const clamp = (value: number | null): number =>
    value === null ? 0 : Math.min(1, Math.max(0, value));
  return {
    text: stringOf(record['text'], `区域 ${index + 1}`),
    confidence: Math.min(1, Math.max(0, numberOf(record['confidence']) ?? 0)),
    x: clamp(numberOf(record['x'])),
    y: clamp(numberOf(record['y'])),
    width: clamp(numberOf(record['width'])),
    height: clamp(numberOf(record['height'])),
  };
}

function normalizeImage(raw: unknown): PreviewImageMeta | null {
  if (raw === null || raw === undefined) return null;
  const record = recordOf(raw);
  const width = numberOf(record['logical_width']) ?? numberOf(record['logicalWidth']) ?? 0;
  const height = numberOf(record['logical_height']) ?? numberOf(record['logicalHeight']) ?? 0;
  return {
    thumbnailUrl: stringOf(record['thumbnail_url'], stringOf(record['thumbnailUrl'])),
    largeUrl: stringOf(record['large_url'], stringOf(record['largeUrl'])) || null,
    logicalWidth: width,
    logicalHeight: height,
    sourceWidth: numberOf(record['source_width']),
    sourceHeight: numberOf(record['source_height']),
    orientation: numberOf(record['orientation']),
    colorMode: stringOf(record['color_mode']) || null,
    hasAlpha: booleanOf(record['has_alpha']),
    ocrRegions: arrayOf(record['ocr_regions']).map(normalizeOcrRegion),
  };
}

function normalizeConversion(raw: unknown): PreviewConversionNote | null {
  if (raw === null || raw === undefined) return null;
  const record = recordOf(raw);
  const sourceFormat = stringOf(record['source_format'], stringOf(record['sourceFormat']));
  const targetFormat = stringOf(record['target_format'], stringOf(record['targetFormat']));
  if (sourceFormat === '' && targetFormat === '') return null;
  return {
    sourceFormat,
    targetFormat,
    fidelity: stringOf(record['fidelity']) || null,
    losses: arrayOf(record['losses'])
      .map((loss) => (typeof loss === 'string' ? loss : ''))
      .filter((loss) => loss !== ''),
  };
}

/** 防御式归一化：任何形状异常都退化成可渲染的空预览，而不是让右栏白屏。 */
export function normalizeManifest(raw: unknown, artifactId: string): PreviewManifest {
  const record = recordOf(raw);
  const kindValue = stringOf(record['kind'], 'pages') as PreviewKind;
  const kind = PREVIEW_KIND_VALUES.includes(kindValue) ? kindValue : 'pages';
  const pages = arrayOf(record['pages']).map(normalizePageEntry);
  const table = record['table'] === null || record['table'] === undefined
    ? null
    : normalizeTablePage(record['table'], 1);

  return {
    artifactId: stringOf(record['artifact_id'], stringOf(record['artifactId'], artifactId)),
    kind,
    contentSha256: stringOf(record['content_sha256'], stringOf(record['contentSha256'])),
    pageCount: numberOf(record['page_count']) ?? numberOf(record['pageCount']) ?? (pages.length > 0 ? pages.length : null),
    pages,
    sheets: arrayOf(record['sheets']).map(normalizeSheet),
    textBlocks: arrayOf(record['text_blocks']).map(normalizeTextBlock),
    table,
    image: normalizeImage(record['image']),
    warnings: arrayOf(record['warnings']).map(normalizeWarning),
    conversion: normalizeConversion(record['conversion']),
  };
}

export function previewFailureFromStatus(
  status: number,
  body: unknown = null,
): PreviewFailure {
  const record = recordOf(body);
  const code = stringOf(record['code']) || null;
  const requestId = stringOf(record['request_id']) || null;

  if (status === 403) {
    return {
      reason: 'forbidden',
      message: '没有权限预览该产物',
      suggestion: '确认该产物仍属于当前任务且已发布，然后刷新任务详情。',
      code,
      requestId,
    };
  }
  if (status === 404) {
    return {
      reason: 'not_available',
      message: '该产物暂不支持预览',
      suggestion: '预览服务可能尚未就绪或产物没有预览产物；可先下载文件在本地查看。',
      code,
      requestId,
    };
  }
  if (status === 410) {
    return {
      reason: 'deleted',
      message: '该产物已被删除，预览不再可用',
      suggestion: '刷新任务详情；已删除的产物不会复用旧缓存内容。',
      code,
      requestId,
    };
  }
  if (status >= 500) {
    return {
      reason: 'server',
      message: '预览服务返回错误',
      suggestion: '稍后重试刷新预览；若持续失败，请查看任务事件中的验证与渲染记录。',
      code,
      requestId,
    };
  }
  return {
    reason: 'malformed',
    message: `预览请求未成功（HTTP ${status}）`,
    suggestion: '稍后重试；如仍失败，请以产物下载和验证摘要为准。',
    code,
    requestId,
  };
}

function networkFailure(): PreviewFailure {
  return {
    reason: 'network',
    message: '预览服务未响应',
    suggestion: '确认本地 API 服务仍在运行，然后重新加载预览。',
    code: null,
    requestId: null,
  };
}

async function requestJson(path: string, signal?: AbortSignal): Promise<unknown> {
  let response: Response;
  try {
    response = await fetch(path, {
      credentials: 'same-origin',
      headers: { Accept: 'application/json' },
      signal,
    });
  } catch {
    throw new PreviewRequestError(networkFailure());
  }
  if (!response.ok) {
    let body: unknown = null;
    try {
      body = (await response.json()) as unknown;
    } catch {
      // 错误响应不一定是 JSON：保留 null，只用状态码映射稳定原因
    }
    throw new PreviewRequestError(previewFailureFromStatus(response.status, body));
  }
  try {
    return (await response.json()) as unknown;
  } catch {
    throw new PreviewRequestError({
      reason: 'malformed',
      message: '预览响应无法解析',
      suggestion: '刷新预览；若持续失败，请以产物下载和验证摘要为准。',
      code: null,
      requestId: null,
    });
  }
}

function assertArtifactId(artifactId: string): void {
  if (!isUuid(artifactId)) {
    throw new PreviewRequestError({
      reason: 'invalid_artifact_id',
      message: '产物标识无效，已停止预览请求',
      suggestion: '预览只接受后端签发的产物 UUID，请从结果区重新选择产物。',
      code: null,
      requestId: null,
    });
  }
}

function assertOriginalIds(taskId: string, uploadId: string): void {
  if (!isUuid(taskId) || !isUuid(uploadId)) {
    throw new PreviewRequestError({
      reason: 'invalid_artifact_id',
      message: '原稿标识无效，已停止预览请求',
      suggestion: '原稿预览只接受后端签发的任务和上传 UUID。',
      code: null,
      requestId: null,
    });
  }
}

export async function loadPreviewManifest(
  artifactId: string,
  signal?: AbortSignal,
): Promise<PreviewManifest> {
  assertArtifactId(artifactId);
  const raw = await requestJson(ARTIFACT_ROUTES.preview(artifactId), signal);
  return normalizeManifest(raw, artifactId);
}

/** 表格类产物按页取结构化数据（Design.md §9.8：Excel 页面接口返回只读表格分页）。 */
export async function loadPreviewTablePage(
  artifactId: string,
  page: number,
  sheet?: string | null,
  signal?: AbortSignal,
): Promise<PreviewTablePage> {
  assertArtifactId(artifactId);
  const raw = await requestJson(ARTIFACT_ROUTES.previewPage(artifactId, page, sheet), signal);
  const record = recordOf(raw);
  const payload = record['table'] !== undefined ? record['table'] : raw;
  return normalizeTablePage(payload, page);
}

export async function loadOriginalPreviewManifest(
  taskId: string,
  uploadId: string,
  signal?: AbortSignal,
): Promise<PreviewManifest> {
  assertOriginalIds(taskId, uploadId);
  const raw = await requestJson(
    ARTIFACT_ROUTES.originalPreview(taskId, uploadId),
    signal,
  );
  return normalizeManifest(raw, uploadId);
}

export async function loadOriginalPreviewTablePage(
  taskId: string,
  uploadId: string,
  page: number,
  sheet?: string | null,
  signal?: AbortSignal,
): Promise<PreviewTablePage> {
  assertOriginalIds(taskId, uploadId);
  const raw = await requestJson(
    ARTIFACT_ROUTES.originalPreviewPage(taskId, uploadId, page, sheet),
    signal,
  );
  const record = recordOf(raw);
  const payload = record['table'] !== undefined ? record['table'] : raw;
  return normalizeTablePage(payload, page);
}

/**
 * 页面大图 URL：交给 `<img src>` 按需加载（Design.md §6.12 第 6 条），
 * 不在前端预取全部页面，也不自行拼接含哈希的缓存键。
 */
export function previewPageImageUrl(artifactId: string, page: number): string {
  return ARTIFACT_ROUTES.previewPage(artifactId, page);
}

export function originalPreviewPageImageUrl(
  taskId: string,
  uploadId: string,
  page: number,
): string {
  return ARTIFACT_ROUTES.originalPreviewPage(taskId, uploadId, page);
}

export function toPreviewFailure(error: unknown): PreviewFailure {
  if (error instanceof PreviewRequestError) return error.failure;
  if (error instanceof Error) {
    return {
      reason: 'malformed',
      message: '预览加载失败',
      suggestion: '刷新预览；若持续失败，请以产物下载和验证摘要为准。',
      code: null,
      requestId: null,
    };
  }
  return {
    reason: 'malformed',
    message: '预览加载失败',
    suggestion: '刷新预览；若持续失败，请以产物下载和验证摘要为准。',
    code: null,
    requestId: null,
  };
}
