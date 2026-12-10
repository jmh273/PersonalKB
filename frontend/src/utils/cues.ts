// utils/ MUST NOT import services/:只需要 start_ms,用結構型別即可。
export interface TimedCue {
  start_ms: number
}

// 容差:吸收跳播後瀏覽器回報的時間略小於設定值(recording-player「目前句的判定」)。
export const CUE_TOLERANCE_MS = 50

// 在 start_ms(不遞減,由後端保證)上二分搜尋「start_ms <= tMs + 容差」的最大索引。
export function findCueIndex(cues: readonly TimedCue[], tMs: number): number | null {
  if (!Number.isFinite(tMs) || cues.length === 0) return null
  const limit = tMs + CUE_TOLERANCE_MS
  let lo = 0
  let hi = cues.length - 1
  let found: number | null = null
  while (lo <= hi) {
    const mid = (lo + hi) >> 1
    if (cues[mid]!.start_ms <= limit) {
      found = mid
      lo = mid + 1
    } else {
      hi = mid - 1
    }
  }
  return found
}
