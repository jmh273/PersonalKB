import { request } from './http'

export interface ComponentJob {
  phase: 'downloading' | 'installing'
  done_bytes: number
  total_bytes: number
}

export interface ComponentInfo {
  id: string
  name: string
  state: 'unsupported' | 'not_installed' | 'installed' | 'incompatible' | 'broken'
  installed_version: number | null
  // 要顯示哪個按鈕由後端決定;available=false 代表按下去不會被受理
  action: 'install' | 'update' | null
  available: boolean
  download_bytes: number | null
  reason: string | null
  // 上次工作失敗的原因
  error: string | null
  job: ComponentJob | null
}

export function listComponents(): Promise<ComponentInfo[]> {
  return request<ComponentInfo[]>('/components/')
}

export function installComponent(id: string): Promise<ComponentInfo> {
  return request<ComponentInfo>(`/components/${id}`, { method: 'PUT' })
}

export function cancelComponentJob(id: string): Promise<ComponentInfo> {
  return request<ComponentInfo>(`/components/${id}/job`, { method: 'DELETE' })
}

export function removeComponent(id: string): Promise<ComponentInfo> {
  return request<ComponentInfo>(`/components/${id}`, { method: 'DELETE' })
}
