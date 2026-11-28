import { QueryClient } from '@tanstack/react-query';
import { describe, expect, it, vi } from 'vitest';

import type {
  ExecutionEvent,
  TaskDetail,
  TaskSummary,
} from '../api/types';
import {
  TASK_EVENT_QUERY_KEYS,
  TaskEventController,
} from './taskEvents';

const taskId = '33333333-3333-3333-3333-333333333333';
const turnId = '44444444-4444-4444-4444-444444444444';
const jobId = '55555555-5555-5555-5555-555555555555';

function taskDetail(status: TaskDetail['status']): TaskDetail {
  return {
    task_id: taskId,
    title: 'SSE 缓存测试',
    status,
    current_turn_id: turnId,
    aggregate: {},
    turns: [],
    jobs: [
      {
        job_id: jobId,
        job_type: 'read',
        goal: '读取文档',
        status: 'planned',
        dependency_state: 'ready',
      },
    ],
    uploaded_files: [],
    artifacts: [],
    result_groups: [],
    recent_events: [],
    created_at: '2026-11-28T08:00:00Z',
    updated_at: '2026-11-28T08:00:00Z',
    started_at: null,
    finished_at: null,
  };
}

function taskSummary(status: TaskSummary['status']): TaskSummary {
  return {
    task_id: taskId,
    title: 'SSE 缓存测试',
    status,
    created_at: '2026-11-28T08:00:00Z',
    updated_at: '2026-11-28T08:00:00Z',
  };
}

function baseEvent(seq: number) {
  return {
    seq,
    task_id: taskId,
    turn_id: turnId,
    job_id: null,
    timestamp: `2026-11-28T08:00:0${seq}Z`,
  };
}

const startedEvent: ExecutionEvent = {
  ...baseEvent(1),
  type: 'task.started',
  data: { worker_id: 'worker-1' },
};

const jobEvent: ExecutionEvent = {
  ...baseEvent(2),
  job_id: jobId,
  type: 'job.status',
  data: {
    status: 'analyzing',
    dependency_state: 'ready',
  },
};

const finishedEvent: ExecutionEvent = {
  ...baseEvent(3),
  type: 'task.finished',
  data: { task_status: 'succeeded' },
};

const clarificationEvent: ExecutionEvent = {
  ...baseEvent(2),
  type: 'clarification.required',
  data: {
    clarification_id: '66666666-6666-6666-6666-666666666666',
    question: '要修改哪一部分？',
  },
};

