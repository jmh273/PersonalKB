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

export interface SourceLocation {
  path: string
  query?: { t: string }
}

interface LinkSource {
  item_id: number
  timed: boolean
  start_ms: number | null
}

export function sourceLink(source: LinkSource): SourceLocation {
  const path = `/items/${source.item_id}/play`
  if (source.timed && source.start_ms !== null) {
    return { path, query: { t: String(source.start_ms / 1000) } }
  }
  return { path }
}
