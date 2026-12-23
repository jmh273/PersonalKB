<script setup lang="ts">
// 頁次修正畫面(page-links design D11)。畫面頁碼是印刷頁碼,送出的是使用者看到的那張 PDF 頁。
import { computed, nextTick, reactive, ref } from 'vue'
import { useNarrow } from '../composables/useNarrow'
import type { PageRef } from '../composables/usePageFollow'
import type { PageLinks } from '../composables/usePageLinks'
import type { Cue } from '../services/api'
import {
  addMark,
  addRange,
  confirmRange,
  deleteMark,
  deleteRange,
  patchMark,
  reorderDocuments,
  unlinkDocument,
  type CheckReason,
  type LinkedDocument,
  type PageLinksRead,
  type PageMark,
  type PageRange,
} from '../services/pageLinks'
import { formatMs } from '../utils/format'
import { minPrintedPage, pageLabel, pdfPageOf, printedPageOf } from '../utils/pageLinks'
import ConfirmDialog from './ConfirmDialog.vue'
import PagePane from './PagePane.vue'

const REASONS: Record<CheckReason, string> = {
  corrected: '同一句有更正',
  cue_changed: '句子改過',
  cue_missing: '找不到這句',
  doc_changed: '講義這一頁改過',
}

const props = defineProps<{
  recordingId: number
  links: PageLinksRead
  cues: Cue[] | null
  currentIndex: number | null
  // 播放頁的目標頁:「在目前句新增」用
  target: PageRef | null
  write: PageLinks['write']
  setOffset: PageLinks['setOffset']
}>()
const emit = defineEmits<{ done: []; seek: [startMs: number]; 'add-documents': [] }>()

const root = ref<HTMLElement | null>(null)
const actionError = ref('')
const selectedId = ref<number | null>(null)
const unlinking = ref<LinkedDocument | null>(null)

const multi = computed(() => props.links.documents.length > 1)
const docOf = (id: number) => props.links.documents.find((d) => d.document_id === id)

type Entry = { key: string; at: number } & ({ range: PageRange } | { mark: PageMark })

// 依時間排;同一時間分界在前
const entries = computed<Entry[]>(() =>
  [
    ...props.links.ranges.map((range) => ({ key: `range-${range.id}`, at: range.from_ms, range })),
    ...props.links.marks.map((mark) => ({ key: `mark-${mark.id}`, at: mark.start_ms, mark })),
  ].sort((a, b) => a.at - b.at),
)

async function run(result: Promise<string>): Promise<boolean> {
  actionError.value = ''
  const error = await result
  if (error) actionError.value = error
  return !error
}
const send = (action: () => Promise<PageLinksRead>) => run(props.write(action))

// 輸入中的欄位:base 是開始輸入時的值,輪詢換了資料也不動它
interface Draft {
  value: string
  base: string
  saving: boolean
}
const drafts = reactive<Record<string, Draft>>({})

function focusField(key: string, current: string): void {
  drafts[key] ??= { value: current, base: current, saving: false }
}

function typeField(key: string, current: string, event: Event): void {
  const value = (event.target as HTMLInputElement).value
  drafts[key] = { value, base: drafts[key]?.base ?? current, saving: false }
}

function revert(key: string): void {
  delete drafts[key]
}

async function commit(key: string, save: (value: string) => Promise<boolean> | null): Promise<void> {
  const draft = drafts[key]
  if (!draft || draft.saving) return
  const saved = draft.value === draft.base ? null : save(draft.value.trim())
  if (saved) {
    draft.saving = true
    await saved
  }
  if (drafts[key] === draft) delete drafts[key]
}

const asInteger = (value: string) => (/^-?\d+$/.test(value) ? Number(value) : null)

const offsetText = (doc: LinkedDocument) => String(doc.offset ?? 0)

function commitOffset(doc: LinkedDocument): void {
  void commit(`offset-${doc.document_id}`, (value) => {
    const offset = asInteger(value)
    if (value !== '' && offset === null) return null
    return run(props.setOffset(doc.document_id, offset))
  })
}

function confirmOffset(doc: LinkedDocument): void {
  // 正在存新打的值時,它就是確認:再送舊值會蓋掉
  const draft = drafts[`offset-${doc.document_id}`]
  if (draft && draft.value !== draft.base) return
  void run(props.setOffset(doc.document_id, doc.offset ?? 0))
}

function commitPage(mark: PageMark): void {
  void commit(`mark-${mark.id}`, (value) => {
    const printed = asInteger(value)
    const doc = docOf(mark.document_id)
    if (printed === null || !doc) return null
    const pdf_page = pdfPageOf(printed, doc.offset)
    const recordingId = props.recordingId
    return send(() => patchMark(recordingId, mark.id, { pdf_page }))
  })
}

