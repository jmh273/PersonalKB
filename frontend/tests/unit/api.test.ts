import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  createCategory,
  deleteCategory,
  deleteItem,
  importGroups,
  listCategories,
  listItems,
  moveItem,
  renameCategory,
  scanSource,
  updateItemFromSource,
} from '../../src/services/api'

type Call = [string, RequestInit]

function stubFetch(status: number, body: unknown, raw = false): ReturnType<typeof vi.fn> {
  const fn = vi.fn(async () => {
    if (status === 204) return new Response(null, { status })
    return new Response(raw ? (body as string) : JSON.stringify(body), { status })
  })
  vi.stubGlobal('fetch', fn)
  return fn
}

function lastCall(fn: ReturnType<typeof vi.fn>): Call {
  return fn.mock.calls[0] as unknown as Call
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('services/api 路徑與方法', () => {
  it('集合路徑結尾帶斜線', async () => {
    const f1 = stubFetch(200, [])
    await listCategories()
    expect(lastCall(f1)[0]).toBe('/api/v1/categories/')
    const f2 = stubFetch(200, [])
    await listItems()
    expect(lastCall(f2)[0]).toBe('/api/v1/items/')
    const f3 = stubFetch(200, [])
    await listItems(7)
    expect(lastCall(f3)[0]).toBe('/api/v1/items/?category_id=7')
    const f4 = stubFetch(201, { id: 1, name: 'a', item_count: 0 })
    await createCategory('a')
    expect(lastCall(f4)[0]).toBe('/api/v1/categories/')
  })

  it('createCategory 以 POST 送出 JSON', async () => {
    const f = stubFetch(201, { id: 1, name: '會議', item_count: 0 })
    await createCategory('會議')
    expect(lastCall(f)[1].method).toBe('POST')
    expect(lastCall(f)[1].body).toBe('{"name":"會議"}')
  })

  it('renameCategory 與 moveItem 以 PATCH', async () => {
    const f1 = stubFetch(200, { id: 3, name: 'x', item_count: 0 })
    await renameCategory(3, 'x')
    expect(lastCall(f1)[0]).toBe('/api/v1/categories/3')
    expect(lastCall(f1)[1].method).toBe('PATCH')
    expect(lastCall(f1)[1].body).toBe('{"name":"x"}')
    const f2 = stubFetch(200, {})
    await moveItem(5, 2)
    expect(lastCall(f2)[0]).toBe('/api/v1/items/5')
    expect(lastCall(f2)[1].method).toBe('PATCH')
    expect(lastCall(f2)[1].body).toBe('{"category_id":2}')
  })

  it('deleteCategory 與 deleteItem 以 DELETE,204 不拋錯', async () => {
    const f1 = stubFetch(204, null)
    await expect(deleteCategory(3)).resolves.toBeUndefined()
    expect(lastCall(f1)[0]).toBe('/api/v1/categories/3')
    expect(lastCall(f1)[1].method).toBe('DELETE')
    const f2 = stubFetch(204, null)
    await expect(deleteItem(9)).resolves.toBeUndefined()
    expect(lastCall(f2)[0]).toBe('/api/v1/items/9')
    expect(lastCall(f2)[1].method).toBe('DELETE')
  })

  it('updateItemFromSource 以 POST', async () => {
    const f = stubFetch(200, {})
    await updateItemFromSource(4)
    expect(lastCall(f)[0]).toBe('/api/v1/items/4/update-from-source')
    expect(lastCall(f)[1].method).toBe('POST')
  })

  it('scanSource 與 importGroups 以 POST 送契約欄位', async () => {
    const f1 = stubFetch(200, { source_dir: 'D:\\a', preselect: [], groups: [] })
    await scanSource(['D:\\a', 'D:\\b'])
    expect(lastCall(f1)[0]).toBe('/api/v1/imports/scan')
    expect(lastCall(f1)[1].method).toBe('POST')
    expect(lastCall(f1)[1].body).toBe('{"paths":["D:\\\\a","D:\\\\b"]}')
    const f2 = stubFetch(200, [])
    await importGroups('D:\\a', ['甲', '乙'], 2)
    expect(lastCall(f2)[0]).toBe('/api/v1/imports/')
    expect(lastCall(f2)[1].body).toBe(
      '{"source_dir":"D:\\\\a","prefixes":["甲","乙"],"category_id":2}',
    )
  })
})

describe('services/api 錯誤訊息', () => {
  it('409 帶 detail → 訊息等於該句,不含 HTTP 409', async () => {
    stubFetch(409, { detail: '分類資料夾裡還有其他檔案:筆記.docx' })
    const error = await deleteCategory(1).catch((e: Error) => e)
    expect((error as Error).message).toBe('分類資料夾裡還有其他檔案:筆記.docx')
    expect((error as Error).message).not.toContain('HTTP 409')
  })

  it('500 純文字 → 訊息含 HTTP 500', async () => {
    stubFetch(500, 'Internal Server Error', true)
    await expect(listItems()).rejects.toThrow('HTTP 500')
  })

  it('JSON 但沒有 detail → 退回 HTTP 狀態', async () => {
    stubFetch(500, { oops: 1 })
    await expect(listItems()).rejects.toThrow('HTTP 500')
  })

  it('2xx 時回傳解析後的內容(對照)', async () => {
    stubFetch(200, [{ id: 1, name: 'a', item_count: 0 }])
    await expect(listCategories()).resolves.toHaveLength(1)
  })
})
