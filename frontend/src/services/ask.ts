import type { DocType } from './api'
import { jsonBody, request } from './http'

export interface Source {
  code: number
  item_id: number
  title: string
  category_name: string
  timed: boolean
  start_ms: number | null
  end_ms: number | null
  excerpt: string
  // 文件出處的位置;錄音為 null(import-documents D8)
  kind: 'recording' | 'document'
  doc_type: DocType | null
  page: number | null
  heading_path: string[] | null
  line_from: number | null
  line_to: number | null
}

export interface AskResult {
  status: 'answered' | 'not_found' | 'blocked'
  answer: string | null
  reason: string | null
  sources: Source[]
  excluded_items: number
  cost_usd: number | null
}

// category_ids 為 null = 全部分類。
export function ask(question: string, categoryIds: number[] | null): Promise<AskResult> {
  return request<AskResult>('/ask/', jsonBody('POST', { question, category_ids: categoryIds }))
}
