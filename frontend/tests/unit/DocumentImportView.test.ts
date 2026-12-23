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

import * as api from '../../src/services/api'
import * as docs from '../../src/services/documents'
import type { DocScanResult, DocSourceFile } from '../../src/services/documents'
import { createAppRouter } from '../../src/router'
import DocumentImportView from '../../src/views/DocumentImportView.vue'
import { useLibraryStore } from '../../src/stores/library'

const m = vi.mocked(api)
const d = vi.mocked(docs)

function file(name: string, over: Partial<DocSourceFile> = {}): DocSourceFile {
  return { name, doc_type: 'pdf', status: 'new', reason: null, item_id: null, ...over }
}

function scanOf(files: DocSourceFile[], preselect: string | null = null): DocScanResult {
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

async function read(wrapper: Awaited<ReturnType<typeof mountView>>, path = 'D:\\文件') {
  await wrapper.get('[data-testid="path-input"]').setValue(path)
  await wrapper.get('form').trigger('submit')
  await flushPromises()
}

const row = (w: Awaited<ReturnType<typeof mountView>>, name: string) =>
  w.get(`[data-testid="file-${name}"]`)

beforeEach(() => {
  vi.resetAllMocks()
  localStorage.clear()
  m.getItem.mockResolvedValue({ id: 9, edited_pages: 0 } as never)
})

describe('DocumentImportView 讀取', () => {
  it('路徑框預填 prefs 的文件路徑(不是錄音路徑)', async () => {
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
    const w = await mountView(
      scanOf([file('訪談.polished.txt', { doc_type: 'txt' })], '訪談.polished.txt'),
      '/import/documents?path=' + encodeURIComponent('D:\\x\\訪談.polished.txt'),
    )
    expect((w.get('[data-testid="path-input"]').element as HTMLInputElement).value).toBe(
      'D:\\x\\訪談.polished.txt',
    )
    expect(d.scanDocuments).toHaveBeenCalledTimes(1)
    expect(d.scanDocuments).toHaveBeenCalledWith('D:\\x\\訪談.polished.txt')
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
    const w = await mountView(scanOf([file('a.pdf'), file('b.pdf')], 'b.pdf'))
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
    const w = await mountView(scanOf([file('a.pdf')], 'a.pdf'))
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
      { name: 'a.pdf', item_id: 5, title: 'a', error: null, warning: '第 3、5 頁沒有文字,這幾頁不會被搜尋到' },
      { name: 'b.pdf', item_id: null, title: null, error: '這份 PDF 沒有文字(可能是掃描檔),目前不支援', warning: null },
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
    const w = await mountView(scanOf([file('a.pdf')], 'a.pdf'))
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
      '貼上檔案或資料夾路徑,支援 PDF、Word、TXT、Markdown',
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
    const w = await mountView(scanOf([file('a.pdf')], 'a.pdf'))
    await read(w)
    expect(w.find('[data-testid="new-category"]').exists()).toBe(false)
    expect(w.get('[data-testid="category-note"]').text()).toBe('要新增分類請到設定')
    expect(w.get('[data-testid="category-settings-link"]').attributes('href')).toBe(
      '/settings?tab=categories',
    )
  })

  it('沒有任何分類 → 匯入鈕停用,按了也不匯入、不建立分類,提示仍在', async () => {
    const w = await mountView(scanOf([file('a.pdf')], 'a.pdf'), '/import/documents', [])
    await read(w)
    expect(w.get('[data-testid="import-btn"]').attributes('disabled')).toBeDefined()
    await w.get('[data-testid="import-btn"]').trigger('click')
    await flushPromises()
    expect(d.importDocuments).not.toHaveBeenCalled()
    expect(m.createCategory).not.toHaveBeenCalled()
    expect(w.find('[data-testid="category-note"]').exists()).toBe(true)
  })

  it('對照組:有分類且已勾選 → 匯入鈕沒有停用', async () => {
    const w = await mountView(scanOf([file('a.pdf')], 'a.pdf'))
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
