import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, type Router } from 'vue-router'

vi.mock('../../src/services/settings', () => ({
  getSettings: vi.fn(),
  patchSettings: vi.fn(),
  putKey: vi.fn(),
  deleteKey: vi.fn(),
  putKbDir: vi.fn(),
}))
vi.mock('../../src/services/api', () => ({
  listCategories: vi.fn(),
  listItems: vi.fn(),
  createCategory: vi.fn(),
  renameCategory: vi.fn(),
  deleteCategory: vi.fn(),
}))
vi.mock('../../src/services/usage', () => ({ getUsage: vi.fn() }))
vi.mock('../../src/services/indexing', () => ({
  getIndexStatus: vi.fn(),
  estimateIndex: vi.fn(),
  rebuildIndex: vi.fn(),
}))

import * as api from '../../src/services/api'
import { createAppRouter } from '../../src/router'
import * as ix from '../../src/services/indexing'
import * as st from '../../src/services/settings'
import type { Settings } from '../../src/services/settings'
import * as us from '../../src/services/usage'
import type { Usage, UsageGroup } from '../../src/services/usage'
import SettingsView from '../../src/views/SettingsView.vue'

const S = vi.mocked(st)
const U = vi.mocked(us)
const I = vi.mocked(ix)
const A = vi.mocked(api)

// 最近一次 mountView 建立的 router(既有測試只用回傳的 wrapper)
let router: Router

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

