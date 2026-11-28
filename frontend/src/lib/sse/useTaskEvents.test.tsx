// @vitest-environment jsdom

import type { ReactNode } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type {
  ExecutionEvent,
  TaskDetail,
} from '../api/types';
import {
  TASK_EVENT_QUERY_KEYS,
} from './taskEvents';
import { useTaskEvents } from './useTaskEvents';

const taskId = '33333333-3333-3333-3333-333333333333';
const turnId = '44444444-4444-4444-4444-444444444444';

const startedEvent: ExecutionEvent = {
  seq: 1,
  type: 'task.started',
  task_id: taskId,
  turn_id: turnId,
  job_id: null,
  timestamp: '2026-11-28T08:00:01Z',
  data: { worker_id: 'worker-1' },
};

function taskDetail(): TaskDetail {
  return {
    task_id: taskId,
    title: 'SSE hook 测试',
    status: 'queued',
    current_turn_id: turnId,
    aggregate: {},
    turns: [],
    jobs: [],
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

class FakeEventSource {
  static instances: FakeEventSource[] = [];
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static readonly CLOSED = 2;

  onopen: ((event: Event) => void) | null = null;
  onerror: ((event: Event) => void) | null = null;
  readyState = FakeEventSource.CONNECTING;

  readonly close = vi.fn();
  private readonly handlers = new Map<string, EventListener>();

  constructor(
    readonly url: string,
    readonly options?: EventSourceInit,
  ) {
    FakeEventSource.instances.push(this);
  }

  readonly addEventListener = vi.fn(
    (type: string, listener: EventListener) => {
      this.handlers.set(type, listener);
    },
  );

  emit(type: string, event: ExecutionEvent): void {
    this.handlers.get(type)?.({
      data: JSON.stringify(event),
    } as MessageEvent);
  }
}

afterEach(() => {
  FakeEventSource.instances = [];
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('useTaskEvents', () => {
  it('deduplicates replayed events and keeps the task cache current', async () => {
    vi.stubGlobal(
      'EventSource',
      FakeEventSource as unknown as typeof EventSource,
    );
    const queryClient = new QueryClient();
    queryClient.setQueryData(
      TASK_EVENT_QUERY_KEYS.detail(taskId),
      taskDetail(),
    );
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={queryClient}>
        {children}
      </QueryClientProvider>
    );

    const { result, unmount } = renderHook(
      () => useTaskEvents(taskId),
      { wrapper },
    );

    await waitFor(() => {
      expect(FakeEventSource.instances).toHaveLength(1);
    });
    const source = FakeEventSource.instances[0]!;
    expect(source.url).toContain('after_event_id=0');

    act(() => {
      source.onopen?.(new Event('open'));
    });
    await waitFor(() => {
      expect(result.current).toBe('live');
    });

    act(() => {
      source.emit('task.started', startedEvent);
      source.emit('task.started', startedEvent);
    });

    await waitFor(() => {
      expect(
        queryClient.getQueryData<TaskDetail>(
          TASK_EVENT_QUERY_KEYS.detail(taskId),
        )?.status,
      ).toBe('running');
      expect(
        queryClient.getQueryData<ExecutionEvent[]>(
          TASK_EVENT_QUERY_KEYS.timeline(taskId),
        ),
      ).toHaveLength(1);
    });

    act(() => {
      source.onerror?.(new Event('error'));
    });
    expect(result.current).toBe('reconnecting');

    unmount();
    expect(source.close).toHaveBeenCalled();
  });

  it('stays idle without a selected task', () => {
    const queryClient = new QueryClient();
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={queryClient}>
        {children}
      </QueryClientProvider>
    );

    const { result } = renderHook(
      () => useTaskEvents(undefined),
      { wrapper },
    );

    expect(result.current).toBe('idle');
    expect(FakeEventSource.instances).toHaveLength(0);
  });

  it('reconnects with the same cursor and keeps replay deduplication', async () => {
    vi.stubGlobal(
      'EventSource',
      FakeEventSource as unknown as typeof EventSource,
    );
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify(taskDetail()), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      ),
    );
    const queryClient = new QueryClient();
    queryClient.setQueryData(
      TASK_EVENT_QUERY_KEYS.detail(taskId),
      taskDetail(),
    );
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={queryClient}>
        {children}
      </QueryClientProvider>
    );

    const { unmount } = renderHook(
      () => useTaskEvents(taskId),
      { wrapper },
    );

    await waitFor(() => {
      expect(FakeEventSource.instances).toHaveLength(1);
    });
    const first = FakeEventSource.instances[0]!;
    act(() => {
      first.onopen?.(new Event('open'));
      first.emit('task.started', startedEvent);
    });
    await waitFor(() => {
      expect(
        queryClient.getQueryData<ExecutionEvent[]>(
          TASK_EVENT_QUERY_KEYS.timeline(taskId),
        ),
      ).toHaveLength(1);
    });

    act(() => {
      first.readyState = FakeEventSource.CLOSED;
      first.onerror?.(new Event('error'));
    });

    await waitFor(() => {
      expect(FakeEventSource.instances).toHaveLength(2);
    });
    const second = FakeEventSource.instances[1]!;
    expect(second.url).toContain('after_event_id=1');

    act(() => {
      second.readyState = FakeEventSource.CLOSED;
      second.onerror?.(new Event('error'));
    });
    await waitFor(() => {
      expect(FakeEventSource.instances).toHaveLength(3);
    });
    const third = FakeEventSource.instances[2]!;
    expect(third.url).toContain('after_event_id=0');

    act(() => {
      third.emit('task.started', startedEvent);
    });
    await waitFor(() => {
      expect(
        queryClient.getQueryData<ExecutionEvent[]>(
          TASK_EVENT_QUERY_KEYS.timeline(taskId),
        ),
      ).toHaveLength(1);
    });

    act(() => {
      third.readyState = FakeEventSource.CLOSED;
      third.onerror?.(new Event('error'));
    });
    await waitFor(() => {
      expect(FakeEventSource.instances).toHaveLength(4);
    });
    expect(FakeEventSource.instances[3]?.url).toContain(
      'after_event_id=1',
    );

    unmount();
  });

  it('retries failed detail recovery with a bounded backoff', async () => {
    vi.useFakeTimers();
    vi.stubGlobal(
      'EventSource',
      FakeEventSource as unknown as typeof EventSource,
    );
    const queryClient = new QueryClient();
    vi.spyOn(queryClient, 'cancelQueries').mockResolvedValue();
    vi.spyOn(queryClient, 'invalidateQueries').mockResolvedValue();
    queryClient.setQueryData(
      TASK_EVENT_QUERY_KEYS.detail(taskId),
      taskDetail(),
    );
    const fetchMock = vi
      .fn()
      .mockRejectedValueOnce(new Error('offline'))
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ ...taskDetail(), status: 'succeeded' }),
          {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          },
        ),
      );
    vi.stubGlobal('fetch', fetchMock);
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={queryClient}>
        {children}
      </QueryClientProvider>
    );

    const { result, unmount } = renderHook(
      () => useTaskEvents(taskId),
      { wrapper },
    );
    await act(async () => {
      await Promise.resolve();
    });
    const source = FakeEventSource.instances[0]!;
    act(() => {
      source.emit('task.finished', {
        ...startedEvent,
        type: 'task.finished',
        data: { task_status: 'succeeded' },
      });
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
      await vi.runAllTicks();
    });
    expect(fetchMock).toHaveBeenCalled();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(250);
      await vi.runAllTicks();
    });

    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(result.current).toBe('live');

    unmount();
  });
});
