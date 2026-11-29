/**
 * 结果血缘（T68）：把 `TaskDetail` 里 Job 的输入引用、依赖和产物关系还原成一张图。
 *
 * 数据来源全部是现有契约字段（Design.md §9.5 TaskDetail / §10.10 artifacts）：
 * - 节点：上传原件（uploaded_files）与产物（artifacts）；
 * - 边：Job 的 `input_refs` → 该 Job 的产物（`result_artifact_id(s)` / `result_group_id`）；
 * - 依赖：`depends_on` 决定「依赖产物」与父子链（AC-037 生成后转换）。
 *
 * FE4 不自行推断文件名或下载路径（tasks.md §2.2），只使用 artifact ID、result group ID。
 */

import type {
  ArtifactKind,
  ArtifactSummary,
  JobInputRef,
  JobStatus,
  JobSummary,
  JobType,
  ResultGroupSummary,
  SupportedFormat,
  TaskDetail,
  UploadedFileSummary,
} from './contractTypes';

export type ResultRelation = 'generated' | 'edited' | 'converted' | 'read';

export type ArtifactDeliveryClass = 'result' | 'intermediate' | 'working' | 'internal';

export interface LineageNode {
  id: string;
  nodeKind: 'uploaded_file' | 'artifact';
  label: string;
  format: SupportedFormat;
  /** staged / published / failed / deleted；上传节点使用 upload status */
  state: string;
  deliverable: boolean;
  jobId: string | null;
  sizeBytes: number | null;
  sha256: string | null;
}

export interface LineageEdge {
  fromId: string;
  toId: string;
  jobId: string;
  jobType: JobType;
}

export interface ConversionPair {
  sourceFormat: SupportedFormat | null;
  targetFormat: SupportedFormat | null;
  /**
   * 保真级别与损失项：契约里还没有这两个字段（`ArtifactSummary` 只给 sha256/大小/状态），
   * 只有预览清单或验证摘要提供时才展示，前端不推断、不编造。
   */
  fidelity?: string | null;
  losses?: string[];
}

export interface LineageGraph {
  nodes: LineageNode[];
  nodeById: Record<string, LineageNode>;
  edges: LineageEdge[];
  parentsOf: Record<string, string[]>;
  childrenOf: Record<string, string[]>;
  /** 产物 → 生成它的 Job */
  jobOfArtifact: Record<string, string>;
  relationOfArtifact: Record<string, ResultRelation>;
  conversionOfArtifact: Record<string, ConversionPair | null>;
  artifactById: Record<string, ArtifactSummary>;
  groupById: Record<string, ResultGroupSummary>;
  jobById: Record<string, JobSummary>;
  roots: string[];
}

/** 产物分类：决定是否出现在结果区、是否允许下载（FR-DLV-002/003/008）。 */
export function deliveryClassOf(kind: ArtifactKind): ArtifactDeliveryClass {
  switch (kind) {
    case 'result':
    case 'export':
      return 'result';
    case 'intermediate':
      return 'intermediate';
    case 'working':
      return 'working';
    case 'preview':
    case 'page_image':
      return 'internal';
    default:
      return 'internal';
  }
}

/**
 * 已发布的可交付产物才可以给下载入口。
 * 暂存/失败/删除状态不发布下载按钮（tasks.md T68 验收：被阻塞 Job 无伪下载按钮）。
 */
export function isArtifactDeliverable(
  artifact: Pick<ArtifactSummary, 'kind' | 'state'>,
): boolean {
  if (artifact.state !== 'published') return false;
  const deliveryClass = deliveryClassOf(artifact.kind);
  return deliveryClass === 'result' || deliveryClass === 'intermediate';
}

export function relationOfJobType(jobType: JobType): ResultRelation {
  switch (jobType) {
    case 'convert':
      return 'converted';
    case 'edit':
      return 'edited';
    case 'read':
      return 'read';
    default:
      return 'generated';
  }
}

export interface RelationDescriptor {
  label: string;
  detail: string;
}

/**
 * FR-DLV-003 要求区分「直接生成 / 编辑 / 转换 / 依赖产物」四类结果。
 * 关系来自 Job 类型，「依赖产物」来自 Job 的前驱声明。
 */
