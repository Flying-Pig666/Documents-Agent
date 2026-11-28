// @vitest-environment jsdom

import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';

import type { DownloadTarget } from '../results/downloads';
import { ThumbnailRail } from './ThumbnailRail';
import { installJsdomStubs } from './testStubs';

beforeAll(() => {
  installJsdomStubs();
});

afterEach(() => {
  cleanup();
});

const DOWNLOAD: DownloadTarget = {
  kind: 'artifact',
  id: '9c9b7f3e-1f4d-4c55-9d28-2a6b5c4d3e2f',
  label: '下载文档',
  href: '/api/v1/artifacts/9c9b7f3e-1f4d-4c55-9d28-2a6b5c4d3e2f/download',
  warnings: [],
};

describe('thumbnail rail fallback', () => {
  it('keeps page navigation usable and exposes retry/download on image errors', () => {
    const onSelect = vi.fn();
    const { container } = render(
      <ThumbnailRail
        pages={[
          {
            page: 1,
            label: '第 1 页',
            thumbnailUrl: '/api/v1/artifacts/9c9b7f3e-1f4d-4c55-9d28-2a6b5c4d3e2f/preview/pages/1',
            width: 800,
            height: 1100,
          },
        ]}
        page={1}
        onSelect={onSelect}
        download={DOWNLOAD}
      />,
    );

    fireEvent.error(container.querySelector('img') as HTMLImageElement);

    expect(screen.getByRole('status').textContent).toContain('缩略图加载失败');
    expect(screen.getByRole('link', { name: /下载文档/ })).toBeTruthy();
    expect(screen.getByRole('button', { name: /跳转到第 1 页/ })).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: '重试缩略图' }));
    expect(container.querySelector('img')).toBeTruthy();
  });
});
