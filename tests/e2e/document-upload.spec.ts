import path from 'node:path';

import { expect, test } from '@playwright/test';

const SAMPLE_DIR = path.resolve(__dirname, '../../data/fixture/samples');
const BAD_CASE_DIR = path.join(SAMPLE_DIR, 'badcases');

const SUPPORTED_FIXTURES = [
  'docx-minimal-v02.docx',
  'xlsx-minimal-v02.xlsx',
  'pptx-minimal-v02.pptx',
  'pdf-minimal-v02.pdf',
  'csv-minimal-v02.csv',
  'md-minimal-v01.md',
  'txt-minimal-v02.txt',
  'png-minimal-v02.png',
];

test('uploads every supported format and creates a persisted task', async ({
  page,
}) => {
  await page.goto('/tasks');

  const fileInput = page.getByTestId('file-upload-input');
  await fileInput.setInputFiles(
    SUPPORTED_FIXTURES.map((name) => path.join(SAMPLE_DIR, name)),
  );

  for (const fileName of SUPPORTED_FIXTURES) {
    await expect(page.getByText(fileName, { exact: true })).toBeVisible();
  }
  await expect(page.getByText('预检通过', { exact: true })).toHaveCount(
    SUPPORTED_FIXTURES.length,
  );
  await expect(page.getByText('已拒绝', { exact: true })).toHaveCount(0);

  await page.getByRole('button', { name: '新建任务' }).click();
  await expect(page.getByRole('dialog', { name: '新建任务' })).toBeVisible();
  await page
    .getByLabel('任务指令')
    .fill('核对全部上传格式，并说明每个文件的处理风险。');
  await page.getByRole('button', { name: '创建任务' }).click();

  await expect(page).toHaveURL(/\/tasks\/[0-9a-f-]{36}$/);
  const taskPathParts = page.url().split('/');
  const taskId = taskPathParts[taskPathParts.length - 1];
  expect(taskId).toBeTruthy();

  const response = await page.request.get(`/api/v1/tasks/${taskId}`);
  expect(response.ok()).toBeTruthy();
  const detail = await response.json();
  expect(detail.turns).toHaveLength(1);
  expect(detail.turns[0].instruction).toContain('核对全部上传格式');
  expect(
    detail.uploaded_files
      .map((file: { original_name: string }) => file.original_name)
      .sort(),
  ).toEqual([...SUPPORTED_FIXTURES].sort());
});

test('rejects a malformed DOCX before task creation', async ({ page }) => {
  await page.goto('/tasks');

  const fileInput = page.getByTestId('file-upload-input');
  await fileInput.setInputFiles(
    path.join(BAD_CASE_DIR, 'docx-broken-v01.docx'),
  );

  await expect(
    page.getByText('docx-broken-v01.docx', { exact: true }),
  ).toBeVisible();
  await expect(page.getByText('已拒绝', { exact: true })).toBeVisible();

  await page.getByRole('button', { name: '新建任务' }).click();
  const dialog = page.getByRole('dialog', { name: '新建任务' });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByText('将带入')).toHaveCount(0);
});
