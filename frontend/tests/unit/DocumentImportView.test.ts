import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory } from 'vue-router'

vi.mock('../../src/services/api', () => ({
  listCategories: vi.fn(),
  listItems: vi.fn(),
  createCategory: vi.fn(),
  updateItemFromSource: vi.fn(),
  getItem: vi.fn(),
  previewUpdate: vi.fn(),
}))
vi.mock('../../src/services/documents', () => ({
  scanDocuments: vi.fn(),
  importDocuments: vi.fn(),
}))
vi.mock('../../src/services/components', () => ({ listComponents: vi.fn() }))
vi.mock('../../src/services/sourcePicker', () => ({
  getPickerAvailability: vi.fn(),
  pickSource: vi.fn(),
}))

import * as api from '../../src/services/api'
import * as components from '../../src/services/components'
import type { ComponentInfo } from '../../src/services/components'
import { HttpError } from '../../src/services/http'
import * as picker from '../../src/services/sourcePicker'
import * as docs from '../../src/services/documents'
import type { DocScanResult, DocSourceFile } from '../../src/services/documents'
import { createAppRouter } from '../../src/router'
import DocumentImportView from '../../src/views/DocumentImportView.vue'
import { useLibraryStore } from '../../src/stores/library'

const m = vi.mocked(api)
const d = vi.mocked(docs)
const c = vi.mocked(components)
const p = vi.mocked(picker)

function file(name: string, over: Partial<DocSourceFile> = {}): DocSourceFile {
  return { name, doc_type: 'pdf', status: 'new', reason: null, item_id: null, ...over }
}

function scanOf(files: DocSourceFile[], preselect: string[] = []): DocScanResult {
  return { source_dir: 'D:\\文件', preselect, files }
}

async function mountView(
  scan?: DocScanResult,
  url = '/import/documents',
  categories = [
    { id: 1, name: '講義', item_count: 0, has_graph: false },
    { id: 2, name: '專案', item_count: 0, has_graph: false },
  ],
) {
  m.listCategories.mockResolvedValue(categories)
  m.listItems.mockResolvedValue([])
  if (scan) d.scanDocuments.mockResolvedValue(scan)
  const router = createAppRouter(createMemoryHistory())
  await router.push(url)
  await router.isReady()
  const wrapper = mount(DocumentImportView, { global: { plugins: [createPinia(), router] } })
  await flushPromises()
  return wrapper
}

async function read(wrapper: Awaited<ReturnType<typeof mountView>>, ...paths: string[]) {
  p.pickSource.mockResolvedValue(paths.length ? paths : ['D:\\文件'])
  await wrapper.get('[data-testid="pick-files"]').trigger('click')
  await flushPromises()
}

function noPicker(): void {
  p.getPickerAvailability.mockResolvedValue({ available: false, reason: 'remote' })
}

async function submitPath(wrapper: Awaited<ReturnType<typeof mountView>>, path: string) {
  await wrapper.get('[data-testid="path-input"]').setValue(path)
  await wrapper.get('form').trigger('submit')
  await flushPromises()
}

const row = (w: Awaited<ReturnType<typeof mountView>>, name: string) =>
  w.get(`[data-testid="file-${name}"]`)

beforeEach(() => {
  vi.resetAllMocks()
  localStorage.clear()
  p.getPickerAvailability.mockResolvedValue({ available: true, reason: null })
  c.listComponents.mockResolvedValue([])
  m.getItem.mockResolvedValue({ id: 9, edited_pages: 0 } as never)
})

