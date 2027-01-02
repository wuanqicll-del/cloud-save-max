import { http } from '@/api/http'

export interface ProxyImageCacheStats {
  enabled: boolean
  cache_dir: string
  ttl_seconds: number
  max_file_bytes: number
  max_total_bytes: number
  total_files: number
  total_bytes: number
  stale_files: number
}

export interface ProxyImageCacheOperateOut {
  deleted_files: number
  deleted_bytes: number
}

export async function fetchProxyImageCacheStats() {
  const response = await http.get<ProxyImageCacheStats>('/cache/proxy-image/stats')
  return response.data
}

export async function purgeProxyImageCache() {
  const response = await http.post<ProxyImageCacheOperateOut>('/cache/proxy-image/purge')
  return response.data
}

export async function clearProxyImageCache() {
  const response = await http.post<ProxyImageCacheOperateOut>('/cache/proxy-image/clear')
  return response.data
}
