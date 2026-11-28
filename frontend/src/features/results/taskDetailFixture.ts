/**
 * 结果区测试数据构造器。
 *
 * 只被测试文件引用，不会进入生产包；这里的形状严格对齐 `backend/openapi.json`
 * 生成的 `TaskDetail`，改契约后类型检查会立刻报错。
 */

import type {
  ArtifactSummary,
  JobSummary,
  ResultGroupSummary,
  TaskDetail,
  UploadedFileSummary,
} from './contractTypes';

export const TASK_ID = '6f2c1a44-8c1e-4d21-9c1a-3b4e5f6a7b8c';
export const TURN_ID = '1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d';
export const UPLOAD_ID = '2b3c4d5e-6f7a-4b8c-9d0e-1f2a3b4c5d6e';
export const ARTIFACT_DOCX = '3c4d5e6f-7a8b-4c9d-8e0f-2a3b4c5d6e7f';
export const ARTIFACT_PDF = '4d5e6f7a-8b9c-4d0e-9f1a-3b4c5d6e7f8a';
export const ARTIFACT_PNG_SET = '5e6f7a8b-9c0d-4e1f-8a2b-4c5d6e7f8a9b';
export const ARTIFACT_PNG_A = '6f7a8b9c-0d1e-4f2a-9b3c-5d6e7f8a9b0c';
export const ARTIFACT_PNG_B = '7a8b9c0d-1e2f-4a3b-8c4d-6e7f8a9b0c1d';
export const ARTIFACT_PREVIEW = '8b9c0d1e-2f3a-4b4c-9d5e-7f8a9b0c1d2e';
export const GROUP_ID = '9c0d1e2f-3a4b-4c5d-8e6f-8a9b0c1d2e3f';
export const JOB_GENERATE = 'a0d1e2f3-4a5b-4c6d-9e7f-9a0b1c2d3e4f';
export const JOB_CONVERT = 'b1e2f3a4-5b6c-4d7e-8f8a-0b1c2d3e4f5a';
export const JOB_BLOCKED = 'c2f3a4b5-6c7d-4e8f-9a9b-1c2d3e4f5a6b';
export const JOB_READ = 'd3a4b5c6-7d8e-4f9a-8b0c-2d3e4f5a6b7c';

export const NOW = '2026-11-15T10:00:00Z';

/** 生成契约里这些字段是可选的，测试里用这两个取值器避免到处写非空断言。 */
export function artifactsOf(detail: TaskDetail): ArtifactSummary[] {
  return detail.artifacts ?? [];
}

export function jobsOf(detail: TaskDetail): JobSummary[] {
  return detail.jobs ?? [];
}

export function makeUpload(overrides: Partial<UploadedFileSummary> = {}): UploadedFileSummary {
  return {
    file_id: UPLOAD_ID,
    upload_id: UPLOAD_ID,
    original_name: '季度报告.docx',
    format: 'docx',
    size_bytes: 20480,
    sha256: 'a'.repeat(64),
    candidate_roles: [],
    selected_role: 'source_file',
    ...overrides,
  };
}

export function makeArtifact(overrides: Partial<ArtifactSummary> = {}): ArtifactSummary {
  return {
    artifact_id: ARTIFACT_DOCX,
    job_id: JOB_GENERATE,
    kind: 'result',
    format: 'docx',
    sha256: 'b'.repeat(64),
    size_bytes: 40960,
    state: 'published',
    published_at: NOW,
    ...overrides,
  };
}

export function makeJob(overrides: Partial<JobSummary> = {}): JobSummary {
  return {
    job_id: JOB_GENERATE,
    job_type: 'generate_from_scratch',
    goal: '生成季度经营报告 DOCX',
    status: 'succeeded',
    depends_on: [],
    input_refs: [],
    target_format: 'docx',
    dependency_state: 'ready',
    result_artifact_id: ARTIFACT_DOCX,
    result_group_id: null,
    result_artifact_ids: [],
    warnings: [],
    blocked_reason: null,
    ...overrides,
  };
}

