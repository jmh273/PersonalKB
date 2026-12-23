// 頁次連結的後端契約(page-links design D8)。
// 除了位移與筆數查詢,每個端點都回整份 PageLinksRead:呼叫端直接換掉,不自行推算。
import { jsonBody, request, send } from './http'

export type CheckReason = 'corrected' | 'cue_changed' | 'cue_missing' | 'doc_changed'

export interface LinkedDocument {
  document_id: number
  title: string
  page_count: number
  // null = 未知(不是 0)
  offset: number | null
  offset_manual: boolean
  // 更新 PDF 後手動位移無法確認
  offset_check: boolean
  recognizing: boolean
  other_recordings: number
  // 一頁一個,給頁面圖的 v
  image_versions: string[]
}

export interface PageRange {
  id: number
  document_id: number
  from_ms: number
  check_reason: CheckReason | null
}

export interface PageMark {
  id: number
  origin: 'auto' | 'manual'
  start_ms: number
  cue_index: number | null
  cue_text: string
  document_id: number
  document_chosen: boolean
  pdf_page: number
  printed_page: number
  page_chosen: boolean
  out_of_range: boolean
  check_reason: CheckReason | null
}

export interface PageLinksRead {
  documents: LinkedDocument[]
  ranges: PageRange[]
  marks: PageMark[]
}

export interface NewMark {
  cue_index: number
  start_ms: number
  document_id: number
  pdf_page: number
}

export interface MarkPatch {
  pdf_page?: number
  document_id?: number
  confirmed?: boolean
}

export interface NewRange {
  cue_index: number
  start_ms: number
  document_id: number
}

const base = (recordingId: number) => `/items/${recordingId}/page-links`

export function getPageLinks(recordingId: number): Promise<PageLinksRead> {
  return request<PageLinksRead>(base(recordingId))
}

export function linkDocuments(recordingId: number, documentIds: number[]): Promise<PageLinksRead> {
  return request<PageLinksRead>(
    `${base(recordingId)}/documents`,
    jsonBody('POST', { document_ids: documentIds }),
  )
}

export function reorderDocuments(
  recordingId: number,
  documentIds: number[],
): Promise<PageLinksRead> {
  return request<PageLinksRead>(
    `${base(recordingId)}/documents`,
    jsonBody('PUT', { document_ids: documentIds }),
  )
}

export function unlinkDocument(recordingId: number, documentId: number): Promise<PageLinksRead> {
  return request<PageLinksRead>(`${base(recordingId)}/documents/${documentId}`, {
    method: 'DELETE',
  })
}

export function addMark(recordingId: number, mark: NewMark): Promise<PageLinksRead> {
  return request<PageLinksRead>(`${base(recordingId)}/marks`, jsonBody('POST', mark))
}

export function patchMark(
  recordingId: number,
  markId: number,
  patch: MarkPatch,
): Promise<PageLinksRead> {
  return request<PageLinksRead>(`${base(recordingId)}/marks/${markId}`, jsonBody('PATCH', patch))
}

export function deleteMark(recordingId: number, markId: number): Promise<PageLinksRead> {
  return request<PageLinksRead>(`${base(recordingId)}/marks/${markId}`, { method: 'DELETE' })
}

export function addRange(recordingId: number, range: NewRange): Promise<PageLinksRead> {
  return request<PageLinksRead>(`${base(recordingId)}/ranges`, jsonBody('POST', range))
}

export function confirmRange(recordingId: number, rangeId: number): Promise<PageLinksRead> {
  return request<PageLinksRead>(
    `${base(recordingId)}/ranges/${rangeId}`,
    jsonBody('PATCH', { confirmed: true }),
  )
}

export function deleteRange(recordingId: number, rangeId: number): Promise<PageLinksRead> {
  return request<PageLinksRead>(`${base(recordingId)}/ranges/${rangeId}`, { method: 'DELETE' })
}

// 位移屬於 PDF;null = 回到自動。回 204,呼叫端要重讀。
export function setPageOffset(documentId: number, offset: number | null): Promise<void> {
  return send(`/items/${documentId}/page-offset`, jsonBody('PUT', { offset }))
}

export function getLinkedRecordings(documentId: number): Promise<{ count: number }> {
  return request<{ count: number }>(`/items/${documentId}/linked-recordings`)
}
