import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import MicButton from '../../src/components/MicButton.vue'
import { useSpeechInput } from '../../src/composables/useSpeechInput'
import { FakeRecognition, fakeEnv } from './speechFakes'

const RouterLinkStub = { props: ['to'], template: '<a class="rl" :data-to="to"><slot /></a>' }

afterEach(() => vi.useRealTimers())

async function mountMic(over: Parameters<typeof fakeEnv>[0] = {}, props: { disabled?: boolean } = {}) {
  const fake = fakeEnv(over)
  const speech = useSpeechInput(fake.env, () => {})
  await speech.ready
  const w = mount(MicButton, {
    props: { speech, ...props },
    global: { stubs: { RouterLink: RouterLinkStub } },
  })
  return { w, speech, fake }
}

describe('MicButton', () => {
  it('錄音第 12 秒顯示「0:12 / 2:00」,按鈕字為「停止」', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
    const { w, speech } = await mountMic()
    await w.get('[data-testid="mic-button"]').trigger('click')
    await flushPromises()
    vi.advanceTimersByTime(12_000)
    await w.vm.$nextTick()
    expect(w.get('[data-testid="mic-status"]').text()).toBe('0:12 / 2:00')
    expect(w.get('[data-testid="mic-button"]').text()).toBe('停止')
    speech.dispose()
  })

  it('瀏覽器辨識聆聽中顯示「聆聽中…」與「停止」', async () => {
    const { w } = await mountMic({ SpeechRecognition: FakeRecognition })
    expect(w.get('[data-testid="mic-button"]').text()).toBe('語音輸入')
    await w.get('[data-testid="mic-button"]').trigger('click')
    expect(w.get('[data-testid="mic-status"]').text()).toBe('聆聽中…')
    expect(w.get('[data-testid="mic-button"]').text()).toBe('停止')
  })

  it('不可用:按鈕停用、原因顯示、沒有金鑰時有設定頁連結', async () => {
    const fake = fakeEnv()
    fake.getKeyState.mockResolvedValue('unset')
    const speech = useSpeechInput(fake.env, () => {})
    await speech.ready
    const w = mount(MicButton, { props: { speech }, global: { stubs: { RouterLink: RouterLinkStub } } })
    expect(w.get('[data-testid="mic-button"]').attributes('disabled')).toBeDefined()
    expect(w.get('[data-testid="mic-reason"]').text()).toContain('設定頁')
    expect(w.get('[data-testid="mic-settings-link"]').attributes('data-to')).toBe('/settings?tab=ai')
  })

  it('非安全來源:停用、原因、沒有設定頁連結', async () => {
    const { w } = await mountMic({ isSecureContext: false })
    expect(w.get('[data-testid="mic-button"]').attributes('disabled')).toBeDefined()
    expect(w.get('[data-testid="mic-reason"]').text()).toBe('語音輸入需要以本機網址(localhost)或 https 開啟')
    expect(w.find('[data-testid="mic-settings-link"]').exists()).toBe(false)
  })

  it('disabled prop → 按鈕停用', async () => {
    const { w } = await mountMic({ SpeechRecognition: FakeRecognition }, { disabled: true })
    expect(w.get('[data-testid="mic-button"]').attributes('disabled')).toBeDefined()
  })

  it('失敗原因顯示在按鈕旁', async () => {
    const { w } = await mountMic({ SpeechRecognition: FakeRecognition })
    await w.get('[data-testid="mic-button"]').trigger('click')
    FakeRecognition.last!.onerror?.({ error: 'not-allowed' })
    FakeRecognition.last!.onend?.()
    await w.vm.$nextTick()
    expect(w.get('[data-testid="mic-reason"]').text()).toContain('麥克風權限被拒')
  })
})
