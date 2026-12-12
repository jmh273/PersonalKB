import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../../src/services/api', () => ({
  listCategories: vi.fn(),
  listItems: vi.fn(),
  createCategory: vi.fn(),
  updateItemFromSource: vi.fn(),
  scanSource: vi.fn(),
  importGroups: vi.fn(),
}))

import * as api from '../../src/services/api'
import type { ScanResult, SourceGroup } from '../../src/services/api'
import { createMemoryHistory } from 'vue-router'
import { createAppRouter } from '../../src/router'
import ImportView from '../../src/views/ImportView.vue'
import { useLibraryStore } from '../../src/stores/library'

const m = vi.mocked(api)

function group(prefix: string, over: Partial<SourceGroup> = {}): SourceGroup {
  return { prefix, status: 'new', reason: null, item_id: null, has_srt: true, has_polished_txt: true, ...over }
}

function scanOf(groups: SourceGroup[], preselect: string | null = null): ScanResult {
  return { source_dir: 'D:\\錄音\\會議', preselect, groups }
}

async function mountView(
  scan?: ScanResult,
  categories = [
    { id: 1, name: '會議', item_count: 0, has_graph: false },
    { id: 2, name: '講座', item_count: 0, has_graph: false },
  ],
) {
  m.listCategories.mockResolvedValue(categories)
  m.listItems.mockResolvedValue([])
  if (scan) m.scanSource.mockResolvedValue(scan)
  const router = createAppRouter(createMemoryHistory())
  await router.push('/import')
  await router.isReady()
  const wrapper = mount(ImportView, { global: { plugins: [createPinia(), router] } })
  await flushPromises()
  return wrapper
}

async function read(wrapper: Awaited<ReturnType<typeof mountView>>, path = 'D:\\錄音\\會議') {
  await wrapper.get('[data-testid="path-input"]').setValue(path)
  await wrapper.get('form').trigger('submit')
  await flushPromises()
}

beforeEach(() => {
  vi.resetAllMocks()
  localStorage.clear()
})

describe('ImportView 讀取', () => {
  it('路徑框預填 prefs 的上次路徑', async () => {
    localStorage.setItem('pkb.lastSourcePath', 'E:\\上次')
    const w = await mountView()
    expect((w.get('[data-testid="path-input"]').element as HTMLInputElement).value).toBe('E:\\上次')
  })

  it('讀取成功才寫回 prefs;失敗不寫並顯示 detail 原句', async () => {
    const w = await mountView(scanOf([group('週會')]))
    await read(w, 'D:\\新路徑')
    expect(localStorage.getItem('pkb.lastSourcePath')).toBe('D:\\新路徑')

    m.scanSource.mockRejectedValue(new Error('路徑不存在:D:\\壞'))
    await read(w, 'D:\\壞')
    expect(localStorage.getItem('pkb.lastSourcePath')).toBe('D:\\新路徑')
    expect(w.get('[data-testid="error"]').text()).toBe('路徑不存在:D:\\壞')
    expect(w.find('[data-testid="group-週會"]').exists()).toBe(false)
  })

  it('以輸入的路徑呼叫 scanSource', async () => {
    const w = await mountView(scanOf([]))
    await read(w, '"D:\\a"')
    expect(m.scanSource).toHaveBeenCalledWith('"D:\\a"')
  })
})

