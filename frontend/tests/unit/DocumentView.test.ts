import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, RouterView } from 'vue-router'

vi.mock('../../src/services/api', () => ({
  listCategories: vi.fn(),
  listItems: vi.fn(),
  moveItem: vi.fn(),
  deleteItem: vi.fn(),
  getItem: vi.fn(),
}))
vi.mock('../../src/services/documents', () => ({
  getDocument: vi.fn(),
  originalUrl: (id: number) => `/api/v1/items/${id}/original`,
}))
vi.mock('../../src/services/pageLinks', () => ({ getLinkedRecordings: vi.fn() }))
vi.mock('../../src/services/recognition', () => ({
  getRecognitionStatus: vi.fn(),
  recognizeDocument: vi.fn(),
  getPage: vi.fn(),
  pageImageUrl: (id: number, page: number, v: string) => `/img/${id}/${page}?v=${v}`,
}))

import * as api from '../../src/services/api'
import * as pageLinks from '../../src/services/pageLinks'
import type { Item } from '../../src/services/api'
import * as docs from '../../src/services/documents'
import * as recognition from '../../src/services/recognition'
import type { RecognitionItem } from '../../src/services/recognition'
import type { DocLine, DocumentRead } from '../../src/services/documents'
import { createAppRouter } from '../../src/router'
import DocumentView from '../../src/views/DocumentView.vue'

const m = vi.mocked(api)
const pl = vi.mocked(pageLinks)
const d = vi.mocked(docs)
const rc = vi.mocked(recognition)
const scrollIntoView = vi.fn()

function item(over: Partial<Item> = {}): Item {
  return {
    id: 4,
    kind: 'document',
    doc_type: 'txt',
    category_id: 1,
    title: '報告',
    recorded_at: '2026-11-30T14:05:09',
    duration_s: null,
    timed: false,
    source_changed: false,
    edited_pages: 0,
    ...over,
  }
}

function txt40(): DocumentRead {
  const lines: DocLine[] = Array.from({ length: 40 }, (_, i) => ({
    no: i + 1,
    text: `第${i + 1}行`,
    page: null,
    heading_level: null,
  }))
  return { doc_type: 'txt', title: '報告', lines, pages: [], page_count: null }
}

async function mountView(opts: { item?: Partial<Item>; doc?: DocumentRead; url?: string } = {}) {
  m.getItem.mockResolvedValue(item(opts.item))
  d.getDocument.mockResolvedValue(opts.doc ?? txt40())
  m.listCategories.mockResolvedValue([
    { id: 1, name: '講義', item_count: 1, has_graph: false },
    { id: 2, name: '專案', item_count: 0, has_graph: false },
  ])
  m.listItems.mockResolvedValue([])
  const router = createAppRouter(createMemoryHistory())
  await router.push(opts.url ?? '/items/4/view')
  await router.isReady()
  const replace = vi.spyOn(router, 'replace')
  const wrapper = mount(DocumentView, {
    attachTo: document.body,
    global: { plugins: [createPinia(), router] },
  })
  await flushPromises()
  return { wrapper, router, replace }
}

beforeEach(() => {
  vi.resetAllMocks()
  rc.getRecognitionStatus.mockResolvedValue({ component_ready: true, items: [] })
  scrollIntoView.mockReset()
  Element.prototype.scrollIntoView = scrollIntoView
})

afterEach(() => {
  vi.useRealTimers()
  document.body.innerHTML = ''
})

describe('DocumentView 反白', () => {
  it('?from=12&to=18 → 恰 7 行反白,scrollIntoView 在第 12 行上呼叫一次', async () => {
    const { wrapper } = await mountView({ url: '/items/4/view?from=12&to=18' })
    const hl = wrapper.findAll('.hl')
    expect(hl.length).toBe(7)
    expect(hl.map((l) => l.attributes('data-line'))).toEqual(['12', '13', '14', '15', '16', '17', '18'])
    expect(scrollIntoView).toHaveBeenCalledTimes(1)
    expect(scrollIntoView.mock.contexts[0]).toBe(wrapper.get('[data-line="12"]').element)
  })

  it('?from=abc → 沒有反白、沒有捲動、沒有錯誤元素', async () => {
    const { wrapper } = await mountView({ url: '/items/4/view?from=abc&to=18' })
    expect(wrapper.findAll('.hl').length).toBe(0)
    expect(scrollIntoView).not.toHaveBeenCalled()
    expect(wrapper.find('[data-testid="error"]').exists()).toBe(false)
  })

  it('沒有參數 → 不反白', async () => {
    const { wrapper } = await mountView()
    expect(wrapper.findAll('.hl').length).toBe(0)
    expect(scrollIntoView).not.toHaveBeenCalled()
  })
})

