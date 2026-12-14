import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  server: {
    port: 5173,
    proxy: {
      // 前端代码统一写 /api/xxx，由 Vite 转发到后端，免跨域
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
        // 后端没起时，vite 默认自己回 500 text/plain，前端只能报「请求失败 HTTP_500」，
        // 把「后端没启动」误报成「服务端 500」，排查方向会被带偏（#81）。
        // 这里替代理层补一份契约错误体，dev 与生产同源的表现就一致了：
        // 前端拿到 NETWORK_ERROR + 「无法连接诊断服务，请确认后端已启动。」
        configure: (proxy) => {
          proxy.on('error', (_err, _req, res) => {
            if (!res || res.writableEnded || res.headersSent) return
            res.writeHead(502, { 'Content-Type': 'application/json; charset=utf-8' })
            res.end(
              JSON.stringify({
                error: {
                  code: 'NETWORK_ERROR',
                  message: '无法连接诊断服务，请确认后端已启动。',
                  retryable: true,
                },
              }),
            )
          })
        },
      },
    },
  },
})
