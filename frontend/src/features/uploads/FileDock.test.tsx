// @vitest-environment jsdom

import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ContractError } from '../../lib/api/client';
import type { UploadRecord } from '../../lib/api/types';
import { FileDock } from './FileDock';

vi.mock('../../lib/api/client', () => ({
  ContractError: class extends Error {
    constructor(
      readonly status: number,
      readonly code: string,
      message: string,
    ) {
      super(message);
    }
  },
  uploadFile: vi.fn(),
  deleteUpload: vi.fn().mockResolvedValue(undefined),
}));

import { deleteUpload, uploadFile } from '../../lib/api/client';

const mockedUpload = vi.mocked(uploadFile);
const mockedDelete = vi.mocked(deleteUpload);

function makeRecord(overrides: Partial<UploadRecord> = {}): UploadRecord {
  return {
    upload_id: '11111111-1111-1111-1111-111111111111',
    original_name: 'report.docx',
    format: 'docx',
    size_bytes: 2048,
    sha256: 'abc',
    status: 'validated',
    preflight: { template_candidate: false, warnings: [] },
    expires_at: null,
    ...overrides,
  } as UploadRecord;
}

function pickHiddenInput(): HTMLInputElement {
  const inputs = Array.from(document.querySelectorAll<HTMLInputElement>('input[type="file"][multiple]'));
  const input = inputs.find((el) => el.hasAttribute('hidden')) ?? inputs[inputs.length - 1];
  if (!input) throw new Error('file input not found');
  return input;
}

function triggerFiles(files: File[]) {
  const input = pickHiddenInput();
  Object.defineProperty(input, 'files', { value: files, configurable: true });
  input.dispatchEvent(new Event('change', { bubbles: true }));
}

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe('FileDock', () => {
  it('uploads a supported file and shows the validated state', async () => {
    mockedUpload.mockResolvedValue(makeRecord());
    render(<FileDock />);

    triggerFiles([new File(['hello'], 'report.docx', { type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' })]);

    await waitFor(() => {
      expect(screen.getByText('report.docx')).toBeTruthy();
    });
    expect(await screen.findByText('预检通过')).toBeTruthy();
    expect(screen.getByText(/已就绪 1 \/ 1/)).toBeTruthy();
    expect(mockedUpload).toHaveBeenCalledTimes(1);
  });

  it('marks an unsupported file as rejected and keeps it out of the ready count', async () => {
    render(<FileDock />);

    triggerFiles([new File(['x'], 'archive.zip', { type: 'application/zip' })]);

    await waitFor(() => {
      expect(screen.getByText('archive.zip')).toBeTruthy();
    });
    expect(screen.getByText('不支持的文件格式')).toBeTruthy();
    expect(screen.getByText(/已就绪 0 \/ 1/)).toBeTruthy();
    expect(mockedUpload).not.toHaveBeenCalled();
  });

  it('surfaces a backend rejection reason for an uploaded file that fails preflight', async () => {
    mockedUpload.mockRejectedValue(
      new ContractError(422, 'UPLOAD_REJECTED', '文件扩展名与 MIME 类型不一致'),
    );
    render(<FileDock />);

    triggerFiles([new File(['x'], 'note.txt', { type: 'text/plain' })]);

    await waitFor(() => {
      expect(screen.getByText('文件扩展名与 MIME 类型不一致')).toBeTruthy();
    });
    expect(screen.getByText(/已就绪 0 \/ 1/)).toBeTruthy();
  });

  it('removes a staged file and calls the delete API', async () => {
    mockedUpload.mockResolvedValue(makeRecord());
    render(<FileDock />);

    triggerFiles([new File(['hello'], 'report.docx', { type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' })]);
    await screen.findByText('report.docx');

    const removeButton = await screen.findByRole('button', { name: '移除 report.docx' });
    removeButton.click();

    await waitFor(() => {
      expect(screen.queryByText('report.docx')).toBeNull();
    });
    expect(mockedDelete).toHaveBeenCalledWith('11111111-1111-1111-1111-111111111111');
  });
});
