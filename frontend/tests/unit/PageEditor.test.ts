// 修正畫面(pdf-ocr design D12)。以 RouterView 掛整個檢視頁:離開確認靠路由守衛,直接掛元件測不到。
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, RouterView } from 'vue-router'

vi.mock('../../src/services/api', () => ({
  listCategories: vi.fn(),
  listItems: vi.fn(),
  moveItem: vi.fn(),
  deleteItem: vi.fn(),
  getItem: vi.fn(),
}))
vi.mock('../../src/services/documents', () => ({
  getDocument: vi.fn(),
  originalUrl: (id: number) => `/api/v1/items/${id}/original`,
}))
vi.mock('../../src/services/recognition', () => ({
  getRecognitionStatus: vi.fn(),
  getPage: vi.fn(),
  savePage: vi.fn(),
  setPageRotation: vi.fn(),
  recognizePage: vi.fn(),
  recognizeDocument: vi.fn(),
  pageImageUrl: (id: number, page: number, v: string) => `/img/${id}/${page}?v=${v}`,
}))

import * as api from '../../src/services/api'
import * as docs from '../../src/services/documents'
import * as recognition from '../../src/services/recognition'
import type { PageData, RecognitionStatus } from '../../src/services/recognition'
import { createAppRouter } from '../../src/router'

const m = vi.mocked(api)
const d = vi.mocked(docs)
const rc = vi.mocked(recognition)
const scrollIntoView = vi.fn()

// 假伺服器:寫入會改 pages,讀取回當下的值
let pages: Record<number, PageData>

function page(n: number, over: Partial<PageData> = {}): PageData {
  return {
    page: n,
    page_count: 5,
    state: 'done',
    text: `第${n}頁原文`,
    edited: false,
    rotation: 0,
    image_version: `sha-0`,
    reason: null,
    ...over,
  }
}

const idle: RecognitionStatus = { component_ready: true, items: [] }
const running: RecognitionStatus = {
  component_ready: true,
  items: [{ item_id: 4, state: 'running', done: 1, total: 5, reason: null, needs_component: false }],
}

function deferred<T>() {
  let resolve: (v: T) => void = () => undefined
  const promise = new Promise<T>((r) => (resolve = r))
  return { promise, resolve }
}

let mounted: ReturnType<typeof mount> | null = null

async function open(n = 2) {
  const router = createAppRouter(createMemoryHistory())
  await router.push(`/items/4/view?edit=${n}`)
  await router.isReady()
  const wrapper = mount(RouterView, {
    attachTo: document.body,
    global: { plugins: [createPinia(), router] },
  })
  mounted = wrapper
  await flushPromises()
  return { wrapper, router }
}

type Wrapper = Awaited<ReturnType<typeof open>>['wrapper']
const box = (w: Wrapper) => w.get('[data-testid="page-text"]')
const value = (w: Wrapper) => (box(w).element as HTMLTextAreaElement).value
const btn = (w: Wrapper, id: string) => w.get(`[data-testid="${id}"]`)
const disabled = (w: Wrapper, id: string) => btn(w, id).attributes('disabled') !== undefined
const editQuery = (r: Awaited<ReturnType<typeof open>>['router']) => r.currentRoute.value.query.edit
async function click(w: Wrapper, id: string) {
  await btn(w, id).trigger('click')
  await flushPromises()
}
async function tick(ms = 2000) {
  await vi.advanceTimersByTimeAsync(ms)
  await flushPromises()
}

beforeEach(() => {
  vi.resetAllMocks()
  Element.prototype.scrollIntoView = scrollIntoView
  pages = Object.fromEntries([1, 2, 3, 4, 5].map((n) => [n, page(n)]))
  m.getItem.mockResolvedValue({
    id: 4,
    kind: 'document',
    doc_type: 'pdf',
    category_id: 1,
    title: '講義',
    recorded_at: null,
    duration_s: null,
    timed: false,
    source_changed: false,
    edited_pages: 0,
  })
  m.listCategories.mockResolvedValue([])
  m.listItems.mockResolvedValue([])
  d.getDocument.mockResolvedValue({
    doc_type: 'pdf',
    title: '講義',
    lines: [1, 2, 3, 4, 5].map((n) => ({ no: n, text: `行${n}`, page: n, heading_level: null })),
    pages: [],
    page_count: 5,
  })
  rc.getRecognitionStatus.mockResolvedValue(idle)
  rc.getPage.mockImplementation(async (_id, n) => ({ ...pages[n]! }))
  rc.savePage.mockImplementation(async (_id, n, text) => {
    pages[n] = { ...pages[n]!, text, edited: true, state: 'done' }
  })
  rc.setPageRotation.mockImplementation(async (_id, n, rotation) => {
    pages[n] = { ...pages[n]!, rotation, image_version: `sha-${rotation}` }
  })
  rc.recognizePage.mockImplementation(async (_id, n) => {
    pages[n] = { ...pages[n]!, edited: false, state: 'pending' }
  })
})

