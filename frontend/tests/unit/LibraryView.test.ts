import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory } from 'vue-router'

vi.mock('../../src/services/api', () => ({
  listCategories: vi.fn(),
  listItems: vi.fn(),
  createCategory: vi.fn(),
  renameCategory: vi.fn(),
  deleteCategory: vi.fn(),
  moveItem: vi.fn(),
  deleteItem: vi.fn(),
  updateItemFromSource: vi.fn(),
  previewUpdate: vi.fn(),
}))

vi.mock('../../src/services/pageLinks', () => ({ getLinkedRecordings: vi.fn() }))
vi.mock('../../src/services/recognition', () => ({
  getRecognitionStatus: vi.fn(),
  recognizeDocument: vi.fn(),
}))

vi.mock('../../src/services/indexing', () => ({
  getIndexStatus: vi.fn(),
}))

import * as api from '../../src/services/api'
import * as pageLinks from '../../src/services/pageLinks'
import * as indexing from '../../src/services/indexing'
import * as recognition from '../../src/services/recognition'
import type { RecognitionItem } from '../../src/services/recognition'
import type { IndexStatus } from '../../src/services/indexing'
import type { Item } from '../../src/services/api'
import { createAppRouter } from '../../src/router'
import LibraryView from '../../src/views/LibraryView.vue'

const m = vi.mocked(api)
const pl = vi.mocked(pageLinks)
const ix = vi.mocked(indexing)
const rc = vi.mocked(recognition)

function recog(over: Partial<RecognitionItem> = {}): RecognitionItem {
  return {
    item_id: 1,
    state: 'running',
    done: 12,
    total: 71,
    reason: null,
    needs_component: false,
    ...over,
  }
}

const recogStatus = (...items: RecognitionItem[]) => ({ component_ready: true, items })

function status(over: Partial<IndexStatus> = {}): IndexStatus {
  return {
    global: { state: 'ok', reason: null },
    job: { running: false, done: 0, total: 0 },
    items: [],
    ...over,
  }
}

function item(over: Partial<Item> & { id: number }): Item {
  return {
    kind: 'recording',
    doc_type: null,
    category_id: 1,
    title: `項目${over.id}`,
    recorded_at: '2026-11-30T14:05:09',
    duration_s: 2530.5,
    timed: true,
    source_changed: false,
    edited_pages: 0,
    ...over,
  }
}

async function mountView(
  items: Item[],
  url = '/',
  opts: { keepIndex?: boolean; keepRecognition?: boolean } = {},
) {
  if (!opts.keepRecognition) rc.getRecognitionStatus.mockResolvedValue(recogStatus())
  m.listCategories.mockResolvedValue([
    { id: 1, name: '會議', item_count: items.length, has_graph: false },
    { id: 2, name: '講座', item_count: 0, has_graph: false },
  ])
  m.listItems.mockResolvedValue(items)
  if (!opts.keepIndex) ix.getIndexStatus.mockResolvedValue(status())
  const router = createAppRouter(createMemoryHistory())
  await router.push(url)
  await router.isReady()
  const wrapper = mount(LibraryView, { global: { plugins: [createPinia(), router] } })
  await flushPromises()
  return { wrapper, router }
}

beforeEach(() => {
  vi.resetAllMocks()
})

afterEach(() => {
  vi.useRealTimers()
})

