import { ElMessage, ElMessageBox } from 'element-plus'
import type { Ref } from 'vue'

import { groupAggregateSteps } from '@/features/aggregate/syncGroups'
import { PLUGIN_READ, SYNC_WRITE, TASK_READ } from '@/constants/permissions'
import { useAuthStore } from '@/stores/auth'
import { fetchSyncPlugins, orderedActivePlugins } from '@/features/plugins/api'
import { deleteSyncTask, fetchSyncTasks } from '@/features/sync/api'
import { fetchTasks } from '@/features/drama/api'
import type { PluginItem } from '@/features/plugins/api'
import type { SyncTaskItem } from '@/features/sync/types'
import type { TaskItem } from '@/features/drama/types'

import { isRunning, isStopping, matchesExecution, requestExecutionStop } from './executionState'
import { endpointText } from './format'

export function useSyncTasks() {
  const auth = useAuthStore()
  const loading = ref(false)
  const tasks = ref<SyncTaskItem[]>([])
  const taskIndex = computed(() => new Map(tasks.value.map((task) => [task.id, task])))
  const dramaTasks = ref<TaskItem[]>([])
  const plugins = ref<PluginItem[]>([])
  const activePlugins = computed(() => orderedActivePlugins(plugins.value))
  let listVersion = 0
  let disposed = false

  const filters = reactive({
    keyword: '',
    enabled: 'all',
    kind: 'all',
  })

  const keyword = computed(() => filters.keyword.trim().toLowerCase())
  const matchesName = (task: SyncTaskItem) => [task.name, endpointText(task.source), endpointText(task.target)]
    .some((value) => value.toLowerCase().includes(keyword.value))
  const matchesEnabled = (enabled: boolean) => filters.enabled === 'all' || (filters.enabled === 'enabled') === enabled
  const ordinary = computed(() => tasks.value.filter((t) => !t.aggregate_roles?.length || !!t.drama_task_uids?.length))
  const aggregateGroups = computed(() => groupAggregateSteps(tasks.value))
  const totals = computed(() => ({
    ordinary: ordinary.value.length,
    aggregate: aggregateGroups.value.length,
    running: tasks.value.filter((task) => isRunning(task.latest_execution)).length,
  }))
  const matchingTasks = computed(() => filters.kind === 'aggregate' ? [] : ordinary.value.filter(matchesName))
  const matchingGroups = computed(() => filters.kind === 'ordinary' ? [] : aggregateGroups.value.filter(({ role, steps }) =>
    role.name.toLowerCase().includes(keyword.value) || steps.some((s) => s && matchesName(s))))
  const groupEnabled = ({ role, steps }: (typeof aggregateGroups.value)[number]) =>
    role.enabled && !role.paused && steps.every((s) => s?.enabled)
  const tabs = computed(() => {
    const all = matchingTasks.value.length + matchingGroups.value.length
    const enabled = matchingTasks.value.filter((t) => t.enabled).length + matchingGroups.value.filter(groupEnabled).length
    return [
      { value: 'all', label: '全部', count: all },
      { value: 'enabled', label: '已启用', count: enabled },
      { value: 'disabled', label: '已停用', count: all - enabled },
    ]
  })
  const filteredTasks = computed(() => matchingTasks.value.filter((t) => matchesEnabled(t.enabled)))
  const groups = computed(() => matchingGroups.value.filter((group) => matchesEnabled(groupEnabled(group))))

  function lastExecution(taskId: number) {
    return taskIndex.value.get(taskId)?.latest_execution || null
  }

  function isDbRunning(taskId: number) {
    return isRunning(lastExecution(taskId))
  }

  const hasRunning = computed(() => tasks.value.some((t) => isDbRunning(t.id) || t.aggregate_roles?.some((r) => r.status === 'running')))

  async function refreshRunningStatuses() {
    const version = ++listVersion
    const rows = await fetchSyncTasks()
    if (version === listVersion) tasks.value = rows
  }

  async function loadData() {
    loading.value = true
    try {
      const editable = auth.permissions.includes(SYNC_WRITE)
      const [, taskRows, pluginRows] = await Promise.all([
        refreshRunningStatuses(),
        editable && auth.permissions.includes(TASK_READ) ? fetchTasks().catch(() => [] as TaskItem[]) : [],
        editable && auth.permissions.includes(PLUGIN_READ) ? fetchSyncPlugins().catch(() => [] as PluginItem[]) : [],
      ])
      dramaTasks.value = (taskRows || []).filter((t) => String(t.task_type || '') === 'drama' && !t.extra?.aggregate)
      plugins.value = pluginRows || []
    } finally {
      loading.value = false
    }
  }

  async function confirmStopTask(row: SyncTaskItem) {
    const { id: taskId, latest_execution: selected } = row
    const executionId = selected?.id ?? 0
    if (!matchesExecution(selected, taskId, executionId) || !isRunning(selected) || isStopping(selected)) return
    try {
      await ElMessageBox.confirm(`确定停止正在运行的同步任务「${row.name}」？`, '停止确认', { type: 'warning' })
    } catch {
      return
    }
    if (disposed) return
    const current = lastExecution(taskId)
    if (!matchesExecution(current, taskId, executionId) || !isRunning(current) || isStopping(current)) {
      ElMessage.warning('执行状态已变化，请刷新后重新确认')
      return
    }
    try {
      const accepted = await requestExecutionStop(taskId, executionId)
      if (disposed) return
      if (accepted) ElMessage.success('已请求停止')
      else ElMessage.warning('执行状态已变化，请刷新后重新确认')
    } catch {
      // The HTTP client reports rejected requests, including already finished runs.
    } finally {
      if (!disposed) await loadData()
    }
  }

  async function confirmDelete(row: SyncTaskItem) {
    await ElMessageBox.confirm(`确定删除同步任务「${row.name}」？`, '删除确认', { type: 'warning' })
    await deleteSyncTask(row.id)
    ElMessage.success('已删除')
    await loadData()
  }

  onBeforeUnmount(() => {
    disposed = true
    ++listVersion
  })

  return {
    loading, taskIndex, dramaTasks, activePlugins, filters, filteredTasks, groups, totals, tabs,
    isDbRunning, hasRunning, refreshRunningStatuses,
    loadData, confirmStopTask, confirmDelete,
  }
}

export function useSyncStatusPolling(
  hasRunning: Ref<boolean>,
  refreshRunningStatuses: () => Promise<void>,
  isStreaming: () => boolean,
) {
  watch(hasRunning, (running, _, onCleanup) => {
    if (!running) return
    let stopped = false
    let timer = window.setTimeout(tick, isStreaming() ? 3000 : 1500)
    onCleanup(() => {
      stopped = true
      window.clearTimeout(timer)
    })

    async function tick() {
      if (stopped || !hasRunning.value) return
      const start = Date.now()
      await refreshRunningStatuses().catch(() => null)
      if (stopped || !hasRunning.value) return
      const cost = Date.now() - start
      const next = cost >= 4000 ? 10000 : cost >= 2500 ? 8000 : cost >= 1500 ? 5000 : 3000
      timer = window.setTimeout(tick, Math.max(isStreaming() ? 8000 : 3000, next))
    }
  })
}
