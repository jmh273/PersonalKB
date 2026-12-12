import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory } from 'vue-router'

vi.mock('../../src/services/api', () => ({
  listCategories: vi.fn(),
  listItems: vi.fn(),
}))
vi.mock('../../src/services/graph', () => ({ getGraph: vi.fn() }))

import * as api from '../../src/services/api'
import * as graphApi from '../../src/services/graph'
import type { ConceptGraphRead, GraphConcept, GraphRelation } from '../../src/services/graph'
import { createAppRouter } from '../../src/router'
import ConceptGraphView from '../../src/views/ConceptGraphView.vue'
import { OTHER_RELATION_COLOR, RELATION_COLORS } from '../../src/utils/conceptGraph'

const m = vi.mocked(api)
const g = vi.mocked(graphApi)

function concept(id: string, label: string, over: Partial<GraphConcept> = {}): GraphConcept {
  return { id, label, topic: null, note: null, refs: [], ...over }
}

function rel(from: string, to: string, type: string, over: Partial<GraphRelation> = {}): GraphRelation {
  return { from, to, type, confidence: 'extracted', refs: [], ...over }
}

// 自造小圖:五苓散(wl)關係最多(4 條)
function fixture(): ConceptGraphRead {
  return {
    category_id: 1,
    title: '古中醫 體質自療師',
    concepts: [
      concept('wl', '五苓散', { topic: '方劑', note: '利水的方', refs: [{ source: 's1', line_from: 1, line_to: 1, anchor_line: null, start_ms: 60000 }] }),
      concept('zx', '澤瀉', { topic: '藥材' }),
      concept('fl', '茯苓', { topic: '藥材', note: '利水滲濕' }),
      concept('fj', '子宮肌瘤', { topic: '病症' }),
      concept('gz', '桂枝茯苓丸', { topic: '方劑' }),
      concept('lg', '苓桂朮甘湯', { topic: '方劑' }),
    ],
    relations: [
      rel('zx', 'wl', 'belongs_to', {
        refs: [{ source: 's1', line_from: 12, line_to: 18, anchor_line: null, start_ms: 754200 }],
      }),
      rel('fl', 'wl', 'belongs_to', {
        refs: [{ source: 's2', line_from: 12, line_to: 18, anchor_line: 15, start_ms: null }],
      }),
      rel('wl', 'lg', 'references'),
      rel('wl', 'fj', 'rationale_for', { confidence: 'inferred' }),
      rel('fj', 'gz', 'treated_by', {
        confidence: 'ambiguous',
        refs: [{ source: 's3', line_from: 3, line_to: 5, anchor_line: null, start_ms: null }],
      }),
    ],
    groups: [{ id: 'g1', label: '五苓散組成與主症', concepts: ['zx', 'fl', 'wl'] }],
    sources: [
      { id: 's1', file: 'a.polished.txt', item_id: 7, item_title: '第一集', kind: 'recording', doc_type: null, timed: true, stale: false },
      { id: 's2', file: '講義.txt', item_id: 9, item_title: '講義', kind: 'document', doc_type: 'txt', timed: false, stale: true },
      { id: 's3', file: 'x.txt', item_id: null, item_title: null, kind: null, doc_type: null, timed: false, stale: false },
    ],
    unmatched: { concepts: 0, relations: 1, files: ['x.txt'] },
  }
}

function hub(n: number): ConceptGraphRead {
  const concepts = [concept('hub', '中心'), ...Array.from({ length: n }, (_, i) => concept(`n${i}`, `概念${i}`))]
  const relations = Array.from({ length: n }, (_, i) => rel('hub', `n${i}`, 'belongs_to'))
  return { ...fixture(), title: null, concepts, relations, groups: [], sources: [] }
}

// jsdom 會把 #rrggbb 正規化成 rgb(...):比對前用同一個機制轉換期望值
function cssColor(hex: string): string {
  const el = document.createElement('span')
  el.style.color = hex
  return el.style.color
}

async function mountAt(url = '/categories/1/graph') {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = createAppRouter(createMemoryHistory())
  await router.push(url)
  await router.isReady()
  const wrapper = mount(ConceptGraphView, { global: { plugins: [pinia, router] } })
  await flushPromises()
  return { wrapper, router }
}

