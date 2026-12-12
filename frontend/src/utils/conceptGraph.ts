// 概念圖頁用的純函式與常數(knowledge-graph design D9)。
// utils/ 不 import services/:型別以 import type 引用(同 citations.ts)。
import type {
  ConceptGraphRead,
  GraphConcept,
  GraphGroup,
  GraphRef,
  GraphRelation,
  GraphSource,
} from '../services/graph'
import { sourceLink, type RouteLocation } from './citations'
import { formatMs } from './format'

export const RELATION_LABELS: Record<string, string> = {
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
}

// 全部與白底對比 ≥ 4.5:1,且都不是強調色 #2F5D7C(app-shell 視覺基準)。
export const RELATION_COLORS: Record<string, string> = {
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
}

// 「其他」種類的色(與 references 同值)。
export const OTHER_RELATION_COLOR = '#66737D'

// 句型:A <pre> B[ <post>];未知種類另算。
const SENTENCE_PARTS: Record<string, { pre: string; post: string }> = {
  treated_by: { pre: '可用', post: '調理' },
  manifests_as: { pre: '表現為', post: '' },
  causes: { pre: '導致', post: '' },
  diagnosed_by: { pre: '可由', post: '診察' },
  belongs_to: { pre: '屬於', post: '' },
  contrasts_with: { pre: '與', post: '對比' },
  references: { pre: '提到', post: '' },
  conceptually_related_to: { pre: '與', post: '相關' },
  semantically_similar_to: { pre: '與', post: '相近' },
  rationale_for: { pre: '說明了', post: '' },
}

export function relationLabel(type: string): string {
  return Object.hasOwn(RELATION_LABELS, type) ? RELATION_LABELS[type] : type
}

export function relationColor(type: string): string {
  return Object.hasOwn(RELATION_COLORS, type) ? RELATION_COLORS[type] : OTHER_RELATION_COLOR
}

// 卡片要把「另一端」做成按鈕,所以句型拆成前後兩段給模板用。
export function sentenceParts(type: string): { pre: string; post: string } {
  return Object.hasOwn(SENTENCE_PARTS, type) ? SENTENCE_PARTS[type] : { pre: '與', post: `有關(${type})` }
}

export function relationSentence(type: string, a: string, b: string): string {
  const { pre, post } = sentenceParts(type)
  return `${a} ${pre} ${b}${post ? ` ${post}` : ''}`
}

export interface GraphIndex {
  byId: Map<string, GraphConcept>
  // 與該概念相連的關係(兩端都算),維持檔案順序
  adj: Map<string, GraphRelation[]>
  groupsOf: Map<string, GraphGroup[]>
  sources: Map<string, GraphSource>
}

export function buildIndex(graph: ConceptGraphRead): GraphIndex {
  const byId = new Map(graph.concepts.map((c) => [c.id, c]))
  const adj = new Map<string, GraphRelation[]>(graph.concepts.map((c) => [c.id, []]))
  for (const r of graph.relations) {
    adj.get(r.from)?.push(r)
    adj.get(r.to)?.push(r)
  }
  const groupsOf = new Map<string, GraphGroup[]>()
  for (const g of graph.groups) {
    for (const id of g.concepts) {
      const list = groupsOf.get(id) ?? []
      list.push(g)
      groupsOf.set(id, list)
    }
  }
  const sources = new Map(graph.sources.map((s) => [s.id, s]))
  return { byId, adj, groupsOf, sources }
}

export function degreeOf(index: GraphIndex, id: string): number {
  return index.adj.get(id)?.length ?? 0
}

function byCodePoint(a: string, b: string): number {
  return a < b ? -1 : a > b ? 1 : 0
}

export const UNCATEGORIZED = '未分類'

export interface TopicGroup {
  topic: string
  concepts: GraphConcept[]
}

// 組依概念數由多到少(同數維持先出現者在前)、組內依關係數由多到少(同數依標籤字碼)。
export function groupByTopic(concepts: GraphConcept[], index: GraphIndex): TopicGroup[] {
  const groups = new Map<string, GraphConcept[]>()
  for (const c of concepts) {
    const topic = c.topic?.trim() || UNCATEGORIZED
    const list = groups.get(topic) ?? []
    list.push(c)
    groups.set(topic, list)
  }
  const out = [...groups.entries()].map(([topic, list]) => ({
    topic,
    concepts: list
      .slice()
      .sort((x, y) => degreeOf(index, y.id) - degreeOf(index, x.id) || byCodePoint(x.label, y.label)),
  }))
  // Array.prototype.sort 是穩定排序:同數維持原順序
  return out.sort((x, y) => y.concepts.length - x.concepts.length)
}

