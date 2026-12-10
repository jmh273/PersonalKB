import { ref, type Ref } from 'vue'
import { findCueIndex, type TimedCue } from '../utils/cues'

export interface CueSyncOptions {
  cues: () => readonly TimedCue[] | null
  // 讀目前播放時間(毫秒)
  getTimeMs: () => number
  // 目前句改變時(含變成沒有目前句)呼叫
  onChange?: (index: number | null) => void
  // 注入排程:預設 requestAnimationFrame / cancelAnimationFrame
  schedule?: (callback: () => void) => number
  cancel?: (handle: number) => void
}

export interface CueSync {
  currentIndex: Ref<number | null>
  play: () => void
  pause: () => void
  seeked: () => void
}

export function useCueSync(options: CueSyncOptions): CueSync {
  const schedule = options.schedule ?? ((cb) => requestAnimationFrame(cb))
  const cancel = options.cancel ?? ((h) => cancelAnimationFrame(h))
  const currentIndex = ref<number | null>(null)
  let handle: number | null = null
  let running = false

  // 只在結果改變時寫入與通知:同一句內的畫格不重複更新。
  function update(): void {
    const cues = options.cues()
    const next = cues ? findCueIndex(cues, options.getTimeMs()) : null
    if (next !== currentIndex.value) {
      currentIndex.value = next
      options.onChange?.(next)
    }
  }

  function frame(): void {
    handle = null
    if (!running) return
    update()
    handle = schedule(frame)
  }

  function play(): void {
    if (running) return
    running = true
    handle = schedule(frame)
  }

  function pause(): void {
    running = false
    if (handle !== null) {
      cancel(handle)
      handle = null
    }
  }

  function seeked(): void {
    update()
  }

  return { currentIndex, play, pause, seeked }
}
