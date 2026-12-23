import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../../src/services/api', () => ({
  listCategories: vi.fn(),
  listItems: vi.fn(),
  createCategory: vi.fn(),
  renameCategory: vi.fn(),
  deleteCategory: vi.fn(),
  moveItem: vi.fn(),
  deleteItem: vi.fn(),
  updateItemFromSource: vi.fn(),
}))

import * as api from '../../src/services/api'
import { useLibraryStore } from '../../src/stores/library'

const m = vi.mocked(api)

function item(id: number, title: string, categoryId: number) {
  return {
    id,
    kind: 'recording' as const,
    doc_type: null,
    category_id: categoryId,
    title,
    recorded_at: null,
    duration_s: null,
    timed: true,
    source_changed: false,
    edited_pages: 0,
  }
}

beforeEach(() => {
  setActivePinia(createPinia())
  vi.resetAllMocks()
  m.listCategories.mockResolvedValue([])
  m.listItems.mockResolvedValue([])
})

describe('library store', () => {
  it('新增分類後重新讀取分類清單(不只信回應)', async () => {
    const store = useLibraryStore()
    m.createCategory.mockResolvedValue({ id: 1, name: '會議', item_count: 0, has_graph: false })
    m.listCategories.mockResolvedValue([{ id: 1, name: '會議', item_count: 0, has_graph: false }])
    await store.addCategory('會議')
    expect(m.createCategory).toHaveBeenCalledWith('會議')
    expect(m.listCategories).toHaveBeenCalledTimes(1)
    expect(store.categories).toEqual([{ id: 1, name: '會議', item_count: 0, has_graph: false }])
  })

  it('移動後項目清單重新讀取', async () => {
    const store = useLibraryStore()
    m.moveItem.mockResolvedValue(item(5, '週會 (2)', 2))
    m.listItems.mockResolvedValue([item(5, '週會 (2)', 2)])
    await store.moveItem(5, 2)
    expect(m.moveItem).toHaveBeenCalledWith(5, 2)
    expect(m.listItems).toHaveBeenCalledTimes(1)
    expect(store.items[0]?.title).toBe('週會 (2)')
  })

  it('service 拋錯時 error 等於該訊息,且不重新讀取', async () => {
    const store = useLibraryStore()
    m.deleteCategory.mockRejectedValue(new Error('分類資料夾裡還有其他檔案:筆記.docx'))
    const ok = await store.removeCategory(3)
    expect(ok).toBe(false)
    expect(store.error).toBe('分類資料夾裡還有其他檔案:筆記.docx')
    expect(m.listCategories).not.toHaveBeenCalled()
  })

  it('成功的寫入清掉先前的 error', async () => {
    const store = useLibraryStore()
    m.renameCategory.mockRejectedValueOnce(new Error('名稱已存在'))
    await store.renameCategory(1, 'x')
    expect(store.error).toBe('名稱已存在')
    m.renameCategory.mockResolvedValue({ id: 1, name: 'y', item_count: 0, has_graph: false })
    await store.renameCategory(1, 'y')
    expect(store.error).toBe('')
  })

  it('selectCategory 以該分類篩選項目', async () => {
    const store = useLibraryStore()
    await store.selectCategory(4)
    expect(m.listItems).toHaveBeenCalledWith(4)
    await store.selectCategory(null)
    expect(m.listItems).toHaveBeenLastCalledWith(null)
  })
})
