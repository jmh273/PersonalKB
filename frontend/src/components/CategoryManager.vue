<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { useLibraryStore } from '../stores/library'
import type { Category } from '../services/api'
import { deleteGraph, importGraph } from '../services/graph'
import type { GraphImportResult } from '../services/graph'
import ConfirmDialog from './ConfirmDialog.vue'

const store = useLibraryStore()
const newName = ref('')
const renamingId = ref<number | null>(null)
const renameDraft = ref('')
const pendingDelete = ref<Category | null>(null)

// 概念圖(knowledge-graph D8):按「匯入/重新匯入」→ 開檔案選擇 → 有圖時先確認再送。
const fileInput = ref<HTMLInputElement | null>(null)
const importTarget = ref<Category | null>(null)
const pendingReplace = ref<{ category: Category; file: File } | null>(null)
const pendingGraphDelete = ref<Category | null>(null)
const graphResults = ref<Record<number, GraphImportResult>>({})
const graphErrors = ref<Record<number, string>>({})

onMounted(() => {
  void store.load()
})

async function add(): Promise<void> {
  const name = newName.value.trim()
  if (!name) return
  const created = await store.addCategory(name)
  if (created) newName.value = ''
}

function startRename(category: Category): void {
  renamingId.value = category.id
  renameDraft.value = category.name
}

async function commitRename(): Promise<void> {
  const id = renamingId.value
  const name = renameDraft.value.trim()
  if (id === null || !name) return
  const done = await store.renameCategory(id, name)
  if (done) renamingId.value = null
}

function pickGraphFile(category: Category): void {
  importTarget.value = category
  fileInput.value?.click()
}

async function onGraphFile(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  const category = importTarget.value
  input.value = ''
  if (!file || !category) return
  if (category.has_graph) {
    pendingReplace.value = { category, file }
    return
  }
  await sendGraph(category, file, false)
}

async function confirmReplace(): Promise<void> {
  const pending = pendingReplace.value
  pendingReplace.value = null
  if (pending) await sendGraph(pending.category, pending.file, true)
}

async function sendGraph(category: Category, file: Blob, replace: boolean): Promise<void> {
  delete graphResults.value[category.id]
  delete graphErrors.value[category.id]
  try {
    graphResults.value[category.id] = await importGraph(category.id, file, replace)
  } catch (e) {
    graphErrors.value[category.id] = e instanceof Error ? e.message : String(e)
    return
  }
  await store.load()
}

async function confirmGraphDelete(): Promise<void> {
  const target = pendingGraphDelete.value
  pendingGraphDelete.value = null
  if (!target) return
  delete graphResults.value[target.id]
  delete graphErrors.value[target.id]
  try {
    await deleteGraph(target.id)
  } catch (e) {
    graphErrors.value[target.id] = e instanceof Error ? e.message : String(e)
    return
  }
  await store.load()
}

function hasUnmatched(result: GraphImportResult): boolean {
  const u = result.unmatched
  return u.concepts > 0 || u.relations > 0 || u.files.length > 0
}

async function confirmDelete(): Promise<void> {
  const target = pendingDelete.value
  pendingDelete.value = null
  if (!target) return
  await store.removeCategory(target.id)
}
</script>

<template>
  <div class="category-manager">
    <ul>
      <li
        v-for="category in store.categories"
        :key="category.id"
        :data-testid="`category-${category.id}`"
      >
        <template v-if="renamingId === category.id">
          <input
            v-model="renameDraft"
            data-testid="rename-input"
            @keydown.enter="commitRename"
            @keydown.esc="renamingId = null"
          />
          <button type="button" data-testid="rename-commit" @click="commitRename">確定</button>
        </template>
        <template v-else>
          <span class="name">{{ category.name }}</span>
          <span v-if="category.item_count > 0" class="count">{{ category.item_count }}</span>
          <button type="button" data-testid="rename-btn" @click="startRename(category)">改名</button>
          <button type="button" data-testid="delete-btn" @click="pendingDelete = category">刪除</button>
          <template v-if="category.has_graph">
            <RouterLink
              :to="{ path: `/categories/${category.id}/graph` }"
              class="button"
              :data-testid="`graph-open-${category.id}`"
              >概念圖</RouterLink
            >
            <button type="button" :data-testid="`graph-reimport-${category.id}`" @click="pickGraphFile(category)">
              重新匯入概念圖
            </button>
            <button type="button" :data-testid="`graph-delete-${category.id}`" @click="pendingGraphDelete = category">
              刪除概念圖
            </button>
          </template>
          <button v-else type="button" :data-testid="`graph-import-${category.id}`" @click="pickGraphFile(category)">
            匯入概念圖
          </button>
        </template>
        <p v-if="graphResults[category.id]" class="graph-note" :data-testid="`graph-result-${category.id}`">
          已匯入:{{ graphResults[category.id].concepts }} 個概念、{{ graphResults[category.id].relations }} 個關係、{{
            graphResults[category.id].groups
          }}
          個群組<template v-if="hasUnmatched(graphResults[category.id])"
            >。其中 {{ graphResults[category.id].unmatched.concepts }} 個概念、{{
              graphResults[category.id].unmatched.relations
            }}
            個關係的出處在這個分類找不到對應項目<template v-if="graphResults[category.id].unmatched.files.length > 0"
              >(來源:{{ graphResults[category.id].unmatched.files.join('、') }})</template
            ></template
          >
        </p>
        <p v-if="graphErrors[category.id]" class="graph-note error" :data-testid="`graph-error-${category.id}`">
          {{ graphErrors[category.id] }}
        </p>
      </li>
    </ul>
    <input
      ref="fileInput"
      type="file"
      accept=".json,application/json"
      hidden
      data-testid="graph-file-input"
      @change="onGraphFile"
    />
    <form class="add" @submit.prevent="add">
      <input v-model="newName" data-testid="new-category" placeholder="新分類" />
      <button type="submit" data-testid="add-category">新增</button>
    </form>
    <p v-if="store.error" class="error" data-testid="error">{{ store.error }}</p>
    <ConfirmDialog
      v-if="pendingDelete"
      :target="pendingDelete.name"
      confirm-label="刪除"
      @confirm="confirmDelete"
      @cancel="pendingDelete = null"
    />
    <ConfirmDialog
      v-if="pendingReplace"
      :target="`取代分類「${pendingReplace.category.name}」的概念圖?原本的概念圖會被覆蓋。`"
      confirm-label="取代"
      @confirm="confirmReplace"
      @cancel="pendingReplace = null"
    />
    <ConfirmDialog
      v-if="pendingGraphDelete"
      :target="`刪除分類「${pendingGraphDelete.name}」的概念圖?`"
      confirm-label="刪除"
      @confirm="confirmGraphDelete"
      @cancel="pendingGraphDelete = null"
    />
  </div>
</template>

<style scoped>
ul {
  list-style: none;
  margin: 0 0 0.75rem;
  padding: 0;
}
li {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  align-items: center;
  padding: 0.25rem 0;
  border-bottom: 1px solid var(--line);
}
.name {
  flex: 1;
}
.count {
  color: var(--muted);
}
.graph-note {
  flex-basis: 100%;
  margin: 0;
  font-size: 14px;
  color: var(--muted);
}
.graph-note.error {
  color: #b42318;
}
.add {
  display: flex;
  gap: 0.25rem;
  max-width: 24rem;
}
.add input {
  flex: 1;
  min-width: 0;
}
</style>
