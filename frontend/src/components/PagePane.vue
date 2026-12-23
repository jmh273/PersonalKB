<script setup lang="ts">
// 一頁講義的圖(page-links design D10),播放頁另帶翻頁列。畫面頁碼是印刷頁碼,view.page 是 PDF 頁。
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import type { PageRef } from '../composables/usePageFollow'
import type { LinkedDocument } from '../services/pageLinks'
import { pageImageUrl } from '../services/recognition'
import { minPrintedPage, pageLabel, pdfPageOf, printedPageOf } from '../utils/pageLinks'

const DELAY_MS = 120
const PRELOAD_LIMIT = 3

const props = defineProps<{
  documents: LinkedDocument[]
  view: PageRef | null
  // 使用者自己翻的:延後發請求,連續翻頁只算最後一頁
  delayed: boolean
  // 下一筆頁次的頁(預載)
  upcoming: PageRef | null
  nav: boolean
  showReturn: boolean
}>()
const emit = defineEmits<{ turn: [pdfPage: number]; select: [documentId: number]; return: [] }>()

const doc = computed(() => props.documents.find((d) => d.document_id === props.view?.documentId))
const printed = computed(() =>
  doc.value && props.view ? printedPageOf(props.view.page, doc.value.offset) : null,
)

function urlOf(ref: PageRef | null): string | null {
  const target = props.documents.find((d) => d.document_id === ref?.documentId)
  if (!ref || !target || ref.page < 1 || ref.page > target.page_count) return null
  return pageImageUrl(target.document_id, ref.page, target.image_versions[ref.page - 1] ?? '')
}
const url = computed(() => urlOf(props.view))

const box = ref<HTMLElement | null>(null)
const displayed = shallowRef<{ src: string; ref: PageRef } | null>(null)
// 由畫面上那張圖算:位移改了名稱跟著變,換頁載入中仍說舊圖是哪一頁
const alt = computed(() => {
  const shown = displayed.value?.ref
  if (!shown) return ''
  const offset = props.documents.find((d) => d.document_id === shown.documentId)?.offset ?? null
  const label = pageLabel(printedPageOf(shown.page, offset), shown.page)
  return label.startsWith('PDF') ? label : `第 ${label} 頁`
})
const failed = ref(false)
// 每次要換圖加一:比它舊的回應一律丟掉
let latest = 0
let timer: ReturnType<typeof setTimeout> | null = null

function stopTimer(): void {
  if (timer !== null) clearTimeout(timer)
  timer = null
}

function preload(): void {
  const view = props.view
  if (!view) return
  const wanted = [
    { documentId: view.documentId, page: view.page - 1 },
    { documentId: view.documentId, page: view.page + 1 },
    props.upcoming,
  ]
  const urls = new Set(wanted.map(urlOf).filter((u): u is string => u !== null))
  urls.delete(url.value ?? '')
  for (const src of [...urls].slice(0, PRELOAD_LIMIT)) new Image().src = src
}

function request(src: string, ref: PageRef, mine: number): void {
  const image = new Image()
  image.onload = () => {
    if (mine !== latest) return
    displayed.value = { src, ref }
    if (box.value) box.value.scrollTop = 0
    preload()
  }
  image.onerror = () => {
    if (mine !== latest) return
    failed.value = true
  }
  image.src = src
}

function show(delayed: boolean): void {
  stopTimer()
  const mine = ++latest
  failed.value = false
  const src = url.value
  const view = props.view
  if (src === null || !view) {
    displayed.value = null
    return
  }
  const wanted = { documentId: view.documentId, page: view.page }
  if (delayed) timer = setTimeout(() => request(src, wanted, mine), DELAY_MS)
  else request(src, wanted, mine)
}

watch(url, () => show(props.delayed && displayed.value !== null), { immediate: true })
onBeforeUnmount(() => {
  latest++
  stopTimer()
})

// 正在輸入時,自動翻頁不蓋掉打到一半的字
const draft = ref<string | null>(null)

function turnBy(delta: number): void {
  if (props.view) emit('turn', props.view.page + delta)
}

function jump(event: Event): void {
  const input = event.target as HTMLInputElement
  const typed = input.value.trim()
  draft.value = null
  input.value = String(printed.value ?? '')
  const wanted = Math.round(Number(typed))
  if (!typed || !Number.isFinite(wanted) || !doc.value) return
  const page = pdfPageOf(wanted, doc.value.offset)
  emit('turn', Math.min(Math.max(page, 1), doc.value.page_count))
}

function choose(event: Event): void {
  emit('select', Number((event.target as HTMLSelectElement).value))
}
</script>

<template>
  <div class="page-pane" data-testid="page-pane">
    <div v-if="nav && view && doc && printed !== null" class="bar">
      <select
        v-if="documents.length > 1"
        class="doc"
        aria-label="講義"
        data-testid="pane-doc"
        :value="view.documentId"
        @change="choose"
      >
        <option v-for="d in documents" :key="d.document_id" :value="d.document_id">
          {{ d.title }}
        </option>
      </select>
      <button type="button" data-testid="pane-prev" :disabled="view.page <= 1" @click="turnBy(-1)">
        上一頁
      </button>
      <input
        class="number"
        type="number"
        aria-label="頁碼"
        data-testid="pane-page"
        :min="minPrintedPage(doc.offset)"
        :max="printedPageOf(doc.page_count, doc.offset)"
        :value="draft ?? printed"
        @input="draft = ($event.target as HTMLInputElement).value"
        @change="jump"
        @blur="draft = null"
      />
      <span v-if="printed < 1" data-testid="pane-pdf">{{ pageLabel(printed, view.page) }}</span>
      <button
        type="button"
        data-testid="pane-next"
        :disabled="view.page >= doc.page_count"
        @click="turnBy(1)"
      >
        下一頁
      </button>
    </div>
    <div ref="box" class="image">
      <div v-if="failed" class="failed" data-testid="pane-error">
        <span class="error">無法顯示這一頁</span>
        <button
          type="button"
          class="icon-btn"
          aria-label="重試"
          title="重試"
          data-testid="pane-retry"
          @click="show(false)"
        >
          <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" focusable="false">
            <path d="M20 12a8 8 0 1 1-2.34-5.66" />
            <path d="M20 3v5h-5" />
          </svg>
        </button>
      </div>
      <img
        v-else-if="displayed"
        :src="displayed.src"
        :alt="alt"
        data-testid="pane-image"
      />
    </div>
    <button v-if="showReturn" type="button" class="return" data-testid="pane-return" @click="emit('return')">
      回到目前頁
    </button>
  </div>
</template>

<style scoped>
.page-pane {
  position: relative;
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
}
.bar {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  align-items: center;
  margin-bottom: 0.5rem;
}
.doc {
  min-width: 0;
  max-width: 100%;
}
.number {
  width: 5rem;
}
.image {
  flex: 1 1 0;
  min-height: 0;
  overflow: auto;
  border: 1px solid var(--line);
}
.image img {
  display: block;
  width: 100%;
}
.failed {
  display: flex;
  gap: 0.5rem;
  align-items: center;
  margin: 0.75rem;
}
.icon-btn {
  display: inline-flex;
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
.return {
  position: absolute;
  right: 1rem;
  bottom: 1rem;
}
</style>
