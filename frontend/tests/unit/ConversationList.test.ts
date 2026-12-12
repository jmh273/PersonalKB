import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../../src/services/conversations', () => ({
  listConversations: vi.fn(),
  renameConversation: vi.fn(),
  deleteConversation: vi.fn(),
}))

import * as svc from '../../src/services/conversations'
import ConversationList from '../../src/components/ConversationList.vue'

const m = vi.mocked(svc)

function summary(id: number, title: string) {
  return { id, title, created_at: '2026-12-12T01:00:00+00:00', updated_at: '2026-12-12T02:00:00+00:00', turn_count: 1 }
}

async function mountList(props: { selectedId?: number | null; disabled?: boolean } = {}) {
  const w = mount(ConversationList, { props: { selectedId: null, ...props } })
  await flushPromises()
  return w
}

beforeEach(() => {
  vi.resetAllMocks()
  m.listConversations.mockResolvedValue([summary(3, '預算何時審查'), summary(4, '講座')])
})
afterEach(() => {
  vi.useRealTimers()
})

describe('ConversationList 搜尋', () => {
  it('去抖動:299 ms 未查、300 ms 查一次且參數為「預算」', async () => {
    const w = await mountList()
    expect(m.listConversations).toHaveBeenCalledTimes(1)
    vi.useFakeTimers()
    await w.get('[data-testid="conversation-search"]').setValue('預算')
    vi.advanceTimersByTime(299)
    expect(m.listConversations).toHaveBeenCalledTimes(1)
    vi.advanceTimersByTime(1)
    expect(m.listConversations).toHaveBeenCalledTimes(2)
    expect(m.listConversations).toHaveBeenLastCalledWith('預算')
  })

  it('連續輸入:舊計時器被取消,只查詢一次且用最後的字', async () => {
    const w = await mountList()
    vi.useFakeTimers()
    const input = w.get('[data-testid="conversation-search"]')
    await input.setValue('預')
    vi.advanceTimersByTime(200)
    await input.setValue('預算')
    vi.advanceTimersByTime(200)
    await input.setValue('預算審')
    vi.advanceTimersByTime(300)
    expect(m.listConversations).toHaveBeenCalledTimes(2) // 掛載一次 + 去抖動後一次
    expect(m.listConversations).toHaveBeenLastCalledWith('預算審')
    expect(m.listConversations).not.toHaveBeenCalledWith('預')
    expect(m.listConversations).not.toHaveBeenCalledWith('預算')
  })

  it('清單為空且有搜尋字 → 沒有符合的對話;沒有搜尋字不顯示', async () => {
    m.listConversations.mockResolvedValue([])
    const w = await mountList()
    expect(w.find('[data-testid="list-empty"]').exists()).toBe(false)
    vi.useFakeTimers()
    await w.get('[data-testid="conversation-search"]').setValue('不存在')
    vi.advanceTimersByTime(300)
    vi.useRealTimers()
    await flushPromises()
    expect(w.get('[data-testid="list-empty"]').text()).toBe('沒有符合的對話')
  })
})

describe('ConversationList 改名', () => {
  async function startRename() {
    const w = await mountList()
    await w.get('[data-testid="conversation-rename-3"]').trigger('click')
    return w
  }

  it('Enter 確認 → renameConversation(3, 新標題)', async () => {
    m.renameConversation.mockResolvedValue(summary(3, '新標題'))
    const w = await startRename()
    await w.get('[data-testid="rename-input"]').setValue('新標題')
    await w.get('[data-testid="rename-input"]').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(m.renameConversation).toHaveBeenCalledWith(3, '新標題')
    expect(w.find('[data-testid="rename-input"]').exists()).toBe(false)
    expect(w.emitted('renamed')![0]).toEqual([3, '新標題'])
  })

  it('Esc 取消 → 不呼叫', async () => {
    const w = await startRename()
    await w.get('[data-testid="rename-input"]').setValue('新標題')
    await w.get('[data-testid="rename-input"]').trigger('keydown', { key: 'Escape' })
    expect(m.renameConversation).not.toHaveBeenCalled()
    expect(w.find('[data-testid="rename-input"]').exists()).toBe(false)
  })

  it('後端拒絕 → 顯示原因並維持編輯', async () => {
    m.renameConversation.mockRejectedValue(new Error('標題不可為空'))
    const w = await startRename()
    await w.get('[data-testid="rename-input"]').setValue('   ')
    await w.get('[data-testid="rename-input"]').trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(w.get('[data-testid="rename-error"]').text()).toBe('標題不可為空')
    expect(w.find('[data-testid="rename-input"]').exists()).toBe(true)
  })
})

