import { readFileSync } from 'node:fs'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The version shown in the sidebar comes from package.json: bump it with the frontend image tag
const { version } = JSON.parse(readFileSync(new URL('./package.json', import.meta.url), 'utf-8'))

export default defineConfig({
  plugins: [react()],
  define: { __APP_VERSION__: JSON.stringify(version) },
  server: {
    host: '0.0.0.0',
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://api:8000',
        changeOrigin: true,
      },
      '/health': {
        target: 'http://api:8000',
        changeOrigin: true,
      },
      '/docs': {
        target: 'http://api:8000',
        changeOrigin: true,
      },
      '/redoc': {
        target: 'http://api:8000',
        changeOrigin: true,
      },
    },
  },
})
