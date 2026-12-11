import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../../src/services/settings', () => ({
  getSettings: vi.fn(),
  patchSettings: vi.fn(),
  putKey: vi.fn(),
  deleteKey: vi.fn(),
  putKbDir: vi.fn(),
}))
vi.mock('../../src/services/usage', () => ({ getUsage: vi.fn() }))
vi.mock('../../src/services/indexing', () => ({
  getIndexStatus: vi.fn(),
  estimateIndex: vi.fn(),
  rebuildIndex: vi.fn(),
}))

import * as ix from '../../src/services/indexing'
import * as st from '../../src/services/settings'
import type { Settings } from '../../src/services/settings'
import * as us from '../../src/services/usage'
import type { Usage, UsageGroup } from '../../src/services/usage'
import SettingsView from '../../src/views/SettingsView.vue'

const S = vi.mocked(st)
const U = vi.mocked(us)
const I = vi.mocked(ix)

function settings(over: Partial<Settings> = {}): Settings {
  return {
    key: { state: 'unset', last4: null },
    text_model: 'gemini-3.5-flash',
    embedding_model: 'gemini-embedding-2',
    prices: [
      { model: 'gemini-3.5-flash', input: 1.5, output: 9, checked_on: '2026-12-10', stale: false },
      { model: 'gemini-embedding-2', input: 0.2, output: null, checked_on: '2026-12-10', stale: false },
    ],
    kb_dir: { path: 'C:\\KB', source: 'default', item_count: 3 },
    ...over,
  }
}

function group(over: Partial<UsageGroup> = {}): UsageGroup {
  return {
    key: 'answer',
    calls: 2,
    failures: 0,
    input_tokens: 100,
    output_tokens: 20,
    thinking_tokens: 0,
    cost_usd: 0.01,
    unknown_cost_calls: 0,
    ...over,
  }
}

function usage(over: Partial<Usage> = {}): Usage {
  return { by_purpose: [], by_model: [], total: group(), ...over }
}

async function mountView(opts: { settings?: Settings; usage?: Usage; status?: ix.IndexStatus } = {}) {
  S.getSettings.mockResolvedValue(opts.settings ?? settings())
  U.getUsage.mockResolvedValue(opts.usage ?? usage({ total: group({ calls: 0 }) }))
  I.getIndexStatus.mockResolvedValue(
    opts.status ?? { global: { state: 'ok', reason: null }, job: { running: false, done: 0, total: 0 }, items: [] },
  )
  const wrapper = mount(SettingsView)
  await flushPromises()
  return wrapper
}

beforeEach(() => {
  vi.resetAllMocks()
})
afterEach(() => {
  vi.useRealTimers()
})

describe('SettingsView 金鑰', () => {
  it('set → 末四碼、輸入框為空', async () => {
    const w = await mountView({ settings: settings({ key: { state: 'set', last4: 'WXYZ' } }) })
    expect(w.get('[data-testid="key-state"]').text()).toContain('WXYZ')
    expect((w.get('[data-testid="key-input"]').element as HTMLInputElement).value).toBe('')
  })

  it('unreadable → 無法解開、請重新輸入', async () => {
    const w = await mountView({ settings: settings({ key: { state: 'unreadable', last4: null } }) })
    expect(w.get('[data-testid="key-state"]').text()).toBe('金鑰無法解開,請重新輸入')
  })

  it('unset → 沒有狀態文字、沒有清除鈕', async () => {
    const w = await mountView()
    expect(w.find('[data-testid="key-state"]').exists()).toBe(false)
    expect(w.find('[data-testid="key-clear"]').exists()).toBe(false)
  })

  it('儲存 → putKey 並清空輸入框', async () => {
    S.putKey.mockResolvedValue(settings({ key: { state: 'set', last4: 'WXYZ' } }))
    const w = await mountView()
    await w.get('[data-testid="key-input"]').setValue('  secret-key-value  ')
    await w.get('[data-testid="key-save"]').trigger('click')
    await flushPromises()
    expect(S.putKey).toHaveBeenCalledWith('secret-key-value')
    expect((w.get('[data-testid="key-input"]').element as HTMLInputElement).value).toBe('')
  })

  it('清除經確認:取消不呼叫、確認呼叫', async () => {
    S.deleteKey.mockResolvedValue(settings())
    const w = await mountView({ settings: settings({ key: { state: 'set', last4: 'WXYZ' } }) })
    await w.get('[data-testid="key-clear"]').trigger('click')
    await w.get('[data-testid="confirm-cancel"]').trigger('click')
    await flushPromises()
    expect(S.deleteKey).not.toHaveBeenCalled()
    await w.get('[data-testid="key-clear"]').trigger('click')
    await w.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(S.deleteKey).toHaveBeenCalledTimes(1)
  })
})

