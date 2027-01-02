import { http } from '@/api/http'
import { readSearchEvents } from './shares'

export type ResourceSearchSourceKey = 'cloudsaver' | 'pansou'

export type ResourceSearchSourceItem = {
  key: ResourceSearchSourceKey
  enabled: boolean
  recheck_delay_seconds?: number | null
  server?: string | null
  username?: string | null
  password?: string | null
  token?: string | null
}

export type ResourceSearchSourceListResponse = {
  sources: ResourceSearchSourceItem[]
}

export type TaskSuggestionItem = {
  taskname: string
  shareurl: string
  content?: string | null
  datetime?: string | null
  channel?: string | null
  source?: string | null
  verify?: boolean | null
  share_author_name?: string | null
  is_preferred_sharer?: boolean
  is_blocked_sharer?: boolean
}

export type SuggestionFilter = 'keyword' | 'account' | 'drive' | 'invalid' | 'include' | 'exclude' | 'date'

export type TaskSuggestionResponse = {
  success: boolean
  data: TaskSuggestionItem[]
  message?: string | null
  stats?: { total: number } & Partial<Record<SuggestionFilter, number>>
}

export async function fetchResourceSearchSources() {
  const { data } = await http.get<ResourceSearchSourceListResponse>('/resource-search/sources')
  return data
}

export async function patchResourceSearchSource(key: ResourceSearchSourceKey, payload: Partial<Omit<ResourceSearchSourceItem, 'key'>>) {
  const { data } = await http.patch<ResourceSearchSourceListResponse>(`/resource-search/sources/${encodeURIComponent(key)}`, payload)
  return data
}

export async function fetchTaskSuggestions(
  params: { q: string; drive_type: string | null; sf?: string; se?: string; df?: string; sfm?: string; sem?: string; show_blocked?: boolean },
  signal: AbortSignal,
  onBatch: (batch: TaskSuggestionResponse) => void,
) {
  const { data } = await http.get<ReadableStream<Uint8Array>>('/tasks/suggestions', {
    params: { ...params, d: 1, stream: true }, signal, timeout: 60000,
    adapter: 'fetch', responseType: 'stream', headers: { 'X-Silent-Toast': '1' },
  })
  await readSearchEvents(data, onBatch)
}
