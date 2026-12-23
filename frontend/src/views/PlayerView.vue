<script setup lang="ts">
import Breadcrumb from '../components/Breadcrumb.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import PageLinkEditor from '../components/PageLinkEditor.vue'
import PagePane from '../components/PagePane.vue'
import PdfPicker from '../components/PdfPicker.vue'
import TranscriptList, { type CuePage } from '../components/TranscriptList.vue'
import { useCueSync } from '../composables/useCueSync'
import { useNarrow } from '../composables/useNarrow'
import { usePageFollow } from '../composables/usePageFollow'
import { usePageLinks } from '../composables/usePageLinks'
import { audioUrl, getItem, getTranscript } from '../services/api'
import type { Item, Transcript } from '../services/api'
import { linkDocuments } from '../services/pageLinks'
import { useLibraryStore } from '../stores/library'
import { marksByCue, pageLabel, pendingCount } from '../utils/pageLinks'
import { parsePlayTime } from '../utils/playParams'

const SPEEDS = [0.75, 1, 1.25, 1.5, 2]

const route = useRoute()
const router = useRouter()
const store = useLibraryStore()

const itemId = computed(() => Number(route.params.id))
const item = ref<Item | null>(null)
const transcript = ref<Transcript | null>(null)
const loadError = ref('')
const audio = ref<HTMLAudioElement | null>(null)
const list = ref<InstanceType<typeof TranscriptList> | null>(null)
const rate = ref(1)
const menuOpen = ref(false)
const confirmingDelete = ref(false)
const following = ref(true)
const showReturn = ref(false)
let startTimeApplied = false
let mounted = true

// 等回應期間使用者可能已離開或換到另一筆:回來後先確認,才動路由與畫面
function stillOn(id: number): boolean {
  return mounted && itemId.value === id
}

const sync = useCueSync({
  cues: () => transcript.value?.cues ?? null,
  getTimeMs: () => (audio.value?.currentTime ?? 0) * 1000,
  onChange: (index) => {
    if (index === null) return
    if (following.value) {
      list.value?.scrollToIndex(index)
    } else {
      void nextTick(checkVisible)
    }
  },
})

// 講義:頁次連結、跟隨(與字幕的跟隨各自獨立)
const pageLinks = usePageLinks(() => itemId.value)
const links = pageLinks.links
const follow = usePageFollow({
  links: () => links.value,
  getTimeMs: () => (audio.value?.currentTime ?? 0) * 1000,
})
const linked = computed(() => !!links.value?.documents.length)
const editing = computed(() => linked.value && route.query.edit === 'pages')
// 窄畫面講義在上、寬畫面在右:DOM 順序跟著視覺順序
const narrow = useNarrow()
const paneProps = computed(() => {
  if (!linked.value || editing.value || !links.value) return null
  return {
    documents: links.value.documents,
    view: follow.shown.value,
    delayed: follow.byUser.value,
    upcoming: follow.upcoming.value,
    nav: true,
    showReturn: follow.showReturn.value,
    onTurn: (page: number) => follow.turnTo(follow.shown.value!.documentId, page),
    onSelect: follow.selectDocument,
    onReturn: follow.returnToCurrent,
  }
})
const pending = computed(() => (links.value ? pendingCount(links.value) : 0))

// 一次建好,不逐句搜尋;沒有連結時不傳,字幕清單與原本相同
const cuePages = computed(() => {
  const data = links.value
  const cues = transcript.value?.cues
  if (!data?.documents.length || !cues) return undefined
  const out = new Map<number, CuePage[]>()
  for (const [index, marks] of marksByCue(data.marks, cues)) {
    out.set(
      index,
      marks.map((mark) => ({
        id: mark.id,
        documentId: mark.document_id,
        pdfPage: mark.pdf_page,
        label: pageLabel(mark.printed_page, mark.pdf_page),
        disabled: mark.out_of_range,
      })),
    )
  }
  return out
})

watch(editing, async (value) => {
  follow.setEditing(value)
  if (value) return
  // 字幕清單重新掛上:捲回目前句
  await nextTick()
  returnToCurrent()
})

// 沒有連結可修(含解除最後一份):拿掉 ?edit=pages
watch(
  () => [links.value !== null && !linked.value, route.query.edit] as const,
  ([nothing, edit]) => {
    if (nothing && edit === 'pages') setEdit(false, true)
  },
)

function setEdit(on: boolean, replace = false): void {
  const query = { ...route.query }
  if (on) query.edit = 'pages'
  else delete query.edit
  void router[replace ? 'replace' : 'push']({ query })
}

// 選擇講義
const picking = ref(false)
const linking = ref(false)
const linkError = ref('')

function openPicker(): void {
  menuOpen.value = false
  linkError.value = ''
  picking.value = true
}

