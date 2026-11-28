/**
 * 文件角色徽标（Design §12.4）。候选角色来自后端任务详情的 UploadedFileSummary；
 * 上传预检阶段若尚未返回角色，徽标显示为“待识别”。
 */
import { Tag } from 'antd';

import type { FileRole } from '../../lib/api/types';

const ROLE_LABELS: Readonly<Record<FileRole, string>> = {
  source_file: '源文件',
  conversion_input: '待转换',
  template: '模板',
  data_source: '数据源',
  reference_image: '参考图片',
};

const ROLE_COLORS: Readonly<Record<FileRole, string>> = {
  source_file: 'blue',
  conversion_input: 'orange',
  template: 'purple',
  data_source: 'green',
  reference_image: 'magenta',
};

export interface FileRoleBadgeProps {
  role: FileRole | null | undefined;
}

export function FileRoleBadge({ role }: FileRoleBadgeProps) {
  if (!role) {
    return <Tag color="default">待识别</Tag>;
  }
  return <Tag color={ROLE_COLORS[role]}>{ROLE_LABELS[role]}</Tag>;
}
