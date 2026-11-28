import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';

import {
  subscribeEvents,
  type EventSubscription,
  type EventStreamError,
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
    let closedFailures = 0;
    let recovering = false;

    const connect = (reconnecting: boolean): void => {
      if (disposed) return;
      setConnection(reconnecting ? 'reconnecting' : 'connecting');
      subscription = subscribeEvents(
        taskId,
        controller.cursorValue,
        (event) => {
          closedFailures = 0;
          setConnection('live');
          void controller.consume(event).catch(() => {
            if (!disposed) setConnection('reconnecting');
          });
        },
        (_message: string, error: EventStreamError) => {
          setConnection('reconnecting');
          if (!error.closed || recovering || disposed) return;

          subscription?.close();
          subscription = undefined;
          if (closedFailures === 0) {
            closedFailures += 1;
            connect(true);
            return;
          }

          recovering = true;
          void controller
            .rewindAndRecover()
            .then(() => {
              closedFailures = 0;
              connect(true);
            })
            .catch(() => {
              if (!disposed) setConnection('unavailable');
            })
            .finally(() => {
              recovering = false;
            });
        },
        () => {
          closedFailures = 0;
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
