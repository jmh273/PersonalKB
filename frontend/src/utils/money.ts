// 費用不明(null)顯示「—」,不顯示 0;< 1 美元四位小數,>= 1 兩位小數。
export function formatUsd(value: number | null): string {
  if (value === null) return '—'
  return `US$${value.toFixed(value < 1 ? 4 : 2)}`
}