describe('ImportView 組清單', () => {
  it('new 可勾;imported 顯示「已匯入」且停用;unavailable 顯示原因且停用', async () => {
    const w = await mountView(
      scanOf([
        group('甲'),
        group('乙', { status: 'imported', item_id: 3 }),
        group('丙', { status: 'unavailable', reason: '沒有 MP3' }),
      ]),
    )
    await read(w)
    const check = (p: string) => w.get(`[data-testid="group-${p}"] [data-testid="group-check"]`)
    expect(check('甲').attributes('disabled')).toBeUndefined()
    expect(check('乙').attributes('disabled')).toBeDefined()
    expect(check('丙').attributes('disabled')).toBeDefined()
    expect(w.get('[data-testid="group-乙"] [data-testid="status"]').text()).toBe('已匯入')
    expect(w.get('[data-testid="group-丙"] [data-testid="status"]').text()).toBe('沒有 MP3')
    expect(w.find('[data-testid="group-甲"] [data-testid="status"]').exists()).toBe(false)
  })

  it('preselect 預先勾選那一組,其他不勾', async () => {
    const w = await mountView(scanOf([group('甲'), group('乙')], '乙'))
    await read(w)
    const checked = (p: string) =>
      (w.get(`[data-testid="group-${p}"] [data-testid="group-check"]`).element as HTMLInputElement).checked
    expect(checked('乙')).toBe(true)
    expect(checked('甲')).toBe(false)
  })

  it('source_updated 顯示「來源已更新」與更新;取消不呼叫、確認呼叫後重新讀取', async () => {
    const updated = group('甲', { status: 'source_updated', item_id: 9 })
    const w = await mountView(scanOf([updated]))
    await read(w)
    expect(w.get('[data-testid="status"]').text()).toBe('來源已更新')
    await w.get('[data-testid="group-update"]').trigger('click')
    await w.get('[data-testid="confirm-cancel"]').trigger('click')
    await flushPromises()
    expect(m.updateItemFromSource).not.toHaveBeenCalled()

    m.updateItemFromSource.mockResolvedValue({} as never)
    m.scanSource.mockResolvedValue(scanOf([group('甲', { status: 'imported', item_id: 9 })]))
    await w.get('[data-testid="group-update"]').trigger('click')
    await w.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(m.updateItemFromSource).toHaveBeenCalledTimes(1)
    expect(m.updateItemFromSource).toHaveBeenCalledWith(9)
    expect(w.get('[data-testid="status"]').text()).toBe('已匯入')
  })
})

describe('ImportView 匯入', () => {
  it('沒選分類按匯入 → 不呼叫 service 並提示選分類', async () => {
    const w = await mountView(scanOf([group('甲')], '甲'))
    await read(w)
    await w.get('[data-testid="import-btn"]').trigger('click')
    await flushPromises()
    expect(m.importGroups).not.toHaveBeenCalled()
    expect(w.get('[data-testid="hint"]').text()).toBe('請選擇分類')
  })

  it('選了分類 → 以勾選的前綴與分類呼叫 importGroups,逐組顯示失敗原因', async () => {
    const w = await mountView(scanOf([group('甲'), group('乙'), group('丙')]))
    await read(w)
    for (const p of ['甲', '乙']) {
      await w.get(`[data-testid="group-${p}"] [data-testid="group-check"]`).setValue(true)
    }
    await w.get('[data-testid="category-select"]').setValue('2')
    m.importGroups.mockResolvedValue([
      { prefix: '甲', item_id: 1, title: '甲', error: null },
      { prefix: '乙', item_id: null, title: null, error: '複製失敗:乙.audio.mp3 使用中' },
    ])
    await w.get('[data-testid="import-btn"]').trigger('click')
    await flushPromises()
    expect(m.importGroups).toHaveBeenCalledWith('D:\\錄音\\會議', ['甲', '乙'], 2)
    expect(w.get('[data-testid="result-乙"] [data-testid="result-error"]').text()).toBe(
      '複製失敗:乙.audio.mp3 使用中',
    )
    expect(w.find('[data-testid="result-甲"] [data-testid="result-error"]').exists()).toBe(false)
  })

  it('成功但標題被加了序號 → 結果區顯示實際標題;標題與前綴相同則不重複顯示', async () => {
    const w = await mountView(scanOf([group('週會'), group('甲')]))
    await read(w)
    for (const p of ['週會', '甲']) {
      await w.get(`[data-testid="group-${p}"] [data-testid="group-check"]`).setValue(true)
    }
    await w.get('[data-testid="category-select"]').setValue('1')
    m.importGroups.mockResolvedValue([
      { prefix: '週會', item_id: 1, title: '週會 (2)', error: null },
      { prefix: '甲', item_id: 2, title: '甲', error: null },
    ])
    await w.get('[data-testid="import-btn"]').trigger('click')
    await flushPromises()
    expect(w.get('[data-testid="result-週會"] [data-testid="result-title"]').text()).toBe('週會 (2)')
    expect(w.find('[data-testid="result-甲"] [data-testid="result-title"]').exists()).toBe(false)
  })

  it('沒有勾選任何組 → 匯入鈕停用', async () => {
    const w = await mountView(scanOf([group('甲')]))
    await read(w)
    expect(w.get('[data-testid="import-btn"]').attributes('disabled')).toBeDefined()
  })
})

