<script setup lang="ts">
// 修正畫面(pdf-ocr design D12):左邊原圖、右邊文字,一次一頁。由檢視頁以 ?edit=<頁> 切換。
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'
import {
  getPage,
  pageImageUrl,
  recognizePage,
  savePage,
  setPageRotation,
  type PageData,
  type RecognitionState,
} from '../services/recognition'
import ConfirmDialog from './ConfirmDialog.vue'

const POLL_MS = 2000

const props = defineProps<{
  itemId: number
  page: number
  pageCount: number | null
  componentReady: boolean
  // 這個項目目前的辨識狀態;沒有狀態時為 undefined
  itemState?: RecognitionState
}>()
const emit = defineEmits<{ go: [page: number]; done: []; changed: [] }>()

const data = ref<PageData | null>(null)
const draft = ref('')
// 目前存在資料庫裡的文字;draft 與它不同 = 有未儲存的變更
const baseline = ref('')
const loadError = ref('')
const actionError = ref('')
const busy = ref(false)
const imageBroken = ref(false)
const confirmingRecognize = ref(false)
const askingLeave = ref(false)

const dirty = computed(() => draft.value !== baseline.value)
// 待辨識或失敗、沒修正過的空白頁:沒有變更也能儲存,代表確認這一頁沒有文字
const confirmsBlank = computed(() => {
  const current = data.value
  if (!current || current.edited || draft.value.trim() !== '') return false
  return current.state === 'pending' || current.state === 'failed'
})
const total = computed(() => data.value?.page_count ?? props.pageCount)
const active = computed(() => props.itemState === 'queued' || props.itemState === 'running')
const inProgress = computed(() => data.value?.state === 'pending' && active.value)
const stateLabel = computed(() => {
  const current = data.value
  if (current?.state === 'pending') return props.itemState === 'running' ? '辨識中' : '等待辨識'
  if (current?.state === 'failed') {
    return current.reason ? `辨識失敗:${current.reason}` : '辨識失敗'
  }
  return ''
})
const imageSrc = computed(() =>
  data.value ? pageImageUrl(props.itemId, props.page, data.value.image_version) : null,
)

let timer: ReturnType<typeof setTimeout> | null = null
let alive = true
// 換頁加一:舊頁的寫入回來後什麼都不動
let pageToken = 0
// 每次讀取加一(換頁、寫完重讀都會讀):比它舊的回應一律丟掉
let readToken = 0

function stopPoll(): void {
  if (timer !== null) clearTimeout(timer)
  timer = null
}

function message(e: unknown): string {
  return e instanceof Error ? e.message : String(e)
}

async function load(): Promise<void> {
  stopPoll()
  const mine = ++readToken
  try {
    const next = await getPage(props.itemId, props.page)
    if (!alive || mine !== readToken) return
    // 回應到達的當下有未儲存的輸入:只更新狀態,不動輸入框
    const keep = dirty.value
    baseline.value = next.text
    if (!keep) draft.value = next.text
    data.value = next
    loadError.value = ''
  } catch (e) {
    if (!alive || mine !== readToken) return
    loadError.value = message(e)
  }
  // 該頁進行中時每 2 秒重讀
  stopPoll()
  if (inProgress.value) timer = setTimeout(() => void load(), POLL_MS)
}

// 寫入端點不回內容:寫完重讀
async function write(action: () => Promise<void>, onSaved?: () => void): Promise<void> {
  const mine = pageToken
  busy.value = true
  actionError.value = ''
  stopPoll()
  try {
    await action()
    emit('changed')
    if (!alive || mine !== pageToken) return
    onSaved?.()
  } catch (e) {
    if (!alive || mine !== pageToken) return
    actionError.value = message(e)
  }
  await load()
  if (mine === pageToken) busy.value = false
}

function save(): void {
  const id = props.itemId
  const page = props.page
  const text = draft.value
  void write(
    () => savePage(id, page, text),
    () => (baseline.value = text),
  )
}

function rotate(): void {
  if (!data.value) return
  const id = props.itemId
  const page = props.page
  const rotation = (data.value.rotation + 90) % 360
  void write(() => setPageRotation(id, page, rotation))
}

function recognize(overwriteEdited: boolean): void {
  confirmingRecognize.value = false
  const id = props.itemId
  const page = props.page
  void write(() => recognizePage(id, page, overwriteEdited))
}

function askRecognize(): void {
  if (data.value?.edited) confirmingRecognize.value = true
  else recognize(false)
}

function jump(event: Event): void {
  const input = event.target as HTMLInputElement
  const wanted = Math.round(Number(input.value))
  // 先放回目前頁;真的換頁時由 :value 更新
  const typed = input.value.trim()
  input.value = String(props.page)
  if (!typed || !Number.isFinite(wanted)) return
  const page = Math.min(Math.max(wanted, 1), total.value ?? wanted)
  if (page !== props.page) emit('go', page)
}

// 未儲存就要離開(換頁、完成、離開路由)先確認
let answer: ((leave: boolean) => void) | null = null

function settle(leave: boolean): void {
  askingLeave.value = false
  answer?.(leave)
  answer = null
}

function confirmLeave(): boolean | Promise<boolean> {
  if (!dirty.value) return true
  settle(false)
  askingLeave.value = true
  return new Promise<boolean>((resolve) => (answer = resolve))
}

