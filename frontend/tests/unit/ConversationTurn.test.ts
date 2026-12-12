import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import ConversationTurn from '../../src/components/ConversationTurn.vue'
import type { StoredSource, Turn } from '../../src/services/ask'

const RouterLinkStub = {
  props: ['to'],
  template: '<a class="rl" :data-to="JSON.stringify(to)"><slot /></a>',
}

function src(code: number, over: Partial<StoredSource> = {}): StoredSource {
  return {
    code,
    item_id: code * 10,
    available: true,
    title: `項目${code}`,
    category_name: '會議',
    timed: true,
    start_ms: 75500,
    end_ms: 80000,
    excerpt: `摘錄${code}`,
    kind: 'recording',
    doc_type: null,
    page: null,
    heading_path: null,
    line_from: null,
    line_to: null,
    ...over,
  }
}

function turn(over: Partial<Turn> = {}): Turn {
  return {
    id: 1,
    seq: 1,
    question: '那是誰提的',
    standalone_question: null,
    rewrite_fallback: false,
    category_ids: null,
    category_names: null,
    status: 'answered',
    answer: '預算[S1]週三[S2]。',
    reason: null,
    sources: [src(1), src(2)],
    excluded_items: 0,
    cost_usd: 0.006,
    created_at: '2026-12-12T01:00:00+00:00',
    ...over,
  }
}

function mountTurn(t: Turn | null, extra: Record<string, unknown> = {}) {
  return mount(ConversationTurn, {
    props: { question: '待回覆的問題', turn: t, ...extra },
    global: { stubs: { RouterLink: RouterLinkStub } },
  })
}

describe('ConversationTurn 改寫與範圍', () => {
  it('改寫與原問題不同 → 顯示;相同 → 不顯示', () => {
    const w = mountTurn(turn({ standalone_question: '預算審查是誰提的' }))
    expect(w.get('[data-testid="turn-rewrite"]').text()).toBe('以「預算審查是誰提的」檢索')
    const same = mountTurn(turn({ standalone_question: '那是誰提的' }))
    expect(same.find('[data-testid="turn-rewrite"]').exists()).toBe(false)
  })

  it('rewrite_fallback → 未能改寫,以原問題檢索', () => {
    const w = mountTurn(turn({ rewrite_fallback: true }))
    expect(w.get('[data-testid="turn-rewrite-failed"]').text()).toBe('未能改寫,以原問題檢索')
  })

  it('範圍:全部 / 會議、講座', () => {
    expect(mountTurn(turn()).get('[data-testid="turn-scope"]').text()).toBe('範圍:全部')
    const w = mountTurn(turn({ category_ids: [1, 2], category_names: ['會議', '講座'] }))
    expect(w.get('[data-testid="turn-scope"]').text()).toBe('範圍:會議、講座')
  })

  it('待回覆 → 問題與「查詢中…」', () => {
    const w = mountTurn(null)
    expect(w.get('[data-testid="turn-question"]').text()).toBe('待回覆的問題')
    expect(w.get('[data-testid="turn-pending"]').text()).toBe('查詢中…')
    expect(w.find('[data-testid="cost-toggle"]').exists()).toBe(false)
  })
})

describe('ConversationTurn 已刪除的出處', () => {
  it('S2 available=false:清單第 2 筆沒有連結、有「(項目已刪除)」;回答 S2 是 span、S1 仍是連結', () => {
    const w = mountTurn(turn({ sources: [src(1), src(2, { item_id: null, available: false })] }))
    const second = w.get('[data-testid="source-2"]')
    expect(second.find('a').exists()).toBe(false)
    expect(second.find('.rl').exists()).toBe(false)
    expect(second.text()).toContain('(項目已刪除)')
    expect(second.text()).toContain('項目2')
    expect(w.find('[data-testid="code-S2"]').exists()).toBe(false)
    expect(w.get('[data-testid="answer-body"]').text()).toContain('S2')
    const first = w.get('[data-testid="code-S1"]')
    expect(JSON.parse(first.attributes('data-to')!)).toEqual({
      path: '/items/10/play',
      query: { t: '75.5' },
    })
    expect(w.get('[data-testid="source-1"] [data-testid="source-title"]').classes()).toContain('rl')
  })
})

describe('ConversationTurn 結果狀態', () => {
  it('not_found / blocked / excluded / 費用', async () => {
    const nf = mountTurn(turn({ status: 'not_found', answer: null, sources: [] }))
    expect(nf.get('[data-testid="not-found"]').text()).toBe('知識庫裡找不到相關內容')
    const bl = mountTurn(turn({ status: 'blocked', answer: null, reason: '回答引用了不存在的出處:S4', sources: [] }))
    expect(bl.get('[data-testid="blocked"]').text()).toBe('回答引用了不存在的出處:S4')
    expect(bl.get('[data-testid="cost"]').text()).toBe('US$0.0060')
    const ex = mountTurn(turn({ excluded_items: 1 }))
    expect(ex.get('[data-testid="excluded"]').text()).toBe('1 筆未納入')
    expect(ex.find('[data-testid="cost"]').exists()).toBe(false)
    await ex.get('[data-testid="cost-toggle"]').trigger('click')
    expect(ex.get('[data-testid="cost"]').text()).toBe('US$0.0060')
  })
})

describe('ConversationTurn 本次費用的位置(ask-layout-scroll)', () => {
  const cases: [string, Partial<Turn>][] = [
    ['answered', {}],
    ['not_found', { status: 'not_found', answer: null, sources: [] }],
    ['blocked', { status: 'blocked', answer: null, reason: '內容被擋下', sources: [] }],
  ]
  for (const [name, over] of cases) {
    it(`${name}:.cost 是該輪的最後一個元素子節點,內含 cost-toggle;展開後 cost 在其後`, async () => {
      const w = mountTurn(turn(over))
      const root = w.get('[data-testid="turn"]').element
      const costBox = root.lastElementChild as HTMLElement
      expect(costBox.classList.contains('cost')).toBe(true)
      const toggle = w.get('[data-testid="cost-toggle"]').element
      expect(costBox.contains(toggle)).toBe(true)
      // blocked 預設就展開(現行行為);其餘預設收起,按一下展開
      if (!w.find('[data-testid="cost"]').exists()) await w.get('[data-testid="cost-toggle"]').trigger('click')
      const amount = w.get('[data-testid="cost"]').element
      expect(costBox.contains(amount)).toBe(true)
      expect(toggle.compareDocumentPosition(amount) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    })
  }
})
