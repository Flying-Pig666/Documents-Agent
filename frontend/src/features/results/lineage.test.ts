import { describe, expect, it } from 'vitest';

import {
  buildLineage,
  deliveryClassOf,
  describeResultRelation,
  isArtifactDeliverable,
  jobDeliveryState,
  jobHasDeliverable,
  lineageAncestors,
  relationOfJobType,
} from './lineage';
import {
  ARTIFACT_DOCX,
  ARTIFACT_PDF,
  ARTIFACT_PREVIEW,
  JOB_CONVERT,
  JOB_GENERATE,
  UPLOAD_ID,
  artifactsOf,
  makeArtifact,
  makeGenerateThenConvertDetail,
  makeJob,
  makeTaskDetail,
} from './taskDetailFixture';

describe('产物分类与可交付判定（T68）', () => {
  it('按 kind 区分结果、中间产物、工作副本与内部渲染产物', () => {
    expect(deliveryClassOf('result')).toBe('result');
    expect(deliveryClassOf('export')).toBe('result');
    expect(deliveryClassOf('intermediate')).toBe('intermediate');
    expect(deliveryClassOf('working')).toBe('working');
    expect(deliveryClassOf('preview')).toBe('internal');
    expect(deliveryClassOf('page_image')).toBe('internal');
  });

  it('只有已发布的结果/中间产物可以下载', () => {
    expect(isArtifactDeliverable(makeArtifact({ state: 'published' }))).toBe(true);
    expect(isArtifactDeliverable(makeArtifact({ state: 'published', kind: 'intermediate' }))).toBe(
      true,
    );
    expect(isArtifactDeliverable(makeArtifact({ state: 'staged' }))).toBe(false);
    expect(isArtifactDeliverable(makeArtifact({ state: 'failed' }))).toBe(false);
    expect(isArtifactDeliverable(makeArtifact({ state: 'deleted' }))).toBe(false);
    expect(isArtifactDeliverable(makeArtifact({ state: 'published', kind: 'preview' }))).toBe(
      false,
    );
    expect(
      isArtifactDeliverable(makeArtifact({ state: 'published', kind: 'page_image' })),
    ).toBe(false);
  });

  it('Job 类型映射到结果关系，并区分「依赖产物」', () => {
    expect(relationOfJobType('generate_from_scratch')).toBe('generated');
    expect(relationOfJobType('template_generate')).toBe('generated');
    expect(relationOfJobType('edit')).toBe('edited');
    expect(relationOfJobType('convert')).toBe('converted');
    expect(relationOfJobType('read')).toBe('read');

    expect(describeResultRelation('converted', false).label).toBe('转换结果');
    expect(describeResultRelation('converted', true).label).toBe('依赖产物 · 转换结果');
    expect(describeResultRelation('generated', false).label).toBe('直接生成');
    expect(describeResultRelation('edited', false).label).toBe('编辑结果');
  });
});

