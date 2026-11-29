import { DownloadOutlined, EyeOutlined } from '@ant-design/icons';
import { Button, Tag } from 'antd';

import type {
  SupportedFormat,
  TaskDetail,
} from '../../lib/api/types';
import { listBaselineCandidates } from '../baselines/baselines';
import type { DownloadTarget } from '../results/downloads';
import { buildTaskResultModel } from '../results/resultModel';
import { TaskStatusLabel } from '../tasks/taskStatus';

export interface CurrentWorkingCopyView {
  artifactId: string | null;
  label: string;
  format: SupportedFormat | null;
  sourceLabel: '最新已发布结果' | '原件' | '等待选择基准';
  download: DownloadTarget | null;
}

export interface TaskContextModel {
  completedJobs: number;
  totalJobs: number;
  activeJobs: number;
  failedJobs: number;
  blockedJobs: number;
  warnings: number;
  deliverableResults: number;
  hasDeliverable: boolean;
  workingCopy: CurrentWorkingCopyView | null;
}

export function buildTaskContextModel(
  detail: TaskDetail,
): TaskContextModel {
  const resultModel = buildTaskResultModel(detail);
  const candidates = listBaselineCandidates(detail);
  const latestArtifact = candidates.find(
    (candidate) => candidate.origin === 'artifact',
  );
  const original = candidates.find(
    (candidate) => candidate.origin === 'uploaded_file',
  );
  const originals = candidates.filter(
    (candidate) => candidate.origin === 'uploaded_file',
  );

  let workingCopy: CurrentWorkingCopyView | null = null;
  if (latestArtifact) {
    const artifactView = [
      ...resultModel.results,
      ...resultModel.intermediates,
      ...resultModel.pending,
    ].find((view) => view.artifactId === latestArtifact.ref.id);
    workingCopy = {
      artifactId: latestArtifact.ref.id,
      label: artifactView?.label ?? latestArtifact.label,
      format: latestArtifact.format,
      sourceLabel: '最新已发布结果',
      download: artifactView?.download ?? null,
    };
  } else if (originals.length > 1) {
    workingCopy = {
      artifactId: null,
      label: `${originals.length} 个原件可选`,
      format: null,
      sourceLabel: '等待选择基准',
      download: null,
    };
  } else if (original) {
    workingCopy = {
      artifactId: null,
      label: original.label,
      format: original.format,
      sourceLabel: '原件',
      download: null,
    };
  }

  const completedJobs = resultModel.jobs.filter(
    (job) => job.status === 'succeeded' || job.status === 'warning',
  ).length;
  const blockedJobs = resultModel.blockedJobs.length;
  const failedJobs = resultModel.failedJobs.length;
  const activeJobs =
    resultModel.jobs.length -
    completedJobs -
    blockedJobs -
    failedJobs;

  return {
    completedJobs,
    totalJobs: resultModel.jobs.length,
    activeJobs: Math.max(0, activeJobs),
    failedJobs,
    blockedJobs,
    warnings: resultModel.warnings.length,
    deliverableResults:
      resultModel.results.filter((view) => view.deliverable).length +
      resultModel.intermediates.filter((view) => view.deliverable).length +
      resultModel.groups.filter((group) => group.deliverable).length,
    hasDeliverable: resultModel.hasDeliverable,
    workingCopy,
  };
}

export interface TaskContextBarProps {
  detail: TaskDetail;
  onViewResults?: (artifactId: string | null) => void;
}

export function TaskContextBar({
  detail,
  onViewResults,
}: TaskContextBarProps) {
  const model = buildTaskContextModel(detail);
  const progress = [
    `${model.completedJobs}/${model.totalJobs} 个步骤完成`,
    model.activeJobs > 0 ? `${model.activeJobs} 个进行中` : null,
    model.blockedJobs > 0 ? `${model.blockedJobs} 个阻塞` : null,
    model.failedJobs > 0 ? `${model.failedJobs} 个失败` : null,
    model.warnings > 0 ? `${model.warnings} 个警告` : null,
  ].filter((part): part is string => part !== null);

  return (
    <section className="task-context-bar" aria-label="任务上下文">
      <div className="task-context-bar__overview">
        <div className="task-context-bar__status">
          <TaskStatusLabel status={detail.status} />
          <strong>{progress[0]}</strong>
          <span>{progress.slice(1).join(' · ') || '没有异常步骤'}</span>
        </div>
        <span className="task-context-bar__result-count">
          可交付结果 {model.deliverableResults} 个
        </span>
      </div>

      <div className="task-context-bar__working">
        <div className="task-context-bar__working-copy">
          <h2 className="task-context-bar__title">当前工作副本</h2>
          {model.workingCopy === null ? (
            <span className="task-context-bar__empty">
              从零生成任务尚无工作副本
            </span>
          ) : (
            <>
              <strong title={model.workingCopy.label}>
                {model.workingCopy.label}
              </strong>
              <span className="task-context-bar__meta">
                <span>{model.workingCopy.sourceLabel}</span>
                {model.workingCopy.format ? (
                  <Tag>{model.workingCopy.format.toUpperCase()}</Tag>
                ) : null}
              </span>
            </>
          )}
        </div>

        <div className="task-context-bar__actions">
          {model.workingCopy?.download ? (
            <a
              className="result-download"
              href={model.workingCopy.download.href}
              download
            >
              <DownloadOutlined />
              下载当前版本
            </a>
          ) : null}
          {onViewResults && model.hasDeliverable ? (
            <Button
              size="small"
              icon={<EyeOutlined />}
              onClick={() =>
                onViewResults(model.workingCopy?.artifactId ?? null)
              }
            >
              查看结果
            </Button>
          ) : null}
        </div>
      </div>
    </section>
  );
}
