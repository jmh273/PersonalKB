// services/ 是唯一與後端(與其他外界)說話的一層:元件與 store 不直接 fetch。
// 理由是可測試性 —— 整層可以換成替身,而 utils/ 的純函式測起來零 mock。
const API = '/api/v1'

export interface VersionInfo {
  version: string
}

export interface Item {
  id: number
  name: string
  created_at: string
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(API + path, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  })
  if (!response.ok) {
    throw new Error(`${init?.method ?? 'GET'} ${path} failed: HTTP ${response.status}`)
  }
  return (await response.json()) as T
}

// 🔴 帶資源集合的路徑結尾要有斜線(`/items/`):打包版把 `/` 掛成 SPA 靜態檔,
// 少了斜線會先被靜態檔接走,補斜線的轉址沒有機會發生,結果是 404 而不是清單。
export function fetchVersion(): Promise<VersionInfo> {
  return request<VersionInfo>('/version')
}

export function listItems(): Promise<Item[]> {
  return request<Item[]>('/items/')
}

export function createItem(name: string): Promise<Item> {
  return request<Item>('/items/', { method: 'POST', body: JSON.stringify({ name }) })
}
