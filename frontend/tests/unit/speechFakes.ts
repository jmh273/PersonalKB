// 語音輸入測試共用的 fake 環境(不依賴 jsdom 有這些 API)。
import { vi } from 'vitest'
import type {
  RecognitionLike,
  RecorderLike,
  SpeechEnv,
  StreamLike,
  TrackLike,
} from '../../src/composables/useSpeechInput'

export class FakeRecognition implements RecognitionLike {
  static last: FakeRecognition | null = null
  lang = ''
  continuous = false
  interimResults = false
  onresult: RecognitionLike['onresult'] = null
  onerror: RecognitionLike['onerror'] = null
  onend: RecognitionLike['onend'] = null
  started = false
  stopped = false
  aborted = false
  constructor() {
    FakeRecognition.last = this
  }
  start(): void {
    this.started = true
  }
  stop(): void {
    this.stopped = true
    this.onend?.()
  }
  abort(): void {
    this.aborted = true
  }
  emit(results: { isFinal: boolean; text: string }[]): void {
    this.onresult?.({
      results: results.map((r) => Object.assign([{ transcript: r.text }], { isFinal: r.isFinal })) as never,
    })
  }
}

export class FakeRecorder implements RecorderLike {
  static last: FakeRecorder | null = null
  mimeType = 'audio/webm'
  ondataavailable: RecorderLike['ondataavailable'] = null
  onstop: RecorderLike['onstop'] = null
  started = false
  constructor() {
    FakeRecorder.last = this
  }
  start(): void {
    this.started = true
  }
  stop(): void {
    this.ondataavailable?.({ data: new Blob([new Uint8Array([1, 2, 3])], { type: 'audio/webm' }) })
    this.onstop?.()
  }
}

export interface FakeEnvResult {
  env: SpeechEnv
  track: TrackLike & { stop: ReturnType<typeof vi.fn> }
  transcribe: ReturnType<typeof vi.fn>
  getKeyState: ReturnType<typeof vi.fn>
  getUserMedia: ReturnType<typeof vi.fn>
}

export function fakeEnv(over: Partial<SpeechEnv> = {}): FakeEnvResult {
  const track = { stop: vi.fn() }
  const stream: StreamLike = { getTracks: () => [track] }
  const transcribe = vi.fn(async (_wav: Blob) => ({ text: '預算' }))
  const getKeyState = vi.fn(async () => 'set' as const)
  const getUserMedia = vi.fn(async () => stream)
  const buffer = { duration: 1, getChannelData: () => new Float32Array([0, 0.5, -0.5]) }
  const env: SpeechEnv = {
    isSecureContext: true,
    SpeechRecognition: null,
    MediaRecorder: FakeRecorder,
    getUserMedia,
    createAudioContext: () => ({ decodeAudioData: async () => buffer }),
    createOfflineContext: () => ({
      destination: {},
      createBufferSource: () => ({ buffer: null, connect: () => {}, start: () => {} }),
      startRendering: async () => buffer,
    }),
    getKeyState,
    transcribe,
    ...over,
  }
  return { env, track, transcribe, getKeyState, getUserMedia }
}
