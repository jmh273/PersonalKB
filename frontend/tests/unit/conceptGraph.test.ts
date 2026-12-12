import { describe, expect, it } from 'vitest'
import {
  RELATION_COLORS,
  RELATION_LABELS,
  buildIndex,
  degreeOf,
  egoLabelBox,
  egoLayout,
  egoNeighbors,
  filterConcepts,
  groupByTopic,
  groupRelationsByType,
  ringCount,
  truncateLabel,
  estimateLabelWidth,
  initialCenter,
  refLink,
  refText,
  relationColor,
  relationLabel,
  relationSentence,
} from '../../src/utils/conceptGraph'
import type {
  ConceptGraphRead,
  GraphConcept,
  GraphRef,
  GraphRelation,
  GraphSource,
} from '../../src/services/graph'

function concept(id: string, over: Partial<GraphConcept> = {}): GraphConcept {
  return { id, label: id, topic: null, note: null, refs: [], ...over }
}

function rel(from: string, to: string, type = 'belongs_to', over: Partial<GraphRelation> = {}): GraphRelation {
  return { from, to, type, confidence: 'extracted', refs: [], ...over }
}

function graph(concepts: GraphConcept[], relations: GraphRelation[] = []): ConceptGraphRead {
  return {
    category_id: 1,
    title: null,
    concepts,
    relations,
    groups: [],
    sources: [],
    unmatched: { concepts: 0, relations: 0, files: [] },
  }
}

function ref(over: Partial<GraphRef> = {}): GraphRef {
  return { source: 's1', line_from: 12, line_to: 18, anchor_line: null, start_ms: null, ...over }
}

function source(over: Partial<GraphSource> = {}): GraphSource {
  return {
    id: 's1',
    file: 'a.polished.txt',
    item_id: 7,
    item_title: '第一集',
    kind: 'recording',
    doc_type: null,
    timed: true,
    stale: false,
    ...over,
  }
}

describe('關係種類常數(design D9 表格字面值)', () => {
  it('RELATION_LABELS', () => {
    expect(RELATION_LABELS).toEqual({
      treated_by: '調理',
      manifests_as: '表現',
      causes: '導致',
      diagnosed_by: '診察',
      belongs_to: '屬於',
      contrasts_with: '對比',
      references: '提到',
      conceptually_related_to: '相關',
      semantically_similar_to: '相近',
      rationale_for: '說明',
    })
  })

  it('RELATION_COLORS', () => {
    expect(RELATION_COLORS).toEqual({
      treated_by: '#2E7D5B',
      manifests_as: '#A6561A',
      causes: '#B03A2E',
      diagnosed_by: '#6A4C93',
      belongs_to: '#1F6F8B',
      contrasts_with: '#7A6A00',
      references: '#66737D',
      conceptually_related_to: '#5D6D7E',
      semantically_similar_to: '#127A6A',
      rationale_for: '#8A4F7D',
    })
  })

  it('其他種類:短名是原字串、色是 #66737D;沒有任何色是強調色', () => {
    expect(relationLabel('prevents')).toBe('prevents')
    expect(relationLabel('treated_by')).toBe('調理')
    expect(relationColor('prevents')).toBe('#66737D')
    expect(relationColor('causes')).toBe('#B03A2E')
    for (const c of Object.values(RELATION_COLORS)) expect(c.toLowerCase()).not.toBe('#2f5d7c')
  })
})

describe('relationSentence', () => {
  it.each([
    ['treated_by', 'A 可用 B 調理'],
    ['manifests_as', 'A 表現為 B'],
    ['causes', 'A 導致 B'],
    ['diagnosed_by', 'A 可由 B 診察'],
    ['belongs_to', 'A 屬於 B'],
    ['contrasts_with', 'A 與 B 對比'],
    ['references', 'A 提到 B'],
    ['conceptually_related_to', 'A 與 B 相關'],
    ['semantically_similar_to', 'A 與 B 相近'],
    ['rationale_for', 'A 說明了 B'],
  ])('%s', (type, expected) => {
    expect(relationSentence(type, 'A', 'B')).toBe(expected)
  })

  it('未知種類', () => {
    expect(relationSentence('prevents', 'A', 'B')).toBe('A 與 B 有關(prevents)')
  })
})

describe('buildIndex / degreeOf', () => {
  it('關係數 = 與該概念相連的關係筆數(兩端都算)', () => {
    const idx = buildIndex(graph([concept('a'), concept('b'), concept('c')], [rel('a', 'b'), rel('c', 'a'), rel('b', 'c')]))
    expect(degreeOf(idx, 'a')).toBe(2)
    expect(degreeOf(idx, 'b')).toBe(2)
    expect(degreeOf(idx, 'zzz')).toBe(0)
  })
})

