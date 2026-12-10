import { defineStore } from 'pinia'
import { ref } from 'vue'
import { createItem, fetchVersion, listItems, type Item } from '../services/api'

export const useItemsStore = defineStore('items', () => {
  const items = ref<Item[]>([])
  const version = ref('')

  async function load(): Promise<void> {
    version.value = (await fetchVersion()).version
    items.value = await listItems()
  }

  async function add(name: string): Promise<void> {
    await createItem(name)
    // 重新讀取,不只信 POST 的回應:回應正確而資料沒寫進去是最貴的一類缺陷。
    items.value = await listItems()
  }

  return { items, version, load, add }
})
