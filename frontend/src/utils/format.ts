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

// 位元組 → MB(1 MB = 1048576 位元組,四捨五入到整數)。
export function formatMegabytes(bytes: number): string {
  return `${Math.round(bytes / 1048576)} MB`
}

const MAX_LISTED_PAGES = 10

// 頁碼清單:超過 10 頁只列前 10 頁,寫「等共 N 頁」(與後端同一種寫法)。
export function formatPageList(pages: number[]): string {
  const listed = pages.slice(0, MAX_LISTED_PAGES).join('、')
  const suffix = pages.length > MAX_LISTED_PAGES ? `等共 ${pages.length} 頁` : '頁'
  return `第 ${listed} ${suffix}`
}
