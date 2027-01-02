import { http } from '@/api/http'
import type {
  StopCompletedDramaTasksResponse,
  TaskExecutionItem,
  TaskItem,
  TaskSchedulerSetting,
} from '@/features/drama/types'

export async function fetchTasks(options?: { signal?: AbortSignal; history?: 'none' | 'latest' | 'dashboard' }) {
  const { data } = await http.get<TaskItem[]>('/tasks', {
    params: { history: options?.history ?? 'none' },
    signal: options?.signal,
    headers: options?.signal ? { 'X-Silent-Toast': '1' } : undefined,
  })
  return data
}

export async function fetchTaskExecutions(taskId: number, options: { signal?: AbortSignal; latestLog?: boolean; executionId?: number } = {}) {
  const { data } = await http.get<TaskExecutionItem[]>(`/tasks/${taskId}/executions`, {
    params: { latest_log: options.latestLog, execution_id: options.executionId },
    signal: options.signal,
    headers: { 'X-Silent-Toast': '1' },
  })
  return data
}

export async function syncDramaSavepathSnapshots() {
  const { data } = await http.post('/tasks/drama/savepath-snapshots/sync')
  return data
}

export async function syncSingleSavepathSnapshot(taskId: number) {
  const { data } = await http.post(`/tasks/${taskId}/savepath-snapshot/sync`)
  return data
}

export async function createTask(payload: {
  task_uid?: string | null
  task_type: string
  taskname: string
  shareurl: string
  savepath: string
  sync_task_uids?: string[]
  pattern?: string | null
  replace?: string | null
  ignore_extension?: boolean
  account_name?: string | null
  tmdb_id?: number | null
  tmdb_media_type?: string | null
  enabled?: boolean
  addition?: Record<string, any>
  extra?: Record<string, any>
}) {
  const { data } = await http.post<TaskItem>('/tasks', payload, { headers: { 'X-Silent-Toast': '1' } })
  return data
}

export async function updateTask(
  taskId: number,
  payload: Partial<{
    task_type: string
    taskname: string
    shareurl: string
    savepath: string
    sync_task_uids: string[]
    removed_sync_task_uids: string[]
    pattern: string | null
    replace: string | null
    ignore_extension: boolean
    account_name: string | null
    tmdb_id: number | null
    tmdb_media_type: string | null
    enabled: boolean
    addition: Record<string, any>
    extra: Record<string, any>
  }>,
) {
  const { data } = await http.patch<TaskItem>(`/tasks/${taskId}`, payload, { headers: { 'X-Silent-Toast': '1' } })
  return data
}

export async function setTaskStatus(taskId: number, enabled: boolean) {
  const { data } = await http.patch<TaskItem>(`/tasks/${taskId}/status`, { enabled })
  return data
}

export async function deleteTask(taskId: number) {
  const { data } = await http.delete<{ ok: boolean }>(`/tasks/${taskId}`)
  return data
}

export async function fetchTaskSchedulerSetting() {
  const { data } = await http.get<TaskSchedulerSetting>('/tasks/scheduler')
  return data
}

export async function updateTaskSchedulerSetting(payload: Partial<TaskSchedulerSetting>) {
  const { data } = await http.patch<TaskSchedulerSetting>('/tasks/scheduler', payload)
  return data
}

export async function stopCompletedDramaTasks() {
  const { data } = await http.post<StopCompletedDramaTasksResponse>('/tasks/drama/stop-completed', null, {
    headers: { 'X-Silent-Toast': '1' },
  })
  return data
}
