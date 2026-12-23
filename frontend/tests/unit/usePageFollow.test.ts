import { afterEach, describe, expect, it, vi } from 'vitest'
import { effectScope, nextTick, shallowRef } from 'vue'
import { usePageFollow } from '../../src/composables/usePageFollow'
import type { PageLinksRead } from '../../src/services/pageLinks'
import { doc, docB, links, mark } from './pageLinksFakes'

const scopes: ReturnType<typeof effectScope>[] = []
afterEach(() => scopes.splice(0).forEach((s) => s.stop()))

// 31 頁(10s,甲 PDF 33)、34 頁(25s,甲 PDF 36)
const two = (): PageLinksRead =>
  links({
    marks: [
      mark(),
      mark({ id: 2, start_ms: 25_000, cue_index: 3, printed_page: 34, pdf_page: 36 }),
    ],
  })

async function setup(initial: PageLinksRead | null = two()) {
  const data = shallowRef<PageLinksRead | null>(initial)
  const clock = { ms: 0 }
  const scope = effectScope()
  scopes.push(scope)
  const follow = scope.run(() =>
    usePageFollow({
      links: () => data.value,
      getTimeMs: () => clock.ms,
      schedule: vi.fn(() => 1),
      cancel: vi.fn(),
    }),
  )!
  await nextTick()
  // 播放位置改變(拖曳、±5 秒、?t=、播放中的畫格都走同一條)
  async function at(ms: number) {
    clock.ms = ms
    follow.seeked()
    await nextTick()
  }
  async function reload(next: PageLinksRead) {
    data.value = next
    await nextTick()
  }
  return { follow, at, reload }
}

const A = (page: number) => ({ documentId: 7, page })
const B = (page: number) => ({ documentId: 9, page })

describe('usePageFollow 目標頁', () => {
  it('第一筆之前是主講義 PDF 第 1 頁;講到下一筆才換', async () => {
    const { follow, at } = await setup()
    expect(follow.shown.value).toEqual(A(1))
    await at(9_000)
    expect(follow.shown.value).toEqual(A(1))
    await at(10_000)
    expect(follow.shown.value).toEqual(A(33))
    await at(24_000)
    expect(follow.shown.value).toEqual(A(33))
    await at(25_000)
    expect(follow.shown.value).toEqual(A(36))
    await at(0)
    expect(follow.shown.value).toEqual(A(1))
  })

  it('容差 50 毫秒與目前句相同', async () => {
    const { follow, at } = await setup()
    await at(9_960)
    expect(follow.shown.value).toEqual(A(33))
  })

  it('同一時間多筆用最後一筆', async () => {
    const { follow, at } = await setup(
      links({ marks: [mark(), mark({ id: 2, printed_page: 40, pdf_page: 42 })] }),
    )
    await at(11_000)
    expect(follow.shown.value).toEqual(A(42))
  })

  it('超出範圍的略過:停在上一筆', async () => {
    const { follow, at } = await setup(
      links({
        marks: [mark(), mark({ id: 2, start_ms: 20_000, pdf_page: 87, out_of_range: true })],
      }),
    )
    await at(21_000)
    expect(follow.shown.value).toEqual(A(33))
  })

  it('下一筆屬於另一份 → 切過去', async () => {
    const { follow, at } = await setup(
      links({
        documents: [doc(), docB()],
        marks: [mark(), mark({ id: 2, start_ms: 20_000, document_id: 9, pdf_page: 28 })],
      }),
    )
    await at(21_000)
    expect(follow.shown.value).toEqual(B(28))
  })

  it('沒有連結 → 沒有畫面上的頁', async () => {
    const { follow } = await setup(links({ documents: [], marks: [] }))
    expect(follow.shown.value).toBeNull()
    expect(follow.showReturn.value).toBe(false)
  })
})