type W = Awaited<ReturnType<typeof mountAt>>['wrapper']

function centerLabel(w: W): string {
  return w.get('[data-testid="ego-center"]').text()
}

function node(w: W, id: string) {
  return w.get(`[data-testid="ego-node"][data-id="${id}"]`)
}

beforeEach(() => {
  vi.resetAllMocks()
  m.listCategories.mockResolvedValue([
    { id: 1, name: '中醫', item_count: 6, has_graph: true },
    { id: 2, name: '會議', item_count: 0, has_graph: false },
  ])
  m.listItems.mockResolvedValue([])
  g.getGraph.mockResolvedValue(fixture())
})

describe('頁首', () => {
  it('標題「中醫 概念圖」、檔案標題小字、麵包屑「資料 › 概念圖」', async () => {
    const { wrapper } = await mountAt()
    expect(wrapper.get('h1').text()).toBe('中醫 概念圖')
    expect(wrapper.get('[data-testid="graph-title"]').text()).toBe('古中醫 體質自療師')
    expect(wrapper.get('[data-testid="breadcrumb"]').text().replace(/\s+/g, '')).toBe('資料›概念圖')
    expect(g.getGraph).toHaveBeenCalledWith(1)
  })

  it('麵包屑的「資料」回到該分類的清單(store 沒有選分類也是)', async () => {
    const { wrapper } = await mountAt()
    expect(wrapper.get('[data-testid="breadcrumb-library"]').attributes('href')).toBe('/?category=1')
  })

  it('沒有 title 的圖不顯示小字', async () => {
    g.getGraph.mockResolvedValue({ ...fixture(), title: null })
    const { wrapper } = await mountAt()
    expect(wrapper.find('[data-testid="graph-title"]').exists()).toBe(false)
  })
})

describe('空狀態與錯誤', () => {
  it('沒有概念圖:顯示句子與連到設定頁分類頁籤的連結,麵包屑仍在', async () => {
    g.getGraph.mockRejectedValue(new Error('這個分類還沒有概念圖'))
    const { wrapper } = await mountAt('/categories/2/graph')
    expect(wrapper.get('[data-testid="graph-empty"]').text()).toContain('這個分類還沒有概念圖。')
    const link = wrapper.get('[data-testid="graph-import-link"]')
    expect(link.text()).toBe('到設定匯入')
    expect(link.attributes('href')).toBe('/settings?tab=categories')
    expect(wrapper.find('[data-testid="breadcrumb"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="graph-error"]').exists()).toBe(false)
  })

  it('其他錯誤:顯示後端原因,麵包屑仍在,沒有「到設定匯入」', async () => {
    g.getGraph.mockRejectedValue(new Error('找不到這個分類'))
    const { wrapper } = await mountAt('/categories/99/graph')
    expect(wrapper.get('[data-testid="graph-error"]').text()).toBe('找不到這個分類')
    expect(wrapper.find('[data-testid="breadcrumb"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="graph-import-link"]').exists()).toBe(false)
  })

  it('載入中顯示「載入中…」', async () => {
    g.getGraph.mockReturnValue(new Promise(() => undefined))
    const { wrapper } = await mountAt()
    expect(wrapper.get('[data-testid="graph-loading"]').text()).toBe('載入中…')
    expect(wrapper.find('[data-testid="breadcrumb"]').exists()).toBe(true)
  })
})

