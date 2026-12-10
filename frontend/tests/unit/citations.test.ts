// @vitest-environment node
import { describe, expect, it } from 'vitest'
import { sourceLink, splitAnswer } from '../../src/utils/citations'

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

describe('sourceLink', () => {
  it('有時間 → t 為秒', () => {
    expect(sourceLink({ item_id: 7, timed: true, start_ms: 75500 })).toEqual({
      path: '/items/7/play',
      query: { t: '75.5' },
    })
  })
  it('timed=false → 沒有 t', () => {
    const link = sourceLink({ item_id: 7, timed: false, start_ms: null })
    expect(link).toEqual({ path: '/items/7/play' })
    expect(link.query).toBeUndefined()
  })
  it('timed=false 即使 start_ms 有值也沒有 t', () => {
    expect(sourceLink({ item_id: 7, timed: false, start_ms: 5000 }).query).toBeUndefined()
  })
  it('timed=true 但 start_ms 為 null → 沒有 t', () => {
    expect(sourceLink({ item_id: 7, timed: true, start_ms: null }).query).toBeUndefined()
  })
})
