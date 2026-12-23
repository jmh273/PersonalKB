// 辨識狀態的讀取與輪詢(pdf-ocr design D12):只有排隊或辨識中才每 2 秒重讀。
import { computed, onBeforeUnmount, ref } from 'vue'
import {
  getRecognitionStatus,
  type RecognitionItem,
  type RecognitionStatus,
} from '../services/recognition'

const POLL_MS = 2000

// onFinished:上一次還在排隊或辨識中、這一次不是了的項目
export function useRecognitionStatus(onFinished: (itemIds: number[]) => void = () => undefined) {
  const status = ref<RecognitionStatus | null>(null)
  const error = ref('')
  let timer: ReturnType<typeof setTimeout> | null = null
  let alive = true
  let latest = 0

  const items = computed(() => {
    const map: Record<number, RecognitionItem> = {}
    for (const entry of status.value?.items ?? []) map[entry.item_id] = entry
    return map
  })

  function activeIds(): number[] {
    return (status.value?.items ?? [])
      .filter((entry) => entry.state === 'queued' || entry.state === 'running')
      .map((entry) => entry.item_id)
  }

  function stop(): void {
    if (timer !== null) clearTimeout(timer)
    timer = null
  }

  async function refresh(): Promise<void> {
    stop()
    const mine = ++latest
    const before = activeIds()
    try {
      const next = await getRecognitionStatus()
      if (!alive || mine !== latest) return
      status.value = next
      error.value = ''
    } catch (e) {
      if (!alive || mine !== latest) return
      // 保留上一次的狀態;原本在輪詢的話下一次再試
      error.value = e instanceof Error ? e.message : String(e)
    }
    const active = activeIds()
    const finished = before.filter((id) => !active.includes(id))
    if (finished.length) onFinished(finished)
    if (active.length) timer = setTimeout(() => void refresh(), POLL_MS)
  }

  onBeforeUnmount(() => {
    alive = false
    stop()
  })

  return { status, items, error, refresh }
}
