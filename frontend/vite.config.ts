import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      // In development, proxy /api → backend so you don't need CORS config
      '/api': {
        target: process.env.VITE_API_BASE_URL
          ? new URL(process.env.VITE_API_BASE_URL).origin
          : 'http://localhost:8000',
        changeOrigin: true,
      },
    },
  },
})
