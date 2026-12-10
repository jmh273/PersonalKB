// recorded_at 是不帶時區的本地時間 ISO 字串:只切字串,不經 Date(避免時區位移)。
export function formatDate(recordedAt: string): string {
  return recordedAt.slice(0, 10)
}

// 秒數 → m:ss 或 h:mm:ss(無條件捨去小數)。
export function formatDuration(seconds: number): string {
  const total = Math.floor(seconds)
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = total % 60
  const ss = String(s).padStart(2, '0')
  if (h > 0) return `${h}:${String(m).padStart(2, '0')}:${ss}`
  return `${m}:${ss}`
}

// 毫秒 → m:ss 或 h:mm:ss(無條件捨去)。
export function formatMs(ms: number): string {
  return formatDuration(ms / 1000)
}
