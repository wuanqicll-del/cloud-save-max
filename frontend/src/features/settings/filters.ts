import { http } from '@/api/http'

export type SharerFilterConfig = {
  preferred_sharers: string
  blocked_sharers: string
  validate_batch_size: number
  preview_cache_ttl_seconds: number
  transfer_preview_cache_minutes: number
}

export type SharerFilterUpdate = {
  preferred_sharers?: string | null
  blocked_sharers?: string | null
  validate_batch_size?: number | null
  preview_cache_ttl_seconds?: number | null
  transfer_preview_cache_minutes?: number | null
}

export async function fetchSharerFilterSettings() {
  const { data } = await http.get<SharerFilterConfig>('/system-settings/sharer-filter')
  return data
}

export async function updateSharerFilterSettings(payload: SharerFilterUpdate) {
  const { data } = await http.patch<SharerFilterConfig>('/system-settings/sharer-filter', payload)
  return data
}

export type FilterWordRule = { name: string; keywords: string }

export async function fetchFilterRules() {
  const { data } = await http.get<{ rules: FilterWordRule[] }>('/system-settings/filter-rules')
  return data.rules || []
}

export async function saveFilterRules(rules: FilterWordRule[]) {
  const { data } = await http.put<{ rules: FilterWordRule[] }>('/system-settings/filter-rules', { rules })
  return data.rules || []
}
