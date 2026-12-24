// 匯入來源的選擇視窗(import-source-picker design D4)。欄位與後端 schemas/source_picker.py 是同一份契約的兩側。
import { jsonBody, request } from './http'

export type PickKind = 'documents' | 'recordings'
export type PickMode = 'files' | 'folder'

export interface PickerAvailability {
  available: boolean
  reason: 'server' | 'remote' | 'unsupported' | null
}

export function getPickerAvailability(): Promise<PickerAvailability> {
  return request<PickerAvailability>('/source-picker/')
}

// 視窗開在執行主程式的電腦上,使用者選完才回應;取消為空清單。中止訊號會讓後端關掉視窗。
export async function pickSource(
  kind: PickKind,
  mode: PickMode,
  initial: string,
  signal: AbortSignal,
): Promise<string[]> {
  const response = await request<{ paths: string[] }>('/source-picker/', {
    ...jsonBody('PUT', { kind, mode, initial }),
    signal,
  })
  return response.paths
}
