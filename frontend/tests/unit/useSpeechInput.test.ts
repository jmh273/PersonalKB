import { flushPromises } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h } from 'vue'
import { mount } from '@vue/test-utils'
import { useSpeechInput, type SpeechInput } from '../../src/composables/useSpeechInput'
import { FakeRecognition, FakeRecorder, fakeEnv } from './speechFakes'

beforeEach(() => {
  FakeRecognition.last = null
  FakeRecorder.last = null
})
afterEach(() => {
  vi.useRealTimers()
})

// jsdom 的 Blob 沒有 arrayBuffer,實作走 FileReader(巨集任務);等它跑完
const settle = () => new Promise((r) => setTimeout(r, 30))

async function setup(over: Parameters<typeof fakeEnv>[0] = {}) {
  const fake = fakeEnv(over)
  const texts: [string, boolean][] = []
  const speech = useSpeechInput(fake.env, (t, f) => texts.push([t, f]))
  await speech.ready
  return { ...fake, speech, texts }
}

describe('可用性判定', () => {
  it('非安全來源 → unavailable 且原因字面值', async () => {
    const { speech } = await setup({ isSecureContext: false, SpeechRecognition: FakeRecognition })
    expect(speech.state.value).toBe('unavailable')
    expect(speech.reason.value).toBe('語音輸入需要以本機網址(localhost)或 https 開啟')
  })

  it('有辨識 → 可用,不讀金鑰', async () => {
    const { speech, getKeyState } = await setup({ SpeechRecognition: FakeRecognition })
    expect(speech.state.value).toBe('idle')
    expect(getKeyState).not.toHaveBeenCalled()
  })

  it('沒辨識且金鑰 unset → unavailable,原因含「設定頁」並需要連結', async () => {
    const fake = fakeEnv()
    fake.getKeyState.mockResolvedValue('unset')
    const speech = useSpeechInput(fake.env, () => {})
    await speech.ready
    expect(speech.state.value).toBe('unavailable')
    expect(speech.reason.value).toContain('設定頁')
    expect(speech.needsSettings.value).toBe(true)
  })

  it('沒辨識且金鑰 unreadable → unavailable,原因說金鑰無法解開', async () => {
    const fake = fakeEnv()
    fake.getKeyState.mockResolvedValue('unreadable')
    const speech = useSpeechInput(fake.env, () => {})
    await speech.ready
    expect(speech.state.value).toBe('unavailable')
    expect(speech.reason.value).toContain('無法解開')
  })

  it('getKeyState 拋錯 → 可用', async () => {
    const fake = fakeEnv()
    fake.getKeyState.mockRejectedValue(new Error('HTTP 500'))
    const speech = useSpeechInput(fake.env, () => {})
    await speech.ready
    expect(speech.state.value).toBe('idle')
  })

  it('都沒有 → unavailable「這個瀏覽器不支援語音輸入」', async () => {
    const { speech } = await setup({ MediaRecorder: null })
    expect(speech.state.value).toBe('unavailable')
    expect(speech.reason.value).toBe('這個瀏覽器不支援語音輸入')
  })
})

describe('瀏覽器辨識', () => {
  it('zh-TW、continuous、interim;暫定→定案依序送出,結束時 final=true', async () => {
    const { speech, texts } = await setup({ SpeechRecognition: FakeRecognition })
    speech.toggle()
    const rec = FakeRecognition.last!
    expect(rec.lang).toBe('zh-TW')
    expect(rec.continuous).toBe(true)
    expect(rec.interimResults).toBe(true)
    expect(speech.state.value).toBe('listening')
    rec.emit([{ isFinal: false, text: '預算' }])
    rec.emit([{ isFinal: true, text: '預算何時審查' }])
    speech.toggle() // 停止
    expect(texts).toEqual([
      ['預算', false],
      ['預算何時審查', false],
      ['預算何時審查', true],
    ])
    expect(speech.state.value).toBe('idle')
  })

  it.each([
    ['not-allowed', '麥克風權限被拒,請在瀏覽器網址列左側允許使用麥克風後再試'],
    ['no-speech', '沒有聽到可辨識的語音,請再試一次'],
    ['network', '連不上瀏覽器的語音辨識服務,請檢查網路'],
    ['audio-capture', '找不到麥克風'],
    ['service-not-allowed', '瀏覽器不允許使用語音辨識服務'],
    ['aborted', ''],
    ['bad-grammar', '語音辨識失敗(bad-grammar)'],
  ])('錯誤 %s → %s', async (code, expected) => {
    const { speech } = await setup({ SpeechRecognition: FakeRecognition })
    speech.toggle()
    FakeRecognition.last!.onerror?.({ error: code })
    expect(speech.reason.value).toBe(expected)
  })

  it('瀏覽器辨識失敗不自動改走 Gemini', async () => {
    const { speech, getUserMedia, transcribe } = await setup({ SpeechRecognition: FakeRecognition })
    speech.toggle()
    FakeRecognition.last!.onerror?.({ error: 'network' })
    FakeRecognition.last!.onend?.()
    expect(getUserMedia).not.toHaveBeenCalled()
    expect(transcribe).not.toHaveBeenCalled()
  })

  it('下一次按下時清掉原因', async () => {
    const { speech } = await setup({ SpeechRecognition: FakeRecognition })
    speech.toggle()
    FakeRecognition.last!.onerror?.({ error: 'network' })
    FakeRecognition.last!.onend?.()
    expect(speech.reason.value).not.toBe('')
    speech.toggle()
    expect(speech.reason.value).toBe('')
  })

  it('120 秒自動停止', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
    const { speech } = await setup({ SpeechRecognition: FakeRecognition })
    speech.toggle()
    vi.advanceTimersByTime(119_000)
    expect(FakeRecognition.last!.stopped).toBe(false)
    vi.advanceTimersByTime(1000)
    expect(FakeRecognition.last!.stopped).toBe(true)
  })
})

