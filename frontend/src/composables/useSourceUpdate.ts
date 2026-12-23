// 「更新」前的預先檢查與確認(pdf-ocr design D8、D12);資料頁清單與文件匯入頁共用。
import { onBeforeUnmount, ref } from 'vue'
import { previewUpdate } from '../services/api'
import { formatPageList } from '../utils/format'

export interface PendingUpdate {
  id: number
  // 確認框寫的對象
  target: string
  lost: number[]
}

export function useSourceUpdate(
  update: (id: number, lostEditedPages?: number[]) => Promise<void>,
  onError: (message: string) => void,
) {
  const pending = ref<PendingUpdate | null>(null)
  // 正在比對的項目
  const checking = ref<number | null>(null)
  let alive = true

  // editedPages:已知的數字直接用(為 0 時確認框立刻出現),否則先問
  async function ask(
    id: number,
    title: string,
    editedPages: number | (() => Promise<number>),
  ): Promise<void> {
    if (checking.value !== null) return
    if (typeof editedPages === 'number' && !(editedPages > 0)) {
      pending.value = { id, target: title, lost: [] }
      return
    }
    checking.value = id
    try {
      const count = typeof editedPages === 'number' ? editedPages : await editedPages()
      const lost = count > 0 ? (await previewUpdate(id)).lost_edited_pages : []
      if (!alive) return
      pending.value = {
        id,
        lost,
        target: lost.length ? `${title}:${formatPageList(lost)}修正過的文字會清除` : title,
      }
    } catch (e) {
      if (alive) onError(e instanceof Error ? e.message : String(e))
    } finally {
      checking.value = null
    }
  }

  async function confirm(): Promise<void> {
    const target = pending.value
    pending.value = null
    if (target) await update(target.id, target.lost.length ? target.lost : undefined)
  }

  function cancel(): void {
    pending.value = null
  }

  onBeforeUnmount(() => {
    alive = false
  })

  return { pending, checking, ask, confirm, cancel }
}