describe('SettingsView 單價', () => {
  it('stale 的列有需重查標示,否則沒有', async () => {
    const s = settings()
    s.prices[1]!.stale = true
    const w = await mountView({ settings: s })
    expect(w.find('[data-testid="price-row-0"] [data-testid="price-stale"]').exists()).toBe(false)
    expect(w.get('[data-testid="price-row-1"] [data-testid="price-stale"]').text()).toBe('需重查')
  })

  it('儲存 → 送出數字與 null(空欄)', async () => {
    S.patchSettings.mockResolvedValue(settings())
    const w = await mountView()
    await w.get('[data-testid="prices-save"]').trigger('click')
    await flushPromises()
    expect(S.patchSettings).toHaveBeenCalledWith({
      prices: [
        { model: 'gemini-3.5-flash', input: 1.5, output: 9, checked_on: '2026-12-10' },
        { model: 'gemini-embedding-2', input: 0.2, output: null, checked_on: '2026-12-10' },
      ],
    })
  })

  it('儲存被拒 → 顯示 detail 原句', async () => {
    S.patchSettings.mockRejectedValue(new Error('第 1 列的輸入單價不可為負數'))
    const w = await mountView()
    await w.get('[data-testid="prices-save"]').trigger('click')
    await flushPromises()
    expect(w.get('[data-testid="error"]').text()).toBe('第 1 列的輸入單價不可為負數')
  })

  it('單價不是數字 → 不送出並指出列與欄', async () => {
    const w = await mountView()
    await w.get('[data-testid="price-row-0"] input[inputmode="decimal"]').setValue('abc')
    await w.get('[data-testid="prices-save"]').trigger('click')
    await flushPromises()
    expect(S.patchSettings).not.toHaveBeenCalled()
    expect(w.get('[data-testid="error"]').text()).toBe('第 1 列的輸入單價不是數字')
  })
})

describe('SettingsView 用量', () => {
  it('cost_usd=null → —;unknown_cost_calls=1 → 1 筆單價不明', async () => {
    const w = await mountView({
      usage: usage({
        by_model: [group({ key: 'm1', cost_usd: null, unknown_cost_calls: 2 })],
        total: group({ cost_usd: 0.02, unknown_cost_calls: 1 }),
      }),
    })
    expect(w.get('[data-testid="usage-model-m1"] [data-testid="usage-cost"]').text()).toBe('—(2 筆單價不明)')
    expect(w.get('[data-testid="usage-total"] [data-testid="usage-cost"]').text()).toBe(
      'US$0.0200(1 筆單價不明)',
    )
  })

  it('沒有任何呼叫 → 不顯示用量區塊', async () => {
    const w = await mountView()
    expect(w.find('[data-testid="usage"]').exists()).toBe(false)
  })
})

describe('SettingsView 重算索引', () => {
  const est = { segments: 12, chars: 6000, tokens: 6000, model: 'gemini-embedding-2', cost_usd: 0.0012 }
  const idle = { global: { state: 'ok' as const, reason: null }, job: { running: false, done: 0, total: 0 }, items: [] }

  it('預估 → 顯示段數與費用;取消 → rebuild 沒被呼叫;確認 → 呼叫一次', async () => {
    I.estimateIndex.mockResolvedValue(est)
    I.rebuildIndex.mockResolvedValue(idle)
    const w = await mountView()
    await w.get('[data-testid="rebuild"]').trigger('click')
    await flushPromises()
    expect(I.estimateIndex).toHaveBeenCalledTimes(1)
    expect(w.get('[data-testid="confirm-target"]').text()).toBe('12 段 · US$0.0012')
    await w.get('[data-testid="confirm-cancel"]').trigger('click')
    await flushPromises()
    expect(I.rebuildIndex).not.toHaveBeenCalled()

    await w.get('[data-testid="rebuild"]').trigger('click')
    await flushPromises()
    await w.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(I.rebuildIndex).toHaveBeenCalledTimes(1)
  })

  it('預估費用不明 → —', async () => {
    I.estimateIndex.mockResolvedValue({ ...est, cost_usd: null })
    const w = await mountView()
    await w.get('[data-testid="rebuild"]').trigger('click')
    await flushPromises()
    expect(w.get('[data-testid="confirm-target"]').text()).toBe('12 段 · —')
  })

  it('job.running → 按鈕停用並顯示 done/total;ok 狀態不顯示全域訊息', async () => {
    vi.useFakeTimers()
    const w = await mountView({
      status: { global: { state: 'ok', reason: null }, job: { running: true, done: 3, total: 10 }, items: [] },
    })
    expect(w.get('[data-testid="rebuild"]').attributes('disabled')).toBeDefined()
    expect(w.get('[data-testid="index-progress"]').text()).toBe('3/10')
    expect(w.find('[data-testid="index-global"]').exists()).toBe(false)
    w.unmount()
  })

  it('model_changed → 顯示需重算', async () => {
    const w = await mountView({
      status: { global: { state: 'model_changed', reason: null }, job: { running: false, done: 0, total: 0 }, items: [] },
    })
    expect(w.get('[data-testid="index-global"]').text()).toBe('嵌入模型已更換,需重算')
  })
})

describe('SettingsView 知識庫位置', () => {
  it('item_count=0 → 有變更欄位;確認後呼叫 putKbDir', async () => {
    S.putKbDir.mockResolvedValue(settings())
    const w = await mountView({ settings: settings({ kb_dir: { path: 'C:\\KB', source: 'default', item_count: 0 } }) })
    expect(w.get('[data-testid="kb-path"]').text()).toBe('C:\\KB')
    expect(w.get('[data-testid="kb-source"]').text()).toBe('預設')
    await w.get('[data-testid="kb-input"]').setValue('D:\\KB')
    await w.get('[data-testid="kb-save"]').trigger('click')
    expect(S.putKbDir).not.toHaveBeenCalled()
    await w.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(S.putKbDir).toHaveBeenCalledWith('D:\\KB')
  })

  it('item_count>0 → 沒有變更欄位', async () => {
    const w = await mountView()
    expect(w.find('[data-testid="kb-input"]').exists()).toBe(false)
  })
})

describe('SettingsView 頁首(app-shell)', () => {
  it('一級標題是「設定」', async () => {
    const wrapper = await mountView()
    const title = wrapper.get('[data-testid="page-title"]')
    expect(title.element.tagName).toBe('H1')
    expect(title.text()).toBe('設定')
  })
})
