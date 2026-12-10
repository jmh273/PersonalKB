import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// 🔴 這一行決定「一個 vite dev server 綁死一個後端」:前端沒有執行期可換的 API 位址。
// proxy target MUST 寫 127.0.0.1,不要寫 localhost:有些機器的 localhost 優先解析到 ::1,
// 而後端綁 127.0.0.1(uvicorn 預設),兩邊對不上會讓「所有」API 呼叫失敗。
// 埠預設等於後端的預設埠;e2e 或多個後端並存時用 VITE_API_PROXY_PORT 覆寫。
const apiPort = process.env.VITE_API_PROXY_PORT ?? '8761'

// 之後加進來的每一個 plugin(複製 worker、字型、圖磚到產物之類),
// 它的守門判準 MUST 是「全部都在」,MUST NOT 是「至少複製到一個」;
// 也 MUST NOT 寫 `apply: 'build'`,那會讓 dev 模式沒有守門。
export default defineConfig({
  plugins: [vue()],
  server: {
    proxy: {
      '/api': { target: `http://127.0.0.1:${apiPort}` },
    },
  },
})
