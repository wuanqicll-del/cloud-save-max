import { ElMessage } from 'element-plus'

import { fetchSyncExecutionLatest, fetchSyncExecutions } from '@/features/sync/api'
import { postTaskStream, readTaskEvents } from '@/features/tasks/taskStream'
import type { SyncExecutionItem, SyncTaskItem } from '@/features/sync/types'

import { isRunning, isStopping, matchesExecution, requestExecutionStop } from './executionState'
import { useSyncExecutionFiles } from './useSyncExecutionFiles'
import { mobile } from '@/router/mobileBack'

export function useSyncExecutions(
  isDbRunning: (taskId: number) => boolean,
  loadData: () => Promise<void>,
) {
  const history = reactive({ visible: false, task: null as SyncTaskItem | null, rows: [] as SyncExecutionItem[] })
  const runLogDialog = reactive({
    visible: false,
    title: '执行日志',
    content: '',
    status: '',
    stage: '',
    message: '',
    syncTaskId: 0,
    executionId: 0,
    startedAt: '',
    stopping: false,
  })
  const runFileView = ref<'list' | 'tree'>('list')
  let runLogController: AbortController | null = null
  let runPollTimer: number | undefined
  let session = 0
  let historyVersion = 0
  const {
    runFileStats, resetRunFileStats, applyStatsObject, loadExecutionFiles, stopLoadingFiles,
  } = useSyncExecutionFiles()

  function anyTaskRunning() {
    return runLogDialog.visible && runLogDialog.status === 'running' && runLogDialog.syncTaskId > 0
  }

  function stopReading() {
    ++session
    ++historyVersion
    window.clearTimeout(runPollTimer)
    stopLoadingFiles()
    runLogController?.abort()
    runLogController = null
    runLogDialog.syncTaskId = 0
    runLogDialog.executionId = 0
    runLogDialog.stopping = false
  }

  onBeforeUnmount(stopReading)

  async function onRunLogDialogClosed() {
    runLogDialog.visible = false
    stopReading()
    await loadData().catch(() => null)
  }

  function openLog(row: SyncTaskItem, exe?: SyncExecutionItem) {
    stopReading()
    if (!mobile.matches || history.task?.id !== row.id) history.visible = false
    resetRunFileStats()
    Object.assign(runLogDialog, {
      visible: true, title: `执行日志：${row.name}`, syncTaskId: row.id,
      executionId: exe?.id ?? 0, status: exe?.status ?? 'running', stage: exe?.stage || '', stopping: isStopping(exe),
      message: exe?.message || '', startedAt: exe?.started_at || '', content: exe?.run_log || '',
    })
    return session
  }

  function unavailable(message: string) {
    runLogDialog.status = 'unknown'
    runLogDialog.message = message
    stopLoadingFiles()
  }

  function startRunPoll(syncTaskId: number, executionId: number, version: number) {
    const active = () => version === session && runLogDialog.visible && runLogDialog.syncTaskId === syncTaskId

    async function tick() {
      if (!active()) return
      const start = Date.now()
      const exe = await fetchSyncExecutionLatest(syncTaskId, {
        execution_id: executionId, max_log_chars: 200000,
      }).catch(() => undefined)
      if (!active()) return
      // A network error may be retried. A missing or mismatched execution must never fall back to latest.
      if (exe !== undefined) {
        if (!matchesExecution(exe, syncTaskId, executionId)) {
          unavailable('本次执行记录不可用，请刷新后查看')
          await loadData().catch(() => null)
          return
        }
        runLogDialog.executionId = executionId
        runLogDialog.status = exe.status === 'running' && exe.finished_at ? 'unknown' : exe.status
        runLogDialog.stage = exe.stage || ''
        runLogDialog.stopping ||= isStopping(exe)
        runLogDialog.message = exe.message || ''
        runLogDialog.startedAt = exe.started_at
        if (exe.run_log) runLogDialog.content = exe.run_log
        applyStatsObject(exe.stats)
        const terminal = !isRunning(exe)
        void loadExecutionFiles(syncTaskId, executionId, terminal)
        if (terminal) {
          await loadData().catch(() => null)
          return
        }
      }
      const cost = Date.now() - start
      const delay = cost >= 2500 ? 10000 : cost >= 1500 ? 8000 : cost >= 800 ? 5000 : 3000
      runPollTimer = window.setTimeout(tick, delay)
    }

    return tick()
  }

  async function showHistory(row: SyncTaskItem) {
    const version = ++historyVersion
    const rows = await fetchSyncExecutions(row.id)
    if (version !== historyVersion) return
    history.rows = rows
    history.task = row
    history.visible = true
  }

  async function viewExecution(row: SyncTaskItem, exe: SyncExecutionItem) {
    if (!matchesExecution(exe, row.id, exe.id)) {
      ElMessage.warning('本次执行记录不可用，请刷新后查看')
      return
    }
    const version = openLog(row, exe)
    applyStatsObject(exe.stats)
    if (isRunning(exe)) return startRunPoll(row.id, exe.id, version)
    if (exe.status === 'running') runLogDialog.status = 'unknown'
    await loadExecutionFiles(row.id, exe.id, true)
  }

  function inspectExecution(exe: SyncExecutionItem) {
    if (history.task) return viewExecution(history.task, exe)
  }

  function receiveResult(data: any) {
    const exe = data?.execution || null
    const { syncTaskId, executionId } = runLogDialog
    if (exe?.id && !matchesExecution(exe, syncTaskId, executionId || exe.id)) return
    if (exe?.id) runLogDialog.executionId = exe.id
    runLogDialog.status = String(data?.status || exe?.status || 'unknown')
    runLogDialog.message = String(data?.message || exe?.message || '')
    if (!runLogDialog.stage) {
      const s = String(exe?.stage || '')
      if (s) runLogDialog.stage = s
    }
    if (!String(runLogDialog.content || '').trim()) {
      const full = String(exe?.run_log || '')
      if (full) runLogDialog.content = full
    }
    applyStatsObject(exe?.stats || null)
    if (runLogDialog.status === 'running') return
    if (runLogDialog.executionId) void loadExecutionFiles(syncTaskId, runLogDialog.executionId, true)
    if (runLogDialog.status === 'success') ElMessage.success('同步已完成')
    else if (runLogDialog.status === 'aborted') ElMessage.warning(runLogDialog.message || '已停止')
    else ElMessage.error(runLogDialog.message || '同步失败')
  }

  async function runSync(row: SyncTaskItem) {
    const { id: taskId, latest_execution: selected } = row
    if (selected && isRunning(selected)) return viewExecution(row, selected)
    if (isDbRunning(taskId)) {
      ElMessage.warning('执行状态已变化，请刷新后查看日志')
      return
    }
    if (anyTaskRunning()) {
      ElMessage.warning('有同步任务正在执行，请先查看当前执行日志')
      return
    }

    const version = openLog(row)
    runFileView.value = 'list'
    const controller = new AbortController()
    runLogController = controller
    let conflictId = 0
    try {
      const response = await postTaskStream(`/api/sync-tasks/${taskId}/run/stream`, controller.signal)
      if (version !== session) return
      if (response.status === 409) {
        const problem = await response.json().catch(() => null)
        if (version !== session) return
        const id = Number(problem?.detail)
        if (problem?.code === 'SYNC_TASK_RUNNING' && Number.isSafeInteger(id) && id > 0) conflictId = id
        else unavailable(problem?.message || '同步任务状态已变化，请刷新后查看')
        return
      }
      for await (const { eventType, data } of readTaskEvents(response)) {
        if (version !== session) return
        if (eventType === 'init') {
          runLogDialog.startedAt = String(data?.started_at || '')
        }
        if (eventType === 'stage') runLogDialog.stage = String(data?.stage || '')
        if (eventType === 'log') runLogDialog.content += `${String(data?.line ?? '')}\n`
        if (eventType === 'progress') {
          if (data?.execution_id != null) {
            const id = data.execution_id
            if (data.sync_task_id !== taskId || !Number.isSafeInteger(id) || id <= 0) continue
            if (runLogDialog.executionId && runLogDialog.executionId !== id) continue
            runLogDialog.executionId = id
            if (data.started_at) runLogDialog.startedAt = String(data.started_at)
          }
          applyStatsObject(data)
        }
        if (eventType === 'done') {
          receiveResult(data)
          return
        }
      }
    } catch (e: any) {
      if (version !== session || runLogDialog.executionId) return
      runLogDialog.status = 'failed'
      runLogDialog.message = e?.message || String(e || '')
      ElMessage.error(runLogDialog.message || '执行失败')
    } finally {
      if (version === session) {
        runLogController = null
        const executionId = runLogDialog.executionId || conflictId
        if (runLogDialog.status === 'running' && executionId) {
          await startRunPoll(taskId, executionId, version)
          if (version === session && anyTaskRunning()) await loadData().catch(() => null)
        } else {
          if (runLogDialog.status === 'running') unavailable('执行日志已中断，请刷新任务列表查看状态')
          await loadData().catch(() => null)
        }
      }
    }
  }

  async function cancelRunTask() {
    if (!anyTaskRunning() || runLogDialog.stage === 'aborting' || runLogDialog.stopping) return
    const { syncTaskId, executionId } = runLogDialog
    if (!executionId) {
      ElMessage.warning('尚未获取执行ID，请稍后再试')
      return
    }
    const version = session
    runLogDialog.stopping = true
    try {
      const accepted = await requestExecutionStop(syncTaskId, executionId)
      if (version !== session || !anyTaskRunning()) return
      if (!accepted) {
        runLogDialog.stopping = false
        ElMessage.warning('执行状态已变化，请刷新后查看日志')
        return
      }
      runLogDialog.stage = 'aborting'
      runLogDialog.message = '已请求停止'
      ElMessage.success('已请求停止')
    } catch {
      if (version === session) runLogDialog.stopping = false
    }
  }

  return {
    history, showHistory, inspectExecution, runLogDialog, runFileStats, runFileView,
    runSync, cancelRunTask, onRunLogDialogClosed, anyTaskRunning,
    isStreaming: () => runLogController !== null,
  }
}
