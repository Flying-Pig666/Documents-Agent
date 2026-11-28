import { describe, expect, it } from 'vitest';

import {
  buildTaskResultModel,
  previewCandidates,
} from './resultModel';
import {
  ARTIFACT_DOCX,
  ARTIFACT_PDF,
  ARTIFACT_PNG_A,
  ARTIFACT_PNG_B,
  GROUP_ID,
  JOB_BLOCKED,
  JOB_CONVERT,
  UPLOAD_ID,
  makeArtifact,
  makeGenerateThenConvertDetail,
  makeGroup,
  makeJob,
  makePartialSuccessDetail,
  makeTaskDetail,
} from './taskDetailFixture';

describe('结果区聚合模型（T68）', () => {
  it('AC-037：生成后转换的两个产物都有下载入口，并带转换摘要', () => {
    const model = buildTaskResultModel(makeGenerateThenConvertDetail());
    expect(model.results).toHaveLength(2);

    const pdf = model.results.find((view) => view.artifactId === ARTIFACT_PDF);
    const docx = model.results.find((view) => view.artifactId === ARTIFACT_DOCX);
    expect(pdf?.download?.href).toBe(`/api/v1/artifacts/${ARTIFACT_PDF}/download`);
    expect(docx?.download?.href).toBe(`/api/v1/artifacts/${ARTIFACT_DOCX}/download`);
    expect(pdf?.relationLabel).toBe('依赖产物 · 转换结果');
    expect(pdf?.conversion).toEqual({ sourceFormat: 'docx', targetFormat: 'pdf' });
    expect(pdf?.ancestors.map((step) => step.nodeId)).toContain(ARTIFACT_DOCX);
    expect(model.hasDeliverable).toBe(true);
    expect(model.archive?.href).toBe(`/api/v1/tasks/${model.taskId}/archive`);
  });

  it('AC-044：前驱警告沿依赖链传播，并在结果卡上持续可见', () => {
    const model = buildTaskResultModel(
      makeGenerateThenConvertDetail({
        convertStatus: 'warning',
        convertWarnings: ['第 2 页字体回退，版式可能有偏移'],
      }),
    );
    const pdf = model.results.find((view) => view.artifactId === ARTIFACT_PDF);
    expect(pdf?.warnings).toContain('第 2 页字体回退，版式可能有偏移');
    // 警告状态下依然允许下载，但警告必须同时出现在任务级常驻区
    expect(pdf?.download).not.toBeNull();
    expect(model.warnings.map((warning) => warning.message)).toContain(
      '第 2 页字体回退，版式可能有偏移',
    );
    expect(model.results.find((view) => view.artifactId === ARTIFACT_PDF)?.jobStatus).toBe(
      'warning',
    );
  });

  it('AC-038：被阻塞 Job 不产生下载入口，只给原因', () => {
    const model = buildTaskResultModel(makePartialSuccessDetail());
    expect(model.blockedJobs).toHaveLength(1);
    const blocked = model.blockedJobs[0];
    expect(blocked.jobId).toBe(JOB_BLOCKED);
    expect(blocked.blockedReason).toContain('哈希校验失败');
    expect(blocked.deliveryState).toBe('blocked');
    expect(blocked.hasDeliverable).toBe(false);
    // 成功分支仍可下载
    expect(model.results).toHaveLength(1);
    expect(model.results[0].download).not.toBeNull();
    expect(model.warnings.some((warning) => warning.message.includes('被阻塞'))).toBe(true);
  });

  it('未发布产物进入警告区且没有下载入口', () => {
    const model = buildTaskResultModel(
      makeTaskDetail({
        status: 'running',
        artifacts: [makeArtifact({ state: 'staged' })],
        jobs: [makeJob({ status: 'validating', result_artifact_id: ARTIFACT_DOCX })],
      }),
    );
    expect(model.results[0].download).toBeNull();
    expect(model.results[0].warnings.join()).toContain('暂存状态');
    expect(model.hasDeliverable).toBe(false);
    expect(model.archive).toBeNull();
  });

  it('纯读取 Job 成功但没有产物时不提供下载', () => {
    const model = buildTaskResultModel(
      makeTaskDetail({
        artifacts: [],
        uploaded_files: [],
        jobs: [
          makeJob({
            job_type: 'read',
            goal: '读取 CSV 并统计',
            status: 'succeeded',
            result_artifact_id: null,
            result_artifact_ids: [],
          }),
        ],
      }),
    );
    expect(model.results).toEqual([]);
    expect(model.jobs[0].deliveryState).toBe('no-file');
    expect(model.hasDeliverable).toBe(false);
    expect(model.archive).toBeNull();
  });

  it('中间产物单独成区，仍然可下载（FR-DLV-008）', () => {
    const model = buildTaskResultModel(
      makeTaskDetail({
        artifacts: [
          makeArtifact({ artifact_id: ARTIFACT_DOCX, kind: 'intermediate', format: 'docx' }),
          makeArtifact({ artifact_id: ARTIFACT_PDF, kind: 'result', format: 'pdf' }),
        ],
        jobs: [
          makeJob({ job_id: JOB_CONVERT, job_type: 'convert', result_artifact_id: ARTIFACT_PDF }),
        ],
      }),
    );
    expect(model.results.map((view) => view.artifactId)).toEqual([ARTIFACT_PDF]);
    expect(model.intermediates.map((view) => view.artifactId)).toEqual([ARTIFACT_DOCX]);
    expect(model.intermediates[0].download).not.toBeNull();
  });

  it('多文件结果集保留顺序并提供 ZIP 下载', () => {
    const model = buildTaskResultModel(
      makeTaskDetail({
        artifacts: [
          makeArtifact({ artifact_id: ARTIFACT_PNG_A, kind: 'result', format: 'png' }),
          makeArtifact({ artifact_id: ARTIFACT_PNG_B, kind: 'result', format: 'png' }),
        ],
        result_groups: [makeGroup()],
        jobs: [
          makeJob({
            job_id: JOB_CONVERT,
            job_type: 'convert',
            target_format: 'png',
            result_artifact_id: null,
            result_group_id: GROUP_ID,
            result_artifact_ids: [ARTIFACT_PNG_A, ARTIFACT_PNG_B],
          }),
        ],
      }),
    );
    expect(model.groups).toHaveLength(1);
    expect(model.groups[0].artifactIds).toEqual([ARTIFACT_PNG_A, ARTIFACT_PNG_B]);
    expect(model.groups[0].download?.href).toBe(`/api/v1/result-groups/${GROUP_ID}/download`);
    expect(model.groups[0].ordinal).toBe(0);
  });

  it('验证摘要读取 validation.finished 事件，只展示已有证据', () => {
    const model = buildTaskResultModel(
      makeTaskDetail({
        recent_events: [
          {
            event_id: 12,
            type: 'validation.finished',
            message: '渲染验证通过，未发现溢出',
            severity: 'passed',
            created_at: '2026-11-15T10:02:00Z',
          },
          {
            event_id: 13,
            type: 'job.status',
            message: 'Job 状态变化',
            severity: 'info',
            created_at: '2026-11-15T10:02:10Z',
          },
        ],
      }),
    );
    expect(model.validation).toHaveLength(1);
    expect(model.validation[0].message).toContain('渲染验证通过');
    expect(model.aggregate['succeeded']).toBe(2);
  });

  it('原稿与结果都进入预览候选，原稿不当作结果产物', () => {
    const model = buildTaskResultModel(makeGenerateThenConvertDetail());
    const candidates = previewCandidates(model);
    expect(candidates.results.map((view) => view.artifactId).sort()).toEqual(
      [ARTIFACT_DOCX, ARTIFACT_PDF].sort(),
    );
    expect(candidates.originals.map((step) => step.nodeId)).toEqual([UPLOAD_ID]);
  });

  it('脏数据不抛错：缺字段、空聚合、孤儿产物', () => {
    const detail = makeTaskDetail();
    expect(() =>
      buildTaskResultModel({
        ...detail,
        aggregate: { succeeded: 'x', warning: null } as never,
        jobs: [],
        artifacts: [],
        result_groups: [],
        recent_events: [],
      }),
    ).not.toThrow();

    const emptyAggregate = buildTaskResultModel({
      ...detail,
      aggregate: {} as never,
      artifacts: [],
      jobs: [],
    });
    expect(emptyAggregate.aggregate).toEqual({});
    expect(emptyAggregate.results).toEqual([]);
    expect(emptyAggregate.hasDeliverable).toBe(false);

    // 产物存在但 Job 缺失：仍然列出（产物已发布），只是没有 Job 状态可显示
    const orphan = buildTaskResultModel({ ...detail, jobs: [] });
    expect(orphan.results).toHaveLength(1);
    expect(orphan.results[0].jobStatus).toBeNull();
    expect(orphan.results[0].download).not.toBeNull();
  });
});
