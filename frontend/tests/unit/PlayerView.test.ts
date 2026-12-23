import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory } from 'vue-router'
import { defineComponent, h, ref } from 'vue'

vi.mock('../../src/services/api', () => ({
  listCategories: vi.fn(),
  listItems: vi.fn(),
  moveItem: vi.fn(),
  deleteItem: vi.fn(),
  getItem: vi.fn(),
  getTranscript: vi.fn(),
  audioUrl: (id: number) => `/api/v1/items/${id}/audio`,
}))
vi.mock('../../src/services/pageLinks', () => ({
  getPageLinks: vi.fn(),
  setPageOffset: vi.fn(),
  linkDocuments: vi.fn(),
  reorderDocuments: vi.fn(),
  unlinkDocument: vi.fn(),
  addMark: vi.fn(),
  patchMark: vi.fn(),
  deleteMark: vi.fn(),
  addRange: vi.fn(),
  confirmRange: vi.fn(),
  deleteRange: vi.fn(),
}))
// 注入:jsdom 的版面矩形全是 0,「看不看得到」由測試決定
vi.mock('../../src/utils/scroll', () => ({ isOutOfView: vi.fn() }))

import * as api from '../../src/services/api'
import type { Item, Transcript } from '../../src/services/api'
import { createAppRouter } from '../../src/router'
import * as pageLinks from '../../src/services/pageLinks'
import type { PageLinksRead } from '../../src/services/pageLinks'
import { doc, docB, links, mark } from './pageLinksFakes'
import { FakeImage } from './imageFake'
import { isOutOfView } from '../../src/utils/scroll'
import PlayerView from '../../src/views/PlayerView.vue'

const m = vi.mocked(api)
const pl = vi.mocked(pageLinks)
const noLinks: PageLinksRead = { documents: [], ranges: [], marks: [] }
const outOfView = vi.mocked(isOutOfView)

// 替身 HTMLMediaElement 屬性
const media = { currentTime: 0, duration: 100, playbackRate: 1 }
const play = vi.fn()
const scrollIntoView = vi.fn()

function installMediaStubs(): void {
  const proto = HTMLMediaElement.prototype
  for (const key of ['currentTime', 'duration', 'playbackRate'] as const) {
    Object.defineProperty(proto, key, {
      configurable: true,
      get: () => media[key],
      set: (v: number) => {
        media[key] = v
      },
    })
  }
  Object.defineProperty(proto, 'play', { configurable: true, value: play })
  Object.defineProperty(proto, 'pause', { configurable: true, value: vi.fn() })
  Element.prototype.scrollIntoView = scrollIntoView
}

const cues = [
  { start_ms: 0, end_ms: 4000, text: '第一句' },
  { start_ms: 4000, end_ms: 12000, text: '第二句' },
  { start_ms: 12000, end_ms: 15000, text: '第三句' },
]

function item(over: Partial<Item> = {}): Item {
  return {
    id: 1,
    kind: 'recording',
    doc_type: null,
    category_id: 1,
    title: '週會',
    recorded_at: '2026-11-30T14:05:09',
    duration_s: 100,
    timed: true,
    source_changed: false,
    edited_pages: 0,
    ...over,
  }
}

// 「離開頁面」只卸載播放頁、不卸載整個 app:app 一卸載 router 會把目前路由重設成 `/`
const onPage = ref(true)
const Host = defineComponent({ setup: () => () => (onPage.value ? h(PlayerView) : null) })
async function leave(): Promise<void> {
  onPage.value = false
  await flushPromises()
}

async function mountView(opts: { transcript?: Transcript; item?: Partial<Item>; url?: string } = {}) {
  m.getItem.mockResolvedValue(item(opts.item))
  m.getTranscript.mockResolvedValue(opts.transcript ?? { cues, lines: cues.map((c) => c.text) })
  m.listCategories.mockResolvedValue([
    { id: 1, name: '會議', item_count: 1, has_graph: false },
    { id: 2, name: '講座', item_count: 0, has_graph: false },
  ])
  m.listItems.mockResolvedValue([])
  const router = createAppRouter(createMemoryHistory())
  await router.push(opts.url ?? '/items/1/play')
  await router.isReady()
  const wrapper = mount(Host, { attachTo: document.body, global: { plugins: [createPinia(), router] } })
  await flushPromises()
  return { wrapper, router }
}

beforeEach(() => {
  onPage.value = true
  vi.resetAllMocks()
  media.currentTime = 0
  media.duration = 100
  media.playbackRate = 1
  play.mockReset()
  play.mockResolvedValue(undefined)
  scrollIntoView.mockReset()
  outOfView.mockReturnValue(false)
  installMediaStubs()
  pl.getPageLinks.mockResolvedValue(noLinks)
  FakeImage.reset(true)
  vi.stubGlobal('Image', FakeImage)
})

