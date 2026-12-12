import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory } from 'vue-router'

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

import * as api from '../../src/services/api'
import type { Item } from '../../src/services/api'
import * as docs from '../../src/services/documents'
import type { DocLine, DocumentRead } from '../../src/services/documents'
import { createAppRouter } from '../../src/router'
import DocumentView from '../../src/views/DocumentView.vue'

const m = vi.mocked(api)
const d = vi.mocked(docs)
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
  return { doc_type: 'txt', title: '報告', lines }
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
  scrollIntoView.mockReset()
  Element.prototype.scrollIntoView = scrollIntoView
})

afterEach(() => {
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
    const { wrapper } = await mountView({ doc: { doc_type: 'md', title: '報告', lines } })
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
      doc: { doc_type: 'pdf', title: '報告', lines },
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
