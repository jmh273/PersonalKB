import { describe, expect, it } from 'vitest'
import { formatVersion } from '../../src/utils/version'

describe('formatVersion', () => {
  it.each([
    ['0.2.1', 'v0.2.1'],
    ['0.0.0-dev', 'v0.0.0-dev'],
    ['v1.0.0', 'v1.0.0'],
    ['V1.0.0', 'V1.0.0'],
    [' 0.2.1 ', 'v0.2.1'],
  ])('%j → %j', (input, expected) => {
    expect(formatVersion(input)).toBe(expected)
  })

  it.each([[''], ['   '], [undefined], [null], [123]])('%j → null', (input) => {
    expect(formatVersion(input)).toBeNull()
  })
})
