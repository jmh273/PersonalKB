import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../../src/services/sourcePicker', () => ({
  getPickerAvailability: vi.fn(),
  pickSource: vi.fn(),
}))

import SourcePicker from '../../src/components/SourcePicker.vue'
import { HttpError } from '../../src/services/http'
import * as picker from '../../src/services/sourcePicker'
import type { PickerAvailability } from '../../src/services/sourcePicker'

const p = vi.mocked(picker)

const AVAILABLE: PickerAvailability = { available: true, reason: null }
const LOCAL_NOTE = '填執行本程式的電腦上的檔案或資料夾路徑'
const ALL = ['pick-files', 'pick-folder', 'pick-waiting', 'source-dir', 'path-input', 'read-btn', 'path-note', 'pick-error']

type Props = { kind: 'documents' | 'recordings'; last: string; source: string | null; disabled: boolean }

async function mountPicker(over: Partial<Props> = {}) {
  const wrapper = mount(SourcePicker, {
    props: { kind: 'documents', last: 'D:\\上次', source: null, disabled: false, ...over },
  })
  await flushPromises()
  return wrapper
}

type Wrapper = Awaited<ReturnType<typeof mountPicker>>
const shown = (w: Wrapper) => ALL.filter((id) => w.find(`[data-testid="${id}"]`).exists())
const get = (w: Wrapper, id: string) => w.get(`[data-testid="${id}"]`)

beforeEach(() => {
  vi.resetAllMocks()
  p.getPickerAvailability.mockResolvedValue(AVAILABLE)
  p.pickSource.mockResolvedValue([])
})

describe('SourcePicker 出現哪些元素', () => {
  it('可用、沒有清單:只有兩顆按鈕,都不是 primary', async () => {
    const w = await mountPicker()
    expect(shown(w)).toEqual(['pick-files', 'pick-folder'])
    expect(get(w, 'pick-files').text()).toBe('選擇檔案')
    expect(get(w, 'pick-folder').text()).toBe('選擇資料夾')
    for (const id of ['pick-files', 'pick-folder']) {
      expect(get(w, id).classes()).not.toContain('primary')
      expect(get(w, id).attributes('disabled')).toBeUndefined()
    }
  })

  it('可用、有清單:顯示清單的資料夾', async () => {
    const w = await mountPicker({ source: 'D:\\資料' })
    expect(shown(w)).toEqual(['pick-files', 'pick-folder', 'source-dir'])
    expect(get(w, 'source-dir').text()).toBe('D:\\資料')
  })

  it('問到答案之前:按鈕先以停用狀態顯示', async () => {
    p.getPickerAvailability.mockReturnValue(new Promise(() => {}))
    const w = await mountPicker()
    expect(shown(w)).toEqual(['pick-files', 'pick-folder'])
    expect(get(w, 'pick-files').attributes('disabled')).toBeDefined()
    expect(get(w, 'pick-folder').attributes('disabled')).toBeDefined()
  })

  it('匯入中:按鈕停用', async () => {
    const w = await mountPicker({ disabled: true })
    expect(get(w, 'pick-files').attributes('disabled')).toBeDefined()
    expect(get(w, 'pick-folder').attributes('disabled')).toBeDefined()
  })

  it.each<[PickerAvailability['reason'], string]>([
    ['server', '填 NAS(伺服器)上看得到的檔案或資料夾路徑,不是你這台電腦的路徑'],
    ['remote', LOCAL_NOTE],
    ['unsupported', LOCAL_NOTE],
  ])('不可用(%s):輸入框加說明,沒有按鈕,有清單也不顯示 source-dir', async (reason, note) => {
    p.getPickerAvailability.mockResolvedValue({ available: false, reason })
    const w = await mountPicker({ source: 'D:\\資料' })
    expect(shown(w)).toEqual(['path-input', 'read-btn', 'path-note'])
    expect(get(w, 'path-note').text()).toBe(note)
    expect((get(w, 'path-input').element as HTMLInputElement).value).toBe('D:\\上次')
  })

  it('查詢失敗:輸入框,不顯示錯誤', async () => {
    p.getPickerAvailability.mockRejectedValue(new Error('HTTP 500'))
    const w = await mountPicker()
    expect(shown(w)).toEqual(['path-input', 'read-btn', 'path-note'])
    expect(get(w, 'path-note').text()).toBe(LOCAL_NOTE)
  })

  it('輸入框按讀取:以一個路徑發出 pick', async () => {
    p.getPickerAvailability.mockResolvedValue({ available: false, reason: 'server' })
    const w = await mountPicker()
    await get(w, 'path-input').setValue('/data/文件')
    await w.get('form').trigger('submit')
    expect(w.emitted('pick')).toEqual([[['/data/文件']]])
  })
})

