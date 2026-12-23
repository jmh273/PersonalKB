// 測試共用的自編頁次資料。位移固定 +2(講義甲)與 −3(講義乙)。
import type { LinkedDocument, PageLinksRead, PageMark, PageRange } from '../../src/services/pageLinks'

export function doc(over: Partial<LinkedDocument> = {}): LinkedDocument {
  const page_count = over.page_count ?? 71
  return {
    document_id: 7,
    title: '講義甲',
    page_count,
    offset: 2,
    offset_manual: false,
    offset_check: false,
    recognizing: false,
    other_recordings: 0,
    image_versions: Array.from({ length: page_count }, (_, i) => `v${i + 1}`),
    ...over,
  }
}

export const docB = (over: Partial<LinkedDocument> = {}): LinkedDocument =>
  doc({ document_id: 9, title: '講義乙', offset: -3, page_count: 50, ...over })

export function mark(over: Partial<PageMark> = {}): PageMark {
  return {
    id: 1,
    origin: 'auto',
    start_ms: 10_000,
    cue_index: 1,
    cue_text: '請看31頁',
    document_id: 7,
    document_chosen: false,
    pdf_page: 33,
    printed_page: 31,
    page_chosen: false,
    out_of_range: false,
    check_reason: null,
    ...over,
  }
}

export function range(over: Partial<PageRange> = {}): PageRange {
  return { id: 1, document_id: 9, from_ms: 20_000, check_reason: null, ...over }
}

export function links(over: Partial<PageLinksRead> = {}): PageLinksRead {
  return { documents: [doc()], ranges: [], marks: [mark()], ...over }
}