describe('DocumentImportView 讀取', () => {
  it('路徑框預填 prefs 的文件路徑(不是錄音路徑)', async () => {
    noPicker()
    localStorage.setItem('pkb.lastSourcePath', 'E:\\錄音')
    localStorage.setItem('pkb.lastDocumentPath', 'E:\\文件')
    const w = await mountView()
    expect((w.get('[data-testid="path-input"]').element as HTMLInputElement).value).toBe('E:\\文件')
  })

  it('讀取成功才寫回 prefs;失敗不寫並顯示 detail 原句', async () => {
    const w = await mountView(scanOf([file('a.pdf')]))
    await read(w, 'D:\\新')
    expect(localStorage.getItem('pkb.lastDocumentPath')).toBe('D:\\新')
    expect(localStorage.getItem('pkb.lastSourcePath')).toBeNull()

    d.scanDocuments.mockRejectedValue(new Error('不支援 .doc;目前支援 PDF、.docx、.txt、.md'))
    await read(w, 'D:\\舊.doc')
    expect(localStorage.getItem('pkb.lastDocumentPath')).toBe('D:\\新')
    expect(w.get('[data-testid="error"]').text()).toBe('不支援 .doc;目前支援 PDF、.docx、.txt、.md')
    expect(w.find('[data-testid="file-a.pdf"]').exists()).toBe(false)
  })

  it('?path= 進來:路徑框為該值,自動讀取一次', async () => {
    noPicker()
    const w = await mountView(
      scanOf([file('訪談.polished.txt', { doc_type: 'txt' })], ['訪談.polished.txt']),
      '/import/documents?path=' + encodeURIComponent('D:\\x\\訪談.polished.txt'),
    )
    expect((w.get('[data-testid="path-input"]').element as HTMLInputElement).value).toBe(
      'D:\\x\\訪談.polished.txt',
    )
    expect(d.scanDocuments).toHaveBeenCalledTimes(1)
    expect(d.scanDocuments).toHaveBeenCalledWith(['D:\\x\\訪談.polished.txt'])
    const check = row(w, '訪談.polished.txt').get('[data-testid="file-check"]').element as HTMLInputElement
    expect(check.checked).toBe(true)
  })

  it('沒有 ?path= → 不自動讀取', async () => {
    await mountView(scanOf([]))
    expect(d.scanDocuments).not.toHaveBeenCalled()
  })
})

describe('DocumentImportView 檔案清單', () => {
  it('new 可勾且沒有狀態;imported「已匯入」停用;unavailable 顯示原因停用', async () => {
    const w = await mountView(
      scanOf([
        file('a.pdf'),
        file('b.pdf', { status: 'imported', item_id: 3 }),
        file('c.txt', { doc_type: 'txt', status: 'unavailable', reason: '這是未潤稿的逐字稿,不匯入' }),
      ]),
    )
    await read(w)
    const check = (n: string) => row(w, n).get('[data-testid="file-check"]')
    expect(check('a.pdf').attributes('disabled')).toBeUndefined()
    expect(check('b.pdf').attributes('disabled')).toBeDefined()
    expect(check('c.txt').attributes('disabled')).toBeDefined()
    expect(row(w, 'a.pdf').find('[data-testid="status"]').exists()).toBe(false)
    expect(row(w, 'b.pdf').get('[data-testid="status"]').text()).toBe('已匯入')
    expect(row(w, 'c.txt').get('[data-testid="status"]').text()).toBe('這是未潤稿的逐字稿,不匯入')
  })

  it('preselect 預先勾選那一檔,其他不勾', async () => {
    const w = await mountView(scanOf([file('a.pdf'), file('b.pdf')], ['b.pdf']))
    await read(w)
    const checked = (n: string) =>
      (row(w, n).get('[data-testid="file-check"]').element as HTMLInputElement).checked
    expect(checked('b.pdf')).toBe(true)
    expect(checked('a.pdf')).toBe(false)
  })

  it('source_updated:「來源已更新」+更新;取消不呼叫、確認呼叫後重新讀取', async () => {
    const w = await mountView(scanOf([file('a.pdf', { status: 'source_updated', item_id: 9 })]))
    await read(w)
    expect(row(w, 'a.pdf').get('[data-testid="status"]').text()).toBe('來源已更新')
    await w.get('[data-testid="file-update"]').trigger('click')
    await flushPromises()
    await w.get('[data-testid="confirm-cancel"]').trigger('click')
    await flushPromises()
    expect(m.updateItemFromSource).not.toHaveBeenCalled()

    m.updateItemFromSource.mockResolvedValue({} as never)
    d.scanDocuments.mockResolvedValue(scanOf([file('a.pdf', { status: 'imported', item_id: 9 })]))
    await w.get('[data-testid="file-update"]').trigger('click')
    await flushPromises()
    await w.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(m.updateItemFromSource).toHaveBeenCalledWith(9)
    expect(row(w, 'a.pdf').get('[data-testid="status"]').text()).toBe('已匯入')
  })
})

