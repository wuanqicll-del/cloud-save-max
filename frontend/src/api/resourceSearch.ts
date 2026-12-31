import { http } from '@/api/http'
import { readTaskEvents } from '@/api/tasks'
import type { ResourceSearchSourceItem, ResourceSearchSourceKey, ResourceSearchSourceListResponse, TaskSuggestionResponse } from '@/types/resourceSearch'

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
  await readTaskEvents(data, onBatch)
}

export async function fetchShareAuthor(shareurl: string) {
  const { data } = await http.get<{ author_name: string }>('/resource-search/share-author', { params: { shareurl }, timeout: 15000 })
  return data.author_name || ''
}
