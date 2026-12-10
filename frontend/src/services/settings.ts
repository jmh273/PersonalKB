import { jsonBody, request } from './http'

export interface PriceRow {
  model: string
  input: number | null
  output: number | null
  checked_on: string
  stale: boolean
}

export interface Settings {
  key: { state: 'unset' | 'set' | 'unreadable'; last4: string | null }
  text_model: string
  embedding_model: string
  prices: PriceRow[]
  kb_dir: { path: string; source: 'default' | 'env' | 'ui'; item_count: number }
}

export interface SettingsPatch {
  text_model?: string
  embedding_model?: string
  prices?: Omit<PriceRow, 'stale'>[]
}

export function getSettings(): Promise<Settings> {
  return request<Settings>('/settings/')
}

export function patchSettings(patch: SettingsPatch): Promise<Settings> {
  return request<Settings>('/settings/', jsonBody('PATCH', patch))
}

export function putKey(key: string): Promise<Settings> {
  return request<Settings>('/settings/key', jsonBody('PUT', { key }))
}

export function deleteKey(): Promise<Settings> {
  return request<Settings>('/settings/key', { method: 'DELETE' })
}

export function putKbDir(path: string): Promise<Settings> {
  return request<Settings>('/settings/kb-dir', jsonBody('PUT', { path }))
}
