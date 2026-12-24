<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import Breadcrumb from '../components/Breadcrumb.vue'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import SourcePicker from '../components/SourcePicker.vue'
import { useSourceUpdate } from '../composables/useSourceUpdate'
import { getItem } from '../services/api'
import { listComponents } from '../services/components'
import type { ComponentInfo } from '../services/components'
import { importDocuments, scanDocuments } from '../services/documents'
import type { DocImportResult, DocScanResult, DocSourceFile } from '../services/documents'
import { getLastDocumentPath, setLastDocumentPath } from '../services/prefs'
import { useLibraryStore } from '../stores/library'
import { beforeImportNotice, resultNotice } from '../utils/ocrNotice'

const store = useLibraryStore()
const route = useRoute()

function queryPath(): string | null {
  const raw = route.query.path
  const value = Array.isArray(raw) ? raw[0] : raw
  return value ? value : null
}

const fromQuery = queryPath()
const lastPath = ref(fromQuery ?? getLastDocumentPath())
const ocr = ref<ComponentInfo | null>(null)
let ocrRequest = 0
const scan = ref<DocScanResult | null>(null)
const selected = ref<Set<string>>(new Set())
const categoryId = ref<number | ''>('')
const results = ref<DocImportResult[]>([])
const localError = ref('')
const hint = ref('')
const busy = ref(false)
const picking = ref(false)
const updating = ref(false)
// 正在讀取新的來源;?path= 進來時從一開始就算,不留空窗
const reading = ref(fromQuery !== null)

const error = computed(() => localError.value || store.error)

onMounted(async () => {
  await store.loadCategories().catch((e: unknown) => {
    localError.value = e instanceof Error ? e.message : String(e)
  })
  // 從錄音匯入頁帶路徑進來:自動讀取一次
  if (fromQuery) await read([fromQuery])
})

// 清單裡有可匯入或可更新的 PDF、而元件不能用時,匯入前先說清楚
const ocrNotice = computed(() => {
  const hasPdf = scan.value?.files.some(
    (f) => f.doc_type === 'pdf' && (f.status === 'new' || f.status === 'source_updated'),
  )
  return hasPdf && ocr.value ? beforeImportNotice(ocr.value) : null
})

const resultRows = computed(() =>
  results.value.map((result) => ({
    ...result,
    recognition: result.needs_recognition ? resultNotice(result.needs_recognition) : null,
  })),
)

// 每次讀取來源都重問一次;讀不到就不顯示,也不報錯
async function loadOcr(): Promise<void> {
  const current = ++ocrRequest
  let found: ComponentInfo | null = null
  try {
    found = (await listComponents()).find((c) => c.id === 'ocr') ?? null
  } catch {
    // 只是少了一段說明
  }
  if (current === ocrRequest) ocr.value = found
}

async function runScan(paths: string[], preselect: boolean): Promise<boolean> {
  try {
    const result = await scanDocuments(paths)
    scan.value = result
    void loadOcr()
    localError.value = ''
    const importable = new Set(result.files.filter((f) => f.status === 'new').map((f) => f.name))
    if (preselect) {
      selected.value = new Set(result.preselect.filter((n) => importable.has(n)))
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

async function read(paths: string[]): Promise<void> {
  results.value = []
  hint.value = ''
  reading.value = true
  const ok = await runScan(paths, true).finally(() => (reading.value = false))
  // 讀取成功才記住:只指定一個就記它,多個檔案記它們的資料夾
  const current = scan.value
  if (!ok || !current) return
  const only = paths.length === 1 ? paths[0] : undefined
  const remembered = only === undefined ? current.source_dir : only.trim()
  setLastDocumentPath(remembered)
  lastPath.value = remembered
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
    // 用資料夾重讀,不用當初選的檔:其中一個被移走時整份清單才不會消失
    await runScan([current.source_dir], false)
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
    updating.value = true
    try {
      const updated = await store.updateItem(id, lost)
      if (updated && scan.value) await runScan([scan.value.source_dir], false)
    } finally {
      updating.value = false
    }
  },
  (message) => (localError.value = message),
)

// 換來源、匯入、更新都以重新讀取收尾:任何一件進行中就擋下另外兩件,免得後完成的蓋掉剛選的來源
const locked = computed(
  () =>
    picking.value ||
    reading.value ||
    busy.value ||
    updating.value ||
    checking.value !== null ||
    pendingUpdate.value !== null,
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
    <p class="page-desc" data-testid="page-desc">選擇檔案或資料夾,支援 PDF、Word、TXT、Markdown</p>
    <SourcePicker
      kind="documents"
      :last="lastPath"
      :source="scan?.source_dir ?? null"
      :disabled="locked"
      @pick="read"
      @waiting="picking = $event"
    />

    <p v-if="scan && scan.files.length === 0" class="empty-note" data-testid="empty-note">
      這個資料夾裡沒有可匯入的文件(不含子資料夾)
    </p>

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
            :disabled="locked"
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
        :disabled="locked || selected.size === 0 || store.categories.length === 0"
        @click="doImport"
      >
        {{ busy ? '匯入中…' : '匯入' }}
      </button>
    </div>
    <p v-if="ocrNotice" class="ocr-notice" data-testid="ocr-notice">
      {{ ocrNotice.text }}
      <RouterLink
        v-if="ocrNotice.link"
        :to="{ path: '/settings', query: { tab: 'components' } }"
        data-testid="ocr-notice-link"
        >{{ ocrNotice.link }}</RouterLink
      >
    </p>
    <p v-if="scan" class="category-note" data-testid="category-note">
      要新增分類請到<RouterLink
        :to="{ path: '/settings', query: { tab: 'categories' } }"
        data-testid="category-settings-link"
        >設定</RouterLink
      >
    </p>
    <p v-if="hint" class="error" data-testid="hint">{{ hint }}</p>

    <ul v-if="results.length" class="results">
      <li v-for="result in resultRows" :key="result.name" :data-testid="`result-${result.name}`">
        <span class="name">{{ result.name }}</span>
        <span v-if="result.error" class="error" data-testid="result-error">{{ result.error }}</span>
        <span v-if="result.warning" class="warning" data-testid="result-warning">{{
          result.warning
        }}</span>
        <template v-if="result.recognition">
          <span class="warning" data-testid="result-recognition">{{ result.recognition.text }}</span>
          <RouterLink
            v-if="result.recognition.link"
            :to="{ path: '/settings', query: { tab: 'components' } }"
            data-testid="result-recognition-link"
            >{{ result.recognition.link }}</RouterLink
          >
        </template>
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
.results li {
  flex-wrap: wrap;
}
.status,
.empty-note {
  color: var(--muted);
}
.ocr-notice {
  margin: 0.25rem 0 0;
  color: #9a6700;
}
.ocr-notice a,
.results a {
  color: var(--ink);
  text-decoration: underline;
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
