import { describe, expect, it } from 'vitest'
import {
  marksByCue,
  minPrintedPage,
  pageLabel,
  pdfPageOf,
  pendingCount,
  printedPageOf,
} from '../../src/utils/pageLinks'

describe('頁碼互換', () => {
  it('位移 +2', () => {
    expect(pdfPageOf(31, 2)).toBe(33)
    expect(printedPageOf(33, 2)).toBe(31)
  })
  it('位移 −3', () => {
    expect(pdfPageOf(31, -3)).toBe(28)
    expect(printedPageOf(28, -3)).toBe(31)
  })
  it('未知位移以 0 換算', () => {
    expect(pdfPageOf(31, null)).toBe(31)
    expect(printedPageOf(31, null)).toBe(31)
  })
  it('小於 1 的印刷頁碼顯示「PDF n」', () => {
    expect(pageLabel(31, 33)).toBe('31')
    expect(pageLabel(1, 3)).toBe('1')
    expect(pageLabel(0, 2)).toBe('PDF 2')
    expect(pageLabel(-1, 1)).toBe('PDF 1')
  })
  it('輸入下限 = 1 − 位移', () => {
    expect(minPrintedPage(2)).toBe(-1)
    expect(minPrintedPage(-3)).toBe(4)
    expect(minPrintedPage(null)).toBe(1)
  })
})

const cues = [{ start_ms: 1000 }, { start_ms: 5000 }, { start_ms: 9000 }]
const mark = (id: number, cue_index: number | null, start_ms: number) => ({
  id,
  cue_index,
  start_ms,
})

describe('句子到頁次的對照', () => {
  it('依 cue_index 分組,同一句多筆保持順序', () => {
    const map = marksByCue([mark(1, 1, 5000), mark(2, 1, 5000), mark(3, 2, 9000)], cues)
    expect([...map.keys()]).toEqual([1, 2])
    expect(map.get(1)!.map((m) => m.id)).toEqual([1, 2])
  })
  it('找不到句子的以時間放到當時的句子旁;比第一句早的放第一句', () => {
    const map = marksByCue([mark(4, null, 7000), mark(5, null, 10), mark(6, null, 9000)], cues)
    expect(map.get(1)!.map((m) => m.id)).toEqual([4])
    expect(map.get(0)!.map((m) => m.id)).toEqual([5])
    expect(map.get(2)!.map((m) => m.id)).toEqual([6])
  })
  it('沒有句子 → 空', () => {
    expect(marksByCue([mark(1, null, 0)], []).size).toBe(0)
  })
})

describe('待確認筆數', () => {
  const doc = (offset: number | null, offset_check = false) => ({ offset, offset_check })
  const m = (check_reason: string | null, out_of_range = false) => ({ check_reason, out_of_range })

  it('頁次(有原因或超出範圍,一筆只算一次)+分界+位移', () => {
    expect(
      pendingCount({
        documents: [doc(2), doc(null), doc(-3, true)],
        ranges: [{ check_reason: 'cue_missing' }, { check_reason: null }],
        marks: [m('corrected'), m(null, true), m('cue_changed', true), m(null)],
      }),
    ).toBe(6)
  })
  it('位移 0 是已知,不算', () => {
    expect(pendingCount({ documents: [doc(0)], ranges: [], marks: [m(null)] })).toBe(0)
  })
})
