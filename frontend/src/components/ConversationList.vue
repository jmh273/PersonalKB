<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  deleteConversation,
  listConversations,
  renameConversation,
  type ConversationSummary,
} from '../services/conversations'
import { formatTurnTime } from '../utils/conversation'
import ConfirmDialog from './ConfirmDialog.vue'

const props = defineProps<{ selectedId: number | null; disabled?: boolean }>()
const emit = defineEmits<{
  select: [id: number]
  new: []
  deleted: [id: number]
  renamed: [id: number, title: string]
}>()

const DEBOUNCE_MS = 300

const items = ref<ConversationSummary[]>([])
const query = ref('')
const loadError = ref('')
const renamingId = ref<number | null>(null)
const renameText = ref('')
const renameError = ref('')
const deleting = ref<ConversationSummary | null>(null)
const actionError = ref('')
let timer: ReturnType<typeof setTimeout> | null = null

// 重新讀清單(保留目前的搜尋字);給父層在送出、刪除後呼叫
async function refresh(): Promise<void> {
  try {
    items.value = await listConversations(query.value)
    loadError.value = ''
  } catch (e) {
    loadError.value = e instanceof Error ? e.message : String(e)
  }
}

watch(query, () => {
  if (timer) clearTimeout(timer)
  timer = setTimeout(() => {
    timer = null
    void refresh()
  }, DEBOUNCE_MS)
})

onMounted(refresh)
onBeforeUnmount(() => {
  if (timer) clearTimeout(timer)
})

function select(id: number): void {
  if (props.disabled) return
  emit('select', id)
}

function startRename(item: ConversationSummary): void {
  renamingId.value = item.id
  renameText.value = item.title
  renameError.value = ''
}

function cancelRename(): void {
  renamingId.value = null
  renameError.value = ''
}

async function commitRename(): Promise<void> {
  const id = renamingId.value
  if (id === null) return
  try {
    const updated = await renameConversation(id, renameText.value)
    renamingId.value = null
    renameError.value = ''
    emit('renamed', id, updated.title)
    await refresh()
  } catch (e) {
    renameError.value = e instanceof Error ? e.message : String(e)
  }
}

async function confirmDelete(): Promise<void> {
  const target = deleting.value
  deleting.value = null
  if (!target) return
  try {
    await deleteConversation(target.id)
    actionError.value = ''
    emit('deleted', target.id)
    await refresh()
  } catch (e) {
    actionError.value = e instanceof Error ? e.message : String(e)
  }
}

defineExpose({ refresh })
</script>

<template>
  <nav class="conv-list" aria-label="對話清單">
    <button type="button" :disabled="disabled" data-testid="new-conversation" @click="emit('new')">
      新對話
    </button>
    <input
      v-model="query"
      type="search"
      placeholder="搜尋對話"
      aria-label="搜尋對話"
      data-testid="conversation-search"
    />
    <p v-if="loadError" class="error" data-testid="conversation-error">{{ loadError }}</p>
    <p v-if="actionError" class="error" data-testid="conversation-action-error">{{ actionError }}</p>
    <p v-if="items.length === 0 && query.trim() && !loadError" class="muted" data-testid="list-empty">
      沒有符合的對話
    </p>
    <ul>
      <li
        v-for="item in items"
        :key="item.id"
        :class="{ selected: item.id === selectedId }"
        :data-testid="`conversation-${item.id}`"
      >
        <template v-if="renamingId === item.id">
          <input
            v-model="renameText"
            type="text"
            aria-label="對話標題"
            data-testid="rename-input"
            @keydown.enter.prevent="commitRename"
            @keydown.esc.prevent="cancelRename"
          />
          <p v-if="renameError" class="error" data-testid="rename-error">{{ renameError }}</p>
        </template>
        <template v-else>
          <button
            type="button"
            class="pick"
            :disabled="disabled"
            :aria-current="item.id === selectedId ? 'true' : undefined"
            :data-testid="`conversation-pick-${item.id}`"
            @click="select(item.id)"
          >
            <span class="title">{{ item.title }}</span>
            <span class="time">{{ formatTurnTime(item.updated_at) }}</span>
          </button>
          <span class="actions">
            <button
              type="button"
              class="mini"
              :disabled="disabled"
              :data-testid="`conversation-rename-${item.id}`"
              @click="startRename(item)"
            >
              改名
            </button>
            <button
              type="button"
              class="mini"
              :disabled="disabled"
              :data-testid="`conversation-delete-${item.id}`"
              @click="deleting = item"
            >
              刪除
            </button>
          </span>
        </template>
      </li>
    </ul>
    <ConfirmDialog
      v-if="deleting"
      :target="deleting.title"
      confirm-label="刪除"
      @confirm="confirmDelete"
      @cancel="deleting = null"
    />
  </nav>
</template>

<style scoped>
.conv-list {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  max-height: 100vh;
  overflow-y: auto;
}
input[type='search'],
input[type='text'] {
  width: 100%;
  box-sizing: border-box;
}
ul {
  list-style: none;
  margin: 0;
  padding: 0;
}
li {
  border-left: 3px solid transparent;
  padding: 0.35rem 0.5rem;
}
li.selected {
  background: #f3f5f7;
  border-left-color: var(--ink);
  font-weight: 700;
}
.pick {
  display: block;
  width: 100%;
  text-align: left;
  border: none;
  background: none;
  padding: 0;
  color: var(--ink);
  font-weight: inherit;
}
.title {
  display: block;
  word-break: break-all;
}
.time {
  display: block;
  font-size: 0.8rem;
  font-weight: 400;
  color: var(--muted);
}
.actions {
  display: flex;
  gap: 0.5rem;
  margin-top: 0.2rem;
}
.mini {
  border: none;
  background: none;
  padding: 0;
  font-size: 0.8rem;
  color: var(--muted);
  text-decoration: underline;
}
.muted {
  color: var(--muted);
  margin: 0;
}
</style>