describe('groupByTopic', () => {
  it('組依概念數由多到少、組內依關係數由多到少、同數依標籤、沒有主題歸「未分類」', () => {
    const concepts = [
      concept('p1', { label: '乙', topic: '小組' }),
      concept('q1', { label: '丙', topic: '大組' }),
      concept('q2', { label: '甲', topic: '大組' }),
      concept('q3', { label: '丁', topic: '大組' }),
      concept('n1', { label: '戊', topic: null }),
      concept('n2', { label: '己', topic: '  ' }),
    ]
    // q3 有 2 條關係,q1 與 q2 各 1 條 → 大組內:丁(2),其後同數 1 依標籤字碼:丙(U+4E19)、甲(U+7532)
    const idx = buildIndex(graph(concepts, [rel('q3', 'q1'), rel('q3', 'q2')]))
    const groups = groupByTopic(concepts, idx)
    expect(groups.map((g) => g.topic)).toEqual(['大組', '未分類', '小組'])
    expect(groups[0].concepts.map((c) => c.label)).toEqual(['丁', '丙', '甲'])
    expect(groups[1].concepts.map((c) => c.label)).toEqual(['己', '戊'])
  })

  it('概念數相同的組維持檔案中先出現者在前', () => {
    const concepts = [concept('a', { topic: 'Z' }), concept('b', { topic: 'A' })]
    const idx = buildIndex(graph(concepts))
    expect(groupByTopic(concepts, idx).map((g) => g.topic)).toEqual(['Z', 'A'])
  })
})

describe('filterConcepts', () => {
  const concepts = [
    concept('a', { label: '苓桂朮甘湯' }),
    concept('b', { label: '澤瀉' }),
    { ...concept('c', { label: '茯苓' }), aliases: ['苓桂別名'] } as GraphConcept,
    concept('d', { label: '五苓散', note: '含苓桂' }),
  ]

  it('只比標籤,不比 aliases 與說明', () => {
    expect(filterConcepts(concepts, '苓桂').map((c) => c.id)).toEqual(['a'])
  })

  it('去頭尾空白;空字串回全部', () => {
    expect(filterConcepts(concepts, '  澤瀉 ').map((c) => c.id)).toEqual(['b'])
    expect(filterConcepts(concepts, '   ')).toHaveLength(4)
    expect(filterConcepts(concepts, '不存在的詞')).toEqual([])
  })
})

describe('initialCenter', () => {
  const concepts = [concept('a'), concept('b'), concept('c')]
  const rels = [rel('b', 'a'), rel('b', 'c'), rel('c', 'a')]
  const g = graph(concepts, rels)

  it('參數合法 → 用它', () => {
    expect(initialCenter(buildIndex(g), g.concepts, 'c')).toBe('c')
  })

  it('參數不存在或缺少 → 關係數最多者;同數取檔案中較前者', () => {
    const idx = buildIndex(g)
    // a:2 b:2 c:2 全同數 → 檔案中第一個
    expect(initialCenter(idx, g.concepts, 'nope')).toBe('a')
    expect(initialCenter(idx, g.concepts, undefined)).toBe('a')
    const g2 = graph(concepts, [rel('b', 'a'), rel('b', 'c')])
    expect(initialCenter(buildIndex(g2), g2.concepts, null)).toBe('b')
  })

  it('沒有概念 → null', () => {
    const g0 = graph([])
    expect(initialCenter(buildIndex(g0), g0.concepts, null)).toBeNull()
  })
})

describe('egoNeighbors', () => {
  it('以另一端去重、保留檔案中較前的關係、依種類排序', () => {
    const g = graph(
      [concept('x'), concept('b'), concept('c'), concept('d')],
      [
        rel('x', 'b', 'treated_by'),
        rel('c', 'x', 'belongs_to'),
        rel('b', 'x', 'causes'), // b 的第二條,被丟棄
        rel('x', 'd', 'causes'),
      ],
    )
    const out = egoNeighbors(buildIndex(g), 'x')
    expect(out.map((n) => [n.other, n.relation.type])).toEqual([
      ['c', 'belongs_to'],
      ['d', 'causes'],
      ['b', 'treated_by'],
    ])
  })

  it('同種類時維持檔案順序', () => {
    const g = graph([concept('x'), concept('b'), concept('c')], [rel('x', 'c'), rel('x', 'b')])
    expect(egoNeighbors(buildIndex(g), 'x').map((n) => n.other)).toEqual(['c', 'b'])
  })
})

