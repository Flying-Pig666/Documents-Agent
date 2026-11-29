import type { TaskSummary } from '../../lib/api/types';
import type { TaskFilter } from '../../app/shellStore';
import { isActiveTaskStatus } from './taskStatus';

export function matchesTaskFilter(
  task: TaskSummary,
  filter: TaskFilter,
): boolean {
  if (filter === 'all') return true;
  if (filter === 'active') return isActiveTaskStatus(task.status);
  return !isActiveTaskStatus(task.status);
}

const TIME_FORMATTER = new Intl.DateTimeFormat('zh-CN', {
  month: 'numeric',
  day: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
});

export function formatTaskUpdatedAt(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '' : TIME_FORMATTER.format(date);
}
