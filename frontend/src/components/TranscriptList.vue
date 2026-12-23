<script setup lang="ts">
import { ref } from 'vue'
import type { Cue } from '../services/api'
import { isOutOfView } from '../utils/scroll'

// 一顆字幕旁的頁碼
export interface CuePage {
  id: number
  documentId: number
  pdfPage: number
  label: string
  disabled: boolean
}

defineProps<{
  cues: Cue[] | null
  lines: string[]
  currentIndex: number | null
  // 依句子索引;沒有連結講義時不傳
  pages?: Map<number, CuePage[]>
}>()
const emit = defineEmits<{
  seek: [startMs: number]
  'user-scroll': []
  page: [documentId: number, pdfPage: number]
}>()

const container = ref<HTMLElement | null>(null)
const cueEls = ref<HTMLElement[]>([])
// 程式觸發的捲動也會送 scroll 事件:短時間內的 scroll 視為自己的,不當成使用者捲動。
let ignoreScrollUntil = 0
const PROGRAMMATIC_SCROLL_MS = 100

function scrollToIndex(index: number): void {
  const el = cueEls.value[index]
  if (!el) return
  ignoreScrollUntil = Date.now() + PROGRAMMATIC_SCROLL_MS
  el.scrollIntoView({ block: 'nearest' })
}

function isIndexOutOfView(index: number): boolean {
  const el = cueEls.value[index]
  const box = container.value
  if (!el || !box) return false
  return isOutOfView(box.getBoundingClientRect(), el.getBoundingClientRect())
}

function onScroll(): void {
  if (Date.now() < ignoreScrollUntil) return
  emit('user-scroll')
}

defineExpose({ scrollToIndex, isIndexOutOfView })
</script>

<template>
  <div ref="container" class="transcript" data-testid="transcript" @scroll="onScroll">
    <ol v-if="cues" class="cues">
      <!-- 一集上千句:換句時只重算相依有變的列(page-links design D12) -->
      <li
        v-for="(cue, i) in cues"
        :key="i"
        v-memo="[cue, i === currentIndex, pages?.get(i)]"
        :class="{ 'has-pages': pages?.has(i) }"
      >
        <button
          :ref="(el) => { if (el) cueEls[i] = el as HTMLElement }"
          type="button"
          class="cue"
          :class="{ current: i === currentIndex }"
          :data-testid="`cue-${i}`"
          @click="emit('seek', cue.start_ms)"
        >
          {{ cue.text }}
        </button>
        <button
          v-for="page in pages?.get(i)"
          :key="page.id"
          type="button"
          class="page-ref"
          :aria-label="page.label.startsWith('PDF') ? page.label : `第 ${page.label} 頁`"
          :data-testid="`pageref-${page.id}`"
          :disabled="page.disabled"
          @click="emit('page', page.documentId, page.pdfPage)"
        >
          {{ page.label }}
        </button>
      </li>
    </ol>
    <ul v-else class="lines">
      <li v-for="(line, i) in lines" :key="i" data-testid="line">{{ line }}</li>
    </ul>
  </div>
</template>

<style scoped>
.transcript {
  max-height: 60vh;
  overflow-y: auto;
  border: 1px solid #eef0f2;
  border-radius: 6px;
}
.cues,
.lines {
  list-style: none;
  margin: 0;
  padding: 0;
}
.lines li {
  padding: 0.35rem 0.6rem;
}
.cue {
  display: block;
  width: 100%;
  text-align: left;
  background: none;
  border: none;
  padding: 0.35rem 0.6rem;
  font: inherit;
}
.cue.current {
  background: #fff1b8;
}
.has-pages {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  align-items: flex-start;
  column-gap: 0.25rem;
}
.has-pages .cue {
  flex: 1 1 8rem;
  width: auto;
  min-width: 0;
  overflow-wrap: anywhere;
}
.page-ref {
  flex: none;
  margin: 0.2rem 0.25rem 0.2rem 0;
  padding: 0.1rem 0.45rem;
  font-size: 0.85rem;
  font-variant-numeric: tabular-nums;
}
.page-ref:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
</style>
