// @vitest-environment node
import { describe, expect, it } from 'vitest'
import {
  formatDate,
  formatDuration,
  formatMegabytes,
  formatMs,
  formatPageList,
} from '../../src/utils/format'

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

describe('formatMegabytes', () => {
  it('1 MB = 1048576 位元組,四捨五入到整數', () => {
    expect(formatMegabytes(110519214)).toBe('105 MB')
    expect(formatMegabytes(1048576)).toBe('1 MB')
    expect(formatMegabytes(1572864)).toBe('2 MB')
    expect(formatMegabytes(1572863)).toBe('1 MB')
    expect(formatMegabytes(0)).toBe('0 MB')
  })
})

describe('formatPageList', () => {
  it('10 頁以內全列;超過用「等共 N 頁」', () => {
    expect(formatPageList([3])).toBe('第 3 頁')
    expect(formatPageList([1, 2, 3, 4, 5, 6, 7, 8, 9, 10])).toBe('第 1、2、3、4、5、6、7、8、9、10 頁')
    expect(formatPageList([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11])).toBe(
      '第 1、2、3、4、5、6、7、8、9、10 等共 11 頁',
    )
  })
})