const printedOf = (mark: PageMark) => asInteger(drafts[`mark-${mark.id}`]?.value ?? '')

// 右側:選取那一列;打到一半的數字立即反映
const preview = computed<(PageRef & { typing: boolean }) | null>(() => {
  const mark = props.links.marks.find((m) => m.id === selectedId.value)
  if (!mark) return null
  const draft = drafts[`mark-${mark.id}`]
  const typed = draft && draft.value !== draft.base ? printedOf(mark) : null
  const doc = docOf(mark.document_id)
  return {
    documentId: mark.document_id,
    page: typed === null || !doc ? mark.pdf_page : pdfPageOf(typed, doc.offset),
    typing: typed !== null,
  }
})

const previewProps = computed(() =>
  preview.value
    ? {
        documents: props.links.documents,
        view: preview.value,
        delayed: preview.value.typing,
        upcoming: null,
        nav: false,
        showReturn: false,
      }
    : null,
)
// 窄畫面頁面圖在清單上面:DOM 順序跟著視覺順序
const narrow = useNarrow()

function select(mark: PageMark): void {
  selectedId.value = mark.id
}

function focusPage(mark: PageMark): void {
  select(mark)
  focusField(`mark-${mark.id}`, String(mark.printed_page))
}

async function add(): Promise<void> {
  const index = props.currentIndex
  const cue = index === null ? undefined : props.cues?.[index]
  if (index === null || !cue || !props.target) return
  const known = new Set(props.links.marks.map((m) => m.id))
  const recordingId = props.recordingId
  const mark = {
    cue_index: index,
    start_ms: cue.start_ms,
    document_id: props.target.documentId,
    pdf_page: props.target.page,
  }
  if (!(await send(() => addMark(recordingId, mark)))) return
  await nextTick()
  const added = props.links.marks.find((m) => !known.has(m.id))
  if (!added) return
  selectedId.value = added.id
  root.value?.querySelector<HTMLInputElement>(`[data-testid="mark-${added.id}-page"]`)?.focus()
}

function remove(mark: PageMark): void {
  const recordingId = props.recordingId
  void send(() => deleteMark(recordingId, mark.id))
}

function confirmMark(mark: PageMark): void {
  const recordingId = props.recordingId
  void send(() => patchMark(recordingId, mark.id, { confirmed: true }))
}

function chooseDocument(mark: PageMark, event: Event): void {
  const document_id = Number((event.target as HTMLSelectElement).value)
  const recordingId = props.recordingId
  void send(() => patchMark(recordingId, mark.id, { document_id }))
}

function useFromHere(mark: PageMark): void {
  if (mark.cue_index === null) return
  const range = {
    cue_index: mark.cue_index,
    start_ms: mark.start_ms,
    document_id: mark.document_id,
  }
  const recordingId = props.recordingId
  void send(() => addRange(recordingId, range))
}

function confirmOneRange(range: PageRange): void {
  const recordingId = props.recordingId
  void send(() => confirmRange(recordingId, range.id))
}

function removeRange(range: PageRange): void {
  const recordingId = props.recordingId
  void send(() => deleteRange(recordingId, range.id))
}

function moveUp(index: number): void {
  const ids = props.links.documents.map((d) => d.document_id)
  ;[ids[index - 1], ids[index]] = [ids[index]!, ids[index - 1]!]
  const recordingId = props.recordingId
  void send(() => reorderDocuments(recordingId, ids))
}

const unlinkTarget = computed(() => {
  const doc = unlinking.value
  if (!doc) return ''
  const count = props.links.marks.filter((m) => m.document_id === doc.document_id).length
  return `${doc.title}:${count} 筆頁次會一起移除`
})

function unlink(): void {
  const doc = unlinking.value
  unlinking.value = null
  if (!doc) return
  const recordingId = props.recordingId
  void send(() => unlinkDocument(recordingId, doc.document_id))
}
</script>

