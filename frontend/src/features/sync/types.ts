import type { AggregateRole } from '@/features/aggregate/types'

export type SyncEndpointType = 'local' | 'openlist'

export type SyncMode = 'one_way' | 'two_way'

export type SyncEndpoint = {
  type: SyncEndpointType
  path: string
}

export type SyncStrategy = {
  overwrite: boolean
  one_way_delete_extras: boolean
  delete_source_after_success?: boolean
  force_refresh: boolean
  concurrency: number
  request_interval_seconds: number
  openlist_copy_batch_size: number
}

export type SyncExecutionItem = {
  id: number
  sync_task_id: number
  status: string
  started_at: string
  finished_at?: string | null
  stage?: string | null
  run_log?: string | null
  stats: Record<string, any>
  message?: string | null
  cancel_requested_at?: string | null
  cancel_requested_by?: number | null
  cancel_message?: string | null
}

export type SyncTaskDraft = {
  name: string
  source: SyncEndpoint
  target: SyncEndpoint
  mode: SyncMode
  strategy: SyncStrategy
}

export type SyncTaskPayload = SyncTaskDraft & {
  enabled: boolean
  drama_task_uids?: string[]
  addition?: Record<string, any>
}

export type SyncTaskItem = SyncTaskPayload & {
  id: number
  uid: string
  aggregate_roles?: AggregateRole[]
  latest_execution?: SyncExecutionItem | null
  created_at: string
  updated_at: string
}