export function describeResultRelation(
  relation: ResultRelation,
  hasJobDependency: boolean,
): RelationDescriptor {
  const base: Record<ResultRelation, RelationDescriptor> = {
    generated: { label: '直接生成', detail: '按指令新建，没有引用其它产物的内容' },
    edited: { label: '编辑结果', detail: '在选定工作副本上修改后另存为新文件' },
    converted: { label: '转换结果', detail: '由源文件经注册转换对生成新的目标格式' },
    read: { label: '读取结果', detail: '只做解析与分析，不产生新文件' },
  };
  const descriptor = base[relation];
  if (!hasJobDependency) return descriptor;
  return {
    label: relation === 'converted' ? '依赖产物 · 转换结果' : `依赖产物 · ${descriptor.label}`,
    detail: `${descriptor.detail}；本次执行依赖前驱 Job 已发布的产物`,
  };
}

function labelForArtifact(
  artifact: ArtifactSummary,
  job: JobSummary | undefined,
  index: number,
): string {
  const goal = job?.goal?.trim() ?? '';
  if (goal !== '') return goal;
  if (artifact.kind === 'intermediate') return `中间产物 ${index + 1}`;
  return `产物 ${index + 1}`;
}

function nodeFromUpload(upload: UploadedFileSummary): LineageNode {
  return {
    id: upload.upload_id,
    nodeKind: 'uploaded_file',
    label: upload.original_name,
    format: upload.format,
    state: 'uploaded',
    deliverable: false,
    jobId: null,
    sizeBytes: upload.size_bytes,
    sha256: upload.sha256,
  };
}

function nodeFromArtifact(
  artifact: ArtifactSummary,
  job: JobSummary | undefined,
  index: number,
): LineageNode {
  return {
    id: artifact.artifact_id,
    nodeKind: 'artifact',
    label: labelForArtifact(artifact, job, index),
    format: artifact.format,
    state: artifact.state,
    deliverable: isArtifactDeliverable(artifact),
    jobId: artifact.job_id,
    sizeBytes: artifact.size_bytes,
    sha256: artifact.sha256,
  };
}

function inputsOf(job: JobSummary): JobInputRef[] {
  return [...(job.input_refs ?? [])].sort((left, right) => left.ordinal - right.ordinal);
}

function outputsOf(job: JobSummary): string[] {
  const ids = [...(job.result_artifact_ids ?? [])];
  const single = job.result_artifact_id ?? null;
  if (single !== null && !ids.includes(single)) {
    ids.unshift(single);
  }
  return ids;
}

/** 构建血缘图。缺字段、跨任务 ID、悬空引用都只产生「少一条边」，绝不抛错。 */
export function buildLineage(detail: TaskDetail): LineageGraph {
  const uploadedFiles = detail.uploaded_files ?? [];
  const artifacts = detail.artifacts ?? [];
  const resultGroups = detail.result_groups ?? [];
  const jobs = detail.jobs ?? [];

  const uploadedByUploadId: Record<string, UploadedFileSummary> = {};
  uploadedFiles.forEach((upload) => {
    uploadedByUploadId[upload.upload_id] = upload;
  });
  /** 供后续解析输入格式时使用；引用不存在时视为跨任务或悬空引用，直接跳过 */
  const formatOfInput = (input: JobInputRef): SupportedFormat | null =>
    input.kind === 'upload'
      ? (uploadedByUploadId[input.id]?.format ?? null)
      : (artifactById[input.id]?.format ?? null);

  const jobById: Record<string, JobSummary> = {};
  jobs.forEach((job) => {
    jobById[job.job_id] = job;
  });

  const artifactById: Record<string, ArtifactSummary> = {};
  artifacts.forEach((artifact) => {
    artifactById[artifact.artifact_id] = artifact;
  });

  const groupById: Record<string, ResultGroupSummary> = {};
  resultGroups.forEach((group) => {
    groupById[group.result_group_id] = group;
  });

  const nodes: LineageNode[] = [];
  const nodeById: Record<string, LineageNode> = {};
  const addNode = (node: LineageNode): void => {
    if (nodeById[node.id] !== undefined) return;
    nodeById[node.id] = node;
    nodes.push(node);
  };

  uploadedFiles.forEach((upload) => addNode(nodeFromUpload(upload)));
  artifacts.forEach((artifact, index) =>
    addNode(nodeFromArtifact(artifact, jobById[artifact.job_id ?? ''], index)),
  );

  const parentsOf: Record<string, string[]> = {};
  const childrenOf: Record<string, string[]> = {};
  const jobOfArtifact: Record<string, string> = {};
  const relationOfArtifact: Record<string, ResultRelation> = {};
  const conversionOfArtifact: Record<string, ConversionPair | null> = {};
  const edges: LineageEdge[] = [];

  const link = (fromId: string, toId: string, job: JobSummary): void => {
    if (nodeById[fromId] === undefined || nodeById[toId] === undefined) return;
    if (fromId === toId) return;
    edges.push({ fromId, toId, jobId: job.job_id, jobType: job.job_type });
    parentsOf[toId] = [...(parentsOf[toId] ?? []), fromId];
    childrenOf[fromId] = [...(childrenOf[fromId] ?? []), toId];
  };

  jobs.forEach((job) => {
    const inputs = inputsOf(job);
    const outputs = outputsOf(job);
    const relation = relationOfJobType(job.job_type);
    const sourceFormat =
      inputs.length > 0 ? (formatOfInput(inputs[0]) ?? null) : null;

    outputs.forEach((artifactId) => {
      jobOfArtifact[artifactId] = job.job_id;
      relationOfArtifact[artifactId] = relation;
      conversionOfArtifact[artifactId] =
        job.job_type === 'convert'
          ? { sourceFormat, targetFormat: job.target_format ?? null }
          : null;
      inputs.forEach((input) => link(input.id, artifactId, job));
    });

    // 结果组里的成员如果不是本 Job 的直接输出，也补齐血缘边
    const groupId = job.result_group_id ?? null;
    if (groupId !== null) {
      const group = groupById[groupId];
      const groupArtifacts: string[] = group?.artifact_ids ?? [];
      groupArtifacts.forEach((artifactId: string) => {
        if (outputs.includes(artifactId)) return;
        if (artifactById[artifactId] === undefined) return;
        jobOfArtifact[artifactId] = job.job_id;
        relationOfArtifact[artifactId] = relation;
        inputs.forEach((input) => link(input.id, artifactId, job));
      });
    }
  });

  const roots = nodes
    .filter((node) => (parentsOf[node.id] ?? []).length === 0)
    .map((node) => node.id);

  return {
    nodes,
    nodeById,
    edges,
    parentsOf,
    childrenOf,
    jobOfArtifact,
    relationOfArtifact,
    conversionOfArtifact,
    artifactById,
    groupById,
    jobById,
    roots,
  };
}

