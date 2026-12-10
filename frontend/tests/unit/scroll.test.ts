// @vitest-environment node
import { describe, expect, it } from 'vitest'
import { isOutOfView } from '../../src/utils/scroll'

const container = { top: 100, bottom: 300 }

describe('isOutOfView', () => {
  it('完全在容器內 → false', () => {
    expect(isOutOfView(container, { top: 150, bottom: 180 })).toBe(false)
  })
  it('完全在上方 → true', () => {
    expect(isOutOfView(container, { top: 20, bottom: 90 })).toBe(true)
  })
  it('完全在下方 → true', () => {
    expect(isOutOfView(container, { top: 310, bottom: 340 })).toBe(true)
  })
  it('上緣部分露出 → false', () => {
    expect(isOutOfView(container, { top: 80, bottom: 120 })).toBe(false)
  })
  it('下緣部分露出 → false', () => {
    expect(isOutOfView(container, { top: 280, bottom: 320 })).toBe(false)
  })
})
