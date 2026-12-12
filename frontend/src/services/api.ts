// services/ 是唯一與後端(與其他外界)說話的一層:元件與 store 不直接 fetch。
// 理由是可測試性 —— 整層可以換成替身,而 utils/ 的純函式測起來零 mock。
import { API, jsonBody, request } from './http'

export interface VersionInfo {
  version: string
}

export interface Category {
  id: number
  name: string
  item_count: number
  has_graph: boolean
}

export type DocType = 'pdf' | 'docx' | 'txt' | 'md'

export interface Item {
  id: number
  kind: 'recording' | 'document'
  doc_type: DocType | null
  category_id: number
  title: string
  recorded_at: string | null
  duration_s: number | null
  timed: boolean
  source_changed: boolean
}

export interface Cue {
  start_ms: number
  end_ms: number
  text: string
}

export interface Transcript {
  cues: Cue[] | null
  lines: string[]
}

export type SourceStatus = 'new' | 'imported' | 'source_updated' | 'unavailable'

export interface SourceGroup {
  prefix: string
  status: SourceStatus
  reason: string | null
  item_id: number | null
  has_srt: boolean
  has_polished_txt: boolean
}

export interface ScanResult {
  source_dir: string
  preselect: string | null
  groups: SourceGroup[]
}

export interface ImportResult {
  prefix: string
  item_id: number | null
  title: string | null
  error: string | null
}

// 🔴 帶資源集合的路徑結尾要有斜線(`/items/`):打包版把 `/` 掛成 SPA 靜態檔,
// 少了斜線會先被靜態檔接走,補斜線的轉址沒有機會發生,結果是 404 而不是清單。
export function fetchVersion(): Promise<VersionInfo> {
  return request<VersionInfo>('/version')
}

export function listCategories(): Promise<Category[]> {
  return request<Category[]>('/categories/')
}

export function createCategory(name: string): Promise<Category> {
  return request<Category>('/categories/', jsonBody('POST', { name }))
}

export function renameCategory(id: number, name: string): Promise<Category> {
  return request<Category>(`/categories/${id}`, jsonBody('PATCH', { name }))
}

export function deleteCategory(id: number): Promise<void> {
  return request<void>(`/categories/${id}`, { method: 'DELETE' })
}

export function listItems(categoryId?: number | null): Promise<Item[]> {
  const query = categoryId == null ? '' : `?category_id=${categoryId}`
  return request<Item[]>(`/items/${query}`)
}

export function getItem(id: number): Promise<Item> {
  return request<Item>(`/items/${id}`)
}

export function moveItem(id: number, categoryId: number): Promise<Item> {
  return request<Item>(`/items/${id}`, jsonBody('PATCH', { category_id: categoryId }))
}

export function deleteItem(id: number): Promise<void> {
  return request<void>(`/items/${id}`, { method: 'DELETE' })
}

export function updateItemFromSource(id: number): Promise<Item> {
  return request<Item>(`/items/${id}/update-from-source`, { method: 'POST' })
}

// 音訊由 <audio src> 直接載入(瀏覽器自己送 Range),不經 fetch。
export function audioUrl(id: number): string {
  return `${API}/items/${id}/audio`
}

export function getTranscript(id: number): Promise<Transcript> {
  return request<Transcript>(`/items/${id}/transcript`)
}

export function scanSource(path: string): Promise<ScanResult> {
  return request<ScanResult>('/imports/scan', jsonBody('POST', { path }))
}

export function importGroups(
  sourceDir: string,
  prefixes: string[],
  categoryId: number,
): Promise<ImportResult[]> {
  return request<ImportResult[]>(
    '/imports/',
    jsonBody('POST', { source_dir: sourceDir, prefixes, category_id: categoryId }),
  )
}
