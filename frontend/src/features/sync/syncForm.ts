import type { SyncTaskDraft } from './types'

type Entry = 'standalone' | 'linked'

export function createSyncDraft(entry: Entry, row?: SyncTaskDraft | null): SyncTaskDraft {
  const standalone = entry === 'standalone'
  const defaultPath = standalone ? '/' : ''
  const strategy = row?.strategy
  return {
    name: row?.name ?? '',
    mode: row?.mode ?? 'one_way',
    source: { type: row?.source.type ?? 'openlist', path: row?.source.path ?? defaultPath },
    target: { type: row?.target.type ?? 'openlist', path: row?.target.path ?? defaultPath },
    strategy: {
      overwrite: Boolean(strategy?.overwrite),
      one_way_delete_extras: Boolean(strategy?.one_way_delete_extras),
      delete_source_after_success: row?.mode === 'one_way' && Boolean(strategy?.delete_source_after_success),
      force_refresh: row ? Boolean(strategy?.force_refresh) : standalone,
      concurrency: Number(strategy?.concurrency ?? 4) || 4,
      request_interval_seconds: !row && standalone ? 1 : Number(strategy?.request_interval_seconds) || 0,
      openlist_copy_batch_size: Number(strategy?.openlist_copy_batch_size ?? 10) || 10,
    },
  }
}

type DraftResult = { draft: SyncTaskDraft } | { message: string; level: 'warning' | 'error' }

export function prepareSyncDraft(form: SyncTaskDraft, entry: Entry): DraftResult {
  const name = form.name.trim()
  const linked = entry === 'linked'
  if (!name) return linked
    ? { level: 'warning', message: '请输入同步任务名称' }
    : { level: 'error', message: '请输入任务名称' }

  const source = { type: form.source.type, path: String(form.source.path || '') }
  const target = { type: form.target.type, path: String(form.target.path || '') }
  // Linked tasks are staged locally, before the API can validate their paths.
  if (linked) {
    source.path = source.path.trim()
    target.path = target.path.trim()
    if (!source.path) return { level: 'warning', message: '请输入源路径' }
    if (!target.path) return { level: 'warning', message: '请输入目标路径' }
  }

  const { mode, strategy } = form
  const deleteSource = mode === 'one_way' && Boolean(strategy.delete_source_after_success)
  if (deleteSource && strategy.one_way_delete_extras) {
    return { level: 'warning', message: '删除源文件与删除目标端多余文件不能同时启用' }
  }
  return {
    draft: {
      name, mode, source, target,
      strategy: {
        overwrite: Boolean(strategy.overwrite),
        one_way_delete_extras: Boolean(strategy.one_way_delete_extras),
        delete_source_after_success: deleteSource,
        force_refresh: Boolean(strategy.force_refresh),
        concurrency: Number(strategy.concurrency) || 1,
        request_interval_seconds: Number(strategy.request_interval_seconds) || 0,
        openlist_copy_batch_size: Number(strategy.openlist_copy_batch_size) || 10,
      },
    },
  }
}
