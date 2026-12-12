import { request } from './http'

export interface TranscribeResult {
  text: string
  cost_usd: number | null
}

// 直接送 WAV 位元組(不走 multipart);以 Content-Type 覆蓋 http.ts 預設的 JSON 標頭。
export function transcribe(wav: Blob): Promise<TranscribeResult> {
  return request<TranscribeResult>('/speech/transcribe', {
    method: 'POST',
    headers: { 'Content-Type': 'audio/wav' },
    body: wav,
  })
}
