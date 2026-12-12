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
    { id: 1, name: '會議', item_count: 2, has_graph: false },
    { id: 2, name: '講座', item_count: 0, has_graph: false },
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
  it('整個元件沒有維護動作:改名、刪除、新增、表單都不存在', async () => {
    const w = await mountList()
    expect(w.find('[data-testid="rename-btn"]').exists()).toBe(false)
    expect(w.find('[data-testid="delete-btn"]').exists()).toBe(false)
    expect(w.find('[data-testid="new-category"]').exists()).toBe(false)
    expect(w.find('[data-testid="add-category"]').exists()).toBe(false)
    expect(w.find('form').exists()).toBe(false)
  })

  it('項目數為 0 時不顯示數字', async () => {
    const w = await mountList()
    expect(w.get('[data-testid="category-1"]').find('.count').text()).toBe('2')
    expect(w.get('[data-testid="category-2"]').find('.count').exists()).toBe(false)
  })

  it('點分類 emit select 該 id、點全部 emit null', async () => {
    const w = await mountList()
    await w.get('[data-testid="category-1"] .name').trigger('click')
    expect(w.emitted('select')?.[0]).toEqual([1])
    await w.get('[data-testid="category-all"]').trigger('click')
    expect(w.emitted('select')?.[1]).toEqual([null])
  })
})
