// @vitest-environment jsdom

import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import {
  afterEach,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from 'vitest';

import App from './App';
import { queryClient } from './app/queryClient';
import { useShellStore } from './app/shellStore';

const emptyTaskPage = {
  items: [],
  next_cursor: null,
  has_more: false,
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

beforeEach(() => {
  queryClient.clear();
  useShellStore.setState({ activeView: 'conversation' });
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue(jsonResponse(emptyTaskPage)),
  );
});

afterEach(() => {
  cleanup();
  queryClient.clear();
  vi.unstubAllGlobals();
});

describe('application routes', () => {
  it('renders the privacy page without exposing internal task ids', () => {
    render(
      <MemoryRouter initialEntries={['/privacy']}>
        <App />
      </MemoryRouter>,
    );

    expect(
      screen.getByRole('heading', {
        name: '外部 AI 数据处理说明',
      }),
    ).toBeTruthy();
    expect(screen.queryByText(/T\d{2}/)).toBeNull();
    expect(screen.queryByText(/GET \/api/)).toBeNull();
  });

  it('opens the task workspace from the task route', async () => {
    const detail = {
      task_id: 'example-task',
      title: '示例任务',
      status: 'running',
      current_turn_id: null,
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
    vi.stubGlobal(
      'fetch',
      vi.fn().mockImplementation((input: RequestInfo | URL) =>
        Promise.resolve(
          String(input) === '/api/v1/tasks'
            ? jsonResponse(emptyTaskPage)
            : jsonResponse(detail),
        ),
      ),
    );
    render(
      <MemoryRouter initialEntries={['/tasks/example-task']}>
        <App />
      </MemoryRouter>,
    );

    expect(
      screen.getByRole('heading', { name: '任务工作台' }),
    ).toBeTruthy();
    expect(screen.getByRole('button', { name: '新建任务' })).toBeTruthy();
    expect(await screen.findByTestId('results-panel')).toBeTruthy();
    expect(screen.queryByText('example-task')).toBeNull();
  });

  it('keeps the selected workspace view in the application store', async () => {
    const firstRender = render(
      <MemoryRouter initialEntries={['/tasks']}>
        <App />
      </MemoryRouter>,
    );

    fireEvent.click(
      screen.getByRole('radio', { name: '执行时间线' }),
    );
    expect(screen.getByText('暂无执行记录')).toBeTruthy();

    firstRender.unmount();
    render(
      <MemoryRouter initialEntries={['/tasks']}>
        <App />
      </MemoryRouter>,
    );

    expect(screen.getByText('暂无执行记录')).toBeTruthy();
  });

  it('submits a new modifying turn with the newest published baseline', async () => {
    const taskId = '33333333-3333-3333-3333-333333333333';
    const artifactId = '55555555-5555-5555-5555-555555555555';
    const detail = {
      task_id: taskId,
      title: '季度报告修订',
      status: 'succeeded',
      current_turn_id: '66666666-6666-6666-6666-666666666666',
      aggregate: {},
      turns: [],
      jobs: [],
      uploaded_files: [],
      artifacts: [
        {
          artifact_id: artifactId,
          job_id: '77777777-7777-7777-7777-777777777777',
          kind: 'result',
          format: 'docx',
          sha256: 'abc',
          size_bytes: 4096,
          state: 'published',
          published_at: '2026-11-28T09:00:00Z',
        },
      ],
      result_groups: [],
      recent_events: [],
      created_at: '2026-11-28T08:00:00Z',
      updated_at: '2026-11-28T09:00:00Z',
      started_at: '2026-11-28T08:00:00Z',
      finished_at: '2026-11-28T09:00:00Z',
    };
    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (init?.method === 'POST' && url === `/api/v1/tasks/${taskId}/turns`) {
          return jsonResponse(detail, 202);
        }
        if (url === `/api/v1/tasks/${taskId}`) {
          return jsonResponse(detail);
        }
        return jsonResponse(emptyTaskPage);
      },
    );
    vi.stubGlobal('fetch', fetchMock);

    render(
      <MemoryRouter initialEntries={[`/tasks/${taskId}`]}>
        <App />
      </MemoryRouter>,
    );

    expect(
      await screen.findByRole('heading', { name: '继续修改' }),
    ).toBeTruthy();
    fireEvent.change(screen.getByLabelText('修改指令'), {
      target: { value: '把结论移动到第一章' },
    });
    fireEvent.click(screen.getByRole('button', { name: '提交修改' }));

    await waitFor(() => {
      const postCall = fetchMock.mock.calls.find(
        ([input, init]) =>
          init?.method === 'POST'
          && String(input) === `/api/v1/tasks/${taskId}/turns`,
      );
      expect(postCall).toBeTruthy();
      expect(JSON.parse(String(postCall?.[1]?.body))).toEqual({
        instruction: '把结论移动到第一章',
        base_refs: [{ kind: 'artifact', id: artifactId }],
      });
    });
  });
});