describe('groupRelationsByType', () => {
  it('組依種類字串字母序,標題用短名,組內保持原順序', () => {
    const rs = [rel('a', 'b', 'treated_by'), rel('a', 'c', 'belongs_to'), rel('a', 'd', 'treated_by'), rel('a', 'e', 'prevents')]
    const groups = groupRelationsByType(rs)
    expect(groups.map((g) => [g.type, g.label, g.relations.length])).toEqual([
      ['belongs_to', '屬於', 1],
      ['prevents', 'prevents', 1],
      ['treated_by', '調理', 2],
    ])
  })
})

describe('egoLayout', () => {
  function neighborsOf(n: number) {
    const concepts = [concept('x'), ...Array.from({ length: n }, (_, i) => concept(`n${i}`))]
    const rels = Array.from({ length: n }, (_, i) => rel('x', `n${i}`))
    return egoNeighbors(buildIndex(graph(concepts, rels)), 'x')
  }

  it('16 個以下:單圈、有邊上文字;第一個在正上方', () => {
    const layout = egoLayout(neighborsOf(5), 800, 560)
    expect(layout.twoRings).toBe(false)
    expect(layout.cx).toBe(400)
    expect(layout.cy).toBe(298)
    expect(layout.rx).toBe(250)
    expect(layout.ry).toBe(225)
    expect(layout.points).toHaveLength(5)
    expect(layout.points[0].x).toBeCloseTo(400, 6)
    expect(layout.points[0].y).toBeCloseTo(73, 6)
    for (const p of layout.points) expect(p.showEdgeText).toBe(true)
    // 邊上文字在 55% 處
    expect(layout.points[0].edgeX).toBeCloseTo(400, 6)
    expect(layout.points[0].edgeY).toBeCloseTo(298 + (73 - 298) * 0.55, 6)
  })

  it('剛好 16 個仍是單圈;17 個起兩圈', () => {
    expect(egoLayout(neighborsOf(16), 800, 560).twoRings).toBe(false)
    expect(egoLayout(neighborsOf(17), 800, 560).twoRings).toBe(true)
  })

  it('20 個:奇數位半徑 × 0.68、都不帶邊上文字、第一個在正上方', () => {
    const layout = egoLayout(neighborsOf(20), 800, 560)
    expect(layout.twoRings).toBe(true)
    expect(layout.points[0].x).toBeCloseTo(400, 6)
    expect(layout.points[0].y).toBeCloseTo(73, 6)
    layout.points.forEach((p, i) => {
      const norm = Math.hypot((p.x - 400) / 250, (p.y - 298) / 225)
      expect(norm).toBeCloseTo(i % 2 === 1 ? 0.68 : 1, 6)
      expect(p.showEdgeText).toBe(false)
    })
  })

  it('半徑下限 60', () => {
    const layout = egoLayout(neighborsOf(3), 100, 100)
    expect(layout.rx).toBe(60)
    expect(layout.ry).toBe(60)
  })

  it('標籤對齊:右側 start、左側 end、上下 middle', () => {
    const layout = egoLayout(neighborsOf(4), 800, 560)
    // 角度:上、右、下、左
    expect(layout.points.map((p) => p.anchor)).toEqual(['middle', 'start', 'middle', 'end'])
  })
})

