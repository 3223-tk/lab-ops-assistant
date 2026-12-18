import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    // 开发期同源，避免跨域；/api/xxx 转发到 FastAPI 的 /xxx
    proxy: {
      '/api': {
        // 本地用默认值，容器里由 compose 注入 VITE_BACKEND=http://backend:8000
        target: process.env.VITE_BACKEND || 'http://127.0.0.1:8000',
        changeOrigin: true,
        rewrite: (p) => p.replace(/^\/api/, ''),
      },
    },
  },
})
