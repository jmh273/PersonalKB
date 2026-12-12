import { getCurrentInstance, onBeforeUnmount, ref, type Ref } from 'vue'
import { getSettings } from '../services/settings'
import { transcribe as transcribeWav } from '../services/speech'
import { encodeWav } from '../utils/wav'

// 語音輸入(design D7):瀏覽器辨識優先,否則錄音 → 後端 Gemini 轉寫。
// 環境相依(window 上的 API)全由參數注入,測試以 fake 取代。

export const MAX_SECONDS = 120
const TARGET_RATE = 16000

export type SpeechState = 'unavailable' | 'idle' | 'listening' | 'recording' | 'transcribing'

export interface RecognitionEventLike {
  results: ArrayLike<{ isFinal: boolean; 0: { transcript: string }; length?: number }>
}
export interface RecognitionLike {
  lang: string
  continuous: boolean
  interimResults: boolean
  onresult: ((event: RecognitionEventLike) => void) | null
  onerror: ((event: { error: string }) => void) | null
  onend: (() => void) | null
  start(): void
  stop(): void
  abort(): void
}
export interface TrackLike {
  stop(): void
}
export interface StreamLike {
  getTracks(): TrackLike[]
}
export interface RecorderLike {
  mimeType: string
  ondataavailable: ((event: { data: Blob }) => void) | null
  onstop: (() => void) | null
  start(): void
  stop(): void
}
export interface AudioBufferLike {
  duration: number
  getChannelData(channel: number): Float32Array
}
export interface AudioContextLike {
  decodeAudioData(data: ArrayBuffer): Promise<AudioBufferLike>
  close?(): Promise<void> | void
}
export interface OfflineContextLike {
  destination: unknown
  createBufferSource(): { buffer: unknown; connect(node: unknown): void; start(): void }
  startRendering(): Promise<AudioBufferLike>
}

export interface SpeechEnv {
  isSecureContext: boolean
  SpeechRecognition: (new () => RecognitionLike) | null
  MediaRecorder: (new (stream: StreamLike) => RecorderLike) | null
  getUserMedia: ((constraints: { audio: boolean }) => Promise<StreamLike>) | null
  createAudioContext: () => AudioContextLike
  createOfflineContext: (length: number, sampleRate: number) => OfflineContextLike
  getKeyState: () => Promise<'unset' | 'set' | 'unreadable'>
  transcribe: (wav: Blob) => Promise<{ text: string }>
}

// 真實瀏覽器環境
export function defaultSpeechEnv(): SpeechEnv {
  const w = window as unknown as Record<string, unknown>
  const media = typeof navigator !== 'undefined' ? navigator.mediaDevices : undefined
  return {
    isSecureContext: window.isSecureContext,
    SpeechRecognition: (w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null) as
      | (new () => RecognitionLike)
      | null,
    MediaRecorder: (w.MediaRecorder ?? null) as (new (stream: StreamLike) => RecorderLike) | null,
    getUserMedia: media?.getUserMedia ? (c) => media.getUserMedia(c) : null,
    createAudioContext: () => new AudioContext() as unknown as AudioContextLike,
    createOfflineContext: (length, rate) =>
      new OfflineAudioContext(1, length, rate) as unknown as OfflineContextLike,
    getKeyState: async () => (await getSettings()).key.state,
    transcribe: transcribeWav,
  }
}

const MSG = {
  denied: '麥克風權限被拒,請在瀏覽器網址列左側允許使用麥克風後再試',
  serviceNotAllowed: '瀏覽器不允許使用語音辨識服務',
  noMic: '找不到麥克風',
  noSpeech: '沒有聽到可辨識的語音,請再試一次',
  network: '連不上瀏覽器的語音辨識服務,請檢查網路',
  processing: '無法處理這段錄音,請再試一次',
  insecure: '語音輸入需要以本機網址(localhost)或 https 開啟',
  noKey:
    '這個瀏覽器不支援語音辨識;要改用 Gemini 轉寫,請先到設定頁輸入金鑰',
  unreadableKey:
    '這個瀏覽器不支援語音辨識;要改用 Gemini 轉寫,但金鑰無法解開,請先到設定頁重新輸入金鑰',
  unsupported: '這個瀏覽器不支援語音輸入',
}

