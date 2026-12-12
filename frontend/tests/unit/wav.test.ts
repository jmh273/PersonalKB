import { describe, expect, it } from 'vitest'
import { encodeWav } from '../../src/utils/wav'

function ascii(view: DataView, at: number): string {
  return String.fromCharCode(...[0, 1, 2, 3].map((i) => view.getUint8(at + i)))
}

describe('encodeWav', () => {
  const view = new DataView(encodeWav(new Float32Array([0, 1, -1]), 16000))

  it('長度 = 44 + 樣本數 × 2', () => {
    expect(view.byteLength).toBe(50)
  })

  it('標頭欄位', () => {
    expect(ascii(view, 0)).toBe('RIFF')
    expect(view.getUint32(4, true)).toBe(42)
    expect(ascii(view, 8)).toBe('WAVE')
    expect(ascii(view, 12)).toBe('fmt ')
    expect(view.getUint16(20, true)).toBe(1)
    expect(view.getUint16(22, true)).toBe(1)
    expect(view.getUint32(24, true)).toBe(16000)
    expect(view.getUint32(28, true)).toBe(32000)
    expect(view.getUint16(34, true)).toBe(16)
    expect(ascii(view, 36)).toBe('data')
    expect(view.getUint32(40, true)).toBe(6)
  })

  it('樣本依序 0、32767、-32768', () => {
    expect([44, 46, 48].map((at) => view.getInt16(at, true))).toEqual([0, 32767, -32768])
  })

  it('超出範圍夾在 -1～1', () => {
    const v = new DataView(encodeWav(new Float32Array([2, -2]), 16000))
    expect([44, 46].map((at) => v.getInt16(at, true))).toEqual([32767, -32768])
  })
})
