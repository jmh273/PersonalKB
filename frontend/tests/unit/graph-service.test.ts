import { afterEach, describe, expect, it, vi } from 'vitest'
import { deleteGraph, getGraph, importGraph, listGraphs } from '../../src/services/graph'

type Call = [string, RequestInit]

function stubFetch(status: number, body: unknown): ReturnType<typeof vi.fn> {
  const fn = vi.fn(async () => {
    if (status === 204) return new Response(null, { status })
    return new Response(JSON.stringify(body), { status })
  })
  vi.stubGlobal('fetch', fn)
  return fn
}

function call(fn: ReturnType<typeof vi.fn>): Call {
  return fn.mock.calls[0] as unknown as Call
}

function contentType(init: RequestInit): string | undefined {
  return (init.headers as Record<string, string>)['Content-Type']
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('services/graph 路徑與方法', () => {
  it('getGraph:GET /api/v1/categories/3/graph', async () => {
    const f = stubFetch(200, { category_id: 3, title: null, concepts: [], relations: [], groups: [], sources: [], unmatched: { concepts: 0, relations: 0, files: [] } })
    const graph = await getGraph(3)
    const [url, init] = call(f)
    expect(url).toBe('/api/v1/categories/3/graph')
    expect(init.method ?? 'GET').toBe('GET')
    expect(graph.category_id).toBe(3)
  })

  it('importGraph(replace=true):PUT ?replace=true、本體是傳入的 Blob、Content-Type 是 application/json', async () => {
    const f = stubFetch(200, { concepts: 2, relations: 1, groups: 0, unmatched: { concepts: 0, relations: 0, files: [] } })
    const blob = new Blob(['{"a":1}'], { type: 'application/json' })
    const result = await importGraph(3, blob, true)
    const [url, init] = call(f)
    expect(url).toBe('/api/v1/categories/3/graph?replace=true')
    expect(init.method).toBe('PUT')
    expect(init.body).toBe(blob)
    expect(contentType(init)).toBe('application/json')
    expect(result.concepts).toBe(2)
  })

  it('importGraph(replace=false):?replace=false', async () => {
    const f = stubFetch(200, { concepts: 1, relations: 0, groups: 0, unmatched: { concepts: 0, relations: 0, files: [] } })
    const blob = new Blob(['x'])
    await importGraph(5, blob, false)
    const [url, init] = call(f)
    expect(url).toBe('/api/v1/categories/5/graph?replace=false')
    expect(init.method).toBe('PUT')
    expect(init.body).toBe(blob)
    expect(contentType(init)).toBe('application/json')
  })

  it('deleteGraph:DELETE、204 → undefined', async () => {
    const f = stubFetch(204, null)
    await expect(deleteGraph(3)).resolves.toBeUndefined()
    const [url, init] = call(f)
    expect(url).toBe('/api/v1/categories/3/graph')
    expect(init.method).toBe('DELETE')
  })
})

describe('services/graph 列表(concept-graph-section)', () => {
  it('listGraphs:GET /api/v1/graphs/、回傳原樣', async () => {
    const body = [
      { category_id: 1, category_name: '中醫', status: 'ok', error: null, title: '古中醫', concepts: 5, relations: 3, groups: 1, updated_at: '2026-12-01T01:02:03+00:00' },
      { category_id: 2, category_name: '會議', status: 'error', error: '概念圖檔無法讀取:x', title: null, concepts: null, relations: null, groups: null, updated_at: null },
    ]
    const f = stubFetch(200, body)
    const result = await listGraphs()
    const [url, init] = call(f)
    expect(url).toBe('/api/v1/graphs/')
    expect(init?.method ?? 'GET').toBe('GET')
    expect(result).toEqual(body)
  })

  it('非 2xx 時錯誤訊息是後端 detail', async () => {
    stubFetch(503, { detail: '知識庫位置無效' })
    await expect(listGraphs()).rejects.toThrow('知識庫位置無效')
  })
})

describe('services/graph 錯誤', () => {
  it('非 2xx 時錯誤訊息是後端 detail(三個函式皆同)', async () => {
    stubFetch(404, { detail: '這個分類還沒有概念圖' })
    await expect(getGraph(3)).rejects.toThrow('這個分類還沒有概念圖')
    stubFetch(409, { detail: '分類「中醫」已有概念圖' })
    await expect(importGraph(3, new Blob(['x']), false)).rejects.toThrow('分類「中醫」已有概念圖')
    stubFetch(409, { detail: '檔案被占用:.pkb-graph.json' })
    await expect(deleteGraph(3)).rejects.toThrow('檔案被占用:.pkb-graph.json')
  })
})