function recognitionReason(code: string): string {
  switch (code) {
    case 'not-allowed':
      return MSG.denied
    case 'service-not-allowed':
      return MSG.serviceNotAllowed
    case 'audio-capture':
      return MSG.noMic
    case 'no-speech':
      return MSG.noSpeech
    case 'network':
      return MSG.network
    case 'aborted':
      return ''
    default:
      return `語音辨識失敗(${code})`
  }
}

function mediaReason(e: unknown): string {
  const name = e instanceof Error || (e && typeof e === 'object' && 'name' in e) ? String((e as { name: unknown }).name) : ''
  if (name === 'NotAllowedError') return MSG.denied
  if (name === 'NotFoundError') return MSG.noMic
  return e instanceof Error && e.message ? e.message : MSG.processing
}

function readBlob(blob: Blob): Promise<ArrayBuffer> {
  if (typeof blob.arrayBuffer === 'function') return blob.arrayBuffer()
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(reader.result as ArrayBuffer)
    reader.onerror = () => reject(reader.error)
    reader.readAsArrayBuffer(blob)
  })
}

export interface SpeechInput {
  state: Ref<SpeechState>
  reason: Ref<string>
  elapsed: Ref<number>
  // 不可用的原因需要附設定頁連結(沒有金鑰或金鑰無法解開)
  needsSettings: Ref<boolean>
  ready: Promise<void>
  toggle: () => void
  dispose: () => void
}