describe('概念清單與搜尋', () => {
  it('依主題分組,組依概念數多到少(方劑 3、藥材 2、病症 1)', async () => {
    const { wrapper } = await mountAt()
    const topics = wrapper.findAll('[data-testid="concept-topic"] .topic-name').map((e) => e.text())
    expect(topics).toEqual(['方劑(3)', '藥材(2)', '病症(1)'])
  })

  it('搜尋「苓桂」只剩標籤含「苓桂」者', async () => {
    const { wrapper } = await mountAt()
    await wrapper.get('[data-testid="concept-search"]').setValue('苓桂')
    const items = wrapper.findAll('[data-testid^="concept-item-"]').map((e) => e.find('.label').text())
    expect(items).toEqual(['苓桂朮甘湯'])
  })

  it('沒有符合 →「沒有符合的概念」', async () => {
    const { wrapper } = await mountAt()
    await wrapper.get('[data-testid="concept-search"]').setValue('不存在的詞')
    expect(wrapper.get('[data-testid="concept-no-match"]').text()).toBe('沒有符合的概念')
  })

  it('目前中心有標示(aria-current),清單點選換中心', async () => {
    const { wrapper } = await mountAt()
    expect(wrapper.get('[data-testid="concept-item-wl"]').attributes('aria-current')).toBe('true')
    expect(wrapper.get('[data-testid="concept-item-zx"]').attributes('aria-current')).toBeUndefined()
    await wrapper.get('[data-testid="concept-item-zx"]').trigger('click')
    expect(centerLabel(wrapper)).toBe('澤瀉')
  })
})

describe('初始中心與網址', () => {
  it('沒有參數 → 關係數最多者(五苓散)', async () => {
    const { wrapper } = await mountAt()
    expect(centerLabel(wrapper)).toBe('五苓散')
  })

  it('?concept=zx → 澤瀉', async () => {
    const { wrapper } = await mountAt('/categories/1/graph?concept=zx')
    expect(centerLabel(wrapper)).toBe('澤瀉')
  })

  it('?concept=nope → 關係數最多者,不顯示錯誤', async () => {
    const { wrapper } = await mountAt('/categories/1/graph?concept=nope')
    expect(centerLabel(wrapper)).toBe('五苓散')
    expect(wrapper.find('[data-testid="graph-error"]').exists()).toBe(false)
  })

  it('換中心以 router.replace 同步 concept 參數,且沒有 push', async () => {
    const { wrapper, router } = await mountAt()
    const replace = vi.spyOn(router, 'replace')
    const push = vi.spyOn(router, 'push')
    await node(wrapper, 'zx').trigger('click')
    await flushPromises()
    expect(replace).toHaveBeenCalledTimes(1)
    expect(replace.mock.calls[0][0]).toMatchObject({ query: { concept: 'zx' } })
    expect(push).not.toHaveBeenCalled()
    expect(router.currentRoute.value.query.concept).toBe('zx')
  })
})

