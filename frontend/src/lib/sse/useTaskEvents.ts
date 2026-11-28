import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';

import {
  subscribeEvents,
  type EventSubscription,
} from '../api/client';
import { TaskEventController } from './taskEvents';

export type TaskEventConnectionState =
  | 'idle'
  | 'connecting'
  | 'live'
  | 'reconnecting'
  | 'unavailable';

export function useTaskEvents(
  taskId?: string,
): TaskEventConnectionState {
  const queryClient = useQueryClient();
  const [connection, setConnection] =
    useState<TaskEventConnectionState>('idle');

  useEffect(() => {
    if (!taskId) {
      setConnection('idle');
      return;
    }
    if (typeof EventSource === 'undefined') {
      setConnection('unavailable');
      return;
    }

    const controller = new TaskEventController(queryClient, taskId);
    let subscription: EventSubscription | undefined;
    let disposed = false;
    let failedAttempts = 0;

    const connect = (reconnecting: boolean): void => {
      if (disposed) return;
      setConnection(reconnecting ? 'reconnecting' : 'connecting');
      subscription = subscribeEvents(
        taskId,
        controller.cursorValue,
        (event) => {
          failedAttempts = 0;
          setConnection('live');
          void controller.consume(event);
        },
        () => {
          failedAttempts += 1;
          setConnection('reconnecting');
          if (failedAttempts < 2) return;

          subscription?.close();
          subscription = undefined;
          void controller
            .reset()
            .catch(() => undefined)
            .finally(() => connect(true));
        },
        () => {
          failedAttempts = 0;
          setConnection('live');
        },
      );
    };

    connect(false);
    return () => {
      disposed = true;
      subscription?.close();
    };
  }, [queryClient, taskId]);

  return connection;
}