onBeforeRouteLeave(() => confirmLeave())
onBeforeRouteUpdate((to, from) => {
  if (to.params.id === from.params.id && to.query.edit === from.query.edit) return true
  return confirmLeave()
})

function onBeforeUnload(event: BeforeUnloadEvent): void {
  if (!dirty.value) return
  event.preventDefault()
  event.returnValue = ''
}

watch(
  () => [props.itemId, props.page],
  () => {
    pageToken++
    settle(false)
    data.value = null
    draft.value = ''
    baseline.value = ''
    loadError.value = ''
    actionError.value = ''
    busy.value = false
    confirmingRecognize.value = false
    void load()
  },
)
// 項目開始、結束辨識時,這一頁的狀態與文字可能跟著變
watch(
  () => props.itemState,
  () => void load(),
)
watch(imageSrc, () => (imageBroken.value = false))

onMounted(() => {
  window.addEventListener('beforeunload', onBeforeUnload)
  void load()
})
onBeforeUnmount(() => {
  alive = false
  stopPoll()
  window.removeEventListener('beforeunload', onBeforeUnload)
})

// 項目已刪除時,沒存的文字不必再問
defineExpose({ discard: () => (draft.value = baseline.value), reload: load })
</script>

<template>
  <div class="page-editor" data-testid="page-editor">
    <div class="bar">
      <button type="button" data-testid="page-prev" :disabled="page <= 1" @click="emit('go', page - 1)">
        上一頁
      </button>
      <input
        class="number"
        type="number"
        min="1"
        :max="total ?? undefined"
        :value="page"
        aria-label="頁碼"
        data-testid="page-number"
        @change="jump"
      />
      <span data-testid="page-total">/ {{ total }}</span>
      <button
        type="button"
        data-testid="page-next"
        :disabled="total === null || page >= total"
        @click="emit('go', page + 1)"
      >
        下一頁
      </button>
      <button
        type="button"
        class="icon-btn"
        aria-label="轉 90 度"
        title="轉 90 度"
        data-testid="page-rotate"
        :disabled="!data || busy"
        @click="rotate"
      >
        <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" focusable="false">
          <path d="M20 12a8 8 0 1 1-2.34-5.66" />
          <path d="M20 3v5h-5" />
        </svg>
      </button>
      <button
        type="button"
        class="icon-btn"
        aria-label="重新辨識這一頁"
        title="重新辨識這一頁"
        data-testid="page-recognize"
        :disabled="!data || busy || !componentReady || inProgress"
        @click="askRecognize"
      >
        <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" focusable="false">
          <path d="M4 8V4h4" />
          <path d="M16 4h4v4" />
          <path d="M20 16v4h-4" />
          <path d="M8 20H4v-4" />
          <path d="M8 9h8" />
          <path d="M8 12h8" />
          <path d="M8 15h5" />
        </svg>
      </button>
      <button
        type="button"
        class="primary"
        data-testid="page-save"
        :disabled="!data || busy || (!dirty && !confirmsBlank)"
        @click="save"
      >
        儲存
      </button>
      <button type="button" data-testid="page-done" @click="emit('done')">完成</button>
      <span v-if="stateLabel" class="state" data-testid="page-state">{{ stateLabel }}</span>
    </div>
    <p v-if="loadError || actionError" class="error" data-testid="page-error">
      {{ actionError || loadError }}
    </p>
    <div class="panes">
      <div class="pane image">
        <p v-if="imageBroken" class="error" data-testid="page-image-error">這一頁無法轉成圖片</p>
        <img
          v-else-if="imageSrc"
          :src="imageSrc"
          :alt="`第 ${page} 頁`"
          data-testid="page-image"
          @error="imageBroken = true"
        />
      </div>
      <textarea
        v-model="draft"
        class="pane"
        aria-label="文字"
        data-testid="page-text"
        :disabled="!data"
      ></textarea>
    </div>
    <ConfirmDialog
      v-if="askingLeave"
      :target="`第 ${page} 頁還沒儲存`"
      confirm-label="放棄變更"
      @confirm="settle(true)"
      @cancel="settle(false)"
    />
    <ConfirmDialog
      v-if="confirmingRecognize"
      :target="`第 ${page} 頁修正過的文字會被取代`"
      confirm-label="重新辨識"
      @confirm="recognize(true)"
      @cancel="confirmingRecognize = false"
    />
  </div>
</template>

<style scoped>
.bar {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  align-items: center;
  margin: 0.75rem 0;
}
.number {
  width: 5rem;
}
.icon-btn {
  display: inline-flex;
  align-items: center;
  padding: 0.3rem 0.5rem;
  fill: none;
  stroke: currentColor;
  stroke-width: 2;
  stroke-linecap: round;
  stroke-linejoin: round;
}
button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.state {
  color: var(--muted);
}
/* 左圖右文,各自捲動 */
.panes {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr);
  gap: 0.75rem;
  height: calc(100vh - 15rem);
  min-height: 20rem;
}
.pane {
  box-sizing: border-box;
  min-width: 0;
  min-height: 0;
  overflow: auto;
}
.image {
  border: 1px solid var(--line);
}
.image img {
  display: block;
  width: 100%;
}
.image .error {
  margin: 0.75rem;
}
textarea.pane {
  width: 100%;
  resize: none;
  line-height: 1.7;
}
</style>
