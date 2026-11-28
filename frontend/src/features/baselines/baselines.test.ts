import { describe, expect, it } from 'vitest';

import type { TaskDetail } from '../../lib/api/types';
import {
  checkBaselineForSubmit,
  defaultBaselineRefs,
  hasAnyCandidate,
  isValidBaseline,
  listBaselineCandidates,
  validSelectedRefs,
} from './baselines';

function makeDetail(overrides: Partial<TaskDetail> = {}): TaskDetail {
  return {
    task_id: 'task-1',
    title: '示例任务',
    status: 'running',
    created_at: '2026-11-28T00:00:00Z',
    updated_at: '2026-11-28T00:00:00Z',
    current_turn_id: null,
    aggregate: {},
    ...overrides,
  } as TaskDetail;
}

describe('listBaselineCandidates', () => {
  it('includes uploaded files as original baselines using file_id', () => {
    const detail = makeDetail({
      uploaded_files: [
        {
          file_id: 'file-1',
          upload_id: 'upload-1',
          original_name: '报告.docx',
          format: 'docx',
          size_bytes: 2048,
          sha256: 'abc',
        },
      ],
    });

    const candidates = listBaselineCandidates(detail);
    expect(candidates).toHaveLength(1);
    expect(candidates[0].ref).toEqual({ kind: 'uploaded_file', id: 'file-1' });
    expect(candidates[0].origin).toBe('uploaded_file');
    expect(candidates[0].label).toBe('报告.docx');
  });

  it('includes only published result artifacts as result baselines', () => {
    const detail = makeDetail({
      artifacts: [
        {
          artifact_id: 'art-published',
          job_id: 'job-1',
          kind: 'result',
          format: 'docx',
          sha256: 'h1',
          size_bytes: 4096,
          state: 'published',
          published_at: '2026-11-28T01:00:00Z',
        },
        {
          artifact_id: 'art-preview',
          job_id: 'job-preview',
          kind: 'preview',
          format: 'docx',
          sha256: 'hp',
          size_bytes: 8192,
          state: 'published',
          published_at: '2026-11-28T02:00:00Z',
        },
        {
          artifact_id: 'art-page-image',
          job_id: 'job-page',
          kind: 'page_image',
          format: 'png',
          sha256: 'hi',
          size_bytes: 16384,
          state: 'published',
          published_at: '2026-11-28T03:00:00Z',
        },
        {
          artifact_id: 'art-staged',
          job_id: 'job-2',
          kind: 'working',
          format: 'docx',
          sha256: 'h2',
          size_bytes: 1024,
          state: 'staged',
          published_at: null,
        },
        {
          artifact_id: 'art-failed',
          job_id: 'job-3',
          kind: 'result',
          format: 'pdf',
          sha256: 'h3',
          size_bytes: 512,
          state: 'failed',
          published_at: null,
        },
        {
          artifact_id: 'art-deleted',
          job_id: 'job-4',
          kind: 'result',
          format: 'pdf',
          sha256: 'h4',
          size_bytes: 256,
          state: 'deleted',
          published_at: null,
        },
      ],
    });

    const candidates = listBaselineCandidates(detail);
    expect(candidates).toHaveLength(1);
    expect(candidates[0].ref).toEqual({ kind: 'artifact', id: 'art-published' });
  });

  it('orders published results newest-first and gives same-format versions distinct labels', () => {
    const detail = makeDetail({
      artifacts: [
        {
          artifact_id: 'art-old-result',
          job_id: 'job-old',
          kind: 'result',
          format: 'docx',
          sha256: 'old',
          size_bytes: 1024,
          state: 'published',
          published_at: '2026-11-28T08:00:00Z',
        },
        {
          artifact_id: 'art-preview',
          job_id: 'job-preview',
          kind: 'preview',
          format: 'docx',
          sha256: 'preview',
          size_bytes: 2048,
          state: 'published',
          published_at: '2026-11-28T10:00:00Z',
        },
        {
          artifact_id: 'art-page-image',
          job_id: 'job-page',
          kind: 'page_image',
          format: 'png',
          sha256: 'page',
          size_bytes: 3072,
          state: 'published',
          published_at: '2026-11-28T11:00:00Z',
        },
        {
          artifact_id: 'art-new-result',
          job_id: 'job-new',
          kind: 'result',
          format: 'docx',
          sha256: 'new',
          size_bytes: 4096,
          state: 'published',
          published_at: '2026-11-28T09:00:00Z',
        },
      ],
      result_groups: [
        {
          result_group_id: '11111111-1111-1111-1111-111111111111',
          job_id: 'job-old',
          target_format: 'docx',
          label: '第一版修订',
          artifact_ids: ['art-old-result'],
          state: 'published',
        },
        {
          result_group_id: '22222222-2222-2222-2222-222222222222',
          job_id: 'job-new',
          target_format: 'docx',
          label: '第二版修订',
          artifact_ids: ['art-new-result'],
          state: 'published',
        },
      ],
    });

    const results = listBaselineCandidates(detail).filter(
      (candidate) => candidate.origin === 'artifact',
    );

    expect(results.map((candidate) => candidate.ref.id)).toEqual([
      'art-new-result',
      'art-old-result',
    ]);
    expect(results.map((candidate) => candidate.label)).toEqual([
      '第二版修订 · #art-new-',
      '第一版修订 · #art-old-',
    ]);
    expect(new Set(results.map((candidate) => candidate.label)).size).toBe(2);
  });

  it('defaults to the newest valid published result', () => {
    const candidates = listBaselineCandidates(
      makeDetail({
        uploaded_files: [
          {
            file_id: 'file-1',
            upload_id: 'upload-1',
            original_name: '报告.docx',
            format: 'docx',
            size_bytes: 2048,
            sha256: 'abc',
          },
        ],
        artifacts: [
          {
            artifact_id: 'art-old',
            job_id: 'job-old',
            kind: 'result',
            format: 'docx',
            sha256: 'old',
            size_bytes: 4096,
            state: 'published',
            published_at: '2026-11-28T08:00:00Z',
          },
          {
            artifact_id: 'art-new',
            job_id: 'job-new',
            kind: 'result',
            format: 'pdf',
            sha256: 'new',
            size_bytes: 8192,
            state: 'published',
            published_at: '2026-11-28T09:00:00Z',
          },
        ],
      }),
    );

    expect(defaultBaselineRefs(candidates)).toEqual([
      { kind: 'artifact', id: 'art-new' },
    ]);
  });

  it('returns empty list when detail is missing', () => {
    expect(listBaselineCandidates(null)).toHaveLength(0);
    expect(hasAnyCandidate(listBaselineCandidates(undefined))).toBe(false);
  });
});

