import { useRef, useState } from 'react';
import { SendOutlined } from '@ant-design/icons';
import { Alert, Button, Input } from 'antd';
import { useQueryClient } from '@tanstack/react-query';

import { TASK_EVENT_QUERY_KEYS } from '../../lib/sse/taskEvents';
import {
  ContractError,
  createTurn,
} from '../../lib/api/client';
import type { BaseRef, TaskDetail } from '../../lib/api/types';
import { BaselineSelector } from './BaselineSelector';
import {
  checkBaselineForSubmit,
  defaultBaselineRefs,
  listBaselineCandidates,
} from './baselines';

export interface TurnComposerProps {
  task: TaskDetail;
}

function newIdempotencyKey(): string {
  if (typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  return `turn-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

export function TurnComposer({ task }: TurnComposerProps) {
  const queryClient = useQueryClient();
  const candidates = listBaselineCandidates(task);
  const [selected, setSelected] = useState<BaseRef[]>(() =>
    defaultBaselineRefs(candidates),
  );
  const [instruction, setInstruction] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const idempotencyRef = useRef<{ payload: string; key: string } | null>(null);

  const check = checkBaselineForSubmit({
    requiresBaseline: true,
    selected,
    candidates,
  });
  const trimmedInstruction = instruction.trim();
  const canSubmit = check.ready && trimmedInstruction.length > 0 && !submitting;

  const submit = async () => {
    if (!canSubmit) return;

    const payload = JSON.stringify({
      instruction: trimmedInstruction,
      base_refs: check.refs,
    });
    if (idempotencyRef.current?.payload !== payload) {
      idempotencyRef.current = {
        payload,
        key: newIdempotencyKey(),
      };
    }

    setSubmitting(true);
    setErrorMessage(null);
    try {
      const updated = await createTurn(
        task.task_id,
        {
          instruction: trimmedInstruction,
          base_refs: check.refs,
        },
        idempotencyRef.current.key,
      );
      queryClient.setQueryData(
        TASK_EVENT_QUERY_KEYS.detail(task.task_id),
        updated,
      );
      await queryClient.invalidateQueries({ queryKey: TASK_EVENT_QUERY_KEYS.list });
      setInstruction('');
      idempotencyRef.current = null;
    } catch (error) {
      setErrorMessage(
        error instanceof ContractError
          ? error.message
          : '后续指令提交失败，请稍后重试',
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section className="turn-composer" aria-label="继续修改任务">
      <h2 className="turn-composer__title">继续修改</h2>
      <BaselineSelector
        candidates={candidates}
        value={selected}
        onChange={setSelected}
        requiresBaseline
        disabled={submitting}
      />
      {errorMessage ? (
        <Alert type="error" showIcon message={errorMessage} />
      ) : null}
      <form
        className="turn-composer__form"
        onSubmit={(event) => {
          event.preventDefault();
          void submit();
        }}
      >
        <label className="turn-composer__label" htmlFor="turn-instruction">
          修改指令
        </label>
        <Input.TextArea
          id="turn-instruction"
          value={instruction}
          onChange={(event) => setInstruction(event.target.value)}
          autoSize={{ minRows: 3, maxRows: 8 }}
          maxLength={8000}
          showCount
          disabled={submitting}
          placeholder="说明本轮要修改的内容"
        />
        <Button
          type="primary"
          htmlType="submit"
          icon={<SendOutlined />}
          loading={submitting}
          disabled={!canSubmit}
          aria-label="提交修改"
        >
          提交修改
        </Button>
      </form>
    </section>
  );
}
