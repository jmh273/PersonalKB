import { afterEach, describe, expect, it, vi } from 'vitest'
import { previewUpdate, updateItemFromSource } from '../../src/services/api'
import {
  getPage,
  getRecognitionStatus,
  pageImageUrl,
  recognizeDocument,
  recognizePage,
  savePage,
  setPageRotation,
} from '../../src/services/recognition'

function stubFetch(status: number, body: string | null): ReturnType<typeof vi.fn> {
  const fn = vi.fn(async () => new Response(body, { status }))
  vi.stubGlobal('fetch', fn)
  return fn
}

function sent(fn: ReturnType<typeof vi.fn>): { url: string; method: string | undefined; body: unknown } {
  const [url, init] = fn.mock.calls[0] as unknown as [string, RequestInit]
  return { url, method: init.method, body: init.body ? JSON.parse(init.body as string) : undefined }
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('services/recognition 方法、路徑、本體', () => {
  it('getRecognitionStatus:GET /recognition/(結尾斜線)', async () => {
    const f = stubFetch(200, '{"component_ready":true,"items":[]}')
    await expect(getRecognitionStatus()).resolves.toEqual({ component_ready: true, items: [] })
    expect(sent(f)).toEqual({ url: '/api/v1/recognition/', method: undefined, body: undefined })
  })

  it('getPage:GET /items/7/pages/3', async () => {
    const f = stubFetch(200, '{}')
    await getPage(7, 3)
    expect(sent(f)).toEqual({ url: '/api/v1/items/7/pages/3', method: undefined, body: undefined })
  })

  // 回應本體在契約裡沒有定義:空本體的 2xx 也要算成功
  it('savePage:PUT {text};空本體的 200 不丟錯', async () => {
    const f = stubFetch(200, '')
    await expect(savePage(7, 3, '甲\n乙')).resolves.toBeUndefined()
    expect(sent(f)).toEqual({ url: '/api/v1/items/7/pages/3', method: 'PUT', body: { text: '甲\n乙' } })
  })

  it('setPageRotation:PUT .../rotation {rotation}', async () => {
    const f = stubFetch(200, '')
    await setPageRotation(7, 3, 270)
    expect(sent(f)).toEqual({ url: '/api/v1/items/7/pages/3/rotation', method: 'PUT', body: { rotation: 270 } })
  })

  it('recognizePage:PUT .../recognition {overwrite_edited};202 空本體不丟錯', async () => {
    const f = stubFetch(202, '')
    await expect(recognizePage(7, 3, true)).resolves.toBeUndefined()
    expect(sent(f)).toEqual({
      url: '/api/v1/items/7/pages/3/recognition',
      method: 'PUT',
      body: { overwrite_edited: true },
    })
  })

  it('recognizeDocument:PUT /items/7/recognition {scope}', async () => {
    const f = stubFetch(202, '')
    await recognizeDocument(7, 'failed')
    expect(sent(f)).toEqual({ url: '/api/v1/items/7/recognition', method: 'PUT', body: { scope: 'failed' } })
  })

  it('409 的 detail 原句成為錯誤訊息', async () => {
    stubFetch(409, '{"detail":"需要辨識元件"}')
    await expect(recognizeDocument(7, 'all')).rejects.toThrow('需要辨識元件')
  })

  it('pageImageUrl:帶 v', () => {
    expect(pageImageUrl(7, 3, 'abc123-90')).toBe('/api/v1/items/7/pages/3/image?v=abc123-90')
  })
})

describe('services/api 更新來源', () => {
  it('previewUpdate:POST /items/7/update-preview', async () => {
    const f = stubFetch(200, '{"lost_edited_pages":[12,30]}')
    await expect(previewUpdate(7)).resolves.toEqual({ lost_edited_pages: [12, 30] })
    expect(sent(f)).toEqual({ url: '/api/v1/items/7/update-preview', method: 'POST', body: undefined })
  })

  it('updateItemFromSource 帶確認過的頁碼;沒有就不帶本體', async () => {
    const f = stubFetch(200, '{}')
    await updateItemFromSource(7, [12])
    expect(sent(f)).toEqual({
      url: '/api/v1/items/7/update-from-source',
      method: 'POST',
      body: { lost_edited_pages: [12] },
    })
    const g = stubFetch(200, '{}')
    await updateItemFromSource(7)
    expect(sent(g).body).toBeUndefined()
  })
})
