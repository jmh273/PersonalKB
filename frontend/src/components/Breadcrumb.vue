<script setup lang="ts">
import { computed } from 'vue'
import { useLibraryStore } from '../stores/library'

// 子頁頂端的麵包屑「資料 › <子頁名>」;root="graphs" 時根為「概念圖」(概念圖區段,design D5)。只讀目前選取的分類,讓「資料」回到使用者剛才看的清單。
// categoryId(選用)優先於 store 的目前分類;concept-graph-section 之後概念圖頁改用 root="graphs",目前沒有頁面傳入它。
const props = defineProps<{ current: string; categoryId?: number; root?: 'library' | 'graphs' }>()

const store = useLibraryStore()
const libraryTo = computed(() => {
  const id = props.categoryId ?? store.currentCategoryId
  return id === null || id === undefined ? { path: '/' } : { path: '/', query: { category: String(id) } }
})
</script>

<template>
  <nav class="breadcrumb" aria-label="位置" data-testid="breadcrumb">
    <RouterLink v-if="root === 'graphs'" to="/graphs" data-testid="breadcrumb-graphs">概念圖</RouterLink>
    <RouterLink v-else :to="libraryTo" data-testid="breadcrumb-library">資料</RouterLink>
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
