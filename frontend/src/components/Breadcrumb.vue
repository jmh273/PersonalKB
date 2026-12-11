<script setup lang="ts">
import { computed } from 'vue'
import { useLibraryStore } from '../stores/library'

// 子頁頂端的麵包屑「資料 › <子頁名>」。只讀目前選取的分類,讓「資料」回到使用者剛才看的清單。
defineProps<{ current: string }>()

const store = useLibraryStore()
const libraryTo = computed(() =>
  store.currentCategoryId === null
    ? { path: '/' }
    : { path: '/', query: { category: String(store.currentCategoryId) } },
)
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
