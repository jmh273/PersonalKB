// 後端回的版號不含「v」(例如 0.2.1);顯示時補上。取不到有意義的字串時回 null(呼叫端不顯示)。
export function formatVersion(raw: unknown): string | null {
  if (typeof raw !== 'string') return null
  const trimmed = raw.trim()
  if (!trimmed) return null
  return /^[vV]/.test(trimmed) ? trimmed : `v${trimmed}`
}