describe('DocumentView 內容', () => {
  it('空行有元素;標題行有標題 class', async () => {
    const lines: DocLine[] = [
      { no: 1, text: '甲', page: null, heading_level: 1 },
      { no: 2, text: '', page: null, heading_level: null },
      { no: 3, text: '乙', page: null, heading_level: null },
    ]
    const { wrapper } = await mountView({ doc: { doc_type: 'md', title: '報告', lines, pages: [], page_count: null } })
    const els = wrapper.findAll('[data-testid="line"]')
    expect(els.length).toBe(3)
    expect(els[0]!.classes()).toContain('heading')
    expect(els[1]!.classes()).not.toContain('heading')
    expect(els[2]!.classes()).not.toContain('heading')
  })

  it('PDF 三頁 → 第 2、3 頁的第一行前有分隔;有「開啟原檔」連結;非 PDF 沒有', async () => {
    const lines: DocLine[] = [
      { no: 1, text: 'a', page: 1, heading_level: null },
      { no: 2, text: 'b', page: 1, heading_level: null },
      { no: 3, text: 'c', page: 2, heading_level: null },
      { no: 4, text: 'd', page: 3, heading_level: null },
    ]
    const { wrapper } = await mountView({
      item: { doc_type: 'pdf' },
      doc: { doc_type: 'pdf', title: '報告', lines, pages: [], page_count: 3 },
    })
    const breaks = wrapper.findAll('[data-testid="page-break"]')
    expect(breaks.map((b) => b.text())).toEqual(['第 2 頁', '第 3 頁'])
    // 分隔緊接在該頁第一行之前
    expect(wrapper.get('[data-line="3"]').element.previousElementSibling).toBe(breaks[0]!.element)
    expect(wrapper.get('[data-line="4"]').element.previousElementSibling).toBe(breaks[1]!.element)
    const link = wrapper.get('[data-testid="open-original"]')
    expect(link.attributes('href')).toBe('/api/v1/items/4/original')
    expect(link.attributes('target')).toBe('_blank')

    const txt = await mountView()
    expect(txt.wrapper.find('[data-testid="open-original"]').exists()).toBe(false)
    expect(txt.wrapper.find('[data-testid="page-break"]').exists()).toBe(false)
  })

  it('service 回 409 → 顯示 detail 原句', async () => {
    m.getItem.mockResolvedValue(item())
    d.getDocument.mockRejectedValue(new Error('文字編碼無法辨識'))
    m.listCategories.mockResolvedValue([])
    m.listItems.mockResolvedValue([])
    const router = createAppRouter(createMemoryHistory())
    await router.push('/items/4/view')
    await router.isReady()
    const wrapper = mount(DocumentView, { global: { plugins: [createPinia(), router] } })
    await flushPromises()
    expect(wrapper.get('[data-testid="error"]').text()).toBe('文字編碼無法辨識')
  })
})

