import { http } from '@/api/http'
import { useAuthStore } from '@/stores/auth'

export type SharePreviewItem = {
  fid: string
  fid_token?: string | null
  name: string
  name_re?: string | null
  is_dir: boolean
  updated_at?: any | null
  size?: number | null
  children_count?: number | null
  file_name?: string | null
  file_name_re?: string | null
  file_name_saved?: string | null
  skip_reason?: string | null
  filtered_by_size?: boolean | null
  filtered_by_keyword?: boolean | null
  filtered_by_filename_date?: boolean | null
  filtered_by_folder?: string | null
  rename_note?: string | null
  dir?: boolean | null
  include_items?: number | null
}

export type SharePreviewResponse = {
  drive_type: string
  suggested_account_name?: string | null
  pwd_id?: string | null
  pdir_fid?: string | null
  share_author_name?: string | null
  folder_filter_reason?: string | null
  items: SharePreviewItem[]
}

export async function previewShare(payload: {
  shareurl: string
  aggregate?: boolean
  primary_account_name?: string | null
  account_name?: string | null
  pdir_fid?: string | null
  max_items?: number
  taskname?: string
  pattern?: string | null
  replace?: string | null
  savepath?: string | null
  ignore_extension?: boolean | null
  min_size?: string | null
  filter_words?: string | null
  file_filter?: string | null
  file_filter_mode?: string | null
  file_min_date?: string | null
  filename_min_date?: string | null
  dir_min_date?: string | null
  folder_filter?: string | null
  folder_exclude?: string | null
  folder_filter_mode?: string | null
  folder_exclude_mode?: string | null
  folder_priority?: string | null
  folder_priority_mode?: string | null
  tmdb_id?: number | null
  tmdb_media_type?: string | null
  rename_mode?: string | null
  task_uid?: string | null
}) {
  const { data } = await http.post<SharePreviewResponse>('/tasks/share/preview', payload)
  return data
}

export interface ValidateStreamItem {
  shareurl: string
  ok: boolean
  verified: boolean
  share_author_name?: string | null
  message?: string | null
}

export async function readSearchEvents<T>(stream: ReadableStream<Uint8Array>, onItem: (item: T) => void) {
  const reader = stream.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) throw new Error('响应提前结束')
      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n')
      buffer = lines.pop() || ''
      for (const line of lines) {
        if (!line.startsWith('data: ')) continue
        const payload = line.slice(6).trim()
        if (payload === '[DONE]') return
        onItem(JSON.parse(payload) as T)
      }
    }
  } finally {
    reader.releaseLock()
  }
}

export async function validateShareLinksStream(
  shareurls: string[],
  onItem: (item: ValidateStreamItem) => void,
  signal: AbortSignal,
) {
  if (!shareurls.length) return
  const base = (http.defaults?.baseURL || '').replace(/\/+$/, '')
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  const auth = useAuthStore()
  if (auth.accessToken) headers.Authorization = `Bearer ${auth.accessToken}`
  const resp = await fetch(`${base}/tasks/share/validate_stream`, {
    method: 'POST',
    headers,
    credentials: 'include',
    body: JSON.stringify({ shareurls }),
    signal,
  })
  if (!resp.ok || !resp.body) throw new Error('无法读取验链结果')
  await readSearchEvents(resp.body, onItem)
}
