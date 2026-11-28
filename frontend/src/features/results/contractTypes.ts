/**
 * FE4 自带的契约类型别名。
 *
 * 为什么不直接改 `src/lib/api/types.ts`：该文件是共享契约适配层（FE3/DI2 维护），
 * 本任务只新增文件、不改动已有文件，因此在这里基于同一份生成契约
 * （`src/lib/api/schema.d.ts` 派生出的 `Schemas`）补齐结果区需要的别名。
 *
 * 约束：不新增 DTO、不新增枚举、不手写第二套契约；只是把 generated schema 里
 * 已经存在的模型收敛成短名字，避免调用点写 `Schemas['ArtifactSummary']`。
 * 后端契约变化时，只需重新生成 `schema.d.ts`，本文件无需修改。
 */

import type { Schemas } from '../../lib/api/types';

export type {
  ArtifactState,
  DependencyState,
  JobStatus,
  JobType,
  SupportedFormat,
  TaskDetail,
  TaskKind,
  TaskStatus,
  TurnStatus,
  UploadStatus,
} from '../../lib/api/types';

export type ArtifactSummary = Schemas['ArtifactSummary'];
export type ArtifactKind = Schemas['ArtifactKind'];
export type JobSummary = Schemas['JobSummary'];
export type JobInputRef = Schemas['JobInputRef'];
export type ResultGroupSummary = Schemas['ResultGroupSummary'];
export type UploadedFileSummary = Schemas['UploadedFileSummary'];
export type EventPreview = Schemas['EventPreview'];