describe('LibraryView 標記的條件', () => {
  it('完整項目:標題、日期、長度;沒有任何標記', async () => {
    const { wrapper } = await mountView([item({ id: 1, title: '週會' })])
    expect(wrapper.get('[data-testid="item-title"]').text()).toBe('週會')
    expect(wrapper.get('[data-testid="item-date"]').text()).toBe('2026-11-30')
    expect(wrapper.get('[data-testid="item-duration"]').text()).toBe('42:10')
    expect(wrapper.find('[data-testid="tag-untimed"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="tag-source-changed"]').exists()).toBe(false)
  })

  it('duration_s 為 null → 沒有長度元素', async () => {
    const { wrapper } = await mountView([item({ id: 1, duration_s: null })])
    expect(wrapper.find('[data-testid="item-duration"]').exists()).toBe(false)
  })

  it('recorded_at 為 null → 沒有日期元素', async () => {
    const { wrapper } = await mountView([item({ id: 1, recorded_at: null })])
    expect(wrapper.find('[data-testid="item-date"]').exists()).toBe(false)
  })

  it('timed=false → 顯示「沒有時間對應」', async () => {
    const { wrapper } = await mountView([item({ id: 1, timed: false })])
    expect(wrapper.get('[data-testid="tag-untimed"]').text()).toBe('沒有時間對應')
  })

  it('source_changed=true → 顯示「來源已更新」與選單裡的「更新」;false 時兩者都沒有', async () => {
    const { wrapper } = await mountView([
      item({ id: 1, source_changed: true }),
      item({ id: 2, source_changed: false }),
    ])
    expect(wrapper.get('[data-testid="item-1"] [data-testid="tag-source-changed"]').text()).toBe('來源已更新')
    expect(wrapper.find('[data-testid="item-2"] [data-testid="tag-source-changed"]').exists()).toBe(false)
    await wrapper.get('[data-testid="item-menu-1"]').trigger('click')
    expect(wrapper.find('[data-testid="item-update-1"]').exists()).toBe(true)
    await wrapper.get('[data-testid="item-menu-2"]').trigger('click')
    expect(wrapper.find('[data-testid="item-update-2"]').exists()).toBe(false)
  })

  it('標題連到播放頁;匯入錄音按鈕連到 /import', async () => {
    const { wrapper } = await mountView([item({ id: 7 })])
    expect(wrapper.get('[data-testid="item-title"]').attributes('href')).toBe('/items/7/play')
    expect(wrapper.get('[data-testid="import-link"]').attributes('href')).toBe('/import')
  })

  it('文件(timed=false):沒有「沒有時間對應」、沒有長度元素,標題連到檢視頁;對照的錄音仍有標記', async () => {
    const { wrapper } = await mountView([
      item({ id: 8, kind: 'document', doc_type: 'pdf', timed: false, duration_s: null }),
      item({ id: 9, timed: false }),
    ])
    expect(wrapper.find('[data-testid="item-8"] [data-testid="tag-untimed"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="item-8"] [data-testid="item-duration"]').exists()).toBe(false)
    expect(wrapper.get('[data-testid="item-8"] [data-testid="item-title"]').attributes('href')).toBe(
      '/items/8/view',
    )
    expect(wrapper.get('[data-testid="item-9"] [data-testid="tag-untimed"]').text()).toBe('沒有時間對應')
  })

  it('「匯入文件」連到 /import/documents', async () => {
    const { wrapper } = await mountView([])
    expect(wrapper.get('[data-testid="import-documents-link"]').attributes('href')).toBe(
      '/import/documents',
    )
  })
})

describe('LibraryView 確認', () => {
  it('刪除取消 → 沒呼叫;確認 → 呼叫', async () => {
    m.deleteItem.mockResolvedValue(undefined)
    const { wrapper } = await mountView([item({ id: 1 })])
    await wrapper.get('[data-testid="item-menu-1"]').trigger('click')
    await wrapper.get('[data-testid="item-delete-1"]').trigger('click')
    await wrapper.get('[data-testid="confirm-cancel"]').trigger('click')
    await flushPromises()
    expect(m.deleteItem).not.toHaveBeenCalled()

    await wrapper.get('[data-testid="item-menu-1"]').trigger('click')
    await wrapper.get('[data-testid="item-delete-1"]').trigger('click')
    await wrapper.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(m.deleteItem).toHaveBeenCalledTimes(1)
    expect(m.deleteItem).toHaveBeenCalledWith(1)
  })

  it('更新取消 → 沒呼叫;確認 → 呼叫', async () => {
    m.updateItemFromSource.mockResolvedValue(item({ id: 1 }))
    const { wrapper } = await mountView([item({ id: 1, source_changed: true })])
    await wrapper.get('[data-testid="item-menu-1"]').trigger('click')
    await wrapper.get('[data-testid="item-update-1"]').trigger('click')
    await wrapper.get('[data-testid="confirm-cancel"]').trigger('click')
    await flushPromises()
    expect(m.updateItemFromSource).not.toHaveBeenCalled()

    await wrapper.get('[data-testid="item-menu-1"]').trigger('click')
    await wrapper.get('[data-testid="item-update-1"]').trigger('click')
    await wrapper.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(m.updateItemFromSource).toHaveBeenCalledTimes(1)
    expect(m.updateItemFromSource).toHaveBeenCalledWith(1)
  })

  it('刪除失敗 → 顯示後端原因', async () => {
    m.deleteItem.mockRejectedValue(new Error('無法移開 週會.audio.mp3'))
    const { wrapper } = await mountView([item({ id: 1 })])
    await wrapper.get('[data-testid="item-menu-1"]').trigger('click')
    await wrapper.get('[data-testid="item-delete-1"]').trigger('click')
    await wrapper.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('[data-testid="error"]')).toHaveLength(1)
    expect(wrapper.get('[data-testid="error"]').text()).toBe('無法移開 週會.audio.mp3')
  })
})

