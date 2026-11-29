import { create } from 'zustand';

export const WORKSPACE_VIEWS = [
  'conversation',
  'timeline',
  'results',
] as const;

export type WorkspaceView = (typeof WORKSPACE_VIEWS)[number];

export const TASK_FILTERS = [
  'all',
  'active',
  'finished',
] as const;

export type TaskFilter = (typeof TASK_FILTERS)[number];

interface ShellState {
  activeView: WorkspaceView;
  setActiveView: (activeView: WorkspaceView) => void;
  taskFilter: TaskFilter;
  setTaskFilter: (taskFilter: TaskFilter) => void;
}

export function isWorkspaceView(value: unknown): value is WorkspaceView {
  return (
    typeof value === 'string' &&
    WORKSPACE_VIEWS.includes(value as WorkspaceView)
  );
}

export const useShellStore = create<ShellState>((set) => ({
  activeView: 'conversation',
  setActiveView: (activeView) => set({ activeView }),
  taskFilter: 'all',
  setTaskFilter: (taskFilter) => set({ taskFilter }),
}));
