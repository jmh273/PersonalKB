// 各 service 共用的 fetch 薄層(services/ 內部使用)。
export const API = '/api/v1'

// 錯誤直接顯示後端給的原因(kb-library「錯誤直接說原因」):
// 非 2xx 時以回應的 detail 為訊息;本體不是 JSON 或沒有 detail 才退回 HTTP 狀態。
async function errorMessage(response: Response): Promise<string> {
  try {
    const body: unknown = await response.json()
    if (body && typeof body === 'object' && 'detail' in body) {
      const detail = (body as { detail: unknown }).detail
      if (typeof detail === 'string' && detail) return detail
    }
  } catch {
    // 本體不是 JSON
  }
  return `HTTP ${response.status}`
}

// 非 2xx:訊息同上,另帶狀態碼;連線本身失敗時丟的不是這個型別
export class HttpError extends Error {
  readonly status: number

  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

async function call(path: string, init?: RequestInit): Promise<Response> {
  const response = await fetch(API + path, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  })
  if (!response.ok) {
    throw new HttpError(await errorMessage(response), response.status)
  }
  return response
}

// 只要成功與否、不讀回應本體(本體可能是空的)
export async function send(path: string, init?: RequestInit): Promise<void> {
  await call(path, init)
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await call(path, init)
  if (response.status === 204) {
    return undefined as T
  }
  return (await response.json()) as T
}

export function jsonBody(method: string, body: unknown): RequestInit {
  return { method, body: JSON.stringify(body) }
}

