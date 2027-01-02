export type TaskExtraConfig = Record<string, any> & {
  auto_update_shareurl?: boolean | null
  auto_update_115_shareurl?: boolean | null
  aggregate?: boolean
  quark_account_name?: string
  quark_savepath?: string
  aggregate_sync_uids?: string[]
}

export type TaskExecutionItem = {
  id: number
  task_id: number
  status: string
  started_at: string
  finished_at?: string | null
  tree_summary?: string | null
  message?: string | null
  stage?: string | null
  run_log?: string | null
  adapter_snapshot: Record<string, any>
  plugins_snapshot: Array<Record<string, any>>
}

export type TaskItem = {
  id: number
  task_uid: string
  task_type: string
  taskname: string
  shareurl: string
  savepath: string
  pattern?: string | null
  replace?: string | null
  ignore_extension: boolean
  account_name?: string | null
  tmdb_id?: number | null
  tmdb_media_type?: string | null
  tmdb_status?: string | null
  tmdb_is_ended?: boolean | null
  poster_path?: string | null
  backdrop_path?: string | null
  drama_update_progress?: {
    available: boolean
    tmdb_season?: number | null
    tmdb_episode?: number | null
    saved_season?: number | null
    saved_episode?: number | null
    behind_episodes?: number | null
    is_latest?: boolean | null
    snapshot_captured_at?: string | null
    reason?: string | null
  } | null
  drama_stage?: 'search' | 'transfer' | null
  aggregate_progress?: {
    stage: 'transfer' | 'download' | 'upload' | 'library'
    status: 'running' | 'failed' | 'waiting'
    queued?: boolean
    done: number
    total: number
    message?: string
    reset_version?: string | null
  } | null
  enabled: boolean
  addition: Record<string, any>
  extra: TaskExtraConfig
  created_at: string
  updated_at: string
  executions?: TaskExecutionItem[]
}

export type TaskSchedulerSetting = {
  enabled: boolean
  crontab: string
  timezone: string
}

export type StopCompletedDramaTasksResponse = {
  checked: number
  matched: number
  stopped: number
  task_ids: number[]
}
