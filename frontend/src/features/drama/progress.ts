import type { TaskItem } from '@/features/drama/types'

function formatEpisode(season?: number | null, episode?: number | null) {
  const sn = Number(season)
  const ep = Number(episode)
  if (!Number.isFinite(sn) || sn <= 0 || !Number.isFinite(ep) || ep <= 0) return '-'
  return `S${String(sn).padStart(2, '0')}E${String(ep).padStart(2, '0')}`
}

export function progressTagText(task: TaskItem) {
  const p = task.drama_update_progress
  if (!p) return '-'
  const saved = formatEpisode(p.saved_season, p.saved_episode)
  if (!(task.tmdb_id && task.tmdb_media_type === 'tv')) return saved
  const latest = formatEpisode(p.tmdb_season, p.tmdb_episode)
  if (saved === '-' && latest === '-') return '未知'
  return `${saved} / ${latest}`
}

export function episodeProgress(task: TaskItem) {
  const p = task.drama_update_progress
  const saved = p?.saved_episode ?? null
  const aired = p?.tmdb_episode ?? null
  const comparable = !!(p?.available && saved != null && aired && aired > 0 && p.saved_season === p.tmdb_season)
  const gap = comparable ? p?.behind_episodes ?? null : null
  const caught = comparable && (p?.is_latest ?? gap === 0)
  const percent = comparable && saved != null && aired ? Math.min(100, Math.max(0, saved / aired * 100)) : 0
  return { saved, aired, gap, caught, percent, season: p?.tmdb_season ?? p?.saved_season }
}

export function progressTooltip(task: TaskItem) {
  const p = task.drama_update_progress
  if (!p) return null
  return {
    saved: formatEpisode(p.saved_season, p.saved_episode),
    latest: formatEpisode(p.tmdb_season, p.tmdb_episode),
    snapshot: p.snapshot_captured_at || '-',
    reason: p.reason || '',
  }
}

export function aggregateProgressText(progress: NonNullable<TaskItem['aggregate_progress']>) {
  const stage = { transfer: '转存', download: '下载', upload: '上传', library: '入库' }[progress.stage]
  if (progress.queued) return `${stage}排队中`
  const count = progress.total > 0 ? ` ${progress.done}/${progress.total}` : ''
  const status = progress.status === 'failed' ? '失败，待重试' : progress.status === 'waiting' ? '等待重试' : '中'
  return `${stage}${status}${count}`
}
