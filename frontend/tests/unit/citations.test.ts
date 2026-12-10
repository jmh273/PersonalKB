// @vitest-environment node
import { describe, expect, it } from 'vitest'
import { sourceLink, sourceLocation, splitAnswer } from '../../src/utils/citations'
import type { LinkSource } from '../../src/utils/citations'

describe('splitAnswer', () => {
  it('文字與代號交錯', () => {
    expect(splitAnswer('預算[S1]週三[S2][S3]。')).toEqual([
      { kind: 'text', text: '預算' },
      { kind: 'code', n: 1 },
      { kind: 'text', text: '週三' },
      { kind: 'code', n: 2 },
      { kind: 'code', n: 3 },
      { kind: 'text', text: '。' },
    ])
  })
  it('沒有代號 → 單一文字', () => {
    expect(splitAnswer('沒有代號')).toEqual([{ kind: 'text', text: '沒有代號' }])
  })
  it('空字串 → 空', () => {
    expect(splitAnswer('')).toEqual([])
  })
})

function rec(over: Partial<LinkSource> = {}): LinkSource {
  return {
    item_id: 7,
    kind: 'recording',
    doc_type: null,
    timed: true,
    start_ms: 75500,
    page: null,
    heading_path: null,
    line_from: null,
    line_to: null,
    ...over,
  }
}

function doc(over: Partial<LinkSource>): LinkSource {
  return rec({ kind: 'document', timed: false, start_ms: null, ...over })
}

describe('sourceLink', () => {
  it('錄音有時間 → route,t 為秒', () => {
    expect(sourceLink(rec())).toEqual({
      type: 'route',
      to: { path: '/items/7/play', query: { t: '75.5' } },
    })
  })
  it('timed=false → 沒有 t', () => {
    expect(sourceLink(rec({ timed: false, start_ms: null }))).toEqual({
      type: 'route',
      to: { path: '/items/7/play' },
    })
  })
  it('timed=false 即使 start_ms 有值也沒有 t', () => {
    const link = sourceLink(rec({ timed: false, start_ms: 5000 }))
    expect(link.type === 'route' && link.to.query).toBeUndefined()
  })
  it('timed=true 但 start_ms 為 null → 沒有 t', () => {
    const link = sourceLink(rec({ start_ms: null }))
    expect(link.type === 'route' && link.to.query).toBeUndefined()
  })
  it('PDF → href,帶 #page=頁碼', () => {
    expect(sourceLink(doc({ doc_type: 'pdf', page: 3 }))).toEqual({
      type: 'href',
      href: '/api/v1/items/7/original#page=3',
    })
  })
  it('txt → 檢視頁,query 為行號字串', () => {
    expect(sourceLink(doc({ doc_type: 'txt', line_from: 12, line_to: 18 }))).toEqual({
      type: 'route',
      to: { path: '/items/7/view', query: { from: '12', to: '18' } },
    })
  })
  it('docx、md 同樣開檢視頁', () => {
    for (const doc_type of ['docx', 'md'] as const) {
      expect(sourceLink(doc({ doc_type, line_from: 1, line_to: 2 }))).toEqual({
        type: 'route',
        to: { path: '/items/7/view', query: { from: '1', to: '2' } },
      })
    }
  })
  it('文件沒有行號 → 檢視頁不帶 query', () => {
    expect(sourceLink(doc({ doc_type: 'docx' }))).toEqual({
      type: 'route',
      to: { path: '/items/7/view' },
    })
  })
})

describe('sourceLocation', () => {
  it('pdf 第 7 頁', () => {
    expect(sourceLocation(doc({ doc_type: 'pdf', page: 7 }))).toBe('第 7 頁')
  })
  it('docx 標題路徑以 > 連接;空路徑 → 空字串', () => {
    expect(sourceLocation(doc({ doc_type: 'docx', heading_path: ['第二章', '2.1 預算'] }))).toBe(
      '第二章 > 2.1 預算',
    )
    expect(sourceLocation(doc({ doc_type: 'docx', heading_path: [] }))).toBe('')
  })
  it('txt 行號範圍;單行寫「第 a 行」', () => {
    expect(sourceLocation(doc({ doc_type: 'txt', line_from: 12, line_to: 18 }))).toBe('第 12–18 行')
    expect(sourceLocation(doc({ doc_type: 'txt', line_from: 5, line_to: 5 }))).toBe('第 5 行')
  })
  it('md 標題路徑加行號', () => {
    expect(
      sourceLocation(doc({ doc_type: 'md', heading_path: ['A'], line_from: 3, line_to: 4 })),
    ).toBe('A,第 3–4 行')
  })
  it('md 沒有標題 → 只有行號', () => {
    expect(
      sourceLocation(doc({ doc_type: 'md', heading_path: [], line_from: 3, line_to: 4 })),
    ).toBe('第 3–4 行')
  })
  it('錄音 → 空字串', () => {
    expect(sourceLocation(rec())).toBe('')
  })
})