describe('DocumentImportView 匯入', () => {
  it('沒選分類按匯入 → 不呼叫 service 並提示選分類', async () => {
    const w = await mountView(scanOf([file('a.pdf')], ['a.pdf']))
    await read(w)
    await w.get('[data-testid="import-btn"]').trigger('click')
    await flushPromises()
    expect(d.importDocuments).not.toHaveBeenCalled()
    expect(w.get('[data-testid="hint"]').text()).toBe('請選擇分類')
  })

  it('以勾選的檔名與分類呼叫 importDocuments,逐檔顯示 error 與 warning', async () => {
    const w = await mountView(scanOf([file('a.pdf'), file('b.pdf'), file('c.md', { doc_type: 'md' })]))
    await read(w)
    for (const n of ['a.pdf', 'b.pdf']) {
      await row(w, n).get('[data-testid="file-check"]').setValue(true)
    }
    await w.get('[data-testid="category-select"]').setValue('1')
    d.importDocuments.mockResolvedValue([
      { name: 'a.pdf', item_id: 5, title: 'a', error: null, warning: '第 3、5 頁沒有文字,這幾頁不會被搜尋到', needs_recognition: null },
      { name: 'b.pdf', item_id: null, title: null, error: '這份 PDF 沒有文字(可能是掃描檔),目前不支援', warning: null, needs_recognition: null },
    ])
    await w.get('[data-testid="import-btn"]').trigger('click')
    await flushPromises()
    expect(d.importDocuments).toHaveBeenCalledWith('D:\\文件', ['a.pdf', 'b.pdf'], 1)
    expect(w.get('[data-testid="result-a.pdf"] [data-testid="result-warning"]').text()).toBe(
      '第 3、5 頁沒有文字,這幾頁不會被搜尋到',
    )
    expect(w.find('[data-testid="result-a.pdf"] [data-testid="result-error"]').exists()).toBe(false)
    expect(w.get('[data-testid="result-b.pdf"] [data-testid="result-error"]').text()).toBe(
      '這份 PDF 沒有文字(可能是掃描檔),目前不支援',
    )
    // warning=null 時沒有附註元素
    expect(w.find('[data-testid="result-b.pdf"] [data-testid="result-warning"]').exists()).toBe(false)
  })

  it('匯入進行中按鈕停用', async () => {
    const w = await mountView(scanOf([file('a.pdf')], ['a.pdf']))
    await read(w)
    await w.get('[data-testid="category-select"]').setValue('1')
    let release: (v: never[]) => void = () => undefined
    d.importDocuments.mockReturnValue(new Promise((r) => (release = r)))
    await w.get('[data-testid="import-btn"]').trigger('click')
    expect(w.get('[data-testid="import-btn"]').attributes('disabled')).toBeDefined()
    release([])
    await flushPromises()
  })
})

describe('DocumentImportView 頁首(app-shell)', () => {
  it('有麵包屑「資料 › 匯入文件」,「資料」連回 /', async () => {
    const wrapper = await mountView()
    expect(wrapper.find('[data-testid="breadcrumb"]').exists()).toBe(true)
    const link = wrapper.get('[data-testid="breadcrumb-library"]')
    expect(link.text()).toBe('資料')
    expect(link.attributes('href')).toBe('/')
    expect(wrapper.get('[data-testid="breadcrumb-current"]').text()).toBe('匯入文件')
  })

  it('一級標題「匯入文件」與說明句', async () => {
    const wrapper = await mountView()
    const title = wrapper.get('[data-testid="page-title"]')
    expect(title.element.tagName).toBe('H1')
    expect(title.text()).toBe('匯入文件')
    expect(wrapper.get('[data-testid="page-desc"]').text()).toBe(
      '選擇檔案或資料夾,支援 PDF、Word、TXT、Markdown',
    )
  })

  it('資料頁先選了分類 5 → 麵包屑「資料」回到 /?category=5', async () => {
    const pinia = createPinia()
    setActivePinia(pinia)
    useLibraryStore().currentCategoryId = 5
    const router = createAppRouter(createMemoryHistory())
    await router.push('/import/documents')
    await router.isReady()
    m.listCategories.mockResolvedValue([])
    m.listItems.mockResolvedValue([])
    const wrapper = mount(DocumentImportView, { global: { plugins: [pinia, router] } })
    await flushPromises()
    expect(wrapper.get('[data-testid="breadcrumb-library"]').attributes('href')).toBe('/?category=5')
  })
})

