import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  // Four pages: website, privacy, customer app, admin panel
  build: { rollupOptions: { input: ['index.html', 'privacy/index.html', 'app/index.html', 'admin/index.html'] } },
  server: {
    proxy: {
      '/api': 'http://localhost:8765',
      '/v1': { target: 'ws://localhost:8765', ws: true },
    },
  },
})
