// @vitest-environment node
import { describe, expect, it } from 'vitest'
import { formatUsd } from '../../src/utils/money'

describe('formatUsd', () => {
  it('null → —', () => expect(formatUsd(null)).toBe('—'))
  it('0 → US$0.0000', () => expect(formatUsd(0)).toBe('US$0.0000'))
  it('0.006 → US$0.0060', () => expect(formatUsd(0.006)).toBe('US$0.0060'))
  it('1.234 → US$1.23', () => expect(formatUsd(1.234)).toBe('US$1.23'))
})