describe('DocumentImportView 只選既有分類(settings-tabs)', () => {
  it('沒有 new-category;提示「要新增分類請到設定」連到 /settings?tab=categories', async () => {
    const w = await mountView(scanOf([file('a.pdf')], ['a.pdf']))
    await read(w)
    expect(w.find('[data-testid="new-category"]').exists()).toBe(false)
    expect(w.get('[data-testid="category-note"]').text()).toBe('要新增分類請到設定')
    expect(w.get('[data-testid="category-settings-link"]').attributes('href')).toBe(
      '/settings?tab=categories',
    )
  })

  it('沒有任何分類 → 匯入鈕停用,按了也不匯入、不建立分類,提示仍在', async () => {
    const w = await mountView(scanOf([file('a.pdf')], ['a.pdf']), '/import/documents', [])
    await read(w)
    expect(w.get('[data-testid="import-btn"]').attributes('disabled')).toBeDefined()
    await w.get('[data-testid="import-btn"]').trigger('click')
    await flushPromises()
    expect(d.importDocuments).not.toHaveBeenCalled()
    expect(m.createCategory).not.toHaveBeenCalled()
    expect(w.find('[data-testid="category-note"]').exists()).toBe(true)
  })

  it('對照組:有分類且已勾選 → 匯入鈕沒有停用', async () => {
    const w = await mountView(scanOf([file('a.pdf')], ['a.pdf']))
    await read(w)
    expect(w.get('[data-testid="import-btn"]').attributes('disabled')).toBeUndefined()
  })
})

describe('DocumentImportView 更新前的預先檢查(pdf-ocr)', () => {
  async function ask() {
    const w = await mountView(scanOf([file('a.pdf', { status: 'source_updated', item_id: 9 })]))
    await read(w)
    await w.get('[data-testid="file-update"]').trigger('click')
    return w
  }

  it('edited_pages 為 0 → 不呼叫預先檢查', async () => {
    const w = await ask()
    await flushPromises()
    expect(m.getItem).toHaveBeenCalledWith(9)
    expect(m.previewUpdate).not.toHaveBeenCalled()
    expect(w.get('[data-testid="confirm-target"]').text()).toBe('a.pdf')
  })

  it('比對中按鈕停用;確認框列出會失去的頁,更新帶同一份清單', async () => {
    m.getItem.mockResolvedValue({ id: 9, edited_pages: 1 } as never)
    let release: (v: { lost_edited_pages: number[] }) => void = () => undefined
    m.previewUpdate.mockReturnValue(new Promise((r) => (release = r)))
    m.updateItemFromSource.mockResolvedValue({} as never)
    const w = await ask()
    await flushPromises()
    const button = w.get('[data-testid="file-update"]')
    expect(button.text()).toBe('比對中…')
    expect(button.attributes('disabled')).toBeDefined()
    release({ lost_edited_pages: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12] })
    await flushPromises()
    expect(w.get('[data-testid="confirm-target"]').text()).toBe(
      'a.pdf:第 1、2、3、4、5、6、7、8、9、10 等共 12 頁修正過的文字會清除',
    )
    await w.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(m.updateItemFromSource).toHaveBeenCalledWith(9, [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12])
  })
})

function checkedNames(w: Awaited<ReturnType<typeof mountView>>): string[] {
  return w
    .findAll('.files li')
    .filter((li) => (li.get('[data-testid="file-check"]').element as HTMLInputElement).checked)
    .map((li) => li.get('.name').text())
}

