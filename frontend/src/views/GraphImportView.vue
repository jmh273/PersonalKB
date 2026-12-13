<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import Breadcrumb from '../components/Breadcrumb.vue'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import { importGraph } from '../services/graph'
import type { GraphImportResult } from '../services/graph'
import { useLibraryStore } from '../stores/library'

// 匯入知識圖譜頁(concept-graph-section D6):選檔 → 選既有分類 → (已有圖時先確認取代)→ 結果。
const store = useLibraryStore()
const route = useRoute()

const file = ref<File | null>(null)
const categoryId = ref<number | ''>('')
const busy = ref(false)
const error = ref('')
const pendingReplace = ref(false)
const result = ref<{ categoryId: number; categoryName: string; data: GraphImportResult } | null>(null)

function queryCategory(): number | null {
  const raw = route.query.category
  const value = Array.isArray(raw) ? raw[0] : raw
  if (value == null || value === '') return null
  const id = Number(value)
  return Number.isInteger(id) && id > 0 ? id : null
}

onMounted(async () => {
  try {
    await store.loadCategories()
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  }
  const wanted = queryCategory()
  if (wanted !== null && store.categories.some((c) => c.id === wanted)) categoryId.value = wanted
})

const selected = computed(() => store.categories.find((c) => c.id === categoryId.value) ?? null)
const canImport = computed(
  () => !busy.value && file.value !== null && selected.value !== null && store.categories.length > 0,
)

function onFile(event: Event): void {
  file.value = (event.target as HTMLInputElement).files?.[0] ?? null
}

function start(): void {
  if (!canImport.value || !selected.value) return
  if (selected.value.has_graph) {
    pendingReplace.value = true
    return
  }
  void send(false)
}

function confirmReplace(): void {
  pendingReplace.value = false
  void send(true)
}

async function send(replace: boolean): Promise<void> {
  const category = selected.value
  const picked = file.value
  if (!category || !picked) return
  busy.value = true
  error.value = ''
  result.value = null
  try {
    const data = await importGraph(category.id, picked, replace)
    result.value = { categoryId: category.id, categoryName: category.name, data }
    await store.loadCategories().catch(() => undefined)
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  } finally {
    busy.value = false
  }
}

function hasUnmatched(r: GraphImportResult): boolean {
  const u = r.unmatched
  return u.concepts > 0 || u.relations > 0 || u.files.length > 0
}
</script>

<template>
  <div class="import">
    <Breadcrumb current="匯入知識圖譜" />
    <h1 data-testid="page-title">匯入知識圖譜</h1>
    <p class="page-desc" data-testid="page-desc">
      選擇概念圖檔(.json)並指定分類;每個分類一張概念圖,再次匯入會取代原本的
    </p>

    <div class="pick">
      <input
        type="file"
        accept=".json,application/json"
        data-testid="graph-file-input"
        @change="onFile"
      />
    </div>

    <div class="target">
      <select v-model="categoryId" data-testid="category-select" :disabled="store.categories.length === 0">
        <option value="">分類</option>
        <option v-for="category in store.categories" :key="category.id" :value="category.id">
          {{ category.has_graph ? `${category.name}(已有概念圖)` : category.name }}
        </option>
      </select>
      <button type="button" class="primary" data-testid="import-btn" :disabled="!canImport" @click="start">
        {{ busy ? '匯入中…' : '匯入' }}
      </button>
    </div>
    <p class="category-note" data-testid="category-note">
      要新增分類請到<RouterLink :to="{ path: '/settings', query: { tab: 'categories' } }" data-testid="category-settings-link"
        >設定</RouterLink
      >
    </p>

    <p v-if="result" class="result" data-testid="graph-result">
      已匯入到「{{ result.categoryName }}」:{{ result.data.concepts }} 個概念、{{ result.data.relations }} 個關係、{{
        result.data.groups
      }}
      個群組<template v-if="hasUnmatched(result.data)"
        >。其中 {{ result.data.unmatched.concepts }} 個概念、{{ result.data.unmatched.relations }}
        個關係的出處在這個分類找不到對應項目<template v-if="result.data.unmatched.files.length > 0"
          >(來源:{{ result.data.unmatched.files.join('、') }})</template
        ></template
      >
      <RouterLink :to="`/graphs/${result.categoryId}`" data-testid="graph-view-link">檢視概念圖</RouterLink>
    </p>
    <p v-if="error" class="error" data-testid="error">{{ error }}</p>

    <ConfirmDialog
      v-if="pendingReplace && selected"
      :target="`取代分類「${selected.name}」的概念圖?原本的概念圖會被覆蓋。`"
      confirm-label="取代"
      @confirm="confirmReplace"
      @cancel="pendingReplace = false"
    />
  </div>
</template>

<style scoped>
.pick {
  margin-bottom: 0.75rem;
}
.target {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  align-items: center;
}
.category-note {
  margin: 0.25rem 0 0;
  font-size: 13px;
  color: var(--muted);
}
.category-note a {
  color: var(--ink);
  text-decoration: underline;
}
.result {
  margin: 0.75rem 0 0;
}
.result a {
  margin-left: 0.5rem;
  color: var(--ink);
  text-decoration: underline;
}
</style>
