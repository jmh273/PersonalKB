import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory } from 'vue-router'

vi.mock('../../src/services/api', () => ({
  listCategories: vi.fn(),
  listItems: vi.fn(),
}))
vi.mock('../../src/services/graph', () => ({ listGraphs: vi.fn(), deleteGraph: vi.fn() }))

import * as api from '../../src/services/api'
import * as graphApi from '../../src/services/graph'
import type { GraphSummary } from '../../src/services/graph'
import { createAppRouter } from '../../src/router'
import GraphsView from '../../src/views/GraphsView.vue'

const m = vi.mocked(api)
const g = vi.mocked(graphApi)

// 本地時間 2026-12-01 09:05,轉成 ISO 字串;預期顯示字面值「2026-12-01 09:05」,不受測試機時區影響
const AT = new Date(2026, 11, 1, 9, 5).toISOString()

const OK_TCM: GraphSummary = {
  category_id: 1,
  category_name: '中醫',
  status: 'ok',
  error: null,
  title: '古中醫 體質自療師',
  concepts: 521,
  relations: 1070,
  groups: 12,
  updated_at: AT,
}
const OK_MEETING: GraphSummary = {
  category_id: 2,
  category_name: '會議',
  status: 'ok',
  error: null,
  title: null,
  concepts: 3,
  relations: 2,
  groups: 0,
  updated_at: null,
}
const BAD: GraphSummary = {
  category_id: 3,
  category_name: '講座',
  status: 'error',
  error: '概念圖檔無法讀取:不是合法的 JSON',
  title: null,
  concepts: null,
  relations: null,
  groups: null,
  updated_at: AT,
}

let lastRouter: ReturnType<typeof createAppRouter>

async function mountView() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = createAppRouter(createMemoryHistory())
  lastRouter = router
  await router.push('/graphs')
  await router.isReady()
  const wrapper = mount(GraphsView, { global: { plugins: [pinia, router] } })
  await flushPromises()
  return wrapper
}

type W = Awaited<ReturnType<typeof mountView>>
const row = (w: W, id: number) => w.get(`[data-testid="graph-row-${id}"]`)

beforeEach(() => {
  vi.resetAllMocks()
  m.listCategories.mockResolvedValue([
    { id: 1, name: '中醫', item_count: 6, has_graph: true },
    { id: 2, name: '會議', item_count: 0, has_graph: true },
    { id: 3, name: '講座', item_count: 0, has_graph: true },
  ])
  m.listItems.mockResolvedValue([])
  g.listGraphs.mockResolvedValue([OK_TCM, OK_MEETING])
  g.deleteGraph.mockResolvedValue(undefined)
})

describe('頁首', () => {
  it('一級標題「概念圖」、說明句、頁首「匯入知識圖譜」連 /import/graph', async () => {
    const w = await mountView()
    expect(w.get('h1').text()).toBe('概念圖')
    expect(w.get('.page-desc').text()).toBe('每個分類可以有一張概念圖,匯入時選擇分類')
    const link = w.get('[data-testid="graphs-import-link"]')
    expect(link.text()).toBe('匯入知識圖譜')
    expect(link.attributes('href')).toBe('/import/graph')
  })
})

describe('列表', () => {
  it('兩筆 ok:分類名、標題、(沒有標題)、概念數、關係數、更新時間、—', async () => {
    const w = await mountView()
    expect(w.find('[data-testid="graphs-empty"]').exists()).toBe(false)
    const a = row(w, 1).text()
    expect(a).toContain('中醫')
    expect(a).toContain('古中醫 體質自療師')
    expect(a).toContain('521')
    expect(a).toContain('1070')
    expect(a).toContain('2026-12-01 09:05')
    const b = row(w, 2).text()
    expect(b).toContain('會議')
    expect(b).toContain('(沒有標題)')
    expect(b).toContain('3')
    expect(b).toContain('2')
    expect(b).toContain('—')
    expect(w.findAll('[data-testid^="graph-row-"]')).toHaveLength(2)
  })

  it('分類連結連 /graphs/<id>、「重新匯入」連 /import/graph?category=<id>、有「刪除」', async () => {
    const w = await mountView()
    expect(w.get('[data-testid="graph-view-1"]').attributes('href')).toBe('/graphs/1')
    expect(w.get('[data-testid="graph-view-1"]').text()).toBe('中醫')
    await w.get('[data-testid="graph-menu-2"]').trigger('click')
    expect(w.get('[data-testid="graph-reimport-2"]').attributes('href')).toBe('/import/graph?category=2')
    expect(w.get('[data-testid="graph-reimport-2"]').text()).toBe('重新匯入')
    await w.get('[data-testid="graph-menu-1"]').trigger('click')
    expect(w.get('[data-testid="graph-delete-1"]').text()).toBe('刪除')
  })

  it('error 列:顯示原因、數字「—」、分類名不是連結、有「重新匯入」「刪除」', async () => {
    g.listGraphs.mockResolvedValue([OK_TCM, BAD])
    const w = await mountView()
    expect(w.get('[data-testid="graph-status-3"]').text()).toBe('概念圖檔無法讀取:不是合法的 JSON')
    expect(w.find('[data-testid="graph-status-1"]').exists()).toBe(false)
    const r = row(w, 3)
    expect(r.text()).toContain('講座')
    expect(r.findAll('td').filter((td) => td.text() === '—').length).toBeGreaterThanOrEqual(2)
    expect(w.find('[data-testid="graph-view-3"]').exists()).toBe(false)
    await w.get('[data-testid="graph-menu-3"]').trigger('click')
    expect(w.get('[data-testid="graph-reimport-3"]').attributes('href')).toBe('/import/graph?category=3')
    expect(w.find('[data-testid="graph-delete-3"]').exists()).toBe(true)
    // 另一列不受影響
    expect(w.find('[data-testid="graph-view-1"]').exists()).toBe(true)
  })
})

