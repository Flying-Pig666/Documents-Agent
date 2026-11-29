import { Button, InputNumber, Space, Spin, Tag } from 'antd';
import { useEffect, useMemo, useState } from 'react';

import type { DownloadTarget } from '../results/downloads';
import { clampPageNumber, normalizePageNumber } from './ids';
import { previewPageImageUrl } from './previewApi';
import type { PreviewPageEntry } from './previewTypes';
import { ThumbnailRail } from './ThumbnailRail';

export interface PageViewerProps {
  artifactId: string;
  pageCount: number | null;
  pages?: PreviewPageEntry[];
  page: number;
  onPageChange: (page: number) => void;
  /** 覆盖单页大图地址，便于测试与后续契约变化 */
  imageUrl?: (artifactId: string, page: number) => string;
  label?: string;
  download?: DownloadTarget | null;
}

/**
 * 页面大图预览（T41，Word/PPT/PDF）。
 *
 * Design.md §6.12 第 6 条：前端按需加载页面，不使用一次请求返回全部大图；
 * 这里只挂载当前页的 `<img>`，切页时才发出新的页面请求。
 */
export function PageViewer({
  artifactId,
  pageCount,
  pages = [],
  page,
  onPageChange,
  imageUrl = previewPageImageUrl,
  label,
  download = null,
}: PageViewerProps) {
  const total = pageCount ?? (pages.length > 0 ? pages.length : null);
  const current = clampPageNumber(page, total);
  const [imageState, setImageState] = useState<'loading' | 'ready' | 'failed'>('loading');

  useEffect(() => {
    setImageState('loading');
  }, [artifactId, current]);

  const currentEntry = useMemo(
    () => pages.find((entry) => entry.page === current),
    [pages, current],
  );

  const src = imageUrl(artifactId, current);
  const pageLabel = currentEntry?.label ?? `第 ${current} 页`;

  return (
    <div className="page-viewer" data-testid="page-viewer">
      <div className="preview-split">
        <ThumbnailRail
          pages={pages}
          page={current}
          onSelect={onPageChange}
          download={download}
        />
        <div className="preview-stage-column">
          <div className="preview-toolbar">
            <Space size={6}>
              <Button size="small" disabled={current <= 1} onClick={() => onPageChange(current - 1)}>
                上一页
              </Button>
              <InputNumber
                size="small"
                min={1}
                max={total ?? undefined}
                value={current}
                aria-label="跳转到页码"
                onChange={(value) => {
                  const next = normalizePageNumber(value);
                  onPageChange(clampPageNumber(next, total));
                }}
                style={{ width: 72 }}
              />
              <Button
                size="small"
                disabled={total !== null && current >= total}
                onClick={() => onPageChange(current + 1)}
              >
                下一页
              </Button>
            </Space>
            <span className="preview-toolbar-meta">
              {total === null ? `${pageLabel}` : `${pageLabel} / 共 ${total} 页`}
              {label === undefined ? '' : ` · ${label}`}
              {currentEntry?.width && currentEntry?.height
                ? ` · ${currentEntry.width}×${currentEntry.height}`
                : ''}
            </span>
          </div>
          <div className="preview-stage">
            {imageState === 'failed' ? (
              <div className="preview-stage-fallback" role="status">
                <Tag color="warning">预览降级</Tag>
                <p>第 {current} 页大图加载失败，可重试或直接下载文件查看。</p>
                <Button size="small" onClick={() => setImageState('loading')}>
                  重试本页
                </Button>
                {download === null ? null : (
                  <a className="preview-fallback-download" href={download.href} download>
                    {download.label}
                  </a>
                )}
              </div>
            ) : (
              <>
                {imageState === 'loading' ? (
                  <div className="preview-stage-loading">
                    <Spin size="small" />
                    <span>正在加载第 {current} 页…</span>
                  </div>
                ) : null}
                <img
                  key={`${artifactId}-${current}`}
                  className="preview-page-image"
                  src={src}
                  alt={`${label ?? '文档'}第 ${current} 页预览`}
                  loading="lazy"
                  decoding="async"
                  onLoad={() => setImageState('ready')}
                  onError={() => setImageState('failed')}
                />
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
