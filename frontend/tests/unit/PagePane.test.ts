import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import PagePane from '../../src/components/PagePane.vue'
import { doc, docB } from './pageLinksFakes'
import { FakeImage } from './imageFake'

const url = (page: number, id = 7) => `/api/v1/items/${id}/pages/${page}/image?v=v${page}`

beforeEach(() => {
  FakeImage.reset()
  vi.stubGlobal('Image', FakeImage)
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

function render(over: Record<string, unknown> = {}) {
  return mount(PagePane, {
    props: {
      documents: [doc()],
      view: { documentId: 7, page: 33 },
      delayed: false,
      upcoming: null,
      nav: true,
      showReturn: false,
      ...over,
    },
  })
}
type Wrapper = ReturnType<typeof render>
const shownSrc = (w: Wrapper) =>
  w.find('[data-testid="pane-image"]').exists()
    ? w.get('[data-testid="pane-image"]').attributes('src')
    : null
const pageInput = (w: Wrapper) =>
  w.get('[data-testid="pane-page"]').element as HTMLInputElement

async function arrive(page: number, id = 7) {
  FakeImage.load(url(page, id))
  await flushPromises()
}

describe('PagePane 載入', () => {
  it('換頁保留舊圖,新圖載入才換;頁碼立即更新', async () => {
    const w = render()
    await arrive(33)
    expect(shownSrc(w)).toBe(url(33))
    expect(pageInput(w).value).toBe('31')
    await w.setProps({ view: { documentId: 7, page: 36 } })
    expect(pageInput(w).value).toBe('34')
    expect(shownSrc(w)).toBe(url(33))
    await arrive(36)
    expect(shownSrc(w)).toBe(url(36))
  })

  it('後發先到:過期的圖不蓋掉新的', async () => {
    const w = render()
    await arrive(33)
    await w.setProps({ view: { documentId: 7, page: 40 } })
    await w.setProps({ view: { documentId: 7, page: 50 } })
    await arrive(50)
    await arrive(40)
    expect(shownSrc(w)).toBe(url(50))
  })

  it('自己翻頁延後 120 毫秒,連按只請求最後那一頁', async () => {
    const w = render()
    await arrive(33)
    vi.useFakeTimers()
    FakeImage.reset()
    for (const page of [34, 35, 36]) {
      await w.setProps({ view: { documentId: 7, page }, delayed: true })
      vi.advanceTimersByTime(50)
    }
    expect(FakeImage.urls()).toEqual([])
    vi.advanceTimersByTime(70)
    expect(FakeImage.urls()).toEqual([url(36)])
  })

  it('自動翻頁不延後', async () => {
    const w = render()
    await arrive(33)
    FakeImage.reset()
    await w.setProps({ view: { documentId: 7, page: 36 } })
    expect(FakeImage.urls()).toEqual([url(36)])
  })

  it('載入後預載前一頁、後一頁、下一筆頁次,最多 3 張', async () => {
    render({ upcoming: { documentId: 9, page: 28 }, documents: [doc(), docB()] })
    expect(FakeImage.urls()).toEqual([url(33)])
    await arrive(33)
    expect(FakeImage.urls()).toEqual([url(33), url(32), url(34), url(28, 9)])
  })

  it('下一筆就是後一頁 → 不重複;第 1 頁沒有前一頁', async () => {
    render({ view: { documentId: 7, page: 1 }, upcoming: { documentId: 7, page: 2 } })
    await arrive(1)
    expect(FakeImage.urls()).toEqual([url(1), url(2)])
  })

  it('失敗:原位說明與重試;翻頁即重置', async () => {
    const w = render()
    FakeImage.fail(url(33))
    await flushPromises()
    expect(w.get('[data-testid="pane-error"]').text()).toContain('無法顯示這一頁')
    FakeImage.reset()
    await w.get('[data-testid="pane-retry"]').trigger('click')
    expect(FakeImage.urls()).toEqual([url(33)])
    FakeImage.fail(url(33))
    await flushPromises()
    await w.setProps({ view: { documentId: 7, page: 34 } })
    expect(w.find('[data-testid="pane-error"]').exists()).toBe(false)
    await arrive(34)
    expect(shownSrc(w)).toBe(url(34))
  })

  it('超出範圍的頁不發請求、不顯示圖', async () => {
    const w = render({ view: { documentId: 7, page: 87 }, nav: false })
    expect(FakeImage.urls()).toEqual([])
    expect(shownSrc(w)).toBeNull()
  })
})

describe('PagePane 圖的名稱', () => {
  const alt = (w: Wrapper) => w.get('[data-testid="pane-image"]').attributes('alt')

  it('說畫面上那張是哪一頁;位移改了跟著變', async () => {
    const w = render()
    await arrive(33)
    expect(alt(w)).toBe('第 31 頁')
    await w.setProps({ view: { documentId: 7, page: 36 } })
    expect(alt(w)).toBe('第 31 頁')
    await w.setProps({ documents: [doc({ offset: 40 })] })
    expect(alt(w)).toBe('PDF 33')
  })
})

describe('PagePane 翻頁列', () => {
  const disabled = (w: Wrapper, id: string) =>
    w.get(`[data-testid="${id}"]`).attributes('disabled') !== undefined

  it('到頭停用但仍在原位', async () => {
    const w = render({ view: { documentId: 7, page: 1 } })
    expect(disabled(w, 'pane-prev')).toBe(true)
    expect(disabled(w, 'pane-next')).toBe(false)
    await w.setProps({ view: { documentId: 7, page: 71 } })
    expect(disabled(w, 'pane-prev')).toBe(false)
    expect(disabled(w, 'pane-next')).toBe(true)
  })

  it('上一頁、下一頁、輸入印刷頁碼 → 送 PDF 頁', async () => {
    const w = render()
    await w.get('[data-testid="pane-prev"]').trigger('click')
    await w.get('[data-testid="pane-next"]').trigger('click')
    await w.get('[data-testid="pane-page"]').setValue('10')
    await w.get('[data-testid="pane-page"]').setValue('999')
    expect(w.emitted('turn')).toEqual([[32], [34], [12], [71]])
  })

  it('位移 −3:顯示、下限與輸入', async () => {
    const w = render({ documents: [docB()], view: { documentId: 9, page: 28 } })
    expect(pageInput(w).value).toBe('31')
    expect(pageInput(w).min).toBe('4')
    expect(pageInput(w).max).toBe('53')
    await w.get('[data-testid="pane-page"]').setValue('32')
    expect(w.emitted('turn')).toEqual([[29]])
  })

  it('印刷頁碼小於 1 顯示「PDF 1」,輸入框仍是數字', () => {
    const w = render({ view: { documentId: 7, page: 1 } })
    expect(pageInput(w).value).toBe('-1')
    expect(w.get('[data-testid="pane-pdf"]').text()).toBe('PDF 1')
  })

  it('只有一份沒有選單;兩份有,換份時送 select', async () => {
    const one = render()
    expect(one.find('[data-testid="pane-doc"]').exists()).toBe(false)
    const two = render({ documents: [doc(), docB()] })
    await two.get('[data-testid="pane-doc"]').setValue('9')
    expect(two.emitted('select')).toEqual([[9]])
  })

  it('回到目前頁只在需要時', async () => {
    const w = render()
    expect(w.find('[data-testid="pane-return"]').exists()).toBe(false)
    await w.setProps({ showReturn: true })
    await w.get('[data-testid="pane-return"]').trigger('click')
    expect(w.emitted('return')).toHaveLength(1)
  })

  it('nav=false 沒有翻頁列', () => {
    const w = render({ nav: false })
    expect(w.find('[data-testid="pane-prev"]').exists()).toBe(false)
    expect(w.find('[data-testid="pane-page"]').exists()).toBe(false)
  })
})