// 只比標籤(不比 aliases、不比說明);去頭尾空白;空查詢回全部。
export function filterConcepts(concepts: GraphConcept[], query: string): GraphConcept[] {
  const q = query.trim()
  if (!q) return concepts
  return concepts.filter((c) => c.label.includes(q))
}

// 參數存在於概念中就用它;否則關係數最多者(同數取檔案中較前者)。
export function initialCenter(
  index: GraphIndex,
  concepts: GraphConcept[],
  param: string | null | undefined,
): string | null {
  if (param && index.byId.has(param)) return param
  let best: string | null = null
  let bestDeg = -1
  for (const c of concepts) {
    const d = degreeOf(index, c.id)
    if (d > bestDeg) {
      best = c.id
      bestDeg = d
    }
  }
  return best
}

export interface Neighbor {
  other: string
  relation: GraphRelation
}

// 以「另一端」去重,保留檔案中較前的那條關係;依種類字串排序(穩定)。
export function egoNeighbors(index: GraphIndex, id: string): Neighbor[] {
  const seen = new Map<string, GraphRelation>()
  for (const r of index.adj.get(id) ?? []) {
    const other = r.from === id ? r.to : r.from
    if (!index.byId.has(other)) continue
    if (!seen.has(other)) seen.set(other, r)
  }
  return [...seen.entries()]
    .map(([other, relation]) => ({ other, relation }))
    .sort((x, y) => byCodePoint(x.relation.type, y.relation.type))
}

export interface RelationGroup {
  type: string
  label: string
  relations: GraphRelation[]
}

// 卡片用:依種類字串字母序分組,組內維持原順序。
export function groupRelationsByType(relations: GraphRelation[]): RelationGroup[] {
  const groups = new Map<string, GraphRelation[]>()
  for (const r of relations) {
    const list = groups.get(r.type) ?? []
    list.push(r)
    groups.set(r.type, list)
  }
  return [...groups.entries()]
    .sort((x, y) => byCodePoint(x[0], y[0]))
    .map(([type, list]) => ({ type, label: relationLabel(type), relations: list }))
}

export interface EgoPoint {
  other: string
  relation: GraphRelation
  x: number
  y: number
  // 顯示用標籤(過長時截短加「…」)與全名(給 <title>)
  text: string
  full: string
  // 標籤文字位置與對齊
  anchor: 'start' | 'end' | 'middle'
  tx: number
  ty: number
  // 邊上關係短名的位置(在邊的 55% 處);showEdgeText 為假時不畫
  edgeX: number
  edgeY: number
  showEdgeText: boolean
}

export interface EgoLayout {
  cx: number
  cy: number
  rx: number
  ry: number
  rings: number
  twoRings: boolean
  points: EgoPoint[]
}

export const TWO_RING_THRESHOLD = 16
export const RING_CAPACITY = 14
export const MAX_RINGS = 4
export const MAX_LABEL_CHARS = 8
const RING_SCALES: number[][] = [[1], [1, 0.68], [1, 0.76, 0.52], [1, 0.8, 0.6, 0.4]]

// 圈數隨相鄰數增加:16 個以下單圈,之後每多一圈容納約 14 個,最多 4 圈。
export function ringCount(n: number): number {
  if (n <= TWO_RING_THRESHOLD) return 1
  return Math.min(MAX_RINGS, 2 + Math.floor((n - TWO_RING_THRESHOLD - 1) / RING_CAPACITY))
}

// 長標籤截短:超過 MAX_LABEL_CHARS 個字時留前 MAX_LABEL_CHARS - 1 個再加「…」(以字碼點計)。
export function truncateLabel(label: string, max: number = MAX_LABEL_CHARS): string {
  const chars = [...label]
  return chars.length <= max ? label : chars.slice(0, max - 1).join('') + '…'
}

