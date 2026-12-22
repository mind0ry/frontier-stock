// Vite 설정: 개발 서버는 /api 요청을 core(기본 127.0.0.1:8001)로 넘긴다. CORE_URL로 바꿀 수 있다.
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  server: { host: '127.0.0.1', port: 5173, proxy: { '/api': process.env.CORE_URL ?? 'http://127.0.0.1:8001' } },
})
