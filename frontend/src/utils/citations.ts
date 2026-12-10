export type AnswerPart = { kind: 'text'; text: string } | { kind: 'code'; n: number }

// 後端已把代號正規化成 `[S<n>]`,這裡只認這一種形式。
export function splitAnswer(text: string): AnswerPart[] {
  const parts: AnswerPart[] = []
  const re = /\[S(\d+)\]/g
  let last = 0
  for (const match of text.matchAll(re)) {
    const at = match.index ?? 0
    if (at > last) parts.push({ kind: 'text', text: text.slice(last, at) })
    parts.push({ kind: 'code', n: Number(match[1]) })
    last = at + match[0].length
  }
  if (last < text.length) parts.push({ kind: 'text', text: text.slice(last) })
  return parts
}

export interface RouteLocation {
  path: string
  query?: Record<string, string>
}

export type SourceLink = { type: 'route'; to: RouteLocation } | { type: 'href'; href: string }

export interface LinkSource {
  item_id: number
  kind: 'recording' | 'document'
  doc_type: 'pdf' | 'docx' | 'txt' | 'md' | null
  timed: boolean
  start_ms: number | null
  page: number | null
  heading_path: string[] | null
  line_from: number | null
  line_to: number | null
}

export function sourceLink(source: LinkSource): SourceLink {
  if (source.kind === 'document') {
    if (source.doc_type === 'pdf' && source.page !== null) {
      // utils/ 不 import services,所以網址前綴在此重複寫一次(與 services/documents.ts 的 originalUrl 同形)
      return { type: 'href', href: `/api/v1/items/${source.item_id}/original#page=${source.page}` }
    }
    const path = `/items/${source.item_id}/view`
    if (source.line_from !== null && source.line_to !== null) {
      return {
        type: 'route',
        to: { path, query: { from: String(source.line_from), to: String(source.line_to) } },
      }
    }
    return { type: 'route', to: { path } }
  }
  const path = `/items/${source.item_id}/play`
  if (source.timed && source.start_ms !== null) {
    return { type: 'route', to: { path, query: { t: String(source.start_ms / 1000) } } }
  }
  return { type: 'route', to: { path } }
}

// 顯示用的位置文字;沒有位置(錄音、沒有標題的 docx)→ 空字串,呼叫端不顯示。
export function sourceLocation(source: LinkSource): string {
  if (source.kind !== 'document') return ''
  const lines =
    source.line_from === null || source.line_to === null
      ? ''
      : source.line_from === source.line_to
        ? `第 ${source.line_from} 行`
        : `第 ${source.line_from}–${source.line_to} 行`
  const headings = (source.heading_path ?? []).join(' > ')
  switch (source.doc_type) {
    case 'pdf':
      return source.page === null ? '' : `第 ${source.page} 頁`
    case 'docx':
      return headings
    case 'txt':
      return lines
    case 'md':
      return [headings, lines].filter(Boolean).join(',')
    default:
      return ''
  }
}
