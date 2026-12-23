import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory } from 'vue-router'

vi.mock('../../src/services/api', () => ({
  listCategories: vi.fn(),
  listItems: vi.fn(),
  moveItem: vi.fn(),
  deleteItem: vi.fn(),
  getItem: vi.fn(),
  getTranscript: vi.fn(),
  audioUrl: (id: number) => `/api/v1/items/${id}/audio`,
}))
// 注入:jsdom 的版面矩形全是 0,「看不看得到」由測試決定
vi.mock('../../src/utils/scroll', () => ({ isOutOfView: vi.fn() }))

import * as api from '../../src/services/api'
import type { Item, Transcript } from '../../src/services/api'
import { createAppRouter } from '../../src/router'
import { isOutOfView } from '../../src/utils/scroll'
import PlayerView from '../../src/views/PlayerView.vue'

const m = vi.mocked(api)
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
  const wrapper = mount(PlayerView, { attachTo: document.body, global: { plugins: [createPinia(), router] } })
  await flushPromises()
  return { wrapper, router }
}

beforeEach(() => {
  vi.resetAllMocks()
  media.currentTime = 0
  media.duration = 100
  media.playbackRate = 1
  play.mockReset()
  play.mockResolvedValue(undefined)
  scrollIntoView.mockReset()
  outOfView.mockReturnValue(false)
  installMediaStubs()
})

afterEach(() => {
  document.body.innerHTML = ''
  vi.useRealTimers()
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
