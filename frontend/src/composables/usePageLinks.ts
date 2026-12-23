// 一筆錄音的頁次連結(page-links design D8、D11):回傳什麼就整份換掉。
// 寫入一筆接一筆送;寫入期間或之前發出的讀取回應一律丟掉。辨識中且位移非手動時每 2 秒重讀。
import { onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { getPageLinks, setPageOffset, type PageLinksRead } from '../services/pageLinks'

const POLL_MS = 2000

function message(e: unknown): string {
  return e instanceof Error ? e.message : String(e)
}

export function usePageLinks(recordingId: () => number) {
  const links = shallowRef<PageLinksRead | null>(null)
  const loadError = ref('')
  let timer: ReturnType<typeof setTimeout> | null = null
  let alive = true
  let reads = 0
  let writes = 0
  let pending = 0
  let queue: Promise<unknown> = Promise.resolve()
  // 換錄音加一:之前發出的讀寫回來都不再套用
  let epoch = 0

  function stop(): void {
    if (timer !== null) clearTimeout(timer)
    timer = null
  }

  function schedule(): void {
    stop()
    const recognizing = links.value?.documents.some((d) => d.recognizing && !d.offset_manual)
    if (alive && pending === 0 && recognizing) timer = setTimeout(() => void load(), POLL_MS)
  }

  watch(
    recordingId,
    () => {
      epoch++
      stop()
      links.value = null
      loadError.value = ''
    },
    { flush: 'sync' },
  )

  async function load(): Promise<void> {
    stop()
    const mine = ++reads
    const before = writes
    const at = epoch
    const stale = () =>
      !alive || at !== epoch || mine !== reads || before !== writes || pending > 0
    try {
      const next = await getPageLinks(recordingId())
      if (stale()) return
      links.value = next
      loadError.value = ''
    } catch (e) {
      if (stale()) return
      loadError.value = message(e)
    }
    schedule()
  }

  // 成功回空字串,失敗回原因
  function write(action: () => Promise<PageLinksRead>): Promise<string> {
    writes++
    pending++
    stop()
    const at = epoch
    const run = queue.then(async () => {
      try {
        const next = await action()
        if (alive && at === epoch) links.value = next
        return ''
      } catch (e) {
        // 換了錄音:舊的失敗原因不顯示在新的那一筆
        return at === epoch ? message(e) : ''
      } finally {
        pending--
        schedule()
      }
    })
    queue = run
    return run
  }

  // 位移端點回 204:寫完重讀整份
  function setOffset(documentId: number, offset: number | null): Promise<string> {
    const id = recordingId()
    return write(async () => {
      await setPageOffset(documentId, offset)
      return getPageLinks(id)
    })
  }

  onBeforeUnmount(() => {
    alive = false
    stop()
  })

  return { links, loadError, load, write, setOffset }
}

export type PageLinks = ReturnType<typeof usePageLinks>