describe('SourcePicker 開視窗', () => {
  it('等待中:按鈕停用並顯示說明;回來後發出 pick,按鈕恢復', async () => {
    let finish: (paths: string[]) => void = () => undefined
    p.pickSource.mockReturnValue(new Promise((r) => (finish = r)))
    const w = await mountPicker({ kind: 'recordings' })
    await get(w, 'pick-folder').trigger('click')
    expect(get(w, 'pick-waiting').text()).toBe('請在跳出的視窗選擇;沒看到時請看工作列')
    expect(get(w, 'pick-files').attributes('disabled')).toBeDefined()
    expect(get(w, 'pick-folder').attributes('disabled')).toBeDefined()
    expect(p.pickSource).toHaveBeenCalledWith('recordings', 'folder', 'D:\\上次', expect.any(AbortSignal))
    finish(['D:\\錄音'])
    await flushPromises()
    expect(shown(w)).toEqual(['pick-files', 'pick-folder'])
    expect(get(w, 'pick-files').attributes('disabled')).toBeUndefined()
    expect(w.emitted('pick')).toEqual([[['D:\\錄音']]])
  })

  it('取消:不發事件、沒有訊息', async () => {
    const w = await mountPicker()
    await get(w, 'pick-files').trigger('click')
    await flushPromises()
    expect(p.pickSource).toHaveBeenCalledTimes(1)
    expect(w.emitted('pick')).toBeUndefined()
    expect(shown(w)).toEqual(['pick-files', 'pick-folder'])
  })

  it.each([403, 500])('%i → 顯示原因並改用輸入框', async (status) => {
    p.pickSource.mockRejectedValue(new HttpError('選擇視窗打不開,請改用輸入路徑', status))
    const w = await mountPicker()
    await get(w, 'pick-files').trigger('click')
    await flushPromises()
    expect(shown(w)).toEqual(['path-input', 'read-btn', 'path-note', 'pick-error'])
    expect(get(w, 'pick-error').text()).toBe('選擇視窗打不開,請改用輸入路徑')
  })

  it('409 → 顯示原句,按鈕恢復', async () => {
    p.pickSource.mockRejectedValue(new HttpError('選擇視窗已經開著,請先在那個視窗選擇或取消', 409))
    const w = await mountPicker()
    await get(w, 'pick-files').trigger('click')
    await flushPromises()
    expect(shown(w)).toEqual(['pick-files', 'pick-folder', 'pick-error'])
    expect(get(w, 'pick-error').text()).toBe('選擇視窗已經開著,請先在那個視窗選擇或取消')
    expect(get(w, 'pick-files').attributes('disabled')).toBeUndefined()
  })

  it('連線中斷(沒有狀態碼)', async () => {
    p.pickSource.mockRejectedValue(new TypeError('Failed to fetch'))
    const w = await mountPicker()
    await get(w, 'pick-files').trigger('click')
    await flushPromises()
    expect(shown(w)).toEqual(['pick-files', 'pick-folder', 'pick-error'])
    expect(get(w, 'pick-error').text()).toBe('選擇視窗已中斷,請再試一次')
  })

  it('離開頁面時中止要求,之後回來的結果不發事件', async () => {
    let finish: (paths: string[]) => void = () => undefined
    p.pickSource.mockReturnValue(new Promise((r) => (finish = r)))
    const w = await mountPicker()
    await get(w, 'pick-files').trigger('click')
    const signal = p.pickSource.mock.calls[0]?.[3]
    expect(signal?.aborted).toBe(false)
    w.unmount()
    expect(signal?.aborted).toBe(true)
    finish(['D:\\a'])
    await flushPromises()
    expect(w.emitted('pick')).toBeUndefined()
  })
})
