// @vitest-environment jsdom

import { StrictMode } from 'react';
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from '@testing-library/react';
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

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((resolvePromise, rejectPromise) => {
    resolve = resolvePromise;
    reject = rejectPromise;
  });
  return { promise, resolve, reject };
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

  it('uploads files dropped onto the drag area', async () => {
    mockedUpload.mockResolvedValue(
      makeRecord({ original_name: 'dropped.docx' }),
    );
    render(<FileDock />);

    const dragArea = document.querySelector<HTMLElement>('.ant-upload-btn');
    if (!dragArea) throw new Error('drag area not found');
    const file = new File(['hello'], 'dropped.docx', {
      type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    });

    fireEvent.drop(dragArea, {
      dataTransfer: {
        files: [file],
        items: [{ kind: 'file', type: file.type, getAsFile: () => file }],
        types: ['Files'],
      },
    });

    await waitFor(() => {
      expect(mockedUpload).toHaveBeenCalledWith(file);
    });
    expect(await screen.findByText('dropped.docx')).toBeTruthy();
  });

  it('shows an unsupported file dropped onto the drag area as rejected', async () => {
    render(<FileDock />);

    const dragArea = document.querySelector<HTMLElement>('.ant-upload-btn');
    if (!dragArea) throw new Error('drag area not found');
    const file = new File(['zip'], 'archive.zip', { type: 'application/zip' });
    fireEvent.drop(dragArea, {
      dataTransfer: {
        files: [file],
        items: [{ kind: 'file', type: file.type, getAsFile: () => file }],
        types: ['Files'],
      },
    });

    expect(await screen.findByText('archive.zip')).toBeTruthy();
    expect(screen.getByText('不支持的文件格式')).toBeTruthy();
    expect(mockedUpload).not.toHaveBeenCalled();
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

  it('removes an in-flight upload and deletes its staged record when it completes', async () => {
    const upload = deferred<UploadRecord>();
    mockedUpload.mockReturnValue(upload.promise);
    render(<FileDock />);

    triggerFiles([new File(['cancel me'], 'cancel.txt', { type: 'text/plain' })]);
    const removeButton = await screen.findByRole('button', {
      name: '移除 cancel.txt',
    });
    fireEvent.click(removeButton);
    await waitFor(() => {
      expect(screen.queryByText('cancel.txt')).toBeNull();
    });

    await act(async () => {
      upload.resolve(
        makeRecord({
          upload_id: '22222222-2222-2222-2222-222222222222',
          original_name: 'cancel.txt',
        }),
      );
      await upload.promise;
    });

    await waitFor(() => {
      expect(mockedDelete).toHaveBeenCalledWith(
        '22222222-2222-2222-2222-222222222222',
      );
    });
    expect(screen.queryByText('cancel.txt')).toBeNull();
  });

  it('keeps both results when same-name same-size files have different outcomes', async () => {
    mockedUpload
      .mockRejectedValueOnce(
        new ContractError(400, 'UPLOAD_REJECTED', '第一份上传失败'),
      )
      .mockResolvedValueOnce(
        makeRecord({
          upload_id: '33333333-3333-3333-3333-333333333333',
          original_name: 'same.txt',
        }),
      );
    render(<FileDock />);

    triggerFiles([
      new File(['same'], 'same.txt', { type: 'text/plain' }),
      new File(['same'], 'same.txt', { type: 'text/plain' }),
    ]);

    await waitFor(() => {
      expect(mockedUpload).toHaveBeenCalledTimes(2);
    });
    await waitFor(() => {
      expect(screen.getAllByText('same.txt')).toHaveLength(2);
    });
    expect(screen.getByText('第一份上传失败')).toBeTruthy();
    expect(screen.getByText(/已就绪 1 \/ 2/)).toBeTruthy();
  });

  it('shows candidate roles derived from upload preflight facts', async () => {
    mockedUpload.mockResolvedValue(
      makeRecord({
        original_name: 'template.docx',
        format: 'docx',
        preflight: { template_candidate: true, warnings: [] },
      }),
    );
    render(<FileDock />);

    triggerFiles([
      new File(['template'], 'template.docx', {
        type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      }),
    ]);

    expect(await screen.findByText('模板')).toBeTruthy();
    expect(screen.getByText('源文件')).toBeTruthy();
    expect(screen.getByText('待转换')).toBeTruthy();
    expect(screen.queryByText('待识别')).toBeNull();
  });

  it('notifies the parent once for a committed item change in StrictMode', async () => {
    const onItemsChange = vi.fn();
    render(
      <StrictMode>
        <FileDock onItemsChange={onItemsChange} />
      </StrictMode>,
    );

    triggerFiles([new File(['zip'], 'archive.zip', { type: 'application/zip' })]);

    await waitFor(() => {
      expect(screen.getByText('archive.zip')).toBeTruthy();
    });
    expect(onItemsChange).toHaveBeenCalledTimes(1);
    const [items] = onItemsChange.mock.calls[0] as [
      Array<{ fileName: string; status: string }>,
    ];
    expect(items).toHaveLength(1);
    expect(items[0]?.fileName).toBe('archive.zip');
    expect(items[0]?.status).toBe('rejected');
  });

  it('does not count a non-validated upload record as ready', async () => {
    mockedUpload.mockResolvedValue(
      makeRecord({
        original_name: 'rejected.docx',
        status: 'rejected',
      }),
    );
    render(<FileDock />);

    triggerFiles([
      new File(['bad'], 'rejected.docx', {
        type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      }),
    ]);

    expect(await screen.findByText('rejected.docx')).toBeTruthy();
    expect(screen.getByText(/已就绪 0 \/ 1/)).toBeTruthy();
  });
});
