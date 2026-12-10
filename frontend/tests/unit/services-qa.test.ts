import { afterEach, describe, expect, it, vi } from 'vitest'
import { ask } from '../../src/services/ask'
import { estimateIndex, getIndexStatus, rebuildIndex } from '../../src/services/indexing'
import { deleteKey, getSettings, patchSettings, putKbDir, putKey } from '../../src/services/settings'
import { getUsage } from '../../src/services/usage'

type Call = [string, RequestInit]

function stubFetch(status: number, body: unknown): ReturnType<typeof vi.fn> {
  const fn = vi.fn(async () => new Response(JSON.stringify(body), { status }))
  vi.stubGlobal('fetch', fn)
  return fn
}

function call(fn: ReturnType<typeof vi.fn>): Call {
  return fn.mock.calls[0] as unknown as Call
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('路徑與方法(集合結尾帶斜線)', () => {
  const cases: [string, () => Promise<unknown>, string, string, unknown?][] = [
    ['ask', () => ask('預算', null), '/api/v1/ask/', 'POST', { question: '預算', category_ids: null }],
    ['ask 指定分類', () => ask('預算', [1, 2]), '/api/v1/ask/', 'POST', { question: '預算', category_ids: [1, 2] }],
    ['getSettings', () => getSettings(), '/api/v1/settings/', 'GET'],
    ['patchSettings', () => patchSettings({ text_model: 'm' }), '/api/v1/settings/', 'PATCH', { text_model: 'm' }],
    ['putKey', () => putKey('abc'), '/api/v1/settings/key', 'PUT', { key: 'abc' }],
    ['deleteKey', () => deleteKey(), '/api/v1/settings/key', 'DELETE'],
    ['putKbDir', () => putKbDir('D:\\KB'), '/api/v1/settings/kb-dir', 'PUT', { path: 'D:\\KB' }],
    ['getUsage', () => getUsage(), '/api/v1/usage/', 'GET'],
    ['getIndexStatus', () => getIndexStatus(), '/api/v1/index/', 'GET'],
    ['estimateIndex', () => estimateIndex(), '/api/v1/index/estimate', 'POST'],
    ['rebuildIndex', () => rebuildIndex(), '/api/v1/index/rebuild', 'POST'],
  ]
  for (const [name, run, url, method, body] of cases) {
    it(`${name} → ${method} ${url}`, async () => {
      const fn = stubFetch(200, {})
      await run()
      const [calledUrl, init] = call(fn)
      expect(calledUrl).toBe(url)
      expect(init.method ?? 'GET').toBe(method)
      if (body !== undefined) expect(JSON.parse(init.body as string)).toEqual(body)
    })
  }
})

describe('錯誤', () => {
  it('409 → 錯誤訊息等於 detail 原句', async () => {
    const detail = '尚未設定 Gemini 金鑰,請到「設定」頁輸入金鑰。'
    stubFetch(409, { detail })
    await expect(ask('x', null)).rejects.toThrow(detail)
    await expect(rebuildIndex()).rejects.toThrow(new Error(detail).message)
  })
})
