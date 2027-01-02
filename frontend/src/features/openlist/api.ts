import { http } from '@/api/http'
import type { PathBrowseResponse } from '@/types/pathBrowse'

export type AggregateDefaults = {
  quark: string
  drive115: string
  transit: string
  library_source: string
  library_target: string
  delete_download: boolean
  delete_upload: boolean
  delete_library: boolean
}

export type OpenListConfig = {
  url?: string | null
  has_token: boolean
  aggregate_defaults: AggregateDefaults
}

export async function fetchOpenListConfig() {
  const { data } = await http.get<OpenListConfig>('/openlist/config')
  return data
}

export async function patchOpenListConfig(payload: {
  url?: string | null
  token?: string | null
  aggregate_defaults?: Partial<AggregateDefaults> | null
}) {
  const { data } = await http.patch<OpenListConfig>('/openlist/config', payload)
  return data
}

export async function browseOpenList(payload: { path: string; refresh?: boolean; max_items?: number }) {
  const { data } = await http.post<PathBrowseResponse>('/openlist/browse', payload)
  return data
}