describe('TaskEventController', () => {
  it('updates task caches and appends each unique event once', async () => {
    const queryClient = new QueryClient();
    queryClient.setQueryData(
      TASK_EVENT_QUERY_KEYS.detail(taskId),
      taskDetail('queued'),
    );
    queryClient.setQueryData(TASK_EVENT_QUERY_KEYS.list, {
      pages: [
        {
          items: [taskSummary('queued')],
          next_cursor: null,
          has_more: false,
        },
      ],
      pageParams: [undefined],
    });
    const controller = new TaskEventController(queryClient, taskId);

    await expect(controller.consume(startedEvent)).resolves.toBe('accepted');
    await expect(controller.consume(startedEvent)).resolves.toBe('duplicate');
    await expect(controller.consume(jobEvent)).resolves.toBe('accepted');

    const detail = queryClient.getQueryData<TaskDetail>(
      TASK_EVENT_QUERY_KEYS.detail(taskId),
    );
    expect(detail?.status).toBe('running');
    expect(
      detail?.jobs?.find((job) => job.job_id === jobId)?.status,
    ).toBe('analyzing');

    const list = queryClient.getQueryData<{
      pages: { items: TaskSummary[] }[];
    }>(TASK_EVENT_QUERY_KEYS.list);
    expect(list?.pages[0]?.items[0]?.status).toBe('running');

    const timeline = queryClient.getQueryData<ExecutionEvent[]>(
      TASK_EVENT_QUERY_KEYS.timeline(taskId),
    );
    expect(timeline?.map((item) => item.seq)).toEqual([1, 2]);
  });

  it('refreshes the detail and derived data when a task finishes', async () => {
    const queryClient = new QueryClient();
    const fresh = taskDetail('succeeded');
    const loadTaskDetail = vi.fn().mockResolvedValue(fresh);
    queryClient.setQueryData(
      TASK_EVENT_QUERY_KEYS.detail(taskId),
      taskDetail('running'),
    );
    const invalidateSpy = vi.spyOn(queryClient, 'invalidateQueries');
    const controller = new TaskEventController(queryClient, taskId, {
      loadTaskDetail,
    });

    await controller.consume(startedEvent);
    await controller.consume(jobEvent);
    invalidateSpy.mockClear();
    await expect(controller.consume(finishedEvent)).resolves.toBe('finished');

    expect(loadTaskDetail).toHaveBeenCalledWith(taskId);
    expect(
      queryClient.getQueryData<TaskDetail>(
        TASK_EVENT_QUERY_KEYS.detail(taskId),
      )?.status,
    ).toBe('succeeded');
    expect(invalidateSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        queryKey: TASK_EVENT_QUERY_KEYS.taskData(taskId),
      }),
    );
    expect(invalidateSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        queryKey: TASK_EVENT_QUERY_KEYS.list,
      }),
    );
    expect(invalidateSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        queryKey: TASK_EVENT_QUERY_KEYS.artifacts(taskId),
        refetchType: 'active',
      }),
    );
    expect(invalidateSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        queryKey: TASK_EVENT_QUERY_KEYS.previews(taskId),
        refetchType: 'active',
      }),
    );
  });

  it('does not refresh for holes caused by other tasks using global ids', async () => {
    const queryClient = new QueryClient();
    const loadTaskDetail = vi.fn().mockResolvedValue(taskDetail('running'));
    queryClient.setQueryData(
      TASK_EVENT_QUERY_KEYS.detail(taskId),
      taskDetail('running'),
    );
    const controller = new TaskEventController(queryClient, taskId, {
      loadTaskDetail,
    });

    await controller.consume(startedEvent);
    await expect(
      controller.consume({ ...jobEvent, seq: 4 }),
    ).resolves.toBe('accepted');

    expect(loadTaskDetail).not.toHaveBeenCalled();
  });

  it('refreshes the task detail after an event arrives out of order', async () => {
    const queryClient = new QueryClient();
    const loadTaskDetail = vi.fn().mockResolvedValue(taskDetail('running'));
    queryClient.setQueryData(
      TASK_EVENT_QUERY_KEYS.detail(taskId),
      taskDetail('running'),
    );
    const controller = new TaskEventController(queryClient, taskId, {
      loadTaskDetail,
    });

    await controller.consume(startedEvent);
    await controller.consume({ ...jobEvent, seq: 4 });
    loadTaskDetail.mockClear();
    await expect(
      controller.consume({ ...jobEvent, seq: 2 }),
    ).resolves.toBe('out-of-order');

    expect(loadTaskDetail).toHaveBeenCalledWith(taskId);
  });

  it('completes terminal invalidation even when detail recovery fails', async () => {
    const queryClient = new QueryClient();
    const loadTaskDetail = vi.fn().mockRejectedValue(new Error('offline'));
    queryClient.setQueryData(
      TASK_EVENT_QUERY_KEYS.detail(taskId),
      taskDetail('running'),
    );
    const invalidateSpy = vi.spyOn(queryClient, 'invalidateQueries');
    const controller = new TaskEventController(queryClient, taskId, {
      loadTaskDetail,
    });

    await controller.consume(startedEvent);
    invalidateSpy.mockClear();
    await expect(
      controller.consume({ ...finishedEvent, seq: 9 }),
    ).rejects.toThrow('offline');

    expect(invalidateSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        queryKey: TASK_EVENT_QUERY_KEYS.taskData(taskId),
      }),
    );
    expect(invalidateSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        queryKey: TASK_EVENT_QUERY_KEYS.list,
      }),
    );
    expect(invalidateSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        queryKey: TASK_EVENT_QUERY_KEYS.artifacts(taskId),
        refetchType: 'active',
      }),
    );
    expect(invalidateSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        queryKey: TASK_EVENT_QUERY_KEYS.previews(taskId),
        refetchType: 'active',
      }),
    );
  });

  it('does not let historical replay regress newer cached state', async () => {
    const queryClient = new QueryClient();
    const fresh = taskDetail('succeeded');
    queryClient.setQueryData(TASK_EVENT_QUERY_KEYS.detail(taskId), {
      ...fresh,
      updated_at: '2026-11-28T08:05:00Z',
    });
    queryClient.setQueryData(TASK_EVENT_QUERY_KEYS.list, {
      pages: [
        {
          items: [
            {
              ...taskSummary('succeeded'),
              updated_at: '2026-11-28T08:05:00Z',
            },
          ],
          next_cursor: null,
          has_more: false,
        },
      ],
      pageParams: [undefined],
    });
    const controller = new TaskEventController(queryClient, taskId);

    await controller.consume(startedEvent);

    expect(
      queryClient.getQueryData<TaskDetail>(
        TASK_EVENT_QUERY_KEYS.detail(taskId),
      )?.status,
    ).toBe('succeeded');
    const list = queryClient.getQueryData<{
      pages: { items: TaskSummary[] }[];
    }>(TASK_EVENT_QUERY_KEYS.list);
    expect(list?.pages[0]?.items[0]?.status).toBe('succeeded');
  });

  it('does not overwrite a newer event with an older recovery response', async () => {
    const queryClient = new QueryClient();
    let resolveRecovery!: (detail: TaskDetail) => void;
    const pendingRecovery = new Promise<TaskDetail>((resolve) => {
      resolveRecovery = resolve;
    });
    const loadTaskDetail = vi.fn().mockReturnValue(pendingRecovery);
    queryClient.setQueryData(
      TASK_EVENT_QUERY_KEYS.detail(taskId),
      taskDetail('queued'),
    );
    const controller = new TaskEventController(queryClient, taskId, {
      loadTaskDetail,
    });

    const recovery = controller.rewindAndRecover();
    await controller.consume(clarificationEvent);
    resolveRecovery(taskDetail('running'));
    await expect(recovery).resolves.toBe('superseded');

    expect(
      queryClient.getQueryData<TaskDetail>(
        TASK_EVENT_QUERY_KEYS.detail(taskId),
      )?.status,
    ).toBe('awaiting_clarification');
  });

  it('applies a valid REST recovery even when the task row timestamp is older', async () => {
    const queryClient = new QueryClient();
    const serverDetail: TaskDetail = {
      ...taskDetail('succeeded'),
      updated_at: '2026-11-28T08:00:00Z',
    };
    const loadTaskDetail = vi.fn().mockResolvedValue(serverDetail);
    queryClient.setQueryData(TASK_EVENT_QUERY_KEYS.detail(taskId), {
      ...taskDetail('awaiting_clarification'),
      updated_at: '2026-11-28T08:10:00Z',
    });
    const controller = new TaskEventController(queryClient, taskId, {
      loadTaskDetail,
    });

    await expect(controller.recoverTaskDetail()).resolves.toBe('applied');

    expect(
      queryClient.getQueryData<TaskDetail>(
        TASK_EVENT_QUERY_KEYS.detail(taskId),
      )?.status,
    ).toBe('succeeded');
  });
});
