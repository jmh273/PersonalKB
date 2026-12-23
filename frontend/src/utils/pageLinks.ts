// 頁次連結的純函式(page-links design D3、D11、D12)。
// 兩種頁碼:printed = 書上印的(逐字稿講的、畫面顯示的);pdf = 第幾張圖。位移屬於 PDF。
import { findCueIndex, type TimedCue } from './cues'

// 位移未知(null)時以 0 換算;「待確認」由畫面另外標示
export function pdfPageOf(printedPage: number, offset: number | null): number {
  return printedPage + (offset ?? 0)
}

export function printedPageOf(pdfPage: number, offset: number | null): number {
  return pdfPage - (offset ?? 0)
}

// 頁碼輸入框的下限:對應到 PDF 第 1 頁的印刷頁碼
export function minPrintedPage(offset: number | null): number {
  return printedPageOf(1, offset)
}

export function pageLabel(printedPage: number, pdfPage: number): string {
  return printedPage < 1 ? `PDF ${pdfPage}` : String(printedPage)
}

// 字幕旁的頁碼:一次建好。找不到句子的(cue_index 為 null)以時間放到當時的句子旁。
export function marksByCue<M extends { cue_index: number | null; start_ms: number }>(
  marks: readonly M[],
  cues: readonly TimedCue[],
): Map<number, M[]> {
  const map = new Map<number, M[]>()
  if (cues.length === 0) return map
  for (const mark of marks) {
    const index = mark.cue_index ?? findCueIndex(cues, mark.start_ms) ?? 0
    const list = map.get(index)
    if (list) list.push(mark)
    else map.set(index, [mark])
  }
  return map
}

// 編輯圖示旁的筆數:待確認的頁次、分界與位移
export function pendingCount(links: {
  documents: readonly { offset: number | null; offset_check: boolean }[]
  ranges: readonly { check_reason: string | null }[]
  marks: readonly { check_reason: string | null; out_of_range: boolean }[]
}): number {
  return (
    links.documents.filter((d) => d.offset === null || d.offset_check).length +
    links.ranges.filter((r) => r.check_reason !== null).length +
    links.marks.filter((m) => m.check_reason !== null || m.out_of_range).length
  )
}

// 刪除 PDF 前的確認:有錄音連到它時寫明幾筆
export function deleteTargetOf(title: string, linkedRecordings: number): string {
  return linkedRecordings > 0 ? `${title}:${linkedRecordings} 筆錄音的頁次連結會一起移除` : title
}
