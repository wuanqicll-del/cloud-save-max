import type { Ref } from 'vue'
import { driveLabel } from '@/features/drives/labels'
import { aggregateProgressText, episodeProgress } from './progress'
import type { TaskItem } from './types'

const categories = { all: '全部', following: '追更中', caught: '已追平', error: '异常', paused: '已暂停' }
const clock = new Intl.DateTimeFormat('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false })
type Category = keyof typeof categories
type Order = 'recent' | 'oldest' | 'gap' | 'title' | 'created'

const stageLabels = { search: '搜索中', transfer: '转存中', download: '下载中', upload: '上传中', library: '入库中' }
type RunningStage = keyof typeof stageLabels | null

function taskState(task: TaskItem, stage: RunningStage, caught: boolean) {
  const aggregate = task.aggregate_progress
  const latest = task.executions?.[0]
  if (!task.enabled) return { category: 'paused', tone: 'paused', label: '已暂停', icon: 'pause' } as const
  if (stage) {
    return { category: 'following', tone: 'running', label: aggregate?.queued ? '排队中' : stageLabels[stage], icon: 'sync' } as const
  }
  if (aggregate?.status === 'failed' || aggregate?.status === 'waiting' || latest?.status === 'failed') {
    const invalid = /(?:分享|链接).{0,8}(?:失效|过期|已取消|不存在)/.test(latest?.message || '')
    const label = aggregate ? '待重试' : invalid ? '链接失效' : '执行失败'
    return { category: 'error', tone: 'error', label, icon: 'alert' } as const
  }
  if (caught) return { category: 'caught', tone: 'caught', label: '已追平', icon: 'check' } as const
  return { category: 'following', tone: 'waiting', label: latest ? '待更新' : '待执行', icon: 'time' } as const
}

function taskSubtitle(task: TaskItem, season?: number | null) {
  const parts = []
  if (season) parts.push(`第 ${season} 季`)
  if (task.extra?.aggregate) parts.push('聚合')
  if (task.tmdb_media_type === 'movie') parts.push('电影')
  if (task.tmdb_media_type === 'tv') parts.push(task.tmdb_is_ended ? '已完结' : task.tmdb_status ? '连载中' : '剧集')
  return parts.join(' · ') || task.savepath || '追剧任务'
}

function lastRun(when?: string) {
  if (!when) return { time: 0, label: '未执行' }
  const date = new Date(when)
  if (!Number.isFinite(date.getTime())) return { time: 0, label: '—' }
  const now = new Date()
  const label = now.toDateString() === date.toDateString()
    ? clock.format(date)
    : `${date.getMonth() + 1}月${date.getDate()}日`
  return { time: date.getTime(), label }
}

function makeEntry(task: TaskItem, destination: { drive: string | null; account: string }, stage: RunningStage) {
  const progress = episodeProgress(task)
  const state = taskState(task, stage, progress.caught)
  const aggregate = task.aggregate_progress
  const aggregateText = stage && aggregate?.stage === 'transfer'
    ? state.label : aggregate && aggregateProgressText(aggregate)
  return {
    task, progress, state, aggregateText, running: !!stage, ...destination,
    provider: driveLabel(destination.drive),
    subtitle: taskSubtitle(task, progress.season),
    last: lastRun(task.executions?.[0]?.started_at),
  }
}

export type DramaEntry = ReturnType<typeof makeEntry>

export function useDramaCollection(
  tasks: Ref<TaskItem[]>,
  destination: (task: TaskItem) => { drive: string | null; account: string },
  runningStage: (task: TaskItem) => RunningStage,
) {
  const filters = reactive({ keyword: '', category: 'all' as Category, status: 'all', drive: '', order: 'recent' as Order })
  const entries = computed(() => tasks.value.map((task) => makeEntry(task, destination(task), runningStage(task))))
  const drives = computed(() => [...new Set(entries.value.map((row) => row.drive).filter((drive): drive is string => !!drive))])
  const totals = computed(() => {
    const counts = { all: 0, following: 0, caught: 0, error: 0, paused: 0 }
    let missing = 0
    let known = false
    for (const { state, progress } of entries.value) {
      counts.all++
      counts[state.category]++
      if (state.category !== 'paused' && progress.gap != null) {
        known = true
        missing += progress.gap
      }
    }
    return { counts, missing: known || !counts.all ? missing : '—' }
  })
  const tabs = computed(() => (Object.keys(categories) as Category[]).map((key) => ({
    key, label: categories[key], count: totals.value.counts[key],
  })))
  const stats = computed(() => {
    const { counts, missing } = totals.value
    return [
      { label: '启用任务', value: counts.all - counts.paused, unit: '部', icon: 'sky' },
      { label: '已追平', value: counts.caught, unit: '部', icon: 'check' },
      { label: '待补齐', value: missing, unit: '集', icon: 'time' },
    ]
  })
  const rows = computed(() => {
    const keyword = filters.keyword.trim().toLowerCase()
    const filtered = entries.value.filter(({ task, account, provider, drive, state }) => {
      if (filters.category !== 'all' && filters.category !== state.category) return false
      if (filters.status !== 'all' && (filters.status === 'enabled') !== task.enabled) return false
      if (filters.drive && drive !== filters.drive) return false
      return !keyword || [task.taskname, task.shareurl, task.savepath, account, provider].some((text) => text?.toLowerCase().includes(keyword))
    })
    switch (filters.order) {
      case 'title': return filtered.sort((a, b) => a.task.taskname.localeCompare(b.task.taskname, 'zh-CN', { numeric: true }))
      case 'gap': return filtered.sort((a, b) => (b.progress.gap ?? -1) - (a.progress.gap ?? -1))
      case 'created': return filtered.sort((a, b) => Date.parse(b.task.created_at) - Date.parse(a.task.created_at) || b.task.id - a.task.id)
      case 'oldest': return filtered.sort((a, b) => a.last.time - b.last.time)
      default: return filtered.sort((a, b) => b.last.time - a.last.time)
    }
  })
  function resetFilters() {
    Object.assign(filters, { keyword: '', category: 'all', status: 'all', drive: '', order: 'recent' })
  }
  return { filters, rows, tabs, stats, drives, resetFilters }
}