describe('isValidBaseline / validSelectedRefs', () => {
  const detail = makeDetail({
    uploaded_files: [
      {
        file_id: 'file-1',
        upload_id: 'upload-1',
        original_name: '报告.docx',
        format: 'docx',
        size_bytes: 2048,
        sha256: 'abc',
      },
    ],
    artifacts: [
      {
        artifact_id: 'art-1',
        job_id: 'job-1',
        kind: 'result',
        format: 'docx',
        sha256: 'h1',
        size_bytes: 4096,
        state: 'published',
        published_at: null,
      },
    ],
  });
  const candidates = listBaselineCandidates(detail);

  it('accepts a ref that matches a current-task candidate', () => {
    expect(isValidBaseline({ kind: 'uploaded_file', id: 'file-1' }, candidates)).toBe(true);
    expect(isValidBaseline({ kind: 'artifact', id: 'art-1' }, candidates)).toBe(true);
  });

  it('rejects unknown or cross-task refs', () => {
    expect(isValidBaseline({ kind: 'uploaded_file', id: 'file-999' }, candidates)).toBe(false);
    expect(isValidBaseline({ kind: 'artifact', id: 'art-999' }, candidates)).toBe(false);
  });

  it('strips invalid refs when building submit base_refs', () => {
    const selected = [
      { kind: 'uploaded_file' as const, id: 'file-1' },
      { kind: 'artifact' as const, id: 'art-1' },
      { kind: 'artifact' as const, id: 'art-stale' },
    ];
    expect(validSelectedRefs(selected, candidates)).toEqual([
      { kind: 'uploaded_file', id: 'file-1' },
      { kind: 'artifact', id: 'art-1' },
    ]);
  });
});

describe('checkBaselineForSubmit', () => {
  const candidates = listBaselineCandidates(
    makeDetail({
      uploaded_files: [
        {
          file_id: 'file-1',
          upload_id: 'upload-1',
          original_name: '报告.docx',
          format: 'docx',
          size_bytes: 2048,
          sha256: 'abc',
        },
      ],
    }),
  );

  it('blocks a modifying request without a valid baseline', () => {
    const check = checkBaselineForSubmit({
      requiresBaseline: true,
      selected: [],
      candidates,
    });
    expect(check.ready).toBe(false);
    expect(check.reason).not.toBeNull();
  });

  it('allows a modifying request once a valid baseline is selected', () => {
    const check = checkBaselineForSubmit({
      requiresBaseline: true,
      selected: [
        { kind: 'uploaded_file', id: 'file-1' },
        { kind: 'artifact', id: 'art-stale' },
      ],
      candidates,
    });
    expect(check.ready).toBe(true);
    expect(check.reason).toBeNull();
    expect(check.refs).toEqual([{ kind: 'uploaded_file', id: 'file-1' }]);
  });

  it('does not require a baseline for non-modifying requests', () => {
    const check = checkBaselineForSubmit({
      requiresBaseline: false,
      selected: [],
      candidates,
    });
    expect(check.ready).toBe(true);
    expect(check.refs).toEqual([]);
  });
});
