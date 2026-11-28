import { useMemo } from 'react';

import type { PreviewPageEntry } from './previewTypes';

export interface ThumbnailRailProps {
  pages: PreviewPageEntry[];
  page: number;
  onSelect: (page: number) => void;
  /** 页数很多时只展开前 N 个缩略图，其余用页码条代替，避免一次请求全部缩略图 */
  maxThumbnails?: number;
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
}: ThumbnailRailProps) {
  const visible = useMemo(() => pages.slice(0, maxThumbnails), [pages, maxThumbnails]);

  if (pages.length === 0) {
    return null;
  }

  return (
    <nav className="preview-rail" aria-label="页面缩略图">
      {visible.map((entry) => {
        const active = entry.page === page;
        return (
          <button
            key={entry.page}
            type="button"
            className={active ? 'preview-rail-item active' : 'preview-rail-item'}
            onClick={() => onSelect(entry.page)}
            aria-current={active ? 'page' : undefined}
            aria-label={`跳转到第 ${entry.page} 页`}
          >
            {entry.thumbnailUrl === '' ? (
              <span className="preview-rail-placeholder" aria-hidden="true">
                {entry.page}
              </span>
            ) : (
              <img
                className="preview-rail-thumb"
                src={entry.thumbnailUrl}
                alt=""
                loading="lazy"
                decoding="async"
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
  );
}
