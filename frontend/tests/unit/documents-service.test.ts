import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  getDocument,
  importDocuments,
  originalUrl,
  scanDocuments,
} from '../../src/services/documents'
import { getLastDocumentPath, getLastSourcePath, setLastDocumentPath, setLastSourcePath } from '../../src/services/prefs'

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
  localStorage.clear()
})

describe('services/documents 路徑與方法', () => {
  it('scanDocuments:POST /imports/documents/scan,本體 {paths}', async () => {
    const f = stubFetch(200, { source_dir: 'D:\\文件', preselect: [], files: [] })
    await scanDocuments(['D:\\文件'])
    const [url, init] = call(f)
    expect(url).toBe('/api/v1/imports/documents/scan')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body as string)).toEqual({ paths: ['D:\\文件'] })
  })

  it('importDocuments:POST /imports/documents/(結尾斜線),本體含 source_dir、names、category_id', async () => {
    const f = stubFetch(200, [])
    await importDocuments('D:\\文件', ['a.pdf', 'b.md'], 3)
    const [url, init] = call(f)
    expect(url).toBe('/api/v1/imports/documents/')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body as string)).toEqual({
      source_dir: 'D:\\文件',
      names: ['a.pdf', 'b.md'],
      category_id: 3,
    })
  })

  it('getDocument:GET /items/7/document', async () => {
    const f = stubFetch(200, { doc_type: 'txt', title: 't', lines: [] })
    await getDocument(7)
    const [url, init] = call(f)
    expect(url).toBe('/api/v1/items/7/document')
    expect(init.method).toBeUndefined()
  })

  it('originalUrl:有頁碼帶 #page=N,沒有就不帶', () => {
    expect(originalUrl(7)).toBe('/api/v1/items/7/original')
    expect(originalUrl(7, 3)).toBe('/api/v1/items/7/original#page=3')
  })
})

describe('services/documents 錯誤', () => {
  it('400 的 detail 原句成為錯誤訊息', async () => {
    stubFetch(400, { detail: '不支援 .doc;目前支援 PDF、.docx、.txt、.md' })
    await expect(scanDocuments(['D:\\舊.doc'])).rejects.toThrow(
      '不支援 .doc;目前支援 PDF、.docx、.txt、.md',
    )
  })
})

describe('services/prefs 文件路徑', () => {
  it('寫入文件路徑後,錄音路徑仍是原值', () => {
    setLastSourcePath('D:\\錄音')
    setLastDocumentPath('D:\\文件')
    expect(getLastSourcePath()).toBe('D:\\錄音')
    expect(getLastDocumentPath()).toBe('D:\\文件')
  })

  it('沒存過 → 空字串', () => {
    expect(getLastDocumentPath()).toBe('')
  })
})