describe('DocumentImportView 選擇視窗', () => {
  it('選多個檔案:全部預先勾選,已匯入的不勾', async () => {
    const w = await mountView(
      scanOf(
        [file('a.pdf'), file('b.pdf', { status: 'imported', item_id: 3 }), file('c.txt', { doc_type: 'txt' }), file('d.md', { doc_type: 'md' })],
        ['a.pdf', 'b.pdf', 'c.txt'],
      ),
    )
    await read(w, 'D:\\文件\\a.pdf', 'D:\\文件\\b.pdf', 'D:\\文件\\c.txt')
    expect(d.scanDocuments).toHaveBeenCalledWith(['D:\\文件\\a.pdf', 'D:\\文件\\b.pdf', 'D:\\文件\\c.txt'])
    expect(checkedNames(w)).toEqual(['a.pdf', 'c.txt'])
    expect(w.get('[data-testid="source-dir"]').text()).toBe('D:\\文件')
  })

  it('取消:清單、勾選、分類與匯入結果都不變', async () => {
    const w = await mountView(scanOf([file('a.pdf'), file('b.pdf')], ['a.pdf']))
    await read(w)
    await row(w, 'b.pdf').get('[data-testid="file-check"]').setValue(true)
    await w.get('[data-testid="category-select"]').setValue('2')
    d.importDocuments.mockResolvedValue([
      { name: 'x', item_id: null, title: null, error: '失敗', warning: null, needs_recognition: null },
    ])
    await w.get('[data-testid="import-btn"]').trigger('click')
    await flushPromises()
    const before = w.html()
    const scans = d.scanDocuments.mock.calls.length
    p.pickSource.mockResolvedValue([])
    await w.get('[data-testid="pick-folder"]').trigger('click')
    await flushPromises()
    expect(w.html()).toBe(before)
    expect(checkedNames(w)).toEqual(['a.pdf', 'b.pdf'])
    expect((w.get('[data-testid="category-select"]').element as HTMLSelectElement).value).toBe('2')
    expect(d.scanDocuments).toHaveBeenCalledTimes(scans)
  })

  it('記住的位置:一個路徑記它,多個記資料夾;下次從那裡開始', async () => {
    const w = await mountView(scanOf([file('a.pdf')]))
    await read(w, 'D:\\文件\\a.pdf')
    expect(localStorage.getItem('pkb.lastDocumentPath')).toBe('D:\\文件\\a.pdf')
    await read(w, 'D:\\文件\\a.pdf', 'D:\\文件\\b.pdf')
    expect(localStorage.getItem('pkb.lastDocumentPath')).toBe('D:\\文件')
    await read(w)
    expect(p.pickSource.mock.calls.at(-1)?.slice(0, 3)).toEqual(['documents', 'files', 'D:\\文件'])
  })

  it('匯入與更新後以清單的資料夾重新讀取,不用當初選的檔', async () => {
    const w = await mountView(scanOf([file('a.pdf'), file('b.pdf', { status: 'source_updated', item_id: 9 })], ['a.pdf']))
    await read(w, 'D:\\文件\\a.pdf')
    await w.get('[data-testid="category-select"]').setValue('1')
    d.importDocuments.mockResolvedValue([])
    await w.get('[data-testid="import-btn"]').trigger('click')
    await flushPromises()
    expect(d.scanDocuments.mock.calls.at(-1)).toEqual([['D:\\文件']])
    d.scanDocuments.mockClear()
    m.updateItemFromSource.mockResolvedValue({} as never)
    await w.get('[data-testid="file-update"]').trigger('click')
    await flushPromises()
    await w.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(d.scanDocuments.mock.calls).toEqual([[['D:\\文件']]])
  })

  it('?path= 在選擇視窗可用時:直接讀取、不開視窗、沒有輸入框', async () => {
    const w = await mountView(
      scanOf([file('訪談.polished.txt', { doc_type: 'txt' })], ['訪談.polished.txt']),
      '/import/documents?path=' + encodeURIComponent('D:\\x\\訪談.polished.txt'),
    )
    expect(d.scanDocuments).toHaveBeenCalledWith(['D:\\x\\訪談.polished.txt'])
    expect(p.pickSource).not.toHaveBeenCalled()
    expect(w.find('[data-testid="path-input"]').exists()).toBe(false)
    expect(checkedNames(w)).toEqual(['訪談.polished.txt'])
  })

  it('?path= 不等可用性的答案就讀取', async () => {
    p.getPickerAvailability.mockReturnValue(new Promise(() => {}))
    await mountView(scanOf([file('a.pdf')]), '/import/documents?path=' + encodeURIComponent('D:\\x\\a.pdf'))
    expect(d.scanDocuments).toHaveBeenCalledWith(['D:\\x\\a.pdf'])
  })

  it('開不了視窗 → 輸入框填路徑仍可列出清單', async () => {
    const w = await mountView(scanOf([file('a.pdf')]))
    p.pickSource.mockRejectedValue(new HttpError('選擇視窗打不開,請改用輸入路徑', 500))
    await w.get('[data-testid="pick-files"]').trigger('click')
    await flushPromises()
    await submitPath(w, 'D:\\文件')
    expect(d.scanDocuments).toHaveBeenCalledWith(['D:\\文件'])
    expect(w.find('[data-testid="file-a.pdf"]').exists()).toBe(true)
  })

  it('資料夾裡沒有支援的檔案', async () => {
    const w = await mountView(scanOf([]))
    expect(w.find('[data-testid="empty-note"]').exists()).toBe(false)
    await read(w)
    expect(w.get('[data-testid="empty-note"]').text()).toBe('這個資料夾裡沒有可匯入的文件(不含子資料夾)')
    d.scanDocuments.mockResolvedValue(scanOf([file('a.pdf')]))
    await read(w)
    expect(w.find('[data-testid="empty-note"]').exists()).toBe(false)
  })
})

