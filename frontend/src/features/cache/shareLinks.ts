import { http } from '@/api/http'

export interface CacheDeleteOut {
  deleted: number
}

export interface CachePurgeOut {
  deleted: number
}

export interface CacheClearOut {
  cleared: boolean
}

export interface SharePreviewBatchCachePurgeIn {
  expired_only: boolean
  retention_seconds: number
}

export interface SharePreviewBatchCacheListItem {
  shareurl: string
  drive_type: string | null
  ok: boolean
  message: string | null
  checked_at: string | null
  expires_at: string | null
  hit_count: number
  updated_at: string | null
}

export interface SharePreviewBatchCacheListOut {
  page: number
  page_size: number
  total: number
  items: SharePreviewBatchCacheListItem[]
}

export interface InvalidShareLinkListItem {
  shareurl: string
  drive_type: string | null
  message: string | null
  hit_count: number
  created_at: string | null
  updated_at: string | null
}

export interface InvalidShareLinkListOut {
  page: number
  page_size: number
  total: number
  items: InvalidShareLinkListItem[]
}

export interface InvalidShareLinkClearIn {
  drive_type?: string | null
}

export async function fetchSharePreviewBatchCacheList(params: {
  page: number
  page_size: number
  q?: string
  drive_type?: string
  ok?: boolean
  expired_only?: boolean
}) {
  const response = await http.get<SharePreviewBatchCacheListOut>('/cache/share-preview-batch/list', { params })
  return response.data
}

export async function deleteSharePreviewBatchCacheItem(params: { shareurl: string }) {
  const response = await http.delete<CacheDeleteOut>('/cache/share-preview-batch/item', { params })
  return response.data
}

export async function purgeSharePreviewBatchCache(payload: SharePreviewBatchCachePurgeIn) {
  const response = await http.post<CachePurgeOut>('/cache/share-preview-batch/purge', payload)
  return response.data
}

export async function clearSharePreviewBatchMemoryCache() {
  const response = await http.post<CacheClearOut>('/cache/share-preview-batch/clear-memory')
  return response.data
}

export async function fetchInvalidShareLinksList(params: { page: number; page_size: number; q?: string; drive_type?: string }) {
  const response = await http.get<InvalidShareLinkListOut>('/cache/invalid-share-links/list', { params })
  return response.data
}

export async function deleteInvalidShareLink(params: { shareurl: string }) {
  const response = await http.delete<CacheDeleteOut>('/cache/invalid-share-links/item', { params })
  return response.data
}

export async function clearInvalidShareLinks(payload: InvalidShareLinkClearIn) {
  const response = await http.post<CachePurgeOut>('/cache/invalid-share-links/clear', payload)
  return response.data
}
