/**
 * 下载入口（T68 / FR-DLV-002/003/008）。
 *
 * FE4 不自行拼装下载路径（tasks.md §2.2、Design.md §9.8）：
 * 只把后端签发的 artifact ID / result group ID / task ID 交给 `ARTIFACT_ROUTES` 生成地址，
 * 真实文件名以服务端 `Content-Disposition` 为准，前端只负责展示标签。
 */

import { ARTIFACT_ROUTES } from '../preview/artifactRoutes';
import { isUuid } from '../preview/ids';
import { isArtifactDeliverable } from './lineage';
import { formatLabel } from './resultStatus';
import type { ArtifactSummary, ResultGroupSummary } from './contractTypes';

export type DownloadTargetKind = 'artifact' | 'result_group' | 'archive';

export interface DownloadTarget {
  kind: DownloadTargetKind;
  id: string;
  label: string;
  href: string;
  /** 下载前必须让用户看到的警告（FR-DLV: 警告在下载按钮附近持续可见） */
  warnings: string[];
}

export class DownloadUnavailableError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'DownloadUnavailableError';
  }
}

/** 单产物下载：只有已发布的可交付产物会生成入口。 */
export function artifactDownloadTarget(
  artifact: ArtifactSummary,
  options: { label?: string; warnings?: string[] } = {},
): DownloadTarget {
  if (!isUuid(artifact.artifact_id)) {
    throw new DownloadUnavailableError('产物标识不是合法 UUID，已拒绝生成下载入口');
  }
  if (!isArtifactDeliverable(artifact)) {
    throw new DownloadUnavailableError('该产物尚未发布或不可交付，不提供下载入口');
  }
  return {
    kind: 'artifact',
    id: artifact.artifact_id,
    label:
      options.label ?? `${formatLabel(artifact.format)} 结果（${artifact.artifact_id.slice(0, 8)}）`,
    href: ARTIFACT_ROUTES.download(artifact.artifact_id),
    warnings: options.warnings ?? [],
  };
}

/** 多文件逻辑结果集下载：ZIP 内含 manifest.json（Design.md §9.8）。 */
export function resultGroupDownloadTarget(
  group: ResultGroupSummary,
  options: { warnings?: string[] } = {},
): DownloadTarget {
  if (!isUuid(group.result_group_id)) {
    throw new DownloadUnavailableError('结果组标识不是合法 UUID，已拒绝生成下载入口');
  }
  if (group.state !== 'published' || (group.artifact_ids ?? []).length === 0) {
    throw new DownloadUnavailableError('结果组尚未发布，不提供下载入口');
  }
  return {
    kind: 'result_group',
    id: group.result_group_id,
    label: group.label !== '' ? group.label : `${formatLabel(group.target_format)} 结果集`,
    href: ARTIFACT_ROUTES.resultGroupDownload(group.result_group_id),
    warnings: options.warnings ?? [],
  };
}

/** 任务级批量下载：只包含允许交付的产物（服务端再次过滤）。 */
export function taskArchiveTarget(
  taskId: string,
  options: { warnings?: string[] } = {},
): DownloadTarget {
  if (!isUuid(taskId)) {
    throw new DownloadUnavailableError('任务标识不是合法 UUID，已拒绝生成下载入口');
  }
  return {
    kind: 'archive',
    id: taskId,
    label: '本任务全部结果（ZIP）',
    href: ARTIFACT_ROUTES.taskArchive(taskId),
    warnings: options.warnings ?? [],
  };
}

/** 安全版本：拿不到入口时返回 null，让 UI 显示原因而不是渲染坏链接。 */
export function tryDownloadTarget(
  factory: () => DownloadTarget,
): DownloadTarget | null {
  try {
    return factory();
  } catch {
    return null;
  }
}