describe('空狀態、載入與錯誤', () => {
  it('空陣列:「還沒有任何概念圖。」與 graphs-empty-import 連 /import/graph,沒有表格', async () => {
    g.listGraphs.mockResolvedValue([])
    const w = await mountView()
    expect(w.get('[data-testid="graphs-empty"]').text()).toContain('還沒有任何概念圖。')
    const link = w.get('[data-testid="graphs-empty-import"]')
    expect(link.text()).toBe('匯入知識圖譜')
    expect(link.attributes('href')).toBe('/import/graph')
    expect(w.find('[data-testid="graphs-table"]').exists()).toBe(false)
  })

  it('端點失敗:顯示後端原因,沒有空狀態、沒有表格', async () => {
    g.listGraphs.mockRejectedValue(new Error('知識庫位置無效:必須是絕對路徑'))
    const w = await mountView()
    expect(w.get('[data-testid="error"]').text()).toBe('知識庫位置無效:必須是絕對路徑')
    expect(w.find('[data-testid="graphs-empty"]').exists()).toBe(false)
    expect(w.find('[data-testid="graphs-table"]').exists()).toBe(false)
  })

  it('載入中顯示「載入中…」,沒有空狀態', async () => {
    g.listGraphs.mockReturnValue(new Promise(() => undefined))
    const w = await mountView()
    expect(w.get('[data-testid="graphs-loading"]').text()).toBe('載入中…')
    expect(w.find('[data-testid="graphs-empty"]').exists()).toBe(false)
  })

  it('分類清單讀不到不影響列表', async () => {
    m.listCategories.mockRejectedValue(new Error('x'))
    const w = await mountView()
    expect(w.find('[data-testid="graph-row-1"]').exists()).toBe(true)
    expect(w.find('[data-testid="error"]').exists()).toBe(false)
  })
})

describe('刪除', () => {
  it('確認句「刪除分類「會議」的概念圖?」;取消不呼叫 deleteGraph', async () => {
    const w = await mountView()
    await w.get('[data-testid="graph-menu-2"]').trigger('click')
    await w.get('[data-testid="graph-delete-2"]').trigger('click')
    expect(w.get('[data-testid="confirm-target"]').text()).toBe('刪除分類「會議」的概念圖?')
    expect(w.get('[data-testid="confirm-ok"]').text()).toBe('刪除')
    await w.get('[data-testid="confirm-cancel"]').trigger('click')
    expect(g.deleteGraph).not.toHaveBeenCalled()
    expect(w.find('[data-testid="confirm-ok"]').exists()).toBe(false)
  })

  it('沒按確認前不呼叫 deleteGraph', async () => {
    const w = await mountView()
    await w.get('[data-testid="graph-menu-2"]').trigger('click')
    await w.get('[data-testid="graph-delete-2"]').trigger('click')
    expect(g.deleteGraph).not.toHaveBeenCalled()
  })

  it('確認 → deleteGraph(2),重讀列表與分類,該列消失', async () => {
    const w = await mountView()
    g.listGraphs.mockResolvedValue([OK_TCM])
    const listCalls = g.listGraphs.mock.calls.length
    const catCalls = m.listCategories.mock.calls.length
    await w.get('[data-testid="graph-menu-2"]').trigger('click')
    await w.get('[data-testid="graph-delete-2"]').trigger('click')
    await w.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(g.deleteGraph).toHaveBeenCalledWith(2)
    expect(g.listGraphs.mock.calls.length).toBe(listCalls + 1)
    expect(m.listCategories.mock.calls.length).toBe(catCalls + 1)
    expect(w.find('[data-testid="graph-row-2"]').exists()).toBe(false)
    expect(w.find('[data-testid="graph-row-1"]').exists()).toBe(true)
  })

  it('失敗 → 顯示原因,該列仍在', async () => {
    g.deleteGraph.mockRejectedValue(new Error('檔案被占用:.pkb-graph.json'))
    const w = await mountView()
    await w.get('[data-testid="graph-menu-2"]').trigger('click')
    await w.get('[data-testid="graph-delete-2"]').trigger('click')
    await w.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(w.get('[data-testid="error"]').text()).toBe('檔案被占用:.pkb-graph.json')
    expect(w.find('[data-testid="graph-row-2"]').exists()).toBe(true)
  })
})

