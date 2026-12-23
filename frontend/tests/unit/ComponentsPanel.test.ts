import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../../src/services/components', () => ({
  listComponents: vi.fn(),
  installComponent: vi.fn(),
  cancelComponentJob: vi.fn(),
  removeComponent: vi.fn(),
}))

import ComponentsPanel from '../../src/components/ComponentsPanel.vue'
import * as svc from '../../src/services/components'
import type { ComponentInfo } from '../../src/services/components'

const C = vi.mocked(svc)
const sel = (id: string) => `[data-testid="${id}"]`

function info(over: Partial<ComponentInfo> = {}): ComponentInfo {
  return {
    id: 'ocr',
    name: 'PDF 文字辨識',
    state: 'not_installed',
    installed_version: null,
    action: 'install',
    available: true,
    download_bytes: 110519214,
    reason: null,
    error: null,
    job: null,
    ...over,
  }
}
const installed = (over: Partial<ComponentInfo> = {}) =>
  info({ state: 'installed', installed_version: 1, action: null, available: false, ...over })
const downloading = (done = 44040192) =>
  info({ available: false, job: { phase: 'downloading', done_bytes: done, total_bytes: 110519214 } })
const installing = () =>
  info({ available: false, job: { phase: 'installing', done_bytes: 110519214, total_bytes: 110519214 } })

let wrapper: VueWrapper | null = null

async function mountPanel(item: ComponentInfo = info()) {
  C.listComponents.mockResolvedValue([item])
  wrapper = mount(ComponentsPanel)
  await flushPromises()
  return wrapper
}

async function tick(ms = 1000): Promise<void> {
  await vi.advanceTimersByTimeAsync(ms)
  await flushPromises()
}

const PARTS = [
  'component-size',
  'component-action',
  'component-progress',
  'component-installing',
  'component-cancel',
  'component-version',
  'component-remove',
  'component-reason',
  'component-error',
]
const present = (w: VueWrapper) => PARTS.filter((id) => w.find(sel(id)).exists())

beforeEach(() => {
  vi.resetAllMocks()
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
  vi.useRealTimers()
})

