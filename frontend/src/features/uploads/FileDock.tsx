/**
 * T12 上传坞（Design §12.4 自定义 FileDock）。
 *
 * 职责：拖放 / 选择 0 至 10 个文件；逐个展示上传、预检状态、大小、格式与警告；
 * 失败文件不可被选中提交；提交前可移除。组件展示基于上传事实推导的候选角色，
 * 最终角色选择和依据交互留给后续任务。
 *
 * 上传与删除复用 `lib/api/client`，不在这里硬编码接口路径。
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, Upload } from 'antd';

import {
  ContractError,
  deleteUpload,
  uploadFile,
} from '../../lib/api/client';
import type { UploadRecord } from '../../lib/api/types';
import {
  MAX_UPLOAD_COUNT,
  SUPPORTED_SUFFIXES,
  validateLocalFile,
} from './validation';
import { FileDockItem, type UploadItem } from './FileDockItem';
import { candidateRolesForUpload } from './roleCandidates';
import './uploads.css';

const ACCEPT = Object.keys(SUPPORTED_SUFFIXES).join(',');
let nextLocalFileId = 0;

function createLocalFileKey(): string {
  nextLocalFileId += 1;
  return `local-${nextLocalFileId}`;
}

function reasonFromError(error: unknown): string {
  if (error instanceof ContractError) {
    return error.message || '文件预检未通过';
  }
  return '上传失败，请稍后重试';
}

function recordToItem(record: UploadRecord): UploadItem {
  return {
    key: record.upload_id,
    fileName: record.original_name,
    sizeBytes: record.size_bytes,
    formatLabel: record.format,
    status: record.status,
    warnings: record.preflight.warnings,
    candidateRoles: candidateRolesForUpload(record),
    record,
  };
}

export interface FileDockProps {
  /** 已通过预检、可用于创建任务的上传 ID 列表由父组件读取；这里仅回传当前条目。 */
  onItemsChange?: (items: UploadItem[]) => void;
}

type ItemsUpdater = (prev: UploadItem[]) => UploadItem[];

export function FileDock({ onItemsChange }: FileDockProps) {
  const [items, setItems] = useState<UploadItem[]>([]);
  const [notice, setNotice] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const cancelledKeysRef = useRef(new Set<string>());
  const previousItemsRef = useRef(items);

  useEffect(() => {
    if (previousItemsRef.current === items) return;
    previousItemsRef.current = items;
    onItemsChange?.(items);
  }, [items, onItemsChange]);

  const emitChange = useCallback(
    (next: UploadItem[] | ItemsUpdater) => {
      setItems((prev) => {
        const resolved = typeof next === 'function' ? next(prev) : next;
        return resolved;
      });
    },
    [],
  );

  const removeItem = useCallback(
    async (key: string) => {
      const target = items.find((item) => item.key === key);
      if (!target) return;

      if (target.record) {
        // 后端未消费的暂存文件删除失败时，仍从本地列表移除，避免阻塞用户；
        // 后端 TTL 会清理过期 staging。
        await deleteUpload(target.record.upload_id).catch(() => undefined);
      } else {
        cancelledKeysRef.current.add(key);
      }
      emitChange(items.filter((item) => item.key !== key));
    },
    [items, emitChange],
  );

  const addFiles = useCallback(
    async (incoming: FileList | File[]) => {
      const files = Array.from(incoming);
      if (files.length === 0) return;

      setNotice(null);
      const room = MAX_UPLOAD_COUNT - items.length;
      if (room <= 0) {
        setNotice(`最多上传 ${MAX_UPLOAD_COUNT} 个文件`);
        return;
      }
      if (files.length > room) {
        setNotice(`最多上传 ${MAX_UPLOAD_COUNT} 个文件，已忽略超出部分`);
      }
      const acceptedFiles = files.slice(0, room);

      const pendingEntries = acceptedFiles.map((file) => ({
        file,
        key: createLocalFileKey(),
        validation: validateLocalFile(file),
      }));
      const pending: UploadItem[] = pendingEntries.map(({ file, key, validation }) => {
        if (!validation.accepted) {
          return {
            key,
            fileName: file.name,
            sizeBytes: file.size,
            formatLabel: validation.format ?? '未知',
            status: 'rejected',
            reason: validation.reason,
            localRejected: true,
          };
        }
        return {
          key,
          fileName: file.name,
          sizeBytes: file.size,
          formatLabel: validation.format ?? '未知',
          status: 'validating',
        };
      });
      emitChange([...items, ...pending]);

      for (const { file, key: pendingKey, validation } of pendingEntries) {
        if (!validation.accepted) continue;

        try {
          const record = await uploadFile(file);
          if (cancelledKeysRef.current.delete(pendingKey)) {
            await deleteUpload(record.upload_id).catch(() => undefined);
            continue;
          }
          emitChange((prev) => [
            ...prev.filter((item) => item.key !== pendingKey),
            recordToItem(record),
          ]);
        } catch (error) {
          cancelledKeysRef.current.delete(pendingKey);
          emitChange((prev) =>
            prev.map((item) =>
              item.key === pendingKey
                ? {
                    ...item,
                    status: 'rejected' as const,
                    reason: reasonFromError(error),
                    localRejected: true,
                  }
                : item,
            ),
          );
        }
      }
    },
    [items, emitChange],
  );

  const openFilePicker = () => {
    fileInputRef.current?.click();
  };

  const acceptedCount = items.filter(
    (item) =>
      !item.localRejected && item.record?.status === 'validated',
  ).length;

  return (
    <section className="file-dock" aria-label="文档上传区">
      <div className="file-dock__dropzone" onClick={openFilePicker}>
        <Upload.Dragger
          multiple
          showUploadList={false}
          openFileDialogOnClick={false}
          beforeUpload={(file, fileList) => {
            if (file === fileList[0]) void addFiles(fileList);
            return Upload.LIST_IGNORE;
          }}
        >
          <p className="file-dock__title">拖拽文件到此处，或点击选择文件</p>
          <p className="file-dock__hint">
            支持 DOCX、XLSX、PPTX、PDF、CSV、MD、TXT、PNG、JPG、JPEG、WebP，最多{' '}
            {MAX_UPLOAD_COUNT} 个
          </p>
        </Upload.Dragger>
      </div>

      {notice ? (
        <Alert className="file-dock__notice" type="warning" showIcon message={notice} />
      ) : null}

      {items.length > 0 ? (
        <>
          <ul className="file-dock__list">
            {items.map((item) => (
              <FileDockItem key={item.key} item={item} onRemove={removeItem} />
            ))}
          </ul>
          <p className="file-dock__summary">
            已就绪 {acceptedCount} / {items.length} 个文件
          </p>
        </>
      ) : null}

      <input
        ref={fileInputRef}
        data-testid="file-upload-input"
        type="file"
        accept={ACCEPT}
        multiple
        hidden
        onChange={(event) => {
          if (event.target.files) void addFiles(event.target.files);
          event.target.value = '';
        }}
      />
    </section>
  );
}
