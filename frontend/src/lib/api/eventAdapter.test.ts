import { describe, expect, it } from 'vitest';

import { EventCursor } from './eventAdapter';
import type { ExecutionEvent } from './types';

function queuedEvent(seq: number): ExecutionEvent {
  return {
    seq,
    type: 'task.queued',
    task_id: '11111111-1111-1111-1111-111111111111',
    turn_id: null,
    job_id: null,
    timestamp: '2026-11-28T08:00:00Z',
    data: { queue_position: 1 },
  };
}

describe('EventCursor', () => {
  it('accepts global event-id holes because ids are not task-local', () => {
    const cursor = new EventCursor();

    expect(cursor.inspect(queuedEvent(1))).toBe('accepted');
    expect(cursor.inspect(queuedEvent(4))).toBe('accepted');
    expect(cursor.inspect(queuedEvent(3))).toBe('out-of-order');
    expect(cursor.inspect(queuedEvent(4))).toBe('duplicate');
  });

  it('does not treat repeated heartbeat sequence numbers as gaps', () => {
    const cursor = new EventCursor(7);
    const heartbeat: ExecutionEvent = {
      seq: 7,
      type: 'heartbeat',
      task_id: '11111111-1111-1111-1111-111111111111',
      turn_id: null,
      job_id: null,
      timestamp: '2026-11-28T08:00:00Z',
      data: { interval_seconds: 15 },
    };

    expect(cursor.inspect(heartbeat)).toBe('heartbeat');
    expect(cursor.inspect(heartbeat)).toBe('heartbeat');
    expect(cursor.value).toBe(7);
  });

  it('advances the high-water mark when replaying seen ids after a rewind', () => {
    const cursor = new EventCursor();

    expect(cursor.inspect(queuedEvent(5))).toBe('accepted');
    cursor.rewind();
    expect(cursor.inspect(queuedEvent(5))).toBe('duplicate');
    expect(cursor.value).toBe(5);
  });
});