describe('ComponentsPanel 元素的出現與不出現', () => {
  const cases: [string, ComponentInfo, string[]][] = [
    ['還沒安裝', info(), ['component-size', 'component-action']],
    ['尚未提供(沒有大小)', info({ available: false, download_bytes: null, reason: '尚未提供下載' }),
      ['component-action', 'component-reason']],
    ['已安裝', installed(), ['component-size', 'component-version', 'component-remove']],
    ['不完整', info({ state: 'broken', reason: '元件檔案不完整,請重新下載' }),
      ['component-size', 'component-action', 'component-remove', 'component-reason']],
    ['太舊', installed({ state: 'incompatible', action: 'update', available: true, reason: '需要較新的元件' }),
      ['component-size', 'component-action', 'component-version', 'component-remove', 'component-reason']],
    ['太新', installed({ state: 'incompatible', reason: '元件比程式新,請先更新程式' }),
      ['component-size', 'component-version', 'component-remove', 'component-reason']],
    ['不支援', info({ state: 'unsupported', available: false, download_bytes: null, reason: '只支援 Windows 版' }),
      ['component-action', 'component-reason']],
    ['下載中', downloading(), ['component-size', 'component-progress', 'component-cancel']],
    ['安裝中', installing(), ['component-size', 'component-installing', 'component-cancel']],
    ['已安裝但更新中', installed({ state: 'incompatible', job: downloading().job }),
      ['component-size', 'component-progress', 'component-cancel', 'component-version']],
    ['上次失敗', info({ error: '下載停住太久,請再試一次' }),
      ['component-size', 'component-action', 'component-error']],
  ]
  it.each(cases)('%s', async (_name, item, expected) => {
    const w = await mountPanel(item)
    expect(w.get(sel('component-ocr')).text()).toContain('PDF 文字辨識')
    expect(present(w)).toEqual(expected)
  })

  it('文字:大小、下載、版本、進度、安裝中、原因、失敗', async () => {
    let w = await mountPanel()
    expect(w.get(sel('component-size')).text()).toBe('105 MB')
    expect(w.get(sel('component-action')).text()).toBe('下載')
    w.unmount()
    w = await mountPanel(installed({ action: 'update', available: true }))
    expect(w.get(sel('component-version')).text()).toBe('版本 1')
    expect(w.get(sel('component-action')).text()).toBe('更新')
    expect(w.get(sel('component-remove')).attributes('aria-label')).toBe('移除')
    expect(w.get(sel('component-remove')).find('svg').exists()).toBe(true)
    w.unmount()
    w = await mountPanel(downloading())
    expect(w.get(sel('component-progress')).text()).toBe('42 / 105 MB')
    const bar = w.get('progress').element as HTMLProgressElement
    expect([bar.value, bar.max]).toEqual([44040192, 110519214])
    expect(w.get(sel('component-cancel')).text()).toBe('取消')
    w.unmount()
    w = await mountPanel(installing())
    expect(w.get(sel('component-installing')).text()).toBe('安裝中')
    w.unmount()
    w = await mountPanel(info({ reason: '只支援 Windows 版', error: '安裝失敗,請再試一次' }))
    expect(w.get(sel('component-reason')).text()).toBe('只支援 Windows 版')
    expect(w.get(sel('component-error')).text()).toBe('安裝失敗,請再試一次')
  })

  it('available=false → 下載停用且按了不呼叫;true → 可按', async () => {
    let w = await mountPanel(info({ available: false }))
    expect(w.get(sel('component-action')).attributes('disabled')).toBeDefined()
    await w.get(sel('component-action')).trigger('click')
    expect(C.installComponent).not.toHaveBeenCalled()
    w.unmount()
    w = await mountPanel()
    expect(w.get(sel('component-action')).attributes('disabled')).toBeUndefined()
  })

  it('打開頁籤只讀清單,不觸發下載', async () => {
    await mountPanel()
    expect(C.listComponents).toHaveBeenCalledTimes(1)
    expect(C.installComponent).not.toHaveBeenCalled()
  })
})

