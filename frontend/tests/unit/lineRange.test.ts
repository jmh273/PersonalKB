// @vitest-environment node
import { describe, expect, it } from 'vitest'
import { parseLineRange } from '../../src/utils/lineRange'

describe('parseLineRange', () => {
  it('合法', () => {
    expect(parseLineRange('12', '18', 40)).toEqual({ from: 12, to: 18 })
  })
  it('非數字 → null', () => {
    expect(parseLineRange('abc', '18', 40)).toBeNull()
  })
  it('起大於訖 → null', () => {
    expect(parseLineRange('18', '12', 40)).toBeNull()
  })
  it('起超過總行數 → null', () => {
    expect(parseLineRange('41', '45', 40)).toBeNull()
  })
  it('起為 0 → null', () => {
    expect(parseLineRange('0', '3', 40)).toBeNull()
  })
  it('訖超過總行數 → 夾到最後一行', () => {
    expect(parseLineRange('3', '50', 40)).toEqual({ from: 3, to: 40 })
  })
  it('缺少或小數 → null', () => {
    expect(parseLineRange(undefined, '3', 40)).toBeNull()
    expect(parseLineRange('3', undefined, 40)).toBeNull()
    expect(parseLineRange('1.5', '3', 40)).toBeNull()
    expect(parseLineRange('', '3', 40)).toBeNull()
  })
})