function ocrInfo(over: Partial<ComponentInfo> = {}): ComponentInfo {
  return {
    id: 'ocr',
    name: 'PDF 文字辨識',
    state: 'not_installed',
    installed_version: null,
    action: 'install',
    available: true,
    download_bytes: 93_323_264,
    reason: null,
    error: null,
    job: null,
    ...over,
  }
}

const NOT_INSTALLED =
  '掃描的 PDF 要安裝「PDF 文字辨識」元件(約 89 MB)才能搜尋與問答;可以先匯入,裝好後自動辨識。'

describe('DocumentImportView 匯入前的辨識說明', () => {
  it('有可匯入的 PDF、元件沒裝:說明與連結,匯入照常可用,沒有下載鈕', async () => {
    c.listComponents.mockResolvedValue([ocrInfo()])
    const w = await mountView(scanOf([file('a.pdf')], ['a.pdf']))
    expect(c.listComponents).not.toHaveBeenCalled()
    await read(w)
    const notice = w.get('[data-testid="ocr-notice"]')
    expect(notice.text()).toBe(`${NOT_INSTALLED} 前往安裝`)
    expect(w.get('[data-testid="ocr-notice-link"]').attributes('href')).toBe('/settings?tab=components')
    expect(w.get('[data-testid="import-btn"]').attributes('disabled')).toBeUndefined()
    expect(notice.element.previousElementSibling?.classList.contains('target')).toBe(true)
    expect(notice.find('button').exists()).toBe(false)
  })

  it('可更新的 PDF 也要說', async () => {
    c.listComponents.mockResolvedValue([ocrInfo()])
    const w = await mountView(scanOf([file('a.pdf', { status: 'source_updated', item_id: 9 })]))
    await read(w)
    expect(w.find('[data-testid="ocr-notice"]').exists()).toBe(true)
  })

  it.each<[string, DocSourceFile[], Partial<ComponentInfo>]>([
    ['沒有 PDF', [file('c.txt', { doc_type: 'txt' })], {}],
    ['PDF 都已匯入或不可匯入', [file('a.pdf', { status: 'imported' }), file('b.pdf', { status: 'unavailable' })], {}],
    ['元件可用', [file('a.pdf')], { state: 'installed', action: null }],
    ['正在下載', [file('a.pdf')], { job: { phase: 'downloading', done_bytes: 1, total_bytes: 2 } }],
  ])('%s → 不顯示', async (_name, files, over) => {
    c.listComponents.mockResolvedValue([ocrInfo(over)])
    const w = await mountView(scanOf(files))
    await read(w)
    expect(c.listComponents).toHaveBeenCalled()
    expect(w.find('[data-testid="ocr-notice"]').exists()).toBe(false)
  })

  it('每次讀取來源都重問:裝好之後說明消失', async () => {
    c.listComponents.mockResolvedValue([ocrInfo()])
    const w = await mountView(scanOf([file('a.pdf')]))
    await read(w)
    expect(w.find('[data-testid="ocr-notice"]').exists()).toBe(true)
    c.listComponents.mockResolvedValue([ocrInfo({ state: 'installed', action: null })])
    await read(w)
    expect(w.find('[data-testid="ocr-notice"]').exists()).toBe(false)
  })

  it('讀不到元件資訊:不顯示也不報錯', async () => {
    c.listComponents.mockRejectedValue(new Error('HTTP 500'))
    const w = await mountView(scanOf([file('a.pdf')]))
    await read(w)
    expect(w.find('[data-testid="ocr-notice"]').exists()).toBe(false)
    expect(w.find('[data-testid="error"]').exists()).toBe(false)
    expect(w.text()).not.toContain('HTTP 500')
  })
})

