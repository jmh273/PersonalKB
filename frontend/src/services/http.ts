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

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(API + path, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  })
  if (!response.ok) {
    throw new Error(await errorMessage(response))
  }
  if (response.status === 204) {
    return undefined as T
  }
  return (await response.json()) as T
}

export function jsonBody(method: string, body: unknown): RequestInit {
  return { method, body: JSON.stringify(body) }
}