describe('放射狀圖', () => {
  it('5 個以下相鄰:節點與邊數相同、邊上有關係短名', async () => {
    const { wrapper } = await mountAt()
    expect(wrapper.findAll('[data-testid="ego-node"]')).toHaveLength(4)
    expect(wrapper.findAll('[data-testid="ego-edge"]')).toHaveLength(4)
    const texts = wrapper.findAll('[data-testid="ego-edge-text"]').map((e) => e.text())
    expect(texts).toContain('屬於')
    expect(texts).toHaveLength(4)
    expect(wrapper.get('[data-testid="ego-count"]').text()).toBe('4 個相關概念')
  })

  it('20 個相鄰:內外兩圈、沒有邊上文字', async () => {
    g.getGraph.mockResolvedValue(hub(20))
    const { wrapper } = await mountAt()
    expect(wrapper.findAll('[data-testid="ego-node"]')).toHaveLength(20)
    expect(wrapper.findAll('[data-testid="ego-edge-text"]')).toHaveLength(0)
    const radius = (i: number): number => {
      const c = wrapper.findAll('[data-testid="ego-node"] circle')[i]
      const x = Number(c.attributes('cx'))
      const y = Number(c.attributes('cy'))
      return Math.hypot((x - 400) / 250, (y - 298) / 225)
    }
    expect(radius(0)).toBeCloseTo(1, 5)
    expect(radius(1)).toBeCloseTo(0.68, 5)
    expect(radius(2)).toBeCloseTo(1, 5)
  })

  it('邊與節點外框依關係種類上色(未知種類用「其他」色)', async () => {
    const data = fixture()
    data.relations.push(rel('wl', 'gz', 'weird_type'))
    g.getGraph.mockResolvedValue(data)
    const { wrapper } = await mountAt()
    const expected: Record<string, string> = {
      zx: RELATION_COLORS.belongs_to,
      lg: RELATION_COLORS.references,
      fj: RELATION_COLORS.rationale_for,
      gz: OTHER_RELATION_COLOR,
    }
    for (const [id, color] of Object.entries(expected)) {
      expect(node(wrapper, id).get('circle').attributes('stroke'), `節點 ${id} 外框`).toBe(color)
      const type = id === 'gz' ? 'weird_type' : { zx: 'belongs_to', lg: 'references', fj: 'rationale_for' }[id]
      expect(wrapper.get(`[data-testid="ego-edge"][data-type="${type}"]`).attributes('stroke'), `邊 ${type}`).toBe(color)
    }
    // 不同種類的顏色確實不同(不是全部同一色)
    expect(new Set(Object.values(expected)).size).toBeGreaterThanOrEqual(3)
  })

  it('圖例:每種出現的關係一項(去重、依種類排序),字樣與色塊色對應', async () => {
    const { wrapper } = await mountAt()
    const items = wrapper.findAll('[data-testid="ego-legend"]')
    expect(items.map((i) => i.text().replace(/■/g, '').trim())).toEqual(['屬於', '說明', '提到'])
    const colors = items.map((i) => (i.get('.swatch').element as HTMLElement).style.color)
    expect(colors).toEqual([
      cssColor(RELATION_COLORS.belongs_to),
      cssColor(RELATION_COLORS.rationale_for),
      cssColor(RELATION_COLORS.references),
    ])
    // 換中心後圖例跟著換
    await node(wrapper, 'fj').trigger('click')
    expect(wrapper.findAll('[data-testid="ego-legend"]').map((i) => i.text().replace(/■/g, '').trim())).toEqual([
      '說明',
      '調理',
    ])
  })

  it('40 個相鄰:三圈以上、長標籤截短加「…」,<title> 留全名', async () => {
    const data = hub(40)
    data.concepts = data.concepts.map((c) => (c.id === 'hub' ? c : { ...c, label: `非常長的概念名稱第${c.id.slice(1)}號` }))
    g.getGraph.mockResolvedValue(data)
    const { wrapper } = await mountAt()
    const nodes = wrapper.findAll('[data-testid="ego-node"]')
    expect(nodes).toHaveLength(40)
    const radii = new Set(
      nodes.map((n) => {
        const c = n.get('circle')
        return Math.hypot((Number(c.attributes('cx')) - 400) / 250, (Number(c.attributes('cy')) - 298) / 225).toFixed(3)
      }),
    )
    expect(radii.size).toBeGreaterThanOrEqual(3)
    const first = node(wrapper, 'n0')
    expect(first.get('text').text()).toBe('非常長的概念名…')
    expect(first.get('title').text()).toBe('屬於:非常長的概念名稱第0號')
    expect(first.attributes('aria-label')).toBe('屬於:非常長的概念名稱第0號')
  })

  it('兩個概念之間有兩條關係 → 只有一個節點,依較前那條上色', async () => {
    const data = fixture()
    data.relations.push(rel('wl', 'zx', 'causes'))
    g.getGraph.mockResolvedValue(data)
    const { wrapper } = await mountAt()
    expect(wrapper.findAll('[data-testid="ego-node"][data-id="zx"]')).toHaveLength(1)
    const edge = wrapper.findAll('[data-testid="ego-edge"]').find((e) => e.attributes('data-type') === 'belongs_to')
    expect(edge).toBeDefined()
    expect(wrapper.findAll('[data-testid="ego-edge"][data-type="causes"]')).toHaveLength(0)
  })

  it('推論是虛線(6 4)、存疑是點線(2 4)、其餘實線', async () => {
    const { wrapper } = await mountAt()
    const dash = (type: string) =>
      wrapper.get(`[data-testid="ego-edge"][data-type="${type}"]`).attributes('stroke-dasharray')
    expect(dash('rationale_for')).toBe('6 4')
    expect(dash('belongs_to')).toBeUndefined()
    await node(wrapper, 'fj').trigger('click')
    expect(wrapper.get('[data-testid="ego-edge"][data-type="treated_by"]').attributes('stroke-dasharray')).toBe('2 4')
  })

  it('相鄰節點是 role=button、tabindex=0、可及名稱「關係短名:標籤」', async () => {
    const { wrapper } = await mountAt()
    const zx = node(wrapper, 'zx')
    expect(zx.attributes('role')).toBe('button')
    expect(zx.attributes('tabindex')).toBe('0')
    expect(zx.attributes('aria-label')).toBe('屬於:澤瀉')
  })

  it('點相鄰概念、Enter、空白鍵都換中心', async () => {
    const { wrapper } = await mountAt()
    await node(wrapper, 'zx').trigger('click')
    expect(centerLabel(wrapper)).toBe('澤瀉')
    await node(wrapper, 'wl').trigger('keydown', { key: 'Enter' })
    expect(centerLabel(wrapper)).toBe('五苓散')
    await node(wrapper, 'fl').trigger('keydown', { key: ' ' })
    expect(centerLabel(wrapper)).toBe('茯苓')
  })
})

