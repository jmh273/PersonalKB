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
    <div class="conv-head">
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
    </div>
    <ul class="conv-items" data-testid="conversation-items">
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
        <div v-else class="row">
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
              class="icon-btn"
              :disabled="disabled"
              aria-label="改名"
              title="改名"
              :data-testid="`conversation-rename-${item.id}`"
              @click="startRename(item)"
            >
              <svg
                viewBox="0 0 24 24"
                width="16"
                height="16"
                aria-hidden="true"
                focusable="false"
                fill="none"
                stroke="currentColor"
                stroke-width="2"
                stroke-linecap="round"
                stroke-linejoin="round"
              >
                <path d="M4 20h4L18.5 9.5a2.1 2.1 0 0 0-3-3L5 17v3z" />
                <path d="M13.5 6.5l3 3" />
              </svg>
            </button>
            <button
              type="button"
              class="icon-btn"
              :disabled="disabled"
              aria-label="刪除"
              title="刪除"
              :data-testid="`conversation-delete-${item.id}`"
              @click="deleting = item"
            >
              <svg
                viewBox="0 0 24 24"
                width="16"
                height="16"
                aria-hidden="true"
                focusable="false"
                fill="none"
                stroke="currentColor"
                stroke-width="2"
                stroke-linecap="round"
                stroke-linejoin="round"
              >
                <path d="M4 7h16" />
                <path d="M9 7V4h6v3" />
                <path d="M6 7l1 13h10l1-13" />
                <path d="M10 11v6" />
                <path d="M14 11v6" />
              </svg>
            </button>
          </span>
        </div>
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
  flex: 1 1 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}
.conv-head {
  flex: none;
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}
.conv-items {
  flex: 1 1 0;
  min-height: 0;
  overflow-y: auto;
  list-style: none;
  margin: 0;
  padding: 0;
}
input[type='search'],
input[type='text'] {
  width: 100%;
  box-sizing: border-box;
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
.row {
  display: flex;
  align-items: flex-start;
  gap: 0.25rem;
}
.pick {
  flex: 1 1 auto;
  min-width: 0;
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
  flex: none;
  display: flex;
  gap: 0.125rem;
}
.icon-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 1.5rem;
  height: 1.5rem;
  padding: 0;
  border: none;
  border-radius: 2px;
  background: none;
  color: var(--muted);
}
.icon-btn:hover:not(:disabled) {
  color: var(--ink);
}
.icon-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.muted {
  color: var(--muted);
  margin: 0;
}
@media (max-width: 640px) {
  .conv-items {
    flex: none;
    max-height: 40vh;
  }
}
</style>
