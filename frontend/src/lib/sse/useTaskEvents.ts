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

const RECOVERY_RETRY_DELAYS_MS = [250, 500, 1000, 2000, 5000] as const;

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
    let recoveryPending = false;
    let recoveryAttempt = 0;
    let recoveryTimer: ReturnType<typeof setTimeout> | undefined;

    const connect = (reconnecting: boolean): void => {
      if (disposed) return;
      setConnection(reconnecting ? 'reconnecting' : 'connecting');
      subscription = subscribeEvents(
        taskId,
        controller.cursorValue,
        (event) => {
          closedFailures = 0;
          if (!recoveryPending && event.type !== 'heartbeat') {
            setConnection('live');
          }
          void controller.consume(event).catch(() => {
            if (disposed || recoveryPending) return;
            scheduleRecovery(false, false);
          });
        },
        (_message: string, error: EventStreamError) => {
          setConnection('reconnecting');
          if (!error.closed || recoveryPending || disposed) return;

          subscription?.close();
          subscription = undefined;
          if (closedFailures === 0) {
            closedFailures += 1;
            connect(true);
            return;
          }

          scheduleRecovery(true, true);
        },
        () => {
          closedFailures = 0;
          setConnection('live');
        },
      );
    };

    const scheduleRecovery = (
      rewind: boolean,
      reconnect: boolean,
    ): void => {
      if (disposed || recoveryPending) return;
      recoveryPending = true;
      setConnection('reconnecting');

      const attempt = (): void => {
        const recovery = rewind
          ? controller.rewindAndRecover()
          : controller.recoverTaskDetail();
        void recovery
          .then(() => {
            if (disposed) return;
            recoveryPending = false;
            recoveryAttempt = 0;
            recoveryTimer = undefined;
            closedFailures = 0;
            if (reconnect) connect(true);
            else setConnection('live');
          })
          .catch(() => {
            if (disposed) return;
            const delay = RECOVERY_RETRY_DELAYS_MS[
              Math.min(
                recoveryAttempt,
                RECOVERY_RETRY_DELAYS_MS.length - 1,
              )
            ]!;
            recoveryAttempt += 1;
            recoveryTimer = setTimeout(attempt, delay);
          });
      };

      attempt();
    };

    connect(false);
    return () => {
      disposed = true;
      if (recoveryTimer !== undefined) clearTimeout(recoveryTimer);
      subscription?.close();
    };
  }, [queryClient, taskId]);

  return connection;
}
