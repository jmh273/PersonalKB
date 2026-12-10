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

import * as api from '../../src/services/api'
import CategoryList from '../../src/components/CategoryList.vue'
import { useLibraryStore } from '../../src/stores/library'

const m = vi.mocked(api)

async function mountList() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const store = useLibraryStore()
  store.categories = [
    { id: 1, name: '會議', item_count: 2 },
    { id: 2, name: '講座', item_count: 0 },
  ]
  const wrapper = mount(CategoryList, { props: { selectedId: null }, global: { plugins: [pinia] } })
  await flushPromises()
  return wrapper
}

beforeEach(() => {
  vi.resetAllMocks()
  m.listCategories.mockResolvedValue([])
  m.listItems.mockResolvedValue([])
})

describe('CategoryList', () => {
  it('「全部」沒有改名與刪除;每個分類各有一組', async () => {
    const w = await mountList()
    const all = w.get('[data-testid="category-all"]').element.parentElement!
    expect(all.querySelector('[data-testid="rename-btn"]')).toBeNull()
    expect(all.querySelector('[data-testid="delete-btn"]')).toBeNull()
    expect(w.findAll('[data-testid="delete-btn"]')).toHaveLength(2)
    expect(w.findAll('[data-testid="rename-btn"]')).toHaveLength(2)
  })

  it('項目數為 0 時不顯示數字', async () => {
    const w = await mountList()
    expect(w.get('[data-testid="category-1"]').find('.count').text()).toBe('2')
    expect(w.get('[data-testid="category-2"]').find('.count').exists()).toBe(false)
  })

  it('刪除後按取消 → 刪除 service 沒被呼叫', async () => {
    const w = await mountList()
    await w.get('[data-testid="category-1"] [data-testid="delete-btn"]').trigger('click')
    await w.get('[data-testid="confirm-cancel"]').trigger('click')
    await flushPromises()
    expect(m.deleteCategory).not.toHaveBeenCalled()
    expect(w.find('[data-testid="confirm-ok"]').exists()).toBe(false)
  })

  it('刪除後按確認 → 被呼叫一次', async () => {
    m.deleteCategory.mockResolvedValue(undefined)
    const w = await mountList()
    await w.get('[data-testid="category-1"] [data-testid="delete-btn"]').trigger('click')
    await w.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(m.deleteCategory).toHaveBeenCalledTimes(1)
    expect(m.deleteCategory).toHaveBeenCalledWith(1)
  })

  it('後端拒絕時畫面顯示 detail 原句', async () => {
    m.deleteCategory.mockRejectedValue(new Error('分類資料夾裡還有其他檔案:筆記.docx'))
    const w = await mountList()
    await w.get('[data-testid="category-1"] [data-testid="delete-btn"]').trigger('click')
    await w.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(w.get('[data-testid="error"]').text()).toBe('分類資料夾裡還有其他檔案:筆記.docx')
  })

  it('新增分類呼叫 createCategory 並清空輸入', async () => {
    m.createCategory.mockResolvedValue({ id: 3, name: '新', item_count: 0 })
    const w = await mountList()
    await w.get('[data-testid="new-category"]').setValue('新')
    await w.get('form').trigger('submit')
    await flushPromises()
    expect(m.createCategory).toHaveBeenCalledWith('新')
    expect((w.get('[data-testid="new-category"]').element as HTMLInputElement).value).toBe('')
  })

  it('改名送出 renameCategory', async () => {
    m.renameCategory.mockResolvedValue({ id: 1, name: '週會', item_count: 2 })
    const w = await mountList()
    await w.get('[data-testid="category-1"] [data-testid="rename-btn"]').trigger('click')
    await w.get('[data-testid="rename-input"]').setValue('週會')
    await w.get('[data-testid="rename-commit"]').trigger('click')
    await flushPromises()
    expect(m.renameCategory).toHaveBeenCalledWith(1, '週會')
  })
})