describe('DocumentImportView 匯入結果的辨識說明', () => {
  async function importResult(warning: string | null, recognition: boolean) {
    const w = await mountView(scanOf([file('a.pdf')], ['a.pdf']))
    await read(w)
    await w.get('[data-testid="category-select"]').setValue('1')
    d.importDocuments.mockResolvedValue([
      {
        name: 'a.pdf',
        item_id: 5,
        title: 'a',
        error: null,
        warning,
        needs_recognition: recognition
          ? { pages: [3, 5], whole: false, component: 'not_installed', action: 'install' }
          : null,
      },
    ])
    await w.get('[data-testid="import-btn"]').trigger('click')
    await flushPromises()
    return w
  }

  it('寫出頁次、下一步與連結;檔名調整的附註照舊', async () => {
    const w = await importResult('檔名已調整,原檔名為「a .pdf」', true)
    expect(w.get('[data-testid="result-recognition"]').text()).toBe(
      '已匯入。第 3、5 頁是掃描圖片或文字無法讀取,安裝元件後會自動辨識',
    )
    const link = w.get('[data-testid="result-recognition-link"]')
    expect([link.text(), link.attributes('href')]).toEqual(['前往安裝', '/settings?tab=components'])
    expect(w.get('[data-testid="result-warning"]').text()).toBe('檔名已調整,原檔名為「a .pdf」')
  })

  it.each([null, '需要辨識元件', '前往安裝'])('連結只看 needs_recognition,不看附註文字(%s)', async (warning) => {
    const withNeed = await importResult(warning, true)
    expect(withNeed.find('[data-testid="result-recognition-link"]').exists()).toBe(true)
    const without = await importResult(warning, false)
    expect(without.find('[data-testid="result-recognition-link"]').exists()).toBe(false)
    expect(without.find('[data-testid="result-recognition"]').exists()).toBe(false)
  })
})

describe('DocumentImportView 等待選檔與匯入、更新互斥', () => {
  const disabled = (w: Awaited<ReturnType<typeof mountView>>, id: string) =>
    w.get(`[data-testid="${id}"]`).attributes('disabled') !== undefined

  async function listed() {
    const w = await mountView(
      scanOf([file('a.pdf'), file('b.pdf', { status: 'source_updated', item_id: 9 })], ['a.pdf']),
    )
    await read(w)
    await w.get('[data-testid="category-select"]').setValue('1')
    return w
  }

  it('等待選檔期間停用匯入與更新,關掉視窗後恢復', async () => {
    const w = await listed()
    expect([disabled(w, 'import-btn'), disabled(w, 'file-update')]).toEqual([false, false])
    let finish: (paths: string[]) => void = () => undefined
    p.pickSource.mockReturnValue(new Promise((r) => (finish = r)))
    await w.get('[data-testid="pick-files"]').trigger('click')
    expect([disabled(w, 'import-btn'), disabled(w, 'file-update')]).toEqual([true, true])
    await w.get('[data-testid="import-btn"]').trigger('click')
    expect(d.importDocuments).not.toHaveBeenCalled()
    finish([])
    await flushPromises()
    expect([disabled(w, 'import-btn'), disabled(w, 'file-update')]).toEqual([false, false])
  })

  it('匯入進行中不能開選擇視窗', async () => {
    const w = await listed()
    d.importDocuments.mockReturnValue(new Promise(() => {}))
    await w.get('[data-testid="import-btn"]').trigger('click')
    expect([disabled(w, 'pick-files'), disabled(w, 'pick-folder')]).toEqual([true, true])
  })

  it('更新前的比對、確認與更新進行中都不能開選擇視窗,做完恢復', async () => {
    const w = await listed()
    const picks = () => [disabled(w, 'pick-files'), disabled(w, 'pick-folder')]
    let counted: (v: never) => void = () => undefined
    m.getItem.mockReturnValue(new Promise((r) => (counted = r)))
    await w.get('[data-testid="file-update"]').trigger('click')
    expect(picks()).toEqual([true, true])
    counted({ id: 9, edited_pages: 0 } as never)
    await flushPromises()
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
    const w = await mountView(scanOf([file('a.pdf')], ['a.pdf']))
    await submitPath(w, 'D:\\文件')
    await w.get('[data-testid="category-select"]').setValue('1')
    d.importDocuments.mockReturnValue(new Promise(() => {}))
    await w.get('[data-testid="import-btn"]').trigger('click')
    expect(disabled(w, 'read-btn')).toBe(true)
    await submitPath(w, 'D:\\別的')
    expect(d.scanDocuments).toHaveBeenCalledTimes(1)
  })
})