describe('上一個', () => {
  it('一開始停用;換中心後可按;按了回到前一個,再停用', async () => {
    const { wrapper } = await mountAt()
    const back = wrapper.get('[data-testid="graph-back"]')
    expect(back.attributes('disabled')).toBeDefined()
    await node(wrapper, 'zx').trigger('click')
    expect(back.attributes('disabled')).toBeUndefined()
    await back.trigger('click')
    expect(centerLabel(wrapper)).toBe('五苓散')
    expect(back.attributes('disabled')).toBeDefined()
  })
})

describe('概念卡片', () => {
  it('標題、主題與首次出處、說明', async () => {
    const { wrapper } = await mountAt()
    expect(wrapper.get('[data-testid="card-title"]').text()).toBe('五苓散')
    expect(wrapper.get('[data-testid="card-meta"]').text()).toBe('方劑 ・ 首次出處:第一集 1:00')
    expect(wrapper.get('[data-testid="card-note"]').text()).toBe('利水的方')
  })

  it('沒有說明 →「(沒有說明)」;沒有出處不顯示「首次出處」', async () => {
    const { wrapper } = await mountAt('/categories/1/graph?concept=zx')
    expect(wrapper.get('[data-testid="card-note"]').text()).toBe('(沒有說明)')
    expect(wrapper.get('[data-testid="card-meta"]').text()).toBe('藥材')
  })

  it('依關係短名分組,標題含筆數;句子與另一端按鈕', async () => {
    const { wrapper } = await mountAt()
    expect(wrapper.get('[data-testid="card-group-belongs_to"] h3').text()).toBe('屬於(2)')
    const rels = wrapper.findAll('[data-testid="card-group-belongs_to"] [data-testid="card-rel"]')
    expect(rels[0].text()).toContain('澤瀉 屬於 五苓散')
    const sentence = wrapper.get('[data-testid="card-group-references"] [data-testid="card-rel"]').text()
    expect(sentence).toContain('五苓散 提到 苓桂朮甘湯')
  })

  it('存疑的調理句子:「子宮肌瘤 可用 桂枝茯苓丸 調理」帶「存疑」', async () => {
    const { wrapper } = await mountAt('/categories/1/graph?concept=fj')
    const rel = wrapper.get('[data-testid="card-group-treated_by"] [data-testid="card-rel"]')
    expect(rel.text().replace(/\s+/g, ' ')).toContain('子宮肌瘤 可用 桂枝茯苓丸 調理')
    expect(rel.get('[data-testid="tag-ambiguous"]').text()).toBe('存疑')
    expect(wrapper.get('[data-testid="ego-edge"][data-type="treated_by"]').attributes('stroke-dasharray')).toBe('2 4')
  })

  it('推論標記只在成立時出現', async () => {
    const { wrapper } = await mountAt()
    expect(wrapper.findAll('[data-testid="tag-inferred"]')).toHaveLength(1)
    expect(wrapper.findAll('[data-testid="tag-ambiguous"]')).toHaveLength(0)
  })

  it('點卡片中的另一端概念換中心', async () => {
    const { wrapper } = await mountAt()
    const links = wrapper.findAll('[data-testid="card-group-references"] [data-testid="card-link"]')
    await links[0].trigger('click')
    expect(centerLabel(wrapper)).toBe('苓桂朮甘湯')
  })

  it('所屬群組:列出群組與成員,點成員換中心;沒有群組時不顯示', async () => {
    const { wrapper } = await mountAt('/categories/1/graph?concept=zx')
    const groups = wrapper.get('[data-testid="card-groups"]')
    expect(groups.get('h3').text()).toBe('所屬群組')
    expect(groups.get('[data-testid="card-group"]').text()).toContain('五苓散組成與主症')
    const members = groups.findAll('[data-testid="group-member"]').map((e) => e.text())
    expect(members).toEqual(['澤瀉', '茯苓', '五苓散'])
    await groups.findAll('[data-testid="group-member"]')[1].trigger('click')
    expect(centerLabel(wrapper)).toBe('茯苓')
    await node(wrapper, 'wl').trigger('click')
    await wrapper.get('[data-testid="concept-item-lg"]').trigger('click')
    expect(wrapper.find('[data-testid="card-groups"]').exists()).toBe(false)
  })
})

