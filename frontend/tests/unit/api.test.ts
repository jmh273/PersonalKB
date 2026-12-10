import { afterEach, describe, expect, it, vi } from 'vitest'
import { createItem, listItems } from '../../src/services/api'

function stubFetch(status: number, body: unknown): ReturnType<typeof vi.fn> {
  const fn = vi.fn(async () => new Response(JSON.stringify(body), { status }))
  vi.stubGlobal('fetch', fn)
  return fn
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('services/api', () => {
  it('createItem 以 POST 送出 JSON,路徑結尾帶斜線', async () => {
    const fetchMock = stubFetch(201, { id: 1, name: 'a', created_at: 'x' })
    await createItem('a')
    const call = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(call[0]).toBe('/api/v1/items/')
    expect(call[1].method).toBe('POST')
    expect(call[1].body).toBe(JSON.stringify({ name: 'a' }))
  })

  it('後端回非 2xx 時 MUST 拋錯,不把錯誤本體當成資料', async () => {
    stubFetch(500, { detail: 'boom' })
    await expect(listItems()).rejects.toThrow('HTTP 500')
  })

  it('後端回 2xx 時回傳解析後的內容(對照)', async () => {
    stubFetch(200, [{ id: 1, name: 'a', created_at: 'x' }])
    await expect(listItems()).resolves.toHaveLength(1)
  })
})
