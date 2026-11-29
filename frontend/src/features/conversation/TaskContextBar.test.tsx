// @vitest-environment jsdom

import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import {
  ARTIFACT_DOCX,
  ARTIFACT_PDF,
  makeArtifact,
  makeGenerateThenConvertDetail,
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
    expect(screen.getByText(/最新已发布结果/)).toBeTruthy();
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
});