afterEach(() => {
  mounted?.unmount()
  mounted = null
  vi.useRealTimers()
  document.body.innerHTML = ''
})

describe('PageEditor 元素', () => {
  it('頁面圖、文字、頁碼與總頁數、各按鈕;沒有變更時「儲存」停用;完成的頁沒有狀態', async () => {
    const { wrapper } = await open(2)
    expect(btn(wrapper, 'page-image').attributes('src')).toBe('/img/4/2?v=sha-0')
    expect(value(wrapper)).toBe('第2頁原文')
    expect((btn(wrapper, 'page-number').element as HTMLInputElement).value).toBe('2')
    expect(btn(wrapper, 'page-total').text()).toBe('/ 5')
    expect(btn(wrapper, 'page-prev').text()).toBe('上一頁')
    expect(btn(wrapper, 'page-next').text()).toBe('下一頁')
    expect(btn(wrapper, 'page-save').text()).toBe('儲存')
    expect(btn(wrapper, 'page-done').text()).toBe('完成')
    expect(btn(wrapper, 'page-rotate').attributes('aria-label')).toBe('轉 90 度')
    expect(btn(wrapper, 'page-recognize').attributes('aria-label')).toBe('重新辨識這一頁')
    expect(disabled(wrapper, 'page-save')).toBe(true)
    expect(disabled(wrapper, 'page-prev')).toBe(false)
    expect(disabled(wrapper, 'page-next')).toBe(false)
    expect(wrapper.find('[data-testid="page-state"]').exists()).toBe(false)
  })

  it('第一頁「上一頁」停用但在原位;最後一頁「下一頁」停用', async () => {
    const first = await open(1)
    expect(disabled(first.wrapper, 'page-prev')).toBe(true)
    expect(disabled(first.wrapper, 'page-next')).toBe(false)
    first.wrapper.unmount()
    const last = await open(5)
    expect(disabled(last.wrapper, 'page-next')).toBe(true)
    expect(disabled(last.wrapper, 'page-prev')).toBe(false)
  })

  it('翻頁與指定頁碼;超出範圍的頁碼收到範圍內', async () => {
    const { wrapper, router } = await open(2)
    await click(wrapper, 'page-next')
    expect(editQuery(router)).toBe('3')
    expect(value(wrapper)).toBe('第3頁原文')
    await click(wrapper, 'page-prev')
    expect(value(wrapper)).toBe('第2頁原文')
    await btn(wrapper, 'page-number').setValue('99')
    await flushPromises()
    expect(editQuery(router)).toBe('5')
    expect(value(wrapper)).toBe('第5頁原文')
  })

  it('等待辨識與失敗原因', async () => {
    pages[2] = page(2, { state: 'pending', text: '' })
    const waiting = await open(2)
    expect(btn(waiting.wrapper, 'page-state').text()).toBe('等待辨識')
    waiting.wrapper.unmount()
    pages[2] = page(2, { state: 'failed', text: '', reason: '元件當掉' })
    const failed = await open(2)
    expect(btn(failed.wrapper, 'page-state').text()).toBe('辨識失敗:元件當掉')
  })

  it.each(['pending', 'failed'] as const)(
    '%s 而沒修正過的空白頁:沒有變更也能按「儲存」(確認這一頁沒有文字),存完停用',
    async (state) => {
      pages[2] = page(2, { state, text: '' })
      const { wrapper } = await open(2)
      expect(disabled(wrapper, 'page-save')).toBe(false)
      await click(wrapper, 'page-save')
      expect(rc.savePage).toHaveBeenCalledWith(4, 2, '')
      expect(disabled(wrapper, 'page-save')).toBe(true)
    },
  )

  it('完成或修正過的空白頁、有舊文字的待辨識頁:沒有變更時「儲存」仍停用', async () => {
    for (const over of [
      { state: 'done', text: '' },
      { state: 'pending', text: '', edited: true },
      { state: 'pending', text: '舊結果' },
    ] as const) {
      pages[2] = page(2, over)
      const { wrapper } = await open(2)
      expect(disabled(wrapper, 'page-save')).toBe(true)
      wrapper.unmount()
      mounted = null
    }
  })

  it('儲存:送出本文,之後「儲存」停用', async () => {
    const { wrapper } = await open(2)
    await box(wrapper).setValue('三兩')
    expect(disabled(wrapper, 'page-save')).toBe(false)
    await click(wrapper, 'page-save')
    expect(rc.savePage).toHaveBeenCalledWith(4, 2, '三兩')
    expect(value(wrapper)).toBe('三兩')
    expect(disabled(wrapper, 'page-save')).toBe(true)
  })

  it('儲存失敗:顯示原因,輸入保留,可再存', async () => {
    rc.savePage.mockRejectedValue(new Error('資料庫忙碌'))
    const { wrapper } = await open(2)
    await box(wrapper).setValue('三兩')
    await click(wrapper, 'page-save')
    expect(btn(wrapper, 'page-error').text()).toBe('資料庫忙碌')
    expect(value(wrapper)).toBe('三兩')
    expect(disabled(wrapper, 'page-save')).toBe(false)
  })

  it('儲存期間又打了字:回應回來不蓋掉', async () => {
    const gate = deferred<void>()
    rc.savePage.mockImplementation(async (_id, n, text) => {
      await gate.promise
      pages[n] = { ...pages[n]!, text }
    })
    const { wrapper } = await open(2)
    await box(wrapper).setValue('甲')
    await btn(wrapper, 'page-save').trigger('click')
    await box(wrapper).setValue('甲乙')
    gate.resolve()
    await flushPromises()
    expect(value(wrapper)).toBe('甲乙')
    expect(disabled(wrapper, 'page-save')).toBe(false)
  })

  it('轉 90 度:送出角度,圖片網址改變;270 之後回 0', async () => {
    pages[3] = page(3, { rotation: 270, image_version: 'sha-270' })
    const { wrapper } = await open(2)
    await click(wrapper, 'page-rotate')
    expect(rc.setPageRotation).toHaveBeenCalledWith(4, 2, 90)
    expect(btn(wrapper, 'page-image').attributes('src')).toBe('/img/4/2?v=sha-90')
    await click(wrapper, 'page-next')
    await click(wrapper, 'page-rotate')
    expect(rc.setPageRotation).toHaveBeenLastCalledWith(4, 3, 0)
  })

  it('沒修正過的頁直接重新辨識,不帶覆蓋確認', async () => {
    const { wrapper } = await open(2)
    await click(wrapper, 'page-recognize')
    expect(wrapper.find('[data-testid="confirm-target"]').exists()).toBe(false)
    expect(rc.recognizePage).toHaveBeenCalledWith(4, 2, false)
  })

  it('修正過的頁要確認;取消不送,確認帶 true', async () => {
    pages[5] = page(5, { edited: true })
    const { wrapper } = await open(5)
    await click(wrapper, 'page-recognize')
    expect(btn(wrapper, 'confirm-target').text()).toBe('第 5 頁修正過的文字會被取代')
    await click(wrapper, 'confirm-cancel')
    expect(rc.recognizePage).not.toHaveBeenCalled()
    await click(wrapper, 'page-recognize')
    await click(wrapper, 'confirm-ok')
    expect(rc.recognizePage).toHaveBeenCalledWith(4, 5, true)
  })

  it('沒有元件:重新辨識停用,儲存照常可用', async () => {
    rc.getRecognitionStatus.mockResolvedValue({ component_ready: false, items: [] })
    const { wrapper } = await open(2)
    expect(disabled(wrapper, 'page-recognize')).toBe(true)
    await box(wrapper).setValue('手打')
    expect(disabled(wrapper, 'page-save')).toBe(false)
  })

  it('圖片載入失敗:原位顯示原因,文字仍可編輯;換頁後重新嘗試', async () => {
    const { wrapper } = await open(2)
    await btn(wrapper, 'page-image').trigger('error')
    expect(btn(wrapper, 'page-image-error').text()).toBe('這一頁無法轉成圖片')
    expect(box(wrapper).attributes('disabled')).toBeUndefined()
    await box(wrapper).setValue('照打')
    await click(wrapper, 'page-save')
    expect(rc.savePage).toHaveBeenCalledWith(4, 2, '照打')
    await click(wrapper, 'page-next')
    expect(wrapper.find('[data-testid="page-image-error"]').exists()).toBe(false)
    expect(btn(wrapper, 'page-image').attributes('src')).toBe('/img/4/3?v=sha-0')
  })

  it('「完成」回到檢視頁並捲到那一頁', async () => {
    const { wrapper, router } = await open(5)
    scrollIntoView.mockReset()
    await click(wrapper, 'page-done')
    expect(router.currentRoute.value.fullPath).toBe('/items/4/view')
    expect(wrapper.find('[data-testid="page-editor"]').exists()).toBe(false)
    expect(scrollIntoView).toHaveBeenCalledTimes(1)
    const target = scrollIntoView.mock.contexts[0] as HTMLElement
    expect(target.textContent?.trim()).toBe('第 5 頁')
  })
})

