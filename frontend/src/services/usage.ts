import { request } from './http'

export interface UsageGroup {
  key: string
  calls: number
  failures: number
  input_tokens: number
  output_tokens: number
  thinking_tokens: number
  cost_usd: number | null
  unknown_cost_calls: number
}

export interface Usage {
  by_purpose: UsageGroup[]
  by_model: UsageGroup[]
  total: UsageGroup
}

export function getUsage(): Promise<Usage> {
  return request<Usage>('/usage/')
}