describe('egoLayout 多圈與標籤不重疊', () => {
  function neighborsOf(n: number) {
    const concepts = [concept('x'), ...Array.from({ length: n }, (_, i) => concept(`n${i}`))]
    const rels = Array.from({ length: n }, (_, i) => rel('x', `n${i}`))
    return egoNeighbors(buildIndex(graph(concepts, rels)), 'x')
  }
  // 長短不一的全形標籤(5~10 字,含超過截短上限的)
  const labelOf = (id: string): string => '一二三四五六七八九十'.slice(0, 5 + (Number(id.slice(1)) % 6))
  const overlap = (a: ReturnType<typeof egoLabelBox>, b: ReturnType<typeof egoLabelBox>): boolean =>
    a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1

  it('圈數隨數量增加:≤16 一圈、17~30 兩圈、31~44 三圈、之後四圈封頂', () => {
    expect([0, 16, 17, 30, 31, 44, 45, 200].map(ringCount)).toEqual([1, 1, 2, 2, 3, 3, 4, 4])
  })

  it('40 個相鄰:至少三圈,且每圈都有人', () => {
    const layout = egoLayout(neighborsOf(40), 800, 560, labelOf)
    expect(layout.rings).toBeGreaterThanOrEqual(3)
    const radii = new Set(
      layout.points.map((p) => Math.hypot((p.x - layout.cx) / layout.rx, (p.y - layout.cy) / layout.ry).toFixed(3)),
    )
    expect(radii.size).toBe(layout.rings)
  })

  it.each([
    [800, 560],
    [1000, 640],
  ])('%i×%i:17、25、30、40 個相鄰時,任兩個標籤的估算外框都不重疊、也不壓到別的節點', (w, h) => {
    for (const n of [17, 25, 30, 40]) {
      const layout = egoLayout(neighborsOf(n), w, h, labelOf)
      const boxes = layout.points.map(egoLabelBox)
      for (let i = 0; i < n; i++) {
        for (let j = i + 1; j < n; j++) expect(overlap(boxes[i], boxes[j]), `n=${n} 標籤 ${i}、${j}`).toBe(false)
        for (let j = 0; j < n; j++) {
          if (i === j) continue
          const node = { x0: layout.points[j].x - 7, x1: layout.points[j].x + 7, y0: layout.points[j].y - 7, y1: layout.points[j].y + 7 }
          expect(overlap(boxes[i], node), `n=${n} 標籤 ${i} 壓到節點 ${j}`).toBe(false)
        }
      }
    }
  })

  // 真瀏覽器量到的實際畫布尺寸:800 寬單欄 737×361、1440 寬 544×643。
  // 自造 40 個長度接近真實資料的中文標籤(2~12 字,含括號與超過截短上限者)。
  const REAL_LABELS = [
    '糖尿病', '貧血(血色差)', '頭暈', '桂枝證', '少陽', '柴胡加龍骨牡蠣湯(柴龍牡)', '腹動悸', '水道系統(氣分)',
    '失眠', '口乾舌燥', '小便不利', '胸脅苦滿', '往來寒熱', '脈弦細', '舌苔白膩', '虛煩不得眠',
    '心下痞', '大便溏', '手腳冰冷', '盜汗', '自汗', '惡風', '項背強', '咳嗽痰多',
    '氣短', '心悸', '水腫', '腰痠', '耳鳴', '目眩', '黃疸', '月經不調(經期延後)',
    '五更瀉', '下利清穀', '嘔吐', '噯氣', '腹脹滿', '便秘', '煩躁易怒', '健忘',
  ]
  const CENTER_LABEL = '水道系統(氣分)'
  const realLabelOf = (id: string): string => REAL_LABELS[Number(id.slice(1))]

  it.each([
    [737, 361],
    [544, 643],
  ])('%i×%i 實際畫布、40 個相鄰:標籤都在畫布內、不壓任何圓點(含自己的)與中心方塊、兩兩不重疊', (w, h) => {
    const layout = egoLayout(neighborsOf(40), w, h, realLabelOf, CENTER_LABEL)
    const n = layout.points.length
    expect(n).toBe(40)
    // 中心方塊:寬 = 字數 × 16 + 28、高 38(與 ConceptEgoGraph.vue 的 rect 一致)
    const cw = CENTER_LABEL.length * 16 + 28
    const center = { x0: layout.cx - cw / 2, x1: layout.cx + cw / 2, y0: layout.cy - 19, y1: layout.cy + 19 }
    const boxes = layout.points.map(egoLabelBox)
    for (let i = 0; i < n; i++) {
      const name = layout.points[i].full
      const bx = boxes[i]
      expect(
        bx.x0 >= 2 && bx.x1 <= w - 2 && bx.y0 >= 2 && bx.y1 <= h - 2,
        `標籤 ${name} 超出畫布 ${w}×${h}:x ${bx.x0.toFixed(1)}~${bx.x1.toFixed(1)}、y ${bx.y0.toFixed(1)}~${bx.y1.toFixed(1)}`,
      ).toBe(true)
      expect(overlap(boxes[i], center), `標籤 ${name} 壓到中心方塊`).toBe(false)
      for (let j = 0; j < n; j++) {
        const p = layout.points[j]
        const dot = { x0: p.x - 7, x1: p.x + 7, y0: p.y - 7, y1: p.y + 7 }
        expect(overlap(boxes[i], dot), `標籤 ${name} 壓到${i === j ? '自己' : ` ${layout.points[j].full} `}的圓點`).toBe(false)
        if (j > i) expect(overlap(boxes[i], boxes[j]), `標籤 ${name} 與 ${p.full} 重疊`).toBe(false)
      }
    }
  })

  it('字框高度與實際字型相符:14px × 約 1.27 行高 ≈ 17.8px,估算不矮於它', () => {
    const layout = egoLayout(neighborsOf(3), 800, 560)
    const b = egoLabelBox(layout.points[0])
    expect(b.y1 - b.y0).toBeGreaterThanOrEqual(17.8)
  })

  it('同圈相鄰(角度上連續)的標籤估算寬度不重疊', () => {
    const layout = egoLayout(neighborsOf(40), 800, 560, labelOf)
    const rings = layout.rings
    for (let i = 0; i + rings < layout.points.length; i++) {
      expect(overlap(egoLabelBox(layout.points[i]), egoLabelBox(layout.points[i + rings]))).toBe(false)
    }
  })

  it('標籤截短:超過 8 字留 7 字加「…」,全名留在 full;短的原樣', () => {
    expect(truncateLabel('一二三四五六七八')).toBe('一二三四五六七八')
    expect(truncateLabel('一二三四五六七八九')).toBe('一二三四五六七…')
    expect(truncateLabel('𠀀𠀁𠀂𠀃𠀄𠀅𠀆𠀇𠀈')).toBe('𠀀𠀁𠀂𠀃𠀄𠀅𠀆…')
    const layout = egoLayout(neighborsOf(3), 800, 560, () => '一二三四五六七八九十')
    expect(layout.points[0].text).toBe('一二三四五六七…')
    expect(layout.points[0].full).toBe('一二三四五六七八九十')
    expect(estimateLabelWidth('一二a')).toBe(14 + 14 + 8)
  })
})

