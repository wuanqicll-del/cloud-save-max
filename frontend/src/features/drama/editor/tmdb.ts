import type { DramaForm } from './dramaForm'

export function categoryFromTmdb(mt: string, detail: any) {
  const mediaType = String(mt || '').toLowerCase()
  if (mediaType === 'movie') return '电影'
  const genres = Array.isArray(detail?.genres) ? detail.genres : []
  const ids = new Set<number>()
  const names = new Set<string>()
  for (const g of genres) {
    const id = Number((g as any)?.id)
    if (Number.isFinite(id) && id > 0) ids.add(id)
    const n = String((g as any)?.name || '').trim().toLowerCase()
    if (n) names.add(n)
  }
  const hasAnime = ids.has(16) || Array.from(names).some((n) => n.includes('animation') || n.includes('动画'))
  if (hasAnime) return '动漫'
  const varietyIds = new Set([10764, 10767, 10763])
  const hasVariety = Array.from(varietyIds).some((id) => ids.has(id)) || Array.from(names).some((n) => n.includes('reality') || n.includes('talk') || n.includes('真人秀') || n.includes('脱口秀'))
  if (hasVariety) return '综艺'
  return '电视剧'
}

// Only the general date filters may fall back to older seasons or the series premiere.
function latestSeasonAirDate(detail: any, premiereOnly = false): string {
  const seasonsFull = Array.isArray(detail?.seasons_full) ? detail.seasons_full : []
  const seasonsRaw = Array.isArray(detail?.seasons) ? detail.seasons : []
  const byNewestSeason = (list: any[]) => list
    .filter((s: any) => s && typeof s === 'object' && Number(s.season_number) > 0)
    .sort((a: any, b: any) => Number(b.season_number) - Number(a.season_number))
  if (premiereOnly) {
    // A failed season fetch can leave the newest season only in the summary.
    const seasons = byNewestSeason([...seasonsRaw, ...seasonsFull])
    const latest = Number(seasons[0]?.season_number)
    const current = seasons.filter(s => Number(s.season_number) === latest)
    const full = current.find(s => Array.isArray(s.episodes))
    const first = full?.episodes.find((ep: any) => Number(ep?.episode_number) === 1)
    for (const entry of [...current, first]) {
      const date = String(entry?.air_date || '').trim()
      if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) continue
      const parsed = new Date(date)
      if (Number.isFinite(parsed.getTime()) && parsed.toISOString().startsWith(date)) return date
    }
    return ''
  }
  for (const season of byNewestSeason(seasonsFull)) {
    const episodes = Array.isArray(season.episodes) ? [...season.episodes] : []
    episodes.sort((a: any, b: any) => Number(a?.episode_number || 0) - Number(b?.episode_number || 0))
    for (const ep of episodes) {
      const d = String(ep?.air_date || '').trim()
      if (d) return d
    }
  }
  for (const season of byNewestSeason(seasonsRaw)) {
    const d = String(season?.air_date || '').trim()
    if (d) return d
  }
  return String(detail?.first_air_date || '').trim()
}

// Never overwrite dates already advanced by a previous task run.
export function applyTmdbAirDates(state: Pick<DramaForm, 'addition'>, detail: any) {
  const date = latestSeasonAirDate(detail)
  const add: any = state.addition || {}
  const filled: string[] = []
  if (date && !String(add.search_date_from || '').trim()) {
    add.search_date_from = date
    filled.push('搜索起始日期')
  }
  if (date && !String(add.file_min_date || '').trim()) {
    add.file_min_date = date
    filled.push('文件时间过滤')
  }
  if (date && !String(add.dir_min_date || '').trim()) {
    add.dir_min_date = date
    filled.push('文件夹时间过滤')
  }
  let displayDate = date
  if (!String(add.filename_min_date || '').trim() && categoryFromTmdb('tv', detail) === '综艺') {
    const premiere = latestSeasonAirDate(detail, true)
    if (premiere) {
      add.filename_min_date = premiere
      if (!filled.length) displayDate = premiere
      filled.push(premiere === displayDate ? '文件名日期过滤' : `文件名日期过滤（${premiere}）`)
    }
  }
  if (filled.length > 0) {
    ElMessage.success(`已按 TMDB 播出时间（${displayDate}）填充：${filled.join('、')}`)
  }
}

export function replaceSeasonToken(state: Pick<DramaForm, 'replace'>, detail: any) {
  if (detail) {
    const seasons = Array.isArray(detail.seasons) ? detail.seasons : []
    const validSeasons = seasons.filter((s: any) => s && typeof s === 'object' && Number(s.season_number) > 0)
    const last = validSeasons.slice(-1)[0]
    const sn = Number(last?.season_number) || 0
    if (sn > 0 && state.replace && String(state.replace).includes('{SXX}')) {
      state.replace = String(state.replace).replace(/\{SXX\}/g, `S${String(sn).padStart(2, '0')}`)
    }
  }
}