describe('出處', () => {
  it('錄音出處:文字「第一集 12:34」,連到播放頁帶 t=754.2', async () => {
    const { wrapper } = await mountAt()
    const rel = wrapper.findAll('[data-testid="card-group-belongs_to"] [data-testid="card-rel"]')[0]
    const link = rel.get('[data-testid="ref-link"]')
    expect(link.text()).toBe('第一集 12:34')
    expect(link.attributes('href')).toBe('/items/7/play?t=754.2')
  })

  it('文件出處:文字「講義 第 12–18 行」,連到檢視頁反白定位行 15', async () => {
    const { wrapper } = await mountAt()
    const rel = wrapper.findAll('[data-testid="card-group-belongs_to"] [data-testid="card-rel"]')[1]
    const link = rel.get('[data-testid="ref-link"]')
    expect(link.text()).toBe('講義 第 12–18 行')
    expect(link.attributes('href')).toBe('/items/9/view?from=15&to=15')
  })

  it('stale 的來源仍是連結,並顯示「原文已更新,位置可能有偏差」', async () => {
    const { wrapper } = await mountAt()
    const rel = wrapper.findAll('[data-testid="card-group-belongs_to"] [data-testid="card-rel"]')[1]
    expect(rel.get('[data-testid="ref-stale"]').text()).toBe('原文已更新,位置可能有偏差')
    const first = wrapper.findAll('[data-testid="card-group-belongs_to"] [data-testid="card-rel"]')[0]
    expect(first.find('[data-testid="ref-stale"]').exists()).toBe(false)
  })

  it('首次出處的來源已更新(stale)→ 卡片頭顯示提示;沒更新就不顯示', async () => {
    const data = fixture()
    data.concepts = data.concepts.map((c) =>
      c.id === 'zx' ? { ...c, refs: [{ source: 's2', line_from: 3, line_to: 4, anchor_line: null, start_ms: null }] } : c,
    )
    g.getGraph.mockResolvedValue(data)
    const stale = await mountAt('/categories/1/graph?concept=zx')
    expect(stale.wrapper.get('[data-testid="card-meta"] [data-testid="card-stale"]').text()).toBe(
      '原文已更新,位置可能有偏差',
    )
    const fresh = await mountAt('/categories/1/graph?concept=wl')
    expect(fresh.wrapper.find('[data-testid="card-stale"]').exists()).toBe(false)
  })

  it('對不上的出處:純文字、不是連結', async () => {
    const { wrapper } = await mountAt('/categories/1/graph?concept=fj')
    const rel = wrapper.get('[data-testid="card-group-treated_by"] [data-testid="card-rel"]')
    expect(rel.get('[data-testid="ref-plain"]').text()).toBe('x.txt 第 3–5 行(這個分類找不到此來源)')
    expect(rel.find('[data-testid="ref-link"]').exists()).toBe(false)
    expect(rel.find('[data-testid="ref-stale"]').exists()).toBe(false)
  })
})
