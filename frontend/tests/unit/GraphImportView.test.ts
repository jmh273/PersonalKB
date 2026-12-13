import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory } from 'vue-router'

vi.mock('../../src/services/api', () => ({
  listCategories: vi.fn(),
  listItems: vi.fn(),
}))
vi.mock('../../src/services/graph', () => ({ importGraph: vi.fn() }))

import * as api from '../../src/services/api'
import * as graphApi from '../../src/services/graph'
import { createAppRouter } from '../../src/router'
import GraphImportView from '../../src/views/GraphImportView.vue'

const m = vi.mocked(api)
const g = vi.mocked(graphApi)

const NONE = { concepts: 0, relations: 0, files: [] as string[] }
const CATS = [
  { id: 1, name: '中醫', item_count: 6, has_graph: true },
  { id: 2, name: '會議', item_count: 0, has_graph: false },
]

async function mountView(url = '/import/graph', categories = CATS) {
  m.listCategories.mockResolvedValue(categories)
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = createAppRouter(createMemoryHistory())
  await router.push(url)
  await router.isReady()
  const wrapper = mount(GraphImportView, { global: { plugins: [pinia, router] } })
  await flushPromises()
  return wrapper
}

type W = Awaited<ReturnType<typeof mountView>>

// jsdom 沒有選檔視窗:直接設 files 並送出 change
async function pickFile(w: W, file: File | null) {
  const input = w.get('[data-testid="graph-file-input"]')
  Object.defineProperty(input.element, 'files', { value: file ? [file] : [], configurable: true })
  await input.trigger('change')
  await flushPromises()
}

const jsonFile = () => new File(['{"x":1}'], 'g.json', { type: 'application/json' })
const importBtn = (w: W) => w.get('[data-testid="import-btn"]')
const select = (w: W) => w.get('[data-testid="category-select"]')
async function choose(w: W, id: number) {
  await select(w).setValue(String(id))
}
async function submit(w: W) {
  await importBtn(w).trigger('click')
  await flushPromises()
}

beforeEach(() => {
  vi.resetAllMocks()
  m.listItems.mockResolvedValue([])
})

describe('頁首', () => {
  it('麵包屑「資料 › 匯入知識圖譜」、一級標題、說明句', async () => {
    const w = await mountView()
    expect(w.get('[data-testid="breadcrumb"]').text().replace(/\s+/g, '')).toBe('資料›匯入知識圖譜')
    expect(w.get('[data-testid="page-title"]').text()).toBe('匯入知識圖譜')
    expect(w.get('h1').text()).toBe('匯入知識圖譜')
    expect(w.get('[data-testid="page-desc"]').text()).toBe(
      '選擇概念圖檔(.json)並指定分類;每個分類一張概念圖,再次匯入會取代原本的',
    )
  })

  it('檔案輸入看得見(沒有 hidden)、accept 為 .json', async () => {
    const w = await mountView()
    const input = w.get('[data-testid="graph-file-input"]')
    expect(input.attributes('type')).toBe('file')
    expect(input.attributes('accept')).toBe('.json,application/json')
    expect(input.attributes('hidden')).toBeUndefined()
  })
})

describe('分類選單', () => {
  it('第一項「分類」(值空),其後依清單順序,已有圖者加「(已有概念圖)」', async () => {
    const w = await mountView()
    const options = select(w).findAll('option')
    expect(options.map((o) => o.text())).toEqual(['分類', '中醫(已有概念圖)', '會議'])
    expect(options[0].element.value).toBe('')
  })

  it('?category=2 預選會議', async () => {
    const w = await mountView('/import/graph?category=2')
    expect((select(w).element as HTMLSelectElement).value).toBe('2')
  })

  it('?category=999 不預選', async () => {
    const w = await mountView('/import/graph?category=999')
    expect((select(w).element as HTMLSelectElement).value).toBe('')
  })

  it('沒有分類:select 與 import-btn 停用;category-note 連 /settings?tab=categories', async () => {
    const w = await mountView('/import/graph', [])
    expect(select(w).attributes('disabled')).toBeDefined()
    await pickFile(w, jsonFile())
    expect(importBtn(w).attributes('disabled')).toBeDefined()
    expect(w.get('[data-testid="category-note"]').text()).toBe('要新增分類請到設定')
    expect(w.get('[data-testid="category-settings-link"]').attributes('href')).toBe('/settings?tab=categories')
  })

  it('有分類時 category-note 也顯示;沒有新增分類的輸入框', async () => {
    const w = await mountView()
    expect(w.find('[data-testid="category-note"]').exists()).toBe(true)
    expect(w.find('[data-testid="new-category"]').exists()).toBe(false)
  })
})

describe('匯入按鈕停用條件', () => {
  it('沒選檔 → 停用;沒選分類 → 停用;兩者都選 → 可按', async () => {
    const w = await mountView()
    expect(importBtn(w).attributes('disabled')).toBeDefined()
    await choose(w, 2)
    expect(importBtn(w).attributes('disabled')).toBeDefined()
    await pickFile(w, jsonFile())
    expect(importBtn(w).attributes('disabled')).toBeUndefined()
  })

  it('只選檔、沒選分類 → 停用', async () => {
    const w = await mountView()
    await pickFile(w, jsonFile())
    expect(importBtn(w).attributes('disabled')).toBeDefined()
  })

  it('送出中:文字「匯入中…」且停用', async () => {
    g.importGraph.mockReturnValue(new Promise(() => undefined))
    const w = await mountView()
    await pickFile(w, jsonFile())
    await choose(w, 2)
    expect(importBtn(w).text()).toBe('匯入')
    await submit(w)
    expect(importBtn(w).text()).toBe('匯入中…')
    expect(importBtn(w).attributes('disabled')).toBeDefined()
  })
})

