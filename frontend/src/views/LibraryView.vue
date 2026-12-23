<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import CategoryList from '../components/CategoryList.vue'
import ItemList from '../components/ItemList.vue'
import { useRecognitionStatus } from '../composables/useRecognitionStatus'
import { getIndexStatus, type IndexStatus } from '../services/indexing'
import { useLibraryStore } from '../stores/library'

const POLL_MS = 2000

const store = useLibraryStore()
const route = useRoute()
const router = useRouter()

const indexStatus = ref<IndexStatus | null>(null)
const indexError = ref('')
const indexStates = computed(() => {
  const map: Record<number, { state: IndexStatus['items'][number]['state']; reason: string | null }> = {}
  for (const entry of indexStatus.value?.items ?? []) {
    map[entry.item_id] = { state: entry.state, reason: entry.reason }
  }
  return map
})
let timer: ReturnType<typeof setTimeout> | null = null

// 有工作在跑時每 2 秒重讀一次;沒有就不輪詢。
async function refreshIndex(): Promise<void> {
  if (timer !== null) clearTimeout(timer)
  timer = null
  try {
    indexStatus.value = await getIndexStatus()
    indexError.value = ''
  } catch (e) {
    indexError.value = e instanceof Error ? e.message : String(e)
    return
  }
  if (indexStatus.value.job.running) timer = setTimeout(() => void refreshIndex(), POLL_MS)
}

onBeforeUnmount(() => {
  if (timer !== null) clearTimeout(timer)
})

// 辨識結束的那一次重讀索引狀態,才接得上後面的「索引中」
const {
  items: recognition,
  error: recognitionError,
  refresh: refreshRecognition,
} = useRecognitionStatus(() => void refreshIndex())

async function refreshStatuses(): Promise<void> {
  await Promise.all([refreshIndex(), refreshRecognition()])
}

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
  await refreshStatuses()
})

// ?category= 與選取同步(瀏覽器上一頁也會走這裡)
watch(
  () => route.query.category,
  () => {
    const id = categoryFromRoute()
    if (id !== store.currentCategoryId) void store.selectCategory(id)
  },
)

// 清單標題:選「全部」為「全部」;找不到該分類(尚未載入或已刪除)為「資料」
const heading = computed(() => {
  if (store.currentCategoryId === null) return '全部'
  return store.categories.find((c) => c.id === store.currentCategoryId)?.name ?? '資料'
})

// 目前選的分類有概念圖時,清單標題列多一個「概念圖」入口;選「全部」時沒有
const graphCategoryId = computed(() => {
  const category = store.categories.find((c) => c.id === store.currentCategoryId)
  return category?.has_graph ? category.id : null
})

function select(id: number | null): void {
  void router.push(id === null ? { path: '/' } : { path: '/', query: { category: String(id) } })
}
</script>

<template>
  <div class="library">
    <aside>
      <CategoryList :selected-id="store.currentCategoryId" @select="select" />
      <RouterLink
        :to="{ path: '/settings', query: { tab: 'categories' } }"
        class="manage-link"
        data-testid="manage-categories-link"
        >管理分類</RouterLink
      >
    </aside>
    <section>
      <div class="list-head">
        <h1 data-testid="list-heading">{{ heading }}</h1>
        <span class="count" data-testid="list-count">{{ store.items.length }} 筆</span>
        <RouterLink to="/import" class="button import-first" data-testid="import-link">匯入錄音</RouterLink>
        <RouterLink to="/import/documents" class="button" data-testid="import-documents-link"
          >匯入文件</RouterLink
        >
        <RouterLink
          :to="
            store.currentCategoryId === null
              ? { path: '/import/graph' }
              : { path: '/import/graph', query: { category: String(store.currentCategoryId) } }
          "
          class="button"
          data-testid="import-graph-link"
          >匯入知識圖譜</RouterLink
        >
        <RouterLink
          v-if="graphCategoryId !== null"
          :to="{ path: `/graphs/${graphCategoryId}` }"
          class="button"
          data-testid="concept-graph-link"
          >概念圖</RouterLink
        >
      </div>
      <p v-if="store.error" class="error" data-testid="error">{{ store.error }}</p>
      <p v-if="indexError" class="error" data-testid="index-error">{{ indexError }}</p>
      <p v-if="recognitionError" class="error" data-testid="recognition-error">
        {{ recognitionError }}
      </p>
      <ItemList
        :items="store.items"
        :index-states="indexStates"
        :recognition="recognition"
        @changed="refreshStatuses"
      />
    </section>
  </div>
</template>

<style scoped>
.library {
  display: grid;
  grid-template-columns: 15rem 1fr;
  gap: 1.5rem;
}
@media (max-width: 40rem) {
  .library {
    grid-template-columns: 1fr;
  }
}
/* 匯入入口緊接在標題與筆數之後,不推到最右端 */
.list-head {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  column-gap: 0.75rem;
  row-gap: 0.5rem;
  margin-bottom: 0.75rem;
}
.list-head h1 {
  margin: 0;
}
.count {
  color: var(--muted);
}
.manage-link {
  display: inline-block;
  margin-top: 0.5rem;
  color: var(--muted);
  font-size: 14px;
  text-decoration: underline;
}
.import-first {
  margin-left: 0.75rem;
}
</style>
