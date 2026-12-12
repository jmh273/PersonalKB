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

// 對話保存的出處快照:item_id 為 null(項目已刪除)時 available=false、連結不可點
export interface StoredSource extends Omit<Source, 'item_id'> {
  item_id: number | null
  available: boolean
}

export interface Turn {
  id: number
  seq: number
  question: string
  standalone_question: string | null
  rewrite_fallback: boolean
  category_ids: number[] | null
  category_names: string[] | null
  status: 'answered' | 'not_found' | 'blocked'
  answer: string | null
  reason: string | null
  sources: StoredSource[]
  excluded_items: number
  cost_usd: number | null
  created_at: string
}

export interface AskResult {
  status: 'answered' | 'not_found' | 'blocked'
  answer: string | null
  reason: string | null
  sources: Source[]
  excluded_items: number
  cost_usd: number | null
  conversation_id: number
  turn: Turn
}

// category_ids 為 null = 全部分類;conversationId 為 undefined 時請求本體不含 conversation_id。
export function ask(
  question: string,
  categoryIds: number[] | null,
  conversationId?: number,
): Promise<AskResult> {
  return request<AskResult>(
    '/ask/',
    jsonBody('POST', { question, category_ids: categoryIds, conversation_id: conversationId }),
  )
}
