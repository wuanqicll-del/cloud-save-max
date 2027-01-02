import { ElMessage, ElMessageBox } from 'element-plus'
import type { Ref } from 'vue'

import { fetchTaskExecutions } from '@/features/drama/api'
import { postTaskStream, readTaskEvents } from '@/features/tasks/taskStream'
import type { TaskItem } from '@/features/drama/types'

type RunAllLogItem = {
  taskId: number
  executionId: number
  taskname: string
  status: string
  stage: string
  message: string
  content: string
}
type RunResult = Omit<RunAllLogItem, 'taskname'>

function receiveResult(item: RunResult, execution: { id: number; status: string; stage?: string | null; message?: string | null }) {
  item.executionId = execution.id
  item.status = execution.status === 'running' && execution.stage === 'aggregate' ? 'syncing' : execution.status
  item.message = execution.message || ''
  if (!item.stage || execution.stage === 'aggregate') item.stage = execution.stage || ''
}

async function streamExecution(item: RunResult, signal: AbortSignal, onTransfer: (id: number) => void) {
  const response = await postTaskStream(`/api/tasks/${item.taskId}/run/stream`, signal)
  for await (const { eventType, data } of readTaskEvents(response)) {
    signal.throwIfAborted()
    if (eventType === 'init') item.status = 'running'
    if (eventType === 'stage') {
      item.stage = String(data?.stage || '')
      if (item.stage === 'save_file') onTransfer(item.taskId)
    }
    if (eventType === 'log') item.content += `${String(data?.line ?? '')}\n`
    if (eventType === 'done') {
      const exe = data?.execution
      receiveResult(item, exe || data)
      if (!item.content.trim() && exe?.run_log) item.content = String(exe.run_log)
      return true
    }
  }
  return false
}

function notifyResult(runLogDialog: RunResult) {
  const stageTip =
    runLogDialog.stage && !String(runLogDialog.message || '').includes('阶段=')
      ? `（阶段：${runLogDialog.stage}）`
      : ''
  if (runLogDialog.status === 'syncing') {
    ElMessage.info(runLogDialog.message)
  } else if (runLogDialog.status === 'success') {
    ElMessage.success('任务已执行')
  } else if (runLogDialog.status === 'skipped') {
    ElMessage.info(`${runLogDialog.message || '任务已跳过'}${stageTip}`)
  } else {
    ElMessage.error(`${runLogDialog.message || '任务执行失败'}${stageTip}`)
  }
}

