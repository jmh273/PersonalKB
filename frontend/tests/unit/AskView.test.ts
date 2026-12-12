import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../../src/services/api', () => ({ listCategories: vi.fn() }))
vi.mock('../../src/services/ask', () => ({ ask: vi.fn() }))
vi.mock('../../src/services/conversations', () => ({
  listConversations: vi.fn(),
  getConversation: vi.fn(),
  renameConversation: vi.fn(),
  deleteConversation: vi.fn(),
}))
vi.mock('../../src/services/settings', () => ({ getSettings: vi.fn() }))

import * as api from '../../src/services/api'
import * as askSvc from '../../src/services/ask'
import type { AskResult, Source, StoredSource, Turn } from '../../src/services/ask'
import * as convSvc from '../../src/services/conversations'
import * as settingsSvc from '../../src/services/settings'
import AskView from '../../src/views/AskView.vue'
import { FakeRecognition, fakeEnv } from './speechFakes'

const m = vi.mocked(askSvc)
const cats = vi.mocked(api)
const conv = vi.mocked(convSvc)
const settings = vi.mocked(settingsSvc)

const RouterLinkStub = {
  props: ['to'],
  template: '<a class="rl" :data-to="JSON.stringify(to)"><slot /></a>',
}

function src(over: Partial<Source> & { code: number }): Source {
  return {
    item_id: over.code * 10,
    title: `項目${over.code}`,
    category_name: '會議',
    timed: true,
    start_ms: 75500,
    end_ms: 80000,
    excerpt: `摘錄${over.code}`,
    kind: 'recording',
    doc_type: null,
    page: null,
    heading_path: null,
    line_from: null,
    line_to: null,
    ...over,
  }
}

// 由同一份輸入組出 turn(D11.3)
function result(over: Partial<AskResult> = {}): AskResult {
  const base = {
    status: 'answered' as const,
    answer: '預算[S1]週三[S2]。' as string | null,
    reason: null as string | null,
    sources: [src({ code: 1 }), src({ code: 2, timed: false, start_ms: null })],
    excluded_items: 0,
    cost_usd: 0.006 as number | null,
    ...over,
  }
  const turn: Turn = {
    id: 1,
    seq: 1,
    question: '預算何時審查',
    standalone_question: null,
    rewrite_fallback: false,
    category_ids: null,
    category_names: null,
    status: base.status,
    answer: base.answer,
    reason: base.reason,
    sources: base.sources.map((s): StoredSource => ({ ...s, available: true })),
    excluded_items: base.excluded_items,
    cost_usd: base.cost_usd,
    created_at: '2026-12-12T01:00:00+00:00',
  }
  return { ...base, conversation_id: 1, turn }
}

async function mountView() {
  cats.listCategories.mockResolvedValue([
    { id: 1, name: '會議', item_count: 2, has_graph: false },
    { id: 2, name: '講座', item_count: 1, has_graph: false },
  ])
  conv.listConversations.mockResolvedValue([])
  settings.getSettings.mockResolvedValue({
    key: { state: 'set', last4: 'abcd' },
    text_model: 'm',
    embedding_model: 'e',
    prices: [],
    kb_dir: { path: 'D:\\KB', source: 'default', item_count: 0 },
  })
  const wrapper = mount(AskView, { global: { stubs: { RouterLink: RouterLinkStub } } })
  await flushPromises()
  return wrapper
}

// 與 mountView 相同,但保留呼叫端先設好的 listConversations 回傳
async function mountView2() {
  cats.listCategories.mockResolvedValue([
    { id: 1, name: '會議', item_count: 2, has_graph: false },
    { id: 2, name: '講座', item_count: 1, has_graph: false },
  ])
  settings.getSettings.mockResolvedValue({
    key: { state: 'set', last4: 'abcd' },
    text_model: 'm',
    embedding_model: 'e',
    prices: [],
    kb_dir: { path: 'D:\\KB', source: 'default', item_count: 0 },
  })
  const wrapper = mount(AskView, { global: { stubs: { RouterLink: RouterLinkStub } } })
  await flushPromises()
  return wrapper
}

async function submit(wrapper: Awaited<ReturnType<typeof mountView>>, text = '預算何時審查') {
  await wrapper.get('[data-testid="question"]').setValue(text)
  await wrapper.get('form').trigger('submit')
  await flushPromises()
}

