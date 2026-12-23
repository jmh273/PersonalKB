// PDF 辨識的後端契約(pdf-ocr design D6、D7、D8)。
import { API, jsonBody, request, send } from './http'

export type RecognitionState = 'waiting' | 'queued' | 'running' | 'failed' | 'stopped'

export interface RecognitionItem {
  item_id: number
  state: RecognitionState
  done: number
  total: number
  reason: string | null
  needs_component: boolean
}

export interface RecognitionStatus {
  component_ready: boolean
  // 只列有話要說的項目
  items: RecognitionItem[]
}

export interface PageData {
  page: number
  page_count: number
  // design D8 沒有列舉單頁的 state;這裡只依賴 D4 的 'pending'、'failed',其他值不顯示任何狀態
  state: string
  text: string
  edited: boolean
  rotation: number
  image_version: string
  reason: string | null
}

export function getRecognitionStatus(): Promise<RecognitionStatus> {
  return request<RecognitionStatus>('/recognition/')
}

export function getPage(id: number, page: number): Promise<PageData> {
  return request<PageData>(`/items/${id}/pages/${page}`)
}

// 寫入端點的回應本體契約沒有定義:一律不解析,寫完由呼叫端重讀。
export function savePage(id: number, page: number, text: string): Promise<void> {
  return send(`/items/${id}/pages/${page}`, jsonBody('PUT', { text }))
}

export function setPageRotation(id: number, page: number, rotation: number): Promise<void> {
  return send(`/items/${id}/pages/${page}/rotation`, jsonBody('PUT', { rotation }))
}

export function recognizePage(id: number, page: number, overwriteEdited: boolean): Promise<void> {
  return send(
    `/items/${id}/pages/${page}/recognition`,
    jsonBody('PUT', { overwrite_edited: overwriteEdited }),
  )
}

export function recognizeDocument(id: number, scope: 'all' | 'failed'): Promise<void> {
  return send(`/items/${id}/recognition`, jsonBody('PUT', { scope }))
}

// <img src> 直接載入;版本由後端給,轉向後網址改變,不會拿到瀏覽器留存的舊圖。
export function pageImageUrl(id: number, page: number, version: string): string {
  return `${API}/items/${id}/pages/${page}/image?v=${encodeURIComponent(version)}`
}
