import { RouterLinkStub, flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../../src/services/api', () => ({
  listCategories: vi.fn(),
  listItems: vi.fn(),
  createCategory: vi.fn(),
  renameCategory: vi.fn(),
  deleteCategory: vi.fn(),
}))

vi.mock('../../src/services/graph', () => ({ importGraph: vi.fn(), deleteGraph: vi.fn() }))

import * as api from '../../src/services/api'
import * as graphApi from '../../src/services/graph'
import CategoryManager from '../../src/components/CategoryManager.vue'

const m = vi.mocked(api)
const g = vi.mocked(graphApi)

async function mountManager() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const wrapper = mount(CategoryManager, { global: { plugins: [pinia] } })
  await flushPromises()
  return wrapper
}

beforeEach(() => {
  vi.resetAllMocks()
  m.listCategories.mockResolvedValue([
    { id: 1, name: '會議', item_count: 2, has_graph: false },
    { id: 2, name: '講座', item_count: 0, has_graph: false },
  ])
  m.listItems.mockResolvedValue([])
})

describe('CategoryManager', () => {
  it('掛載時讀取分類一次', async () => {
    await mountManager()
    expect(m.listCategories).toHaveBeenCalledTimes(1)
  })

  it('沒有「全部」;每個分類各有一組改名與刪除', async () => {
    const w = await mountManager()
    expect(w.find('[data-testid="category-all"]').exists()).toBe(false)
    expect(w.findAll('[data-testid="rename-btn"]')).toHaveLength(2)
    expect(w.findAll('[data-testid="delete-btn"]')).toHaveLength(2)
  })

  it('刪除後按取消 → 刪除 service 沒被呼叫', async () => {
    const w = await mountManager()
    await w.get('[data-testid="category-1"] [data-testid="delete-btn"]').trigger('click')
    await w.get('[data-testid="confirm-cancel"]').trigger('click')
    await flushPromises()
    expect(m.deleteCategory).not.toHaveBeenCalled()
    expect(w.find('[data-testid="confirm-ok"]').exists()).toBe(false)
  })

  it('刪除後按確認 → 被呼叫一次', async () => {
    m.deleteCategory.mockResolvedValue(undefined)
    const w = await mountManager()
    await w.get('[data-testid="category-1"] [data-testid="delete-btn"]').trigger('click')
    await w.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(m.deleteCategory).toHaveBeenCalledTimes(1)
    expect(m.deleteCategory).toHaveBeenCalledWith(1)
  })

  it('後端拒絕時畫面顯示 detail 原句', async () => {
    m.deleteCategory.mockRejectedValue(new Error('分類資料夾裡還有其他檔案:筆記.docx'))
    const w = await mountManager()
    await w.get('[data-testid="category-1"] [data-testid="delete-btn"]').trigger('click')
    await w.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(w.get('[data-testid="error"]').text()).toBe('分類資料夾裡還有其他檔案:筆記.docx')
  })

  it('新增分類呼叫 createCategory 並清空輸入', async () => {
    m.createCategory.mockResolvedValue({ id: 3, name: '新', item_count: 0, has_graph: false })
    const w = await mountManager()
    await w.get('[data-testid="new-category"]').setValue('新')
    await w.get('form').trigger('submit')
    await flushPromises()
    expect(m.createCategory).toHaveBeenCalledWith('新')
    expect((w.get('[data-testid="new-category"]').element as HTMLInputElement).value).toBe('')
  })

  it('新分類名稱只有空白 → 不送出', async () => {
    const w = await mountManager()
    await w.get('[data-testid="new-category"]').setValue('   ')
    await w.get('form').trigger('submit')
    await flushPromises()
    expect(m.createCategory).not.toHaveBeenCalled()
  })

  it('改名送出 renameCategory', async () => {
    m.renameCategory.mockResolvedValue({ id: 1, name: '週會', item_count: 2, has_graph: false })
    const w = await mountManager()
    await w.get('[data-testid="category-1"] [data-testid="rename-btn"]').trigger('click')
    await w.get('[data-testid="rename-input"]').setValue('週會')
    await w.get('[data-testid="rename-commit"]').trigger('click')
    await flushPromises()
    expect(m.renameCategory).toHaveBeenCalledWith(1, '週會')
  })

  it('改名輸入框按 Esc → 不送出且輸入框消失', async () => {
    const w = await mountManager()
    await w.get('[data-testid="category-1"] [data-testid="rename-btn"]').trigger('click')
    await w.get('[data-testid="rename-input"]').setValue('週會')
    await w.get('[data-testid="rename-input"]').trigger('keydown', { key: 'Escape' })
    await flushPromises()
    expect(m.renameCategory).not.toHaveBeenCalled()
    expect(w.find('[data-testid="rename-input"]').exists()).toBe(false)
  })
})

