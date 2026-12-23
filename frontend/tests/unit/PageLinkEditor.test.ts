import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, type PropType } from 'vue'

vi.mock('../../src/services/pageLinks', () => ({
  getPageLinks: vi.fn(),
  setPageOffset: vi.fn(),
  reorderDocuments: vi.fn(),
  unlinkDocument: vi.fn(),
  addMark: vi.fn(),
  patchMark: vi.fn(),
  deleteMark: vi.fn(),
  addRange: vi.fn(),
  confirmRange: vi.fn(),
  deleteRange: vi.fn(),
}))

import * as service from '../../src/services/pageLinks'
import type { PageLinksRead } from '../../src/services/pageLinks'
import PageLinkEditor from '../../src/components/PageLinkEditor.vue'
import { usePageLinks } from '../../src/composables/usePageLinks'
import type { PageRef } from '../../src/composables/usePageFollow'
import { doc, docB, links, mark, range } from './pageLinksFakes'
import { FakeImage } from './imageFake'

const s = vi.mocked(service)

const cues = [
  { start_ms: 0, end_ms: 9000, text: '開場' },
  { start_ms: 10_000, end_ms: 15_000, text: '請看31頁' },
  { start_ms: 2_480_000, end_ms: 2_490_000, text: '再看31頁' },
]

// 真的 usePageLinks 加上修正畫面:寫入與輪詢走正式路徑,只有服務是替身
const Host = defineComponent({
  props: {
    currentIndex: { type: null as unknown as PropType<number | null>, default: 1 },
    target: { type: Object as PropType<PageRef | null>, default: null },
  },
  emits: ['done', 'seek', 'add-documents'],
  setup(props, { emit }) {
    const pageLinks = usePageLinks(() => 5)
    void pageLinks.load()
    return () =>
      pageLinks.links.value &&
      h(PageLinkEditor, {
        recordingId: 5,
        links: pageLinks.links.value,
        cues,
        currentIndex: props.currentIndex,
        target: props.target ?? { documentId: 7, page: 33 },
        write: pageLinks.write,
        setOffset: pageLinks.setOffset,
        onDone: () => emit('done'),
        onSeek: (ms: number) => emit('seek', ms),
        onAddDocuments: () => emit('add-documents'),
      })
  },
})

const wrappers: { unmount: () => void }[] = []

async function render(initial: PageLinksRead = links(), props: Record<string, unknown> = {}) {
  s.getPageLinks.mockResolvedValueOnce(initial)
  const w = mount(Host, { attachTo: document.body, props })
  wrappers.push(w)
  await flushPromises()
  return w
}
type Wrapper = Awaited<ReturnType<typeof render>>

const id = (name: string) => `[data-testid="${name}"]`
const has = (w: Wrapper, name: string) => w.find(id(name)).exists()
const field = (w: Wrapper, name: string) => w.get(id(name)).element as HTMLInputElement
const isDisabled = (w: Wrapper, name: string) => w.get(id(name)).attributes('disabled') !== undefined
const preview = () =>
  FakeImage.urls().filter((u) => u.includes('/pages/'))
const shownImage = (w: Wrapper) =>
  w.find(id('pane-image')).exists() ? w.get(id('pane-image')).attributes('src') : null

// 打字但不離開輸入框:只送 input(setValue 會連 change 一起送)
async function type(w: Wrapper, name: string, value: string) {
  await w.get(id(name)).trigger('focus')
  field(w, name).value = value
  await w.get(id(name)).trigger('input')
  await flushPromises()
}
async function leave(w: Wrapper, name: string) {
  await w.get(id(name)).trigger('blur')
  await flushPromises()
}

const two = (over: Partial<PageLinksRead> = {}): PageLinksRead =>
  links({
    documents: [doc(), docB()],
    marks: [mark(), mark({ id: 2, start_ms: 2_480_000, cue_index: 2, document_id: 9, pdf_page: 28 })],
    ranges: [range({ from_ms: 2_480_000 })],
    ...over,
  })