beforeEach(() => {
  vi.resetAllMocks()
})

describe('AskView 提問', () => {
  it('預設「全部」;送出帶 category_ids=null', async () => {
    m.ask.mockResolvedValue(result())
    const wrapper = await mountView()
    expect((wrapper.get('[data-testid="scope-all"]').element as HTMLInputElement).checked).toBe(true)
    await submit(wrapper)
    expect(m.ask).toHaveBeenCalledWith('預算何時審查', null)
  })

  it('空白問題 → 不呼叫', async () => {
    const wrapper = await mountView()
    await submit(wrapper, '   ')
    expect(m.ask).not.toHaveBeenCalled()
  })

  it('指定分類一個都沒勾 → 不呼叫並提示;勾了才送', async () => {
    m.ask.mockResolvedValue(result())
    const wrapper = await mountView()
    await wrapper.get('[data-testid="scope-some"]').setValue(true)
    await submit(wrapper)
    expect(m.ask).not.toHaveBeenCalled()
    expect(wrapper.get('[data-testid="need-category"]').text()).toBe('請選擇分類')
    await wrapper.get('[data-testid="scope-category-2"]').setValue(true)
    await submit(wrapper)
    expect(m.ask).toHaveBeenCalledWith('預算何時審查', [2])
    expect(wrapper.find('[data-testid="need-category"]').exists()).toBe(false)
  })

  it('請求中送出按鈕停用', async () => {
    let finish: (r: AskResult) => void = () => {}
    m.ask.mockReturnValue(new Promise((resolve) => (finish = resolve)))
    const wrapper = await mountView()
    await submit(wrapper)
    expect(wrapper.get('[data-testid="submit"]').attributes('disabled')).toBeDefined()
    finish(result())
    await flushPromises()
    expect(wrapper.get('[data-testid="submit"]').attributes('disabled')).toBeUndefined()
  })
})

