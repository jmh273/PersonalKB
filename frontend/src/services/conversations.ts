import type { Turn } from './ask'
import { jsonBody, request } from './http'

export interface ConversationSummary {
  id: number
  title: string
  created_at: string
  updated_at: string
  turn_count: number
}

export interface ConversationDetail {
  id: number
  title: string
  created_at: string
  updated_at: string
  turns: Turn[]
}

// q 為空(或只有空白)不帶參數。
export function listConversations(q?: string): Promise<ConversationSummary[]> {
  const keyword = (q ?? '').trim()
  const query = keyword ? `?q=${encodeURIComponent(keyword)}` : ''
  return request<ConversationSummary[]>(`/conversations/${query}`)
}

export function getConversation(id: number): Promise<ConversationDetail> {
  return request<ConversationDetail>(`/conversations/${id}`)
}

export function renameConversation(id: number, title: string): Promise<ConversationSummary> {
  return request<ConversationSummary>(`/conversations/${id}`, jsonBody('PATCH', { title }))
}

export function deleteConversation(id: number): Promise<void> {
  return request<void>(`/conversations/${id}`, { method: 'DELETE' })
}
