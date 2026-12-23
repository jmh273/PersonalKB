<script setup lang="ts">
import Breadcrumb from '../components/Breadcrumb.vue'
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import PageEditor from '../components/PageEditor.vue'
import RecognitionStatus from '../components/RecognitionStatus.vue'
import { useRecognitionStatus } from '../composables/useRecognitionStatus'
import { getItem } from '../services/api'
import type { Item } from '../services/api'
import { getDocument, originalUrl } from '../services/documents'
import type { DocLine, DocPageNote, DocumentRead } from '../services/documents'
import { getLinkedRecordings } from '../services/pageLinks'
import { recognizeDocument } from '../services/recognition'
import { useLibraryStore } from '../stores/library'
import { parseLineRange } from '../utils/lineRange'
import { deleteTargetOf } from '../utils/pageLinks'

const route = useRoute()
const router = useRouter()
const store = useLibraryStore()

const itemId = computed(() => Number(route.params.id))
const item = ref<Item | null>(null)
const doc = ref<DocumentRead | null>(null)
const loadError = ref('')
const root = ref<HTMLElement | null>(null)
const menuOpen = ref(false)
// 刪除確認的內容;空字串 = 沒在確認
const deleteTarget = ref('')
const confirmingRecognize = ref(false)
const actionError = ref('')
const editor = ref<InstanceType<typeof PageEditor> | null>(null)

function queryValue(key: 'from' | 'to'): string | undefined {
  const raw = route.query[key]
  const value = Array.isArray(raw) ? raw[0] : raw
  return value ?? undefined
}

// 不合法或缺少 → null:不反白、停在頂端、不顯示錯誤
const range = computed(() =>
  doc.value ? parseLineRange(queryValue('from'), queryValue('to'), doc.value.lines.length) : null,
)

function highlighted(no: number): boolean {
  const r = range.value
  return r !== null && no >= r.from && no <= r.to
}

function noteText(note: DocPageNote): string {
  if (note.state === 'pending') return '等待辨識'
  if (note.state === 'no_text') return '沒有文字'
  return note.reason ? `辨識失敗:${note.reason}` : '辨識失敗'
}

type Block = { key: string; page: number; note: string } | { key: string; line: DocLine }

// 分隔:第 2 頁起每頁的第一行之前;還沒有文字的頁(含第 1 頁)也標頁碼並說明
const blocks = computed<Block[]>(() => {
  const notes = new Map((doc.value?.pages ?? []).map((n) => [n.page, noteText(n)]))
  const unshown = [...notes.keys()].sort((a, b) => a - b)
  const out: Block[] = []
  const mark = (page: number) =>
    out.push({ key: `page-${page}`, page, note: notes.get(page) ?? '' })
  let prev: number | null = null
  for (const line of doc.value?.lines ?? []) {
    const page = line.page
    if (page !== null && page !== prev) {
      while (unshown.length && unshown[0]! < page) mark(unshown.shift()!)
      if (unshown[0] === page) unshown.shift()
      if (page > 1 || notes.has(page)) mark(page)
    }
    out.push({ key: `line-${line.no}`, line })
    prev = page
  }
  unshown.forEach(mark)
  return out
})

const isPdf = computed(() => doc.value?.doc_type === 'pdf')

// ?edit=<頁>:PDF 才有修正畫面
const editPage = computed(() => {
  const raw = route.query.edit
  const page = Number(Array.isArray(raw) ? raw[0] : raw)
  return isPdf.value && Number.isInteger(page) && page > 0 ? page : null
})

const {
  status: recognitionStatus,
  items: recognition,
  error: recognitionError,
  refresh: refreshRecognition,
} = useRecognitionStatus((finished) => {
  if (finished.includes(itemId.value)) void reloadDocument()
})
const componentReady = computed(() => recognitionStatus.value?.component_ready === true)
const entry = computed(() => recognition.value[itemId.value])

let documentToken = 0
async function reloadDocument(): Promise<void> {
  const mine = ++documentToken
  try {
    const next = await getDocument(itemId.value)
    if (mine === documentToken) doc.value = next
  } catch (e) {
    actionError.value = e instanceof Error ? e.message : String(e)
  }
}

function goPage(page: number): void {
  void router.push({ query: { ...route.query, edit: String(page) } })
}

function leaveEditor(): void {
  const query = { ...route.query }
  delete query.edit
  void router.push({ query })
}

function openEditor(): void {
  menuOpen.value = false
  goPage(1)
}

// 從修正畫面回來:重讀內容,捲到剛才那一頁
watch(editPage, async (page, previous) => {
  if (page !== null || previous === null || route.name !== 'document') return
  await reloadDocument()
  await nextTick()
  root.value?.querySelector(`[data-page="${previous}"]`)?.scrollIntoView({ block: 'start' })
})

function askRecognize(): void {
  menuOpen.value = false
  confirmingRecognize.value = true
}

async function confirmRecognize(): Promise<void> {
  confirmingRecognize.value = false
  actionError.value = ''
  try {
    await recognizeDocument(itemId.value, 'all')
  } catch (e) {
    actionError.value = e instanceof Error ? e.message : String(e)
    return
  }
  await Promise.all([refreshRecognition(), reloadDocument(), editor.value?.reload()])
}

