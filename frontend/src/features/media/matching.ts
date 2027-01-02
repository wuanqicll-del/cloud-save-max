import type { TMDBBrief } from './types'

export function tmdbThumbnail(path?: string | null, kind: 'poster' | 'backdrop' = 'poster') {
  return path ? `/api/media/tmdb-image?kind=${kind}&path=${encodeURIComponent(path)}` : ''
}

export function bestTitle(item: TMDBBrief) {
  return item.media_type === 'movie' ? item.title : item.name
}

export function normalizeDoubanTitleForTMDBSearch(title: string) {
  const raw = String(title || '').trim()
  if (!raw) return ''
  let out = raw
  out = out.replace(/\s*第\s*[0-9一二三四五六七八九十百千两〇零]+\s*季\s*/g, ' ')
  out = out.replace(/^[\s·\-—_:：]+/g, '')
  out = out.replace(/[\s·\-—_:：]+$/g, '')
  out = out.replace(/\s+/g, ' ').trim()
  return out
}

export function matchByYear(list: TMDBBrief[], type: 'movie' | 'tv', year: string) {
  const key = type === 'movie' ? 'release_date' : 'first_air_date'
  return (year && list.find(item => String(item[key] || '').startsWith(year))) || list[0]
}