async function mountView(
  opts: {
    settings?: Settings
    usage?: Usage
    status?: ix.IndexStatus
    url?: string
    attach?: boolean
    usageError?: Error
    categories?: { id: number; name: string; item_count: number; has_graph: boolean }[]
  } = {},
) {
  A.listCategories.mockResolvedValue(opts.categories ?? [])
  A.listItems.mockResolvedValue([])
  S.getSettings.mockResolvedValue(opts.settings ?? settings())
  if (opts.usageError) U.getUsage.mockRejectedValue(opts.usageError)
  else U.getUsage.mockResolvedValue(opts.usage ?? usage({ total: group({ calls: 0 }) }))
  I.getIndexStatus.mockResolvedValue(
    opts.status ?? { global: { state: 'ok', reason: null }, job: { running: false, done: 0, total: 0 }, items: [] },
  )
  router = createAppRouter(createMemoryHistory())
  await router.push(opts.url ?? '/settings')
  await router.isReady()
  const wrapper = mount(SettingsView, {
    global: { plugins: [createPinia(), router] },
    attachTo: opts.attach ? document.body : undefined,
  })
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

  it('新用途顯示中文名稱;語音轉寫費用為 —', async () => {
    const w = await mountView({
      usage: usage({
        by_purpose: [
          group({ key: 'query_rewrite', cost_usd: 0.001 }),
          group({ key: 'transcription', cost_usd: null, unknown_cost_calls: 1 }),
        ],
        total: group({ cost_usd: null, unknown_cost_calls: 1 }),
      }),
    })
    const rewrite = w.get('[data-testid="usage-purpose-query_rewrite"]')
    expect(rewrite.text()).toContain('問題改寫')
    const transcription = w.get('[data-testid="usage-purpose-transcription"]')
    expect(transcription.text()).toContain('語音轉寫')
    expect(transcription.get('[data-testid="usage-cost"]').text()).toMatch(/^—/)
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

const TAB_IDS = ['categories', 'ai', 'usage', 'kb', 'components'] as const
const TAB_LABELS = ['分類', 'AI 服務', '用量', '知識庫', '元件']
const sel = (id: string) => `[data-testid="${id}"]`

describe('SettingsView 頁籤(settings-tabs)', () => {
  it('頁籤標記:tablist、四個 tab 的文字與 aria 對應', async () => {
    const w = await mountView()
    expect(w.get(sel('settings-tabs')).attributes('role')).toBe('tablist')
    TAB_IDS.forEach((id, i) => {
      const tab = w.get(sel(`tab-${id}`))
      expect(tab.attributes('role')).toBe('tab')
      expect(tab.text()).toBe(TAB_LABELS[i])
      expect(tab.attributes('aria-controls')).toBe(`panel-${id}`)
      const panel = w.get(sel(`panel-${id}`))
      expect(panel.attributes('role')).toBe('tabpanel')
      expect(panel.attributes('aria-labelledby')).toBe(tab.attributes('id'))
    })
    const tabs = w.findAll('[role="tab"]')
    expect(tabs.map((t) => t.text())).toEqual(TAB_LABELS)
  })

  it.each([
    ['/settings', 'categories'],
    ['/settings?tab=foo', 'categories'],
    ['/settings?tab=ai', 'ai'],
    ['/settings?tab=usage', 'usage'],
    ['/settings?tab=kb', 'kb'],
  ])('%s → 選取 %s,只有該 panel 可見', async (url, expected) => {
    const w = await mountView({ url })
    for (const id of TAB_IDS) {
      expect(w.get(sel(`tab-${id}`)).attributes('aria-selected'), `tab-${id}`).toBe(id === expected ? 'true' : 'false')
      expect(w.get(sel(`panel-${id}`)).isVisible(), `panel-${id}`).toBe(id === expected)
    }
  })

  it('內容歸類:金鑰在 AI 服務、重算在知識庫、新增分類在分類', async () => {
    const ai = await mountView({ url: '/settings?tab=ai' })
    expect(ai.get(sel('key-input')).isVisible()).toBe(true)
    expect(ai.get(sel('rebuild')).isVisible()).toBe(false)
    const kb = await mountView({ url: '/settings?tab=kb' })
    expect(kb.get(sel('rebuild')).isVisible()).toBe(true)
    expect(kb.get(sel('key-input')).isVisible()).toBe(false)
    const cat = await mountView({ url: '/settings?tab=categories' })
    expect(cat.get(sel('new-category')).isVisible()).toBe(true)
    expect(cat.get(sel('key-input')).isVisible()).toBe(false)
  })

  it('分類頁籤內沒有「匯入概念圖」「重新匯入概念圖」「刪除概念圖」文字(concept-graph-section)', async () => {
    const w = await mountView({
      url: '/settings?tab=categories',
      categories: [
        { id: 1, name: '會議', item_count: 2, has_graph: false },
        { id: 2, name: '中醫', item_count: 6, has_graph: true },
      ],
    })
    const panel = w.get(sel('panel-categories'))
    expect(panel.find(sel('category-2')).exists()).toBe(true)
    for (const text of ['匯入概念圖', '重新匯入概念圖', '刪除概念圖']) {
      expect(panel.text(), text).not.toContain(text)
    }
  })

  it('點頁籤改網址;上一頁切回;點目前頁籤不 push', async () => {
    const w = await mountView()
    const push = vi.spyOn(router, 'push')
    await w.get(sel('tab-categories')).trigger('click')
    expect(push).not.toHaveBeenCalled()
    await w.get(sel('tab-kb')).trigger('click')
    await flushPromises()
    expect(push).toHaveBeenCalledTimes(1)
    expect(router.currentRoute.value.query.tab).toBe('kb')
    expect(w.get(sel('tab-kb')).attributes('aria-selected')).toBe('true')
    router.back()
    await flushPromises()
    expect(w.get(sel('tab-categories')).attributes('aria-selected')).toBe('true')
    expect(w.get(sel('tab-kb')).attributes('aria-selected')).toBe('false')
  })

  it('切頁籤是 push:上一頁回到前一個 settings 網址,且頁籤對應(replace 會退出頁面)', async () => {
    const w = await mountView({ url: '/settings?tab=ai' })
    await w.get(sel('tab-usage')).trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/settings?tab=usage')
    router.back()
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/settings?tab=ai')
    expect(w.get(sel('tab-ai')).attributes('aria-selected')).toBe('true')
    expect(w.get(sel('panel-ai')).isVisible()).toBe(true)
    expect(w.get(sel('tab-usage')).attributes('aria-selected')).toBe('false')
  })

  it('鍵盤:方向鍵、Home、End 切換並移動焦點;tabindex 只有選取中為 0', async () => {
    const w = await mountView({ attach: true })
    try {
      const tabIndexes = () => TAB_IDS.map((id) => w.get(sel(`tab-${id}`)).attributes('tabindex'))
      expect(tabIndexes()).toEqual(['0', '-1', '-1', '-1', '-1'])

      await w.get(sel('tab-categories')).trigger('keydown', { key: 'ArrowRight' })
      await flushPromises()
      expect(router.currentRoute.value.query.tab).toBe('ai')
      expect(document.activeElement).toBe(w.get(sel('tab-ai')).element)
      expect(tabIndexes()).toEqual(['-1', '0', '-1', '-1', '-1'])

      await w.get(sel('tab-ai')).trigger('keydown', { key: 'ArrowLeft' })
      await flushPromises()
      expect(router.currentRoute.value.query.tab).toBe('categories')

      await w.get(sel('tab-categories')).trigger('keydown', { key: 'ArrowLeft' })
      await flushPromises()
      expect(router.currentRoute.value.query.tab).toBe('components')
      expect(document.activeElement).toBe(w.get(sel('tab-components')).element)

      await w.get(sel('tab-components')).trigger('keydown', { key: 'ArrowRight' })
      await flushPromises()
      expect(router.currentRoute.value.query.tab).toBe('categories')

      await w.get(sel('tab-categories')).trigger('keydown', { key: 'End' })
      await flushPromises()
      expect(router.currentRoute.value.query.tab).toBe('components')
      await w.get(sel('tab-components')).trigger('keydown', { key: 'Home' })
      await flushPromises()
      expect(router.currentRoute.value.query.tab).toBe('categories')
    } finally {
      w.unmount()
    }
  })

  it('切頁籤保留未儲存輸入,不重讀、不儲存', async () => {
    const w = await mountView({ url: '/settings?tab=ai' })
    await w.get(sel('text-model')).setValue('gemini-x')
    await w.get(sel('tab-usage')).trigger('click')
    await flushPromises()
    await w.get(sel('tab-ai')).trigger('click')
    await flushPromises()
    expect((w.get(sel('text-model')).element as HTMLInputElement).value).toBe('gemini-x')
    expect(S.getSettings).toHaveBeenCalledTimes(1)
    expect(S.patchSettings).not.toHaveBeenCalled()
  })

  it('切頁籤保留分類頁籤的未送出輸入(新增分類、改名草稿),panel 不被卸載', async () => {
    const w = await mountView({ categories: [{ id: 1, name: '會議', item_count: 2, has_graph: false }] })
    await w.get(sel('new-category')).setValue('草稿分類')
    await w.get(`${sel('category-1')} ${sel('rename-btn')}`).trigger('click')
    await w.get(sel('rename-input')).setValue('改名草稿')
    await w.get(sel('tab-kb')).trigger('click')
    await flushPromises()
    await w.get(sel('tab-categories')).trigger('click')
    await flushPromises()
    expect((w.get(sel('new-category')).element as HTMLInputElement).value).toBe('草稿分類')
    expect((w.get(sel('rename-input')).element as HTMLInputElement).value).toBe('改名草稿')
    expect(A.createCategory).not.toHaveBeenCalled()
    expect(A.renameCategory).not.toHaveBeenCalled()
  })

  it('用量空狀態:calls 為 0 顯示說明句、沒有用量表;有用量時沒有說明句', async () => {
    const empty = await mountView({ url: '/settings?tab=usage' })
    expect(empty.get(sel('usage-empty')).text()).toBe(
      '尚無用量紀錄。使用問答或建立索引後,這裡會列出呼叫次數與費用。',
    )
    expect(empty.find(sel('usage')).exists()).toBe(false)
    const used = await mountView({ url: '/settings?tab=usage', usage: usage() })
    expect(used.find(sel('usage-empty')).exists()).toBe(false)
    expect(used.find(sel('usage')).exists()).toBe(true)
  })

  it('頁面層錯誤在頁籤列之前,不論哪個頁籤都看得到', async () => {
    const w = await mountView({ usageError: new Error('HTTP 500') })
    const err = w.element.querySelector(':scope > [data-testid="error"]') as HTMLElement
    expect(err.textContent?.trim()).toBe('HTTP 500')
    expect(w.get(sel('error')).isVisible()).toBe(true)
    const tabs = w.get(sel('settings-tabs')).element
    expect(err.compareDocumentPosition(tabs) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('分類 panel:列出分類的改名按鈕;刪除被拒時錯誤顯示在 panel 內', async () => {
    A.deleteCategory.mockRejectedValue(new Error('分類資料夾裡還有其他檔案:筆記.docx'))
    const w = await mountView({ categories: [{ id: 1, name: '會議', item_count: 2, has_graph: false }] })
    const panel = w.get(sel('panel-categories'))
    expect(panel.find(`${sel('category-1')} ${sel('rename-btn')}`).exists()).toBe(true)
    await panel.get(`${sel('category-1')} ${sel('delete-btn')}`).trigger('click')
    await w.get(sel('confirm-ok')).trigger('click')
    await flushPromises()
    expect(w.get(`${sel('panel-categories')} ${sel('error')}`).text()).toBe(
      '分類資料夾裡還有其他檔案:筆記.docx',
    )
  })
})