describe('列動作選單', () => {
  const menu = (w: W, id: number) => w.get(`[data-testid="graph-menu-${id}"]`)

  it('(a) 預設收起:每列有「⋯」、沒有「重新匯入」「刪除」,分類連結仍在列上', async () => {
    g.listGraphs.mockResolvedValue([OK_TCM, OK_MEETING, BAD])
    const w = await mountView()
    for (const id of [1, 2, 3]) {
      expect(menu(w, id).text()).toBe('⋯')
      expect(menu(w, id).attributes('aria-expanded')).toBe('false')
    }
    expect(w.findAll('[data-testid^="graph-reimport-"]')).toHaveLength(0)
    expect(w.findAll('[data-testid^="graph-delete-"]')).toHaveLength(0)
    expect(w.find('[data-testid="graph-view-1"]').exists()).toBe(true)
    expect(w.find('[data-testid="graph-view-2"]').exists()).toBe(true)
  })

  it('(b) 打開才看得到:只有該列出現「重新匯入」「刪除」', async () => {
    const w = await mountView()
    await menu(w, 1).trigger('click')
    expect(w.get('[data-testid="graph-reimport-1"]').text()).toBe('重新匯入')
    expect(w.get('[data-testid="graph-reimport-1"]').attributes('href')).toBe('/import/graph?category=1')
    expect(w.get('[data-testid="graph-delete-1"]').text()).toBe('刪除')
    expect(menu(w, 1).attributes('aria-expanded')).toBe('true')
    expect(w.find('[data-testid="graph-reimport-2"]').exists()).toBe(false)
    expect(w.find('[data-testid="graph-delete-2"]').exists()).toBe(false)
  })

  it('(c) 再按一次收起', async () => {
    const w = await mountView()
    await menu(w, 1).trigger('click')
    await menu(w, 1).trigger('click')
    expect(w.find('[data-testid="graph-reimport-1"]').exists()).toBe(false)
    expect(w.find('[data-testid="graph-delete-1"]').exists()).toBe(false)
    expect(menu(w, 1).attributes('aria-expanded')).toBe('false')
  })

  it('(d) 同時只開一列', async () => {
    const w = await mountView()
    await menu(w, 1).trigger('click')
    await menu(w, 2).trigger('click')
    expect(w.find('[data-testid="graph-reimport-1"]').exists()).toBe(false)
    expect(w.find('[data-testid="graph-reimport-2"]').exists()).toBe(true)
  })

  it('(e) 點「刪除」先關選單;取消後仍收起、不呼叫 deleteGraph', async () => {
    const w = await mountView()
    await menu(w, 2).trigger('click')
    await w.get('[data-testid="graph-delete-2"]').trigger('click')
    expect(w.get('[data-testid="confirm-target"]').text()).toBe('刪除分類「會議」的概念圖?')
    expect(w.find('[data-testid="graph-delete-2"]').exists()).toBe(false)
    expect(w.find('[data-testid="graph-reimport-2"]').exists()).toBe(false)
    await w.get('[data-testid="confirm-cancel"]').trigger('click')
    expect(w.find('[data-testid="graph-delete-2"]').exists()).toBe(false)
    expect(w.find('[data-testid="graph-reimport-2"]').exists()).toBe(false)
    expect(g.deleteGraph).not.toHaveBeenCalled()
  })

  it('(f) 點「重新匯入」先關選單並導向 /import/graph?category=2', async () => {
    const w = await mountView()
    await menu(w, 2).trigger('click')
    await w.get('[data-testid="graph-reimport-2"]').trigger('click')
    await flushPromises()
    expect(lastRouter.currentRoute.value.fullPath).toBe('/import/graph?category=2')
    expect(w.find('[data-testid="graph-reimport-2"]').exists()).toBe(false)
  })

  it('(g) 無法讀取的列也有選單:重新匯入、刪除,分類名不是連結', async () => {
    g.listGraphs.mockResolvedValue([OK_TCM, BAD])
    const w = await mountView()
    await menu(w, 3).trigger('click')
    expect(w.get('[data-testid="graph-reimport-3"]').attributes('href')).toBe('/import/graph?category=3')
    expect(w.find('[data-testid="graph-delete-3"]').exists()).toBe(true)
    expect(w.find('[data-testid="graph-view-3"]').exists()).toBe(false)
  })
})