async function load(): Promise<void> {
  loadError.value = ''
  try {
    const loaded = await getItem(itemId.value)
    if (loaded.kind === 'recording') {
      await router.replace(`/items/${loaded.id}/play`)
      return
    }
    item.value = loaded
    doc.value = await getDocument(itemId.value)
  } catch (e) {
    loadError.value = e instanceof Error ? e.message : String(e)
    return
  }
  if (isPdf.value) void refreshRecognition()
  await nextTick()
  const r = range.value
  if (r) {
    root.value
      ?.querySelector(`[data-line="${r.from}"]`)
      ?.scrollIntoView({ block: 'start' })
  }
}

onMounted(async () => {
  await Promise.all([load(), store.loadCategories().catch(() => undefined)])
})

async function changeCategory(event: Event): Promise<void> {
  const categoryId = Number((event.target as HTMLSelectElement).value)
  if (!item.value || !Number.isInteger(categoryId) || categoryId === item.value.category_id) return
  const moved = await store.moveItem(item.value.id, categoryId)
  if (moved) item.value = moved
  menuOpen.value = false
}

async function askDelete(): Promise<void> {
  menuOpen.value = false
  const current = item.value
  if (!current) return
  let linkedRecordings = 0
  if (current.doc_type === 'pdf') {
    // 查不到就不開確認
    try {
      linkedRecordings = (await getLinkedRecordings(current.id)).count
    } catch (e) {
      actionError.value = e instanceof Error ? e.message : String(e)
      return
    }
  }
  deleteTarget.value = deleteTargetOf(current.title, linkedRecordings)
}

async function confirmDelete(): Promise<void> {
  deleteTarget.value = ''
  if (!item.value) return
  const deleted = await store.removeItem(item.value.id)
  if (!deleted) return
  editor.value?.discard()
  await router.push('/')
}

const error = computed(
  () => loadError.value || actionError.value || store.error || recognitionError.value,
)
</script>

<template>
  <div ref="root" class="document">
    <Breadcrumb current="檢視文件" />
    <p v-if="error" class="error" data-testid="error">{{ error }}</p>
    <template v-if="item">
      <header class="head">
        <h1 data-testid="title">{{ item.title }}</h1>
        <span class="menu">
          <button type="button" data-testid="title-menu" @click="menuOpen = !menuOpen">&#8943;</button>
          <div v-if="menuOpen" class="menu-body">
            <select data-testid="category-select" :value="item.category_id" @change="changeCategory">
              <option v-for="category in store.categories" :key="category.id" :value="category.id">
                {{ category.name }}
              </option>
            </select>
            <template v-if="isPdf">
              <button type="button" data-testid="edit-text-btn" @click="openEditor">修正文字</button>
              <button
                type="button"
                data-testid="rerecognize-btn"
                :disabled="!componentReady"
                @click="askRecognize"
              >
                重新辨識
              </button>
            </template>
            <button type="button" data-testid="delete-btn" @click="askDelete">
              刪除
            </button>
          </div>
        </span>
        <a
          v-if="isPdf"
          :href="originalUrl(item.id)"
          target="_blank"
          rel="noopener"
          data-testid="open-original"
          >開啟原檔</a
        >
        <RecognitionStatus v-if="entry" :entry="entry" />
      </header>

      <PageEditor
        v-if="doc && editPage !== null"
        ref="editor"
        :item-id="item.id"
        :page="editPage"
        :page-count="doc.page_count"
        :component-ready="componentReady"
        :item-state="entry?.state"
        @go="goPage"
        @done="leaveEditor"
        @changed="refreshRecognition"
      />
      <div v-else-if="doc" class="lines">
        <template v-for="block in blocks" :key="block.key">
          <div
            v-if="!('line' in block)"
            class="page-break"
            :data-page="block.page"
            data-testid="page-break"
          >
            第 {{ block.page }} 頁<span v-if="block.note" data-testid="page-note">{{
              ` ${block.note}`
            }}</span>
          </div>
          <div
            v-else
            class="line"
            :class="{
              heading: block.line.heading_level !== null,
              hl: highlighted(block.line.no),
            }"
            :data-line="block.line.no"
            :data-page="block.line.page"
            data-testid="line"
          >{{ block.line.text }}</div>
        </template>
      </div>

      <ConfirmDialog
        v-if="confirmingRecognize"
        :target="item.title"
        confirm-label="重新辨識"
        @confirm="confirmRecognize"
        @cancel="confirmingRecognize = false"
      />
      <ConfirmDialog
        v-if="deleteTarget"
        :target="deleteTarget"
        confirm-label="刪除"
        @confirm="confirmDelete"
        @cancel="deleteTarget = ''"
      />
    </template>
  </div>
</template>

<style scoped>
.head {
  display: flex;
  gap: 0.75rem;
  align-items: center;
}
h1 {
  margin: 0;
  overflow-wrap: anywhere;
}
.menu {
  position: relative;
}
.menu-body {
  position: absolute;
  z-index: 10;
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  padding: 0.4rem;
  background: #fff;
  border: 1px solid var(--line);
  border-radius: 2px;
}
.lines {
  margin-top: 0.75rem;
  line-height: 1.7;
}
.line {
  min-height: 1.7em;
  white-space: pre-wrap;
  word-break: break-word;
}
.heading {
  font-weight: 700;
}
.hl {
  background: #fff4d6;
}
.page-break {
  margin: 0.75rem 0 0.25rem;
  padding-top: 0.25rem;
  border-top: 1px solid var(--line);
  color: var(--muted);
  font-size: 0.8rem;
}
</style>
