import { describe, expect, it } from 'vitest';

import { ARTIFACT_ROUTES } from './artifactRoutes';
import {
  loadPreviewManifest,
  loadOriginalPreviewManifest,
  loadOriginalPreviewTablePage,
  originalPreviewPageImageUrl,
  loadPreviewTablePage,
  normalizeManifest,
  previewFailureFromStatus,
  previewPageImageUrl,
  toPreviewFailure,
  PreviewRequestError,
} from './previewApi';

const ARTIFACT_ID = '9c9b7f3e-1f4d-4c55-9d28-2a6b5c4d3e2f';
const TASK_ID = '65857b5d-b6e9-4f58-9c85-6f16a9954bf2';

describe('预览接口只接受 UUID，且路径只由 ARTIFACT_ROUTES 生成（T24）', () => {
  it('非 UUID 标识在本地被拒绝，不会发出请求', async () => {
    await expect(loadPreviewManifest('../../etc/passwd')).rejects.toBeInstanceOf(
      PreviewRequestError,
    );
    await expect(loadPreviewTablePage('报告.csv', 1)).rejects.toMatchObject({
      failure: { reason: 'invalid_artifact_id' },
    });
  });

  it('下载与预览路径使用 artifact/result-group UUID', () => {
    expect(ARTIFACT_ROUTES.download(ARTIFACT_ID)).toBe(`/api/v1/artifacts/${ARTIFACT_ID}/download`);
    expect(ARTIFACT_ROUTES.preview(ARTIFACT_ID)).toBe(`/api/v1/artifacts/${ARTIFACT_ID}/preview`);
    expect(ARTIFACT_ROUTES.previewPage(ARTIFACT_ID, 0)).toBe(
      `/api/v1/artifacts/${ARTIFACT_ID}/preview/pages/1`,
    );
    expect(ARTIFACT_ROUTES.previewPage(ARTIFACT_ID, 3, 'Sheet 1')).toBe(
      `/api/v1/artifacts/${ARTIFACT_ID}/preview/pages/3?sheet=Sheet%201`,
    );
    expect(ARTIFACT_ROUTES.resultGroupDownload(ARTIFACT_ID)).toBe(
      `/api/v1/result-groups/${ARTIFACT_ID}/download`,
    );
    expect(ARTIFACT_ROUTES.taskArchive(ARTIFACT_ID)).toBe(`/api/v1/tasks/${ARTIFACT_ID}/archive`);
    expect(ARTIFACT_ROUTES.originalPreview(TASK_ID, ARTIFACT_ID)).toBe(
      `/api/v1/tasks/${TASK_ID}/uploads/${ARTIFACT_ID}/preview`,
    );
    expect(ARTIFACT_ROUTES.originalPreviewPage(TASK_ID, ARTIFACT_ID, 2, 'Sheet 1')).toBe(
      `/api/v1/tasks/${TASK_ID}/uploads/${ARTIFACT_ID}/preview/pages/2?sheet=Sheet%201`,
    );
    expect(originalPreviewPageImageUrl(TASK_ID, ARTIFACT_ID, 3)).toBe(
      `/api/v1/tasks/${TASK_ID}/uploads/${ARTIFACT_ID}/preview/pages/3`,
    );
    expect(previewPageImageUrl(ARTIFACT_ID, 2)).toBe(
      `/api/v1/artifacts/${ARTIFACT_ID}/preview/pages/2`,
    );
  });

  it('原稿预览同样只接受 UUID', async () => {
    await expect(
      loadOriginalPreviewManifest('../../tasks', ARTIFACT_ID),
    ).rejects.toMatchObject({
      failure: { reason: 'invalid_artifact_id' },
    });
    await expect(
      loadOriginalPreviewTablePage(TASK_ID, '../secret', 1),
    ).rejects.toMatchObject({
      failure: { reason: 'invalid_artifact_id' },
    });
  });
});

describe('预览失败映射（T41：错误必须有可见降级状态）', () => {
  it('每个状态码都给出可读原因、建议和稳定原因码', () => {
    const cases: Array<[number, string]> = [
      [404, 'not_available'],
      [403, 'forbidden'],
      [410, 'deleted'],
      [500, 'server'],
      [418, 'malformed'],
    ];
    cases.forEach(([status, reason]) => {
      const failure = previewFailureFromStatus(status, null);
      expect(failure.reason).toBe(reason);
      expect(failure.message.length).toBeGreaterThan(0);
      expect(failure.suggestion.length).toBeGreaterThan(0);
    });
  });

  it('透传后端错误码与请求 ID，但不携带正文或路径', () => {
    const failure = previewFailureFromStatus(404, {
      code: 'ARTIFACT_NOT_AVAILABLE',
      message: '产物不可预览',
      request_id: 'req-1',
    });
    expect(failure.code).toBe('ARTIFACT_NOT_AVAILABLE');
    expect(failure.requestId).toBe('req-1');
    expect(failure.message).not.toContain('/');
  });

  it('未知异常也转成结构化失败对象', () => {
    expect(toPreviewFailure(new Error('boom')).reason).toBe('malformed');
    expect(toPreviewFailure('boom').reason).toBe('malformed');
  });
});

describe('预览清单归一化', () => {
  it('解析页面、工作表、文本块、警告与转换说明', () => {
    const manifest = normalizeManifest(
      {
        artifact_id: ARTIFACT_ID,
        kind: 'pages',
        content_sha256: 'abc123',
        page_count: 2,
        pages: [
          { page: 1, thumbnail_url: `/api/v1/artifacts/${ARTIFACT_ID}/preview/pages/1`, width: 800, height: 1100 },
          { page: 2 },
        ],
        warnings: [{ code: 'RENDER_WARNING', message: '第 2 页字体回退', severity: 'warning' }],
        conversion: { source_format: 'docx', target_format: 'pdf', fidelity: 'medium', losses: ['页码偏移'] },
      },
      ARTIFACT_ID,
    );

    expect(manifest.artifactId).toBe(ARTIFACT_ID);
    expect(manifest.kind).toBe('pages');
    expect(manifest.contentSha256).toBe('abc123');
    expect(manifest.pageCount).toBe(2);
    expect(manifest.pages).toHaveLength(2);
    expect(manifest.pages[1].label).toBe('第 2 页');
    expect(manifest.warnings[0].severity).toBe('warning');
    expect(manifest.conversion).toEqual({
      sourceFormat: 'docx',
      targetFormat: 'pdf',
      fidelity: 'medium',
      losses: ['页码偏移'],
    });
  });

  it('形状异常时退化为可渲染的空预览，不抛错', () => {
    const manifest = normalizeManifest(null, ARTIFACT_ID);
    expect(manifest.pages).toEqual([]);
    expect(manifest.table).toBeNull();
    expect(manifest.image).toBeNull();
    expect(manifest.textBlocks).toEqual([]);
    expect(manifest.kind).toBe('pages');
  });

  it('OCR 区域坐标被夹在 0..1，置信度被夹在 0..1', () => {
    const manifest = normalizeManifest(
      {
        kind: 'image',
        image: {
          thumbnail_url: '/thumb.webp',
          logical_width: 100,
          logical_height: 50,
          has_alpha: true,
          ocr_regions: [{ text: '标题', confidence: 3, x: -1, y: 0.5, width: 2, height: 0.1 }],
        },
      },
      ARTIFACT_ID,
    );
    const region = manifest.image?.ocrRegions[0];
    expect(region).toMatchObject({ x: 0, y: 0.5, width: 1, confidence: 1 });
  });
});