afterEach(() => {
  document.body.innerHTML = ''
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('PlayerView 播放控制', () => {
  it('audio 的 src 是音訊 URL,preload 為 metadata', async () => {
    const { wrapper } = await mountView()
    const audio = wrapper.get('[data-testid="audio"]')
    expect(audio.attributes('src')).toBe('/api/v1/items/1/audio')
    expect(audio.attributes('preload')).toBe('metadata')
  })

  it('位置 3 秒按 -5 → 0', async () => {
    const { wrapper } = await mountView()
    media.currentTime = 3
    await wrapper.get('[data-testid="back5"]').trigger('click')
    expect(media.currentTime).toBe(0)
  })

  it('位置 duration-2 按 +5 → duration', async () => {
    const { wrapper } = await mountView()
    media.currentTime = 98
    await wrapper.get('[data-testid="forward5"]').trigger('click')
    expect(media.currentTime).toBe(100)
  })

  it('一般的 -5 與 +5(未碰邊界)', async () => {
    const { wrapper } = await mountView()
    media.currentTime = 50
    await wrapper.get('[data-testid="back5"]').trigger('click')
    expect(media.currentTime).toBe(45)
    await wrapper.get('[data-testid="forward5"]').trigger('click')
    expect(media.currentTime).toBe(50)
  })

  it('選 1.5 → playbackRate = 1.5', async () => {
    const { wrapper } = await mountView()
    await wrapper.get('[data-testid="rate"]').setValue('1.5')
    expect(media.playbackRate).toBe(1.5)
  })
})

describe('PlayerView 點句與時間參數', () => {
  it('點第三句(12000 ms)→ currentTime = 12、play 被呼叫、第三句反白', async () => {
    const { wrapper } = await mountView()
    await wrapper.get('[data-testid="cue-2"]').trigger('click')
    expect(media.currentTime).toBe(12)
    expect(play).toHaveBeenCalledTimes(1)
    expect(wrapper.get('[data-testid="cue-2"]').classes()).toContain('current')
    expect(wrapper.get('[data-testid="cue-1"]').classes()).not.toContain('current')
  })

  it('?t=75.5 → loadedmetadata 後 currentTime = 75.5', async () => {
    const { wrapper } = await mountView({ url: '/items/1/play?t=75.5' })
    expect(media.currentTime).toBe(0)
    await wrapper.get('[data-testid="audio"]').trigger('loadedmetadata')
    expect(media.currentTime).toBe(75.5)
    expect(play).toHaveBeenCalled()
  })

  it('?t=abc → 0', async () => {
    const { wrapper } = await mountView({ url: '/items/1/play?t=abc' })
    await wrapper.get('[data-testid="audio"]').trigger('loadedmetadata')
    expect(media.currentTime).toBe(0)
    expect(wrapper.find('[data-testid="error"]').exists()).toBe(false)
  })

  it('?t 超過錄音長度 → 忽略', async () => {
    const { wrapper } = await mountView({ url: '/items/1/play?t=500' })
    await wrapper.get('[data-testid="audio"]').trigger('loadedmetadata')
    expect(media.currentTime).toBe(0)
  })

  it('play() 被拒 → 沒有錯誤元素,位置仍是該時間', async () => {
    play.mockRejectedValue(new DOMException('not allowed', 'NotAllowedError'))
    const { wrapper } = await mountView({ url: '/items/1/play?t=75.5' })
    await wrapper.get('[data-testid="audio"]').trigger('loadedmetadata')
    await flushPromises()
    expect(wrapper.find('[data-testid="error"]').exists()).toBe(false)
    expect(media.currentTime).toBe(75.5)
  })
})

describe('PlayerView 沒有逐句時間', () => {
  it('沒有 cues → 沒有可點的句子、列出 lines、有「沒有時間對應」', async () => {
    const { wrapper } = await mountView({
      transcript: { cues: null, lines: ['甲', '乙'] },
      item: { timed: false },
    })
    expect(wrapper.findAll('[data-testid^="cue-"]')).toHaveLength(0)
    expect(wrapper.findAll('[data-testid="line"]').map((l) => l.text())).toEqual(['甲', '乙'])
    expect(wrapper.get('[data-testid="tag-untimed"]').text()).toBe('沒有時間對應')
  })

  it('timed=false 但 cues 非空 → 播放頁沒有標記、句子照常可點', async () => {
    const { wrapper } = await mountView({ item: { timed: false } })
    expect(wrapper.find('[data-testid="tag-untimed"]').exists()).toBe(false)
    expect(wrapper.findAll('[data-testid^="cue-"]')).toHaveLength(3)
    media.currentTime = 0
    await wrapper.get('[data-testid="cue-1"]').trigger('click')
    expect(media.currentTime).toBe(4)
  })

  it('cues 為 null → 有標記(標記看 cues,不看 timed)', async () => {
    const { wrapper } = await mountView({
      transcript: { cues: null, lines: ['甲'] },
      item: { timed: true },
    })
    expect(wrapper.get('[data-testid="tag-untimed"]').text()).toBe('沒有時間對應')
  })

  it('timed=true 時沒有「沒有時間對應」', async () => {
    const { wrapper } = await mountView()
    expect(wrapper.find('[data-testid="tag-untimed"]').exists()).toBe(false)
  })
})

describe('PlayerView 回到目前位置', () => {
  // 先讓目前句存在(暫停時 seeked 到第二句),再模擬使用者捲動
  async function seekedToSecond(wrapper: Awaited<ReturnType<typeof mountView>>['wrapper']) {
    media.currentTime = 5
    await wrapper.get('[data-testid="audio"]').trigger('seeked')
    await flushPromises()
  }

  it('isOutOfView 為 true 並觸發 scroll → 出現按鈕;按下 → 消失且 scrollIntoView 被呼叫', async () => {
    const { wrapper } = await mountView()
    await seekedToSecond(wrapper)
    // 讓「自己的捲動」的忽略窗口過去
    await new Promise((r) => setTimeout(r, 120))
    scrollIntoView.mockClear()
    outOfView.mockReturnValue(true)
    await wrapper.get('[data-testid="transcript"]').trigger('scroll')
    expect(wrapper.find('[data-testid="return-btn"]').exists()).toBe(true)

    await wrapper.get('[data-testid="return-btn"]').trigger('click')
    expect(wrapper.find('[data-testid="return-btn"]').exists()).toBe(false)
    expect(scrollIntoView).toHaveBeenCalledTimes(1)
  })

  it('停止跟隨期間換句 → 不捲動', async () => {
    const { wrapper } = await mountView()
    await seekedToSecond(wrapper)
    await new Promise((r) => setTimeout(r, 120))
    outOfView.mockReturnValue(true)
    await wrapper.get('[data-testid="transcript"]').trigger('scroll')
    scrollIntoView.mockClear()
    media.currentTime = 13
    await wrapper.get('[data-testid="audio"]').trigger('seeked')
    await flushPromises()
    expect(scrollIntoView).not.toHaveBeenCalled()
    expect(wrapper.find('[data-testid="return-btn"]').exists()).toBe(true)
  })

  it('isOutOfView 為 false 並觸發 scroll → 按鈕不出現', async () => {
    const { wrapper } = await mountView()
    await seekedToSecond(wrapper)
    await new Promise((r) => setTimeout(r, 120))
    outOfView.mockReturnValue(false)
    await wrapper.get('[data-testid="transcript"]').trigger('scroll')
    expect(wrapper.find('[data-testid="return-btn"]').exists()).toBe(false)
  })

  it('跟隨中換句 → scrollIntoView 被呼叫', async () => {
    const { wrapper } = await mountView()
    await seekedToSecond(wrapper)
    expect(scrollIntoView).toHaveBeenCalledTimes(1)
  })

  it('自己觸發的捲動不算使用者捲動', async () => {
    const { wrapper } = await mountView()
    await seekedToSecond(wrapper) // 這裡會 scrollIntoView,開啟忽略窗口
    outOfView.mockReturnValue(true)
    await wrapper.get('[data-testid="transcript"]').trigger('scroll')
    expect(wrapper.find('[data-testid="return-btn"]').exists()).toBe(false)
  })
})

describe('PlayerView 標題選單', () => {
  it('分類只在選單裡;改分類 → 移動並留在本頁顯示新標題', async () => {
    const { wrapper, router } = await mountView()
    expect(wrapper.find('[data-testid="category-select"]').exists()).toBe(false)
    await wrapper.get('[data-testid="title-menu"]').trigger('click')
    m.moveItem.mockResolvedValue(item({ category_id: 2, title: '週會 (2)' }))
    await wrapper.get('[data-testid="category-select"]').setValue('2')
    await flushPromises()
    expect(m.moveItem).toHaveBeenCalledWith(1, 2)
    expect(wrapper.get('[data-testid="title"]').text()).toBe('週會 (2)')
    expect(router.currentRoute.value.path).toBe('/items/1/play')
  })

  it('刪除取消 → 沒呼叫;確認 → 呼叫並回 /', async () => {
    m.deleteItem.mockResolvedValue(undefined)
    const { wrapper, router } = await mountView()
    await wrapper.get('[data-testid="title-menu"]').trigger('click')
    await wrapper.get('[data-testid="delete-btn"]').trigger('click')
    await wrapper.get('[data-testid="confirm-cancel"]').trigger('click')
    await flushPromises()
    expect(m.deleteItem).not.toHaveBeenCalled()

    await wrapper.get('[data-testid="title-menu"]').trigger('click')
    await wrapper.get('[data-testid="delete-btn"]').trigger('click')
    await wrapper.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(m.deleteItem).toHaveBeenCalledWith(1)
    expect(router.currentRoute.value.path).toBe('/')
  })
})

describe('PlayerView 收到文件', () => {
  it('項目是文件 → 轉到檢視頁,不取逐字稿', async () => {
    const { wrapper, router } = await mountView({ item: { kind: 'document', doc_type: 'pdf', timed: false } })
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/items/1/view')
    expect(m.getTranscript).not.toHaveBeenCalled()
    expect(wrapper.find('[data-testid="audio"]').exists()).toBe(false)
  })
})

describe('PlayerView 頁首(app-shell)', () => {
  it('麵包屑為「播放錄音」,不含分類名;標題是 h1', async () => {
    const { wrapper } = await mountView()
    expect(wrapper.get('[data-testid="breadcrumb-current"]').text()).toBe('播放錄音')
    expect(wrapper.get('[data-testid="title"]').element.tagName).toBe('H1')
    expect(wrapper.get('[data-testid="breadcrumb"]').text()).not.toContain('會議')
  })

  it('載入失敗 → 錯誤顯示,麵包屑仍在', async () => {
    m.getItem.mockRejectedValue(new Error('找不到項目'))
    m.getTranscript.mockResolvedValue({ cues, lines: [] })
    m.listCategories.mockResolvedValue([])
    m.listItems.mockResolvedValue([])
    const router = createAppRouter(createMemoryHistory())
    await router.push('/items/999999/play')
    await router.isReady()
    const wrapper = mount(PlayerView, { attachTo: document.body, global: { plugins: [createPinia(), router] } })
    await flushPromises()
    expect(wrapper.find('[data-testid="error"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="breadcrumb"]').exists()).toBe(true)
  })
})

describe('PlayerView 沒有連結時不變', () => {
  const linkTestids = '[data-testid^="pane-"], [data-testid^="page-"], [data-testid^="mark-"], [data-testid^="pageref-"]'

  it('沒有任何講義元素,版面不是並排', async () => {
    const { wrapper } = await mountView()
    expect(pl.getPageLinks).toHaveBeenCalledWith(1)
    // 錨點:畫面確實掛好了
    expect(wrapper.find('[data-testid="cue-0"]').exists()).toBe(true)
    expect(wrapper.findAll(linkTestids)).toHaveLength(0)
    expect(wrapper.get('.player').classes()).not.toContain('linked')
    expect(wrapper.findAll('[data-testid="transcript"] button')).toHaveLength(3)
    expect(wrapper.findAll('[data-testid="transcript"] li').map((l) => l.element.childElementCount))
      .toEqual([1, 1, 1])
  })

  it('標題選單有「連結講義」;沒有逐句時間時沒有', async () => {
    const timed = await mountView()
    await timed.wrapper.get('[data-testid="title-menu"]').trigger('click')
    expect(timed.wrapper.get('[data-testid="link-docs-btn"]').text()).toBe('連結講義')
    const untimed = await mountView({ transcript: { cues: null, lines: ['甲'] } })
    await untimed.wrapper.get('[data-testid="title-menu"]').trigger('click')
    expect(untimed.wrapper.find('[data-testid="link-docs-btn"]').exists()).toBe(false)
  })

  it('連結資料讀取失敗:顯示原因,播放與字幕照常', async () => {
    pl.getPageLinks.mockRejectedValue(new Error('讀不到頁次'))
    const { wrapper } = await mountView()
    expect(wrapper.get('[data-testid="links-error"]').text()).toBe('讀不到頁次')
    await wrapper.get('[data-testid="cue-2"]').trigger('click')
    expect(media.currentTime).toBe(12)
    await wrapper.get('[data-testid="title-menu"]').trigger('click')
    expect(wrapper.find('[data-testid="link-docs-btn"]').exists()).toBe(false)
  })
})

// 4 秒那句講 31 頁(甲 PDF 33),12 秒那句講 34 頁(甲 PDF 36)
const linked = (over: Partial<PageLinksRead> = {}): PageLinksRead =>
  links({
    marks: [
      mark({ start_ms: 4000, cue_index: 1 }),
      mark({ id: 2, start_ms: 12_000, cue_index: 2, printed_page: 34, pdf_page: 36 }),
    ],
    ...over,
  })

async function mountLinked(data: PageLinksRead = linked(), url?: string) {
  pl.getPageLinks.mockResolvedValue(data)
  return mountView({ url })
}
type View = Awaited<ReturnType<typeof mountView>>['wrapper']
const shownPage = (w: View) =>
  (w.get('[data-testid="pane-page"]').element as HTMLInputElement).value
async function playTo(w: View, seconds: number) {
  media.currentTime = seconds
  await w.get('[data-testid="audio"]').trigger('seeked')
  await flushPromises()
}

describe('PlayerView 字幕旁的頁碼', () => {
  it('在句子按鈕外、名稱說得出哪一頁、多筆全部顯示', async () => {
    const { wrapper } = await mountLinked(
      linked({
        marks: [
          mark({ start_ms: 4000 }),
          mark({ id: 3, start_ms: 4000, printed_page: 40, pdf_page: 42 }),
        ],
      }),
    )
    const sentence = wrapper.get('[data-testid="cue-1"]')
    const row = sentence.element.parentElement!
    const pages = [...row.querySelectorAll('[data-testid^="pageref-"]')]
    expect(pages.map((p) => p.textContent?.trim())).toEqual(['31', '40'])
    for (const page of pages) expect(page.parentElement!.closest('button')).toBeNull()
    expect(pages[0]!.getAttribute('aria-label')).toBe('第 31 頁')
    // 沒有頁次的那句不多出元素
    expect(wrapper.get('[data-testid="cue-0"]').element.parentElement!.childElementCount).toBe(1)
  })

  it('點頁碼:講義翻過去,播放位置與狀態不變', async () => {
    const { wrapper } = await mountLinked()
    await playTo(wrapper, 13)
    expect(shownPage(wrapper)).toBe('34')
    await wrapper.get('[data-testid="pageref-1"]').trigger('click')
    expect(shownPage(wrapper)).toBe('31')
    expect(media.currentTime).toBe(13)
    expect(play).not.toHaveBeenCalled()
    expect(wrapper.find('[data-testid="pane-return"]').exists()).toBe(true)
  })

  it('對照:點句子 → 跳播、播放、講義跟隨', async () => {
    const { wrapper } = await mountLinked()
    await playTo(wrapper, 13)
    await wrapper.get('[data-testid="pane-next"]').trigger('click')
    await wrapper.get('[data-testid="cue-1"]').trigger('click')
    await flushPromises()
    expect(media.currentTime).toBe(4)
    expect(play).toHaveBeenCalledTimes(1)
    expect(shownPage(wrapper)).toBe('31')
    expect(wrapper.find('[data-testid="pane-return"]').exists()).toBe(false)
  })

  it('超出範圍停用;小於 1 顯示「PDF 1」', async () => {
    const { wrapper } = await mountLinked(
      linked({
        marks: [
          mark({ start_ms: 4000, pdf_page: 87, printed_page: 85, out_of_range: true }),
          mark({ id: 3, start_ms: 12_000, cue_index: 2, pdf_page: 1, printed_page: -1 }),
        ],
      }),
    )
    expect(wrapper.get('[data-testid="pageref-1"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('[data-testid="pageref-3"]').text()).toBe('PDF 1')
    expect(wrapper.get('[data-testid="pageref-3"]').attributes('aria-label')).toBe('PDF 1')
    expect(wrapper.get('[data-testid="pageref-3"]').attributes('disabled')).toBeUndefined()
  })

  it('頁次改變時字幕旁會更新(v-memo 的相依)', async () => {
    pl.patchMark.mockResolvedValue(linked({ marks: [mark({ start_ms: 4000, printed_page: 32 })] }))
    const { wrapper, router } = await mountLinked(linked(), '/items/1/play?edit=pages')
    const input = wrapper.get('[data-testid="mark-1-page"]')
    await input.trigger('focus')
    ;(input.element as HTMLInputElement).value = '32'
    await input.trigger('input')
    await input.trigger('blur')
    await flushPromises()
    await router.push('/items/1/play')
    await flushPromises()
    expect(wrapper.get('[data-testid="pageref-1"]').text()).toBe('32')
    expect(wrapper.find('[data-testid="pageref-2"]').exists()).toBe(false)
  })

  it('停在字幕畫面時頁次重讀 → 同一列跟著換(v-memo 的相依)', async () => {
    vi.useFakeTimers()
    pl.getPageLinks.mockResolvedValueOnce(linked({ documents: [doc({ recognizing: true })] }))
    pl.getPageLinks.mockResolvedValue(linked({ marks: [mark({ start_ms: 4000, printed_page: 32 })] }))
    const { wrapper } = await mountView()
    expect(wrapper.get('[data-testid="pageref-1"]').text()).toBe('31')
    await vi.advanceTimersByTimeAsync(2000)
    expect(wrapper.get('[data-testid="pageref-1"]').text()).toBe('32')
    expect(wrapper.find('[data-testid="pageref-2"]').exists()).toBe(false)
  })
})

describe('PlayerView 並排與跟隨', () => {
  it('已連結:有講義與翻頁列、版面並排、選單沒有「連結講義」、沒有選 PDF', async () => {
    const { wrapper } = await mountLinked()
    expect(wrapper.get('.player').classes()).toContain('linked')
    for (const name of ['pane-image', 'pane-prev', 'pane-page', 'pane-next', 'page-edit-btn']) {
      expect(wrapper.find(`[data-testid="${name}"]`).exists(), name).toBe(true)
    }
    expect(wrapper.find('[data-testid="pane-doc"]').exists()).toBe(false)
    await wrapper.get('[data-testid="title-menu"]').trigger('click')
    expect(wrapper.find('[data-testid="link-docs-btn"]').exists()).toBe(false)
  })

  it('兩份才有選單', async () => {
    const { wrapper } = await mountLinked(linked({ documents: [doc(), docB()] }))
    expect(wrapper.find('[data-testid="pane-doc"]').exists()).toBe(true)
  })

  it('跟著播放翻頁;翻頁後停住,按「回到目前頁」恢復', async () => {
    const { wrapper } = await mountLinked()
    await playTo(wrapper, 5)
    expect(shownPage(wrapper)).toBe('31')
    await wrapper.get('[data-testid="pane-next"]').trigger('click')
    await playTo(wrapper, 13)
    expect(shownPage(wrapper)).toBe('32')
    await wrapper.get('[data-testid="pane-return"]').trigger('click')
    expect(shownPage(wrapper)).toBe('34')
    expect(wrapper.find('[data-testid="pane-return"]').exists()).toBe(false)
  })

  it('與字幕的跟隨互相獨立:捲字幕不影響講義', async () => {
    const { wrapper } = await mountLinked()
    await playTo(wrapper, 5)
    await new Promise((r) => setTimeout(r, 120))
    outOfView.mockReturnValue(true)
    await wrapper.get('[data-testid="transcript"]').trigger('scroll')
    expect(wrapper.find('[data-testid="return-btn"]').exists()).toBe(true)
    await playTo(wrapper, 13)
    expect(shownPage(wrapper)).toBe('34')
    expect(wrapper.find('[data-testid="pane-return"]').exists()).toBe(false)
  })

  it('?t= 開啟時講義直接在那一頁', async () => {
    const { wrapper } = await mountLinked(linked(), '/items/1/play?t=13')
    await wrapper.get('[data-testid="audio"]').trigger('loadedmetadata')
    await flushPromises()
    expect(shownPage(wrapper)).toBe('34')
  })

  it('編輯圖示旁的筆數:有待確認才顯示', async () => {
    const clean = await mountLinked()
    expect(clean.wrapper.find('[data-testid="page-pending"]').exists()).toBe(false)
    const dirty = await mountLinked(
      linked({
        marks: [1, 2, 3].map((id) => mark({ id, start_ms: 4000, check_reason: 'corrected' })),
      }),
    )
    expect(dirty.wrapper.get('[data-testid="page-pending"]').text()).toBe('3')
    expect(dirty.wrapper.get('[data-testid="page-edit-btn"]').attributes('aria-label')).toBe(
      '編輯頁次',
    )
  })
})

describe('PlayerView 修正畫面與連結', () => {
  it('編輯 → ?edit=pages,音訊元素不換;完成 → 回播放,位置不變、講義跟隨', async () => {
    const { wrapper, router } = await mountLinked()
    await playTo(wrapper, 5)
    const audio = wrapper.get('[data-testid="audio"]').element
    await wrapper.get('[data-testid="pane-next"]').trigger('click')
    await wrapper.get('[data-testid="page-edit-btn"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query.edit).toBe('pages')
    expect(wrapper.find('[data-testid="page-link-editor"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="transcript"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="pane-next"]').exists()).toBe(false)
    expect(wrapper.get('[data-testid="audio"]').element).toBe(audio)
    await playTo(wrapper, 13)
    scrollIntoView.mockClear()
    await wrapper.get('[data-testid="editor-done"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query.edit).toBeUndefined()
    expect(media.currentTime).toBe(13)
    expect(shownPage(wrapper)).toBe('34')
    // 字幕清單重新掛上後捲回目前句
    expect(scrollIntoView).toHaveBeenCalled()
  })

  it('沒有連結時 ?edit=pages 被拿掉', async () => {
    const { wrapper, router } = await mountView({ url: '/items/1/play?edit=pages' })
    await flushPromises()
    expect(router.currentRoute.value.query.edit).toBeUndefined()
    expect(wrapper.find('[data-testid="page-link-editor"]').exists()).toBe(false)
  })

  it('解除最後一份 → 回到單欄播放畫面', async () => {
    pl.unlinkDocument.mockResolvedValue(noLinks)
    const { wrapper, router } = await mountLinked(linked(), '/items/1/play?edit=pages')
    await wrapper.get('[data-testid="unlink-7"]').trigger('click')
    await wrapper.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query.edit).toBeUndefined()
    expect(wrapper.get('.player').classes()).not.toContain('linked')
    expect(wrapper.find('[data-testid="page-pane"]').exists()).toBe(false)
  })

  it('連結講義:清單 → 連結 → 直接進修正畫面', async () => {
    m.listItems.mockResolvedValue([])
    const { wrapper, router } = await mountView()
    m.listItems.mockResolvedValue([item({ id: 7, kind: 'document', doc_type: 'pdf', title: '講義甲' })])
    pl.linkDocuments.mockResolvedValue(linked())
    await wrapper.get('[data-testid="title-menu"]').trigger('click')
    await wrapper.get('[data-testid="link-docs-btn"]').trigger('click')
    await flushPromises()
    await wrapper.get('[data-testid="picker-7"]').setValue(true)
    await wrapper.get('[data-testid="picker-ok"]').trigger('click')
    await flushPromises()
    expect(pl.linkDocuments).toHaveBeenCalledWith(1, [7])
    expect(wrapper.find('[data-testid="picker-ok"]').exists()).toBe(false)
    expect(router.currentRoute.value.query.edit).toBe('pages')
    expect(wrapper.find('[data-testid="page-link-editor"]').exists()).toBe(true)
  })

  it('連結失敗:原因留在清單裡,不進修正畫面', async () => {
    const { wrapper, router } = await mountView()
    m.listItems.mockResolvedValue([item({ id: 7, kind: 'document', doc_type: 'pdf' })])
    pl.linkDocuments.mockRejectedValue(new Error('PDF 無法讀取'))
    await wrapper.get('[data-testid="title-menu"]').trigger('click')
    await wrapper.get('[data-testid="link-docs-btn"]').trigger('click')
    await flushPromises()
    await wrapper.get('[data-testid="picker-7"]').setValue(true)
    await wrapper.get('[data-testid="picker-ok"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-testid="picker-error"]').text()).toBe('PDF 無法讀取')
    expect(router.currentRoute.value.query.edit).toBeUndefined()
  })
})

// 假的 matchMedia:決定是不是 760px 以下
function stubViewport(narrow: boolean): void {
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: narrow && query === '(max-width: 760px)',
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }))
}

describe('PlayerView DOM 順序 = 視覺順序', () => {
  const order = (w: View) =>
    w
      .findAll('[data-testid="page-pane"], [data-testid="transcript"]')
      .map((e) => e.attributes('data-testid'))

  it('760px 以下講義在上:DOM 也在字幕之前,只有一份', async () => {
    stubViewport(true)
    const { wrapper } = await mountLinked()
    expect(order(wrapper)).toEqual(['page-pane', 'transcript'])
    await wrapper.get('[data-testid="pane-next"]').trigger('click')
    expect(shownPage(wrapper)).toBe('0')
  })

  it('寬畫面字幕在左:DOM 在講義之前', async () => {
    stubViewport(false)
    const { wrapper } = await mountLinked()
    expect(order(wrapper)).toEqual(['transcript', 'page-pane'])
  })
})

function deferred<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>((r) => (resolve = r))
  return { promise, resolve }
}