describe('ConversationList 刪除', () => {
  it('取消 → 不呼叫;確認 → 呼叫並發出 deleted', async () => {
    m.deleteConversation.mockResolvedValue(undefined)
    const w = await mountList()
    await w.get('[data-testid="conversation-delete-3"]').trigger('click')
    expect(w.get('[data-testid="confirm-target"]').text()).toBe('預算何時審查')
    expect(w.get('[data-testid="confirm-ok"]').text()).toBe('刪除')
    await w.get('[data-testid="confirm-cancel"]').trigger('click')
    expect(m.deleteConversation).not.toHaveBeenCalled()
    expect(w.find('[data-testid="confirm-target"]').exists()).toBe(false)

    await w.get('[data-testid="conversation-delete-3"]').trigger('click')
    await w.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(m.deleteConversation).toHaveBeenCalledWith(3)
    expect(w.emitted('deleted')![0]).toEqual([3])
  })
})

describe('ConversationList 選取與停用', () => {
  it('點清單發出 select;disabled 時不發出且按鈕停用', async () => {
    const w = await mountList()
    await w.get('[data-testid="conversation-pick-3"]').trigger('click')
    expect(w.emitted('select')![0]).toEqual([3])
    const d = await mountList({ disabled: true })
    await d.get('[data-testid="conversation-pick-3"]').trigger('click')
    expect(d.emitted('select')).toBeUndefined()
    for (const id of ['new-conversation', 'conversation-rename-3', 'conversation-delete-3']) {
      expect(d.get(`[data-testid="${id}"]`).attributes('disabled')).toBeDefined()
    }
  })

  it('選取中的項目有標示(不是強調色)', async () => {
    const w = await mountList({ selectedId: 4 })
    expect(w.get('[data-testid="conversation-4"]').classes()).toContain('selected')
    expect(w.get('[data-testid="conversation-3"]').classes()).not.toContain('selected')
  })
})

// (g) 停用時兩顆圖示按鈕仍有 disabled:已由上面「點清單發出 select;disabled 時不發出且按鈕停用」涵蓋,不重寫。
describe('ConversationList 圖示按鈕與版面結構(ask-layout-scroll)', () => {
  it('改名、刪除是只有圖示的按鈕:無文字、aria-label 與 title、svg 對輔助技術隱藏、無外部圖', async () => {
    const w = await mountList()
    for (const [kind, label] of [
      ['rename', '改名'],
      ['delete', '刪除'],
    ] as const) {
      const btn = w.get(`[data-testid="conversation-${kind}-3"]`)
      expect(btn.text()).toBe('')
      expect(btn.attributes('aria-label')).toBe(label)
      expect(btn.attributes('title')).toBe(label)
      expect(btn.find('svg[aria-hidden="true"]').exists()).toBe(true)
      for (const tag of ['img', 'i', 'use']) {
        expect(btn.find(tag).exists(), `${kind} 不應含 ${tag}`).toBe(false)
      }
    }
  })

  it('標題、改名、刪除在同一個 .row 內,順序為 pick → 改名 → 刪除,按鈕不在 pick 之內', async () => {
    const w = await mountList()
    const row = w.get('[data-testid="conversation-3"] .row').element
    const pick = w.get('[data-testid="conversation-pick-3"]').element
    const rename = w.get('[data-testid="conversation-rename-3"]').element
    const del = w.get('[data-testid="conversation-delete-3"]').element
    for (const el of [pick, rename, del]) expect(row.contains(el)).toBe(true)
    expect(pick.contains(rename)).toBe(false)
    expect(pick.contains(del)).toBe(false)
    expect(pick.compareDocumentPosition(rename) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(rename.compareDocumentPosition(del) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('可捲清單 ul 只含各列,不含「新對話」與搜尋框', async () => {
    const w = await mountList()
    const items = w.get('[data-testid="conversation-items"]')
    expect(items.element.tagName).toBe('UL')
    expect(items.element.contains(w.get('[data-testid="conversation-3"]').element)).toBe(true)
    expect(items.element.contains(w.get('[data-testid="conversation-4"]').element)).toBe(true)
    expect(items.element.contains(w.get('[data-testid="new-conversation"]').element)).toBe(false)
    expect(items.element.contains(w.get('[data-testid="conversation-search"]').element)).toBe(false)
  })
})
