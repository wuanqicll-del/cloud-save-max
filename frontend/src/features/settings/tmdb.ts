import { http } from '@/api/http'

export type TMDBConfig = {
  has_api_key: boolean
  language: string
  poster_language: string
}

export async function fetchTMDBConfig() {
  const response = await http.get<TMDBConfig>('/tmdb/config')
  return response.data
}

export async function patchTMDBConfig(payload: {
  api_key?: string | null
  language?: string | null
  poster_language?: string | null
}) {
  const response = await http.patch<TMDBConfig>('/tmdb/config', payload)
  return response.data
}
