import { Button } from 'antd';
import { useEffect, useMemo, useState } from 'react';

import type { DownloadTarget } from '../results/downloads';
import type { PreviewPageEntry } from './previewTypes';

export interface ThumbnailRailProps {
  pages: PreviewPageEntry[];
  page: number;
  onSelect: (page: number) => void;
  /** 页数很多时只展开前 N 个缩略图，其余用页码条代替，避免一次请求全部缩略图 */
  maxThumbnails?: number;
  download?: DownloadTarget | null;
}

/**
 * 页面缩略图栏（T41）。
 * 缩略图用 `loading="lazy"` 按需加载；没有缩略图索引时退化成页码条。
 */
export function ThumbnailRail({
  pages,
  page,
  onSelect,
  maxThumbnails = 40,
  download = null,
}: ThumbnailRailProps) {
  const visible = useMemo(() => pages.slice(0, maxThumbnails), [pages, maxThumbnails]);
  const [failedPages, setFailedPages] = useState<Set<number>>(() => new Set());
  const [retryNonce, setRetryNonce] = useState(0);

  useEffect(() => {
    setFailedPages(new Set());
  }, [pages]);

  if (pages.length === 0) {
    return null;
  }

  return (
    <>
      <nav className="preview-rail" aria-label="页面缩略图">
        {visible.map((entry) => {
          const active = entry.page === page;
          const failed = failedPages.has(entry.page);
          return (
            <button
              key={entry.page}
              type="button"
              className={active ? 'preview-rail-item active' : 'preview-rail-item'}
              onClick={() => onSelect(entry.page)}
              aria-current={active ? 'page' : undefined}
              aria-label={`跳转到第 ${entry.page} 页`}
            >
              {entry.thumbnailUrl === '' || failed ? (
                <span
                  className="preview-rail-placeholder"
                  aria-label={failed ? `第 ${entry.page} 页缩略图加载失败` : undefined}
                  aria-hidden={failed ? undefined : true}
                >
                  {entry.page}
                </span>
              ) : (
                <img
                  key={`${entry.thumbnailUrl}-${retryNonce}`}
                  className="preview-rail-thumb"
                  src={entry.thumbnailUrl}
                  alt=""
                  loading="lazy"
                  decoding="async"
                  onError={() =>
                    setFailedPages((current) => new Set(current).add(entry.page))
                  }
                />
              )}
              <span className="preview-rail-label">第 {entry.page} 页</span>
            </button>
          );
        })}
        {pages.length > visible.length ? (
          <p className="preview-rail-note">
            仅显示前 {visible.length} 个缩略图，共 {pages.length} 页
          </p>
        ) : null}
      </nav>
      {failedPages.size === 0 ? null : (
        <div className="preview-rail-fallback" role="status">
          <span>部分缩略图加载失败，页码导航仍可使用。</span>
          <span className="preview-fallback-actions">
            <Button
              size="small"
              onClick={() => {
                setFailedPages(new Set());
                setRetryNonce((value) => value + 1);
              }}
            >
              重试缩略图
            </Button>
            {download === null ? null : (
              <a className="preview-fallback-download" href={download.href} download>
                {download.label}
              </a>
            )}
          </span>
        </div>
      )}
    </>
  );
}
