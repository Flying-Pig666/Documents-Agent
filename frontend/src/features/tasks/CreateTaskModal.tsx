import { useRef, useState } from 'react';
import { Alert, Form, Input, Modal } from 'antd';
import { useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';

import {
  ContractError,
  createTask,
} from '../../lib/api/client';
import { useShellStore } from '../../app/shellStore';

interface CreateTaskValues {
  instruction: string;
}

export interface CreateTaskModalProps {
  open: boolean;
  uploadIds: string[];
  onClose: () => void;
}

function newIdempotencyKey(): string {
  if (typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `task-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

export function CreateTaskModal({
  open,
  uploadIds,
  onClose,
}: CreateTaskModalProps) {
  const [form] = Form.useForm<CreateTaskValues>();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const setTaskFilter = useShellStore((state) => state.setTaskFilter);
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const idempotencyRef = useRef<{
    payload: string;
    key: string;
  } | null>(null);

  const finish = async (values: CreateTaskValues) => {
    const instruction = values.instruction.trim();
    if (!instruction) return;

    const payload = JSON.stringify({
      instruction,
      upload_ids: uploadIds,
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
      const task = await createTask(
        {
          instruction,
          upload_ids: uploadIds,
        },
        idempotencyRef.current.key,
      );
      form.resetFields();
      idempotencyRef.current = null;
      await queryClient.invalidateQueries({ queryKey: ['tasks'] });
      setTaskFilter('all');
      onClose();
      navigate(`/tasks/${task.task_id}`);
    } catch (error) {
      setErrorMessage(
        error instanceof ContractError
          ? error.message
          : '任务创建失败，请稍后重试',
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal
      open={open}
      title="新建任务"
      okText="创建任务"
      cancelText="取消"
      confirmLoading={submitting}
      destroyOnHidden
      onOk={() => form.submit()}
      onCancel={() => {
        if (submitting) return;
        setErrorMessage(null);
        form.resetFields();
        idempotencyRef.current = null;
        onClose();
      }}
    >
      {errorMessage ? (
        <Alert
          className="task-create-error"
          type="error"
          showIcon
          message={errorMessage}
        />
      ) : null}
      <Form form={form} layout="vertical" onFinish={finish}>
        <Form.Item
          name="instruction"
          label="任务指令"
          rules={[
            {
              required: true,
              whitespace: true,
              message: '请输入任务指令',
            },
          ]}
        >
          <Input.TextArea
            autoSize={{ minRows: 4, maxRows: 8 }}
            maxLength={8000}
            showCount
            placeholder="说明要处理的文档和期望结果"
          />
        </Form.Item>
      </Form>
      {uploadIds.length > 0 ? (
        <p className="task-create-uploads">
          将带入 {uploadIds.length} 个已就绪文件
        </p>
      ) : null}
    </Modal>
  );
}
