<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import Breadcrumb from '../components/Breadcrumb.vue'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import { importGroups, scanSource } from '../services/api'
import type { ImportResult, ScanResult, SourceGroup } from '../services/api'
import { getLastSourcePath, setLastSourcePath } from '../services/prefs'
import { useLibraryStore } from '../stores/library'

// 與後端 source_scan.REASON_NO_MP3 同字串:只有潤稿 TXT、沒有 MP3 的組(has_polished_txt)可改走文件匯入
const NO_MP3_REASON = '沒有 MP3'

const store = useLibraryStore()

const path = ref(getLastSourcePath())
const scan = ref<ScanResult | null>(null)
const selected = ref<Set<string>>(new Set())
const categoryId = ref<number | ''>('')
const results = ref<ImportResult[]>([])
const localError = ref('')
const hint = ref('')
const pendingUpdate = ref<SourceGroup | null>(null)
const busy = ref(false)

const error = computed(() => localError.value || store.error)

onMounted(async () => {
  await store.loadCategories().catch((e: unknown) => {
    localError.value = e instanceof Error ? e.message : String(e)
  })
})

async function runScan(preselect: boolean): Promise<boolean> {
  try {
    const result = await scanSource(path.value)
    scan.value = result
    localError.value = ''
    const importable = new Set(
      result.groups.filter((g) => g.status === 'new').map((g) => g.prefix),
    )
    if (preselect) {
      selected.value = new Set(
        result.preselect !== null && importable.has(result.preselect) ? [result.preselect] : [],
      )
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

async function read(): Promise<void> {
  results.value = []
  hint.value = ''
  const ok = await runScan(true)
  // 讀取成功才記住路徑
  if (ok) setLastSourcePath(path.value.trim())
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
    await runScan(false)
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
  const updated = await store.updateItem(group.item_id)
  if (updated) await runScan(false)
}
</script>

<template>
  <div class="import">
    <Breadcrumb current="匯入錄音" />
    <h1 data-testid="page-title">匯入錄音</h1>
    <p class="page-desc" data-testid="page-desc">貼上錄音資料夾或其中一個檔案的路徑,匯入 MP3 與潤稿文字(SRT 字幕可有可無)</p>
    <form class="path" @submit.prevent="read">
      <input v-model="path" data-testid="path-input" size="60" />
      <button type="submit" data-testid="read-btn">讀取</button>
    </form>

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
          <button type="button" data-testid="group-update" @click="pendingUpdate = group">更新</button>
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
        :disabled="busy || selected.size === 0 || store.categories.length === 0"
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
.status {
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
