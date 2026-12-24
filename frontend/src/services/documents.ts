// 文件匯入與檢視的後端契約(import-documents design D10)。
import { API, jsonBody, request } from './http'
import type { DocType, SourceStatus } from './api'

export interface DocSourceFile {
  name: string
  doc_type: DocType
  status: SourceStatus
  reason: string | null
  item_id: number | null
}

export interface DocScanResult {
  source_dir: string
  preselect: string[]
  files: DocSourceFile[]
}

export interface DocImportResult {
  name: string
  item_id: number | null
  title: string | null
  error: string | null
  warning: string | null
  // 有待辨識的頁而元件不能用;沒有話要說時為 null
  needs_recognition: {
    pages: number[]
    whole: boolean
    component: 'not_installed' | 'incompatible' | 'broken' | 'unsupported'
    action: 'install' | 'update' | null
  } | null
}

export interface DocLine {
  no: number
  text: string
  page: number | null
  heading_level: number | null
}

// 需要說明的頁(還沒有文字或辨識中);blank 不列
export interface DocPageNote {
  page: number
  state: 'pending' | 'failed' | 'no_text'
  reason: string | null
}

export interface DocumentRead {
  doc_type: DocType
  title: string
  lines: DocLine[]
  // 非 PDF 為空清單與 null
  pages: DocPageNote[]
  page_count: number | null
}

// 🔴 集合路徑結尾帶斜線(同 api.ts 的理由)。
export function scanDocuments(paths: string[]): Promise<DocScanResult> {
  return request<DocScanResult>('/imports/documents/scan', jsonBody('POST', { paths }))
}

export function importDocuments(
  sourceDir: string,
  names: string[],
  categoryId: number,
): Promise<DocImportResult[]> {
  return request<DocImportResult[]>(
    '/imports/documents/',
    jsonBody('POST', { source_dir: sourceDir, names, category_id: categoryId }),
  )
}

export function getDocument(id: number): Promise<DocumentRead> {
  return request<DocumentRead>(`/items/${id}/document`)
}

// PDF 由瀏覽器內建檢視器在新分頁開啟,不經 fetch;`#page=N` 指到某頁。
export function originalUrl(id: number, page?: number | null): string {
  const base = `${API}/items/${id}/original`
  return page == null ? base : `${base}#page=${page}`
}