describe('PageEditor 未儲存的離開', () => {
  const ways: [string, (w: Wrapper, r: Awaited<ReturnType<typeof open>>['router']) => Promise<void>, string][] = [
    ['下一頁', (w) => click(w, 'page-next'), '/items/4/view?edit=3'],
    ['完成', (w) => click(w, 'page-done'), '/items/4/view'],
    [
      '離開路由',
      async (_w, r) => {
        void r.push('/settings')
        await flushPromises()
      },
      '/settings',
    ],
  ]

  for (const [name, leave, to] of ways) {
    it(`${name}:先確認;取消留在原頁且文字還在,放棄才離開`, async () => {
      const { wrapper, router } = await open(2)
      await box(wrapper).setValue('改到一半')
      await leave(wrapper, router)
      expect(btn(wrapper, 'confirm-target').text()).toBe('第 2 頁還沒儲存')
      expect(btn(wrapper, 'confirm-ok').text()).toBe('放棄變更')
      await click(wrapper, 'confirm-cancel')
      expect(router.currentRoute.value.fullPath).toBe('/items/4/view?edit=2')
      expect(value(wrapper)).toBe('改到一半')

      await leave(wrapper, router)
      await click(wrapper, 'confirm-ok')
      expect(router.currentRoute.value.fullPath).toBe(to)
      expect(rc.savePage).not.toHaveBeenCalled()
    })
  }

  it('沒有變更就直接換頁', async () => {
    const { wrapper, router } = await open(2)
    await click(wrapper, 'page-next')
    expect(wrapper.find('[data-testid="confirm-target"]').exists()).toBe(false)
    expect(editQuery(router)).toBe('3')
  })

  it('指定頁碼被取消 → 頁碼欄回到目前頁', async () => {
    const { wrapper } = await open(2)
    await box(wrapper).setValue('改')
    await btn(wrapper, 'page-number').setValue('4')
    await flushPromises()
    await click(wrapper, 'confirm-cancel')
    expect((btn(wrapper, 'page-number').element as HTMLInputElement).value).toBe('2')
  })

  it('關閉分頁:有變更才攔 beforeunload;離開修正畫面後不再攔', async () => {
    const { wrapper } = await open(2)
    const fire = () => {
      const event = new Event('beforeunload', { cancelable: true })
      window.dispatchEvent(event)
      return event.defaultPrevented
    }
    expect(fire()).toBe(false)
    await box(wrapper).setValue('改')
    expect(fire()).toBe(true)
    await click(wrapper, 'page-done')
    await click(wrapper, 'confirm-ok')
    expect(fire()).toBe(false)
  })
})

