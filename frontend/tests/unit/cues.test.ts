// @vitest-environment node
import { describe, expect, it } from 'vitest'
import { findCueIndex } from '../../src/utils/cues'

const cues = [
  { start_ms: 0, end_ms: 1000, text: 'a' },
  { start_ms: 1500, end_ms: 3000, text: 'b' },
  { start_ms: 5000, end_ms: 6000, text: 'c' },
]

describe('findCueIndex', () => {
  it('剛好在句首 → 該句', () => {
    expect(findCueIndex(cues, 1500)).toBe(1)
  })
  it('兩句之間的空白 → 前一句', () => {
    expect(findCueIndex(cues, 1200)).toBe(0)
  })
  it('最後一句之後 → 最後一句', () => {
    expect(findCueIndex(cues, 7000)).toBe(2)
  })
  it('容差內(差 40 毫秒)→ 下一句', () => {
    expect(findCueIndex(cues, 1460)).toBe(1)
  })
  it('容差外(差 60 毫秒)→ 前一句', () => {
    expect(findCueIndex(cues, 1440)).toBe(0)
  })
  // 邊界手算(spec:start_ms <= 播放時間 + 50ms):第二句 start=1500。
  // t=1450 → 上限 1500,1500 <= 1500 成立 → 1;t=1449 → 上限 1499,1500 <= 1499 不成立 → 0。
  it('剛好差 50 毫秒(t=1450)→ 下一句', () => {
    expect(findCueIndex(cues, 1450)).toBe(1)
  })
  it('差 51 毫秒(t=1449)→ 前一句', () => {
    expect(findCueIndex(cues, 1449)).toBe(0)
  })
  it('第一句之前 → null', () => {
    const late = [{ start_ms: 500, end_ms: 900, text: 'a' }]
    expect(findCueIndex(late, 100)).toBeNull()
  })
  it('空陣列 → null', () => {
    expect(findCueIndex([], 1000)).toBeNull()
  })
  it('NaN → null', () => {
    expect(findCueIndex(cues, Number.NaN)).toBeNull()
  })
  it('一千句等距,t=123456 → 123', () => {
    const many = Array.from({ length: 1000 }, (_, i) => ({
      start_ms: i * 1000,
      end_ms: i * 1000 + 900,
      text: String(i),
    }))
    expect(findCueIndex(many, 123456)).toBe(123)
  })
})
