// @vitest-environment jsdom

import {
  cleanup,
  fireEvent,
  render,
  screen,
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
});