export function makeGroup(overrides: Partial<ResultGroupSummary> = {}): ResultGroupSummary {
  return {
    result_group_id: GROUP_ID,
    job_id: JOB_CONVERT,
    target_format: 'png',
    label: 'PDF 页面图片',
    artifact_ids: [ARTIFACT_PNG_A, ARTIFACT_PNG_B],
    state: 'published',
    ...overrides,
  };
}

export function makeTaskDetail(overrides: Partial<TaskDetail> = {}): TaskDetail {
  return {
    task_id: TASK_ID,
    title: '季度经营报告',
    status: 'succeeded',
    current_turn_id: TURN_ID,
    aggregate: { succeeded: 2, warning: 0, failed: 0, blocked: 0 },
    turns: [
      {
        turn_id: TURN_ID,
        sequence: 1,
        instruction: '生成季度经营报告 DOCX，再转换为 PDF',
        task_kinds: ['generate_from_scratch', 'convert'],
        status: 'succeeded',
        created_at: NOW,
        started_at: NOW,
        finished_at: NOW,
      },
    ],
    jobs: [makeJob()],
    uploaded_files: [makeUpload()],
    artifacts: [makeArtifact()],
    result_groups: [],
    recent_events: [],
    created_at: NOW,
    updated_at: NOW,
    started_at: NOW,
    finished_at: NOW,
    ...overrides,
  };
}

/**
 * AC-037 场景：先生成 DOCX，再由依赖 Job 转换为 PDF。
 * 工程上必须满足：两个产物都可单独下载、有父子血缘、PDF 的转换来源是 DOCX。
 */
export function makeGenerateThenConvertDetail(
  options: { convertStatus?: JobSummary['status']; convertWarnings?: string[] } = {},
): TaskDetail {
  return makeTaskDetail({
    jobs: [
      makeJob({
        job_id: JOB_GENERATE,
        job_type: 'generate_from_scratch',
        goal: '生成季度经营报告 DOCX',
        status: 'succeeded',
        result_artifact_id: ARTIFACT_DOCX,
        target_format: 'docx',
      }),
      makeJob({
        job_id: JOB_CONVERT,
        job_type: 'convert',
        goal: '将 DOCX 转换为打印版 PDF',
        status: options.convertStatus ?? 'succeeded',
        depends_on: [JOB_GENERATE],
        input_refs: [
          { kind: 'artifact', id: ARTIFACT_DOCX, role: 'conversion_input', ordinal: 0 },
        ],
        target_format: 'pdf',
        result_artifact_id: ARTIFACT_PDF,
        warnings: options.convertWarnings ?? [],
      }),
    ],
    artifacts: [
      makeArtifact({
        artifact_id: ARTIFACT_DOCX,
        job_id: JOB_GENERATE,
        kind: 'result',
        format: 'docx',
      }),
      makeArtifact({
        artifact_id: ARTIFACT_PDF,
        job_id: JOB_CONVERT,
        kind: 'result',
        format: 'pdf',
        sha256: 'c'.repeat(64),
      }),
    ],
  });
}

/** AC-038 场景：一条分支被阻塞，另一条分支成功交付（部分成功）。 */
export function makePartialSuccessDetail(): TaskDetail {
  return makeTaskDetail({
    status: 'partial_success',
    aggregate: { succeeded: 1, warning: 0, failed: 0, blocked: 1 },
    jobs: [
      makeJob({
        job_id: JOB_GENERATE,
        goal: '生成季度经营报告 DOCX',
        status: 'succeeded',
      }),
      makeJob({
        job_id: JOB_BLOCKED,
        job_type: 'convert',
        goal: '将 DOCX 转换为 PDF',
        status: 'blocked',
        depends_on: [JOB_GENERATE],
        input_refs: [
          { kind: 'artifact', id: ARTIFACT_DOCX, role: 'conversion_input', ordinal: 0 },
        ],
        target_format: 'pdf',
        result_artifact_id: null,
        blocked_reason: '前驱产物的哈希校验失败，无法继续转换',
        dependency_state: 'blocked',
      }),
    ],
  });
}
