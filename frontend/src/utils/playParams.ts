// 解析 ?t= 秒數:有限且非負才接受;超過長度由呼叫端判斷。
export function parsePlayTime(raw: string | null | undefined): number | null {
  if (raw == null || raw.trim() === '') return null
  const value = Number(raw)
  if (!Number.isFinite(value) || value < 0) return null
  return value
}
