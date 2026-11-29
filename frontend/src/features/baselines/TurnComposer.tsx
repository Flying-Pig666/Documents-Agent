import { useRef, useState } from 'react';
import { SendOutlined } from '@ant-design/icons';
import { Alert, Button, Input, Segmented } from 'antd';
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
  disabled?: boolean;
  disabledReason?: string | null;
}

type TurnMode = 'read' | 'modify';

const TURN_MODE_OPTIONS: { label: string; value: TurnMode }[] = [
  { label: '读取/分析', value: 'read' },
  { label: '修改/转换', value: 'modify' },
];

function newIdempotencyKey(): string {
  if (typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  return `turn-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

export function TurnComposer({
  task,
  disabled = false,
  disabledReason,
}: TurnComposerProps) {
  const queryClient = useQueryClient();
  const candidates = listBaselineCandidates(task);
  const [mode, setMode] = useState<TurnMode>('modify');
  const [selected, setSelected] = useState<BaseRef[]>(() =>
    defaultBaselineRefs(candidates),
  );
  const [instruction, setInstruction] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const idempotencyRef = useRef<{ payload: string; key: string } | null>(null);

  const requiresBaseline = mode === 'modify';
  const check = checkBaselineForSubmit({
    requiresBaseline,
    selected,
    candidates,
  });
  const trimmedInstruction = instruction.trim();
  const canSubmit =
    !disabled &&
    check.ready &&
    trimmedInstruction.length > 0 &&
    !submitting;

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
    <section className="turn-composer" aria-label="继续处理任务">
      <div className="turn-composer__header">
        <h2 className="turn-composer__title">继续处理</h2>
        <Segmented
          aria-label="轮次类型"
          options={TURN_MODE_OPTIONS}
          value={mode}
          disabled={disabled || submitting}
          onChange={(value) => setMode(value as TurnMode)}
        />
      </div>
      <BaselineSelector
        candidates={candidates}
        value={selected}
        onChange={setSelected}
        requiresBaseline={requiresBaseline}
        disabled={submitting || disabled}
      />
      {disabled && disabledReason ? (
        <Alert
          className="turn-composer__disabled"
          type="warning"
          showIcon
          message={disabledReason}
        />
      ) : null}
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
          {mode === 'modify' ? '修改指令' : '指令'}
        </label>
        <Input.TextArea
          id="turn-instruction"
          aria-label="继续输入指令"
          value={instruction}
          onChange={(event) => setInstruction(event.target.value)}
          autoSize={{ minRows: 3, maxRows: 8 }}
          maxLength={8000}
          showCount
          disabled={submitting || disabled}
          placeholder={
            mode === 'modify'
              ? '说明本轮要修改的内容'
              : '说明本轮要读取、分析或生成的内容'
          }
        />
        <Button
          type="primary"
          htmlType="submit"
          icon={<SendOutlined />}
          loading={submitting}
          disabled={!canSubmit}
          aria-label={mode === 'modify' ? '提交修改' : '发送指令'}
        >
          {mode === 'modify' ? '提交修改' : '发送指令'}
        </Button>
      </form>
    </section>
  );
}