describe('ImportView 改用文件匯入', () => {
  it('原因「沒有 MP3」的組有連結,目標 path 為該組潤稿 TXT 的完整路徑;其他原因沒有', async () => {
    const w = await mountView(
      scanOf([
        group('訪談', { status: 'unavailable', reason: '沒有 MP3' }),
        group('講座', { status: 'unavailable', reason: '沒有潤稿 TXT' }),
        group('週會'),
      ]),
    )
    await read(w)
    const link = w.get('[data-testid="group-訪談"] [data-testid="to-documents"]')
    const href = link.attributes('href') ?? ''
    expect(href.startsWith('/import/documents?')).toBe(true)
    expect(new URLSearchParams(href.split('?')[1]).get('path')).toBe('D:\\錄音\\會議\\訪談.polished.txt')
    expect(w.find('[data-testid="group-講座"] [data-testid="to-documents"]').exists()).toBe(false)
    expect(w.find('[data-testid="group-週會"] [data-testid="to-documents"]').exists()).toBe(false)
  })

  it('原因「沒有 MP3」但沒有潤稿 TXT(只有 .polished.srt)的組沒有連結', async () => {
    const w = await mountView(
      scanOf([
        group('只有字幕', { status: 'unavailable', reason: '沒有 MP3', has_polished_txt: false }),
        group('訪談', { status: 'unavailable', reason: '沒有 MP3' }),
      ]),
    )
    await read(w)
    expect(w.find('[data-testid="group-只有字幕"] [data-testid="to-documents"]').exists()).toBe(false)
    expect(w.find('[data-testid="group-訪談"] [data-testid="to-documents"]').exists()).toBe(true)
  })
})

describe('ImportView 頁首(app-shell)', () => {
  it('有麵包屑「資料 › 匯入錄音」,「資料」連回 /', async () => {
    const wrapper = await mountView()
    expect(wrapper.find('[data-testid="breadcrumb"]').exists()).toBe(true)
    const link = wrapper.get('[data-testid="breadcrumb-library"]')
    expect(link.text()).toBe('資料')
    expect(link.attributes('href')).toBe('/')
    expect(wrapper.get('[data-testid="breadcrumb-current"]').text()).toBe('匯入錄音')
  })

  it('一級標題「匯入錄音」與說明句', async () => {
    const wrapper = await mountView()
    const title = wrapper.get('[data-testid="page-title"]')
    expect(title.element.tagName).toBe('H1')
    expect(title.text()).toBe('匯入錄音')
    expect(wrapper.get('[data-testid="page-desc"]').text()).toBe(
      '貼上錄音資料夾或其中一個檔案的路徑,匯入 MP3 與潤稿文字(SRT 字幕可有可無)',
    )
  })

  it('資料頁先選了分類 5 → 麵包屑「資料」回到 /?category=5', async () => {
    const pinia = createPinia()
    setActivePinia(pinia)
    useLibraryStore().currentCategoryId = 5
    const router = createAppRouter(createMemoryHistory())
    await router.push('/import')
    await router.isReady()
    m.listCategories.mockResolvedValue([])
    m.listItems.mockResolvedValue([])
    const wrapper = mount(ImportView, { global: { plugins: [pinia, router] } })
    await flushPromises()
    expect(wrapper.get('[data-testid="breadcrumb-library"]').attributes('href')).toBe('/?category=5')
  })
})

describe('ImportView 只選既有分類(settings-tabs)', () => {
  it('沒有 new-category;提示「要新增分類請到設定」連到 /settings?tab=categories', async () => {
    const w = await mountView(scanOf([group('甲')], '甲'))
    await read(w)
    expect(w.find('[data-testid="new-category"]').exists()).toBe(false)
    expect(w.get('[data-testid="category-note"]').text()).toBe('要新增分類請到設定')
    expect(w.get('[data-testid="category-settings-link"]').attributes('href')).toBe(
      '/settings?tab=categories',
    )
  })

  it('沒有任何分類 → 匯入鈕停用,按了也不匯入、不建立分類,提示仍在', async () => {
    const w = await mountView(scanOf([group('甲')], '甲'), [])
    await read(w)
    expect(w.get('[data-testid="import-btn"]').attributes('disabled')).toBeDefined()
    await w.get('[data-testid="import-btn"]').trigger('click')
    await flushPromises()
    expect(m.importGroups).not.toHaveBeenCalled()
    expect(m.createCategory).not.toHaveBeenCalled()
    expect(w.find('[data-testid="category-note"]').exists()).toBe(true)
  })

  it('對照組:有分類且已勾選 → 匯入鈕沒有停用', async () => {
    const w = await mountView(scanOf([group('甲')], '甲'))
    await read(w)
    expect(w.get('[data-testid="import-btn"]').attributes('disabled')).toBeUndefined()
  })
})
