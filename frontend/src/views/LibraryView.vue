<script setup lang="ts">
import { onMounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import CategoryList from '../components/CategoryList.vue'
import ItemList from '../components/ItemList.vue'
import { useLibraryStore } from '../stores/library'

const store = useLibraryStore()
const route = useRoute()
const router = useRouter()

function categoryFromRoute(): number | null {
  const raw = route.query.category
  const value = Array.isArray(raw) ? raw[0] : raw
  if (value == null || value === '') return null
  const id = Number(value)
  return Number.isInteger(id) && id > 0 ? id : null
}

onMounted(async () => {
  store.currentCategoryId = categoryFromRoute()
  await store.load()
})

// ?category= 與選取同步(瀏覽器上一頁也會走這裡)
watch(
  () => route.query.category,
  () => {
    const id = categoryFromRoute()
    if (id !== store.currentCategoryId) void store.selectCategory(id)
  },
)

function select(id: number | null): void {
  void router.push(id === null ? { path: '/' } : { path: '/', query: { category: String(id) } })
}
</script>

<template>
  <div class="library">
    <aside>
      <CategoryList :selected-id="store.currentCategoryId" :show-error="false" @select="select" />
    </aside>
    <section>
      <div class="toolbar">
        <RouterLink to="/import" class="button" data-testid="import-link">匯入錄音</RouterLink>
      </div>
      <p v-if="store.error" class="error" data-testid="error">{{ store.error }}</p>
      <ItemList :items="store.items" />
    </section>
  </div>
</template>

<style scoped>
.library {
  display: grid;
  grid-template-columns: 15rem 1fr;
  gap: 1.5rem;
}
.toolbar {
  display: flex;
  justify-content: flex-end;
  margin-bottom: 0.5rem;
}
.button {
  padding: 0.3rem 0.8rem;
  border: 1px solid #8c959f;
  border-radius: 6px;
  color: inherit;
  text-decoration: none;
}
</style>
