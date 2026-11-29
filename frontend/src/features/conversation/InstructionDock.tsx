import { useRef, useState } from 'react';
import { Alert, Button, Input } from 'antd';
import { SendOutlined } from '@ant-design/icons';
import { useQueryClient } from '@tanstack/react-query';

import { ContractError, createTurn } from '../../lib/api/client';
import type { TaskDetail } from '../../lib/api/types';
import { TASK_EVENT_QUERY_KEYS } from '../../lib/sse/taskEvents';
import './conversation.css';

function newIdempotencyKey(): string {
  if (typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `turn-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

export interface InstructionDockProps {
  taskId: string;
  /** 任务正在终态或删除中时禁止继续提交 */
  disabled?: boolean;
  disabledReason?: string | null;
}

/** 固定底部指令输入：后续指令追加为新轮次，走 CreateTurnRequest 的 base_refs 契约 */
export function InstructionDock({
  taskId,
  disabled,
  disabledReason,
}: InstructionDockProps) {
  const queryClient = useQueryClient();
  const [value, setValue] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const idempotencyRef = useRef<{ payload: string; key: string } | null>(null);

  const submit = async (): Promise<void> => {
    const instruction = value.trim();
    if (!instruction || submitting || disabled) return;

    const payload = JSON.stringify({ instruction, base_refs: [] });
    if (idempotencyRef.current?.payload !== payload) {
      idempotencyRef.current = { payload, key: newIdempotencyKey() };
    }

    setSubmitting(true);
    setErrorMessage(null);
    try {
      const detail = await createTurn(
        taskId,
        { instruction, base_refs: [] },
        idempotencyRef.current.key,
      );
      queryClient.setQueryData<TaskDetail>(
        TASK_EVENT_QUERY_KEYS.detail(taskId),
        detail,
      );
      await queryClient.invalidateQueries({
        queryKey: TASK_EVENT_QUERY_KEYS.list,
      });
      setValue('');
      idempotencyRef.current = null;
    } catch (error) {
      setErrorMessage(
        error instanceof ContractError
          ? error.message
          : '指令提交失败，请稍后重试',
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="instruction-dock">
      {errorMessage ? (
        <Alert
          className="instruction-dock__error"
          type="error"
          showIcon
          closable
          message={errorMessage}
          onClose={() => setErrorMessage(null)}
        />
      ) : null}
      <div className="instruction-dock__row">
        <Input.TextArea
          aria-label="继续输入指令"
          placeholder="继续说明要处理的文档和期望结果"
          value={value}
          autoSize={{ minRows: 2, maxRows: 6 }}
          maxLength={8000}
          disabled={submitting || disabled}
          onChange={(event) => setValue(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
              event.preventDefault();
              void submit();
            }
          }}
        />
        <Button
          type="primary"
          icon={<SendOutlined />}
          loading={submitting}
          disabled={disabled || !value.trim()}
          onClick={() => void submit()}
        >
          发送指令
        </Button>
      </div>
      {disabled && disabledReason ? (
        <p className="instruction-dock__disabled" role="status">
          {disabledReason}
        </p>
      ) : (
        <p className="instruction-dock__hint">
          指令会追加到当前任务的新轮次，Ctrl + Enter 发送。
        </p>
      )}
    </div>
  );
}
