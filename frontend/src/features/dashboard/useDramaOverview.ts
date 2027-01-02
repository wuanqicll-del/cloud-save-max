import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { fetchDramaOverview, type DramaOverview } from './api'
import { fetchTMDBDetail } from '@/features/media/api'
import { fetchTasks } from '@/features/drama/api'
import type { TMDBDetail } from '@/features/media/types'
import type { TaskItem } from '@/features/drama/types'
import { formatPercent } from '@/features/drives/capacity'
import { useOverview } from '@/layouts/overview'

const dtfBeijing = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Asia/Shanghai',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
})

function beijingDateStr(d: Date) {
  return dtfBeijing.format(d)
}

function addDays(d: Date, delta: number) {
  const copy = new Date(d)
  copy.setDate(copy.getDate() + delta)
  return copy
}

async function runWithConcurrency<T>(items: T[], limit: number, worker: (item: T) => Promise<void>) {
  let next = 0
  const runners: Promise<void>[] = []
  const runOne = async () => {
    while (next < items.length) {
      const it = items[next++]
      if (it === undefined) return
      await worker(it)
    }
  }
  for (let i = 0; i < Math.max(1, limit); i += 1) {
    runners.push(runOne())
  }
  await Promise.all(runners)
}

function episodeLabelFromDetail(data: any) {
  const source = data?.next_episode_to_air
  const season = Number(source?.season_number) || 0
  const ep = Number(source?.episode_number) || 0
  if (season > 0 && ep > 0) return `S${String(season).padStart(2, '0')}E${String(ep).padStart(2, '0')}`
  return ''
}

