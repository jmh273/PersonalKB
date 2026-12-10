// @vitest-environment node
//
// 守住 vitest.config.ts 的兩個設定,否則它們會無聲漂回預設值。
// 判準刻意是「下界」與「實際生效」,不是等值:日後有依據要調高都行。

import { describe, expect, it } from 'vitest'

// MUST NOT 用靜態 import vitest.config:那會把建置設定拉進 app 專案的型別檢查範圍,
// 常撞上 vite / vitest 的版本歪斜而讓 type-check 變紅。
const CONFIG = ['..', '..', 'vitest.config'].join('/')

type TestConfig = { testTimeout?: number; env?: Record<string, string> }

async function loadTestConfig(): Promise<TestConfig> {
  const mod = await import(/* @vite-ignore */ CONFIG)
  return (mod.default as { test?: TestConfig }).test ?? {}
}

describe('vitest.config 的守門', () => {
  it('testTimeout MUST 明示且不低於雜訊帶的下界', async () => {
    const t = (await loadTestConfig()).testTimeout
    expect(t).toBeDefined()
    expect(t as number).toBeGreaterThanOrEqual(15_000)
  })

  it('時區 MUST 已釘死,且在這個 process 裡真的生效', async () => {
    const configured = (await loadTestConfig()).env?.TZ
    expect(configured).toBeTruthy()
    // 只讀設定檔證明不了生效:要看 process 實際用的時區。
    expect(Intl.DateTimeFormat().resolvedOptions().timeZone).toBe(configured)
  })
})