export const LABEL_FONT = 14
// 字框高:ConceptEgoGraph.vue 的 `.node text` 字級 14px、SVG 文字未設 line-height(normal);
// 真瀏覽器(中文字型)量到單行字框約 17.8px,即字級 × 約 1.27,向上取整為 18。
export const LABEL_HEIGHT = Math.ceil(LABEL_FONT * 1.27)

// 中心方塊(與 ConceptEgoGraph.vue 的 rect 一致):寬 = 字數 × 16(字級)+ 28 內距、高 38。
export const CENTER_PAD = 28
export const CENTER_HEIGHT = 38
export function centerBoxWidth(label: string): number {
  return label.length * 16 + CENTER_PAD
}

// 標籤寬度的估算(14px 字體):全形字 14、其餘 8。
export function estimateLabelWidth(text: string): number {
  let w = 0
  for (const ch of text) w += (ch.codePointAt(0) ?? 0) >= 0x2e80 || ch === '…' ? LABEL_FONT : 8
  return w
}

export interface LabelBox {
  x0: number
  x1: number
  y0: number
  y1: number
}

// 標籤文字估算的外框(依對齊方式與基線 ty)。
export function egoLabelBox(p: EgoPoint): LabelBox {
  const w = estimateLabelWidth(p.text)
  const x0 = p.anchor === 'start' ? p.tx : p.anchor === 'end' ? p.tx - w : p.tx - w / 2
  return { x0, x1: x0 + w, y0: p.ty - LABEL_HEIGHT + 3, y1: p.ty + 3 }
}

// 移植自 learn.html 的 drawEgo:橢圓把名稱攤開,從正上方順時針;> 16 個時依序輪流放在各圈(外到內)。
export function egoLayout(
  neighbors: Neighbor[],
  width: number,
  height: number,
  labelOf: (id: string) => string = (id) => id,
  centerLabel: string = '',
): EgoLayout {
  const cx = width / 2
  const cy = height / 2 + 18
  const rx = Math.max(60, width / 2 - 150)
  const ry = Math.max(60, height / 2 - 55)
  const n = neighbors.length
  const rings = ringCount(n)
  const scales = RING_SCALES[rings - 1]
  const points = neighbors.map(({ other, relation }, i): EgoPoint => {
    const angle = -Math.PI / 2 + (2 * Math.PI * i) / Math.max(n, 1)
    const k = scales[i % rings]
    const x = cx + rx * k * Math.cos(angle)
    const y = cy + ry * k * Math.sin(angle)
    const c = Math.cos(angle)
    const anchor = c > 0.3 ? 'start' : c < -0.3 ? 'end' : 'middle'
    const tx = anchor === 'start' ? x + 11 : anchor === 'end' ? x - 11 : x
    const ty = anchor === 'middle' ? (y < cy ? y - 13 : y + 22) : y + 5
    const full = labelOf(other)
    return {
      other,
      relation,
      x,
      y,
      text: truncateLabel(full),
      full,
      anchor,
      tx,
      ty,
      edgeX: cx + (x - cx) * 0.55,
      edgeY: cy + (y - cy) * 0.55,
      showEdgeText: rings === 1,
    }
  })
  if (rings > 1) avoidLabelOverlap(points, cx, cy, centerLabel, width, height)
  return { cx, cy, rx, ry, rings, twoRings: rings > 1, points }
}

const NODE_HALF = 8
const MAX_SHIFT_STEPS = 8

function hits(a: LabelBox, b: LabelBox): boolean {
  return a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1
}

const CANVAS_MARGIN = 2
// 水平微移的候選(離圓點越來越遠;中間對齊的左右都試)。
const DX_BY_ANCHOR: Record<EgoPoint['anchor'], number[]> = {
  start: [0, 6, 12, 18],
  end: [0, -6, -12, -18],
  middle: [0, -8, 8, -16, 16],
}

