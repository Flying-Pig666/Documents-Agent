// @vitest-environment jsdom

import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeAll, describe, expect, it } from 'vitest';

import type { DownloadTarget } from '../results/downloads';
import { ImagePreview } from './ImagePreview';
import type { PreviewImageMeta } from './previewTypes';
import { installJsdomStubs } from './testStubs';

beforeAll(() => {
  installJsdomStubs();
});

afterEach(() => {
  cleanup();
});

const IMAGE: PreviewImageMeta = {
  thumbnailUrl: '/api/v1/artifacts/9c9b7f3e-1f4d-4c55-9d28-2a6b5c4d3e2f/preview/pages/1',
  largeUrl: null,
  logicalWidth: 320,
  logicalHeight: 180,
  sourceWidth: 320,
  sourceHeight: 180,
  orientation: 1,
  colorMode: 'RGB',
  hasAlpha: false,
  ocrRegions: [],
};

const DOWNLOAD: DownloadTarget = {
  kind: 'artifact',
  id: '9c9b7f3e-1f4d-4c55-9d28-2a6b5c4d3e2f',
  label: '下载图片',
  href: '/api/v1/artifacts/9c9b7f3e-1f4d-4c55-9d28-2a6b5c4d3e2f/download',
  warnings: [],
};

describe('image preview fallback', () => {
  it('shows retry and download actions when the image request fails', () => {
    render(<ImagePreview image={IMAGE} download={DOWNLOAD} />);

    fireEvent.error(screen.getByRole('img', { name: '图片预览' }));

    const fallback = screen.getByRole('status');
    expect(fallback.textContent).toContain('图片加载失败');
    expect(screen.getByRole('link', { name: /下载图片/ }).getAttribute('href')).toBe(
      DOWNLOAD.href,
    );

    fireEvent.click(screen.getByRole('button', { name: '重试图片' }));
    expect(screen.getByRole('img', { name: '图片预览' })).toBeTruthy();
  });
});