describe('refText', () => {
  it('錄音有時間:「第一集 12:34」(754200 毫秒)', () => {
    expect(refText(ref({ start_ms: 754200 }), source())).toBe('第一集 12:34')
  })

  it('超過一小時:h:mm:ss', () => {
    expect(refText(ref({ start_ms: 3723000 }), source())).toBe('第一集 1:02:03')
  })

  it('錄音沒有時間 → 第 a–b 行;a=b → 第 a 行', () => {
    expect(refText(ref(), source())).toBe('第一集 第 12–18 行')
    expect(refText(ref({ line_from: 5, line_to: 5 }), source({ timed: false }))).toBe('第一集 第 5 行')
  })

  it('文件 → 第 a–b 行', () => {
    expect(refText(ref(), source({ kind: 'document', doc_type: 'txt', item_title: '講義', timed: false }))).toBe(
      '講義 第 12–18 行',
    )
  })

  it('對不上 → 來源檔名 + 行號 + 字面句', () => {
    const unmatched = source({ item_id: null, item_title: null, kind: null, file: 'x.txt', timed: false })
    expect(refText(ref(), unmatched)).toBe('x.txt 第 12–18 行(這個分類找不到此來源)')
    expect(refText(ref({ line_from: 3, line_to: 3 }), unmatched)).toBe('x.txt 第 3 行(這個分類找不到此來源)')
  })

  it('來源 id 不在 sources 中 → 視為對不上,以 source id 代替檔名', () => {
    expect(refText(ref({ source: 'sX' }), undefined)).toBe('sX 第 12–18 行(這個分類找不到此來源)')
  })
})

describe('refLink', () => {
  it('錄音帶 t(秒,754.2)', () => {
    expect(refLink(ref({ start_ms: 754200 }), source())).toEqual({ path: '/items/7/play', query: { t: '754.2' } })
  })

  it('錄音沒有時間:不帶 t', () => {
    expect(refLink(ref({ start_ms: null }), source())).toEqual({ path: '/items/7/play' })
    // timed 為假時即使有 start_ms 也不帶(不硬配時間)
    expect(refLink(ref({ start_ms: 1000 }), source({ timed: false }))).toEqual({ path: '/items/7/play' })
  })

  it('文件有定位行 → from=to=定位行', () => {
    const doc = source({ kind: 'document', doc_type: 'txt', timed: false, item_id: 9 })
    expect(refLink(ref({ line_from: 12, line_to: 18, anchor_line: 15 }), doc)).toEqual({
      path: '/items/9/view',
      query: { from: '15', to: '15' },
    })
  })

  it('文件沒有定位行 → from/to=範圍', () => {
    const doc = source({ kind: 'document', doc_type: 'md', timed: false, item_id: 9 })
    expect(refLink(ref(), doc)).toEqual({ path: '/items/9/view', query: { from: '12', to: '18' } })
  })

  it('PDF 也走檢視頁(page 為 null)', () => {
    const doc = source({ kind: 'document', doc_type: 'pdf', timed: false, item_id: 9 })
    expect(refLink(ref(), doc)).toEqual({ path: '/items/9/view', query: { from: '12', to: '18' } })
  })

  it('對不上 → null', () => {
    expect(refLink(ref(), source({ item_id: null, kind: null }))).toBeNull()
    expect(refLink(ref(), undefined)).toBeNull()
  })
})
