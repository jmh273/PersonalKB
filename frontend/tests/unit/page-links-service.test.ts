import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import * as s from '../../src/services/pageLinks'

const fetchMock = vi.fn()

beforeEach(() => {
  fetchMock.mockReset()
  fetchMock.mockImplementation(async () => new Response('{"documents":[],"ranges":[],"marks":[]}'))
  vi.stubGlobal('fetch', fetchMock)
})
afterEach(() => vi.unstubAllGlobals())

const R = '/api/v1/items/5/page-links'

const cases: [string, () => Promise<unknown>, string, string, unknown][] = [
  ['讀取', () => s.getPageLinks(5), 'GET', R, undefined],
  ['連結', () => s.linkDocuments(5, [7, 9]), 'POST', `${R}/documents`, { document_ids: [7, 9] }],
  ['換順序', () => s.reorderDocuments(5, [9, 7]), 'PUT', `${R}/documents`, { document_ids: [9, 7] }],
  ['解除', () => s.unlinkDocument(5, 7), 'DELETE', `${R}/documents/7`, undefined],
  [
    '新增頁次',
    () => s.addMark(5, { cue_index: 3, start_ms: 9000, document_id: 7, pdf_page: 33 }),
    'POST',
    `${R}/marks`,
    { cue_index: 3, start_ms: 9000, document_id: 7, pdf_page: 33 },
  ],
  ['改頁次', () => s.patchMark(5, 3, { pdf_page: 33 }), 'PATCH', `${R}/marks/3`, { pdf_page: 33 }],
  ['刪頁次', () => s.deleteMark(5, 3), 'DELETE', `${R}/marks/3`, undefined],
  [
    '加分界',
    () => s.addRange(5, { cue_index: 3, start_ms: 9000, document_id: 9 }),
    'POST',
    `${R}/ranges`,
    { cue_index: 3, start_ms: 9000, document_id: 9 },
  ],
  ['確認分界', () => s.confirmRange(5, 1), 'PATCH', `${R}/ranges/1`, { confirmed: true }],
  ['移除分界', () => s.deleteRange(5, 1), 'DELETE', `${R}/ranges/1`, undefined],
  ['設位移', () => s.setPageOffset(7, -3), 'PUT', '/api/v1/items/7/page-offset', { offset: -3 }],
  ['清空位移', () => s.setPageOffset(7, null), 'PUT', '/api/v1/items/7/page-offset', { offset: null }],
  ['刪除前筆數', () => s.getLinkedRecordings(7), 'GET', '/api/v1/items/7/linked-recordings', undefined],
]

describe('services/pageLinks 端點(design D8)', () => {
  it.each(cases)('%s', async (_name, run, method, url, body) => {
    await run()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [calledUrl, init] = fetchMock.mock.calls[0]!
    expect(calledUrl).toBe(url)
    expect(init.method ?? 'GET').toBe(method)
    expect(init.body === undefined ? undefined : JSON.parse(init.body)).toEqual(body)
  })

  it('位移端點 204 沒有本體 → 不解析', async () => {
    fetchMock.mockImplementation(async () => new Response(null, { status: 204 }))
    await expect(s.setPageOffset(7, 2)).resolves.toBeUndefined()
  })

  it('錯誤帶後端的原因', async () => {
    fetchMock.mockImplementation(
      async () => new Response('{"detail":"超出範圍,共 71 頁"}', { status: 422 }),
    )
    await expect(s.patchMark(5, 3, { pdf_page: 99 })).rejects.toThrow('超出範圍,共 71 頁')
  })
})
