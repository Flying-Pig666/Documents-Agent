/**
 * 任务详情数据源（结果区使用）。
 *
 * FE4 只读 `GET /api/v1/tasks/{task_id}`（Design.md §9.3/§9.5）拿 Job、产物和结果组；
 * SSE 增量刷新由 FE3 的 T16/T44 负责，这里不重复实现事件流。
 * 只有合法 UUID 才会发请求，避免把路由片段当任务 ID。
 */

import { useQuery } from '@tanstack/react-query';

import { ContractError, getTaskDetail } from '../../lib/api/client';
import { TASK_EVENT_QUERY_KEYS } from '../../lib/sse/taskEvents';
import type { TaskDetail } from './contractTypes';
import { isUuid } from '../preview/ids';

export interface TaskLoadFailure {
  message: string;
  suggestion: string;
  code: string | null;
  requestId: string | null;
  /** 404：任务不存在或已被删除，界面用提示而不是错误色 */
  notFound: boolean;
}

export type TaskDetailLoader = (taskId: string) => Promise<TaskDetail>;

export function toTaskLoadFailure(error: unknown): TaskLoadFailure {
  if (error instanceof ContractError) {
    if (error.status === 404) {
      return {
        message: '找不到该任务的结果',
        suggestion: '任务可能已被删除；从左侧任务列表重新打开一个存在的任务。',
        code: error.code,
        requestId: error.requestId ?? null,
        notFound: true,
      };
    }
    if (error.status === 403) {
      return {
        message: '没有权限读取该任务',
        suggestion: '结果区只读取当前会话可访问的任务，请刷新页面后重试。',
        code: error.code,
        requestId: error.requestId ?? null,
        notFound: false,
      };
    }
    return {
      message: `任务详情读取失败（HTTP ${error.status}）`,
      suggestion: '稍后重试；若持续失败，请查看健康检查与后端日志。',
      code: error.code,
      requestId: error.requestId ?? null,
      notFound: false,
    };
  }
  return {
    message: '任务详情读取失败',
    suggestion: '确认本地 API 服务仍在运行，然后重新加载任务。',
    code: null,
    requestId: null,
    notFound: false,
  };
}

export function useTaskResultDetail(
  taskId: string | null | undefined,
  loader: TaskDetailLoader = getTaskDetail,
) {
  const valid = typeof taskId === 'string' && isUuid(taskId);
  const query = useQuery({
    queryKey: TASK_EVENT_QUERY_KEYS.detail(taskId ?? ''),
    queryFn: () => loader(taskId as string),
    enabled: valid,
    retry: 0,
    refetchOnWindowFocus: false,
    staleTime: 15_000,
  });

  return {
    detail: query.data ?? null,
    isLoading: query.isLoading,
    isFetching: query.isFetching,
    failure: query.error === null ? null : toTaskLoadFailure(query.error),
    refresh: query.refetch,
    validTaskId: valid,
  };
}
