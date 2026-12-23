<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import {
  cancelComponentJob,
  installComponent,
  listComponents,
  removeComponent,
  type ComponentInfo,
} from '../services/components'
import { formatMegabytes } from '../utils/format'
import ConfirmDialog from './ConfirmDialog.vue'

const POLL_MS = 1000

const items = ref<ComponentInfo[]>([])
const listError = ref('')
// 按鈕操作被拒絕的原因,依元件 id;顯示在該列。state 與 phase 記的是按下當時畫面上的值:
// 之後任一不同,更新後的畫面本身就是答案,訊息留著反而矛盾
interface Refusal {
  text: string
  state?: ComponentInfo['state']
  phase?: string
}
const actionErrors = ref<Record<string, Refusal>>({})
const removing = ref<ComponentInfo | null>(null)

let timer: ReturnType<typeof setTimeout> | null = null
let alive = true

function message(e: unknown): string {
  return e instanceof Error ? e.message : String(e)
}

function stopPoll(): void {
  if (timer !== null) clearTimeout(timer)
  timer = null
}

// 只有工作進行中才輪詢;讀取失敗時保留上一次的清單,下一秒再試
function schedulePoll(): void {
  stopPoll()
  if (!alive || !items.value.some((item) => item.job)) return
  timer = setTimeout(() => void load(), POLL_MS)
}

function dropOutdatedRefusals(): void {
  for (const [id, refusal] of Object.entries(actionErrors.value)) {
    const item = items.value.find((one) => one.id === id)
    if (item?.state !== refusal.state || item?.job?.phase !== refusal.phase) {
      delete actionErrors.value[id]
    }
  }
}

async function load(): Promise<void> {
  try {
    items.value = await listComponents()
    listError.value = ''
    dropOutdatedRefusals()
  } catch (e) {
    listError.value = message(e)
  }
  schedulePoll()
}

async function act(id: string, call: (id: string) => Promise<ComponentInfo>): Promise<void> {
  delete actionErrors.value[id]
  const seen = items.value.find((item) => item.id === id)
  const before = { state: seen?.state, phase: seen?.job?.phase }
  try {
    const next = await call(id)
    items.value = items.value.map((item) => (item.id === next.id ? next : item))
    dropOutdatedRefusals()
  } catch (e) {
    actionErrors.value[id] = { text: message(e), ...before }
    await load() // 畫面可能過時:重讀後再決定訊息要不要留
    return
  }
  schedulePoll()
}

function confirmRemove(): void {
  const target = removing.value
  removing.value = null
  if (target) void act(target.id, removeComponent)
}

function confirmTarget(item: ComponentInfo): string {
  return item.installed_version === null ? item.name : `${item.name}(版本 ${item.installed_version})`
}

function progressText(done: number, total: number): string {
  return `${formatMegabytes(done).replace(' MB', '')} / ${formatMegabytes(total)}`
}

// 資料夾存在(已安裝、不相容、不完整)且沒有工作時才可移除
function removable(item: ComponentInfo): boolean {
  return !item.job && ['installed', 'incompatible', 'broken'].includes(item.state)
}

onMounted(() => void load())
onBeforeUnmount(() => {
  alive = false
  stopPoll()
})
</script>

<template>
  <div class="components">
    <p v-if="listError" class="error" data-testid="components-error">{{ listError }}</p>
    <ul>
      <li v-for="item in items" :key="item.id" :data-testid="`component-${item.id}`">
        <div class="row">
          <span class="name">{{ item.name }}</span>
          <span v-if="item.download_bytes !== null" class="muted" data-testid="component-size">
            {{ formatMegabytes(item.download_bytes) }}
          </span>
          <span v-if="item.installed_version !== null" data-testid="component-version">
            版本 {{ item.installed_version }}
          </span>
          <template v-if="item.job">
            <template v-if="item.job.phase === 'downloading'">
              <progress :value="item.job.done_bytes" :max="item.job.total_bytes" />
              <span data-testid="component-progress">
                {{ progressText(item.job.done_bytes, item.job.total_bytes) }}
              </span>
            </template>
            <span v-else data-testid="component-installing">安裝中</span>
            <button
              type="button"
              data-testid="component-cancel"
              @click="act(item.id, cancelComponentJob)"
            >
              取消
            </button>
          </template>
          <button
            v-else-if="item.action"
            type="button"
            :disabled="!item.available"
            data-testid="component-action"
            @click="act(item.id, installComponent)"
          >
            {{ item.action === 'update' ? '更新' : '下載' }}
          </button>
          <button
            v-if="removable(item)"
            type="button"
            class="icon-btn"
            aria-label="移除"
            title="移除"
            data-testid="component-remove"
            @click="removing = item"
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
        </div>
        <p v-if="item.reason" class="muted" data-testid="component-reason">{{ item.reason }}</p>
        <p
          v-if="actionErrors[item.id] || item.error"
          class="error"
          data-testid="component-error"
        >
          {{ actionErrors[item.id]?.text || item.error }}
        </p>
      </li>
    </ul>
    <ConfirmDialog
      v-if="removing"
      :target="confirmTarget(removing)"
      confirm-label="移除"
      @confirm="confirmRemove"
      @cancel="removing = null"
    />
  </div>
</template>

<style scoped>
ul {
  margin: 0;
  padding: 0;
  list-style: none;
}
li {
  padding: 0.6rem 0;
  border-bottom: 1px solid var(--line);
}
.row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem 1rem;
}
.name {
  font-weight: 600;
}
p {
  margin: 0.35rem 0 0;
}
.muted {
  color: var(--muted);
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
.icon-btn:hover {
  color: var(--ink);
}
</style>
