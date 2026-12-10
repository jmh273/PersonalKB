// @vitest-environment node
import { describe, expect, it } from 'vitest'
import { formatDate, formatDuration, formatMs } from '../../src/utils/format'

describe('formatDate', () => {
  it('只切字串取日期', () => {
    expect(formatDate('2026-11-30T14:05:09')).toBe('2026-11-30')
  })
  it('跨日邊界不經時區轉換', () => {
    expect(formatDate('2026-12-31T23:59:59')).toBe('2026-12-31')
  })
})

describe('formatDuration', () => {
  it('2530.5 → 42:10', () => {
    expect(formatDuration(2530.5)).toBe('42:10')
  })
  it('3725 → 1:02:05', () => {
    expect(formatDuration(3725)).toBe('1:02:05')
  })
  it('59.9 → 0:59', () => {
    expect(formatDuration(59.9)).toBe('0:59')
  })
})

describe('formatMs', () => {
  it('75500 → 1:15', () => {
    expect(formatMs(75500)).toBe('1:15')
  })
  it('3725000 → 1:02:05', () => {
    expect(formatMs(3725000)).toBe('1:02:05')
  })
})
