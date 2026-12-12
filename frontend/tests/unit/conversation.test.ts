import { describe, expect, it } from 'vitest'
import {
  appendTranscript,
  formatTurnTime,
  restoreScope,
  scopeLabel,
  shouldShowRewrite,
} from '../../src/utils/conversation'

describe('appendTranscript', () => {
  it.each([
    ['請問', '預算何時審查', '請問 預算何時審查'],
    ['請問 ', '預算', '請問 預算'],
    ['', '預算', '預算'],
    ['請問', '  ', '請問'],
  ])('(%j, %j) → %j', (base, text, expected) => {
    expect(appendTranscript(base, text)).toBe(expected)
  })
})

describe('scopeLabel', () => {
  it('null → 全部;否則以「、」連接', () => {
    expect(scopeLabel(null)).toBe('全部')
    expect(scopeLabel(['會議', '講座'])).toBe('會議、講座')
  })
})

describe('shouldShowRewrite', () => {
  it('改寫非 null 且與原問題不同才顯示', () => {
    expect(shouldShowRewrite({ question: '那是誰提的', standalone_question: '預算審查是誰提的' })).toBe(true)
    expect(shouldShowRewrite({ question: '預算', standalone_question: ' 預算 ' })).toBe(false)
    expect(shouldShowRewrite({ question: '預算', standalone_question: null })).toBe(false)
  })
})

describe('restoreScope', () => {
  it('依 design D4', () => {
    expect(restoreScope([3], [1, 2])).toEqual({ scope: 'all', selected: [], dropped: true })
    expect(restoreScope([1, 3], [1, 2])).toEqual({ scope: 'some', selected: [1], dropped: false })
    expect(restoreScope(null, [1])).toEqual({ scope: 'all', selected: [], dropped: false })
  })
})

describe('formatTurnTime', () => {
  it('帶時區的 ISO → 本地 YYYY-MM-DD HH:mm', () => {
    const iso = '2026-12-12T01:05:00+00:00'
    const d = new Date(iso)
    const pad = (n: number) => String(n).padStart(2, '0')
    expect(formatTurnTime(iso)).toBe(
      `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`,
    )
  })
  it('無法解析 → 原字串', () => {
    expect(formatTurnTime('壞掉')).toBe('壞掉')
  })
})
