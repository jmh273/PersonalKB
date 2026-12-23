import { defineStore } from 'pinia'
import { ref } from 'vue'
import * as api from '../services/api'
import type { Category, Item } from '../services/api'

function messageOf(e: unknown): string {
  return e instanceof Error ? e.message : String(e)
}

export const useLibraryStore = defineStore('library', () => {
  const categories = ref<Category[]>([])
  const items = ref<Item[]>([])
  // null = 「全部」
  const currentCategoryId = ref<number | null>(null)
  // 來自 service 的原因字串,原句顯示
  const error = ref('')

  async function loadCategories(): Promise<void> {
    categories.value = await api.listCategories()
  }

  async function loadItems(): Promise<void> {
    items.value = await api.listItems(currentCategoryId.value)
  }

  async function reloadAll(): Promise<void> {
    await Promise.all([loadCategories(), loadItems()])
  }

  // 讀取(不是寫入)也把原因放進 error
  async function load(): Promise<void> {
    try {
      await reloadAll()
      error.value = ''
    } catch (e) {
      error.value = messageOf(e)
    }
  }

  async function selectCategory(id: number | null): Promise<void> {
    currentCategoryId.value = id
    try {
      await loadItems()
      error.value = ''
    } catch (e) {
      error.value = messageOf(e)
    }
  }

  // 每次寫入後重新讀取清單,不只信回應:回應正確而資料沒寫進去是最貴的一類缺陷。
  async function write<T>(action: () => Promise<T>): Promise<T | null> {
    try {
      const result = await action()
      await reloadAll()
      error.value = ''
      return result
    } catch (e) {
      error.value = messageOf(e)
      return null
    }
  }

  function addCategory(name: string): Promise<Category | null> {
    return write(() => api.createCategory(name))
  }

  function renameCategory(id: number, name: string): Promise<Category | null> {
    return write(() => api.renameCategory(id, name))
  }

  async function removeCategory(id: number): Promise<boolean> {
    // 刪掉的是目前選取的分類:先回到「全部」,重新讀取才不會用已不存在的分類篩選
    const wasCurrent = currentCategoryId.value === id
    const done = await write(async () => {
      await api.deleteCategory(id)
      if (wasCurrent) currentCategoryId.value = null
      return true
    })
    return done === true
  }

  function moveItem(id: number, categoryId: number): Promise<Item | null> {
    return write(() => api.moveItem(id, categoryId))
  }

  async function removeItem(id: number): Promise<boolean> {
    const done = await write(async () => {
      await api.deleteItem(id)
      return true
    })
    return done === true
  }

  function updateItem(id: number, lostEditedPages?: number[]): Promise<Item | null> {
    return write(() =>
      lostEditedPages
        ? api.updateItemFromSource(id, lostEditedPages)
        : api.updateItemFromSource(id),
    )
  }

  return {
    categories,
    items,
    currentCategoryId,
    error,
    load,
    loadCategories,
    selectCategory,
    addCategory,
    renameCategory,
    removeCategory,
    moveItem,
    removeItem,
    updateItem,
  }
})