describe('CategoryManager 概念圖動作(knowledge-graph)', () => {
  const unmatchedNone = { concepts: 0, relations: 0, files: [] }

  async function mountWithGraph() {
    m.listCategories.mockResolvedValue([
      { id: 1, name: '會議', item_count: 2, has_graph: false },
      { id: 2, name: '中醫', item_count: 6, has_graph: true },
    ])
    const pinia = createPinia()
    setActivePinia(pinia)
    const wrapper = mount(CategoryManager, {
      global: { plugins: [pinia], stubs: { RouterLink: RouterLinkStub } },
    })
    await flushPromises()
    return wrapper
  }

  type W = Awaited<ReturnType<typeof mountWithGraph>>

  // 模擬使用者在檔案選擇視窗選了一個檔(jsdom 沒有選檔視窗,直接設 files 並送出 change)
  async function pickFile(w: W, file: File | null) {
    const input = w.get('[data-testid="graph-file-input"]')
    Object.defineProperty(input.element, 'files', { value: file ? [file] : [], configurable: true })
    await input.trigger('change')
    await flushPromises()
  }

  const jsonFile = () => new File(['{"x":1}'], 'tcm.pkb-graph.json', { type: 'application/json' })

  it('沒有概念圖的分類只有「匯入概念圖」;有的有「概念圖」「重新匯入概念圖」「刪除概念圖」', async () => {
    const w = await mountWithGraph()
    const none = w.get('[data-testid="category-1"]')
    expect(none.get('[data-testid="graph-import-1"]').text()).toBe('匯入概念圖')
    for (const id of ['graph-open-1', 'graph-reimport-1', 'graph-delete-1']) {
      expect(none.find(`[data-testid="${id}"]`).exists(), id).toBe(false)
    }
    const has = w.get('[data-testid="category-2"]')
    expect(has.find('[data-testid="graph-import-2"]').exists()).toBe(false)
    expect(has.get('[data-testid="graph-open-2"]').text()).toBe('概念圖')
    expect(has.get('[data-testid="graph-reimport-2"]').text()).toBe('重新匯入概念圖')
    expect(has.get('[data-testid="graph-delete-2"]').text()).toBe('刪除概念圖')
  })

  it('「概念圖」連到 /categories/2/graph', async () => {
    const w = await mountWithGraph()
    const link = w.getComponent(RouterLinkStub)
    expect(link.attributes('data-testid')).toBe('graph-open-2')
    expect(link.props('to')).toEqual({ path: '/categories/2/graph' })
  })

  it('沒有概念圖:選檔後直接送 replace=false,本體是選的那個檔', async () => {
    g.importGraph.mockResolvedValue({ concepts: 3, relations: 2, groups: 1, unmatched: unmatchedNone })
    const w = await mountWithGraph()
    await w.get('[data-testid="graph-import-1"]').trigger('click')
    const file = jsonFile()
    await pickFile(w, file)
    expect(w.find('[data-testid="confirm-ok"]').exists()).toBe(false)
    expect(g.importGraph).toHaveBeenCalledTimes(1)
    expect(g.importGraph).toHaveBeenCalledWith(1, file, false)
  })

  it('成功後顯示結果句並重讀分類', async () => {
    g.importGraph.mockResolvedValue({ concepts: 3, relations: 2, groups: 1, unmatched: unmatchedNone })
    const w = await mountWithGraph()
    const before = m.listCategories.mock.calls.length
    await w.get('[data-testid="graph-import-1"]').trigger('click')
    await pickFile(w, jsonFile())
    const result = w.get('[data-testid="graph-result-1"]').text()
    expect(result).toContain('已匯入:3 個概念、2 個關係、1 個群組')
    expect(result).not.toContain('找不到對應項目')
    expect(m.listCategories.mock.calls.length).toBe(before + 1)
  })

  it('結果句含對不上的概念數、關係數與來源檔名', async () => {
    g.importGraph.mockResolvedValue({
      concepts: 521,
      relations: 1070,
      groups: 4,
      unmatched: { concepts: 3, relations: 2, files: ['a.txt', 'b.txt'] },
    })
    const w = await mountWithGraph()
    await w.get('[data-testid="graph-import-1"]').trigger('click')
    await pickFile(w, jsonFile())
    const result = w.get('[data-testid="graph-result-1"]').text()
    expect(result).toContain('已匯入:521 個概念、1070 個關係、4 個群組')
    expect(result).toContain('3 個概念、2 個關係的出處在這個分類找不到對應項目')
    expect(result).toContain('來源:a.txt、b.txt')
  })

  it('有概念圖:選檔後先確認,取消不送', async () => {
    const w = await mountWithGraph()
    await w.get('[data-testid="graph-reimport-2"]').trigger('click')
    await pickFile(w, jsonFile())
    expect(w.get('[data-testid="confirm-target"]').text()).toBe('取代分類「中醫」的概念圖?原本的概念圖會被覆蓋。')
    expect(g.importGraph).not.toHaveBeenCalled()
    await w.get('[data-testid="confirm-cancel"]').trigger('click')
    await flushPromises()
    expect(g.importGraph).not.toHaveBeenCalled()
    expect(w.find('[data-testid="confirm-ok"]').exists()).toBe(false)
  })

  it('有概念圖:確認後送 replace=true', async () => {
    g.importGraph.mockResolvedValue({ concepts: 1, relations: 0, groups: 0, unmatched: unmatchedNone })
    const w = await mountWithGraph()
    await w.get('[data-testid="graph-reimport-2"]').trigger('click')
    const file = jsonFile()
    await pickFile(w, file)
    await w.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(g.importGraph).toHaveBeenCalledTimes(1)
    expect(g.importGraph).toHaveBeenCalledWith(2, file, true)
    expect(w.get('[data-testid="graph-result-2"]').text()).toContain('已匯入:1 個概念、0 個關係、0 個群組')
  })

  it('在檔案選擇時沒選檔(files 為空或根本沒有 change)→ 不送', async () => {
    const w = await mountWithGraph()
    await w.get('[data-testid="graph-import-1"]').trigger('click')
    await pickFile(w, null)
    expect(g.importGraph).not.toHaveBeenCalled()
    expect(w.find('[data-testid="graph-result-1"]').exists()).toBe(false)
    await w.get('[data-testid="graph-reimport-2"]').trigger('click')
    expect(g.importGraph).not.toHaveBeenCalled()
    expect(w.find('[data-testid="confirm-ok"]').exists()).toBe(false)
  })

  it('匯入失敗:顯示後端原因(graph-error),不顯示結果', async () => {
    g.importGraph.mockRejectedValue(new Error('概念圖檔無法讀取:關係第 12 筆的 to 指向不存在的概念 tcm_x'))
    const w = await mountWithGraph()
    await w.get('[data-testid="graph-import-1"]').trigger('click')
    await pickFile(w, jsonFile())
    expect(w.get('[data-testid="graph-error-1"]').text()).toBe(
      '概念圖檔無法讀取:關係第 12 筆的 to 指向不存在的概念 tcm_x',
    )
    expect(w.find('[data-testid="graph-result-1"]').exists()).toBe(false)
  })

  it('刪除概念圖:確認句,確認後呼叫 deleteGraph 並重讀分類', async () => {
    g.deleteGraph.mockResolvedValue(undefined)
    const w = await mountWithGraph()
    const before = m.listCategories.mock.calls.length
    await w.get('[data-testid="graph-delete-2"]').trigger('click')
    expect(w.get('[data-testid="confirm-target"]').text()).toBe('刪除分類「中醫」的概念圖?')
    expect(g.deleteGraph).not.toHaveBeenCalled()
    await w.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(g.deleteGraph).toHaveBeenCalledWith(2)
    expect(m.listCategories.mock.calls.length).toBe(before + 1)
  })

  it('刪除概念圖時按取消 → 不送', async () => {
    const w = await mountWithGraph()
    await w.get('[data-testid="graph-delete-2"]').trigger('click')
    await w.get('[data-testid="confirm-cancel"]').trigger('click')
    await flushPromises()
    expect(g.deleteGraph).not.toHaveBeenCalled()
  })

  it('刪除概念圖被拒(被占用)→ 顯示後端原因', async () => {
    g.deleteGraph.mockRejectedValue(new Error('檔案被占用:.pkb-graph.json'))
    const w = await mountWithGraph()
    await w.get('[data-testid="graph-delete-2"]').trigger('click')
    await w.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(w.get('[data-testid="graph-error-2"]').text()).toBe('檔案被占用:.pkb-graph.json')
  })
})
