// @vitest-environment jsdom

import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import {
  ARTIFACT_DOCX,
  ARTIFACT_PDF,
  JOB_CONVERT,
  makeArtifact,
  makeGenerateThenConvertDetail,
  makeJob,
  makePartialSuccessDetail,
  makeTaskDetail,
  makeUpload,
} from '../results/taskDetailFixture';
import { TaskContextBar } from './TaskContextBar';

afterEach(cleanup);

describe('TaskContextBar', () => {
  it('shows the latest published working copy and its download', () => {
    const detail = makeGenerateThenConvertDetail();
    const withPublishedTimes = {
      ...detail,
      artifacts: (detail.artifacts ?? []).map((artifact) =>
        artifact.artifact_id === ARTIFACT_DOCX
          ? { ...artifact, published_at: '2026-11-15T09:00:00Z' }
          : { ...artifact, published_at: '2026-11-15T10:00:00Z' },
      ),
    };

    render(
      <TaskContextBar
        detail={withPublishedTimes}
        onViewResults={vi.fn()}
      />,
    );

    expect(screen.getByLabelText('任务上下文')).toBeTruthy();
    expect(screen.getByLabelText('状态：已完成')).toBeTruthy();
    expect(screen.getByText('2/2 个步骤完成')).toBeTruthy();
    expect(
      screen.getByRole('heading', { name: '当前工作副本' }),
    ).toBeTruthy();
    expect(screen.getByText('将 DOCX 转换为打印版 PDF')).toBeTruthy();
    expect(screen.getByText(/最新已发布交付物/)).toBeTruthy();
    expect(
      screen.getByRole('link', { name: /下载当前版本/ }).getAttribute(
        'href',
      ),
    ).toBe(`/api/v1/artifacts/${ARTIFACT_PDF}/download`);
  });

  it('keeps partial success, blocked work and usable downloads visible', () => {
    render(
      <TaskContextBar
        detail={makePartialSuccessDetail()}
        onViewResults={vi.fn()}
      />,
    );

    expect(screen.getByLabelText('状态：部分成功')).toBeTruthy();
    expect(screen.getByText('1/2 个步骤完成')).toBeTruthy();
    expect(screen.getByText(/1 个阻塞/)).toBeTruthy();
    expect(screen.queryByText(/个警告/)).toBeNull();
    expect(
      screen.getByRole('link', { name: /下载当前版本/ }).getAttribute(
        'href',
      ),
    ).toBe(`/api/v1/artifacts/${ARTIFACT_DOCX}/download`);
    expect(
      screen.queryByRole('link', {
        name: /PDF.*下载|下载.*PDF/,
      }),
    ).toBeNull();
  });

  it('falls back to the original and never offers a staged download', () => {
    const detail = makeTaskDetail({
      status: 'running',
      artifacts: [
        makeArtifact({
          state: 'staged',
          published_at: null,
        }),
      ],
    });

    render(<TaskContextBar detail={detail} />);

    expect(screen.getByText('原件')).toBeTruthy();
    expect(screen.getByText('季度报告.docx')).toBeTruthy();
    expect(screen.queryByRole('link', { name: /下载/ })).toBeNull();
    expect(screen.queryByRole('button', { name: /查看结果/ })).toBeNull();
  });

  it('does not present one of several originals as the working copy', () => {
    render(
      <TaskContextBar
        detail={makeTaskDetail({
          status: 'running',
          artifacts: [],
          uploaded_files: [
            makeUpload(),
            makeUpload({
              file_id: 'ffffffff-ffff-4fff-8fff-ffffffffffff',
              upload_id: 'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee',
              original_name: '补充数据.xlsx',
              format: 'xlsx',
            }),
          ],
        })}
      />,
    );

    expect(screen.getByText('2 个原件可选')).toBeTruthy();
    expect(screen.getByText('等待选择基准')).toBeTruthy();
    expect(screen.queryByText('季度报告.docx')).toBeNull();
  });

  it('uses a newer published intermediate instead of an older result', () => {
    const intermediateId = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
    const detail = makeGenerateThenConvertDetail();
    render(
      <TaskContextBar
        detail={{
          ...detail,
          artifacts: [
            ...(detail.artifacts ?? []).map((artifact) => ({
              ...artifact,
              published_at: '2026-11-15T09:00:00Z',
            })),
            makeArtifact({
              artifact_id: intermediateId,
              job_id: JOB_CONVERT,
              kind: 'intermediate',
              format: 'docx',
              published_at: '2026-11-15T11:00:00Z',
            }),
          ],
        }}
      />,
    );

    expect(screen.getByText('最新已发布交付物')).toBeTruthy();
    expect(
      screen.getByRole('link', { name: /下载当前版本/ }).getAttribute(
        'href',
      ),
    ).toBe(`/api/v1/artifacts/${intermediateId}/download`);
  });

  it('keeps interrupted steps separate from failed steps', () => {
    render(
      <TaskContextBar
        detail={makeTaskDetail({
          status: 'interrupted',
          jobs: [
            makeJob({
              status: 'interrupted',
            }),
          ],
        })}
      />,
    );

    expect(screen.getByText(/1 个中断/)).toBeTruthy();
    expect(screen.queryByText(/个失败/)).toBeNull();
  });

  it('shows download warnings next to the current download action', () => {
    const detail = makeGenerateThenConvertDetail({
      convertStatus: 'warning',
      convertWarnings: ['第 2 页字体回退，版式可能有偏移'],
    });
    render(
      <TaskContextBar
        detail={{
          ...detail,
          artifacts: (detail.artifacts ?? []).map((artifact) => ({
            ...artifact,
            published_at:
              artifact.artifact_id === ARTIFACT_PDF
                ? '2026-11-15T10:00:00Z'
                : '2026-11-15T09:00:00Z',
          })),
        }}
      />,
    );

    const download = screen.getByRole('link', {
      name: /下载当前版本/,
    });
    const working = screen.getByLabelText('当前工作副本与操作');
    expect(download).toBeTruthy();
    expect(
      within(working).getByText('第 2 页字体回退，版式可能有偏移'),
    ).toBeTruthy();
  });

  it('can focus a group-only result without inventing an artifact id', () => {
    const onViewResults = vi.fn();
    const groupId = 'dddddddd-dddd-4ddd-8ddd-dddddddddddd';
    render(
      <TaskContextBar
        detail={makeTaskDetail({
          artifacts: [],
          jobs: [
            makeJob({
              result_artifact_id: null,
              result_group_id: groupId,
            }),
          ],
          result_groups: [
            {
              result_group_id: groupId,
              job_id: makeJob().job_id,
              target_format: 'png',
              label: '页面图片',
              artifact_ids: [ARTIFACT_DOCX, ARTIFACT_PDF],
              state: 'published',
            },
          ],
        })}
        onViewResults={onViewResults}
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: /查看结果/ }));
    expect(onViewResults).toHaveBeenCalledWith(null);
  });
});
