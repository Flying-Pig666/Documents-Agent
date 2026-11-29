import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// 本地联调时可用 DOC_AGENT_API_TARGET 指向别的后端实例，默认仍是 8000。
const apiTarget = process.env.DOC_AGENT_API_TARGET ?? 'http://127.0.0.1:8000';

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': {
        target: apiTarget,
        changeOrigin: true,
      },
      '/health': {
        target: apiTarget,
        changeOrigin: true,
      },
    },
  },
});
