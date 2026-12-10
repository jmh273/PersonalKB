export interface LineRange {
  from: number
  to: number
}

function positiveInt(raw: string | null | undefined): number | null {
  if (raw == null || !/^\d+$/.test(raw)) return null
  const n = Number(raw)
  return n >= 1 ? n : null
}

// 檢視頁的 ?from=&to=:正整數、起不大於訖、起不超過總行數才算合法;訖超過總行數夾到最後一行。
export function parseLineRange(
  from: string | null | undefined,
  to: string | null | undefined,
  total: number,
): LineRange | null {
  const a = positiveInt(from)
  const b = positiveInt(to)
  if (a === null || b === null || a > b || a > total) return null
  return { from: a, to: Math.min(b, total) }
}
