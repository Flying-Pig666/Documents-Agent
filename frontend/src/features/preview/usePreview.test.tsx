// @vitest-environment jsdom

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderHook, waitFor } from '@testing-library/react';
import type { ReactNode } from 'react';
import { describe, expect, it } from 'vitest';

import { TASK_EVENT_QUERY_KEYS } from '../../lib/sse/taskEvents';
import type { PreviewManifest } from './previewTypes';
import { usePreviewManifest } from './usePreview';

const TASK_ID = '11111111-1111-4111-8111-111111111111';
const ARTIFACT_ID = '9c9b7f3e-1f4d-4c55-9d28-2a6b5c4d3e2f';

const manifest: PreviewManifest = {
  artifactId: ARTIFACT_ID,
  kind: 'text',
  contentSha256: 'abc123',
  pageCount: null,
  pages: [],
  sheets: [],
  textBlocks: [],
  table: null,
  image: null,
  warnings: [],
  conversion: null,
};

describe('preview query cache ownership', () => {
  it('nests preview queries under the shared task preview prefix', async () => {
    const client = new QueryClient({
      defaultOptions: { queries: { retry: 0 } },
    });
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    );

    const { result } = renderHook(
      () => usePreviewManifest(ARTIFACT_ID, async () => manifest, TASK_ID),
      { wrapper },
    );

    await waitFor(() => expect(result.current.manifest).toEqual(manifest));

    const owned = client.getQueryCache().findAll({
      queryKey: TASK_EVENT_QUERY_KEYS.previews(TASK_ID),
    });
    expect(owned).toHaveLength(1);
  });
});
