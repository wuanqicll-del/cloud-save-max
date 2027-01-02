import { cancelSyncExecution } from './api'
import type { SyncExecutionItem } from './types'

export function matchesExecution(exe: SyncExecutionItem | null | undefined, taskId: number, executionId: number): exe is SyncExecutionItem {
  return Number.isSafeInteger(executionId) && executionId > 0 && exe?.sync_task_id === taskId && exe.id === executionId
}

export function isRunning(exe: SyncExecutionItem | null | undefined) {
  return exe?.status === 'running' && !exe.finished_at
}

export function isStopping(exe: SyncExecutionItem | null | undefined) {
  return isRunning(exe) && (exe?.stage === 'aborting' || Boolean(exe?.cancel_requested_at))
}

export async function requestExecutionStop(taskId: number, executionId: number) {
  const result = await cancelSyncExecution(taskId, executionId, { message: '用户停止' })
  return matchesExecution(result, taskId, executionId) && (isStopping(result) || result.status === 'aborted')
}
