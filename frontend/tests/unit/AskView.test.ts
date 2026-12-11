import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../../src/services/api', () => ({ listCategories: vi.fn() }))
vi.mock('../../src/services/ask', () => ({ ask: vi.fn() }))

import * as api from '../../src/services/api'
import * as askSvc from '../../src/services/ask'
import type { AskResult, Source } from '../../src/services/ask'
import AskView from '../../src/views/AskView.vue'

const m = vi.mocked(askSvc)
const cats = vi.mocked(api)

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

function result(over: Partial<AskResult> = {}): AskResult {
  return {
    status: 'answered',
    answer: '預算[S1]週三[S2]。',
    reason: null,
    sources: [src({ code: 1 }), src({ code: 2, timed: false, start_ms: null })],
    excluded_items: 0,
    cost_usd: 0.006,
    ...over,
  }
}

async function mountView() {
  cats.listCategories.mockResolvedValue([
    { id: 1, name: '會議', item_count: 2 },
    { id: 2, name: '講座', item_count: 1 },
  ])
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
    await wrapper.get('[data-testid="cost-toggle"]').trigger('click')
    expect(wrapper.get('[data-testid="cost"]').text()).toBe('—')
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
    expect(wrapper.find('[data-testid="excluded"]').exists()).toBe(false)
  })

  it('service 拋錯 → 顯示 detail 原句', async () => {
    m.ask.mockRejectedValue(new Error('尚未設定 Gemini 金鑰,請到「設定」頁輸入金鑰。'))
    const wrapper = await mountView()
    await submit(wrapper)
    expect(wrapper.get('[data-testid="error"]').text()).toBe('尚未設定 Gemini 金鑰,請到「設定」頁輸入金鑰。')
  })

  it('送出第二題時第一題的回答與出處被清掉', async () => {
    m.ask.mockResolvedValueOnce(result())
    const wrapper = await mountView()
    await submit(wrapper)
    expect(wrapper.find('[data-testid="answer-body"]').exists()).toBe(true)
    let finish: (r: AskResult) => void = () => {}
    m.ask.mockReturnValueOnce(new Promise((resolve) => (finish = resolve)))
    await submit(wrapper, '第二題')
    expect(wrapper.find('[data-testid="answer-body"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="source-list"]').exists()).toBe(false)
    finish(result({ status: 'not_found', answer: null, sources: [] }))
    await flushPromises()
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
