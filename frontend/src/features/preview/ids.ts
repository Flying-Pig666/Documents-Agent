/**
 * 预览与下载入口只接受后端签发的 UUID。
 * T24 验收口径：预览 API 只接受 UUID；FE4 不自行拼装下载路径（tasks.md §2.2），
 * 因此任何非 UUID 标识在发起请求之前就被拒绝，避免把文件名、路径片段当 ID 用。
 */
const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function isUuid(value: unknown): value is string {
  return typeof value === 'string' && UUID_PATTERN.test(value.trim());
}

/** 1 起始页码；后端页索引从 1 开始，非法页码一律归一到第 1 页。 */
export function normalizePageNumber(value: unknown): number {
  const parsed = typeof value === 'number' ? value : Number(value);
  if (!Number.isFinite(parsed)) return 1;
  const truncated = Math.trunc(parsed);
  return truncated >= 1 ? truncated : 1;
}

/** 把 1 起始页码夹在 [1, pageCount] 内；pageCount 未知时只保证下界。 */
export function clampPageNumber(value: unknown, pageCount: number | null): number {
  const page = normalizePageNumber(value);
  if (pageCount === null || pageCount <= 0) return page;
  return Math.min(page, pageCount);
}