describe('ComponentsPanel 下載與輪詢', () => {
  it('沒有工作時不輪詢', async () => {
    vi.useFakeTimers()
    await mountPanel()
    await tick(5000)
    expect(C.listComponents).toHaveBeenCalledTimes(1)
    expect(vi.getTimerCount()).toBe(0)
  })

  it('按下載 → 呼叫一次、每秒輪詢、結束後停止', async () => {
    vi.useFakeTimers()
    const w = await mountPanel()
    C.installComponent.mockResolvedValue(downloading(1048576))
    await w.get(sel('component-action')).trigger('click')
    await flushPromises()
    expect(C.installComponent).toHaveBeenCalledExactlyOnceWith('ocr')
    expect(w.get(sel('component-progress')).text()).toBe('1 / 105 MB')

    C.listComponents.mockResolvedValue([downloading()])
    await tick(999)
    expect(C.listComponents).toHaveBeenCalledTimes(1)
    await tick(1)
    expect(C.listComponents).toHaveBeenCalledTimes(2)
    expect(w.get(sel('component-progress')).text()).toBe('42 / 105 MB')

    C.listComponents.mockResolvedValue([installed()])
    await tick()
    expect(C.listComponents).toHaveBeenCalledTimes(3)
    expect(w.get(sel('component-version')).text()).toBe('版本 1')
    await tick(5000)
    expect(C.listComponents).toHaveBeenCalledTimes(3)
    expect(vi.getTimerCount()).toBe(0)
  })

  it('掛載時工作已在進行(離開再回來)→ 顯示進度並輪詢;卸載清掉計時器', async () => {
    vi.useFakeTimers()
    const w = await mountPanel(downloading())
    expect(w.get(sel('component-progress')).text()).toBe('42 / 105 MB')
    expect(vi.getTimerCount()).toBe(1)
    w.unmount()
    wrapper = null
    expect(vi.getTimerCount()).toBe(0)
  })

  it('卸載時還在路上的讀取回來後,不再排下一次', async () => {
    vi.useFakeTimers()
    let resolve!: (v: ComponentInfo[]) => void
    C.listComponents.mockReturnValue(new Promise((r) => (resolve = r)))
    const w = mount(ComponentsPanel)
    expect(C.listComponents).toHaveBeenCalledTimes(1)
    w.unmount()
    resolve([downloading()])
    await flushPromises()
    expect(vi.getTimerCount()).toBe(0)
  })

  it('輪詢失敗 → 顯示原因並繼續輪詢,成功後清掉', async () => {
    vi.useFakeTimers()
    const w = await mountPanel(downloading())
    C.listComponents.mockRejectedValueOnce(new Error('HTTP 500'))
    await tick()
    expect(w.get(sel('components-error')).text()).toBe('HTTP 500')
    await tick()
    expect(C.listComponents).toHaveBeenCalledTimes(3)
    expect(w.find(sel('components-error')).exists()).toBe(false)
  })

  it('第一次讀取失敗 → 原因顯示在面板內、不輪詢', async () => {
    vi.useFakeTimers()
    C.listComponents.mockRejectedValue(new Error('HTTP 500'))
    wrapper = mount(ComponentsPanel)
    await flushPromises()
    expect(wrapper.get(sel('components-error')).text()).toBe('HTTP 500')
    expect(vi.getTimerCount()).toBe(0)
  })

  it('取消 → 呼叫端點、回到下載按鈕、沒有錯誤、停止輪詢', async () => {
    vi.useFakeTimers()
    const w = await mountPanel(downloading())
    C.cancelComponentJob.mockResolvedValue(info())
    await w.get(sel('component-cancel')).trigger('click')
    await flushPromises()
    expect(C.cancelComponentJob).toHaveBeenCalledExactlyOnceWith('ocr')
    expect(present(w)).toEqual(['component-size', 'component-action'])
    await tick(5000)
    expect(C.listComponents).toHaveBeenCalledTimes(1)
  })

  it('端點拒絕 → 原因顯示在該列;下一次成功後清掉', async () => {
    const w = await mountPanel()
    C.installComponent.mockRejectedValueOnce(new Error('磁碟空間不足,需要約 705 MB'))
    await w.get(sel('component-action')).trigger('click')
    await flushPromises()
    expect(w.get(`${sel('component-ocr')} ${sel('component-error')}`).text()).toBe(
      '磁碟空間不足,需要約 705 MB',
    )
    expect(w.find(sel('components-error')).exists()).toBe(false)
    C.installComponent.mockResolvedValue(installed())
    await w.get(sel('component-action')).trigger('click')
    await flushPromises()
    expect(w.find(sel('component-error')).exists()).toBe(false)
  })
})

