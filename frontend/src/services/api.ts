// services/ 是唯一與後端(與其他外界)說話的一層:元件與 store 不直接 fetch。
// 理由是可測試性 —— 整層可以換成替身,而 utils/ 的純函式測起來零 mock。
const API = '/api/v1'

export interface VersionInfo {
  version: string
}

export interface Category {
  id: number
  name: string
  item_count: number
}

export interface Item {
  id: number
  kind: 'recording' | 'document'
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

// 錯誤直接顯示後端給的原因(kb-library「錯誤直接說原因」):
// 非 2xx 時以回應的 detail 為訊息;本體不是 JSON 或沒有 detail 才退回 HTTP 狀態。
async function errorMessage(response: Response): Promise<string> {
  try {
    const body: unknown = await response.json()
    if (body && typeof body === 'object' && 'detail' in body) {
      const detail = (body as { detail: unknown }).detail
      if (typeof detail === 'string' && detail) return detail
    }
  } catch {
    // 本體不是 JSON
  }
  return `HTTP ${response.status}`
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(API + path, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  })
  if (!response.ok) {
    throw new Error(await errorMessage(response))
  }
  if (response.status === 204) {
    return undefined as T
  }
  return (await response.json()) as T
}

function jsonBody(method: string, body: unknown): RequestInit {
  return { method, body: JSON.stringify(body) }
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
