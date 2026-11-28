/**
 * 预览面板的 UI 状态（Design.md §12.5：Zustand 管理「当前预览页码和原稿/结果视图」）。
 *
 * 只存纯 UI 选择，不缓存任何文档内容或业务数据；
 * 页码与视图按 artifact 维度记忆，切换结果时不会把上一份文件的页码带过去。
 */

import { create } from 'zustand';

import { clampPageNumber, isUuid, normalizePageNumber } from './ids';

export const PREVIEW_VIEWS = ['result', 'original'] as const;
export type PreviewView = (typeof PREVIEW_VIEWS)[number];

interface PreviewUiState {
  view: PreviewView;
  pageByArtifact: Record<string, number>;
  selectedArtifactId: string | null;
  setView: (view: PreviewView) => void;
  selectArtifact: (artifactId: string | null) => void;
  setPage: (artifactId: string, page: number, pageCount?: number | null) => void;
  pageOf: (artifactId: string) => number;
}

export const usePreviewStore = create<PreviewUiState>((set, get) => ({
  view: 'result',
  pageByArtifact: {},
  selectedArtifactId: null,
  setView: (view) => set({ view }),
  selectArtifact: (artifactId) =>
    set((state) => ({
      selectedArtifactId:
        artifactId !== null && isUuid(artifactId) ? artifactId : null,
      // 选中原稿时退回「原件」视图，避免出现结果视图指向原件的情况
      view: state.view,
    })),
  setPage: (artifactId, page, pageCount = null) => {
    if (!isUuid(artifactId)) return;
    const next = clampPageNumber(page, pageCount);
    set((state) => ({
      pageByArtifact: { ...state.pageByArtifact, [artifactId]: next },
    }));
  },
  pageOf: (artifactId) => normalizePageNumber(get().pageByArtifact[artifactId]),
}));

/** 组件内读取页码的小钩子：始终返回合法页码。 */
export function usePreviewPage(artifactId: string | null): number {
  const page = usePreviewStore((state) =>
    artifactId === null ? 1 : state.pageByArtifact[artifactId],
  );
  return normalizePageNumber(page);
}
