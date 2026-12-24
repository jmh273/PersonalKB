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
vi.mock('../../src/services/sourcePicker', () => ({
  getPickerAvailability: vi.fn(),
  pickSource: vi.fn(),
}))

import * as api from '../../src/services/api'
import { HttpError } from '../../src/services/http'
import * as picker from '../../src/services/sourcePicker'
import type { ScanResult, SourceGroup } from '../../src/services/api'
import { createMemoryHistory } from 'vue-router'
import { createAppRouter } from '../../src/router'
import ImportView from '../../src/views/ImportView.vue'
import { useLibraryStore } from '../../src/stores/library'

const m = vi.mocked(api)
const p = vi.mocked(picker)

function group(prefix: string, over: Partial<SourceGroup> = {}): SourceGroup {
  return { prefix, status: 'new', reason: null, item_id: null, has_srt: true, has_polished_txt: true, ...over }
}

function scanOf(groups: SourceGroup[], preselect: string[] = []): ScanResult {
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

async function read(wrapper: Awaited<ReturnType<typeof mountView>>, ...paths: string[]) {
  p.pickSource.mockResolvedValue(paths.length ? paths : ['D:\\錄音\\會議'])
  await wrapper.get('[data-testid="pick-folder"]').trigger('click')
  await flushPromises()
}

function noPicker(): void {
  p.getPickerAvailability.mockResolvedValue({ available: false, reason: 'remote' })
}

beforeEach(() => {
  vi.resetAllMocks()
  localStorage.clear()
  p.getPickerAvailability.mockResolvedValue({ available: true, reason: null })
})

describe('ImportView 讀取', () => {
  it('路徑框預填 prefs 的上次路徑', async () => {
    noPicker()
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
    noPicker()
    const w = await mountView(scanOf([]))
    await w.get('[data-testid="path-input"]').setValue('"D:\\a"')
    await w.get('form').trigger('submit')
    await flushPromises()
    expect(m.scanSource).toHaveBeenCalledWith(['"D:\\a"'])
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
    const w = await mountView(scanOf([group('甲'), group('乙')], ['乙']))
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
    const w = await mountView(scanOf([group('甲')], ['甲']))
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
      '選擇錄音資料夾或其中的檔案,匯入 MP3 與潤稿文字(SRT 字幕可有可無)',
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
    const w = await mountView(scanOf([group('甲')], ['甲']))
    await read(w)
    expect(w.find('[data-testid="new-category"]').exists()).toBe(false)
    expect(w.get('[data-testid="category-note"]').text()).toBe('要新增分類請到設定')
    expect(w.get('[data-testid="category-settings-link"]').attributes('href')).toBe(
      '/settings?tab=categories',
    )
  })

  it('沒有任何分類 → 匯入鈕停用,按了也不匯入、不建立分類,提示仍在', async () => {
    const w = await mountView(scanOf([group('甲')], ['甲']), [])
    await read(w)
    expect(w.get('[data-testid="import-btn"]').attributes('disabled')).toBeDefined()
    await w.get('[data-testid="import-btn"]').trigger('click')
    await flushPromises()
    expect(m.importGroups).not.toHaveBeenCalled()
    expect(m.createCategory).not.toHaveBeenCalled()
    expect(w.find('[data-testid="category-note"]').exists()).toBe(true)
  })

  it('對照組:有分類且已勾選 → 匯入鈕沒有停用', async () => {
    const w = await mountView(scanOf([group('甲')], ['甲']))
    await read(w)
    expect(w.get('[data-testid="import-btn"]').attributes('disabled')).toBeUndefined()
  })
})

function checkedPrefixes(w: Awaited<ReturnType<typeof mountView>>): string[] {
  return w
    .findAll('.groups li')
    .filter((li) => (li.get('[data-testid="group-check"]').element as HTMLInputElement).checked)
    .map((li) => li.get('.prefix').text())
}

describe('ImportView 選擇視窗', () => {
  it('選兩組的檔案:兩組都預先勾選,已匯入的不勾', async () => {
    const w = await mountView(
      scanOf(
        [group('週會'), group('訪談'), group('舊', { status: 'imported', item_id: 3 }), group('其他')],
        ['週會', '訪談', '舊'],
      ),
    )
    await read(w, 'D:\\錄音\\會議\\週會.audio.mp3', 'D:\\錄音\\會議\\訪談.polished.txt')
    expect(m.scanSource).toHaveBeenCalledWith([
      'D:\\錄音\\會議\\週會.audio.mp3',
      'D:\\錄音\\會議\\訪談.polished.txt',
    ])
    expect(checkedPrefixes(w)).toEqual(['週會', '訪談'])
    expect(w.get('[data-testid="source-dir"]').text()).toBe('D:\\錄音\\會議')
  })

  it('取消:清單、勾選、分類與匯入結果都不變', async () => {
    const w = await mountView(scanOf([group('甲'), group('乙')], ['甲']))
    await read(w)
    await w.get('[data-testid="group-乙"] [data-testid="group-check"]').setValue(true)
    await w.get('[data-testid="category-select"]').setValue('2')
    m.importGroups.mockResolvedValue([{ prefix: 'x', item_id: null, title: null, error: '失敗' }])
    await w.get('[data-testid="import-btn"]').trigger('click')
    await flushPromises()
    const before = w.html()
    const scans = m.scanSource.mock.calls.length
    p.pickSource.mockResolvedValue([])
    await w.get('[data-testid="pick-files"]').trigger('click')
    await flushPromises()
    expect(w.html()).toBe(before)
    expect(checkedPrefixes(w)).toEqual(['甲', '乙'])
    expect((w.get('[data-testid="category-select"]').element as HTMLSelectElement).value).toBe('2')
    expect(m.scanSource).toHaveBeenCalledTimes(scans)
  })

  it('記住的位置:一個路徑記它,多個記資料夾;下次從那裡開始', async () => {
    const w = await mountView(scanOf([group('甲')]))
    await read(w, 'D:\\錄音\\會議\\甲.audio.mp3')
    expect(localStorage.getItem('pkb.lastSourcePath')).toBe('D:\\錄音\\會議\\甲.audio.mp3')
    await read(w, 'D:\\錄音\\會議\\甲.audio.mp3', 'D:\\錄音\\會議\\甲.polished.txt')
    expect(localStorage.getItem('pkb.lastSourcePath')).toBe('D:\\錄音\\會議')
    expect(localStorage.getItem('pkb.lastDocumentPath')).toBeNull()
    await read(w)
    expect(p.pickSource.mock.calls.at(-1)?.slice(0, 3)).toEqual(['recordings', 'folder', 'D:\\錄音\\會議'])
  })

  it('匯入後以清單的資料夾重新讀取', async () => {
    const w = await mountView(scanOf([group('甲')], ['甲']))
    await read(w, 'D:\\錄音\\會議\\甲.audio.mp3')
    await w.get('[data-testid="category-select"]').setValue('1')
    m.importGroups.mockResolvedValue([])
    await w.get('[data-testid="import-btn"]').trigger('click')
    await flushPromises()
    expect(m.scanSource.mock.calls.at(-1)).toEqual([['D:\\錄音\\會議']])
  })

  it('開不了視窗 → 改用輸入框', async () => {
    const w = await mountView()
    p.pickSource.mockRejectedValue(new HttpError('選擇視窗打不開,請改用輸入路徑', 500))
    await w.get('[data-testid="pick-files"]').trigger('click')
    await flushPromises()
    expect(w.find('[data-testid="path-input"]').exists()).toBe(true)
  })

  it('資料夾裡沒有錄音', async () => {
    const w = await mountView(scanOf([]))
    expect(w.find('[data-testid="empty-note"]').exists()).toBe(false)
    await read(w)
    expect(w.get('[data-testid="empty-note"]').text()).toBe('這個資料夾裡沒有錄音(不含子資料夾)')
  })
})

describe('ImportView 等待選檔與匯入、更新互斥', () => {
  const disabled = (w: Awaited<ReturnType<typeof mountView>>, id: string) =>
    w.get(`[data-testid="${id}"]`).attributes('disabled') !== undefined

  async function listed() {
    const w = await mountView(
      scanOf([group('甲'), group('乙', { status: 'source_updated', item_id: 9 })], ['甲']),
    )
    await read(w)
    await w.get('[data-testid="category-select"]').setValue('1')
    return w
  }

  it('等待選檔期間停用匯入與更新,關掉視窗後恢復', async () => {
    const w = await listed()
    expect([disabled(w, 'import-btn'), disabled(w, 'group-update')]).toEqual([false, false])
    let finish: (paths: string[]) => void = () => undefined
    p.pickSource.mockReturnValue(new Promise((r) => (finish = r)))
    await w.get('[data-testid="pick-files"]').trigger('click')
    expect([disabled(w, 'import-btn'), disabled(w, 'group-update')]).toEqual([true, true])
    await w.get('[data-testid="import-btn"]').trigger('click')
    expect(m.importGroups).not.toHaveBeenCalled()
    finish([])
    await flushPromises()
    expect([disabled(w, 'import-btn'), disabled(w, 'group-update')]).toEqual([false, false])
  })

  it('匯入進行中不能開選擇視窗', async () => {
    const w = await listed()
    m.importGroups.mockReturnValue(new Promise(() => {}))
    await w.get('[data-testid="import-btn"]').trigger('click')
    expect([disabled(w, 'pick-files'), disabled(w, 'pick-folder')]).toEqual([true, true])
  })

  it('更新的確認與進行中都不能開選擇視窗,做完恢復', async () => {
    const w = await listed()
    const picks = () => [disabled(w, 'pick-files'), disabled(w, 'pick-folder')]
    await w.get('[data-testid="group-update"]').trigger('click')
    expect(picks()).toEqual([true, true])
    let updated: (v: never) => void = () => undefined
    m.updateItemFromSource.mockReturnValue(new Promise((r) => (updated = r)))
    await w.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(picks()).toEqual([true, true])
    updated({} as never)
    await flushPromises()
    expect(picks()).toEqual([false, false])
  })

  it('輸入框模式:匯入進行中「讀取」停用,按 Enter 也不讀取', async () => {
    noPicker()
    const w = await mountView(scanOf([group('甲')], ['甲']))
    const submit = async (path: string) => {
      await w.get('[data-testid="path-input"]').setValue(path)
      await w.get('form').trigger('submit')
      await flushPromises()
    }
    await submit('D:\\錄音')
    await w.get('[data-testid="category-select"]').setValue('1')
    m.importGroups.mockReturnValue(new Promise(() => {}))
    await w.get('[data-testid="import-btn"]').trigger('click')
    expect(disabled(w, 'read-btn')).toBe(true)
    await submit('D:\\別的')
    expect(m.scanSource).toHaveBeenCalledTimes(1)
  })
})

describe('ImportView 讀取清單期間互斥', () => {
  const disabled = (w: Awaited<ReturnType<typeof mountView>>, id: string) =>
    w.get(`[data-testid="${id}"]`).attributes('disabled') !== undefined
  const listScan = () =>
    scanOf([group('甲'), group('乙', { status: 'source_updated', item_id: 9 })], ['甲'])
  const all = (w: Awaited<ReturnType<typeof mountView>>) =>
    ['import-btn', 'group-update', 'pick-files', 'pick-folder'].map((id) => disabled(w, id))

  function pendingScan() {
    let ok: (v: ScanResult) => void = () => undefined
    let fail: (e: Error) => void = () => undefined
    m.scanSource.mockReturnValueOnce(
      new Promise((resolve, reject) => {
        ok = resolve
        fail = reject
      }),
    )
    return { ok: (v: ScanResult) => ok(v), fail: () => fail(new Error('找不到路徑:D:\\壞')) }
  }

  async function listed() {
    const w = await mountView(listScan())
    await read(w)
    await w.get('[data-testid="category-select"]').setValue('1')
    return w
  }

  it('選檔後讀取中:匯入、更新、選檔停用;成功後恢復', async () => {
    const w = await listed()
    expect(all(w)).toEqual([false, false, false, false])
    const scan = pendingScan()
    await read(w, 'D:\\新')
    expect(all(w)).toEqual([true, true, true, true])
    scan.ok(listScan())
    await flushPromises()
    expect(all(w)).toEqual([false, false, false, false])
  })

  it('讀取失敗後選檔恢復', async () => {
    const w = await listed()
    const scan = pendingScan()
    await read(w, 'D:\\壞')
    expect([disabled(w, 'pick-files'), disabled(w, 'pick-folder')]).toEqual([true, true])
    scan.fail()
    await flushPromises()
    expect([disabled(w, 'pick-files'), disabled(w, 'pick-folder')]).toEqual([false, false])
  })

  it.each(['成功', '失敗'])('輸入框「讀取」:讀取中停用、不重複送出;%s後恢復', async (outcome) => {
    noPicker()
    const w = await mountView()
    const submit = async (path: string) => {
      await w.get('[data-testid="path-input"]').setValue(path)
      await w.get('form').trigger('submit')
      await flushPromises()
    }
    const scan = pendingScan()
    await submit('D:\\錄音')
    expect(disabled(w, 'read-btn')).toBe(true)
    await submit('D:\\別的')
    expect(m.scanSource).toHaveBeenCalledTimes(1)
    if (outcome === '成功') scan.ok(listScan())
    else scan.fail()
    await flushPromises()
    expect(disabled(w, 'read-btn')).toBe(false)
  })

  it('匯入中更新停用;更新中匯入停用', async () => {
    const w = await listed()
    m.importGroups.mockReturnValueOnce(new Promise(() => {}))
    await w.get('[data-testid="import-btn"]').trigger('click')
    expect(disabled(w, 'group-update')).toBe(true)

    const other = await listed()
    await other.get('[data-testid="group-update"]').trigger('click')
    m.updateItemFromSource.mockReturnValue(new Promise(() => {}))
    await other.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(disabled(other, 'import-btn')).toBe(true)
  })
})
