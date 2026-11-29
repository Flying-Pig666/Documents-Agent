import type { ConfigEnv, UserConfig } from 'vite';
import { describe, expect, it } from 'vitest';

import viteConfig from '../vite.config';

function resolveConfig(mode = 'test'): UserConfig {
  if (typeof viteConfig !== 'function') {
    return viteConfig as UserConfig;
  }
  return (viteConfig as (env: ConfigEnv) => UserConfig)({
    command: 'serve',
    mode,
  });
}

describe('Vite development proxy', () => {
  it('routes API and health requests to the local FastAPI server', () => {
    const config = resolveConfig();

    expect(config.server?.proxy).toMatchObject({
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
      '/health': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    });
  });
});
