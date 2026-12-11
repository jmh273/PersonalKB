<script setup lang="ts">
import Breadcrumb from '../components/Breadcrumb.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import TranscriptList from '../components/TranscriptList.vue'
import { useCueSync } from '../composables/useCueSync'
import { audioUrl, getItem, getTranscript } from '../services/api'
import type { Item, Transcript } from '../services/api'
import { useLibraryStore } from '../stores/library'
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
  try {
    const loadedItem = await getItem(itemId.value)
    if (loadedItem.kind === 'document') {
      // 文件沒有音訊與逐字稿:轉到檢視頁
      await router.replace(`/items/${loadedItem.id}/view`)
      return
    }
    item.value = loadedItem
    transcript.value = await getTranscript(itemId.value)
  } catch (e) {
    loadError.value = e instanceof Error ? e.message : String(e)
  }
}

onMounted(async () => {
  await Promise.all([load(), store.loadCategories().catch(() => undefined)])
})
onBeforeUnmount(() => sync.pause())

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
  sync.seeked()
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
  sync.seeked()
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
  <div class="player">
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
            <button type="button" data-testid="delete-btn" @click="confirmingDelete = true; menuOpen = false">
              刪除
            </button>
          </div>
        </span>
        <span v-if="!transcript?.cues?.length" class="tag" data-testid="tag-untimed">沒有時間對應</span>
      </header>

      <audio
        ref="audio"
        data-testid="audio"
        controls
        preload="metadata"
        :src="audioUrl(item.id)"
        @loadedmetadata="onLoadedMetadata"
        @play="sync.play()"
        @pause="sync.pause()"
        @ended="sync.pause()"
        @seeked="sync.seeked()"
      />

      <div class="controls">
        <button type="button" data-testid="back5" @click="skip(-5)">-5 秒</button>
        <button type="button" data-testid="forward5" @click="skip(5)">+5 秒</button>
        <select v-model.number="rate" data-testid="rate">
          <option v-for="speed in SPEEDS" :key="speed" :value="speed">{{ speed }}x</option>
        </select>
      </div>

      <div v-if="transcript" class="transcript-wrap">
        <TranscriptList
          ref="list"
          :cues="transcript.cues"
          :lines="transcript.lines"
          :current-index="sync.currentIndex.value"
          @seek="seekToCue"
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
</style>
