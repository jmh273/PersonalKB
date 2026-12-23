<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import Breadcrumb from '../components/Breadcrumb.vue'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import { useSourceUpdate } from '../composables/useSourceUpdate'
import { getItem } from '../services/api'
import { importDocuments, scanDocuments } from '../services/documents'
import type { DocImportResult, DocScanResult, DocSourceFile } from '../services/documents'
import { getLastDocumentPath, setLastDocumentPath } from '../services/prefs'
import { useLibraryStore } from '../stores/library'

const store = useLibraryStore()
const route = useRoute()

function queryPath(): string | null {
  const raw = route.query.path
  const value = Array.isArray(raw) ? raw[0] : raw
  return value ? value : null
}

const fromQuery = queryPath()
const path = ref(fromQuery ?? getLastDocumentPath())
const scan = ref<DocScanResult | null>(null)
const selected = ref<Set<string>>(new Set())
const categoryId = ref<number | ''>('')
const results = ref<DocImportResult[]>([])
const localError = ref('')
const hint = ref('')
const busy = ref(false)

const error = computed(() => localError.value || store.error)

onMounted(async () => {
  await store.loadCategories().catch((e: unknown) => {
    localError.value = e instanceof Error ? e.message : String(e)
  })
  // 從錄音匯入頁帶路徑進來:自動讀取一次
  if (fromQuery) await read()
})

async function runScan(preselect: boolean): Promise<boolean> {
  try {
    const result = await scanDocuments(path.value)
    scan.value = result
    localError.value = ''
    const importable = new Set(result.files.filter((f) => f.status === 'new').map((f) => f.name))
    if (preselect) {
      selected.value = new Set(
        result.preselect !== null && importable.has(result.preselect) ? [result.preselect] : [],
      )
    } else {
      // 重新讀取後只保留仍可匯入的勾選
      selected.value = new Set([...selected.value].filter((n) => importable.has(n)))
    }
    return true
  } catch (e) {
    scan.value = null
    selected.value = new Set()
    localError.value = e instanceof Error ? e.message : String(e)
    return false
  }
}

async function read(): Promise<void> {
  results.value = []
  hint.value = ''
  const ok = await runScan(true)
  // 讀取成功才記住路徑
  if (ok) setLastDocumentPath(path.value.trim())
}

function toggle(name: string, checked: boolean): void {
  const next = new Set(selected.value)
  if (checked) next.add(name)
  else next.delete(name)
  selected.value = next
}

async function doImport(): Promise<void> {
  hint.value = ''
  const current = scan.value
  if (!current || selected.value.size === 0) return
  const targetId: number | null = categoryId.value === '' ? null : categoryId.value
  if (targetId === null) {
    hint.value = '請選擇分類'
    return
  }
  busy.value = true
  try {
    results.value = await importDocuments(current.source_dir, [...selected.value], targetId)
    localError.value = ''
    await store.loadCategories()
    await runScan(false)
  } catch (e) {
    localError.value = e instanceof Error ? e.message : String(e)
  } finally {
    busy.value = false
  }
}

const {
  pending: pendingUpdate,
  checking,
  ask,
  confirm: confirmUpdate,
  cancel: cancelUpdate,
} = useSourceUpdate(
  async (id, lost) => {
    const updated = await store.updateItem(id, lost)
    if (updated) await runScan(false)
  },
  (message) => (localError.value = message),
)

function askUpdate(file: DocSourceFile): void {
  const id = file.item_id
  if (id === null) return
  // 掃描結果沒有 edited_pages,按下當時再問
  void ask(id, file.name, async () => (await getItem(id)).edited_pages)
}
</script>

<template>
  <div class="import">
    <Breadcrumb current="匯入文件" />
    <h1 data-testid="page-title">匯入文件</h1>
    <p class="page-desc" data-testid="page-desc">貼上檔案或資料夾路徑,支援 PDF、Word、TXT、Markdown</p>
    <form class="path" @submit.prevent="read">
      <input v-model="path" data-testid="path-input" size="60" />
      <button type="submit" data-testid="read-btn">讀取</button>
    </form>

    <ul v-if="scan" class="files">
      <li v-for="file in scan.files" :key="file.name" :data-testid="`file-${file.name}`">
        <input
          type="checkbox"
          data-testid="file-check"
          :checked="selected.has(file.name)"
          :disabled="file.status !== 'new'"
          @change="toggle(file.name, ($event.target as HTMLInputElement).checked)"
        />
        <span class="name">{{ file.name }}</span>
        <span v-if="file.status === 'imported'" class="status" data-testid="status">已匯入</span>
        <template v-else-if="file.status === 'source_updated'">
          <span class="status" data-testid="status">來源已更新</span>
          <button
            type="button"
            data-testid="file-update"
            :disabled="checking === file.item_id"
            @click="askUpdate(file)"
          >
            {{ checking === file.item_id ? '比對中…' : '更新' }}
          </button>
        </template>
        <span v-else-if="file.status === 'unavailable'" class="status" data-testid="status">{{
          file.reason
        }}</span>
      </li>
    </ul>

    <div v-if="scan" class="target">
      <select v-model="categoryId" data-testid="category-select">
        <option value="">分類</option>
        <option v-for="category in store.categories" :key="category.id" :value="category.id">
          {{ category.name }}
        </option>
      </select>
      <button
        type="button"
        class="primary"
        data-testid="import-btn"
        :disabled="busy || selected.size === 0 || store.categories.length === 0"
        @click="doImport"
      >
        {{ busy ? '匯入中…' : '匯入' }}
      </button>
    </div>
    <p v-if="scan" class="category-note" data-testid="category-note">
      要新增分類請到<RouterLink
        :to="{ path: '/settings', query: { tab: 'categories' } }"
        data-testid="category-settings-link"
        >設定</RouterLink
      >
    </p>
    <p v-if="hint" class="error" data-testid="hint">{{ hint }}</p>

    <ul v-if="results.length" class="results">
      <li v-for="result in results" :key="result.name" :data-testid="`result-${result.name}`">
        <span class="name">{{ result.name }}</span>
        <span v-if="result.error" class="error" data-testid="result-error">{{ result.error }}</span>
        <span v-if="result.warning" class="warning" data-testid="result-warning">{{
          result.warning
        }}</span>
      </li>
    </ul>

    <p v-if="error" class="error" data-testid="error">{{ error }}</p>

    <ConfirmDialog
      v-if="pendingUpdate"
      :target="pendingUpdate.target"
      confirm-label="更新"
      @confirm="confirmUpdate"
      @cancel="cancelUpdate"
    />
  </div>
</template>

<style scoped>
.path {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin-bottom: 1rem;
}
.path input {
  flex: 1 1 auto;
  min-width: 0;
  max-width: 40rem;
}
.files,
.results {
  list-style: none;
  padding: 0;
  margin: 0 0 1rem;
}
.files li,
.results li {
  display: flex;
  gap: 0.6rem;
  align-items: center;
  padding: 0.25rem 0;
}
.status {
  color: var(--muted);
}
.warning {
  color: #9a6700;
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
</style>
