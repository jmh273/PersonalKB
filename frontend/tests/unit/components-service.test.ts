import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  cancelComponentJob,
  installComponent,
  listComponents,
  removeComponent,
} from '../../src/services/components'

type Call = [string, RequestInit]

function stubFetch(status: number, body: unknown): ReturnType<typeof vi.fn> {
  const fn = vi.fn(async () => new Response(JSON.stringify(body), { status }))
  vi.stubGlobal('fetch', fn)
  return fn
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('元件端點的路徑與方法', () => {
  const cases: [string, () => Promise<unknown>, string, string][] = [
    ['listComponents', () => listComponents(), '/api/v1/components/', 'GET'],
    ['installComponent', () => installComponent('ocr'), '/api/v1/components/ocr', 'PUT'],
    ['cancelComponentJob', () => cancelComponentJob('ocr'), '/api/v1/components/ocr/job', 'DELETE'],
    ['removeComponent', () => removeComponent('ocr'), '/api/v1/components/ocr', 'DELETE'],
  ]
  for (const [name, run, url, method] of cases) {
    it(`${name} → ${method} ${url}`, async () => {
      const fn = stubFetch(200, {})
      await run()
      const [calledUrl, init] = fn.mock.calls[0] as unknown as Call
      expect(calledUrl).toBe(url)
      expect(init.method ?? 'GET').toBe(method)
      expect(init.body).toBeUndefined()
    })
  }

  it('409 → 錯誤訊息等於 detail 原句', async () => {
    stubFetch(409, { detail: '尚未提供下載' })
    await expect(installComponent('ocr')).rejects.toThrow('尚未提供下載')
  })
})
