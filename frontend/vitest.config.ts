import { defineConfig } from 'vitest/config'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  test: {
    environment: 'jsdom',
    // 釘死時區:挑位移非零的時區,否則在 UTC 機器上「當成 UTC」與「當成本地時間」
    // 會得到同一個答案,時間相關的斷言就是空頭綠燈。
    // tests/unit/vitest-config.test.ts 有一條測試驗證這個設定真的生效,別刪。
    env: { TZ: 'Asia/Taipei' },
    // 明示,MUST NOT 留給預設值:套件變長、多 worker 並行後,預設上限會出現
    // 全域資源競爭下的隨機逾時。上界要用你自己的專案量過再調。
    // tests/unit/vitest-config.test.ts 守住這一行不會無聲漂回預設值。
    testTimeout: 15_000,
    // 🔴 e2e 的 spec 不歸 vitest 撿(之後加 Playwright 時,e2e/ 放在 frontend/ 底下)。
    exclude: ['node_modules/**', 'e2e/**'],
  },
})