describe('AskView 結果', () => {
  it('answered:代號是連結、出處依序、時間只在有時才顯示', async () => {
    m.ask.mockResolvedValue(result())
    const wrapper = await mountView()
    await submit(wrapper)
    const code2 = wrapper.get('[data-testid="code-S2"]')
    expect(JSON.parse(code2.attributes('data-to')!)).toEqual({ path: '/items/20/play' })
    const code1 = wrapper.get('[data-testid="code-S1"]')
    expect(JSON.parse(code1.attributes('data-to')!)).toEqual({
      path: '/items/10/play',
      query: { t: '75.5' },
    })
    const items = wrapper.findAll('[data-testid="source-list"] li')
    expect(items.map((li) => li.get('[data-testid="source-title"]').text())).toEqual(['項目1', '項目2'])
    expect(items[0]!.get('[data-testid="source-time"]').text()).toBe('1:15')
    expect(items[1]!.find('[data-testid="source-time"]').exists()).toBe(false)
  })

  it('本次費用預設收起;展開顯示;null → —', async () => {
    m.ask.mockResolvedValue(result())
    const wrapper = await mountView()
    await submit(wrapper)
    expect(wrapper.find('[data-testid="cost"]').exists()).toBe(false)
    await wrapper.get('[data-testid="cost-toggle"]').trigger('click')
    expect(wrapper.get('[data-testid="cost"]').text()).toBe('US$0.0060')

    m.ask.mockResolvedValue(result({ cost_usd: null }))
    await submit(wrapper)
    await wrapper.findAll('[data-testid="cost-toggle"]').at(-1)!.trigger('click')
    expect(wrapper.findAll('[data-testid="cost"]').at(-1)!.text()).toBe('—')
  })

  it('not_found → 找不到、沒有出處清單', async () => {
    m.ask.mockResolvedValue(result({ status: 'not_found', answer: null, sources: [] }))
    const wrapper = await mountView()
    await submit(wrapper)
    expect(wrapper.get('[data-testid="not-found"]').text()).toBe('知識庫裡找不到相關內容')
    expect(wrapper.find('[data-testid="source-list"]').exists()).toBe(false)
  })

  it('blocked → reason 與費用、沒有回答本文', async () => {
    m.ask.mockResolvedValue(
      result({ status: 'blocked', answer: null, reason: '回答引用了不存在的出處:S4', sources: [] }),
    )
    const wrapper = await mountView()
    await submit(wrapper)
    expect(wrapper.get('[data-testid="blocked"]').text()).toBe('回答引用了不存在的出處:S4')
    expect(wrapper.get('[data-testid="cost"]').text()).toBe('US$0.0060')
    expect(wrapper.find('[data-testid="answer-body"]').exists()).toBe(false)
  })

  it('excluded_items=1 → 1 筆未納入;0 → 不顯示', async () => {
    m.ask.mockResolvedValue(result({ excluded_items: 1 }))
    const wrapper = await mountView()
    await submit(wrapper)
    expect(wrapper.get('[data-testid="excluded"]').text()).toBe('1 筆未納入')
    m.ask.mockResolvedValue(result({ excluded_items: 0 }))
    await submit(wrapper)
    expect(wrapper.findAll('[data-testid="excluded"]').length).toBe(1)
    expect(wrapper.findAll('[data-testid="turn"]').at(-1)!.find('[data-testid="excluded"]').exists()).toBe(false)
  })

  it('service 拋錯 → 顯示 detail 原句', async () => {
    m.ask.mockRejectedValue(new Error('尚未設定 Gemini 金鑰,請到「設定」頁輸入金鑰。'))
    const wrapper = await mountView()
    await submit(wrapper)
    expect(wrapper.get('[data-testid="error"]').text()).toBe('尚未設定 Gemini 金鑰,請到「設定」頁輸入金鑰。')
  })

  it('送出第二題時第一題的回答保留、第二題在其下方', async () => {
    m.ask.mockResolvedValueOnce(result())
    const wrapper = await mountView()
    await submit(wrapper)
    expect(wrapper.find('[data-testid="answer-body"]').exists()).toBe(true)
    let finish: (r: AskResult) => void = () => {}
    m.ask.mockReturnValueOnce(new Promise((resolve) => (finish = resolve)))
    await submit(wrapper, '第二題')
    expect(wrapper.find('[data-testid="answer-body"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="source-list"]').exists()).toBe(true)
    expect(wrapper.findAll('[data-testid="turn"]').length).toBe(2)
    expect(wrapper.findAll('[data-testid="turn-question"]').at(-1)!.text()).toBe('第二題')
    expect(wrapper.get('[data-testid="turn-pending"]').text()).toBe('查詢中…')
    finish(result({ status: 'not_found', answer: null, sources: [] }))
    await flushPromises()
    expect(wrapper.findAll('[data-testid="turn"]').length).toBe(2)
    expect(wrapper.find('[data-testid="answer-body"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="not-found"]').exists()).toBe(true)
  })

  it('失敗後再問成功 → 錯誤被清掉', async () => {
    m.ask.mockRejectedValueOnce(new Error('連不上 Gemini'))
    const wrapper = await mountView()
    await submit(wrapper)
    m.ask.mockResolvedValueOnce(result())
    await submit(wrapper)
    expect(wrapper.find('[data-testid="error"]').exists()).toBe(false)
  })
})

