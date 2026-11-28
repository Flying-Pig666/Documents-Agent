/**
 * T12 上传前的本地浅校验。
 * 口径与后端 `uploads` 应用服务保持一致：扩展名、文件数量、大小限制；
 * 内容头、可解析性与安全性仍以后端预检（preflight）为准，前端不伪造校验结论。
 */
import type { SupportedFormat } from '../../lib/api/types';

/** 每个任务最多上传 10 个文件（Requirements §5.1）。 */
export const MAX_UPLOAD_COUNT = 10;

/** 普通文件 50 MB；Markdown / TXT 文本文件 2 MB。 */
export const MAX_BYTES_GENERAL = 50 * 1024 * 1024;
export const MAX_BYTES_TEXT = 2 * 1024 * 1024;

/** 后端支持的扩展名 -> 契约格式枚举。 */
export const SUPPORTED_SUFFIXES: Readonly<Record<string, SupportedFormat>> = {
  '.docx': 'docx',
  '.xlsx': 'xlsx',
  '.pptx': 'pptx',
  '.pdf': 'pdf',
  '.csv': 'csv',
  '.md': 'md',
  '.txt': 'txt',
  '.png': 'png',
  '.jpg': 'jpeg',
  '.jpeg': 'jpeg',
  '.webp': 'webp',
};

/** 旧版 Office、宏格式在入口处直接拒绝。 */
const REJECTED_SUFFIXES = new Set(['.doc', '.xls', '.ppt', '.docm', '.xlsm', '.pptm']);

const TEXT_FORMATS: ReadonlySet<SupportedFormat> = new Set(['md', 'txt']);

export interface UploadValidation {
  format: SupportedFormat | null;
  /** 本地浅校验结论；失败文件不能被选中提交。 */
  accepted: boolean;
  reason: string | null;
}

export function suffixOf(name: string): string {
  const idx = name.lastIndexOf('.');
  return idx >= 0 ? name.slice(idx).toLowerCase() : '';
}

export function maxBytesFor(format: SupportedFormat): number {
  return TEXT_FORMATS.has(format) ? MAX_BYTES_TEXT : MAX_BYTES_GENERAL;
}

/** 校验单个文件的扩展名与大小；内容校验留给后端预检。 */
export function validateLocalFile(file: File): UploadValidation {
  const suffix = suffixOf(file.name);

  if (REJECTED_SUFFIXES.has(suffix)) {
    return {
      format: null,
      accepted: false,
      reason: '旧版 Office 或宏文件不支持，请上传新版格式',
    };
  }

  const format = SUPPORTED_SUFFIXES[suffix] ?? null;
  if (!format) {
    return {
      format: null,
      accepted: false,
      reason: '不支持的文件格式',
    };
  }

  const limit = maxBytesFor(format);
  if (file.size > limit) {
    const limitLabel = format === 'md' || format === 'txt' ? '2 MB' : '50 MB';
    return {
      format,
      accepted: false,
      reason: `文件超过 ${limitLabel} 大小限制`,
    };
  }

  return { format, accepted: true, reason: null };
}

/** 字节数格式化为紧凑可读字符串。 */
export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  const units = ['KB', 'MB', 'GB'];
  let value = bytes / 1024;
  let unitIndex = 0;
  while (value >= 1024 && unitIndex < units.length - 1) {
    value /= 1024;
    unitIndex += 1;
  }
  return `${value.toFixed(value >= 100 ? 0 : 1)} ${units[unitIndex]}`;
}