describe('LibraryView 移動與路由', () => {
  it('移動後顯示新標題(重新讀取的結果)', async () => {
    const { wrapper } = await mountView([item({ id: 1, title: '週會' })])
    m.moveItem.mockResolvedValue(item({ id: 1, title: '週會 (2)', category_id: 2 }))
    m.listItems.mockResolvedValue([item({ id: 1, title: '週會 (2)', category_id: 2 })])
    await wrapper.get('[data-testid="item-menu-1"]').trigger('click')
    const select = wrapper.get('[data-testid="item-move-1"]')
    await select.setValue('2')
    await flushPromises()
    expect(m.moveItem).toHaveBeenCalledWith(1, 2)
    expect(wrapper.get('[data-testid="item-title"]').text()).toBe('週會 (2)')
  })

  it('?category=2 → 以該分類讀取項目;點「全部」回到沒有 query', async () => {
    const { wrapper, router } = await mountView([], '/?category=2')
    expect(m.listItems).toHaveBeenCalledWith(2)
    await wrapper.get('[data-testid="category-all"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query.category).toBeUndefined()
    expect(m.listItems).toHaveBeenLastCalledWith(null)
  })

  it('點分類 → 網址帶 ?category=', async () => {
    const { wrapper, router } = await mountView([])
    await wrapper.get('[data-testid="category-1"] .name').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query.category).toBe('1')
    expect(m.listItems).toHaveBeenLastCalledWith(1)
  })
})

