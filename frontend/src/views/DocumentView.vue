<script setup lang="ts">
import Breadcrumb from '../components/Breadcrumb.vue'
import { computed, nextTick, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import { getItem } from '../services/api'
import type { Item } from '../services/api'
import { getDocument, originalUrl } from '../services/documents'
import type { DocumentRead } from '../services/documents'
import { useLibraryStore } from '../stores/library'
import { parseLineRange } from '../utils/lineRange'

const route = useRoute()
const router = useRouter()
const store = useLibraryStore()

const itemId = computed(() => Number(route.params.id))
const item = ref<Item | null>(null)
const doc = ref<DocumentRead | null>(null)
const loadError = ref('')
const root = ref<HTMLElement | null>(null)
const menuOpen = ref(false)
const confirmingDelete = ref(false)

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

// 第 2 頁起,每頁的第一行之前放分隔
function pageBreak(index: number): number | null {
  const lines = doc.value?.lines ?? []
  const page = lines[index]?.page ?? null
  if (page === null || page <= 1) return null
  const prev = index > 0 ? (lines[index - 1]?.page ?? null) : null
  return page !== prev ? page : null
}

const isPdf = computed(() => doc.value?.doc_type === 'pdf')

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

async function confirmDelete(): Promise<void> {
  confirmingDelete.value = false
  if (!item.value) return
  const deleted = await store.removeItem(item.value.id)
  if (deleted) await router.push('/')
}

const error = computed(() => loadError.value || store.error)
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
            <button type="button" data-testid="delete-btn" @click="confirmingDelete = true; menuOpen = false">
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
      </header>

      <div v-if="doc" class="lines">
        <template v-for="(line, index) in doc.lines" :key="line.no">
          <div v-if="pageBreak(index) !== null" class="page-break" data-testid="page-break">
            第 {{ pageBreak(index) }} 頁
          </div>
          <div
            class="line"
            :class="{
              heading: line.heading_level !== null,
              hl: highlighted(line.no),
            }"
            :data-line="line.no"
            data-testid="line"
          >{{ line.text }}</div>
        </template>
      </div>

      <ConfirmDialog
        v-if="confirmingDelete"
        :target="item.title"
        confirm-label="刪除"
        @confirm="confirmDelete"
        @cancel="confirmingDelete = false"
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
