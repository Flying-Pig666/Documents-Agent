/**
 * 预览数据钩子：TanStack Query 管理「预览元数据和页面 URL」（Design.md §12.5）。
 *
 * 约定：
 * - 只有合法 UUID 才会发请求；
 * - `retry: 0`，预览失败要尽快显示降级状态而不是反复重试；
 * - 表格分页按 (artifact, page, sheet) 缓存，切页/切表只请求当前数据。
 */

import { useQuery } from '@tanstack/react-query';

import { TASK_EVENT_QUERY_KEYS } from '../../lib/sse/taskEvents';
import { isUuid } from './ids';
import {
  loadPreviewManifest,
  loadPreviewTablePage,
  toPreviewFailure,
} from './previewApi';
import type { PreviewManifest, PreviewTablePage } from './previewTypes';

export type ManifestLoader = (artifactId: string) => Promise<PreviewManifest>;
export type TablePageLoader = (
  artifactId: string,
  page: number,
  sheet: string | null,
) => Promise<PreviewTablePage>;

export function usePreviewManifest(
  artifactId: string | null,
  loader: ManifestLoader = loadPreviewManifest,
  taskId: string | null = null,
) {
  const enabled = artifactId !== null && isUuid(artifactId);
  const queryKey = taskId === null
    ? ['preview-manifest', artifactId] as const
    : [...TASK_EVENT_QUERY_KEYS.previews(taskId), 'manifest', artifactId] as const;
  const query = useQuery({
    queryKey,
    queryFn: () => loader(artifactId as string),
    enabled,
    retry: 0,
    refetchOnWindowFocus: false,
    staleTime: 60_000,
  });

  return {
    manifest: query.data ?? null,
    isLoading: query.isLoading,
    isFetching: query.isFetching,
    failure: query.error === null ? null : toPreviewFailure(query.error),
    refresh: query.refetch,
  };
}

export function usePreviewTablePage(
  artifactId: string | null,
  page: number,
  sheet: string | null,
  enabled: boolean,
  loader: TablePageLoader = loadPreviewTablePage,
  taskId: string | null = null,
) {
  const active = enabled && artifactId !== null && isUuid(artifactId);
  const queryKey = taskId === null
    ? ['preview-table', artifactId, page, sheet] as const
    : [...TASK_EVENT_QUERY_KEYS.previews(taskId), 'table', artifactId, page, sheet] as const;
  const query = useQuery({
    queryKey,
    queryFn: () => loader(artifactId as string, page, sheet),
    enabled: active,
    retry: 0,
    refetchOnWindowFocus: false,
    staleTime: 60_000,
  });

  return {
    table: query.data ?? null,
    isLoading: query.isFetching,
    failure: query.error === null ? null : toPreviewFailure(query.error),
    refresh: query.refetch,
  };
}