describe('AskView 文件出處', () => {
  const docResult = () =>
    result({
      answer: '上限[S1]議程[S2]章節[S3]錄音[S4]。',
      sources: [
        src({ code: 1, kind: 'document', doc_type: 'pdf', item_id: 7, page: 7, timed: false, start_ms: null }),
        src({ code: 2, kind: 'document', doc_type: 'txt', item_id: 8, line_from: 12, line_to: 18, timed: false, start_ms: null }),
        src({ code: 3, kind: 'document', doc_type: 'docx', item_id: 9, heading_path: [], line_from: 4, line_to: 6, timed: false, start_ms: null }),
        src({ code: 4 }),
      ],
    })

  it('PDF 出處:顯示「第 7 頁」,連結是新分頁的 <a>,本文代號同一個 href', async () => {
    m.ask.mockResolvedValue(docResult())
    const wrapper = await mountView()
    await submit(wrapper)
    const li = wrapper.get('[data-testid="source-1"]')
    expect(li.get('[data-testid="source-location"]').text()).toBe('第 7 頁')
    const title = li.get('[data-testid="source-title"]')
    expect(title.element.tagName).toBe('A')
    expect(title.classes()).not.toContain('rl')
    expect(title.attributes('href')).toBe('/api/v1/items/7/original#page=7')
    expect(title.attributes('href')!.endsWith('#page=7')).toBe(true)
    expect(title.attributes('target')).toBe('_blank')
    const code = wrapper.get('[data-testid="code-S1"]')
    expect(code.element.tagName).toBe('A')
    expect(code.attributes('href')).toBe('/api/v1/items/7/original#page=7')
    expect(code.attributes('target')).toBe('_blank')
    expect(li.find('[data-testid="source-time"]').exists()).toBe(false)
  })

  it('txt 出處:RouterLink 的 to 為檢視頁與行號,顯示「第 12–18 行」', async () => {
    m.ask.mockResolvedValue(docResult())
    const wrapper = await mountView()
    await submit(wrapper)
    const li = wrapper.get('[data-testid="source-2"]')
    expect(li.get('[data-testid="source-location"]').text()).toBe('第 12–18 行')
    expect(JSON.parse(li.get('[data-testid="source-title"]').attributes('data-to')!)).toEqual({
      path: '/items/8/view',
      query: { from: '12', to: '18' },
    })
  })

  it('docx 標題路徑為空 → 沒有位置元素;錄音出處照舊顯示時間', async () => {
    m.ask.mockResolvedValue(docResult())
    const wrapper = await mountView()
    await submit(wrapper)
    expect(wrapper.find('[data-testid="source-3"] [data-testid="source-location"]').exists()).toBe(false)
    const rec = wrapper.get('[data-testid="source-4"]')
    expect(rec.get('[data-testid="source-time"]').text()).toBe('1:15')
    expect(rec.find('[data-testid="source-location"]').exists()).toBe(false)
  })
})

describe('AskView 頁首(app-shell)', () => {
  it('一級標題是「問答」', async () => {
    const wrapper = await mountView()
    const title = wrapper.get('[data-testid="page-title"]')
    expect(title.element.tagName).toBe('H1')
    expect(title.text()).toBe('問答')
  })
})