async function link(documentIds: number[]): Promise<void> {
  const id = itemId.value
  linking.value = true
  const error = await pageLinks.write(() => linkDocuments(id, documentIds))
  if (!stillOn(id)) return
  linking.value = false
  linkError.value = error
  if (error) return
  picking.value = false
  if (route.query.edit !== 'pages') setEdit(true)
}

// 換到另一筆:開著的對話框是上一筆的
watch(itemId, () => {
  picking.value = false
  linking.value = false
  confirmingDelete.value = false
  menuOpen.value = false
})

function play(): void {
  sync.play()
  follow.play()
}

function pause(): void {
  sync.pause()
  follow.pause()
}

function seeked(): void {
  sync.seeked()
  follow.seeked()
}

// 沒跟隨時,換句後目前句若已在可視範圍內,按鈕就不該存在
function checkVisible(): void {
  const index = sync.currentIndex.value
  if (index === null || !showReturn.value) return
  if (!list.value?.isIndexOutOfView(index)) {
    showReturn.value = false
    following.value = true
  }
}

async function load(): Promise<void> {
  loadError.value = ''
  const id = itemId.value
  try {
    const loadedItem = await getItem(id)
    if (!stillOn(id)) return
    if (loadedItem.kind === 'document') {
      // 文件沒有音訊與逐字稿:轉到檢視頁
      await router.replace(`/items/${loadedItem.id}/view`)
      return
    }
    item.value = loadedItem
    // 不等它:字幕不因講義讀得慢或讀不到而卡住
    void pageLinks.load()
    transcript.value = await getTranscript(itemId.value)
  } catch (e) {
    loadError.value = e instanceof Error ? e.message : String(e)
  }
}

onMounted(async () => {
  await Promise.all([load(), store.loadCategories().catch(() => undefined)])
})
onBeforeUnmount(() => {
  mounted = false
  pause()
})

watch(rate, (value) => {
  if (audio.value) audio.value.playbackRate = value
})

function tryPlay(): void {
  const el = audio.value
  if (!el) return
  try {
    // 瀏覽器不允許自動播放時 play() 會被拒:停在原位,不顯示錯誤
    void Promise.resolve(el.play()).catch(() => undefined)
  } catch {
    // 同上
  }
}

function onLoadedMetadata(): void {
  const el = audio.value
  if (!el || startTimeApplied) return
  startTimeApplied = true
  const raw = route.query.t
  const t = parsePlayTime(Array.isArray(raw) ? raw[0] : raw)
  // 超過錄音長度時忽略
  if (t === null || (Number.isFinite(el.duration) && t > el.duration)) return
  el.currentTime = t
  seeked()
  tryPlay()
}

function skip(deltaSeconds: number): void {
  const el = audio.value
  if (!el) return
  const max = Number.isFinite(el.duration) ? el.duration : Infinity
  el.currentTime = Math.min(Math.max(el.currentTime + deltaSeconds, 0), max)
}

function seekToCue(startMs: number): void {
  const el = audio.value
  if (!el) return
  el.currentTime = startMs / 1000
  seeked()
  follow.cueSeek()
  following.value = true
  showReturn.value = false
  tryPlay()
}

function onUserScroll(): void {
  const index = sync.currentIndex.value
  if (index === null) return
  if (list.value?.isIndexOutOfView(index)) {
    following.value = false
    showReturn.value = true
  } else if (showReturn.value) {
    showReturn.value = false
    following.value = true
  }
}

function returnToCurrent(): void {
  const index = sync.currentIndex.value
  if (index !== null) list.value?.scrollToIndex(index)
  following.value = true
  showReturn.value = false
}

async function changeCategory(event: Event): Promise<void> {
  const categoryId = Number((event.target as HTMLSelectElement).value)
  if (!item.value || !Number.isInteger(categoryId) || categoryId === item.value.category_id) return
  const id = itemId.value
  const moved = await store.moveItem(item.value.id, categoryId)
  if (!stillOn(id)) return
  if (moved) item.value = moved
  menuOpen.value = false
}

async function confirmDelete(): Promise<void> {
  confirmingDelete.value = false
  if (!item.value) return
  const id = itemId.value
  const deleted = await store.removeItem(item.value.id)
  if (deleted && stillOn(id)) await router.push('/')
}

const error = computed(() => loadError.value || store.error)
</script>