describe('Gemini 轉寫', () => {
  async function record(speech: SpeechInput) {
    speech.toggle()
    await flushPromises()
    expect(speech.state.value).toBe('recording')
    speech.toggle() // 停止
    await settle()
  }

  it('錄音 → transcribe 收到 audio/wav Blob → onText(text, true)', async () => {
    const { speech, texts, transcribe, track } = await setup()
    await record(speech)
    expect(transcribe).toHaveBeenCalledTimes(1)
    const wav = transcribe.mock.calls[0]![0] as Blob
    expect(wav.type).toBe('audio/wav')
    // 3 個樣本 → 44 + 6 位元組
    expect(wav.size).toBe(50)
    expect(texts).toEqual([['預算', true]])
    expect(track.stop).toHaveBeenCalled()
    expect(speech.state.value).toBe('idle')
  })

  it('轉寫中狀態為 transcribing', async () => {
    let finish: (v: { text: string }) => void = () => {}
    const fake = fakeEnv()
    fake.transcribe.mockReturnValue(new Promise((r) => (finish = r)))
    const speech = useSpeechInput(fake.env, () => {})
    await speech.ready
    await record(speech)
    expect(speech.state.value).toBe('transcribing')
    finish({ text: '預算' })
    await settle()
    expect(speech.state.value).toBe('idle')
  })

  it('空字串 → 沒有聽到可辨識的語音,不出字', async () => {
    const fake = fakeEnv()
    fake.transcribe.mockResolvedValue({ text: '' })
    const texts: string[] = []
    const speech = useSpeechInput(fake.env, (t) => texts.push(t))
    await speech.ready
    await record(speech)
    expect(speech.reason.value).toBe('沒有聽到可辨識的語音,請再試一次')
    expect(texts).toEqual([])
  })

  it('transcribe 拋錯 → 原因為該句', async () => {
    const fake = fakeEnv()
    fake.transcribe.mockRejectedValue(new Error('Gemini 額度或速率已達上限,請稍後再試。'))
    const speech = useSpeechInput(fake.env, () => {})
    await speech.ready
    await record(speech)
    expect(speech.reason.value).toBe('Gemini 額度或速率已達上限,請稍後再試。')
    expect(speech.state.value).toBe('idle')
  })

  it('getUserMedia 拋 NotAllowedError / NotFoundError → 對應原因', async () => {
    for (const [name, expected] of [
      ['NotAllowedError', '麥克風權限被拒,請在瀏覽器網址列左側允許使用麥克風後再試'],
      ['NotFoundError', '找不到麥克風'],
    ] as const) {
      const fake = fakeEnv()
      fake.getUserMedia.mockRejectedValue(Object.assign(new Error('x'), { name }))
      const speech = useSpeechInput(fake.env, () => {})
      await speech.ready
      speech.toggle()
      await flushPromises()
      expect(speech.reason.value).toBe(expected)
      expect(speech.state.value).toBe('idle')
    }
  })

  it('解碼失敗 → 無法處理這段錄音,且不呼叫 transcribe', async () => {
    const fake = fakeEnv({
      createAudioContext: () => ({
        decodeAudioData: async () => {
          throw new Error('decode')
        },
      }),
    })
    const speech = useSpeechInput(fake.env, () => {})
    await speech.ready
    await record(speech)
    expect(speech.reason.value).toBe('無法處理這段錄音,請再試一次')
    expect(fake.transcribe).not.toHaveBeenCalled()
  })

  it('錄音中 elapsed 隨秒數增加;120 秒自動停止並關閉軌道', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
    const { speech, track, transcribe } = await setup()
    speech.toggle()
    await flushPromises()
    expect(speech.state.value).toBe('recording')
    vi.advanceTimersByTime(12_000)
    expect(speech.elapsed.value).toBe(12)
    vi.advanceTimersByTime(108_000)
    expect(track.stop).toHaveBeenCalled()
    await settle()
    expect(transcribe).toHaveBeenCalledTimes(1)
  })

  it('卸載時軌道 stop 被呼叫,且不再轉寫', async () => {
    const fake = fakeEnv()
    let speech!: SpeechInput
    const Host = defineComponent({
      setup() {
        speech = useSpeechInput(fake.env, () => {})
        return () => h('div')
      },
    })
    const w = mount(Host)
    await speech.ready
    speech.toggle()
    await flushPromises()
    expect(speech.state.value).toBe('recording')
    w.unmount()
    expect(fake.track.stop).toHaveBeenCalled()
    await settle()
    expect(fake.transcribe).not.toHaveBeenCalled()
  })
})
