import { http } from '@/api/http'

export async function cancelAggregateQueue(taskId: number, version: string) {
  await http.post(`/sync-tasks/aggregate/${taskId}/cancel-queue`, null, { params: { version } })
}

export async function retryAggregateSync(taskId: number, version: string) {
  await http.post(`/sync-tasks/aggregate/${taskId}/run`, null, { params: { version } })
}

export async function resetAggregateProgress(taskId: number, version: string) {
  await http.post(`/sync-tasks/aggregate/${taskId}/reset`, null, { params: { version } })
}

export async function setAggregateSyncEnabled(taskId: number, enabled: boolean) {
  await http.patch(`/sync-tasks/aggregate/${taskId}`, null, { params: { enabled } })
}
