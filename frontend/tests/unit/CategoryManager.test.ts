import { flushPromises, mount } from '@vue/test-utils'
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
import CategoryManager from '../../src/components/CategoryManager.vue'

const m = vi.mocked(api)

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

describe('CategoryManager 不含概念圖動作(concept-graph-section)', () => {
  it('有圖與沒圖的分類列都沒有任何 graph- 開頭的 testid、沒有 input[type=file]', async () => {
    m.listCategories.mockResolvedValue([
      { id: 1, name: '會議', item_count: 2, has_graph: false },
      { id: 2, name: '中醫', item_count: 6, has_graph: true },
    ])
    const w = await mountManager()
    expect(w.find('[data-testid="category-2"]').exists()).toBe(true)
    expect(w.findAll('[data-testid^="graph-"]')).toHaveLength(0)
    expect(w.find('input[type="file"]').exists()).toBe(false)
    expect(w.text()).not.toContain('概念圖')
  })
})
