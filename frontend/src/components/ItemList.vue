<script setup lang="ts">
import { ref } from 'vue'
import { useSourceUpdate } from '../composables/useSourceUpdate'
import { useLibraryStore } from '../stores/library'
import type { Item } from '../services/api'
import type { IndexItemState } from '../services/indexing'
import { getLinkedRecordings } from '../services/pageLinks'
import { recognizeDocument, type RecognitionItem } from '../services/recognition'
import { formatDate, formatDuration } from '../utils/format'
import { deleteTargetOf } from '../utils/pageLinks'
import ConfirmDialog from './ConfirmDialog.vue'
import RecognitionStatus from './RecognitionStatus.vue'

withDefaults(
  defineProps<{
    items: Item[]
    indexStates?: Record<number, { state: IndexItemState; reason: string | null }>
    recognition?: Record<number, RecognitionItem>
  }>(),
  { indexStates: () => ({}), recognition: () => ({}) },
)
// 更新或重試之後,辨識與索引狀態都要重讀
const emit = defineEmits<{ changed: [] }>()

// ready 的項目不在索引狀態裡,所以不會有任何標記
function indexLabel(state: IndexItemState, reason: string | null): string {
  if (state === 'queued' || state === 'running') return '索引中'
  if (state === 'failed') return reason ? `索引失敗:${reason}` : '索引失敗'
  return '索引過期'
}

const store = useLibraryStore()
const openMenuId = ref<number | null>(null)
const pendingDelete = ref<{ id: number; target: string } | null>(null)
const {
  pending: pendingUpdate,
  checking,
  ask: askSourceUpdate,
  confirm: confirmUpdate,
  cancel: cancelUpdate,
} = useSourceUpdate(
  async (id, lost) => {
    await store.updateItem(id, lost)
    emit('changed')
  },
  (message) => (store.error = message),
)

function toggleMenu(id: number): void {
  openMenuId.value = openMenuId.value === id ? null : id
}

async function move(item: Item, event: Event): Promise<void> {
  const select = event.target as HTMLSelectElement
  const categoryId = Number(select.value)
  select.value = ''
  if (!Number.isInteger(categoryId) || categoryId <= 0) return
  openMenuId.value = null
  await store.moveItem(item.id, categoryId)
}

async function confirmDelete(): Promise<void> {
  const target = pendingDelete.value
  pendingDelete.value = null
  if (target) await store.removeItem(target.id)
}

let deleteAsked = 0
async function askDelete(item: Item): Promise<void> {
  openMenuId.value = null
  const mine = ++deleteAsked
  let linkedRecordings = 0
  if (item.doc_type === 'pdf') {
    // 查不到就不開確認:不能在不知道會連帶移除什麼時讓使用者按下去
    try {
      linkedRecordings = (await getLinkedRecordings(item.id)).count
    } catch (e) {
      if (mine === deleteAsked) store.error = e instanceof Error ? e.message : String(e)
      return
    }
  }
  if (mine !== deleteAsked) return
  pendingDelete.value = { id: item.id, target: deleteTargetOf(item.title, linkedRecordings) }
}

async function askUpdate(item: Item): Promise<void> {
  // 比對中讓選單留著,看得到進度
  const asked = askSourceUpdate(item.id, item.title, item.edited_pages)
  if (checking.value === null) openMenuId.value = null
  await asked
  if (openMenuId.value === item.id) openMenuId.value = null
}

async function retry(item: Item): Promise<void> {
  openMenuId.value = null
  try {
    await recognizeDocument(item.id, 'failed')
    store.error = ''
  } catch (e) {
    store.error = e instanceof Error ? e.message : String(e)
  }
  emit('changed')
}
</script>

<template>
  <ul class="items">
    <li v-for="item in items" :key="item.id" :data-testid="`item-${item.id}`">
      <span class="icon" :title="item.kind === 'recording' ? '錄音' : '文件'" data-testid="item-icon">{{
        item.kind === 'recording' ? '♪' : '▤'
      }}</span>
      <RouterLink
        :to="`/items/${item.id}/${item.kind === 'recording' ? 'play' : 'view'}`"
        class="title"
        data-testid="item-title"
        >{{ item.title }}</RouterLink
      >
      <span v-if="item.recorded_at" class="meta" data-testid="item-date">{{
        formatDate(item.recorded_at)
      }}</span>
      <span v-if="item.duration_s !== null" class="meta" data-testid="item-duration">{{
        formatDuration(item.duration_s)
      }}</span>
      <span v-if="item.kind === 'recording' && !item.timed" class="tag" data-testid="tag-untimed"
        >沒有時間對應</span
      >
      <span v-if="item.source_changed" class="tag" data-testid="tag-source-changed">來源已更新</span>
      <RecognitionStatus v-if="recognition[item.id]" :entry="recognition[item.id]!" />
      <!-- 同一筆有辨識狀態時不顯示索引標記 -->
      <span v-else-if="indexStates[item.id]" class="tag" data-testid="tag-index">{{
        indexLabel(indexStates[item.id]!.state, indexStates[item.id]!.reason)
      }}</span>
      <span class="menu">
        <button type="button" :data-testid="`item-menu-${item.id}`" @click="toggleMenu(item.id)">
          &#8943;
        </button>
        <div v-if="openMenuId === item.id" class="menu-body">
          <select :data-testid="`item-move-${item.id}`" @change="move(item, $event)">
            <option value="">移到…</option>
            <option
              v-for="category in store.categories.filter((c) => c.id !== item.category_id)"
              :key="category.id"
              :value="category.id"
            >
              {{ category.name }}
            </option>
          </select>
          <button
            v-if="item.source_changed"
            type="button"
            :data-testid="`item-update-${item.id}`"
            :disabled="checking === item.id"
            @click="askUpdate(item)"
          >
            {{ checking === item.id ? '比對中…' : '更新' }}
          </button>
          <button
            v-if="['failed', 'stopped'].includes(recognition[item.id]?.state ?? '')"
            type="button"
            :data-testid="`item-retry-${item.id}`"
            @click="retry(item)"
          >
            重試辨識
          </button>
          <button type="button" :data-testid="`item-delete-${item.id}`" @click="askDelete(item)">
            刪除
          </button>
        </div>
      </span>
    </li>
  </ul>
  <ConfirmDialog
    v-if="pendingDelete"
    :target="pendingDelete.target"
    confirm-label="刪除"
    @confirm="confirmDelete"
    @cancel="pendingDelete = null"
  />
  <ConfirmDialog
    v-if="pendingUpdate"
    :target="pendingUpdate.target"
    confirm-label="更新"
    @confirm="confirmUpdate"
    @cancel="cancelUpdate"
  />
</template>

<style scoped>
.items {
  list-style: none;
  margin: 0;
  padding: 0;
}
li {
  display: flex;
  gap: 0.75rem;
  align-items: center;
  padding: 0.4rem 0.25rem;
  border-bottom: 1px solid #eef0f2;
}
.title {
  flex: 1;
  color: inherit;
  word-break: break-all;
}
.meta {
  color: #6b7280;
  font-variant-numeric: tabular-nums;
}
.tag {
  font-size: 0.8rem;
  padding: 0 0.4rem;
  border-radius: 4px;
  background: #fff4d6;
}
.menu {
  position: relative;
}
.menu-body {
  position: absolute;
  right: 0;
  z-index: 10;
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  padding: 0.4rem;
  background: #fff;
  border: 1px solid #d8dee4;
  border-radius: 6px;
}
</style>
