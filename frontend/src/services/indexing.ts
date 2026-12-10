import { request } from './http'

export type IndexItemState = 'queued' | 'running' | 'failed' | 'stale'

export interface IndexStatus {
  global: { state: 'ok' | 'missing' | 'stale' | 'model_changed'; reason: string | null }
  job: { running: boolean; done: number; total: number }
  // 只列非 ready 的項目
  items: { item_id: number; state: IndexItemState; reason: string | null }[]
}

export interface IndexEstimate {
  segments: number
  chars: number
  tokens: number
  model: string
  cost_usd: number | null
}

export function getIndexStatus(): Promise<IndexStatus> {
  return request<IndexStatus>('/index/')
}

export function estimateIndex(): Promise<IndexEstimate> {
  return request<IndexEstimate>('/index/estimate', { method: 'POST' })
}

export function rebuildIndex(): Promise<IndexStatus> {
  return request<IndexStatus>('/index/rebuild', { method: 'POST' })
}
