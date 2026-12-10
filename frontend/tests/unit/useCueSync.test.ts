import { describe, expect, it, vi } from 'vitest'
import { useCueSync } from '../../src/composables/useCueSync'

const cues = [
  { start_ms: 0, end_ms: 1000, text: 'a' },
  { start_ms: 1500, end_ms: 3000, text: 'b' },
  { start_ms: 5000, end_ms: 6000, text: 'c' },
]

function setup() {
  let timeMs = 0
  let pending: (() => void) | null = null
  let scheduled = 0
  const onChange = vi.fn()
  const sync = useCueSync({
    cues: () => cues,
    getTimeMs: () => timeMs,
    onChange,
    schedule: (cb) => {
      scheduled += 1
      pending = cb
      return scheduled
    },
    cancel: () => {
      pending = null
    },
  })
  return {
    sync,
    onChange,
    setTime: (ms: number) => {
      timeMs = ms
    },
    tick: () => {
      const cb = pending
      pending = null
      cb?.()
    },
    hasPending: () => pending !== null,
    scheduledCount: () => scheduled,
  }
}

describe('useCueSync', () => {
  it('同一句內推進 10 格 → onChange 只呼叫 1 次', () => {
    const t = setup()
    t.setTime(100)
    t.sync.play()
    for (let i = 0; i < 10; i++) {
      t.setTime(100 + i * 16)
      t.tick()
    }
    expect(t.onChange).toHaveBeenCalledTimes(1)
    expect(t.onChange).toHaveBeenCalledWith(0)
  })

  it('跨到下一句 → 再呼叫 1 次且 currentIndex 為新句', () => {
    const t = setup()
    t.sync.play()
    t.setTime(100)
    t.tick()
    t.setTime(1600)
    t.tick()
    expect(t.onChange).toHaveBeenCalledTimes(2)
    expect(t.onChange).toHaveBeenLastCalledWith(1)
    expect(t.sync.currentIndex.value).toBe(1)
  })

  it('pause 後不再排程下一格', () => {
    const t = setup()
    t.sync.play()
    t.tick()
    const before = t.scheduledCount()
    t.sync.pause()
    expect(t.hasPending()).toBe(false)
    t.tick()
    expect(t.scheduledCount()).toBe(before)
  })

  it('暫停時 seeked 到第三句 → 算一次、currentIndex 為 2', () => {
    const t = setup()
    t.setTime(5200)
    t.sync.seeked()
    expect(t.onChange).toHaveBeenCalledTimes(1)
    expect(t.sync.currentIndex.value).toBe(2)
    expect(t.hasPending()).toBe(false)
  })
})