<template>
  <div ref="root" class="page-link-editor" data-testid="page-link-editor">
    <ul class="docs">
      <li v-for="(doc, i) in links.documents" :key="doc.document_id" :data-testid="`doc-${doc.document_id}`">
        <span class="title">{{ doc.title }}</span>
        <span v-if="multi && i === 0" class="muted" :data-testid="`doc-${doc.document_id}-main`"
          >主講義</span
        >
        <label>
          PDF 頁碼比書上多
          <input
            class="number"
            type="number"
            :data-testid="`offset-${doc.document_id}`"
            :value="drafts[`offset-${doc.document_id}`]?.value ?? offsetText(doc)"
            @focus="focusField(`offset-${doc.document_id}`, offsetText(doc))"
            @input="typeField(`offset-${doc.document_id}`, offsetText(doc), $event)"
            @keydown.enter="commitOffset(doc)"
            @keydown.esc="revert(`offset-${doc.document_id}`)"
            @blur="commitOffset(doc)"
          />
          頁
        </label>
        <template v-if="doc.offset === null || doc.offset_check">
          <span class="tag" :data-testid="`offset-pending-${doc.document_id}`">待確認</span>
          <button
            type="button"
            class="icon-btn"
            aria-label="確認位移"
            title="確認位移"
            :data-testid="`offset-confirm-${doc.document_id}`"
            @click="confirmOffset(doc)"
          >
            <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" focusable="false">
              <path d="M5 13l4 4L19 7" />
            </svg>
          </button>
        </template>
        <span v-if="doc.other_recordings > 0" class="muted" :data-testid="`shared-${doc.document_id}`"
          >另有 {{ doc.other_recordings }} 筆錄音共用</span
        >
        <button
          v-if="multi && i > 0"
          type="button"
          class="icon-btn"
          aria-label="上移"
          title="上移"
          :data-testid="`doc-up-${doc.document_id}`"
          @click="moveUp(i)"
        >
          <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" focusable="false">
            <path d="M12 19V5" />
            <path d="M6 11l6-6 6 6" />
          </svg>
        </button>
        <button
          type="button"
          class="icon-btn"
          aria-label="解除"
          title="解除"
          :data-testid="`unlink-${doc.document_id}`"
          @click="unlinking = doc"
        >
          <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" focusable="false">
            <path d="M6 6l12 12" />
            <path d="M18 6L6 18" />
          </svg>
        </button>
      </li>
    </ul>

    <div class="bar">
      <button type="button" data-testid="add-documents" @click="emit('add-documents')">加入講義</button>
      <button
        type="button"
        data-testid="add-mark"
        :disabled="currentIndex === null || !target"
        @click="add"
      >
        在目前句新增
      </button>
      <button type="button" class="primary" data-testid="editor-done" @click="emit('done')">完成</button>
    </div>
    <p v-if="actionError" class="error" data-testid="editor-error">{{ actionError }}</p>

    <div class="panes">
      <PagePane v-if="previewProps && narrow" class="preview" v-bind="previewProps" />
      <ul class="rows">
        <template v-for="entry in entries" :key="entry.key">
          <li v-if="'range' in entry" class="range" :data-testid="entry.key">
            <span
              >{{ formatMs(entry.range.from_ms) }} 起用
              {{ docOf(entry.range.document_id)?.title }}</span
            >
            <template v-if="entry.range.check_reason">
              <span class="tag">待確認</span>
              <span class="muted" :data-testid="`${entry.key}-reason`">{{
                REASONS[entry.range.check_reason]
              }}</span>
              <button
                type="button"
                class="icon-btn"
                aria-label="確認"
                title="確認"
                :data-testid="`${entry.key}-confirm`"
                @click="confirmOneRange(entry.range)"
              >
                <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" focusable="false">
                  <path d="M5 13l4 4L19 7" />
                </svg>
              </button>
            </template>
            <button
              type="button"
              class="icon-btn"
              aria-label="移除"
              title="移除"
              :data-testid="`${entry.key}-delete`"
              @click="removeRange(entry.range)"
            >
              <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" focusable="false">
                <path d="M6 6l12 12" />
                <path d="M18 6L6 18" />
              </svg>
            </button>
          </li>
          <li
            v-else
            :class="{ selected: entry.mark.id === selectedId }"
            :data-testid="entry.key"
            @click="select(entry.mark)"
          >
            <button
              type="button"
              class="time"
              :data-testid="`${entry.key}-time`"
              @click="emit('seek', entry.mark.start_ms)"
            >
              {{ formatMs(entry.mark.start_ms) }}
            </button>
            <span class="text">{{ entry.mark.cue_text }}</span>
            <input
              class="number"
              type="number"
              aria-label="頁碼"
              :data-testid="`${entry.key}-page`"
              :min="minPrintedPage(docOf(entry.mark.document_id)?.offset ?? null)"
              :max="
                printedPageOf(
                  docOf(entry.mark.document_id)?.page_count ?? 1,
                  docOf(entry.mark.document_id)?.offset ?? null,
                )
              "
              :value="drafts[entry.key]?.value ?? String(entry.mark.printed_page)"
              @focus="focusPage(entry.mark)"
              @input="typeField(entry.key, String(entry.mark.printed_page), $event)"
              @keydown.enter="commitPage(entry.mark)"
              @keydown.esc="revert(entry.key)"
              @blur="commitPage(entry.mark)"
            />
            <span v-if="entry.mark.printed_page < 1" class="muted" :data-testid="`${entry.key}-pdf`">{{
              pageLabel(entry.mark.printed_page, entry.mark.pdf_page)
            }}</span>
            <template v-if="multi">
              <select
                class="doc"
                aria-label="講義"
                :data-testid="`${entry.key}-doc`"
                :value="entry.mark.document_id"
                @change="chooseDocument(entry.mark, $event)"
              >
                <option v-for="d in links.documents" :key="d.document_id" :value="d.document_id">
                  {{ d.title }}
                </option>
              </select>
              <button
                type="button"
                :data-testid="`${entry.key}-from`"
                :disabled="entry.mark.cue_index === null"
                @click="useFromHere(entry.mark)"
              >
                這句之後都用這份
              </button>
            </template>
            <template v-if="entry.mark.check_reason || entry.mark.out_of_range">
              <span class="tag" :data-testid="`${entry.key}-pending`">待確認</span>
              <span class="muted" :data-testid="`${entry.key}-reason`">{{
                entry.mark.out_of_range
                  ? `超出範圍(共 ${docOf(entry.mark.document_id)?.page_count} 頁)`
                  : REASONS[entry.mark.check_reason!]
              }}</span>
              <button
                v-if="!entry.mark.out_of_range"
                type="button"
                class="icon-btn"
                aria-label="確認"
                title="確認"
                :data-testid="`${entry.key}-confirm`"
                @click="confirmMark(entry.mark)"
              >
                <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" focusable="false">
                  <path d="M5 13l4 4L19 7" />
                </svg>
              </button>
            </template>
            <button
              type="button"
              class="icon-btn"
              aria-label="刪除"
              title="刪除"
              :data-testid="`${entry.key}-delete`"
              @click="remove(entry.mark)"
            >
              <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" focusable="false">
                <path d="M4 7h16" />
                <path d="M9 7V4h6v3" />
                <path d="M6 7l1 13h10l1-13" />
              </svg>
            </button>
          </li>
        </template>
      </ul>
      <PagePane v-if="previewProps && !narrow" class="preview" v-bind="previewProps" />
    </div>

    <ConfirmDialog
      v-if="unlinking"
      :target="unlinkTarget"
      confirm-label="解除"
      @confirm="unlink"
      @cancel="unlinking = null"
    />
  </div>