describe('DocumentView 轉頁與選單', () => {
  it('項目是錄音 → router.replace 到播放頁,不取文件內容', async () => {
    const { replace } = await mountView({ item: { kind: 'recording', doc_type: null, timed: true } })
    expect(replace).toHaveBeenCalledWith('/items/4/play')
    expect(d.getDocument).not.toHaveBeenCalled()
  })

  it('刪除經 ConfirmDialog:取消不呼叫、確認呼叫', async () => {
    const { wrapper } = await mountView()
    await wrapper.get('[data-testid="title-menu"]').trigger('click')
    await wrapper.get('[data-testid="delete-btn"]').trigger('click')
    await wrapper.get('[data-testid="confirm-cancel"]').trigger('click')
    await flushPromises()
    expect(m.deleteItem).not.toHaveBeenCalled()

    m.deleteItem.mockResolvedValue(undefined)
    await wrapper.get('[data-testid="title-menu"]').trigger('click')
    await wrapper.get('[data-testid="delete-btn"]').trigger('click')
    await wrapper.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(m.deleteItem).toHaveBeenCalledWith(4)
  })

  it('選單改分類 → 呼叫 moveItem', async () => {
    const { wrapper } = await mountView()
    m.moveItem.mockResolvedValue(item({ category_id: 2 }))
    await wrapper.get('[data-testid="title-menu"]').trigger('click')
    await wrapper.get('[data-testid="category-select"]').setValue('2')
    await flushPromises()
    expect(m.moveItem).toHaveBeenCalledWith(4, 2)
  })
})

describe('DocumentView 頁首(app-shell)', () => {
  it('麵包屑為「檢視文件」,不含分類名;標題是 h1', async () => {
    const { wrapper } = await mountView()
    expect(wrapper.get('[data-testid="breadcrumb-current"]').text()).toBe('檢視文件')
    expect(wrapper.get('[data-testid="title"]').element.tagName).toBe('H1')
    expect(wrapper.get('[data-testid="breadcrumb"]').text()).not.toContain('講義')
  })

  it('載入失敗 → 麵包屑仍在', async () => {
    m.getItem.mockResolvedValue(item())
    d.getDocument.mockRejectedValue(new Error('文字編碼無法辨識'))
    m.listCategories.mockResolvedValue([])
    m.listItems.mockResolvedValue([])
    const router = createAppRouter(createMemoryHistory())
    await router.push('/items/4/view')
    await router.isReady()
    const wrapper = mount(DocumentView, { global: { plugins: [createPinia(), router] } })
    await flushPromises()
    expect(wrapper.find('[data-testid="error"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="breadcrumb"]').exists()).toBe(true)
  })

  it('項目不存在(getItem 失敗)→ 錯誤顯示,麵包屑仍在', async () => {
    m.getItem.mockRejectedValue(new Error('找不到項目'))
    d.getDocument.mockResolvedValue(txt40())
    m.listCategories.mockResolvedValue([])
    m.listItems.mockResolvedValue([])
    const router = createAppRouter(createMemoryHistory())
    await router.push('/items/999999/view')
    await router.isReady()
    const wrapper = mount(DocumentView, { global: { plugins: [createPinia(), router] } })
    await flushPromises()
    expect(wrapper.find('[data-testid="error"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="breadcrumb"]').exists()).toBe(true)
    expect(wrapper.get('[data-testid="breadcrumb-library"]').attributes('href')).toBe('/')
  })
})

