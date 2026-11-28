/**
 * 产物与结果组 URL 构造（Design.md §9.3 端点、§9.8 预览与下载响应）。
 *
 * 为什么不加进 `src/lib/api/routes.ts`：那是 FE3/DI2 维护的共享路由表，
 * FE4 只新增文件、不改动已有文件，所以在这里基于同一个 `API_BASE` 构造地址。
 *
 * 硬约束（tasks.md §2.2 + §14.4）：
 * - 只用后端签发的 artifact ID / result group ID / task ID 拼地址；
 * - 文件名、路径片段、哈希一律不参与拼地址；
 * - 返回的地址始终是站内相对路径，交给浏览器同源请求。
 */

import { API_BASE } from '../../lib/api/routes';

const enc = (id: string): string => encodeURIComponent(id);

export const ARTIFACT_ROUTES = {
  /** 单产物下载：真实文件名由服务端 Content-Disposition 决定 */
  download: (artifactId: string): string =>
    `${API_BASE}/artifacts/${enc(artifactId)}/download`,
  /** 预览元数据与缩略图索引 */
  preview: (artifactId: string): string =>
    `${API_BASE}/artifacts/${enc(artifactId)}/preview`,
  /** 单页大图（图片流）或表格分页（JSON），按页码按需请求 */
  previewPage: (artifactId: string, page: number, sheet?: string | null): string => {
    const pageNumber = Math.max(1, Math.trunc(Number.isFinite(page) ? page : 1));
    const base = `${API_BASE}/artifacts/${enc(artifactId)}/preview/pages/${pageNumber}`;
    // 工作表选择是可选查询参数；服务端忽略时退化为整表分页
    return sheet === undefined || sheet === null || sheet === ''
      ? base
      : `${base}?sheet=${encodeURIComponent(sheet)}`;
  },
  /** 多文件逻辑结果集 ZIP（内含 manifest.json） */
  resultGroupDownload: (resultGroupId: string): string =>
    `${API_BASE}/result-groups/${enc(resultGroupId)}/download`,
  /** 任务级批量下载 */
  taskArchive: (taskId: string): string => `${API_BASE}/tasks/${enc(taskId)}/archive`,
} as const;
