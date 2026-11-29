import type {
  TaskDetail,
  TaskStatus,
  TurnStatus,
} from '../../lib/api/types';

const BLOCKED_TASK_STATUSES = new Set<TaskStatus>([
  'queued',
  'running',
  'waiting_dependency',
  'validating',
  'repairing',
  'awaiting_clarification',
  'deleting',
]);

const BLOCKED_TURN_STATUSES = new Set<TurnStatus>([
  'queued',
  'planning',
  'awaiting_clarification',
  'running',
  'waiting_dependency',
  'validating',
  'repairing',
]);

export function canStartNewTurn(task: TaskDetail): boolean {
  if (BLOCKED_TASK_STATUSES.has(task.status)) return false;
  const currentTurn = task.turns?.find(
    (turn) => turn.turn_id === task.current_turn_id,
  );
  return !currentTurn || !BLOCKED_TURN_STATUSES.has(currentTurn.status);
}

export function newTurnDisabledReason(task: TaskDetail): string | null {
  if (task.status === 'deleting') return '任务正在删除，不能继续提交指令';
  if (task.status === 'awaiting_clarification') {
    return '请先回答当前澄清问题';
  }
  if (!canStartNewTurn(task)) return '当前轮次完成后才可继续发送指令';
  return null;
}