describe('usePageFollow 狀態機(design D9)', () => {
  it('目標改變,跟隨中 → 換成目標,仍跟隨', async () => {
    const { follow, at } = await setup()
    await at(11_000)
    expect(follow.shown.value).toEqual(A(33))
    expect(follow.following.value).toBe(true)
    expect(follow.showReturn.value).toBe(false)
  })

  it('目標改變,沒跟隨 → 畫面不變', async () => {
    const { follow, at } = await setup()
    await at(11_000)
    follow.turnTo(7, 34)
    expect(follow.showReturn.value).toBe(true)
    await at(26_000)
    // 先證明目標真的變了,「沒翻」才有意義
    expect(follow.target.value).toEqual(A(36))
    expect(follow.shown.value).toEqual(A(34))
    expect(follow.following.value).toBe(false)
  })

  it('沒跟隨時目標剛好等於畫面上的頁 → 恢復跟隨', async () => {
    const { follow, at } = await setup()
    await at(11_000)
    follow.turnTo(7, 36)
    await at(26_000)
    expect(follow.following.value).toBe(true)
  })

  it('翻到別頁停止跟隨;翻回目標頁恢復', async () => {
    const { follow, at } = await setup()
    await at(11_000)
    follow.turnTo(7, 34)
    expect(follow.following.value).toBe(false)
    expect(follow.byUser.value).toBe(true)
    follow.turnTo(7, 33)
    expect(follow.following.value).toBe(true)
    expect(follow.showReturn.value).toBe(false)
  })

  it('回到目前頁 → 目標,跟隨', async () => {
    const { follow, at } = await setup()
    await at(11_000)
    follow.turnTo(7, 50)
    await at(26_000)
    follow.returnToCurrent()
    expect(follow.shown.value).toEqual(A(36))
    expect(follow.following.value).toBe(true)
    expect(follow.byUser.value).toBe(false)
  })

  it('點句跳播 → 跳播後的目標,跟隨', async () => {
    const { follow, at } = await setup()
    await at(11_000)
    follow.turnTo(7, 50)
    await at(26_000)
    follow.cueSeek()
    expect(follow.shown.value).toEqual(A(36))
    expect(follow.following.value).toBe(true)
  })

  it('拖曳進度不恢復跟隨', async () => {
    const { follow, at } = await setup()
    await at(26_000)
    follow.turnTo(7, 50)
    await at(11_000)
    expect(follow.target.value).toEqual(A(33))
    expect(follow.shown.value).toEqual(A(50))
    expect(follow.following.value).toBe(false)
  })

  it('修正畫面:暫停不消耗事件;離開後回到目標並跟隨', async () => {
    const { follow, at } = await setup()
    await at(11_000)
    // 跟隨中進入:沒有暫停的話目標一改畫面就換
    follow.setEditing(true)
    await at(26_000)
    expect(follow.target.value).toEqual(A(36))
    expect(follow.shown.value).toEqual(A(33))
    follow.setEditing(false)
    expect(follow.shown.value).toEqual(A(36))
    expect(follow.following.value).toBe(true)
  })

  it('切換 PDF:回到該份最後看的頁,沒看過是第 1 頁', async () => {
    const { follow, at } = await setup(links({ documents: [doc(), docB()], marks: [mark()] }))
    await at(11_000)
    follow.selectDocument(9)
    expect(follow.shown.value).toEqual(B(1))
    expect(follow.showReturn.value).toBe(true)
    follow.turnTo(9, 12)
    follow.selectDocument(7)
    expect(follow.shown.value).toEqual(A(33))
    expect(follow.following.value).toBe(true)
    follow.selectDocument(9)
    expect(follow.shown.value).toEqual(B(12))
  })

  it('沒有可用頁次時不出現「回到目前頁」', async () => {
    const { follow } = await setup(links({ marks: [] }))
    follow.turnTo(7, 5)
    expect(follow.following.value).toBe(false)
    expect(follow.showReturn.value).toBe(false)
  })

  it('重新載入而索引沒變,目標跟著新的頁', async () => {
    const { follow, at, reload } = await setup()
    await at(11_000)
    await reload(links({ marks: [mark({ pdf_page: 35 })] }))
    expect(follow.shown.value).toEqual(A(35))
  })

  it('重新載入後多了目前時間之前的頁次 → 索引重算', async () => {
    const { follow, at, reload } = await setup(links({ marks: [] }))
    await at(11_000)
    await reload(two())
    expect(follow.shown.value).toEqual(A(33))
  })

  it('畫面上的那份被解除 → 回到目標;頁數變少 → 收進範圍', async () => {
    const { follow, at, reload } = await setup(links({ documents: [doc(), docB()], marks: [] }))
    await at(1_000)
    follow.turnTo(9, 40)
    await reload(links({ documents: [doc(), docB({ page_count: 20 })], marks: [] }))
    expect(follow.shown.value).toEqual(B(20))
    await reload(links({ marks: [] }))
    expect(follow.shown.value).toEqual(A(1))
    expect(follow.following.value).toBe(true)
  })

  it('下一筆頁次的頁(供預載)', async () => {
    const { follow, at } = await setup()
    expect(follow.upcoming.value).toEqual(A(33))
    await at(11_000)
    expect(follow.upcoming.value).toEqual(A(36))
    await at(26_000)
    expect(follow.upcoming.value).toBeNull()
  })
})
