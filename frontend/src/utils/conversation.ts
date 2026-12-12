// 問答對話的純函式(utils 不 import services,型別以結構表示)。

// 語音結果附加到輸入框:text 空白 → base;base 非空且不以空白結尾 → 中間補一個空白。
export function appendTranscript(base: string, text: string): string {
  const added = text.trim()
  if (!added) return base
  if (!base) return added
  return /\s$/.test(base) ? base + added : `${base} ${added}`
}

export function scopeLabel(names: string[] | null): string {
  return names === null ? '全部' : names.join('、')
}

export function shouldShowRewrite(turn: {
  question: string
  standalone_question: string | null
}): boolean {
  return turn.standalone_question !== null && turn.standalone_question.trim() !== turn.question.trim()
}

export interface RestoredScope {
  scope: 'all' | 'some'
  selected: number[]
  dropped: boolean
}

// 舊對話最後一輪的範圍:只保留仍存在的分類;一個都不剩 → 全部並標記 dropped。
export function restoreScope(lastIds: number[] | null, existingIds: number[]): RestoredScope {
  if (lastIds === null) return { scope: 'all', selected: [], dropped: false }
  const selected = lastIds.filter((id) => existingIds.includes(id))
  if (selected.length === 0) return { scope: 'all', selected: [], dropped: true }
  return { scope: 'some', selected, dropped: false }
}

// 帶時區的 ISO 8601 → 本地時間 YYYY-MM-DD HH:mm;無法解析時原樣回傳。
export function formatTurnTime(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const pad = (n: number): string => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}