describe('AskView 對話(ask-conversations)', () => {
  function convResult(id: number, seq: number, question: string, over: Partial<Turn> = {}): AskResult {
    const r = result()
    return { ...r, conversation_id: id, turn: { ...r.turn, id: seq, seq, question, ...over } }
  }

  it('接續時 ask 的第三參數為第一次回應的 conversation_id', async () => {
    m.ask.mockResolvedValueOnce(convResult(7, 1, '預算何時審查'))
    const wrapper = await mountView()
    await submit(wrapper)
    expect(m.ask).toHaveBeenLastCalledWith('預算何時審查', null)
    m.ask.mockResolvedValueOnce(convResult(7, 2, '那是誰提的'))
    await submit(wrapper, '那是誰提的')
    expect(m.ask).toHaveBeenLastCalledWith('那是誰提的', null, 7)
  })

  it('成功後重讀清單', async () => {
    m.ask.mockResolvedValueOnce(convResult(7, 1, '預算何時審查'))
    const wrapper = await mountView()
    const before = conv.listConversations.mock.calls.length
    await submit(wrapper)
    expect(conv.listConversations.mock.calls.length).toBe(before + 1)
  })

  it('失敗時輸入框恢復原問題、沒有新增輪次、顯示原因', async () => {
    m.ask.mockResolvedValueOnce(convResult(7, 1, '預算何時審查'))
    const wrapper = await mountView()
    await submit(wrapper)
    m.ask.mockRejectedValueOnce(new Error('連不上 Gemini'))
    await submit(wrapper, '那是誰提的')
    expect(wrapper.findAll('[data-testid="turn"]').length).toBe(1)
    expect((wrapper.get('[data-testid="question"]').element as HTMLTextAreaElement).value).toBe('那是誰提的')
    expect(wrapper.get('[data-testid="error"]').text()).toBe('連不上 Gemini')
  })

  function oldConversation(lastIds: number[] | null) {
    const r = result()
    return {
      id: 9,
      title: '舊對話',
      created_at: '2026-12-01T01:00:00+00:00',
      updated_at: '2026-12-01T01:00:00+00:00',
      turns: [{ ...r.turn, id: 1, seq: 1, category_ids: lastIds, category_names: lastIds ? ['講座'] : null }],
    }
  }

  const summary = {
    id: 9,
    title: '舊對話',
    created_at: '2026-12-01T01:00:00+00:00',
    updated_at: '2026-12-01T01:00:00+00:00',
    turn_count: 1,
  }

  it('選取舊對話 → 顯示輪次、範圍恢復為最後一輪(分類仍在)', async () => {
    conv.listConversations.mockResolvedValue([summary])
    conv.getConversation.mockResolvedValue(oldConversation([2]))
    const w = await mountView2()
    await w.get('[data-testid="conversation-pick-9"]').trigger('click')
    await flushPromises()
    expect(conv.getConversation).toHaveBeenCalledWith(9)
    expect(w.findAll('[data-testid="turn"]').length).toBe(1)
    expect((w.get('[data-testid="scope-some"]').element as HTMLInputElement).checked).toBe(true)
    expect((w.get('[data-testid="scope-category-2"]').element as HTMLInputElement).checked).toBe(true)
    expect(w.find('[data-testid="scope-dropped"]').exists()).toBe(false)
  })

  it('舊範圍的分類都已不存在 → 全部並顯示提示;該輪旁仍顯示舊名稱', async () => {
    conv.listConversations.mockResolvedValue([summary])
    conv.getConversation.mockResolvedValue(oldConversation([99]))
    const w = await mountView2()
    await w.get('[data-testid="conversation-pick-9"]').trigger('click')
    await flushPromises()
    expect((w.get('[data-testid="scope-all"]').element as HTMLInputElement).checked).toBe(true)
    expect(w.get('[data-testid="scope-dropped"]').text()).toBe('上一輪選的分類已不存在,已改為全部')
    expect(w.get('[data-testid="turn-scope"]').text()).toBe('範圍:講座')
  })

  it('刪除目前對話後右欄沒有輪次', async () => {
    conv.listConversations.mockResolvedValue([summary])
    conv.getConversation.mockResolvedValue(oldConversation(null))
    conv.deleteConversation.mockResolvedValue(undefined)
    const w = await mountView2()
    await w.get('[data-testid="conversation-pick-9"]').trigger('click')
    await flushPromises()
    expect(w.findAll('[data-testid="turn"]').length).toBe(1)
    await w.get('[data-testid="conversation-delete-9"]').trigger('click')
    await w.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(conv.deleteConversation).toHaveBeenCalledWith(9)
    expect(w.findAll('[data-testid="turn"]').length).toBe(0)
  })

  it('新對話按鈕 → 右欄清空,下一題不帶 conversation_id', async () => {
    m.ask.mockResolvedValue(convResult(7, 1, '預算何時審查'))
    const w = await mountView()
    await submit(w)
    await w.get('[data-testid="new-conversation"]').trigger('click')
    expect(w.findAll('[data-testid="turn"]').length).toBe(0)
    await submit(w, '另一題')
    expect(m.ask).toHaveBeenLastCalledWith('另一題', null)
  })

  it('處理函式層的 busy 防護:請求中再觸發送出、新對話、選取對話都不動作', async () => {
    conv.listConversations.mockResolvedValue([summary])
    conv.getConversation.mockResolvedValue(oldConversation(null))
    let finish: (r: AskResult) => void = () => {}
    m.ask.mockReturnValue(new Promise((resolve) => (finish = resolve)))
    const w = await mountView2()
    await submit(w)
    expect(m.ask).toHaveBeenCalledTimes(1)
    // 直接觸發表單 submit(繞過停用的按鈕),輸入框補上新字
    await w.get('[data-testid="question"]').setValue('第二題')
    await w.get('form').trigger('submit')
    await flushPromises()
    expect(m.ask).toHaveBeenCalledTimes(1)
    // 繞過停用的清單按鈕,直接由元件發事件
    const list = w.findComponent({ name: 'ConversationList' })
    list.vm.$emit('select', 9)
    list.vm.$emit('new')
    await flushPromises()
    expect(conv.getConversation).not.toHaveBeenCalled()
    expect(w.findAll('[data-testid="turn"]').length).toBe(1) // 仍是進行中的那一題,沒被清掉
    expect((w.get('[data-testid="question"]').element as HTMLTextAreaElement).value).toBe('第二題')
    finish(convResult(9, 1, '預算何時審查'))
    await flushPromises()
    expect(w.findAll('[data-testid="turn"]').length).toBe(1)
  })

  it('busy 時清單停用', async () => {
    conv.listConversations.mockResolvedValue([summary])
    let finish: (r: AskResult) => void = () => {}
    m.ask.mockReturnValue(new Promise((resolve) => (finish = resolve)))
    const w = await mountView2()
    await submit(w)
    expect(w.get('[data-testid="conversation-pick-9"]').attributes('disabled')).toBeDefined()
    expect(w.get('[data-testid="new-conversation"]').attributes('disabled')).toBeDefined()
    finish(convResult(9, 2, '預算何時審查'))
    await flushPromises()
    expect(w.get('[data-testid="conversation-pick-9"]').attributes('disabled')).toBeUndefined()
  })
})