describe('ComponentsPanel 移除', () => {
  it('確認框寫明名稱與版本;取消不呼叫、確認呼叫', async () => {
    const w = await mountPanel(installed())
    C.removeComponent.mockResolvedValue(info())
    await w.get(sel('component-remove')).trigger('click')
    expect(w.get(sel('confirm-target')).text()).toBe('PDF 文字辨識(版本 1)')
    expect(w.get(sel('confirm-ok')).text()).toBe('移除')
    await w.get(sel('confirm-cancel')).trigger('click')
    expect(w.find(sel('confirm-ok')).exists()).toBe(false)
    expect(C.removeComponent).not.toHaveBeenCalled()
    await w.get(sel('component-remove')).trigger('click')
    await w.get(sel('confirm-ok')).trigger('click')
    await flushPromises()
    expect(C.removeComponent).toHaveBeenCalledExactlyOnceWith('ocr')
    expect(present(w)).toEqual(['component-size', 'component-action'])
  })

  it('讀不到版本(不完整)→ 確認框只寫名稱', async () => {
    const w = await mountPanel(info({ state: 'broken' }))
    await w.get(sel('component-remove')).trigger('click')
    expect(w.get(sel('confirm-target')).text()).toBe('PDF 文字辨識')
  })

  it('移除被拒 → 原因顯示在列內、元件仍在', async () => {
    const w = await mountPanel(installed())
    C.removeComponent.mockRejectedValue(new Error('元件檔案正被其他程式使用,請稍後再試'))
    await w.get(sel('component-remove')).trigger('click')
    await w.get(sel('confirm-ok')).trigger('click')
    await flushPromises()
    expect(w.get(sel('component-error')).text()).toBe('元件檔案正被其他程式使用,請稍後再試')
    expect(w.get(sel('component-version')).text()).toBe('版本 1')
  })
})

describe('ComponentsPanel 被拒訊息', () => {
  const REFUSED = '正在下載中,請等它完成或先取消'

  async function refuseDownload(after: ComponentInfo) {
    const w = await mountPanel()
    C.listComponents.mockResolvedValue([after])
    C.installComponent.mockRejectedValue(new Error(REFUSED))
    await w.get(sel('component-action')).trigger('click')
    await flushPromises()
    expect(C.listComponents).toHaveBeenCalledTimes(2) // 被拒後立即重讀
    return w
  }

  it('重讀後狀態不同 → 清掉(更新後的畫面本身就是答案)', async () => {
    const w = await refuseDownload(installed())
    expect(w.get(sel('component-version')).text()).toBe('版本 1')
    expect(w.find(sel('component-error')).exists()).toBe(false)
  })

  it('重讀後相同 → 保留', async () => {
    const w = await refuseDownload(info())
    expect(w.get(sel('component-error')).text()).toBe(REFUSED)
  })

  it('輪詢到階段改變 → 清掉;階段沒變時保留', async () => {
    vi.useFakeTimers()
    const w = await mountPanel(downloading())
    C.cancelComponentJob.mockRejectedValue(new Error('正在完成安裝,無法取消'))
    await w.get(sel('component-cancel')).trigger('click')
    await flushPromises()
    C.listComponents.mockResolvedValue([downloading(55000000)])
    await tick()
    expect(w.get(sel('component-error')).text()).toBe('正在完成安裝,無法取消')
    C.listComponents.mockResolvedValue([installing()])
    await tick()
    expect(w.find(sel('component-installing')).exists()).toBe(true)
    expect(w.find(sel('component-error')).exists()).toBe(false)
  })

  it('重讀失敗時保留,下次讀到再比', async () => {
    vi.useFakeTimers()
    const w = await mountPanel(downloading())
    C.cancelComponentJob.mockRejectedValue(new Error('正在完成安裝,無法取消'))
    C.listComponents.mockRejectedValueOnce(new Error('HTTP 500'))
    await w.get(sel('component-cancel')).trigger('click')
    await flushPromises()
    expect(w.get(sel('components-error')).text()).toBe('HTTP 500')
    expect(w.get(sel('component-error')).text()).toBe('正在完成安裝,無法取消')
    C.listComponents.mockResolvedValue([installed()])
    await tick()
    expect(w.find(sel('component-error')).exists()).toBe(false)
  })

  it('再按任何操作時清掉(即使畫面狀態沒變)', async () => {
    const w = await refuseDownload(info())
    let resolve!: (v: ComponentInfo) => void
    C.installComponent.mockReturnValue(new Promise((r) => (resolve = r)))
    await w.get(sel('component-action')).trigger('click')
    expect(w.find(sel('component-error')).exists()).toBe(false)
    resolve(downloading())
    await flushPromises()
  })
})