// 多圈時依序為每個標籤找位置。硬障礙:自己的圓點、所有其他節點圓點、中心方塊(依實際中心標籤寬度)、
// 畫布邊界(外框超出 [margin, w-margin]×[margin, h-margin] 就會被 SVG 裁掉);軟障礙:已放好的標籤。
// 先試原位,再上下錯開(每次一行高,優先方向為上半往上、其餘往下,另一個方向也試)並搭配水平微移;
// 找不到連標籤都不重疊的位置時放寬成只避硬障礙;仍沒有就把標籤截得更短(全名仍在 <title>)再找;
// 最後才留在原位。絕不為了避標籤而壓圓點、中心方塊或超出畫布。
function avoidLabelOverlap(
  points: EgoPoint[],
  cx: number,
  cy: number,
  centerLabel: string,
  width: number,
  height: number,
): void {
  const nodes = points.map((p): LabelBox => ({
    x0: p.x - NODE_HALF,
    x1: p.x + NODE_HALF,
    y0: p.y - NODE_HALF,
    y1: p.y + NODE_HALF,
  }))
  const cw = centerBoxWidth(centerLabel)
  const center: LabelBox = {
    x0: cx - cw / 2,
    x1: cx + cw / 2,
    y0: cy - CENTER_HEIGHT / 2,
    y1: cy + CENTER_HEIGHT / 2,
  }
  const inside = (b: LabelBox): boolean =>
    b.x0 >= CANVAS_MARGIN && b.x1 <= width - CANVAS_MARGIN && b.y0 >= CANVAS_MARGIN && b.y1 <= height - CANVAS_MARGIN
  const placed: LabelBox[] = []
  points.forEach((p) => {
    const dir = p.anchor === 'middle' && p.y < cy ? -1 : 1
    const search = (avoidLabels: boolean): { dy: number; dx: number } | null => {
      for (let step = 0; step <= MAX_SHIFT_STEPS; step++) {
        for (const sign of step === 0 ? [1] : [dir, -dir]) {
          for (const dx of DX_BY_ANCHOR[p.anchor]) {
            const dy = sign * step * LABEL_HEIGHT
            const box = egoLabelBox({ ...p, tx: p.tx + dx, ty: p.ty + dy })
            const clear =
              inside(box) &&
              !hits(box, center) &&
              !nodes.some((nb) => hits(box, nb)) &&
              (!avoidLabels || !placed.some((b) => hits(box, b)))
            if (clear) return { dy, dx }
          }
        }
      }
      return null
    }
    const origText = p.text
    let chosen: { dy: number; dx: number } | null = null
    // 先用原本的顯示字;放不下就一字一字截短(至少留 2 字)
    for (let max = Math.min(MAX_LABEL_CHARS, [...p.full].length); chosen === null && max >= 2; max--) {
      p.text = truncateLabel(p.full, max)
      chosen = search(true) ?? search(false)
    }
    if (chosen !== null) {
      p.ty += chosen.dy
      p.tx += chosen.dx
    } else {
      p.text = origText
    }
    placed.push(egoLabelBox(p))
  })
}

function rangeText(ref: GraphRef): string {
  return ref.line_from === ref.line_to
    ? `第 ${ref.line_from} 行`
    : `第 ${ref.line_from}–${ref.line_to} 行`
}

function matched(source: GraphSource | undefined): source is GraphSource & { item_id: number } {
  return source !== undefined && source.item_id !== null
}

// 出處文字:對上的來源「<項目標題> <時間或行範圍>」;對不上的純文字帶註記。
export function refText(ref: GraphRef, source: GraphSource | undefined): string {
  if (!matched(source)) {
    return `${source?.file ?? ref.source} ${rangeText(ref)}(這個分類找不到此來源)`
  }
  const title = source.item_title ?? source.file
  if (source.kind === 'recording' && source.timed && ref.start_ms !== null) {
    return `${title} ${formatMs(ref.start_ms)}`
  }
  return `${title} ${rangeText(ref)}`
}

// 出處連結:交給既有 sourceLink;對不上回 null(畫成純文字)。
export function refLink(ref: GraphRef, source: GraphSource | undefined): RouteLocation | null {
  if (!matched(source) || source.kind === null) return null
  const anchored = ref.anchor_line !== null
  const link = sourceLink({
    item_id: source.item_id,
    kind: source.kind,
    doc_type: source.doc_type,
    timed: source.timed,
    start_ms: ref.start_ms,
    page: null,
    heading_path: null,
    line_from: anchored ? ref.anchor_line : ref.line_from,
    line_to: anchored ? ref.anchor_line : ref.line_to,
  })
  return link.type === 'route' ? link.to : null
}
