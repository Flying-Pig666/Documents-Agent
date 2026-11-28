import { describe, expect, it } from 'vitest';

import type { TaskDetail } from '../../lib/api/types';
import {
  checkBaselineForSubmit,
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

  it('includes only published artifacts as result baselines', () => {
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
      selected: [{ kind: 'uploaded_file', id: 'file-1' }],
      candidates,
    });
    expect(check.ready).toBe(true);
    expect(check.reason).toBeNull();
  });

  it('does not require a baseline for non-modifying requests', () => {
    const check = checkBaselineForSubmit({
      requiresBaseline: false,
      selected: [],
      candidates,
    });
    expect(check.ready).toBe(true);
  });
});