describe('整列點擊', () => {
  const menu = (w: W, id: number) => w.get(`[data-testid="graph-menu-${id}"]`)
  const path = () => lastRouter.currentRoute.value.fullPath

  it('(h) 點非連結格(概念數那一格)前往 /graphs/1,push 1 次', async () => {
    const w = await mountView()
    const spy = vi.spyOn(lastRouter, 'push')
    await row(w, 1).findAll('td')[2].trigger('click')
    await flushPromises()
    expect(path()).toBe('/graphs/1')
    expect(spy).toHaveBeenCalledTimes(1)
    expect(spy).toHaveBeenCalledWith('/graphs/1')
  })

  it('(i) 點動作格本身的空白前往 /graphs/2', async () => {
    const w = await mountView()
    await row(w, 2).get('td.actions').trigger('click')
    await flushPromises()
    expect(path()).toBe('/graphs/2')
  })

  it('(j) 分類連結是 a、文字「中醫」、href /graphs/1;點它只 push 1 次', async () => {
    const w = await mountView()
    const link = w.get('[data-testid="graph-view-1"]')
    expect(link.element.tagName).toBe('A')
    expect(link.text()).toBe('中醫')
    expect(link.attributes('href')).toBe('/graphs/1')
    const spy = vi.spyOn(lastRouter, 'push')
    await link.trigger('click')
    await flushPromises()
    expect(path()).toBe('/graphs/1')
    expect(spy).toHaveBeenCalledTimes(1)
  })

  it('(k) 錯誤列不前往、分類名是純文字、沒有 clickable 類別', async () => {
    g.listGraphs.mockResolvedValue([OK_TCM, BAD])
    const w = await mountView()
    const spy = vi.spyOn(lastRouter, 'push')
    const r = row(w, 3)
    const tds = r.findAll('td')
    expect(tds[0].find('a').exists()).toBe(false)
    expect(tds[0].text()).toBe('講座')
    await tds[0].trigger('click')
    await tds[2].trigger('click')
    await flushPromises()
    expect(path()).toBe('/graphs')
    expect(spy).toHaveBeenCalledTimes(0)
    expect(r.classes()).not.toContain('clickable')
    expect(row(w, 1).classes()).toContain('clickable')
  })

  it('(l) 點「⋯」與選單本體不前往,選單打開', async () => {
    const w = await mountView()
    const spy = vi.spyOn(lastRouter, 'push')
    await menu(w, 1).trigger('click')
    await flushPromises()
    expect(path()).toBe('/graphs')
    expect(spy).toHaveBeenCalledTimes(0)
    expect(w.find('[data-testid="graph-reimport-1"]').exists()).toBe(true)
    await row(w, 1).get('.menu-body').trigger('click')
    await flushPromises()
    expect(path()).toBe('/graphs')
    expect(spy).toHaveBeenCalledTimes(0)
  })

  it('(m) 點「刪除」開確認,不前往', async () => {
    const w = await mountView()
    const spy = vi.spyOn(lastRouter, 'push')
    await menu(w, 1).trigger('click')
    await w.get('[data-testid="graph-delete-1"]').trigger('click')
    await flushPromises()
    expect(w.get('[data-testid="confirm-target"]').text()).toBe('刪除分類「中醫」的概念圖?')
    expect(path()).toBe('/graphs')
    expect(spy).toHaveBeenCalledTimes(0)
  })

  it('(n) 點「重新匯入」只導向匯入頁,push 1 次', async () => {
    const w = await mountView()
    const spy = vi.spyOn(lastRouter, 'push')
    await menu(w, 2).trigger('click')
    await w.get('[data-testid="graph-reimport-2"]').trigger('click')
    await flushPromises()
    expect(path()).toBe('/import/graph?category=2')
    expect(spy).toHaveBeenCalledTimes(1)
  })

  it('(o) 沒有「檢視」按鈕:表格文字不含「檢視」,動作格內沒有 a', async () => {
    const w = await mountView()
    expect(w.get('[data-testid="graphs-table"]').text()).not.toContain('檢視')
    expect(row(w, 1).get('td.actions').find('a').exists()).toBe(false)
  })
})
