import path from 'node:path';

import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 2 : 0,
  workers: 1,
  timeout: 90_000,
  expect: {
    timeout: 30_000,
  },
  outputDir: 'test-results',
  reporter: process.env.CI
    ? [['line'], ['html', { open: 'never', outputFolder: 'playwright-report' }]]
    : 'list',
  use: {
    baseURL: 'http://127.0.0.1:15173',
    trace: 'on-first-retry',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
  webServer: [
    {
      command: 'uv run python tests/support/start_e2e_api.py',
      cwd: path.resolve(__dirname, '..'),
      url: 'http://127.0.0.1:18000/health',
      reuseExistingServer: false,
      timeout: 120_000,
      env: {
        E2E_API_PORT: '18000',
      },
    },
    {
      command: 'pnpm --dir frontend dev --host 127.0.0.1 --port 15173',
      cwd: path.resolve(__dirname, '..'),
      url: 'http://127.0.0.1:15173/tasks',
      reuseExistingServer: false,
      timeout: 120_000,
      env: {
        VITE_API_PROXY_TARGET: 'http://127.0.0.1:18000',
      },
    },
  ],
});