export interface LineageStep {
  nodeId: string;
  label: string;
  format: SupportedFormat;
  jobId: string | null;
  jobType: JobType | null;
  deliverable: boolean;
}

/**
 * 单个产物的上游链（例如：原件 → 生成 DOCX → 转换 PDF），
 * 用于在结果卡里展示「父子关系与验证状态」。
 */
export function lineageAncestors(graph: LineageGraph, artifactId: string): LineageStep[] {
  const steps: LineageStep[] = [];
  const seen = new Set<string>();
  const walk = (nodeId: string): void => {
    if (seen.has(nodeId)) return;
    seen.add(nodeId);
    const node = graph.nodeById[nodeId];
    if (node === undefined) return;
    const jobId = graph.jobOfArtifact[nodeId] ?? node.jobId;
    steps.push({
      nodeId: node.id,
      label: node.label,
      format: node.format,
      jobId,
      jobType: jobId === null ? null : (graph.jobById[jobId]?.job_type ?? null),
      deliverable: node.deliverable,
    });
    (graph.parentsOf[nodeId] ?? []).forEach(walk);
  };
  (graph.parentsOf[artifactId] ?? []).forEach(walk);
  return steps;
}

/** 一个 Job 是否真的产出了可交付文件；纯读取 Job 不创建伪文件（T21 验收）。 */
export function jobHasDeliverable(
  job: JobSummary,
  detail: Pick<TaskDetail, 'artifacts' | 'result_groups'>,
): boolean {
  const group =
    job.result_group_id === null
      ? undefined
      : (detail.result_groups ?? []).find(
          (candidate) => candidate.result_group_id === job.result_group_id,
        );
  const candidates = [...outputsOf(job), ...(group?.artifact_ids ?? [])];
  if (candidates.length === 0) return false;
  const published = new Set(
    (detail.artifacts ?? [])
      .filter((artifact) => isArtifactDeliverable(artifact))
      .map((artifact) => artifact.artifact_id),
  );
  return candidates.some((artifactId) => published.has(artifactId));
}

export type JobDeliveryState = 'deliverable' | 'warning' | 'blocked' | 'failed' | 'pending' | 'no-file';

/** 结果区对 Job 的交付判定：被阻塞/失败/进行中都不给下载按钮。 */
export function jobDeliveryState(job: JobSummary, hasDeliverable: boolean): JobDeliveryState {
  const status: JobStatus = job.status;
  if (status === 'blocked') return 'blocked';
  if (status === 'failed' || status === 'interrupted') return 'failed';
  if (status === 'succeeded' || status === 'warning') {
    if (!hasDeliverable) return 'no-file';
    return status === 'warning' ? 'warning' : 'deliverable';
  }
  return 'pending';
}
