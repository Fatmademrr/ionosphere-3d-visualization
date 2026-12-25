import { fileURLToPath } from 'node:url'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// The dev server forwards /api to the local backend (`ionolander serve`, port 8000), so the client
// always calls its own origin. Override the target with IONOLANDER_API (e.g. http://127.0.0.1:8001).
const apiTarget = process.env.IONOLANDER_API ?? 'http://127.0.0.1:8000'

// https://vite.dev/config/
export default defineConfig(({ mode }) => ({
  // The static build (`npm run build:static`) reads static-data/ next to index.html and must work
  // from any sub-path, so its asset paths are relative.
  base: mode === 'static' ? './' : '/',
  plugins: [react()],
  server: {
    proxy: { '/api': { target: apiTarget, changeOrigin: true } },
    // src/bench.ts imports the shared benchmark harness from tools/bench
    fs: { allow: ['.', fileURLToPath(new URL('../tools/bench', import.meta.url))] },
  },
  preview: { proxy: { '/api': { target: apiTarget, changeOrigin: true } } },
  build: { chunkSizeWarningLimit: 1200 },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    css: false,
  },
}))