describe('PlayerView 等回應期間離開或換錄音', () => {
  const pdfList = () => [item({ id: 7, kind: 'document', doc_type: 'pdf', title: '講義甲' })]

  // 開始一次連結,回應由呼叫端決定何時到
  async function startLink(from: 'menu' | 'editor') {
    const pending = deferred<PageLinksRead>()
    pl.linkDocuments.mockReturnValue(pending.promise)
    const view = from === 'menu' ? await mountView() : await mountLinked(linked(), '/items/1/play?edit=pages')
    m.listItems.mockResolvedValue(pdfList().map((i) => ({ ...i, id: 9 })))
    if (from === 'menu') {
      await view.wrapper.get('[data-testid="title-menu"]').trigger('click')
      await view.wrapper.get('[data-testid="link-docs-btn"]').trigger('click')
    } else {
      await view.wrapper.get('[data-testid="add-documents"]').trigger('click')
    }
    await flushPromises()
    await view.wrapper.get('[data-testid="picker-9"]').setValue(true)
    await view.wrapper.get('[data-testid="picker-ok"]').trigger('click')
    await flushPromises()
    expect(pl.linkDocuments).toHaveBeenCalled()
    return { ...view, pending }
  }

  it.each(['menu', 'editor'] as const)('連結中離開頁面(%s):目前頁不被加上 ?edit=pages', async (from) => {
    const { router, pending } = await startLink(from)
    await router.push('/ask')
    await leave()
    pending.resolve(linked())
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/ask')
  })

  it('連結中換到另一筆錄音:不打開那一筆的修正畫面,清單關掉', async () => {
    const { wrapper, router, pending } = await startLink('menu')
    await router.push('/items/2/play')
    pending.resolve(linked())
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/items/2/play')
    expect(wrapper.find('[data-testid="picker-ok"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="page-pane"]').exists()).toBe(false)
  })

  const writes = [
    ['解除', async (w: View) => {
      await w.get('[data-testid="unlink-7"]').trigger('click')
      await w.get('[data-testid="confirm-ok"]').trigger('click')
    }, () => pl.unlinkDocument],
    ['儲存頁次', async (w: View) => {
      const input = w.get('[data-testid="mark-1-page"]')
      await input.trigger('focus')
      ;(input.element as HTMLInputElement).value = '40'
      await input.trigger('input')
      await input.trigger('blur')
    }, () => pl.patchMark],
  ] as const

  async function startWrite(start: (w: View) => Promise<void>, method: () => typeof pl.patchMark | typeof pl.unlinkDocument) {
    const pending = deferred<PageLinksRead>()
    ;(method() as typeof pl.patchMark).mockReturnValue(pending.promise)
    const view = await mountLinked(linked(), '/items/1/play?edit=pages')
    await start(view.wrapper)
    await flushPromises()
    expect(method()).toHaveBeenCalled()
    return { ...view, pending }
  }

  it.each(writes)('%s中離開頁面:路由不動', async (_name, start, method) => {
    const { router, pending } = await startWrite(start, method)
    await router.push('/ask')
    await leave()
    pending.resolve(linked())
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/ask')
  })

  it.each(writes)('%s中換到另一筆錄音:舊回應不套到畫面', async (_name, start, method) => {
    const { wrapper, router, pending } = await startWrite(start, method)
    await router.push('/items/2/play?edit=pages')
    pending.resolve(linked())
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/items/2/play?edit=pages')
    expect(wrapper.find('[data-testid="page-link-editor"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="page-pane"]').exists()).toBe(false)
  })

  async function startOffset() {
    const pending = deferred<void>()
    pl.setPageOffset.mockReturnValue(pending.promise)
    const view = await mountLinked(linked(), '/items/1/play?edit=pages')
    const input = view.wrapper.get('[data-testid="offset-7"]')
    await input.trigger('focus')
    ;(input.element as HTMLInputElement).value = '5'
    await input.trigger('input')
    await input.trigger('blur')
    await flushPromises()
    expect(pl.setPageOffset).toHaveBeenCalled()
    return { ...view, pending }
  }

  it('儲存位移中離開頁面:路由不動', async () => {
    const { router, pending } = await startOffset()
    await router.push('/ask')
    await leave()
    pending.resolve()
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/ask')
  })

  it('儲存位移中換到另一筆錄音:舊回應不套到畫面', async () => {
    const { wrapper, router, pending } = await startOffset()
    await router.push('/items/2/play?edit=pages')
    pending.resolve()
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/items/2/play?edit=pages')
    expect(wrapper.find('[data-testid="page-link-editor"]').exists()).toBe(false)
  })

  it('刪除中離開頁面:不把使用者拉回清單', async () => {
    const pending = deferred<void>()
    m.deleteItem.mockReturnValue(pending.promise)
    const { wrapper, router } = await mountView()
    await wrapper.get('[data-testid="title-menu"]').trigger('click')
    await wrapper.get('[data-testid="delete-btn"]').trigger('click')
    await wrapper.get('[data-testid="confirm-ok"]').trigger('click')
    await router.push('/ask')
    await leave()
    pending.resolve()
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/ask')
  })

  it('讀取項目中離開頁面:文件不再轉到檢視頁', async () => {
    const pending = deferred<Item>()
    const { router } = await mountView()
    await leave()
    m.getItem.mockReturnValue(pending.promise)
    onPage.value = true
    await flushPromises()
    await router.push('/ask')
    await leave()
    pending.resolve(item({ kind: 'document' }))
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/ask')
  })
})

describe('PlayerView 後端清掉待確認', () => {
  it('改頁碼後該列「待確認」與標題列筆數消失', async () => {
    pl.patchMark.mockResolvedValue(
      linked({ marks: [mark({ start_ms: 4000, pdf_page: 34, printed_page: 32, page_chosen: true })] }),
    )
    const { wrapper } = await mountLinked(
      linked({ marks: [mark({ start_ms: 4000, check_reason: 'corrected' })] }),
      '/items/1/play?edit=pages',
    )
    expect(wrapper.find('[data-testid="mark-1-pending"]').exists()).toBe(true)
    expect(wrapper.get('[data-testid="page-pending"]').text()).toBe('1')
    const input = wrapper.get('[data-testid="mark-1-page"]')
    await input.trigger('focus')
    ;(input.element as HTMLInputElement).value = '32'
    await input.trigger('input')
    await input.trigger('blur')
    await flushPromises()
    expect(wrapper.find('[data-testid="mark-1-pending"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="page-pending"]').exists()).toBe(false)
  })
})
