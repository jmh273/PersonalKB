import { afterEach, describe, expect, it, vi } from 'vitest'
import { HttpError } from '../../src/services/http'
import { getPickerAvailability, pickSource } from '../../src/services/sourcePicker'

function stubFetch(status: number, body: unknown) {
  const fn = vi.fn(async (_url: string, _init?: RequestInit) => new Response(JSON.stringify(body), { status }))
  vi.stubGlobal('fetch', fn)
  return fn
}

afterEach(() => vi.unstubAllGlobals())

describe('services/sourcePicker', () => {
  it('getPickerAvailability:GET /source-picker/(結尾斜線)', async () => {
    const f = stubFetch(200, { available: false, reason: 'server' })
    expect(await getPickerAvailability()).toEqual({ available: false, reason: 'server' })
    expect(f.mock.calls[0]?.[0]).toBe('/api/v1/source-picker/')
    expect(f.mock.calls[0]?.[1]?.method).toBeUndefined()
  })

  it('pickSource:PUT,本體 {kind, mode, initial},帶中止訊號,回傳 paths', async () => {
    const f = stubFetch(200, { paths: ['D:\\a.pdf'] })
    const controller = new AbortController()
    expect(await pickSource('documents', 'files', 'D:\\資料', controller.signal)).toEqual(['D:\\a.pdf'])
    const [url, init] = f.mock.calls[0] ?? []
    expect(url).toBe('/api/v1/source-picker/')
    expect(init?.method).toBe('PUT')
    expect(JSON.parse(init?.body as string)).toEqual({ kind: 'documents', mode: 'files', initial: 'D:\\資料' })
    expect(init?.signal).toBe(controller.signal)
  })

  it('非 2xx 丟 HttpError:訊息是 detail,帶狀態碼', async () => {
    stubFetch(409, { detail: '選擇視窗已經開著,請先在那個視窗選擇或取消' })
    const error: unknown = await pickSource('recordings', 'folder', '', new AbortController().signal).catch(
      (e: unknown) => e,
    )
    expect(error).toBeInstanceOf(HttpError)
    expect(error).toBeInstanceOf(Error)
    expect((error as HttpError).status).toBe(409)
    expect((error as HttpError).message).toBe('選擇視窗已經開著,請先在那個視窗選擇或取消')
  })
})
