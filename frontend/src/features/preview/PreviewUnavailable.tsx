import { Button, Tag } from 'antd';

import type { DownloadTarget } from '../results/downloads';
import type { PreviewFailure } from './previewTypes';

export interface PreviewUnavailableProps {
  failure: PreviewFailure;
  onRetry?: () => void;
  /** 预览失败时仍然保留合规的下载入口，避免用户被卡死 */
  download?: DownloadTarget | null;
  compact?: boolean;
}

const REASON_LABEL: Record<PreviewFailure['reason'], string> = {
  invalid_artifact_id: '标识无效',
  not_available: '暂不支持预览',
  forbidden: '无权限',
  deleted: '已删除',
  malformed: '响应异常',
  network: '连接失败',
  server: '服务错误',
};

/**
 * 预览降级状态（T41 验收：预览接口错误必须有可见降级状态）。
 *
 * 展示三件事：发生了什么（原因码 + 说明）、下一步怎么做（建议）、
 * 以及可用的替代路径（重试 / 下载文件）。绝不显示空白面板或伪造预览内容。
 */
export function PreviewUnavailable({
  failure,
  onRetry,
  download = null,
  compact = false,
}: PreviewUnavailableProps) {
  return (
    <div
      className={compact ? 'preview-unavailable compact' : 'preview-unavailable'}
      role="status"
      data-testid="preview-unavailable"
      data-reason={failure.reason}
    >
      <div className="preview-unavailable-head">
        <Tag color="warning">预览降级</Tag>
        <strong>{failure.message}</strong>
        <span className="preview-unavailable-code">{REASON_LABEL[failure.reason]}</span>
      </div>
      <p className="preview-unavailable-suggestion">{failure.suggestion}</p>
      {failure.requestId !== null || failure.code !== null ? (
        <p className="preview-unavailable-trace">
          {failure.code === null ? '' : `错误码 ${failure.code}`}
          {failure.code !== null && failure.requestId !== null ? ' · ' : ''}
          {failure.requestId === null ? '' : `请求 ID ${failure.requestId}`}
        </p>
      ) : null}
      <div className="preview-unavailable-actions">
        {onRetry === undefined ? null : (
          <Button size="small" onClick={onRetry}>
            重新加载预览
          </Button>
        )}
        {download === null ? null : (
          <a className="preview-unavailable-download" href={download.href} download>
            下载文件查看
          </a>
        )}
      </div>
    </div>
  );
}
