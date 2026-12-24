<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import Breadcrumb from '../components/Breadcrumb.vue'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import SourcePicker from '../components/SourcePicker.vue'
import { importGroups, scanSource } from '../services/api'
import type { ImportResult, ScanResult, SourceGroup } from '../services/api'
import { getLastSourcePath, setLastSourcePath } from '../services/prefs'
import { useLibraryStore } from '../stores/library'

// 與後端 source_scan.REASON_NO_MP3 同字串:只有潤稿 TXT、沒有 MP3 的組(has_polished_txt)可改走文件匯入
const NO_MP3_REASON = '沒有 MP3'

const store = useLibraryStore()

const lastPath = ref(getLastSourcePath())
const scan = ref<ScanResult | null>(null)
const selected = ref<Set<string>>(new Set())
const categoryId = ref<number | ''>('')
const results = ref<ImportResult[]>([])
const localError = ref('')
const hint = ref('')
const pendingUpdate = ref<SourceGroup | null>(null)
const busy = ref(false)
const picking = ref(false)
const updating = ref(false)
// 正在讀取新的來源
const reading = ref(false)

// 換來源、匯入、更新都以重新讀取收尾:任何一件進行中就擋下另外兩件,免得後完成的蓋掉剛選的來源
const locked = computed(
  () =>
    picking.value || reading.value || busy.value || updating.value || pendingUpdate.value !== null,
)

const error = computed(() => localError.value || store.error)

onMounted(async () => {
  await store.loadCategories().catch((e: unknown) => {
    localError.value = e instanceof Error ? e.message : String(e)
  })
})

async function runScan(paths: string[], preselect: boolean): Promise<boolean> {
  try {
    const result = await scanSource(paths)
    scan.value = result
    localError.value = ''
    const importable = new Set(
      result.groups.filter((g) => g.status === 'new').map((g) => g.prefix),
    )
    if (preselect) {
      selected.value = new Set(result.preselect.filter((p) => importable.has(p)))
    } else {
      // 重新讀取後只保留仍可匯入的勾選
      selected.value = new Set([...selected.value].filter((p) => importable.has(p)))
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
  setLastSourcePath(remembered)
  lastPath.value = remembered
}

function toggle(prefix: string, checked: boolean): void {
  const next = new Set(selected.value)
  if (checked) next.add(prefix)
  else next.delete(prefix)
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
    results.value = await importGroups(current.source_dir, [...selected.value], targetId)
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

async function confirmUpdate(): Promise<void> {
  const group = pendingUpdate.value
  pendingUpdate.value = null
  if (!group || group.item_id === null) return
  updating.value = true
  try {
    const updated = await store.updateItem(group.item_id)
    if (updated && scan.value) await runScan([scan.value.source_dir], false)
  } finally {
    updating.value = false
  }
}
</script>

<template>
  <div class="import">
    <Breadcrumb current="匯入錄音" />
    <h1 data-testid="page-title">匯入錄音</h1>
    <p class="page-desc" data-testid="page-desc">選擇錄音資料夾或其中的檔案,匯入 MP3 與潤稿文字(SRT 字幕可有可無)</p>
    <SourcePicker
      kind="recordings"
      :last="lastPath"
      :source="scan?.source_dir ?? null"
      :disabled="locked"
      @pick="read"
      @waiting="picking = $event"
    />

    <p v-if="scan && scan.groups.length === 0" class="empty-note" data-testid="empty-note">
      這個資料夾裡沒有錄音(不含子資料夾)
    </p>

    <ul v-if="scan" class="groups">
      <li v-for="group in scan.groups" :key="group.prefix" :data-testid="`group-${group.prefix}`">
        <input
          type="checkbox"
          data-testid="group-check"
          :checked="selected.has(group.prefix)"
          :disabled="group.status !== 'new'"
          @change="toggle(group.prefix, ($event.target as HTMLInputElement).checked)"
        />
        <span class="prefix">{{ group.prefix }}</span>
        <span v-if="group.status === 'imported'" class="status" data-testid="status">已匯入</span>
        <template v-else-if="group.status === 'source_updated'">
          <span class="status" data-testid="status">來源已更新</span>
          <button
            type="button"
            data-testid="group-update"
            :disabled="locked"
            @click="pendingUpdate = group"
          >
            更新
          </button>
        </template>
        <template v-else-if="group.status === 'unavailable'">
          <span class="status" data-testid="status">{{ group.reason }}</span>
          <RouterLink
            v-if="group.reason === NO_MP3_REASON && group.has_polished_txt && scan"
            :to="{ path: '/import/documents', query: { path: `${scan.source_dir}\\${group.prefix}.polished.txt` } }"
            data-testid="to-documents"
            >改用文件匯入</RouterLink
          >
        </template>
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
        匯入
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
      <li v-for="result in results" :key="result.prefix" :data-testid="`result-${result.prefix}`">
        <span class="prefix">{{ result.prefix }}</span>
        <span v-if="!result.error && result.title && result.title !== result.prefix" data-testid="result-title">{{
          result.title
        }}</span>
        <span v-if="result.error" class="error" data-testid="result-error">{{ result.error }}</span>
      </li>
    </ul>

    <p v-if="error" class="error" data-testid="error">{{ error }}</p>

    <ConfirmDialog
      v-if="pendingUpdate"
      :target="pendingUpdate.prefix"
      confirm-label="更新"
      @confirm="confirmUpdate"
      @cancel="pendingUpdate = null"
    />
  </div>
</template>

<style scoped>
.groups,
.results {
  list-style: none;
  padding: 0;
  margin: 0 0 1rem;
}
.groups li,
.results li {
  display: flex;
  gap: 0.6rem;
  align-items: center;
  padding: 0.25rem 0;
}
.status,
.empty-note {
  color: var(--muted);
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