export function useDramaOverview() {
  const { setDramaCount } = useOverview()
  const dramaDays = ref(30)
  const dramaLoading = ref(false)
  const dramaRefreshing = ref(false)
  const dramaOverview = ref<DramaOverview | null>(null)
  const dramaTasks = ref<TaskItem[]>([])
  const tmdbDetailsById = reactive<Record<number, TMDBDetail | null | undefined>>({})
  const tmdbDetailPromises = reactive<Record<number, Promise<TMDBDetail | null> | undefined>>({})

  async function loadDrama() {
    dramaLoading.value = true
    try {
      const [overviewData, allTasks] = await Promise.all([fetchDramaOverview(dramaDays.value), fetchTasks({ history: 'dashboard' })])
      dramaOverview.value = overviewData
      dramaTasks.value = allTasks.filter((t) => t.task_type === 'drama')
      setDramaCount(dramaTasks.value.length)
      await loadTMDBDetails()
    } finally {
      dramaLoading.value = false
    }
  }

  async function handleRefreshDrama() {
    dramaRefreshing.value = true
    try {
      await loadDrama()
      ElMessage.success('追剧数据已刷新')
    } finally {
      dramaRefreshing.value = false
    }
  }

  async function loadTMDBDetails() {
    const uniqueIds = new Set<number>()
    for (const task of dramaTasks.value) {
      if (String(task.tmdb_media_type || '').toLowerCase() !== 'tv') continue
      const id = Number(task.tmdb_id)
      if (Number.isFinite(id) && id > 0) uniqueIds.add(id)
    }
    const ids = [...uniqueIds]
    if (!ids.length) return
    await runWithConcurrency(ids, 4, async (id) => {
      if (tmdbDetailsById[id] !== undefined) return
      if (!tmdbDetailPromises[id]) {
        tmdbDetailPromises[id] = fetchTMDBDetail('tv', id)
          .then((data) => data)
          .catch(() => null)
      }
      const detail = await tmdbDetailPromises[id]
      tmdbDetailsById[id] = detail
    })
  }

  const activeTaskCount = computed(() => dramaTasks.value.reduce((count, t) => t.enabled ? count + 1 : count, 0))

  function titleFromTask(task: TaskItem) {
    const tmdbId = Number(task.tmdb_id) || 0
    const detail = tmdbId ? tmdbDetailsById[tmdbId] || null : null
    const data: any = detail?.data || null
    return String(data?.name || data?.title || '').trim() || String(task.taskname || '').trim() || `任务 #${task.id}`
  }

  const taskSuccessRate = computed(() => {
    if (!dramaOverview.value) return null
    const s = dramaOverview.value.summary
    if (!s) return null
    const success = Number(s.execution_success) || 0
    const failed = Number(s.execution_failed) || 0
    const total = success + failed
    if (!total) return null
    return success / total
  })

  const updateProgressSummary = computed(() => {
    let linked = 0
    let latest = 0
    let behind = 0
    let unknown = 0
    for (const task of dramaTasks.value) {
      if (!task.tmdb_id || String(task.tmdb_media_type || '').toLowerCase() !== 'tv') continue
      linked += 1
      const p = task.drama_update_progress
      if (!p || !p.available) {
        unknown += 1
        continue
      }
      if (p.is_latest) {
        latest += 1
        continue
      }
      const n = typeof p.behind_episodes === 'number' ? p.behind_episodes : null
      if (n === null) {
        unknown += 1
        continue
      }
      if (n <= 0) {
        latest += 1
        continue
      }
      behind += 1
    }
    const ratio = linked > 0 ? latest / linked : null
    return { linked, latest, behind, unknown, ratio }
  })

  const updateProgressText = computed(() => {
    const r = updateProgressSummary.value.ratio
    if (r === null) return '--'
    return formatPercent(r)
  })

  const successRateText = computed(() => formatPercent(taskSuccessRate.value))

  const monthSuccessCount = computed(() => dramaOverview.value?.summary.monthly_success_count || 0)

  const recentSuccesses = computed(() => {
    const items: Array<{
      task: TaskItem
      started_at: string
      timestamp: number
      adapter_snapshot: Record<string, any>
    }> = []
    for (const task of dramaTasks.value) {
      for (const ex of task.executions || []) {
        if (String(ex.status || '').toLowerCase() !== 'success') continue
        const started_at = String(ex.started_at)
        items.push({ task, started_at, timestamp: Date.parse(started_at), adapter_snapshot: ex.adapter_snapshot || {} })
      }
    }
    items.sort((a, b) => b.timestamp - a.timestamp)
    return items.slice(0, 4)
  })

  const upcomingAiring = computed(() => {
    const today = beijingDateStr(new Date())
    const maxDate = beijingDateStr(addDays(new Date(), 7))
    const items: Array<{
      task: TaskItem
      air_date: string
      episode: string
    }> = []

    for (const task of dramaTasks.value) {
      if (!task.enabled) continue
      if (String(task.tmdb_media_type || '').toLowerCase() !== 'tv') continue
      const tmdbId = Number(task.tmdb_id) || 0
      if (!tmdbId) continue
      const detail = tmdbDetailsById[tmdbId] || null
      const data: any = detail?.data || null
      const airDate = String(data?.next_episode_to_air?.air_date || '').trim()
      if (!airDate) continue
      if (airDate < today || airDate > maxDate) continue
      items.push({ task, air_date: airDate, episode: episodeLabelFromDetail(data) })
    }

    items.sort((a, b) => String(a.air_date).localeCompare(String(b.air_date)))
    return items
  })

  const failures = computed(() => dramaOverview.value?.recent_failures || [])

  const trendPoints = computed(() => dramaOverview.value?.trend || [])

  watch(
    () => dramaDays.value,
    () => {
      loadDrama()
    },
  )

  return {
    dramaDays, dramaLoading, dramaRefreshing, dramaOverview, handleRefreshDrama, loadDrama,
    activeTaskCount, successRateText, monthSuccessCount, updateProgressText, updateProgressSummary,
    recentSuccesses, titleFromTask, upcomingAiring, trendPoints, failures,
  }
}