export function useDramaExecutions(
  tasks: Ref<TaskItem[]>,
  loadData: () => Promise<void>,
) {
  const manualRuns = reactive(new Set<number>())
  const transferring = reactive(new Set<number>())
  const markTransfer = (id: number) => transferring.add(id)
  const batchRunningId = ref<number | null>(null)
  let disposed = false
  let runLogController: AbortController | null = null
  let runAllController: AbortController | null = null
  const runLogDialog = reactive({
    visible: false,
    title: '执行日志',
    content: '',
    status: '',
    stage: '',
    message: '',
    taskId: 0,
    executionId: 0,
  })
  const runAllDialog = reactive({
    visible: false,
    title: '执行全部：日志',
    running: false,
    stopRequested: false,
    items: [] as RunAllLogItem[],
    activeNames: [] as Array<string | number>,
  })

  // Resolve the exact submitted run when the existing task refresh reports an idle batch.
  watch(tasks, (rows, _, onCleanup) => {
    const pending: RunResult[] = []
    if (runLogDialog.visible) pending.push(runLogDialog)
    if (runAllDialog.visible) pending.push(...runAllDialog.items)
    const controller = new AbortController()
    onCleanup(() => controller.abort())
    for (const item of pending) {
      if (item.status !== 'syncing' || !item.executionId) continue
      const task = rows.find(row => row.id === item.taskId)
      if (!task || task.aggregate_progress?.status === 'running') continue
      const { taskId, executionId } = item
      void fetchTaskExecutions(taskId, { executionId, signal: controller.signal }).then(([result]) => {
        if (!result || result.status === 'running' || controller.signal.aborted ||
            item.taskId !== taskId || item.executionId !== executionId || result.id !== executionId) return
        receiveResult(item, result)
        item.content += `${item.message}\n`
      }).catch(() => {})
    }
  })

  function isAggregateRunning(task: TaskItem) {
    return task.extra?.aggregate === true && (
      task.aggregate_progress?.status === 'running' || manualRuns.has(task.id) || batchRunningId.value === task.id
    )
  }

  function isRunning(task: TaskItem) {
    return !!task.drama_stage || manualRuns.has(task.id) || batchRunningId.value === task.id || task.aggregate_progress?.status === 'running' ||
      (!task.aggregate_progress && task.executions?.[0]?.status === 'running')
  }

  function runningStage(task: TaskItem) {
    if (!isRunning(task)) return null
    const stage = task.aggregate_progress?.stage
    if (stage && stage !== 'transfer') return stage
    if (transferring.has(task.id)) return 'transfer'
    return task.drama_stage || stage || 'search'
  }

  async function restoreLatestExecution(controller: AbortController) {
    const id = Number(runLogDialog.taskId) || 0
    if (id <= 0 || runLogController !== controller) return
    const [pick] = await fetchTaskExecutions(id, { latestLog: true }).catch(() => [])
    if (!pick || runLogController !== controller) return
    if (!String(runLogDialog.content || '').trim()) runLogDialog.content = String(pick.run_log || '')
    receiveResult(runLogDialog, pick)
  }

  async function handleRun(row: TaskItem) {
    if (isRunning(row)) return
    manualRuns.add(row.id)
    runLogController?.abort()
    const controller = new AbortController()
    runLogController = controller
    Object.assign(runLogDialog, {
      status: 'running', executionId: 0, stage: '', message: '', content: '',
      title: `执行日志：${row.taskname}`, visible: true, taskId: Number(row.id) || 0,
    })
    try {
      const done = await streamExecution(runLogDialog, controller.signal, markTransfer)
      if (runLogController !== controller) return
      if (done) notifyResult(runLogDialog)
      await loadData()
      if (!done) await restoreLatestExecution(controller)
    } catch (e: any) {
      if (runLogController !== controller) return
      if (e?.name === 'AbortError') {
        await loadData()
        await restoreLatestExecution(controller)
        return
      }
      runLogDialog.status = 'failed'
      runLogDialog.message = e?.message || String(e || '')
      ElMessage.error(runLogDialog.message || '任务执行失败')
    } finally {
      manualRuns.delete(row.id)
      transferring.delete(row.id)
      if (runLogController === controller) runLogController = null
    }
  }

  function stopRunLogStream() {
    runLogController?.abort()
  }

  function stopRunAllStream() {
    runAllDialog.stopRequested = true
    if (!runAllController) return
    runAllController.abort()
    runAllController = null
  }

  async function confirmRunAll(filteredTasks: TaskItem[]) {
    if (runAllDialog.running) return
    const selected = filteredTasks.filter((task) => task.enabled && !isRunning(task))
    if (!selected.length) return ElMessage.info('当前列表中没有可执行的追剧任务')
    try {
      await ElMessageBox.confirm(`确认执行当前列表中 ${selected.length} 个已启用的追剧任务？将自动跳过不符合执行日期的任务。`, '手动执行', {
        type: 'warning',
        confirmButtonText: '执行',
        cancelButtonText: '取消',
      })
    } catch {
      return
    }
    if (disposed || runAllDialog.running) return
    const current = new Map(tasks.value.map((task) => [task.id, task]))
    const runnable = selected.flatMap(({ id, task_uid }) => {
      const task = current.get(id)
      return task && task.task_uid === task_uid && task.enabled && !isRunning(task) ? [task] : []
    })
    if (!runnable.length) return ElMessage.info('任务状态已变化，暂无可执行的追剧任务')

    runAllDialog.items = runnable.map((task) => ({
      taskId: Number(task.id) || 0,
      executionId: 0,
      taskname: String(task.taskname || '').trim() || `任务 #${task.id}`,
      status: 'pending',
      stage: '',
      message: '',
      content: '',
    }))
    runAllDialog.activeNames = runnable.map((task) => Number(task.id) || 0)
    runAllDialog.title = `执行全部：日志（${runnable.length} 个任务）`
    runAllDialog.visible = true
    runAllDialog.running = true
    runAllDialog.stopRequested = false

    try {
      for (const item of runAllDialog.items) {
        if (runAllDialog.stopRequested) {
          item.status = item.status === 'pending' ? 'aborted' : item.status
          continue
        }

        item.status = 'running'
        batchRunningId.value = item.taskId
        runAllController = new AbortController()
        try {
          await streamExecution(item, runAllController.signal, markTransfer)
          if (item.status === 'running') {
            item.status = 'unknown'
            item.message = '执行结束但未收到 done 事件'
          }
        } catch (e: any) {
          if (e?.name === 'AbortError') {
            item.status = 'aborted'
            item.message = runAllDialog.stopRequested ? '已停止读取' : '读取中断'
            continue
          }
          item.status = 'failed'
          item.message = e?.message || String(e || '')
        } finally {
          transferring.delete(item.taskId)
          batchRunningId.value = null
          runAllController = null
        }
      }
    } finally {
      runAllDialog.running = false
      runAllDialog.stopRequested = false
      if (!disposed) await loadData()
    }
  }

  onBeforeUnmount(() => {
    disposed = true
    stopRunLogStream()
    runLogController = null
    stopRunAllStream()
  })

  return {
    runLogDialog, runAllDialog, isAggregateRunning, isRunning, runningStage,
    handleRun, confirmRunAll, stopRunLogStream, stopRunAllStream,
  }
}
