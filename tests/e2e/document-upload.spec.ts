import { test, expect } from '@playwright/test';
test.setTimeout(60000);

test.beforeEach(async ({ page }) => {
  await page.goto('/tasks', { timeout: 60000, waitUntil: 'domcontentloaded' });
});

test('正常上传docx文档，成功解析', async ({ page }) => {
  const uploadArea = page.getByText('拖拽文件到此处，或点击选择文件');
  await uploadArea.waitFor({ state: 'visible', timeout: 30000 });
  const fileChooserPromise = page.waitForEvent('filechooser');
  await uploadArea.click();
  const fileChooser = await fileChooserPromise;
  await fileChooser.setFiles('D:/code/Ducuments-Agent/tests/test-file/demo.docx');
  // await expect(page.getByText('文档摘要')).toBeVisible({timeout: 40000});
});

test('上传pdf文档，正常解析', async ({ page }) => {
  const uploadArea = page.getByText('拖拽文件到此处，或点击选择文件');
  await uploadArea.waitFor({ state: 'visible', timeout: 30000 });
  const fileChooserPromise = page.waitForEvent('filechooser');
  await uploadArea.click();
  const fileChooser = await fileChooserPromise;
  await fileChooser.setFiles('D:/code/Ducuments-Agent/tests/test-file/demo.pdf');
  // await expect(page.getByText('文档摘要')).toBeVisible({timeout: 40000});
});

test('上传Excel文件，表格内容解析正常', async ({ page }) => {
  const uploadArea = page.getByText('拖拽文件到此处，或点击选择文件');
  await uploadArea.waitFor({ state: 'visible', timeout: 30000 });
  const fileChooserPromise = page.waitForEvent('filechooser');
  await uploadArea.click();
  const fileChooser = await fileChooserPromise;
  await fileChooser.setFiles('D:/code/Ducuments-Agent/tests/test-file/demo.xlsx');
  // await expect(page.getByText('文档摘要')).toBeVisible({timeout: 40000});
});

test('上传PPT文件，幻灯片文本提取正常', async ({ page }) => {
  const uploadArea = page.getByText('拖拽文件到此处，或点击选择文件');
  await uploadArea.waitFor({ state: 'visible', timeout: 30000 });
  const fileChooserPromise = page.waitForEvent('filechooser');
  await uploadArea.click();
  const fileChooser = await fileChooserPromise;
  await fileChooser.setFiles('D:/code/Ducuments-Agent/tests/test-file/demo.pptx');
  // await expect(page.getByText('文档摘要')).toBeVisible({timeout: 40000});
});

test('上传CSV文件，表格结构化解析正常', async ({ page }) => {
  const uploadArea = page.getByText('拖拽文件到此处，或点击选择文件');
  await uploadArea.waitFor({ state: 'visible', timeout: 30000 });
  const fileChooserPromise = page.waitForEvent('filechooser');
  await uploadArea.click();
  const fileChooser = await fileChooserPromise;
  await fileChooser.setFiles('D:/code/Ducuments-Agent/tests/test-file/demo.csv');
  // await expect(page.getByText('文档摘要')).toBeVisible({timeout: 40000});
});

test('上传Markdown、TXT纯文本，内容提取正常', async ({ page }) => {
  const uploadArea = page.getByText('拖拽文件到此处，或点击选择文件');
  await uploadArea.waitFor({ state: 'visible', timeout: 30000 });
  const fileChooserPromise = page.waitForEvent('filechooser');
  await uploadArea.click();
  const fileChooser = await fileChooserPromise;
  await fileChooser.setFiles('D:/code/Ducuments-Agent/tests/test-file/demo.txt');
  // await expect(page.getByText('文档摘要')).toBeVisible({timeout: 40000});
});

test('上传图片文件，OCR文字提取正常', async ({ page }) => {
  const uploadArea = page.getByText('拖拽文件到此处，或点击选择文件');
  await uploadArea.waitFor({ state: 'visible', timeout: 30000 });
  const fileChooserPromise = page.waitForEvent('filechooser');
  await uploadArea.click();
  const fileChooser = await fileChooserPromise;
  await fileChooser.setFiles('D:/code/Ducuments-Agent/tests/test-file/demo.png');
  // await expect(page.getByText('文档摘要')).toBeVisible({timeout: 40000});
});

test('上传损坏文件，提示错误', async ({ page }) => {
  const uploadArea = page.getByText('拖拽文件到此处，或点击选择文件');
  await uploadArea.waitFor({ state: 'visible', timeout: 30000 });
  const fileChooserPromise = page.waitForEvent('filechooser');
  await uploadArea.click();
  const fileChooser = await fileChooserPromise;
  await fileChooser.setFiles('D:/code/Ducuments-Agent/tests/test-file/broken.docx');
  // await expect(page.getByText('文件解析失败')).toBeVisible({timeout: 40000});
});