beforeEach(() => {
  vi.resetAllMocks()
  FakeImage.reset(true)
  vi.stubGlobal('Image', FakeImage)
})
afterEach(() => {
  wrappers.splice(0).forEach((w) => w.unmount())
  document.body.innerHTML = ''
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('PageLinkEditor 元素表', () => {
  it('一份:有的元素', async () => {
    const w = await render()
    expect(w.get(id('doc-7')).text()).toContain('講義甲')
    expect(w.get(id('doc-7')).text()).toContain('PDF 頁碼比書上多')
    expect(field(w, 'offset-7').value).toBe('2')
    for (const name of ['unlink-7', 'add-documents', 'add-mark', 'editor-done', 'mark-1-time',
      'mark-1-page', 'mark-1-delete']) {
      expect(has(w, name), name).toBe(true)
    }
    expect(w.get(id('mark-1-time')).text()).toBe('0:10')
    expect(w.get(id('mark-1')).text()).toContain('請看31頁')
    expect(field(w, 'mark-1-page').value).toBe('31')
    expect(w.get(id('editor-done')).classes()).toContain('primary')
    // 狀態與次要元素平常不出現
    for (const name of ['offset-pending-7', 'shared-7', 'mark-1-pending', 'page-pane',
      'editor-error']) {
      expect(has(w, name), name).toBe(false)
    }
  })

  it('一份時沒有選單、分界按鈕、主講義與上移;兩份時都有', async () => {
    const multi = ['mark-1-doc', 'mark-1-from', 'doc-7-main', 'doc-up-9']
    const one = await render()
    for (const name of multi) expect(has(one, name), name).toBe(false)
    const both = await render(two())
    for (const name of multi) expect(has(both, name), name).toBe(true)
    expect(has(both, 'doc-up-7')).toBe(false)
    expect(has(both, 'doc-9-main')).toBe(false)
    expect(both.get(id('range-1')).text()).toContain('41:20 起用 講義乙')
    expect(has(both, 'range-1-delete')).toBe(true)
  })

  it('分界列排在同一時間的頁次之前', async () => {
    const w = await render(two())
    const rows = w.findAll('.rows > li').map((l) => l.attributes('data-testid'))
    expect(rows).toEqual(['mark-1', 'range-1', 'mark-2'])
  })

  it('另有錄音共用', async () => {
    const w = await render(links({ documents: [doc({ other_recordings: 5 })] }))
    expect(w.get(id('shared-7')).text()).toBe('另有 5 筆錄音共用')
  })

  it.each([
    ['corrected', '同一句有更正'],
    ['cue_changed', '句子改過'],
    ['cue_missing', '找不到這句'],
    ['doc_changed', '講義這一頁改過'],
  ] as const)('待確認 %s', async (check_reason, text) => {
    s.patchMark.mockResolvedValue(links())
    const w = await render(links({ marks: [mark({ check_reason })] }))
    expect(w.get(id('mark-1-pending')).text()).toBe('待確認')
    expect(w.get(id('mark-1-reason')).text()).toBe(text)
    await w.get(id('mark-1-confirm')).trigger('click')
    await flushPromises()
    expect(s.patchMark).toHaveBeenCalledWith(5, 1, { confirmed: true })
    expect(has(w, 'mark-1-pending')).toBe(false)
  })

  it('超出範圍:寫共幾頁,沒有確認', async () => {
    const w = await render(
      links({ marks: [mark({ pdf_page: 87, printed_page: 85, out_of_range: true })] }),
    )
    expect(w.get(id('mark-1-reason')).text()).toBe('超出範圍(共 71 頁)')
    expect(has(w, 'mark-1-confirm')).toBe(false)
  })

  it('分界待確認可確認、可移除', async () => {
    const next = two({ ranges: [] })
    s.confirmRange.mockResolvedValue(two())
    s.deleteRange.mockResolvedValue(next)
    const w = await render(two({ ranges: [range({ from_ms: 2_480_000, check_reason: 'cue_changed' })] }))
    expect(w.get(id('range-1-reason')).text()).toBe('句子改過')
    await w.get(id('range-1-confirm')).trigger('click')
    await flushPromises()
    expect(s.confirmRange).toHaveBeenCalledWith(5, 1)
    expect(has(w, 'range-1-confirm')).toBe(false)
    await w.get(id('range-1-delete')).trigger('click')
    await flushPromises()
    expect(s.deleteRange).toHaveBeenCalledWith(5, 1)
    expect(has(w, 'range-1')).toBe(false)
  })

  it('印刷頁碼小於 1 的列顯示「PDF 1」', async () => {
    const w = await render(links({ marks: [mark({ pdf_page: 1, printed_page: -1 })] }))
    expect(field(w, 'mark-1-page').value).toBe('-1')
    expect(w.get(id('mark-1-pdf')).text()).toBe('PDF 1')
    expect(field(w, 'mark-1-page').min).toBe('-1')
  })
})

describe('PageLinkEditor 頁碼輸入', () => {
  it('選列顯示那一頁;打字時圖跟著換、不儲存;離開才儲存 PDF 頁', async () => {
    s.patchMark.mockResolvedValue(links({ marks: [mark({ pdf_page: 34, printed_page: 32 })] }))
    const w = await render()
    await w.get(id('mark-1')).trigger('click')
    await flushPromises()
    expect(shownImage(w)).toContain('/items/7/pages/33/')
    expect(has(w, 'pane-prev')).toBe(false)
    vi.useFakeTimers()
    await w.get(id('mark-1-page')).trigger('focus')
    field(w, 'mark-1-page').value = '32'
    await w.get(id('mark-1-page')).trigger('input')
    await vi.advanceTimersByTimeAsync(200)
    expect(shownImage(w)).toContain('/items/7/pages/34/')
    expect(s.patchMark).not.toHaveBeenCalled()
    await w.get(id('mark-1-page')).trigger('keydown.enter')
    await vi.advanceTimersByTimeAsync(0)
    expect(s.patchMark).toHaveBeenCalledWith(5, 1, { pdf_page: 34 })
    await w.get(id('mark-1-page')).trigger('blur')
    await vi.advanceTimersByTimeAsync(0)
    expect(s.patchMark).toHaveBeenCalledTimes(1)
    expect(field(w, 'mark-1-page').value).toBe('32')
  })

  it('焦點移到輸入框即選取該列;位移 −3 的那份換算', async () => {
    s.patchMark.mockResolvedValue(two())
    const w = await render(two())
    await w.get(id('mark-2-page')).trigger('focus')
    await flushPromises()
    expect(shownImage(w)).toContain('/items/9/pages/28/')
    await type(w, 'mark-2-page', '33')
    await leave(w, 'mark-2-page')
    expect(s.patchMark).toHaveBeenCalledWith(5, 2, { pdf_page: 30 })
  })

  it('沒改就離開不儲存;清空離開還原', async () => {
    const w = await render()
    await w.get(id('mark-1-page')).trigger('focus')
    await leave(w, 'mark-1-page')
    await type(w, 'mark-1-page', '')
    await leave(w, 'mark-1-page')
    expect(s.patchMark).not.toHaveBeenCalled()
    expect(field(w, 'mark-1-page').value).toBe('31')
  })

  it('Esc 還原,之後離開不儲存', async () => {
    const w = await render()
    await type(w, 'mark-1-page', '40')
    await w.get(id('mark-1-page')).trigger('keydown.esc')
    expect(field(w, 'mark-1-page').value).toBe('31')
    await leave(w, 'mark-1-page')
    expect(s.patchMark).not.toHaveBeenCalled()
  })

  it('儲存失敗:還原並顯示原因', async () => {
    s.patchMark.mockRejectedValue(new Error('超出範圍,共 71 頁'))
    const w = await render()
    await type(w, 'mark-1-page', '900')
    await leave(w, 'mark-1-page')
    expect(s.patchMark).toHaveBeenCalledWith(5, 1, { pdf_page: 902 })
    expect(field(w, 'mark-1-page').value).toBe('31')
    expect(w.get(id('editor-error')).text()).toBe('超出範圍,共 71 頁')
  })
})

describe('PageLinkEditor 位移', () => {
  it('改成負數;送出後重讀整份', async () => {
    s.setPageOffset.mockResolvedValue(undefined)
    const w = await render()
    s.getPageLinks.mockResolvedValue(links({ documents: [doc({ offset: -3, offset_manual: true })] }))
    await type(w, 'offset-7', '-3')
    expect(s.setPageOffset).not.toHaveBeenCalled()
    await leave(w, 'offset-7')
    expect(s.setPageOffset).toHaveBeenCalledWith(7, -3)
    expect(field(w, 'offset-7').value).toBe('-3')
  })

  it('清空並離開 → 送 null,填回自動值', async () => {
    s.setPageOffset.mockResolvedValue(undefined)
    const w = await render(links({ documents: [doc({ offset: 5, offset_manual: true })] }))
    s.getPageLinks.mockResolvedValue(links())
    await type(w, 'offset-7', '')
    await leave(w, 'offset-7')
    expect(s.setPageOffset).toHaveBeenCalledWith(7, null)
    expect(field(w, 'offset-7').value).toBe('2')
  })

  it('未知:顯示 0 與待確認;按確認 → 手動 0', async () => {
    s.setPageOffset.mockResolvedValue(undefined)
    const w = await render(links({ documents: [doc({ offset: null })] }))
    expect(field(w, 'offset-7').value).toBe('0')
    expect(w.get(id('offset-pending-7')).text()).toBe('待確認')
    s.getPageLinks.mockResolvedValue(links({ documents: [doc({ offset: 0, offset_manual: true })] }))
    await w.get(id('offset-confirm-7')).trigger('click')
    await flushPromises()
    expect(s.setPageOffset).toHaveBeenCalledWith(7, 0)
    expect(has(w, 'offset-pending-7')).toBe(false)
  })

  it('更新後無法推得:確認送目前的值', async () => {
    s.setPageOffset.mockResolvedValue(undefined)
    const w = await render(links({ documents: [doc({ offset_manual: true, offset_check: true })] }))
    s.getPageLinks.mockResolvedValue(links())
    await w.get(id('offset-confirm-7')).trigger('click')
    await flushPromises()
    expect(s.setPageOffset).toHaveBeenCalledWith(7, 2)
  })

  it('打了新值直接按確認:不會用舊值蓋掉', async () => {
    s.setPageOffset.mockResolvedValue(undefined)
    const w = await render(links({ documents: [doc({ offset: null })] }))
    s.getPageLinks.mockResolvedValue(links())
    await type(w, 'offset-7', '4')
    await w.get(id('offset-7')).trigger('blur')
    await w.get(id('offset-confirm-7')).trigger('click')
    await flushPromises()
    expect(s.setPageOffset.mock.calls).toEqual([[7, 4]])
  })
})

describe('PageLinkEditor 輪詢', () => {
  const recognizing = (printed: number, offset: number | null) =>
    links({
      documents: [doc({ offset, recognizing: true })],
      marks: [mark({ printed_page: printed })],
    })

  it('每 2 秒重讀;輸入中的欄位不動,其他值更新;辨識結束就停', async () => {
    vi.useFakeTimers()
    const w = await render(recognizing(33, null))
    await w.get(id('offset-7')).trigger('focus')
    await w.get(id('mark-1-page')).trigger('focus')
    field(w, 'mark-1-page').value = '4'
    await w.get(id('mark-1-page')).trigger('input')
    s.getPageLinks.mockResolvedValue(links())
    await vi.advanceTimersByTimeAsync(2000)
    expect(s.getPageLinks).toHaveBeenCalledTimes(2)
    // 換進新資料了(待確認消失),但兩個有焦點的欄位沒被改寫
    expect(has(w, 'offset-pending-7')).toBe(false)
    expect(field(w, 'mark-1-page').value).toBe('4')
    expect(field(w, 'offset-7').value).toBe('0')
    await w.get(id('offset-7')).trigger('blur')
    expect(field(w, 'offset-7').value).toBe('2')
    expect(s.setPageOffset).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(10_000)
    expect(s.getPageLinks).toHaveBeenCalledTimes(2)
  })

  it('手動位移不輪詢', async () => {
    vi.useFakeTimers()
    await render(links({ documents: [doc({ recognizing: true, offset_manual: true })] }))
    await vi.advanceTimersByTimeAsync(6000)
    expect(s.getPageLinks).toHaveBeenCalledTimes(1)
  })

  it('比寫入早發出的讀取回應晚到:丟掉', async () => {
    vi.useFakeTimers()
    const w = await render(recognizing(31, 2))
    let late!: (value: PageLinksRead) => void
    s.getPageLinks.mockImplementationOnce(() => new Promise((resolve) => (late = resolve)))
    await vi.advanceTimersByTimeAsync(2000)
    expect(s.getPageLinks).toHaveBeenCalledTimes(2)
    s.deleteMark.mockResolvedValue(links({ marks: [] }))
    await w.get(id('mark-1-delete')).trigger('click')
    await vi.advanceTimersByTimeAsync(0)
    expect(has(w, 'mark-1')).toBe(false)
    late(recognizing(31, 2))
    await vi.advanceTimersByTimeAsync(0)
    expect(has(w, 'mark-1')).toBe(false)
  })
})

describe('PageLinkEditor 動作', () => {
  it('刪除一筆不確認', async () => {
    s.deleteMark.mockResolvedValue(links({ marks: [] }))
    const w = await render()
    await w.get(id('mark-1-delete')).trigger('click')
    await flushPromises()
    expect(s.deleteMark).toHaveBeenCalledWith(5, 1)
    expect(has(w, 'mark-1')).toBe(false)
  })

  it('解除要確認:寫標題與筆數;取消不送', async () => {
    s.unlinkDocument.mockResolvedValue(links())
    const w = await render(two())
    await w.get(id('unlink-9')).trigger('click')
    expect(w.get(id('confirm-target')).text()).toBe('講義乙:1 筆頁次會一起移除')
    expect(w.get(id('confirm-ok')).text()).toBe('解除')
    await w.get(id('confirm-cancel')).trigger('click')
    expect(s.unlinkDocument).not.toHaveBeenCalled()
    await w.get(id('unlink-9')).trigger('click')
    await w.get(id('confirm-ok')).trigger('click')
    await flushPromises()
    expect(s.unlinkDocument).toHaveBeenCalledWith(5, 9)
  })

  it('上移、改選 PDF、這句之後都用這份', async () => {
    s.reorderDocuments.mockResolvedValue(two())
    s.patchMark.mockResolvedValue(two())
    s.addRange.mockResolvedValue(two())
    const w = await render(two())
    await w.get(id('doc-up-9')).trigger('click')
    await w.get(id('mark-1-doc')).setValue('9')
    await w.get(id('mark-2-from')).trigger('click')
    await flushPromises()
    expect(s.reorderDocuments).toHaveBeenCalledWith(5, [9, 7])
    expect(s.patchMark).toHaveBeenCalledWith(5, 1, { document_id: 9 })
    expect(s.addRange).toHaveBeenCalledWith(5, {
      cue_index: 2,
      start_ms: 2_480_000,
      document_id: 9,
    })
  })

  it('在目前句新增:用目標頁,焦點移到新的一筆', async () => {
    const added = mark({ id: 8, origin: 'manual', pdf_page: 40, printed_page: 38 })
    s.addMark.mockResolvedValue(links({ marks: [mark(), added] }))
    const w = await render(links(), { currentIndex: 1, target: { documentId: 7, page: 40 } })
    await w.get(id('add-mark')).trigger('click')
    await flushPromises()
    expect(s.addMark).toHaveBeenCalledWith(5, {
      cue_index: 1,
      start_ms: 10_000,
      document_id: 7,
      pdf_page: 40,
    })
    expect(document.activeElement).toBe(w.get(id('mark-8-page')).element)
  })

  it('沒有目前句 → 「在目前句新增」停用', async () => {
    const w = await render(links(), { currentIndex: null })
    expect(isDisabled(w, 'add-mark')).toBe(true)
    await w.setProps({ currentIndex: 0 })
    expect(isDisabled(w, 'add-mark')).toBe(false)
  })

  it('播放中目標改變,右側仍是選取那一列的頁', async () => {
    const w = await render(links(), { target: { documentId: 7, page: 33 } })
    await w.get(id('mark-1')).trigger('click')
    await flushPromises()
    FakeImage.reset(true)
    await w.setProps({ currentIndex: 2, target: { documentId: 7, page: 50 } })
    await flushPromises()
    expect(preview()).toEqual([])
    expect(shownImage(w)).toContain('/items/7/pages/33/')
  })

  it('時間按鈕跳播、完成、加入講義', async () => {
    const w = await render()
    await w.get(id('mark-1-time')).trigger('click')
    await w.get(id('editor-done')).trigger('click')
    await w.get(id('add-documents')).trigger('click')
    expect(w.emitted('seek')).toEqual([[10_000]])
    expect(w.emitted('done')).toHaveLength(1)
    expect(w.emitted('add-documents')).toHaveLength(1)
  })
})

describe('PageLinkEditor DOM 順序 = 視覺順序', () => {
  async function order(narrow: boolean) {
    vi.stubGlobal('matchMedia', () => ({
      matches: narrow,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }))
    const w = await render()
    await w.get(id('mark-1')).trigger('click')
    return [...w.get('.panes').element.children].map((e) => e.tagName)
  }

  it('760px 以下頁面圖在清單之前', async () => {
    expect(await order(true)).toEqual(['DIV', 'UL'])
  })

  it('寬畫面清單在前', async () => {
    expect(await order(false)).toEqual(['UL', 'DIV'])
  })
})