describe('PageEditor 未儲存的輸入與過期的回應', () => {
  it('辨識結果到達時不覆蓋輸入,只更新狀態', async () => {
    vi.useFakeTimers()
    rc.getRecognitionStatus.mockResolvedValue(running)
    pages[2] = page(2, { state: 'pending', text: '' })
    const { wrapper } = await open(2)
    expect(btn(wrapper, 'page-state').text()).toBe('辨識中')
    await box(wrapper).setValue('我打的字')
    pages[2] = page(2, { state: 'done', text: '辨識出來的字', image_version: 'sha-90', rotation: 90 })
    await tick()
    expect(value(wrapper)).toBe('我打的字')
    expect(wrapper.find('[data-testid="page-state"]').exists()).toBe(false)
    expect(btn(wrapper, 'page-image').attributes('src')).toBe('/img/4/2?v=sha-90')
    expect(disabled(wrapper, 'page-save')).toBe(false)
  })

  it('沒有未儲存的輸入時,辨識結果會填入;完成後不再重讀', async () => {
    vi.useFakeTimers()
    rc.getRecognitionStatus.mockResolvedValue(running)
    pages[2] = page(2, { state: 'pending', text: '' })
    const { wrapper } = await open(2)
    pages[2] = page(2, { state: 'done', text: '辨識出來的字' })
    await tick()
    expect(value(wrapper)).toBe('辨識出來的字')
    expect(disabled(wrapper, 'page-save')).toBe(true)
    const calls = rc.getPage.mock.calls.length
    await tick(6000)
    expect(rc.getPage.mock.calls.length).toBe(calls)
  })

  it('換頁後才到的上一頁回應不寫進這一頁', async () => {
    const late = deferred<PageData>()
    rc.getPage.mockImplementationOnce(() => late.promise)
    const { wrapper, router } = await open(2)
    await router.push('/items/4/view?edit=3')
    await flushPromises()
    expect(value(wrapper)).toBe('第3頁原文')
    late.resolve(page(2, { text: '第2頁遲到的回應', image_version: 'late' }))
    await flushPromises()
    expect(value(wrapper)).toBe('第3頁原文')
    expect(btn(wrapper, 'page-image').attributes('src')).toBe('/img/4/3?v=sha-0')
  })

  it('換頁後才完成的儲存不動這一頁', async () => {
    const gate = deferred<void>()
    rc.savePage.mockImplementation(async (_id, n, text) => {
      await gate.promise
      pages[n] = { ...pages[n]!, text }
    })
    const { wrapper } = await open(2)
    await box(wrapper).setValue('第2頁的修正')
    await btn(wrapper, 'page-save').trigger('click')
    await click(wrapper, 'page-next')
    await click(wrapper, 'confirm-ok')
    expect(value(wrapper)).toBe('第3頁原文')
    await box(wrapper).setValue('第3頁打到一半')
    gate.resolve()
    await flushPromises()
    expect(value(wrapper)).toBe('第3頁打到一半')
    expect(disabled(wrapper, 'page-save')).toBe(false)
  })

  it('換頁後才失敗的儲存,錯誤不寫在這一頁', async () => {
    let reject: (e: Error) => void = () => undefined
    rc.savePage.mockImplementation(() => new Promise((_resolve, r) => (reject = r)))
    const { wrapper } = await open(2)
    await box(wrapper).setValue('改')
    await btn(wrapper, 'page-save').trigger('click')
    await click(wrapper, 'page-next')
    await click(wrapper, 'confirm-ok')
    reject(new Error('第 2 頁存不進去'))
    await flushPromises()
    expect(wrapper.find('[data-testid="page-error"]').exists()).toBe(false)
    expect(value(wrapper)).toBe('第3頁原文')
  })

  it('儲存前就送出的重讀,晚到也不把舊文字寫回來', async () => {
    vi.useFakeTimers()
    rc.getRecognitionStatus.mockResolvedValue(running)
    pages[2] = page(2, { state: 'pending', text: '舊文字' })
    const { wrapper } = await open(2)
    const late = deferred<PageData>()
    rc.getPage.mockImplementationOnce(() => late.promise)
    await tick()
    await box(wrapper).setValue('新文字')
    await click(wrapper, 'page-save')
    late.resolve(page(2, { state: 'pending', text: '舊文字' }))
    await flushPromises()
    expect(value(wrapper)).toBe('新文字')
    expect(wrapper.find('[data-testid="page-state"]').exists()).toBe(false)
  })
})