describe('DocumentView PDF 辨識(pdf-ocr)', () => {
  const line = (no: number, page: number): DocLine => ({ no, text: `p${page}-${no}`, page, heading_level: null })
  const pdf = (over: Partial<DocumentRead> = {}): DocumentRead => ({
    doc_type: 'pdf',
    title: '報告',
    lines: [line(1, 2), line(2, 4)],
    pages: [
      { page: 1, state: 'pending', reason: null },
      { page: 3, state: 'failed', reason: '元件當掉' },
      { page: 5, state: 'no_text', reason: null },
    ],
    page_count: 5,
    ...over,
  })
  const entry = (over: Partial<RecognitionItem> = {}): RecognitionItem => ({
    item_id: 4,
    state: 'running',
    done: 1,
    total: 3,
    reason: null,
    needs_component: false,
    ...over,
  })
  const pdfView = (over: Partial<DocumentRead> = {}, url?: string) =>
    mountView({ item: { doc_type: 'pdf' }, doc: pdf(over), url })

  async function openMenu(w: Awaited<ReturnType<typeof mountView>>['wrapper']) {
    await w.get('[data-testid="title-menu"]').trigger('click')
  }

  it('沒有文字的頁在頁碼旁說明,順序依頁碼;第 1 頁也標示', async () => {
    const { wrapper } = await pdfView()
    expect(wrapper.findAll('[data-testid="page-break"]').map((b) => b.text().replace(/\s+/g, ' '))).toEqual([
      '第 1 頁 等待辨識',
      '第 2 頁',
      '第 3 頁 辨識失敗:元件當掉',
      '第 4 頁',
      '第 5 頁 沒有文字',
    ])
    expect(wrapper.findAll('[data-testid="line"]').map((l) => l.text())).toEqual(['p2-1', 'p4-2'])
  })

  it('整份還沒辨識、沒有元件:標題列顯示連到元件頁籤的狀態,不是錯誤;仍可開啟原檔', async () => {
    rc.getRecognitionStatus.mockResolvedValue({
      component_ready: false,
      items: [entry({ state: 'waiting', reason: '需要辨識元件', needs_component: true })],
    })
    const { wrapper } = await pdfView({ lines: [] })
    const tag = wrapper.get('.head [data-testid="tag-recognition"]')
    expect(tag.text()).toBe('需要辨識元件')
    expect(tag.attributes('href')).toBe('/settings?tab=components')
    expect(wrapper.find('[data-testid="error"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="open-original"]').exists()).toBe(true)
  })

  it('選單有「修正文字」「重新辨識」;非 PDF 沒有,也不讀辨識狀態', async () => {
    const view = await pdfView()
    await openMenu(view.wrapper)
    expect(view.wrapper.get('[data-testid="edit-text-btn"]').text()).toBe('修正文字')
    expect(view.wrapper.get('[data-testid="rerecognize-btn"]').text()).toBe('重新辨識')

    rc.getRecognitionStatus.mockClear()
    const txt = await mountView()
    await openMenu(txt.wrapper)
    expect(txt.wrapper.find('[data-testid="edit-text-btn"]').exists()).toBe(false)
    expect(txt.wrapper.find('[data-testid="rerecognize-btn"]').exists()).toBe(false)
    expect(rc.getRecognitionStatus).not.toHaveBeenCalled()
  })

  it('元件不可用 → 「重新辨識」停用', async () => {
    rc.getRecognitionStatus.mockResolvedValue({ component_ready: false, items: [] })
    const { wrapper } = await pdfView()
    await openMenu(wrapper)
    expect(wrapper.get('[data-testid="rerecognize-btn"]').attributes('disabled')).toBeDefined()
  })

  it('整份重新辨識先確認(對象為標題);取消不送,確認送 all 並重讀', async () => {
    rc.recognizeDocument.mockResolvedValue(undefined)
    const { wrapper } = await pdfView()
    await openMenu(wrapper)
    await wrapper.get('[data-testid="rerecognize-btn"]').trigger('click')
    expect(wrapper.get('[data-testid="confirm-target"]').text()).toBe('報告')
    expect(wrapper.get('[data-testid="confirm-ok"]').text()).toBe('重新辨識')
    await wrapper.get('[data-testid="confirm-cancel"]').trigger('click')
    expect(rc.recognizeDocument).not.toHaveBeenCalled()

    await openMenu(wrapper)
    await wrapper.get('[data-testid="rerecognize-btn"]').trigger('click')
    d.getDocument.mockClear()
    await wrapper.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(rc.recognizeDocument).toHaveBeenCalledWith(4, 'all')
    expect(d.getDocument).toHaveBeenCalledTimes(1)
  })

  it('辨識中每 2 秒看狀態;結束時重讀文件一次,之後不再輪詢', async () => {
    vi.useFakeTimers()
    rc.getRecognitionStatus.mockResolvedValue({ component_ready: true, items: [entry()] })
    const { wrapper } = await pdfView()
    expect(wrapper.get('.head [data-testid="tag-recognition"]').text()).toBe('辨識中 1/3')
    expect(d.getDocument).toHaveBeenCalledTimes(1)

    rc.getRecognitionStatus.mockResolvedValue({ component_ready: true, items: [] })
    d.getDocument.mockResolvedValue(pdf({ lines: [line(1, 1)], pages: [] }))
    await vi.advanceTimersByTimeAsync(2000)
    await flushPromises()
    expect(d.getDocument).toHaveBeenCalledTimes(2)
    expect(wrapper.findAll('[data-testid="line"]').map((l) => l.text())).toEqual(['p1-1'])
    expect(wrapper.find('[data-testid="tag-recognition"]').exists()).toBe(false)

    await vi.advanceTimersByTimeAsync(6000)
    expect(rc.getRecognitionStatus).toHaveBeenCalledTimes(2)
    wrapper.unmount()
  })

  it('沒有辨識狀態 → 不輪詢', async () => {
    vi.useFakeTimers()
    const { wrapper } = await pdfView()
    await vi.advanceTimersByTimeAsync(6000)
    expect(rc.getRecognitionStatus).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('「修正文字」以 ?edit= 切到修正畫面,麵包屑與標題不變;?from= 保留', async () => {
    rc.getPage.mockResolvedValue({
      page: 1, page_count: 5, state: 'done', text: '甲', edited: false,
      rotation: 0, image_version: 'v1', reason: null,
    })
    m.getItem.mockResolvedValue(item({ doc_type: 'pdf' }))
    d.getDocument.mockResolvedValue(pdf())
    m.listCategories.mockResolvedValue([])
    m.listItems.mockResolvedValue([])
    const router = createAppRouter(createMemoryHistory())
    await router.push('/items/4/view?from=1&to=2')
    await router.isReady()
    const wrapper = mount(RouterView, { global: { plugins: [createPinia(), router] } })
    await flushPromises()
    await wrapper.get('[data-testid="title-menu"]').trigger('click')
    await wrapper.get('[data-testid="edit-text-btn"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/items/4/view?from=1&to=2&edit=1')
    expect(wrapper.find('[data-testid="page-editor"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="line"]').exists()).toBe(false)
    expect(wrapper.get('[data-testid="title"]').text()).toBe('報告')
    expect(wrapper.get('[data-testid="breadcrumb-current"]').text()).toBe('檢視文件')
    wrapper.unmount()
  })

  it('非 PDF 帶 ?edit=1 → 照常顯示內容,不出現修正畫面', async () => {
    const { wrapper } = await mountView({ url: '/items/4/view?edit=1' })
    expect(wrapper.find('[data-testid="page-editor"]').exists()).toBe(false)
    expect(wrapper.findAll('[data-testid="line"]')).toHaveLength(40)
    expect(rc.getPage).not.toHaveBeenCalled()
  })
})

describe('DocumentView 刪除 PDF 的確認內容', () => {
  async function askDelete(docType: 'pdf' | 'txt') {
    const { wrapper } = await mountView({ item: { doc_type: docType, title: '講義甲' } })
    await wrapper.get('[data-testid="title-menu"]').trigger('click')
    await wrapper.get('[data-testid="delete-btn"]').trigger('click')
    await flushPromises()
    return wrapper
  }

  it('有錄音連到它:寫明筆數', async () => {
    pl.getLinkedRecordings.mockResolvedValue({ count: 2 })
    const wrapper = await askDelete('pdf')
    expect(pl.getLinkedRecordings).toHaveBeenCalledWith(4)
    expect(wrapper.get('[data-testid="confirm-target"]').text()).toBe(
      '講義甲:2 筆錄音的頁次連結會一起移除',
    )
    wrapper.unmount()
  })

  it('沒有錄音連到它:只有標題', async () => {
    pl.getLinkedRecordings.mockResolvedValue({ count: 0 })
    const wrapper = await askDelete('pdf')
    expect(wrapper.get('[data-testid="confirm-target"]').text()).toBe('講義甲')
    wrapper.unmount()
  })

  it('非 PDF 不查詢', async () => {
    const wrapper = await askDelete('txt')
    expect(wrapper.get('[data-testid="confirm-target"]').text()).toBe('講義甲')
    expect(pl.getLinkedRecordings).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('查詢失敗:顯示原因,不開確認', async () => {
    pl.getLinkedRecordings.mockRejectedValue(new Error('讀不到連結'))
    const wrapper = await askDelete('pdf')
    expect(wrapper.get('[data-testid="error"]').text()).toBe('讀不到連結')
    expect(wrapper.find('[data-testid="confirm-ok"]').exists()).toBe(false)
    wrapper.unmount()
  })
})