describe('DocumentImportView 讀取清單期間互斥', () => {
  const disabled = (w: Awaited<ReturnType<typeof mountView>>, id: string) =>
    w.get(`[data-testid="${id}"]`).attributes('disabled') !== undefined
  const listScan = () =>
    scanOf([file('a.pdf'), file('b.pdf', { status: 'source_updated', item_id: 9 })], ['a.pdf'])
  const all = (w: Awaited<ReturnType<typeof mountView>>) =>
    ['import-btn', 'file-update', 'pick-files', 'pick-folder'].map((id) => disabled(w, id))

  function pendingScan() {
    let ok: (v: DocScanResult) => void = () => undefined
    let fail: (e: Error) => void = () => undefined
    d.scanDocuments.mockReturnValueOnce(
      new Promise((resolve, reject) => {
        ok = resolve
        fail = reject
      }),
    )
    return { ok: (v: DocScanResult) => ok(v), fail: () => fail(new Error('找不到路徑:D:\\壞')) }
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
    const scan = pendingScan()
    await submitPath(w, 'D:\\文件')
    expect(disabled(w, 'read-btn')).toBe(true)
    await submitPath(w, 'D:\\別的')
    expect(d.scanDocuments).toHaveBeenCalledTimes(1)
    if (outcome === '成功') scan.ok(listScan())
    else scan.fail()
    await flushPromises()
    expect(disabled(w, 'read-btn')).toBe(false)
  })

  it.each(['成功', '失敗'])('?path= 自動讀取中停用選檔;%s後恢復', async (outcome) => {
    const scan = pendingScan()
    const w = await mountView(undefined, '/import/documents?path=' + encodeURIComponent('D:\\x\\a.pdf'))
    expect([disabled(w, 'pick-files'), disabled(w, 'pick-folder')]).toEqual([true, true])
    if (outcome === '成功') scan.ok(listScan())
    else scan.fail()
    await flushPromises()
    expect([disabled(w, 'pick-files'), disabled(w, 'pick-folder')]).toEqual([false, false])
  })

  it('?path= 在開始讀取之前(分類還沒回來)就停用選檔', async () => {
    m.listItems.mockResolvedValue([])
    m.listCategories.mockReturnValue(new Promise(() => {}))
    const router = createAppRouter(createMemoryHistory())
    await router.push('/import/documents?path=' + encodeURIComponent('D:\\x\\a.pdf'))
    await router.isReady()
    const w = mount(DocumentImportView, { global: { plugins: [createPinia(), router] } })
    await flushPromises()
    expect(d.scanDocuments).not.toHaveBeenCalled()
    expect([disabled(w, 'pick-files'), disabled(w, 'pick-folder')]).toEqual([true, true])
  })

  it('匯入中更新停用;更新中匯入停用', async () => {
    const w = await listed()
    d.importDocuments.mockReturnValueOnce(new Promise(() => {}))
    await w.get('[data-testid="import-btn"]').trigger('click')
    expect(disabled(w, 'file-update')).toBe(true)

    const other = await listed()
    await other.get('[data-testid="file-update"]').trigger('click')
    await flushPromises()
    m.updateItemFromSource.mockReturnValue(new Promise(() => {}))
    await other.get('[data-testid="confirm-ok"]').trigger('click')
    await flushPromises()
    expect(disabled(other, 'import-btn')).toBe(true)
  })
})
