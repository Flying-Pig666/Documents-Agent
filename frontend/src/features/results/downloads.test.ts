import { describe, expect, it } from 'vitest';

import {
  DownloadUnavailableError,
  artifactDownloadTarget,
  resultGroupDownloadTarget,
  taskArchiveTarget,
  tryDownloadTarget,
} from './downloads';
import {
  ARTIFACT_DOCX,
  GROUP_ID,
  TASK_ID,
  makeArtifact,
  makeGroup,
} from './taskDetailFixture';

describe('下载入口（FE4 只使用 UUID，不拼路径）', () => {
  it('已发布产物生成单产物下载地址', () => {
    const target = artifactDownloadTarget(makeArtifact(), { label: '季度报告' });
    expect(target.href).toBe(`/api/v1/artifacts/${ARTIFACT_DOCX}/download`);
    expect(target.kind).toBe('artifact');
    expect(target.label).toBe('季度报告');
  });

  it('未发布或不可交付的产物直接拒绝生成入口', () => {
    expect(() => artifactDownloadTarget(makeArtifact({ state: 'staged' }))).toThrow(
      DownloadUnavailableError,
    );
    expect(() =>
      artifactDownloadTarget(makeArtifact({ kind: 'preview', state: 'published' })),
    ).toThrow(DownloadUnavailableError);
    expect(tryDownloadTarget(() => artifactDownloadTarget(makeArtifact({ state: 'deleted' })))).toBeNull();
  });

  it('非 UUID 标识被拒绝，避免把文件名当 ID 用', () => {
    expect(() =>
      artifactDownloadTarget(makeArtifact({ artifact_id: '报告.docx' as never })),
    ).toThrow(DownloadUnavailableError);
    expect(() => taskArchiveTarget('example-task')).toThrow(DownloadUnavailableError);
  });

  it('结果组下载需要已发布且非空', () => {
    expect(resultGroupDownloadTarget(makeGroup()).href).toBe(
      `/api/v1/result-groups/${GROUP_ID}/download`,
    );
    expect(() => resultGroupDownloadTarget(makeGroup({ state: 'staged' }))).toThrow(
      DownloadUnavailableError,
    );
    expect(() => resultGroupDownloadTarget(makeGroup({ artifact_ids: [] }))).toThrow(
      DownloadUnavailableError,
    );
  });

  it('任务批量下载带警告信息，便于在按钮附近展示', () => {
    const target = taskArchiveTarget(TASK_ID, { warnings: ['PDF 字体回退'] });
    expect(target.href).toBe(`/api/v1/tasks/${TASK_ID}/archive`);
    expect(target.warnings).toEqual(['PDF 字体回退']);
  });
});
