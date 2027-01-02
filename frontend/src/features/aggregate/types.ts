export type AggregateRole = {
  task_id: number
  name: string
  index: number
  managed: boolean
  paused: boolean
  enabled: boolean
  stage?: 'transfer' | 'download' | 'upload' | 'library' | null
  status?: 'running' | 'waiting' | 'failed' | null
  message?: string | null
  execution_id?: number | null
  reset_version?: string | null
  queue_version?: string | null
}