describe('匯入流程', () => {
  it('沒有圖的分類:不出確認,importGraph(2, 選的檔, false)', async () => {
    g.importGraph.mockResolvedValue({ concepts: 3, relations: 2, groups: 1, unmatched: NONE })
    const w = await mountView()
    const file = jsonFile()
    await pickFile(w, file)
    await choose(w, 2)
    await submit(w)
    expect(w.find('[data-testid="confirm-ok"]').exists()).toBe(false)
    expect(g.importGraph).toHaveBeenCalledTimes(1)
    expect(g.importGraph).toHaveBeenCalledWith(2, file, false)
  })

  it('有圖的分類:確認句與「取代」;取消不送', async () => {
    const w = await mountView()
    await pickFile(w, jsonFile())
    await choose(w, 1)
    await submit(w)
    expect(w.get('[data-testid="confirm-target"]').text()).toBe('取代分類「中醫」的概念圖?原本的概念圖會被覆蓋。')
    expect(w.get('[data-testid="confirm-ok"]').text()).toBe('取代')
    expect(g.importGraph).not.toHaveBeenCalled()
    await w.get('[data-testid="confirm-cancel"]').trigger('click')
    await flushPromises()
    expect(g.importGraph).not.toHaveBeenCalled()
    expect(w.find('[data-testid="confirm-ok"]').exists()).toBe(false)
    expect(w.find('[data-testid="graph-result"]').exists()).toBe(false)
  })

  it('有圖的分類:確認後送 replace=true', async () => {
    g.importGraph.mockResolvedValue({ concepts: 1, relations: 0, groups: 0, unmatched: NONE })
    const w = await mountView()
    const file = jsonFile()
    await pickFile(w, file)
    await choose(w, 1)
    await submit(w)
    await w.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(g.importGraph).toHaveBeenCalledTimes(1)
    expect(g.importGraph).toHaveBeenCalledWith(1, file, true)
  })

  it('成功:結果句、檢視連結、重讀分類', async () => {
    g.importGraph.mockResolvedValue({ concepts: 3, relations: 2, groups: 1, unmatched: NONE })
    const w = await mountView()
    const before = m.listCategories.mock.calls.length
    await pickFile(w, jsonFile())
    await choose(w, 2)
    await submit(w)
    const result = w.get('[data-testid="graph-result"]').text()
    expect(result).toContain('已匯入到「會議」:3 個概念、2 個關係、1 個群組')
    expect(result).not.toContain('找不到對應項目')
    const link = w.get('[data-testid="graph-view-link"]')
    expect(link.text()).toBe('檢視概念圖')
    expect(link.attributes('href')).toBe('/graphs/2')
    expect(m.listCategories.mock.calls.length).toBe(before + 1)
  })

  it('結果句含對不上的概念數、關係數與來源', async () => {
    g.importGraph.mockResolvedValue({
      concepts: 521,
      relations: 1070,
      groups: 4,
      unmatched: { concepts: 3, relations: 2, files: ['a.txt', 'b.txt'] },
    })
    const w = await mountView()
    await pickFile(w, jsonFile())
    await choose(w, 2)
    await submit(w)
    const result = w.get('[data-testid="graph-result"]').text()
    expect(result).toContain('已匯入到「會議」:521 個概念、1070 個關係、4 個群組')
    expect(result).toContain('其中 3 個概念、2 個關係的出處在這個分類找不到對應項目')
    expect(result).toContain('來源:a.txt、b.txt')
  })

  it('成功後同分類再按匯入,先出取代確認(has_graph 已更新)', async () => {
    g.importGraph.mockResolvedValue({ concepts: 3, relations: 2, groups: 1, unmatched: NONE })
    const w = await mountView()
    await pickFile(w, jsonFile())
    await choose(w, 2)
    // 匯入成功後,後端的分類清單裡「會議」已有圖
    m.listCategories.mockResolvedValue([CATS[0], { ...CATS[1], has_graph: true }])
    await submit(w)
    expect(g.importGraph).toHaveBeenCalledTimes(1)
    await submit(w)
    expect(w.get('[data-testid="confirm-target"]').text()).toBe('取代分類「會議」的概念圖?原本的概念圖會被覆蓋。')
    expect(g.importGraph).toHaveBeenCalledTimes(1)
    expect(select(w).findAll('option').map((o) => o.text())).toEqual(['分類', '中醫(已有概念圖)', '會議(已有概念圖)'])
  })

  it('後端拒絕:顯示原因,沒有結果', async () => {
    g.importGraph.mockRejectedValue(new Error('分類「會議」已有概念圖'))
    const w = await mountView()
    await pickFile(w, jsonFile())
    await choose(w, 2)
    await submit(w)
    expect(w.get('[data-testid="error"]').text()).toBe('分類「會議」已有概念圖')
    expect(w.find('[data-testid="graph-result"]').exists()).toBe(false)
    expect(importBtn(w).text()).toBe('匯入')
  })
})
