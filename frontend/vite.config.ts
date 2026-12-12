import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The version shown in the sidebar is the image tag, passed to the image build as
// --build-arg APP_VERSION=<tag> (the api does the same). Unset it reads "dev" on purpose: a
// forgotten argument shows up as "vdev", not as a plausible old number.
const version = process.env.APP_VERSION || 'dev'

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