// onText(text, final):text 是這次語音辨識出的文字(不含輸入框原文);final=true 表示這一段結束。
export function useSpeechInput(
  env: SpeechEnv,
  onText: (text: string, final: boolean) => void,
): SpeechInput {
  const state = ref<SpeechState>('unavailable')
  const reason = ref('')
  const elapsed = ref(0)
  const needsSettings = ref(false)

  let path: 'browser' | 'gemini' | null = null
  let recognition: RecognitionLike | null = null
  let recorder: RecorderLike | null = null
  let stream: StreamLike | null = null
  let chunks: Blob[] = []
  let timer: ReturnType<typeof setInterval> | null = null
  let disposed = false
  let finalText = ''

  function stopTimer(): void {
    if (timer) clearInterval(timer)
    timer = null
  }

  function startTimer(onLimit: () => void): void {
    elapsed.value = 0
    stopTimer()
    timer = setInterval(() => {
      elapsed.value += 1
      if (elapsed.value >= MAX_SECONDS) {
        stopTimer()
        onLimit()
      }
    }, 1000)
  }

  function releaseTracks(): void {
    stream?.getTracks().forEach((t) => t.stop())
    stream = null
  }

  async function init(): Promise<void> {
    if (!env.isSecureContext) {
      reason.value = MSG.insecure
      return
    }
    if (env.SpeechRecognition) {
      path = 'browser'
      state.value = 'idle'
      return
    }
    if (env.MediaRecorder && env.getUserMedia) {
      try {
        const key = await env.getKeyState()
        if (key === 'unset' || key === 'unreadable') {
          reason.value = key === 'unset' ? MSG.noKey : MSG.unreadableKey
          needsSettings.value = true
          return
        }
      } catch {
        // 讀設定失敗視為可用,真正送出時後端會再擋
      }
      path = 'gemini'
      state.value = 'idle'
      return
    }
    reason.value = MSG.unsupported
  }

  // ---- 瀏覽器辨識 ----
  function startBrowser(): void {
    const Ctor = env.SpeechRecognition!
    const rec = new Ctor()
    rec.lang = 'zh-TW'
    rec.continuous = true
    rec.interimResults = true
    finalText = ''
    rec.onresult = (event) => {
      let finalPart = ''
      let interim = ''
      for (let i = 0; i < event.results.length; i++) {
        const r = event.results[i]!
        if (r.isFinal) finalPart += r[0].transcript
        else interim += r[0].transcript
      }
      finalText = finalPart
      onText(finalPart + interim, false)
    }
    rec.onerror = (event) => {
      reason.value = recognitionReason(event.error)
    }
    rec.onend = () => {
      stopTimer()
      recognition = null
      if (state.value === 'listening') state.value = 'idle'
      if (!disposed) onText(finalText, true)
    }
    recognition = rec
    state.value = 'listening'
    startTimer(() => recognition?.stop())
    rec.start()
  }

  // ---- Gemini 轉寫 ----
  async function startGemini(): Promise<void> {
    try {
      stream = await env.getUserMedia!({ audio: true })
    } catch (e) {
      reason.value = mediaReason(e)
      return
    }
    if (disposed) {
      releaseTracks()
      return
    }
    try {
      const rec = new env.MediaRecorder!(stream)
      chunks = []
      rec.ondataavailable = (event) => {
        if (event.data) chunks.push(event.data)
      }
      rec.onstop = () => void finishRecording(rec)
      recorder = rec
      state.value = 'recording'
      startTimer(stopRecording)
      rec.start()
    } catch (e) {
      releaseTracks()
      reason.value = mediaReason(e)
    }
  }

  function stopRecording(): void {
    stopTimer()
    recorder?.stop()
    releaseTracks()
  }

  async function toMono16k(blob: Blob): Promise<Float32Array> {
    const ctx = env.createAudioContext()
    try {
      const decoded = await ctx.decodeAudioData(await readBlob(blob))
      const length = Math.max(1, Math.ceil(decoded.duration * TARGET_RATE))
      const offline = env.createOfflineContext(length, TARGET_RATE)
      const source = offline.createBufferSource()
      source.buffer = decoded
      source.connect(offline.destination)
      source.start()
      const rendered = await offline.startRendering()
      return rendered.getChannelData(0)
    } finally {
      void ctx.close?.()
    }
  }

  async function finishRecording(rec: RecorderLike): Promise<void> {
    recorder = null
    releaseTracks()
    if (disposed) return
    state.value = 'transcribing'
    try {
      const blob = new Blob(chunks, { type: rec.mimeType })
      let samples: Float32Array
      try {
        samples = await toMono16k(blob)
      } catch {
        reason.value = MSG.processing
        return
      }
      const wav = new Blob([encodeWav(samples, TARGET_RATE)], { type: 'audio/wav' })
      const result = await env.transcribe(wav)
      if (disposed) return
      if (!result.text.trim()) reason.value = MSG.noSpeech
      else onText(result.text, true)
    } catch (e) {
      reason.value = e instanceof Error ? e.message : String(e)
    } finally {
      if (!disposed) state.value = 'idle'
      chunks = []
    }
  }

  function toggle(): void {
    if (state.value === 'idle') {
      reason.value = ''
      if (path === 'browser') startBrowser()
      else if (path === 'gemini') void startGemini()
    } else if (state.value === 'listening') {
      recognition?.stop()
    } else if (state.value === 'recording') {
      stopRecording()
    }
  }

  // 離開頁面:停止辨識或錄音並關閉麥克風,不再出字
  function dispose(): void {
    disposed = true
    stopTimer()
    if (recognition) {
      recognition.onend = null
      recognition.onerror = null
      recognition.abort()
      recognition = null
    }
    if (recorder) {
      recorder.onstop = null
      recorder.stop()
      recorder = null
    }
    releaseTracks()
  }

  if (getCurrentInstance()) onBeforeUnmount(dispose)

  return { state, reason, elapsed, needsSettings, ready: init(), toggle, dispose }
}
