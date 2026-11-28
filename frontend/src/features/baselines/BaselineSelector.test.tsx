// @vitest-environment jsdom

import {
  cleanup,
  render,
  screen,
  waitFor,
} from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { BaseRef } from '../../lib/api/types';
import type { BaselineCandidate } from './baselines';
import { BaselineSelector } from './BaselineSelector';

const originals: BaselineCandidate[] = [
  {
    ref: { kind: 'uploaded_file', id: 'file-1' },
    origin: 'uploaded_file',
    label: '报告.docx',
    format: 'docx',
    sizeBytes: 2048,
    publishedAt: null,
  },
];

const results: BaselineCandidate[] = [
  {
    ref: { kind: 'artifact', id: 'art-1' },
    origin: 'artifact',
    label: 'DOCX 已发布结果',
    format: 'docx',
    sizeBytes: 4096,
    publishedAt: '2026-11-28T01:00:00Z',
  },
];

afterEach(cleanup);

describe('BaselineSelector', () => {
  it('renders original and published-result groups', () => {
    render(
      <BaselineSelector candidates={[...originals, ...results]} value={[]} onChange={() => undefined} />,
    );
    expect(screen.getByText('原件')).toBeTruthy();
    expect(screen.getByText('最新已发布结果')).toBeTruthy();
    expect(screen.getByText('报告.docx')).toBeTruthy();
    expect(screen.getByText('DOCX 已发布结果')).toBeTruthy();
  });

  it('toggles a candidate and reports the selected ref', () => {
    const onChange = vi.fn();
    render(
      <BaselineSelector candidates={originals} value={[]} onChange={onChange} />,
    );

    const checkbox = screen.getByRole('checkbox');
    checkbox.click();
    expect(onChange).toHaveBeenCalledWith([
      { kind: 'uploaded_file', id: 'file-1' } satisfies BaseRef,
    ]);
  });

  it('shows a warning for a modifying request without a baseline', () => {
    render(
      <BaselineSelector
        candidates={originals}
        value={[]}
        onChange={() => undefined}
        requiresBaseline
      />,
    );
    expect(screen.getByText(/修改类请求需要选择/)).toBeTruthy();
  });

  it('shows an empty state when there are no candidates', () => {
    render(
      <BaselineSelector candidates={[]} value={[]} onChange={() => undefined} />,
    );
    expect(screen.getByText(/暂无可选基准/)).toBeTruthy();
  });

  it('drops stale refs before exposing the controlled selection', async () => {
    const onChange = vi.fn();
    render(
      <BaselineSelector
        candidates={originals}
        value={[
          { kind: 'uploaded_file', id: 'file-1' },
          { kind: 'artifact', id: 'art-stale' },
        ]}
        onChange={onChange}
      />,
    );

    await waitFor(() => {
      expect(onChange).toHaveBeenCalledWith([
        { kind: 'uploaded_file', id: 'file-1' },
      ]);
    });
  });
});
