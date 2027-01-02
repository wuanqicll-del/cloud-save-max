import { fetchSyncExecutionFiles } from '@/features/sync/api'

export type SyncFileEvent = {
  ts: string
  action: string
  status: string
  path: string
  size?: number
  message?: string
}

const counters = ['total_files', 'done_files', 'copied_files', 'deleted_files', 'skipped_files', 'failed_files'] as const

export function useSyncExecutionFiles() {
  const runFileStats = reactive({
    total_files: 0,
    done_files: 0,
    copied_files: 0,
    deleted_files: 0,
    skipped_files: 0,
    failed_files: 0,
    events: [] as SyncFileEvent[],
  })
  const runFileIndex = new Map<string, number>()
  let loading: { syncTaskId: number; executionId: number; terminal: boolean; done: number | null } | null = null

  function resetRunFileStats() {
    for (const key of counters) runFileStats[key] = 0
    runFileStats.events = []
    runFileIndex.clear()
    stopLoadingFiles()
  }

  function upsertFileEvent(item: SyncFileEvent, terminal = false) {
    const key = String(item.path || '')
    if (!key) return
    const idx = runFileIndex.get(key)
    if (idx === undefined) {
      runFileIndex.set(key, runFileStats.events.length)
      runFileStats.events.push(item)
      return
    }
    const prev = runFileStats.events[idx]
    if (!terminal && prev.ts && item.ts && item.ts < prev.ts) return
    const next = { ...prev, ...item } as SyncFileEvent
    if (item.size === undefined) next.size = prev.size
    if (item.message === undefined) next.message = prev.message
    runFileStats.events.splice(idx, 1, next)
  }

  function receiveFileEvent(value: any, ts = value?.ts, terminal = false) {
    if (!value?.path) return
    upsertFileEvent({
      ts: String(ts || ''),
      action: String(value.action || ''),
      status: String(value.status || ''),
      path: String(value.path),
      size: value.size != null ? Number(value.size) : undefined,
      message: value.message != null ? String(value.message) : undefined,
    }, terminal)
  }

  function applyStatsObject(stats: any) {
    if (!stats || typeof stats !== 'object') return
    for (const key of counters) {
      if (stats[key] != null) runFileStats[key] = Number(stats[key]) || 0
    }
    if (Array.isArray(stats.recent_events)) {
      for (const event of stats.recent_events) receiveFileEvent(event)
    }
    if (stats.event) receiveFileEvent(stats.event)
  }

  async function loadExecutionFiles(syncTaskId: number, executionId: number, terminal = false) {
    if (!executionId) return
    if (loading?.syncTaskId === syncTaskId && loading.executionId === executionId) {
      if (loading.terminal) return
      if (!terminal) {
        if (loading.done == null || runFileStats.done_files <= loading.done) return
        // Refill only when the bounded event window missed completed files.
        const shown = runFileStats.events.reduce((n, e) =>
          n + Number(e.status === 'success' || e.status === 'failed' || e.status === 'skipped'), 0)
        if (shown >= runFileStats.done_files) return
      }
    }
    // A terminal snapshot supersedes any pages still in flight, even for the same execution.
    const done = runFileStats.done_files
    const request = { syncTaskId, executionId, terminal, done: null as number | null }
    loading = request
    let offset = 0
    const limit = 1000
    try {
      while (loading === request) {
        const rows = await fetchSyncExecutionFiles(syncTaskId, executionId, { offset, limit })
        if (loading !== request || !Array.isArray(rows) || rows.length === 0) return
        for (const row of rows) receiveFileEvent(row, row?.updated_at || row?.created_at || '', terminal)
        offset += rows.length
        if (rows.length < limit || offset >= 20000) break
        await new Promise((r) => setTimeout(r, 0))
      }
    } catch {
      offset = 0
    } finally {
      // An empty page during scanning is not the initial file snapshot.
      if (loading === request) {
        if (offset) request.done = done
        else loading = null
      }
    }
  }

  function stopLoadingFiles() {
    loading = null
  }

  return {
    runFileStats, resetRunFileStats, applyStatsObject, loadExecutionFiles, stopLoadingFiles,
  }
}
