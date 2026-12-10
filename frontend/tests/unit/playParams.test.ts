// @vitest-environment node
import { describe, expect, it } from 'vitest'
import { parsePlayTime } from '../../src/utils/playParams'

describe('parsePlayTime', () => {
  it('75.5 → 75.5', () => expect(parsePlayTime('75.5')).toBe(75.5))
  it('0 → 0', () => expect(parsePlayTime('0')).toBe(0))
  it('abc → null', () => expect(parsePlayTime('abc')).toBeNull())
  it('-1 → null', () => expect(parsePlayTime('-1')).toBeNull())
  it('Infinity → null', () => expect(parsePlayTime('Infinity')).toBeNull())
  it('缺 → null', () => {
    expect(parsePlayTime(undefined)).toBeNull()
    expect(parsePlayTime(null)).toBeNull()
  })
  it('空字串 → null(不是 0)', () => expect(parsePlayTime('')).toBeNull())
})
