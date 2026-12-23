import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../../src/services/api', () => ({ listItems: vi.fn() }))

import * as api from '../../src/services/api'
import type { Item } from '../../src/services/api'
import PdfPicker from '../../src/components/PdfPicker.vue'

const listItems = vi.mocked(api.listItems)

function item(id: number, title: string, category_id: number, over: Partial<Item> = {}): Item {
  return {
    id,
    kind: 'document',
    doc_type: 'pdf',
    category_id,
    title,
    recorded_at: null,
    duration_s: null,
    timed: false,
    source_changed: false,
    edited_pages: 0,
    ...over,
  }
}

const items = [
  item(1, '甲', 1),
  item(2, '乙', 1),
  item(3, '文件', 1, { doc_type: 'docx' }),
  item(4, '丙', 2),
  item(5, '錄音', 1, { kind: 'recording', doc_type: null }),
]

async function render(over: Record<string, unknown> = {}) {
  const w = mount(PdfPicker, {
    props: {
      categoryId: 1,
      categories: [
        { id: 1, name: '課程', item_count: 3, has_graph: false },
        { id: 2, name: '別類', item_count: 1, has_graph: false },
      ],
      excluded: [] as number[],
      busy: false,
      error: '',
      ...over,
    },
  })
  await flushPromises()
  return w
}
type Wrapper = Awaited<ReturnType<typeof render>>
const titles = (w: Wrapper) => w.findAll('li').map((l) => l.text())
const okDisabled = (w: Wrapper) =>
  w.get('[data-testid="picker-ok"]').attributes('disabled') !== undefined

beforeEach(() => {
  listItems.mockReset()
  listItems.mockResolvedValue(items)
})

describe('PdfPicker', () => {
  it('預設只列同分類的 PDF;改看全部列出三份', async () => {
    const w = await render()
    expect(titles(w)).toEqual(['甲', '乙'])
    await w.get('[data-testid="picker-category"]').setValue('')
    expect(titles(w)).toEqual(['甲', '乙', '丙'])
  })

  it('已連結的不列', async () => {
    const w = await render({ excluded: [1] })
    expect(titles(w)).toEqual(['乙'])
  })

  it('沒有勾選時「連結」停用;依勾選先後送出', async () => {
    const w = await render()
    expect(okDisabled(w)).toBe(true)
    await w.get('[data-testid="picker-2"]').setValue(true)
    await w.get('[data-testid="picker-1"]').setValue(true)
    expect(okDisabled(w)).toBe(false)
    await w.get('[data-testid="picker-ok"]').trigger('click')
    expect(w.emitted('confirm')).toEqual([[[2, 1]]])
  })

  it('取消勾選後不在清單內', async () => {
    const w = await render()
    await w.get('[data-testid="picker-2"]').setValue(true)
    await w.get('[data-testid="picker-1"]').setValue(true)
    await w.get('[data-testid="picker-2"]').setValue(false)
    await w.get('[data-testid="picker-ok"]').trigger('click')
    expect(w.emitted('confirm')).toEqual([[[1]]])
  })

  it('空清單顯示「沒有 PDF」;有清單時沒有', async () => {
    const full = await render()
    expect(full.find('[data-testid="picker-empty"]').exists()).toBe(false)
    const empty = await render({ excluded: [1, 2] })
    expect(empty.get('[data-testid="picker-empty"]').text()).toBe('沒有 PDF')
  })

  it('連結中停用;取消送 cancel', async () => {
    const w = await render()
    await w.get('[data-testid="picker-1"]').setValue(true)
    await w.setProps({ busy: true })
    expect(okDisabled(w)).toBe(true)
    await w.get('[data-testid="picker-cancel"]').trigger('click')
    expect(w.emitted('cancel')).toHaveLength(1)
  })

  it('清單讀取失敗與連結失敗都顯示原因,不顯示「沒有 PDF」', async () => {
    listItems.mockRejectedValue(new Error('讀不到清單'))
    const w = await render()
    expect(w.get('[data-testid="picker-error"]').text()).toBe('讀不到清單')
    expect(w.find('[data-testid="picker-empty"]').exists()).toBe(false)
    await w.setProps({ error: 'PDF 無法讀取' })
    expect(w.get('[data-testid="picker-error"]').text()).toBe('PDF 無法讀取')
  })
})