describe('AskView 語音輸入(只填入輸入框、不自動送出)', () => {
  const settle = () => new Promise((r) => setTimeout(r, 30))
  const textarea = (w: Awaited<ReturnType<typeof mountView>>) =>
    w.get('[data-testid="question"]').element as HTMLTextAreaElement

  async function mountWithSpeech(over: Parameters<typeof fakeEnv>[0]) {
    const fake = fakeEnv(over)
    cats.listCategories.mockResolvedValue([{ id: 1, name: '會議', item_count: 2, has_graph: false }])
    conv.listConversations.mockResolvedValue([])
    const wrapper = mount(AskView, {
      props: { speechEnv: fake.env },
      global: { stubs: { RouterLink: RouterLinkStub } },
    })
    await flushPromises()
    return { wrapper, fake }
  }

  it('瀏覽器辨識:聆聽中輸入框唯讀;出字後 ask 沒被呼叫、輸入框為「請問 預算何時審查」', async () => {
    const { wrapper } = await mountWithSpeech({ SpeechRecognition: FakeRecognition })
    await wrapper.get('[data-testid="question"]').setValue('請問')
    await wrapper.get('[data-testid="mic-button"]').trigger('click')
    expect(wrapper.get('[data-testid="question"]').attributes('readonly')).toBeDefined()
    FakeRecognition.last!.emit([{ isFinal: false, text: '預算' }])
    await flushPromises()
    expect(textarea(wrapper).value).toBe('請問 預算')
    FakeRecognition.last!.emit([{ isFinal: true, text: '預算何時審查' }])
    await wrapper.get('[data-testid="mic-button"]').trigger('click') // 停止
    await flushPromises()
    expect(m.ask).not.toHaveBeenCalled()
    expect(textarea(wrapper).value).toBe('請問 預算何時審查')
    expect(wrapper.get('[data-testid="question"]').attributes('readonly')).toBeUndefined()
  })

  it('Gemini 路:出字後 ask 沒被呼叫', async () => {
    const { wrapper, fake } = await mountWithSpeech({})
    await wrapper.get('[data-testid="mic-button"]').trigger('click')
    await flushPromises()
    await wrapper.get('[data-testid="mic-button"]').trigger('click')
    await settle()
    expect(fake.transcribe).toHaveBeenCalledTimes(1)
    expect(textarea(wrapper).value).toBe('預算')
    expect(m.ask).not.toHaveBeenCalled()
  })

  it('送出中麥克風停用', async () => {
    let finish: (r: AskResult) => void = () => {}
    m.ask.mockReturnValue(new Promise((resolve) => (finish = resolve)))
    const { wrapper } = await mountWithSpeech({ SpeechRecognition: FakeRecognition })
    expect(wrapper.get('[data-testid="mic-button"]').attributes('disabled')).toBeUndefined()
    await submit(wrapper)
    expect(wrapper.get('[data-testid="mic-button"]').attributes('disabled')).toBeDefined()
    finish(result())
    await flushPromises()
    expect(wrapper.get('[data-testid="mic-button"]').attributes('disabled')).toBeUndefined()
  })

  it('隱私說明:可用時顯示原句、不可用時不顯示;獨立一行,不在按鈕列容器內', async () => {
    const PRIVACY =
      '語音會送到外部服務轉成文字:瀏覽器內建辨識送到瀏覽器廠商(Chrome 為 Google、Edge 為微軟),不支援時改送 Gemini;本系統不保存錄音。'
    const { wrapper } = await mountWithSpeech({ SpeechRecognition: FakeRecognition })
    const privacy = wrapper.get('[data-testid="mic-privacy"]')
    expect(privacy.text()).toBe(PRIVACY)
    const row = wrapper.get('[data-testid="submit"]').element.parentElement!
    expect(row.contains(wrapper.get('[data-testid="mic-button"]').element)).toBe(true)
    expect(row.contains(privacy.element)).toBe(false)
    // 在輸入框之後(輸入區下方)
    const order = wrapper.get('[data-testid="question"]').element.compareDocumentPosition(privacy.element)
    expect(order & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    const off = await mountWithSpeech({ isSecureContext: false })
    expect(off.wrapper.find('[data-testid="mic-privacy"]').exists()).toBe(false)
  })
})

describe('AskView 版面結構與捲到最底(ask-layout-scroll)', () => {
  const original = Object.getOwnPropertyDescriptor(Element.prototype, 'scrollIntoView')
  let scrollIntoView: ReturnType<typeof vi.fn>

  beforeEach(() => {
    scrollIntoView = vi.fn()
    Element.prototype.scrollIntoView = scrollIntoView as unknown as Element['scrollIntoView']
  })
  afterEach(() => {
    // jsdom 原本沒有 scrollIntoView:原值是 undefined 時以 delete 還原
    if (original) Object.defineProperty(Element.prototype, 'scrollIntoView', original)
    else delete (Element.prototype as { scrollIntoView?: unknown }).scrollIntoView
  })

  it('(i) turns 與 form.composer 是同一個 section.right 的直接子元素、turns 在前;turns 不含輸入區;清單可捲區不含「新對話」', async () => {
    const wrapper = await mountView()
    const turns = wrapper.get('[data-testid="turns"]').element
    const composer = wrapper.get('form.composer').element
    const right = wrapper.get('section.right').element
    expect(turns.parentElement).toBe(right)
    expect(composer.parentElement).toBe(right)
    expect(turns.compareDocumentPosition(composer) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(turns.contains(wrapper.get('[data-testid="question"]').element)).toBe(false)
    expect(turns.contains(wrapper.get('[data-testid="submit"]').element)).toBe(false)
    const items = wrapper.get('[data-testid="conversation-items"]').element
    expect(items.contains(wrapper.get('[data-testid="new-conversation"]').element)).toBe(false)
  })

  it('(j) 成功送出後捲動的目標是 turns 的最後一個子元素,參數為 block: end', async () => {
    m.ask.mockResolvedValue(result())
    const wrapper = await mountView()
    await submit(wrapper)
    expect(scrollIntoView).toHaveBeenCalled()
    const turns = wrapper.get('[data-testid="turns"]').element
    expect(scrollIntoView.mock.contexts.at(-1)).toBe(turns.lastElementChild)
    expect(scrollIntoView.mock.lastCall).toEqual([{ block: 'end' }])
  })

  it('(j) 選取舊對話後同樣捲到 turns 的最後一個子元素', async () => {
    const r = result()
    conv.listConversations.mockResolvedValue([
      { id: 9, title: '舊對話', created_at: '2026-12-01T01:00:00+00:00', updated_at: '2026-12-01T01:00:00+00:00', turn_count: 1 },
    ])
    conv.getConversation.mockResolvedValue({
      id: 9,
      title: '舊對話',
      created_at: '2026-12-01T01:00:00+00:00',
      updated_at: '2026-12-01T01:00:00+00:00',
      turns: [{ ...r.turn, id: 1, seq: 1, category_ids: null, category_names: null }],
    })
    const w = await mountView2()
    scrollIntoView.mockClear()
    await w.get('[data-testid="conversation-pick-9"]').trigger('click')
    await flushPromises()
    expect(scrollIntoView).toHaveBeenCalled()
    const turns = w.get('[data-testid="turns"]').element
    expect(scrollIntoView.mock.contexts.at(-1)).toBe(turns.lastElementChild)
    expect(scrollIntoView.mock.lastCall).toEqual([{ block: 'end' }])
  })
})