describe('LibraryView 索引標記', () => {
  async function withIndex(items: IndexStatus['items'], job = { running: false, done: 0, total: 0 }) {
    ix.getIndexStatus.mockResolvedValue(status({ items, job }))
    return mountView([item({ id: 1 }), item({ id: 2 })], '/', { keepIndex: true })
  }

  it('running → 索引中', async () => {
    const { wrapper } = await withIndex([{ item_id: 1, state: 'running', reason: null }], {
      running: true,
      done: 0,
      total: 1,
    })
    expect(wrapper.get('[data-testid="item-1"] [data-testid="tag-index"]').text()).toBe('索引中')
    wrapper.unmount()
  })

  it('queued → 索引中', async () => {
    const { wrapper } = await withIndex([{ item_id: 1, state: 'queued', reason: null }], {
      running: true,
      done: 0,
      total: 1,
    })
    expect(wrapper.get('[data-testid="item-1"] [data-testid="tag-index"]').text()).toBe('索引中')
    wrapper.unmount()
  })

  it('failed → 索引失敗與原因', async () => {
    const { wrapper } = await withIndex([
      { item_id: 1, state: 'failed', reason: '尚未設定 Gemini 金鑰' },
    ])
    expect(wrapper.get('[data-testid="item-1"] [data-testid="tag-index"]').text()).toBe(
      '索引失敗:尚未設定 Gemini 金鑰',
    )
  })

  it('stale → 索引過期', async () => {
    const { wrapper } = await withIndex([{ item_id: 1, state: 'stale', reason: null }])
    expect(wrapper.get('[data-testid="item-1"] [data-testid="tag-index"]').text()).toBe('索引過期')
  })

  it('ready(不在清單)→ 沒有任何索引元素', async () => {
    const { wrapper } = await withIndex([{ item_id: 1, state: 'stale', reason: null }])
    expect(wrapper.find('[data-testid="item-2"] [data-testid="tag-index"]').exists()).toBe(false)
  })

  it('讀取索引狀態失敗 → 顯示原因', async () => {
    ix.getIndexStatus.mockRejectedValue(new Error('HTTP 500'))
    const { wrapper } = await mountView([item({ id: 1 })], '/', { keepIndex: true })
    expect(wrapper.get('[data-testid="index-error"]').text()).toBe('HTTP 500')
  })

  it('job.running 時每 2 秒重讀;變 ready 後不再重讀', async () => {
    vi.useFakeTimers()
    ix.getIndexStatus.mockResolvedValueOnce(
      status({
        items: [{ item_id: 1, state: 'running', reason: null }],
        job: { running: true, done: 0, total: 1 },
      }),
    )
    const { wrapper } = await mountView([item({ id: 1 })], '/', { keepIndex: true })
    expect(ix.getIndexStatus).toHaveBeenCalledTimes(1)
    expect(wrapper.find('[data-testid="tag-index"]').exists()).toBe(true)

    ix.getIndexStatus.mockResolvedValueOnce(status())
    await vi.advanceTimersByTimeAsync(2000)
    await flushPromises()
    expect(ix.getIndexStatus).toHaveBeenCalledTimes(2)
    expect(wrapper.find('[data-testid="tag-index"]').exists()).toBe(false)

    await vi.advanceTimersByTimeAsync(4000)
    expect(ix.getIndexStatus).toHaveBeenCalledTimes(2)
    wrapper.unmount()
  })

  it('一開始就沒有工作 → 不輪詢', async () => {
    vi.useFakeTimers()
    const { wrapper } = await mountView([item({ id: 1 })])
    await vi.advanceTimersByTimeAsync(6000)
    expect(ix.getIndexStatus).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })
})

describe('LibraryView 清單標題列(app-shell)', () => {
  const three = [item({ id: 1 }), item({ id: 2 }), item({ id: 3 })]

  it('選「全部」→ h1 為「全部」、筆數為「3 筆」', async () => {
    const { wrapper } = await mountView(three)
    const heading = wrapper.get('[data-testid="list-heading"]')
    expect(heading.element.tagName).toBe('H1')
    expect(heading.text()).toBe('全部')
    expect(wrapper.get('[data-testid="list-count"]').text()).toBe('3 筆')
  })

  it('?category=2 → h1 為該分類名「講座」', async () => {
    const { wrapper } = await mountView(three, '/?category=2')
    expect(wrapper.get('[data-testid="list-heading"]').text()).toBe('講座')
  })

  it('找不到該分類(?category=99)→ h1 為「資料」', async () => {
    const { wrapper } = await mountView(three, '/?category=99')
    expect(wrapper.get('[data-testid="list-heading"]').text()).toBe('資料')
  })

  it('兩個匯入入口與標題在同一個父元素下', async () => {
    const { wrapper } = await mountView(three)
    const parent = wrapper.get('[data-testid="list-heading"]').element.parentElement
    expect(parent).not.toBeNull()
    expect(wrapper.get('[data-testid="import-link"]').element.parentElement).toBe(parent)
    expect(wrapper.get('[data-testid="import-documents-link"]').element.parentElement).toBe(parent)
  })
})

describe('LibraryView 左欄只選取(settings-tabs)', () => {
  it('整個畫面沒有改名、刪除、新增分類的控制項', async () => {
    const { wrapper } = await mountView([item({ id: 1 })])
    for (const id of ['rename-btn', 'delete-btn', 'new-category', 'add-category']) {
      expect(wrapper.find(`[data-testid="${id}"]`).exists(), id).toBe(false)
    }
  })

  it('「管理分類」連到 /settings?tab=categories', async () => {
    const { wrapper } = await mountView([item({ id: 1 })])
    const link = wrapper.get('[data-testid="manage-categories-link"]')
    expect(link.attributes('href')).toBe('/settings?tab=categories')
    expect(link.text()).toBe('管理分類')
  })
})

