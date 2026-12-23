import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, ref } from 'vue'

vi.mock('../../src/services/pageLinks', () => ({ getPageLinks: vi.fn(), setPageOffset: vi.fn() }))

import * as service from '../../src/services/pageLinks'
import type { PageLinksRead } from '../../src/services/pageLinks'
import { usePageLinks, type PageLinks } from '../../src/composables/usePageLinks'
import { doc, links } from './pageLinksFakes'

const get = vi.mocked(service.getPageLinks)
// 一直在辨識中:不停就會每 2 秒再問一次
const busy = () => links({ documents: [doc({ recognizing: true })] })

function deferred() {
  let resolve!: (value: PageLinksRead) => void
  const promise = new Promise<PageLinksRead>((r) => (resolve = r))
  return { promise, resolve }
}

async function setup() {
  const id = ref(5)
  let api!: PageLinks
  const wrapper = mount(
    defineComponent({
      setup() {
        api = usePageLinks(() => id.value)
        void api.load()
        return () => h('div')
      },
    }),
  )
  await flushPromises()
  return { wrapper, id, api }
}

beforeEach(() => {
  vi.resetAllMocks()
  vi.useFakeTimers()
  get.mockResolvedValue(busy())
})
afterEach(() => vi.useRealTimers())

describe('usePageLinks 停止輪詢', () => {
  it('對照:還在頁上時每 2 秒重讀', async () => {
    await setup()
    await vi.advanceTimersByTimeAsync(4000)
    expect(get).toHaveBeenCalledTimes(3)
  })

  it('卸載後不再重讀', async () => {
    const { wrapper } = await setup()
    wrapper.unmount()
    await vi.advanceTimersByTimeAsync(10_000)
    expect(get).toHaveBeenCalledTimes(1)
  })

  it('讀取進行中卸載:回應到了也不再排下一次', async () => {
    const { wrapper } = await setup()
    const late = deferred()
    get.mockReturnValueOnce(late.promise)
    await vi.advanceTimersByTimeAsync(2000)
    wrapper.unmount()
    late.resolve(busy())
    await vi.advanceTimersByTimeAsync(10_000)
    expect(get).toHaveBeenCalledTimes(2)
  })

  it('換錄音後不再重讀,舊錄音的資料清掉', async () => {
    const { id, api } = await setup()
    id.value = 6
    await vi.advanceTimersByTimeAsync(10_000)
    expect(get).toHaveBeenCalledTimes(1)
    expect(api.links.value).toBeNull()
  })

  it('換錄音前發出的讀取與寫入,回應都丟掉', async () => {
    const { id, api } = await setup()
    const read = deferred()
    const written = deferred()
    get.mockReturnValueOnce(read.promise)
    void api.load()
    id.value = 6
    read.resolve(busy())
    await flushPromises()
    expect(api.links.value).toBeNull()
    id.value = 5
    const result = api.write(() => written.promise)
    id.value = 6
    written.resolve(busy())
    await expect(result).resolves.toBe('')
    expect(api.links.value).toBeNull()
  })
})