</template>

<style scoped>
ul {
  list-style: none;
  margin: 0;
  padding: 0;
}
.docs li,
.bar,
.rows li {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  align-items: center;
}
.docs li {
  margin-bottom: 0.35rem;
}
.title {
  font-weight: 600;
  overflow-wrap: anywhere;
}
.bar {
  margin: 0.5rem 0;
}
.panes {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(0, 3fr);
  grid-template-rows: minmax(0, 1fr);
  gap: 0.75rem;
  flex: 1 1 0;
  min-height: 20rem;
}
.page-link-editor {
  display: flex;
  flex-direction: column;
}
.docs .number {
  width: 4rem;
}
.rows {
  min-height: 0;
  overflow-y: auto;
  border: 1px solid var(--line);
}
.rows li {
  padding: 0.35rem 0.5rem;
  border-bottom: 1px solid #eef0f2;
}
.rows li.selected {
  background: #fff1b8;
}
.range {
  background: var(--bar);
}
.text {
  flex: 1 1 12rem;
  min-width: 0;
  overflow-wrap: anywhere;
}
.number {
  width: 5rem;
}
.doc {
  min-width: 0;
  max-width: 12rem;
}
.muted {
  color: var(--muted);
}
.tag {
  font-size: 0.8rem;
  padding: 0 0.4rem;
  border-radius: 4px;
  background: #fff4d6;
}
.icon-btn {
  display: inline-flex;
  padding: 0.3rem 0.4rem;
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
@media (max-width: 760px) {
  /* 一份講義的列在 400px 寬放得下一行 */
  .docs li {
    column-gap: 0.35rem;
    font-size: 0.9rem;
  }
  .docs .number {
    width: 3.5rem;
  }
  .panes {
    display: flex;
    flex-direction: column;
    flex: none;
  }
  /* 清單很長時,選取列的圖仍看得到 */
  .panes > .preview {
    position: sticky;
    top: 4.6rem;
    z-index: 5;
    height: 45vh;
    background: var(--paper);
  }
  .rows {
    overflow: visible;
  }
  .rows input {
    scroll-margin-top: calc(45vh + 5.5rem);
  }
}
</style>
