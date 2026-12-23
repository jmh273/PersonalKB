// 講義跟隨播放位置(page-links design D9)。目前是哪一筆頁次沿用 useCueSync:
// 第二個實例,句子換成「可用頁次」。與字幕的跟隨各自獨立。
import { computed, ref, shallowRef, watch } from 'vue'
import type { PageLinksRead } from '../services/pageLinks'
import { useCueSync, type CueSyncOptions } from './useCueSync'

export interface PageRef {
  documentId: number
  page: number // PDF 頁
}

export interface PageFollowOptions {
  links: () => PageLinksRead | null
  getTimeMs: () => number
  schedule?: CueSyncOptions['schedule']
  cancel?: CueSyncOptions['cancel']
}

function same(a: PageRef | null, b: PageRef | null): boolean {
  return a?.documentId === b?.documentId && a?.page === b?.page
}

export function usePageFollow(options: PageFollowOptions) {
  // 超出範圍的不讓講義翻頁
  const usable = computed(() => (options.links()?.marks ?? []).filter((m) => !m.out_of_range))
  const sync = useCueSync({
    cues: () => usable.value,
    getTimeMs: options.getTimeMs,
    schedule: options.schedule,
    cancel: options.cancel,
  })

  const target = computed<PageRef | null>(() => {
    const main = options.links()?.documents[0]
    if (!main) return null
    const index = sync.currentIndex.value
    const mark = index === null ? undefined : usable.value[index]
    return mark
      ? { documentId: mark.document_id, page: mark.pdf_page }
      : { documentId: main.document_id, page: 1 }
  })
  const upcoming = computed<PageRef | null>(() => {
    const index = sync.currentIndex.value
    const mark = usable.value[index === null ? 0 : index + 1]
    return mark ? { documentId: mark.document_id, page: mark.pdf_page } : null
  })

  const shown = shallowRef<PageRef | null>(null)
  const following = ref(true)
  // 畫面上的頁是不是使用者翻的(翻頁的請求要延後)
  const byUser = ref(false)
  let editing = false
  // 每份 PDF 本次播放最後看的頁
  const lastSeen = new Map<number, number>()

  function show(next: PageRef | null, user: boolean): void {
    byUser.value = user
    if (next) lastSeen.set(next.documentId, next.page)
    if (!same(shown.value, next)) shown.value = next
  }

  function returnToCurrent(): void {
    following.value = true
    show(target.value, false)
  }

  function turnTo(documentId: number, page: number): void {
    const next = { documentId, page }
    following.value = same(next, target.value)
    show(next, true)
  }

  function selectDocument(documentId: number): void {
    turnTo(documentId, lastSeen.get(documentId) ?? 1)
  }

  function setEditing(value: boolean): void {
    if (editing === value) return
    editing = value
    if (!value) returnToCurrent()
  }

  // 頁次重新載入:索引重算;畫面上的那份可能被解除、頁數可能變少
  watch(
    () => options.links(),
    (links) => {
      sync.seeked()
      const current = shown.value
      if (!current) return
      const doc = links?.documents.find((d) => d.document_id === current.documentId)
      if (!doc) returnToCurrent()
      else if (current.page > doc.page_count) {
        show({ documentId: doc.document_id, page: doc.page_count }, false)
      }
    },
    { flush: 'sync' },
  )

  watch(
    () => (target.value ? `${target.value.documentId}:${target.value.page}` : ''),
    () => {
      if (editing) return
      if (!target.value || !shown.value || following.value) returnToCurrent()
      else if (same(shown.value, target.value)) following.value = true
    },
    { immediate: true },
  )

  const showReturn = computed(() => !following.value && usable.value.length > 0)

  return {
    target,
    upcoming,
    shown,
    following,
    byUser,
    showReturn,
    turnTo,
    selectDocument,
    returnToCurrent,
    // 點句跳播:呼叫端改完播放位置並 seeked() 之後
    cueSeek: returnToCurrent,
    setEditing,
    play: sync.play,
    pause: sync.pause,
    seeked: sync.seeked,
  }
}
