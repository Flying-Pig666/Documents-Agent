import type { Schemas } from '../../lib/api/types';
import { getJobStatusMeta, getJobTypeLabel, JobStatusLabel } from './jobStatus';
import './jobs.css';

type JobSummary = Schemas['JobSummary'];

export interface JobTimelineProps {
  jobs: JobSummary[];
  title?: string;
}

function isWaiting(job: JobSummary): boolean {
  return (
    job.status === 'waiting_dependency' ||
    job.dependency_state === 'waiting'
  );
}

/** T23 的最小执行时间线：只显示步骤、状态和前驱，完整 DAG 由 T65 扩展 */
export function JobTimeline({
  jobs,
  title = '执行时间线',
}: JobTimelineProps) {
  const finishedCount = jobs.filter(
    (job) => job.status === 'succeeded' || job.status === 'warning',
  ).length;

  return (
    <section className="job-timeline" aria-label={title}>
      <header className="job-timeline__header">
        <h2 className="job-timeline__heading">{title}</h2>
        {jobs.length > 0 ? (
          <span className="job-timeline__progress">
            {finishedCount}/{jobs.length} 已完成
          </span>
        ) : null}
      </header>

      {jobs.length === 0 ? (
        <p className="job-timeline__empty">
          暂无执行步骤。任务开始后，读取、转换和验证步骤会显示在这里。
        </p>
      ) : (
        <ul className="job-timeline__list">
          {jobs.map((job) => {
            const meta = getJobStatusMeta(job.status);
            return (
              <li
                key={job.job_id}
                className={`job-timeline__item job-timeline__item--${meta.tone}`}
              >
                <span className="job-timeline__marker" aria-hidden="true">
                  {meta.icon}
                </span>
                <div className="job-timeline__content">
                  <div className="job-timeline__title">
                    <span className="job-timeline__goal">{job.goal}</span>
                    <JobStatusLabel status={job.status} />
                  </div>
                  <div className="job-timeline__meta">
                    <span>{getJobTypeLabel(job.job_type)}</span>
                    {job.target_format ? (
                      <span>输出 {job.target_format}</span>
                    ) : null}
                    {job.depends_on?.length ? (
                      <span>前驱 {job.depends_on.length} 个步骤</span>
                    ) : (
                      <span>无前置步骤</span>
                    )}
                    {isWaiting(job) ? (
                      <span className="job-timeline__waiting">
                        前驱完成后才会执行
                      </span>
                    ) : null}
                  </div>
                  {job.blocked_reason ? (
                    <p className="job-timeline__blocked" role="note">
                      阻塞原因：{job.blocked_reason}
                    </p>
                  ) : null}
                  {job.warnings?.length ? (
                    <ul className="job-timeline__warnings">
                      {job.warnings.map((warning) => (
                        <li key={warning}>{warning}</li>
                      ))}
                    </ul>
                  ) : null}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
