<script setup lang="ts">
import { computed } from 'vue'
import { useLibraryStore } from '../stores/library'

// 子頁頂端的麵包屑「資料 › <子頁名>」。只讀目前選取的分類,讓「資料」回到使用者剛才看的清單。
// categoryId(選用)優先於 store 的目前分類:概念圖頁以它回到「該概念圖所屬分類」的清單。
const props = defineProps<{ current: string; categoryId?: number }>()

const store = useLibraryStore()
const libraryTo = computed(() => {
  const id = props.categoryId ?? store.currentCategoryId
  return id === null || id === undefined ? { path: '/' } : { path: '/', query: { category: String(id) } }
})
</script>

<template>
  <nav class="breadcrumb" aria-label="位置" data-testid="breadcrumb">
    <RouterLink :to="libraryTo" data-testid="breadcrumb-library">資料</RouterLink>
    <span class="sep" aria-hidden="true">›</span>
    <span aria-current="page" data-testid="breadcrumb-current">{{ current }}</span>
  </nav>
</template>

<style scoped>
.breadcrumb {
  margin-bottom: 0.25rem;
  font-size: 14px;
  color: var(--muted);
}
.breadcrumb a {
  color: var(--ink);
  text-decoration: underline;
}
.sep {
  margin: 0 0.4rem;
}
</style>