<template>
  <div class="player" :class="{ linked: linked && !editing, editing }">
    <Breadcrumb current="播放錄音" />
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
            <button
              v-if="transcript?.cues?.length && links && !linked"
              type="button"
              data-testid="link-docs-btn"
              @click="openPicker"
            >
              連結講義
            </button>
            <button type="button" data-testid="delete-btn" @click="confirmingDelete = true; menuOpen = false">
              刪除
            </button>
          </div>
        </span>
        <button
          v-if="linked"
          type="button"
          class="edit-pages"
          aria-label="編輯頁次"
          title="編輯頁次"
          data-testid="page-edit-btn"
          :disabled="editing"
          @click="setEdit(true)"
        >
          <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" focusable="false">
            <path d="M4 20h4L19 9l-4-4L4 16z" />
            <path d="M13 7l4 4" />
          </svg>
          <span v-if="pending" class="tag" data-testid="page-pending">{{ pending }}</span>
        </button>
        <span v-if="!transcript?.cues?.length" class="tag" data-testid="tag-untimed">沒有時間對應</span>
      </header>

      <audio
        ref="audio"
        data-testid="audio"
        controls
        preload="metadata"
        :src="audioUrl(item.id)"
        @loadedmetadata="onLoadedMetadata"
        @play="play"
        @pause="pause"
        @ended="pause"
        @seeked="seeked"
      />

      <div class="controls">
        <button type="button" data-testid="back5" @click="skip(-5)">-5 秒</button>
        <button type="button" data-testid="forward5" @click="skip(5)">+5 秒</button>
        <select v-model.number="rate" data-testid="rate">
          <option v-for="speed in SPEEDS" :key="speed" :value="speed">{{ speed }}x</option>
        </select>
      </div>

      <p v-if="pageLinks.loadError.value" class="error" data-testid="links-error">
        {{ pageLinks.loadError.value }}
      </p>

      <PagePane v-if="paneProps && narrow" class="doc-pane" v-bind="paneProps" />

      <PageLinkEditor
        v-if="editing && links"
        :recording-id="item.id"
        :links="links"
        :cues="transcript?.cues ?? null"
        :current-index="sync.currentIndex.value"
        :target="follow.target.value"
        :write="pageLinks.write"
        :set-offset="pageLinks.setOffset"
        @seek="seekToCue"
        @done="setEdit(false)"
        @add-documents="openPicker"
      />
      <div v-else-if="transcript" class="transcript-wrap">
        <TranscriptList
          ref="list"
          :cues="transcript.cues"
          :lines="transcript.lines"
          :current-index="sync.currentIndex.value"
          :pages="cuePages"
          @seek="seekToCue"
          @page="follow.turnTo"
          @user-scroll="onUserScroll"
        />
        <button
          v-if="showReturn"
          type="button"
          class="return"
          data-testid="return-btn"
          @click="returnToCurrent"
        >
          回到目前位置
        </button>
      </div>

      <PagePane v-if="paneProps && !narrow" class="doc-pane" v-bind="paneProps" />

      <PdfPicker
        v-if="picking"
        :category-id="item.category_id"
        :categories="store.categories"
        :excluded="(links?.documents ?? []).map((d) => d.document_id)"
        :busy="linking"
        :error="linkError"
        @confirm="link"
        @cancel="picking = false"
      />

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
.tag {
  font-size: 0.8rem;
  padding: 0 0.4rem;
  border-radius: 4px;
  background: #fff4d6;
}
audio {
  width: 100%;
  margin: 0.75rem 0 0.5rem;
}
.controls {
  display: flex;
  gap: 0.5rem;
  margin-bottom: 0.75rem;
}
.transcript-wrap {
  position: relative;
}
.return {
  position: absolute;
  right: 1rem;
  bottom: 1rem;
}
.edit-pages {
  display: inline-flex;
  gap: 0.35rem;
  align-items: center;
  padding: 0.3rem 0.5rem;
}
.edit-pages svg {
  fill: none;
  stroke: currentColor;
  stroke-width: 2;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.edit-pages:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
/* 已連結講義:整頁剛好一個視窗高(扣掉頂列與 app-main 的內距),最後一列吃掉剩下的高度。
   上方元素佔前 8 列(空列高度 0),所以不必估算它們有多高。 */
.player.linked,
.player.editing {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(0, 3fr);
  grid-template-rows: repeat(8, auto) minmax(20rem, 1fr);
  column-gap: 0.75rem;
  height: calc(100vh - 6.25rem);
  height: calc(100dvh - 6.25rem);
}
.player.editing {
  grid-template-rows: repeat(8, auto) minmax(min-content, 1fr);
}
.player.linked > *,
.player.editing > * {
  grid-column: 1 / -1;
}
.player.linked > .transcript-wrap,
.player.linked > .doc-pane,
.player.editing > .page-link-editor {
  grid-row: 9;
  min-height: 0;
}
.player.linked > .transcript-wrap {
  grid-column: 1;
}
.player.linked > .doc-pane {
  grid-column: 2;
}
.player.linked > .transcript-wrap :deep(.transcript) {
  box-sizing: border-box;
  height: 100%;
  max-height: 100%;
}
/* 放不下:上圖下文 */
@media (max-width: 760px) {
  .player.linked,
  .player.editing {
    display: block;
    height: auto;
  }
  .player.linked > .doc-pane {
    height: 45vh;
  }
  /* 捲到底時講義與字幕同時看得到 */
  .player.linked > .transcript-wrap {
    height: calc(55vh - 5rem);
    min-height: 16rem;
  }
}
</style>
