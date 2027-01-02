import { fetchOpenListConfig, type AggregateDefaults } from '@/features/openlist/api'
import type { SyncStrategy } from '@/features/sync/types'
import { detectDriveTypeByUrl } from '@/features/drives/driveType'
import { SYNC_READ, SYNC_WRITE, TASK_READ } from '@/constants/permissions'
import { useAuthStore } from '@/stores/auth'
import { aggregatePathError, aggregatePathKeys, aggregateStages, aggregateStrategy, resolveAggregatePaths } from '@/features/aggregate/aggregatePlan'
import type { AggregatePathKey, AggregatePlan } from '@/features/aggregate/aggregatePlan'
import type { DramaEditorProps, DramaForm, DriveDestination } from './dramaForm'
import { driveTypeForAccountName } from './dramaForm'

export function useAggregatePlan(
  state: DriveDestination & Pick<DramaForm, 'aggregate_sync_uids'>,
  props: Pick<DramaEditorProps, 'accounts' | 'task' | 'syncTasks' | 'aggregateProgress' | 'aggregateRunning'>,
) {
  const auth = useAuthStore()
  const canSyncRead = computed(() => auth.permissions.includes(SYNC_READ))
  const canSyncWrite = computed(() => auth.permissions.includes(SYNC_WRITE))
  let ordinaryDestination: { account: string; path: string } | null = null

  const activeAccounts = computed(() => {
    return props.accounts.filter((item) => Boolean(item.enabled) && item.runtime_status === 'active')
  })
  const mainAccounts = computed(() => activeAccounts.value.filter((item) => !state.aggregate || item.drive_type === '115'))
  const resourceAccounts = computed(() => activeAccounts.value.filter((item) => item.drive_type && item.drive_type !== '115'))
  const resourceDrive = computed(() => resourceAccounts.value.find((item) => item.name === state.quark_account_name)?.drive_type || null)
  watch([() => state.aggregate, mainAccounts], ([enabled, accounts]) => {
    if (enabled && !props.task && !state.account_choice && accounts.length === 1) state.account_choice = accounts[0]!.name
  })
  watch([() => state.aggregate, resourceAccounts], ([enabled, accounts]) => {
    if (enabled && !props.task && !state.quark_account_name && accounts.length === 1) state.quark_account_name = accounts[0]!.name
  })
  const aggregateProgress = computed(() => props.aggregateProgress === undefined ? props.task?.aggregate_progress : props.aggregateProgress)
  const aggregateRunning = computed(() => props.aggregateRunning || aggregateProgress.value?.status === 'running')
  const aggregateLocked = computed(() => aggregateRunning.value || Boolean(aggregateProgress.value))
  const savedAggregatePlan = computed<AggregatePlan | undefined>(() => props.task?.extra?.aggregate === true ? props.task.extra.aggregate_plan : undefined)
  const legacyAggregate = computed(() => props.task?.extra?.aggregate === true && !savedAggregatePlan.value)
  const canEditAggregatePlan = computed(() => canSyncWrite.value && !aggregateLocked.value)
  const drivePathsLocked = computed(() => aggregateLocked.value || (state.aggregate && Boolean(savedAggregatePlan.value) && !canSyncWrite.value))

  const availableSyncTasks = computed(() => (props.syncTasks || []).filter((task) => !task.aggregate_roles?.some((role) => role.managed)))
  const aggregateDefaults = ref<AggregateDefaults | null>(null)
  const aggregateOverrides = ref<AggregatePlan['overrides']>({})
  const aggregateStrategyChanges = ref<Partial<SyncStrategy>[]>([{}, {}, {}])
  const aggregateAdvanced = ref(false)
  const aggregateDefaultsLoading = ref(false)
  const aggregateDefaultsError = ref('')
  let aggregateDefaultsRequest = 0

  const selectedAggregateTasks = computed(() => state.aggregate_sync_uids.map((uid) => props.syncTasks?.find((task) => task.uid === uid)))
  const aggregateStrategies = computed(() => aggregateStages.map((step, index) => ({
    ...aggregateStrategy(aggregateDefaults.value?.[step.cleanup]),
    ...savedAggregatePlan.value?.strategies[index],
    ...(savedAggregatePlan.value && selectedAggregateTasks.value[index]?.strategy),
  })))
  const editedAggregateStrategies = computed(() => aggregateStrategies.value.map((strategy, index) => ({
    ...strategy, ...aggregateStrategyChanges.value[index],
  })))
  const aggregatePaths = computed(() => aggregateDefaults.value
    ? resolveAggregatePaths({ defaults: aggregateDefaults.value, overrides: aggregateOverrides.value }, state.savepath, state.quark_savepath)
    : null)
  const aggregatePlanChanged = computed(() => {
    if (!savedAggregatePlan.value || !props.task) return true
    return state.savepath.trim() !== props.task.savepath || state.quark_savepath.trim() !== props.task.extra.quark_savepath ||
      aggregatePathKeys.some((key) => aggregateOverrides.value[key] !== savedAggregatePlan.value?.overrides[key]) || aggregateStrategyChanges.value.some((changes, index) =>
      Object.entries(changes).some(([key, value]) => value !== aggregateStrategies.value[index][key as keyof SyncStrategy]),
    )
  })
  const aggregatePathMessage = computed(() => aggregatePaths.value ? aggregatePathError(aggregatePaths.value.paths) : '')

  function updateAggregateStrategy<K extends keyof SyncStrategy>(index: number, key: K, value: SyncStrategy[K]) {
    if (canEditAggregatePlan.value) aggregateStrategyChanges.value[index][key] = value
  }

  function updateAggregateOverride(key: AggregatePathKey, path?: string) {
    if (!canEditAggregatePlan.value) return
    if (path === undefined) delete aggregateOverrides.value[key]
    else aggregateOverrides.value[key] = path
  }

  async function loadAggregateDefaults() {
    if (savedAggregatePlan.value || legacyAggregate.value || aggregateDefaultsLoading.value) return
    if (!auth.permissions.includes(TASK_READ)) {
      aggregateDefaultsError.value = '需要追剧任务查看权限才能读取 OpenList 聚合默认设置。'
      return
    }
    const request = ++aggregateDefaultsRequest
    aggregateDefaultsLoading.value = true
    aggregateDefaultsError.value = ''
    try {
      const config = await fetchOpenListConfig()
      if (request !== aggregateDefaultsRequest) return
      if (config.aggregate_defaults) aggregateDefaults.value = config.aggregate_defaults
      else aggregateDefaultsError.value = '请先在 OpenList 设置中配置聚合默认目录。'
    } catch {
      if (request === aggregateDefaultsRequest) aggregateDefaultsError.value = '无法读取 OpenList 聚合默认设置，请检查配置或重试。'
    } finally {
      if (request === aggregateDefaultsRequest) aggregateDefaultsLoading.value = false
    }
  }

  const unavailableSelectedAccount = computed(() => {
    if (!state.account_choice) return null
    const name = String(state.account_choice || '').trim()
    if (!name) return null
    if (mainAccounts.value.some((item) => item.name === name)) return null
    return props.accounts.find((item) => item.name === name) || { name, drive_type: '', enabled: false, runtime_status: null }
  })

  const unavailableSelectedAccountLabel = computed(() => {
    const item: any = unavailableSelectedAccount.value
    if (!item) return ''
    const driveType = item.drive_type ? `（${item.drive_type}）` : ''
    const status = item.enabled ? '不可用' : '已禁用'
    const rt = item.runtime_status ? String(item.runtime_status) : ''
    const suffix = rt ? `${status}/${rt}` : status
    return `${item.name}${driveType}（${suffix}）`
  })

  function resetAggregate() {
    ordinaryDestination = null
    aggregateDefaultsRequest += 1
    aggregateDefaultsLoading.value = false
    aggregateDefaultsError.value = ''
    aggregateDefaults.value = savedAggregatePlan.value?.defaults ?? null
    aggregateOverrides.value = { ...savedAggregatePlan.value?.overrides }
    aggregateStrategyChanges.value = [{}, {}, {}]
    aggregateAdvanced.value = false
  }

  function changeAggregateMode(enabled: boolean) {
    if (!enabled) {
      if (ordinaryDestination) {
        state.account_choice = ordinaryDestination.account
        state.savepath = ordinaryDestination.path
      }
      return
    }
    ordinaryDestination = { account: state.account_choice, path: state.savepath }
    const driveType = driveTypeForAccountName(props.accounts, state.account_choice)
    if (driveType && driveType !== '115') {
      state.quark_account_name ||= state.account_choice
      state.quark_savepath ||= state.savepath
    }
    if (driveType !== '115' && state.account_choice) {
      state.account_choice = ''
      state.savepath = ''
    }
    if (!aggregateDefaults.value) void loadAggregateDefaults()
  }

  function validateAggregate(shareurl: string) {
    const driveType = detectDriveTypeByUrl(shareurl)
    if (shareurl && driveType !== resourceDrive.value) {
      ElMessage.warning('请填写所选资源网盘的分享链接')
      return false
    }
    if (legacyAggregate.value) {
      const original = props.task?.extra.aggregate_sync_uids || []
      if (state.aggregate_sync_uids.some((uid, index) => uid !== original[index])) {
        const uids = state.aggregate_sync_uids
        if (new Set(uids).size !== aggregateStages.length || uids.some((uid) => !availableSyncTasks.value.some((task) => task.uid === uid && task.enabled))) {
          ElMessage.warning('下载、上传和入库必须使用三个不同且已启用的同步任务')
          return false
        }
      }
    } else if (aggregatePlanChanged.value && (canEditAggregatePlan.value || !savedAggregatePlan.value)) {
      const error = !canEditAggregatePlan.value ? '需要同步任务写入权限才能创建聚合的三个阶段。'
        : !aggregateDefaults.value ? aggregateDefaultsError.value || '请等待加载 OpenList 聚合默认设置。'
        : aggregatePathMessage.value || (editedAggregateStrategies.value.some((strategy) => strategy.one_way_delete_extras && strategy.delete_source_after_success)
          ? '传输成功后删除源文件不能与删除目标端多余文件同时启用。' : '')
      if (error) {
        ElMessage.warning(error)
        return false
      }
    }
    return true
  }

  function writeAggregateSettings(extra: Record<string, any>) {
    delete extra.aggregate_plan
    if (state.aggregate) {
      extra.aggregate = true
      extra.quark_account_name = state.quark_account_name
      extra.quark_savepath = drivePathsLocked.value ? props.task?.extra.quark_savepath ?? state.quark_savepath : state.quark_savepath.trim()
      if (legacyAggregate.value || savedAggregatePlan.value) extra.aggregate_sync_uids = [...state.aggregate_sync_uids]
      else delete extra.aggregate_sync_uids
      if (!legacyAggregate.value && aggregateDefaults.value && canEditAggregatePlan.value && aggregatePlanChanged.value) {
        extra.aggregate_plan = {
          defaults: aggregateDefaults.value,
          overrides: { ...aggregateOverrides.value },
          strategies: editedAggregateStrategies.value,
        } satisfies AggregatePlan
      }
    } else {
      if (extra.aggregate) extra.aggregate = false
      delete extra.quark_account_name
      delete extra.quark_savepath
      delete extra.aggregate_sync_uids
    }
  }

  return {
    mainAccounts, resourceAccounts, resourceDrive, unavailableSelectedAccount, unavailableSelectedAccountLabel,
    aggregateRunning, aggregateLocked, legacyAggregate, savedAggregatePlan, canSyncRead, canSyncWrite, drivePathsLocked,
    availableSyncTasks, resetAggregate, changeAggregateMode, validateAggregate, writeAggregateSettings,
    fields: reactive({
      aggregateLocked, legacyAggregate, canSyncRead, canSyncWrite, availableSyncTasks, selectedAggregateTasks,
      aggregateDefaultsLoading, aggregateDefaultsError, loadAggregateDefaults, aggregatePaths,
      canEditAggregatePlan, aggregatePathMessage, editedAggregateStrategies, updateAggregateStrategy,
      aggregateAdvanced, aggregateOverrides, updateAggregateOverride,
    }),
  }
}