describe('血缘图（AC-037：生成后再转换）', () => {
  const detail = makeGenerateThenConvertDetail();
  const graph = buildLineage(detail);

  it('两个产物都进入结果集，并各自可下载', () => {
    const publishable = artifactsOf(detail).filter((artifact) => isArtifactDeliverable(artifact));
    expect(publishable.map((artifact) => artifact.artifact_id).sort()).toEqual(
      [ARTIFACT_DOCX, ARTIFACT_PDF].sort(),
    );
  });

  it('PDF 的上游链包含 DOCX，父子关系来自 Job 依赖而不是猜测', () => {
    const ancestors = lineageAncestors(graph, ARTIFACT_PDF);
    expect(ancestors.map((step) => step.nodeId)).toContain(ARTIFACT_DOCX);
    expect(graph.parentsOf[ARTIFACT_PDF]).toEqual([ARTIFACT_DOCX]);
    expect(graph.childrenOf[ARTIFACT_DOCX]).toEqual([ARTIFACT_PDF]);
    expect(graph.jobOfArtifact[ARTIFACT_PDF]).toBe(JOB_CONVERT);
  });

  it('转换对来自输入产物的格式与 Job 目标格式', () => {
    expect(graph.conversionOfArtifact[ARTIFACT_PDF]).toEqual({
      sourceFormat: 'docx',
      targetFormat: 'pdf',
    });
    expect(graph.conversionOfArtifact[ARTIFACT_DOCX]).toBeNull();
    expect(graph.relationOfArtifact[ARTIFACT_PDF]).toBe('converted');
    expect(graph.relationOfArtifact[ARTIFACT_DOCX]).toBe('generated');
  });

  it('输入是上传原件时也建立血缘边', () => {
    const originGraph = buildLineage(
      makeTaskDetail({
        jobs: [
          makeJob({
            job_id: JOB_GENERATE,
            job_type: 'edit',
            status: 'succeeded',
            depends_on: [],
            input_refs: [
              { kind: 'upload', id: UPLOAD_ID, role: 'source_file', ordinal: 0 },
            ],
            result_artifact_id: ARTIFACT_DOCX,
          }),
        ],
      }),
    );
    expect(originGraph.parentsOf[ARTIFACT_DOCX]).toEqual([UPLOAD_ID]);
    expect(originGraph.relationOfArtifact[ARTIFACT_DOCX]).toBe('edited');
  });

  it('悬空引用不会抛错，只少一条边', () => {
    const dangling = buildLineage(
      makeTaskDetail({
        jobs: [
          makeJob({
            input_refs: [
              {
                kind: 'artifact',
                id: 'ffffffff-ffff-4fff-8fff-ffffffffffff',
                role: 'source_file',
                ordinal: 0,
              },
            ],
          }),
        ],
      }),
    );
    expect(dangling.edges).toEqual([]);
    expect(dangling.parentsOf[ARTIFACT_DOCX]).toBeUndefined();
  });

  it('内部渲染产物（preview）不计入血缘根节点之外的可交付内容', () => {
    const withPreview = buildLineage(
      makeTaskDetail({
        artifacts: [
          makeArtifact(),
          makeArtifact({
            artifact_id: ARTIFACT_PREVIEW,
            kind: 'preview',
            format: 'pdf',
            state: 'published',
          }),
        ],
      }),
    );
    expect(withPreview.nodeById[ARTIFACT_PREVIEW].deliverable).toBe(false);
  });
});

describe('Job 交付判定（T68 验收：被阻塞 Job 无伪下载按钮）', () => {
  const detail = makeGenerateThenConvertDetail();

  it('成功且已发布 → deliverable；警告 → warning', () => {
    expect(jobDeliveryState(makeJob(), true)).toBe('deliverable');
    expect(jobDeliveryState(makeJob({ status: 'warning' }), true)).toBe('warning');
  });

  it('被阻塞、失败、中断都不给下载入口', () => {
    expect(jobDeliveryState(makeJob({ status: 'blocked' }), false)).toBe('blocked');
    expect(jobDeliveryState(makeJob({ status: 'failed' }), false)).toBe('failed');
    expect(jobDeliveryState(makeJob({ status: 'interrupted' }), false)).toBe('failed');
  });

  it('成功但没有产物 → no-file（纯读取 Job 不创建伪文件）', () => {
    expect(jobDeliveryState(makeJob({ status: 'succeeded' }), false)).toBe('no-file');
    expect(jobDeliveryState(makeJob({ status: 'converting' }), false)).toBe('pending');
  });

  it('产物存在但未发布时不算有交付物', () => {
    const staged = { ...detail, artifacts: [makeArtifact({ state: 'staged' })] };
    expect(
      jobHasDeliverable(makeJob({ result_artifact_id: ARTIFACT_DOCX }), staged),
    ).toBe(false);
    expect(jobHasDeliverable(makeJob({ result_artifact_id: ARTIFACT_DOCX }), detail)).toBe(true);
  });
});
