import { DRIVE_ACCOUNT_READ, PLUGIN_READ, SYNC_READ } from '@/constants/permissions'
import { useOverview } from '@/layouts/overview'
import { useAuthStore } from '@/stores/auth'
import { fetchDriveAccounts } from '@/features/drives/api'
import { fetchPlugins, orderedActivePlugins } from '@/features/plugins/api'
import { fetchSyncTasks } from '@/features/sync/api'
import { fetchTasks, fetchTaskSchedulerSetting } from '@/features/drama/api'
import type { DriveAccountItem } from '@/features/drives/types'
import type { PluginItem } from '@/features/plugins/api'
import type { SyncTaskItem } from '@/features/sync/types'
import type { TaskItem, TaskSchedulerSetting } from '@/features/drama/types'
import { detectDriveTypeByUrl } from '@/features/drives/driveType'

export function useDramaList() {
  const { setDramaCount, setAccounts } = useOverview()
  const auth = useAuthStore()
  const allowed = (permission: string) => auth.permissions.includes(permission)
  const loading = ref(false)
  const tasks = ref<TaskItem[]>([])
  const historyRevision = ref(0)
  const needsRefresh = computed(() => tasks.value.some((task) => task.extra?.aggregate || task.executions?.[0]?.status === 'running'))
  const accounts = ref<DriveAccountItem[]>([])
  const plugins = ref<PluginItem[]>([])
  const syncTasks = ref<SyncTaskItem[]>([])
  const scheduler = ref<TaskSchedulerSetting | null>(null)
  let aggregateRefreshController: AbortController | null = null
  let lastAggregateRefresh = 0
  let revision = 0

  const accountByName = computed(() => new Map(accounts.value.map((item) => [item.name, item])))

  const defaultAccounts = computed(() => {
    const result = new Map<string, DriveAccountItem>()
    for (const account of accounts.value) {
      if (!account.enabled) continue
      const prev = result.get(account.drive_type)
      if (!prev || (!prev.is_default && account.is_default)) result.set(account.drive_type, account)
    }
    return result
  })

  function destination(task: TaskItem) {
    const name = String(task.account_name || '').trim()
    const drive = accountByName.value.get(name)?.drive_type || (task.extra?.aggregate ? '115' : detectDriveTypeByUrl(task.shareurl))
    const auto = !name && drive ? defaultAccounts.value.get(drive) : null
    const account = name || (auto ? `自动：${auto.name}` : '自动')
    return { drive, account: drive ? `${account}（${drive}）` : account }
  }

  const activePlugins = computed(() => orderedActivePlugins(plugins.value))

  function receiveTasks(items: TaskItem[]) {
    tasks.value = items.filter((task) => task.task_type === 'drama')
    setDramaCount(tasks.value.length)
  }

  async function loadData() {
    aggregateRefreshController?.abort()
    const request = ++revision
    loading.value = true
    try {
      const [taskData, accountData, schedulerData] = await Promise.all([
        fetchTasks({ history: 'latest' }),
        allowed(DRIVE_ACCOUNT_READ) ? fetchDriveAccounts().catch(() => accounts.value) : [],
        fetchTaskSchedulerSetting().catch(() => scheduler.value),
      ])
      if (request !== revision) return
      receiveTasks(taskData)
      historyRevision.value++
      lastAggregateRefresh = Date.now()
      accounts.value = accountData
      if (allowed(DRIVE_ACCOUNT_READ)) setAccounts(accountData)
      scheduler.value = schedulerData
    } finally {
      if (request === revision) loading.value = false
    }
  }

  async function refreshTaskRows() {
    aggregateRefreshController?.abort()
    const controller = new AbortController()
    aggregateRefreshController = controller
    try {
      const updated = await fetchTasks({ signal: controller.signal, history: 'latest' })
      if (!controller.signal.aborted) receiveTasks(updated)
    } catch {
      // Keep the last snapshot until the next refresh succeeds.
    } finally {
      if (aggregateRefreshController === controller) aggregateRefreshController = null
    }
  }

  function refreshAggregateProgress(isRunning: (task: TaskItem) => boolean) {
    if (!needsRefresh.value || loading.value || aggregateRefreshController || document.hidden) return
    const now = Date.now()
    if (!tasks.value.some(isRunning) && now - lastAggregateRefresh < 15000) return
    lastAggregateRefresh = now
    void refreshTaskRows()
  }

  async function refreshPluginsIfNeeded() {
    if (!allowed(PLUGIN_READ)) return
    try {
      plugins.value = await fetchPlugins()
    } catch {
      return
    }
  }

  async function refreshSyncTasksIfNeeded() {
    if (!allowed(SYNC_READ)) return
    try {
      syncTasks.value = await fetchSyncTasks()
    } catch {
      return
    }
  }

  onBeforeUnmount(() => {
    ++revision
    aggregateRefreshController?.abort()
  })

  return {
    loading, tasks, historyRevision, accounts, scheduler, syncTasks, activePlugins,
    destination,
    loadData, refreshAggregateProgress, refreshPluginsIfNeeded, refreshSyncTasksIfNeeded,
  }
}
