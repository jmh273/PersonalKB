// 概念圖的後端契約(knowledge-graph design D6);欄位與型別名稱逐字對應。
import { request } from './http'

export interface GraphRef {
  source: string
  line_from: number
  line_to: number
  anchor_line: number | null
  start_ms: number | null
}

export type GraphConfidence = 'extracted' | 'inferred' | 'ambiguous'

export interface GraphConcept {
  id: string
  label: string
  topic: string | null
  note: string | null
  refs: GraphRef[]
}

export interface GraphRelation {
  from: string
  to: string
  type: string
  confidence: GraphConfidence
  refs: GraphRef[]
}

export interface GraphGroup {
  id: string
  label: string
  concepts: string[]
}

export interface GraphSource {
  id: string
  file: string
  item_id: number | null
  item_title: string | null
  kind: 'recording' | 'document' | null
  doc_type: 'pdf' | 'docx' | 'txt' | 'md' | null
  timed: boolean
  stale: boolean
}

export interface GraphUnmatched {
  concepts: number
  relations: number
  files: string[]
}

export interface ConceptGraphRead {
  category_id: number
  title: string | null
  concepts: GraphConcept[]
  relations: GraphRelation[]
  groups: GraphGroup[]
  sources: GraphSource[]
  unmatched: GraphUnmatched
}

export interface GraphImportResult {
  concepts: number
  relations: number
  groups: number
  unmatched: GraphUnmatched
}

// 列表端點(concept-graph-section D3);欄位與型別逐字對應。
export interface GraphSummary {
  category_id: number
  category_name: string
  status: 'ok' | 'error'
  error: string | null
  title: string | null
  concepts: number | null
  relations: number | null
  groups: number | null
  updated_at: string | null
}

export function listGraphs(): Promise<GraphSummary[]> {
  return request<GraphSummary[]>('/graphs/')
}

export function getGraph(categoryId: number): Promise<ConceptGraphRead> {
  return request<ConceptGraphRead>(`/categories/${categoryId}/graph`)
}

// 本體直接是檔案位元組(不用 multipart);後端驗證後逐位元組寫入。
export function importGraph(
  categoryId: number,
  file: Blob,
  replace: boolean,
): Promise<GraphImportResult> {
  return request<GraphImportResult>(`/categories/${categoryId}/graph?replace=${replace}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: file,
  })
}

export function deleteGraph(categoryId: number): Promise<void> {
  return request<void>(`/categories/${categoryId}/graph`, { method: 'DELETE' })
}
