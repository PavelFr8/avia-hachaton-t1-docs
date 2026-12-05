import { fileURLToPath } from 'node:url'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

const contracts = fileURLToPath(new URL('../contracts', import.meta.url))

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: { '@contracts': contracts },
  },
  server: {
    port: 5173,
    fs: { allow: ['..'] },
    proxy: { '/api/exports': 'http://localhost:8001', '/api': 'http://localhost:8000' },
  },
  test: {
    environment: 'jsdom',
  },
})
