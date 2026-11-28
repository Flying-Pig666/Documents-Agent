/**
 * T42 多轮基准选择的候选解析与有效性校验（纯逻辑，不依赖 UI 宿主）。
 *
 * 基准来源（与后端 `_validate_base_refs` 口径一致）：
 * - 原件：当前任务已归属的上传文件（`uploaded_files`）；
 * - 已发布结果：当前任务中状态为 `published` 的产物；staged/failed/deleted
 *   产物未验证或已失效，不能作为基准。
 *
 * 跨任务引用由后端兜底拒绝；前端只渲染本任务详情内的数据，不提供跨任务入口。
 */
import type {
  ArtifactState,
  BaseRef,
  SupportedFormat,
  TaskDetail,
} from '../../lib/api/types';
import { formatBytes } from '../uploads/validation';

const PUBLISHED: ArtifactState = 'published';

export type BaselineOrigin = 'uploaded_file' | 'artifact';

export interface BaselineCandidate {
  ref: BaseRef;
  origin: BaselineOrigin;
  label: string;
  format: SupportedFormat;
  sizeBytes: number;
  publishedAt: string | null;
}

/** 从任务详情解析可作为基准的候选列表。 */
export function listBaselineCandidates(
  detail: TaskDetail | null | undefined,
): BaselineCandidate[] {
  const candidates: BaselineCandidate[] = [];

  for (const file of detail?.uploaded_files ?? []) {
    candidates.push({
      ref: { kind: 'uploaded_file', id: file.file_id },
      origin: 'uploaded_file',
      label: file.original_name,
      format: file.format,
      sizeBytes: file.size_bytes,
      publishedAt: null,
    });
  }

  for (const artifact of detail?.artifacts ?? []) {
    if (artifact.state !== PUBLISHED) continue;
    candidates.push({
      ref: { kind: 'artifact', id: artifact.artifact_id },
      origin: 'artifact',
      label: `${formatLabel(artifact.format)} 已发布结果`,
      format: artifact.format,
      sizeBytes: artifact.size_bytes,
      publishedAt: artifact.published_at,
    });
  }

  return candidates;
}

function refKey(ref: BaseRef): string {
  return `${ref.kind}:${ref.id}`;
}

export function findCandidate(
  ref: BaseRef,
  candidates: BaselineCandidate[],
): BaselineCandidate | undefined {
  return candidates.find((candidate) => refKey(candidate.ref) === refKey(ref));
}

/** 前端兜底校验：引用必须命中当前任务的有效候选。 */
export function isValidBaseline(
  ref: BaseRef,
  candidates: BaselineCandidate[],
): boolean {
  return findCandidate(ref, candidates) !== undefined;
}

/** 从选中项中剔除无效/过期引用，得到可随 CreateTurnRequest 提交的 base_refs。 */
export function validSelectedRefs(
  selected: BaseRef[],
  candidates: BaselineCandidate[],
): BaseRef[] {
  const validKeys = new Set(candidates.map((candidate) => refKey(candidate.ref)));
  return selected.filter((ref) => validKeys.has(refKey(ref)));
}

export function hasAnyCandidate(candidates: BaselineCandidate[]): boolean {
  return candidates.length > 0;
}

export interface BaselineSubmitCheck {
  ready: boolean;
  reason: string | null;
}

/**
 * 提交前校验。`requiresBaseline` 由上层依据任务意图判断：修改类请求必须选择
 * 有效基准；只读/从零生成类请求可不选。无有效基准时不允许提交。
 */
export function checkBaselineForSubmit(args: {
  requiresBaseline: boolean;
  selected: BaseRef[];
  candidates: BaselineCandidate[];
}): BaselineSubmitCheck {
  const valid = validSelectedRefs(args.selected, args.candidates);
  if (!args.requiresBaseline) {
    return { ready: true, reason: null };
  }
  if (valid.length === 0) {
    return {
      ready: false,
      reason: '修改类请求需要选择原件或最新已发布结果作为基准',
    };
  }
  return { ready: true, reason: null };
}

function formatLabel(format: SupportedFormat): string {
  return format.toUpperCase();
}

export function describeSize(sizeBytes: number): string {
  return formatBytes(sizeBytes);
}