describe('LibraryView 概念圖入口(knowledge-graph)', () => {
  async function mountWithGraph(hasGraph: boolean, url: string) {
    ix.getIndexStatus.mockResolvedValue(status())
    rc.getRecognitionStatus.mockResolvedValue(recogStatus())
    m.listCategories.mockResolvedValue([
      { id: 1, name: '中醫', item_count: 0, has_graph: hasGraph },
      { id: 2, name: '會議', item_count: 0, has_graph: false },
    ])
    m.listItems.mockResolvedValue([])
    const router = createAppRouter(createMemoryHistory())
    await router.push(url)
    await router.isReady()
    const wrapper = mount(LibraryView, { global: { plugins: [createPinia(), router] } })
    await flushPromises()
    return wrapper
  }

  it('選到有概念圖的分類:「匯入知識圖譜」之後有「概念圖」,連到 /graphs/1', async () => {
    const wrapper = await mountWithGraph(true, '/?category=1')
    const link = wrapper.get('[data-testid="concept-graph-link"]')
    expect(link.text()).toBe('概念圖')
    expect(link.attributes('href')).toBe('/graphs/1')
    const head = wrapper.get('.list-head').element
    const order = [...head.querySelectorAll('[data-testid]')].map((e) => e.getAttribute('data-testid'))
    expect(order.indexOf('concept-graph-link')).toBe(order.indexOf('import-graph-link') + 1)
  })

  it('全部時 import-graph-link 連 /import/graph;選「中醫」時連 /import/graph?category=1', async () => {
    const all = await mountWithGraph(false, '/')
    const linkAll = all.get('[data-testid="import-graph-link"]')
    expect(linkAll.text()).toBe('匯入知識圖譜')
    expect(linkAll.attributes('href')).toBe('/import/graph')
    const tcm = await mountWithGraph(false, '/?category=1')
    expect(tcm.get('[data-testid="import-graph-link"]').attributes('href')).toBe('/import/graph?category=1')
  })

  it('標題列入口順序為匯入錄音、匯入文件、匯入知識圖譜、概念圖', async () => {
    const wrapper = await mountWithGraph(true, '/?category=1')
    const head = wrapper.get('.list-head').element
    const order = [...head.querySelectorAll('[data-testid]')].map((e) => e.getAttribute('data-testid'))
    const entries = order.filter((id) =>
      ['import-link', 'import-documents-link', 'import-graph-link', 'concept-graph-link'].includes(id ?? ''),
    )
    expect(entries).toEqual(['import-link', 'import-documents-link', 'import-graph-link', 'concept-graph-link'])
  })

  it('選到沒有概念圖的分類 → 沒有「概念圖」', async () => {
    const wrapper = await mountWithGraph(false, '/?category=1')
    expect(wrapper.find('[data-testid="concept-graph-link"]').exists()).toBe(false)
    const other = await mountWithGraph(true, '/?category=2')
    expect(other.find('[data-testid="concept-graph-link"]').exists()).toBe(false)
  })

  it('選「全部」→ 不顯示(即使有分類有概念圖)', async () => {
    const wrapper = await mountWithGraph(true, '/')
    expect(wrapper.find('[data-testid="concept-graph-link"]').exists()).toBe(false)
  })
})

describe('LibraryView 辨識狀態(pdf-ocr)', () => {
  const doc = (id: number, over: Partial<Item> = {}) =>
    item({ id, kind: 'document', doc_type: 'pdf', timed: false, duration_s: null, ...over })
  const tag = '[data-testid="tag-recognition"]'

  async function withRecognition(entry: RecognitionItem, over: Partial<Item> = {}) {
    rc.getRecognitionStatus.mockResolvedValue(recogStatus(entry))
    return mountView([doc(1, over), doc(2)], '/', { keepRecognition: true })
  }

  it('辨識中顯示進度;同一筆不顯示索引標記,別筆照常', async () => {
    ix.getIndexStatus.mockResolvedValue(
      status({
        items: [
          { item_id: 1, state: 'queued', reason: null },
          { item_id: 2, state: 'stale', reason: null },
        ],
      }),
    )
    rc.getRecognitionStatus.mockResolvedValue(recogStatus(recog()))
    const { wrapper } = await mountView([doc(1), doc(2)], '/', {
      keepIndex: true,
      keepRecognition: true,
    })
    expect(wrapper.get(`[data-testid="item-1"] ${tag}`).text()).toBe('辨識中 12/71')
    expect(wrapper.find('[data-testid="item-1"] [data-testid="tag-index"]').exists()).toBe(false)
    expect(wrapper.find(`[data-testid="item-2"] ${tag}`).exists()).toBe(false)
    expect(wrapper.get('[data-testid="item-2"] [data-testid="tag-index"]').text()).toBe('索引過期')
    wrapper.unmount()
  })

  it('排隊中也顯示「辨識中」', async () => {
    const { wrapper } = await withRecognition(recog({ state: 'queued', done: 0, total: 3 }))
    expect(wrapper.get(tag).text()).toBe('辨識中 0/3')
    wrapper.unmount()
  })

  it('需要元件 → 原因是連到「元件」頁籤的連結', async () => {
    const { wrapper } = await withRecognition(
      recog({ state: 'waiting', done: 0, reason: '需要辨識元件', needs_component: true }),
    )
    expect(wrapper.get(tag).text()).toBe('需要辨識元件')
    expect(wrapper.get(tag).attributes('href')).toBe('/settings?tab=components')
  })

  it('不支援的環境 → 只有原因,沒有連結', async () => {
    const { wrapper } = await withRecognition(
      recog({ state: 'waiting', reason: '這個環境不能辨識掃描頁' }),
    )
    expect(wrapper.get(tag).text()).toBe('這個環境不能辨識掃描頁')
    expect(wrapper.get(tag).attributes('href')).toBeUndefined()
  })

  it('失敗 → 顯示原因;⋯ 有「重試辨識」,只重試失敗的頁並重讀狀態', async () => {
    rc.recognizeDocument.mockResolvedValue(undefined)
    const { wrapper } = await withRecognition(
      recog({ state: 'failed', reason: '辨識失敗:第 3 頁' }),
    )
    expect(wrapper.get(tag).text()).toBe('辨識失敗:第 3 頁')
    await wrapper.get('[data-testid="item-menu-1"]').trigger('click')
    rc.getRecognitionStatus.mockResolvedValue(recogStatus(recog({ state: 'queued', done: 2, total: 3 })))
    await wrapper.get('[data-testid="item-retry-1"]').trigger('click')
    await flushPromises()
    expect(rc.recognizeDocument).toHaveBeenCalledWith(1, 'failed')
    expect(wrapper.get(tag).text()).toBe('辨識中 2/3')
    wrapper.unmount()
  })

  it('元件無法啟動(stopped)有「重試辨識」;辨識中與沒有狀態的項目沒有', async () => {
    const stopped = await withRecognition(recog({ state: 'stopped', reason: '辨識元件無法啟動' }))
    await stopped.wrapper.get('[data-testid="item-menu-1"]').trigger('click')
    expect(stopped.wrapper.find('[data-testid="item-retry-1"]').exists()).toBe(true)
    await stopped.wrapper.get('[data-testid="item-menu-2"]').trigger('click')
    expect(stopped.wrapper.find('[data-testid="item-retry-2"]').exists()).toBe(false)
    const running = await withRecognition(recog())
    await running.wrapper.get('[data-testid="item-menu-1"]').trigger('click')
    expect(running.wrapper.find('[data-testid="item-retry-1"]').exists()).toBe(false)
    running.wrapper.unmount()
  })

  it('每 2 秒重讀;結束時重讀索引狀態接上「索引中」,之後不再輪詢', async () => {
    vi.useFakeTimers()
    const { wrapper } = await withRecognition(recog())
    expect(rc.getRecognitionStatus).toHaveBeenCalledTimes(1)
    expect(ix.getIndexStatus).toHaveBeenCalledTimes(1)

    rc.getRecognitionStatus.mockResolvedValue(recogStatus())
    ix.getIndexStatus.mockResolvedValueOnce(
      status({
        items: [{ item_id: 1, state: 'running', reason: null }],
        job: { running: true, done: 0, total: 1 },
      }),
    )
    await vi.advanceTimersByTimeAsync(2000)
    await flushPromises()
    expect(rc.getRecognitionStatus).toHaveBeenCalledTimes(2)
    expect(ix.getIndexStatus).toHaveBeenCalledTimes(2)
    expect(wrapper.get('[data-testid="item-1"] [data-testid="tag-index"]').text()).toBe('索引中')

    await vi.advanceTimersByTimeAsync(6000)
    expect(rc.getRecognitionStatus).toHaveBeenCalledTimes(2)
    wrapper.unmount()
  })

  it('沒有辨識狀態、或只在等待元件 → 不輪詢', async () => {
    vi.useFakeTimers()
    const none = await mountView([doc(1)])
    await vi.advanceTimersByTimeAsync(6000)
    expect(rc.getRecognitionStatus).toHaveBeenCalledTimes(1)
    none.wrapper.unmount()

    rc.getRecognitionStatus.mockClear()
    const waiting = await withRecognition(
      recog({ state: 'waiting', reason: '需要辨識元件', needs_component: true }),
    )
    await vi.advanceTimersByTimeAsync(6000)
    expect(rc.getRecognitionStatus).toHaveBeenCalledTimes(1)
    waiting.wrapper.unmount()
  })

  it('輪詢中一次讀取失敗:保留上一次的狀態,下一次再試', async () => {
    vi.useFakeTimers()
    const { wrapper } = await withRecognition(recog())
    rc.getRecognitionStatus.mockRejectedValueOnce(new Error('連不上'))
    await vi.advanceTimersByTimeAsync(2000)
    await flushPromises()
    expect(wrapper.get('[data-testid="recognition-error"]').text()).toBe('連不上')
    expect(wrapper.get(tag).text()).toBe('辨識中 12/71')
    rc.getRecognitionStatus.mockResolvedValue(recogStatus(recog({ done: 30 })))
    await vi.advanceTimersByTimeAsync(2000)
    await flushPromises()
    expect(wrapper.get(tag).text()).toBe('辨識中 30/71')
    expect(wrapper.find('[data-testid="recognition-error"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('離開頁面後不再輪詢', async () => {
    vi.useFakeTimers()
    const { wrapper } = await withRecognition(recog())
    wrapper.unmount()
    await vi.advanceTimersByTimeAsync(6000)
    expect(rc.getRecognitionStatus).toHaveBeenCalledTimes(1)
  })
})

describe('LibraryView 更新前的預先檢查(pdf-ocr)', () => {
  const edited = () =>
    item({
      id: 1,
      kind: 'document',
      doc_type: 'pdf',
      title: '講義',
      source_changed: true,
      edited_pages: 2,
    })

  async function askUpdate(wrapper: Awaited<ReturnType<typeof mountView>>['wrapper']) {
    await wrapper.get('[data-testid="item-menu-1"]').trigger('click')
    await wrapper.get('[data-testid="item-update-1"]').trigger('click')
  }

  it('edited_pages 為 0 → 不呼叫預先檢查,確認框只有標題', async () => {
    const { wrapper } = await mountView([item({ id: 1, title: '講義', source_changed: true })])
    await askUpdate(wrapper)
    await flushPromises()
    expect(m.previewUpdate).not.toHaveBeenCalled()
    expect(wrapper.get('[data-testid="confirm-target"]').text()).toBe('講義')
  })

  it('比對中按鈕停用;有會失去的頁 → 寫出頁碼,確認時帶同一份清單', async () => {
    let release: (v: { lost_edited_pages: number[] }) => void = () => undefined
    m.previewUpdate.mockReturnValue(new Promise((r) => (release = r)))
    m.updateItemFromSource.mockResolvedValue(edited())
    const { wrapper } = await mountView([edited()])
    await askUpdate(wrapper)
    const button = wrapper.get('[data-testid="item-update-1"]')
    expect(button.text()).toBe('比對中…')
    expect(button.attributes('disabled')).toBeDefined()
    expect(wrapper.find('[data-testid="confirm-target"]').exists()).toBe(false)

    release({ lost_edited_pages: [12, 30] })
    await flushPromises()
    expect(wrapper.get('[data-testid="confirm-target"]').text()).toBe(
      '講義:第 12、30 頁修正過的文字會清除',
    )
    expect(m.updateItemFromSource).not.toHaveBeenCalled()
    await wrapper.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(m.updateItemFromSource).toHaveBeenCalledWith(1, [12, 30])
  })

  it('沒有會失去的頁 → 確認框與現行相同,更新不帶清單', async () => {
    m.previewUpdate.mockResolvedValue({ lost_edited_pages: [] })
    m.updateItemFromSource.mockResolvedValue(edited())
    const { wrapper } = await mountView([edited()])
    await askUpdate(wrapper)
    await flushPromises()
    expect(wrapper.get('[data-testid="confirm-target"]').text()).toBe('講義')
    await wrapper.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(m.updateItemFromSource).toHaveBeenCalledWith(1)
  })

  it('預先檢查失敗 → 顯示原因,沒有確認框', async () => {
    m.previewUpdate.mockRejectedValue(new Error('來源檔不存在'))
    const { wrapper } = await mountView([edited()])
    await askUpdate(wrapper)
    await flushPromises()
    expect(wrapper.get('[data-testid="error"]').text()).toBe('來源檔不存在')
    expect(wrapper.find('[data-testid="confirm-target"]').exists()).toBe(false)
    expect(m.updateItemFromSource).not.toHaveBeenCalled()
  })
})

describe('LibraryView 刪除 PDF 的確認內容', () => {
  const pdf = () => item({ id: 7, kind: 'document', doc_type: 'pdf', title: '講義甲', duration_s: null })
  async function askDelete(wrapper: Awaited<ReturnType<typeof mountView>>['wrapper'], id = 7) {
    await wrapper.get(`[data-testid="item-menu-${id}"]`).trigger('click')
    await wrapper.get(`[data-testid="item-delete-${id}"]`).trigger('click')
    await flushPromises()
  }

  it('有錄音連到它:寫明筆數;確認後刪除', async () => {
    pl.getLinkedRecordings.mockResolvedValue({ count: 2 })
    m.deleteItem.mockResolvedValue(undefined)
    const { wrapper } = await mountView([pdf()])
    await askDelete(wrapper)
    expect(pl.getLinkedRecordings).toHaveBeenCalledWith(7)
    expect(wrapper.get('[data-testid="confirm-target"]').text()).toBe(
      '講義甲:2 筆錄音的頁次連結會一起移除',
    )
    await wrapper.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(m.deleteItem).toHaveBeenCalledWith(7)
  })

  it('沒有錄音連到它:只有標題', async () => {
    pl.getLinkedRecordings.mockResolvedValue({ count: 0 })
    const { wrapper } = await mountView([pdf()])
    await askDelete(wrapper)
    expect(wrapper.get('[data-testid="confirm-target"]').text()).toBe('講義甲')
  })

  it('非 PDF 不查詢', async () => {
    const { wrapper } = await mountView([
      item({ id: 1 }),
      item({ id: 8, kind: 'document', doc_type: 'docx', title: '文件' }),
    ])
    await askDelete(wrapper, 8)
    expect(wrapper.get('[data-testid="confirm-target"]').text()).toBe('文件')
    await wrapper.get('[data-testid="confirm-cancel"]').trigger('click')
    await askDelete(wrapper, 1)
    expect(wrapper.find('[data-testid="confirm-ok"]').exists()).toBe(true)
    expect(pl.getLinkedRecordings).not.toHaveBeenCalled()
  })

  it('查詢失敗:顯示原因,不開確認', async () => {
    pl.getLinkedRecordings.mockRejectedValue(new Error('讀不到連結'))
    const { wrapper } = await mountView([pdf()])
    await askDelete(wrapper)
    expect(wrapper.get('[data-testid="error"]').text()).toBe('讀不到連結')
    expect(wrapper.find('[data-testid="confirm-ok"]').exists()).toBe(false)
    expect(m.deleteItem).not.toHaveBeenCalled()
  })
})
