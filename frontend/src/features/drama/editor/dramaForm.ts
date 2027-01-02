import type { DriveAccountItem } from '@/features/drives/types'
import type { PluginItem } from '@/features/plugins/api'
import type { SyncTaskItem } from '@/features/sync/types'
import type { TaskItem } from '@/features/drama/types'
import { detectDriveTypeByUrl } from '@/features/drives/driveType'
import { aggregateStages } from '@/features/aggregate/aggregatePlan'

export type DramaEditorProps = {
  modelValue: boolean
  task?: TaskItem | null
  accounts: DriveAccountItem[]
  plugins: PluginItem[]
  syncTasks?: SyncTaskItem[]
  submitting?: boolean
  presetTaskname?: string
  presetTmdb?: { tmdb_id: number; tmdb_media_type: 'movie' | 'tv' } | null
  aggregateProgress?: TaskItem['aggregate_progress']
  aggregateRunning?: boolean
}

export type TaskFormPayload = {
  task_type: string
  taskname: string
  shareurl: string
  savepath: string
  sync_task_uids?: string[]
  removed_sync_task_uids?: string[]
  pattern?: string | null
  replace?: string | null
  ignore_extension: boolean
  account_name?: string | null
  tmdb_id?: number | null
  tmdb_media_type?: string | null
  enabled: boolean
  addition: Record<string, any>
  extra: Record<string, any>
}

export function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value ?? {}))
}

export function createDramaForm() {
  return reactive({
    taskname: '',
    shareurl: '',
    savepath: '',
    account_choice: '' as string,
    auto_update_shareurl: true,
    aggregate: false,
    quark_account_name: '',
    quark_savepath: '',
    aggregate_sync_uids: ['', '', ''],
    enabled: true,
    sync_task_uids: [] as string[],
    pattern: '' as string | null,
    replace: '' as string | null,
    ignore_extension: false,
    tmdb_id: null as number | null,
    tmdb_media_type: null as string | null,
    runweek_mode: 'manual' as 'auto' | 'manual',
    runweek: [1, 2, 3, 4, 5, 6, 7] as number[],
    addition: {} as Record<string, any>,
    extra: {} as Record<string, any>,
  })
}

export type DramaForm = ReturnType<typeof createDramaForm>

export type DriveDestination = Pick<DramaForm,
  'aggregate' | 'account_choice' | 'savepath' | 'quark_account_name' | 'quark_savepath'
>

export function loadDramaForm(state: DramaForm, props: DramaEditorProps) {
  const extra = props.task?.extra
  state.aggregate = extra?.aggregate === true
  state.auto_update_shareurl = extra?.auto_update_shareurl ?? extra?.auto_update_115_shareurl ?? (state.aggregate || !props.task)
  state.quark_account_name = extra?.quark_account_name ?? ''
  state.quark_savepath = extra?.quark_savepath ?? ''
  state.aggregate_sync_uids = aggregateStages.map((_, index) => extra?.aggregate_sync_uids?.[index] || '')

  if (props.task) {
    state.taskname = props.task.taskname
    state.shareurl = state.aggregate && detectDriveTypeByUrl(props.task.shareurl) === '115' ? '' : props.task.shareurl
    state.savepath = props.task.savepath
    state.account_choice = props.task.account_name ? String(props.task.account_name) : ''
    state.enabled = props.task.enabled
    state.pattern = props.task.pattern || null
    state.replace = props.task.replace || null
    state.ignore_extension = props.task.ignore_extension
    state.tmdb_id = props.task.tmdb_id ?? null
    state.tmdb_media_type = props.task.tmdb_media_type ?? null
    state.addition = clone(props.task.addition || {})
    state.extra = clone(props.task.extra || {})
  } else {
    state.taskname = String(props.presetTaskname || '').trim()
    state.shareurl = ''
    state.savepath = ''
    state.account_choice = ''
    state.enabled = true
    state.pattern = ''
    state.replace = ''
    state.ignore_extension = true
    state.tmdb_id = props.presetTmdb?.tmdb_id ?? null
    state.tmdb_media_type = props.presetTmdb?.tmdb_media_type ?? null
    state.addition = { auto_update_file_min_date: '1', rename_mode: '' }
    state.extra = {}
  }

  const runweek = Array.isArray(state.extra.runweek) ? state.extra.runweek : []
  state.runweek = runweek.length > 0 ? runweek.map((item: any) => Number(item)).filter((item: any) => item >= 1 && item <= 7) : (!props.task?.id ? [1, 2, 3, 4, 5, 6, 7] : [])
  const mode = String(state.extra?.runweek_mode || '').trim().toLowerCase()
  state.runweek_mode = mode === 'auto' ? 'auto' : 'manual'

  const additionValue: any = state.addition
  if (!additionValue || typeof additionValue !== 'object' || Array.isArray(additionValue)) {
    state.addition = {}
  }
  if (state.addition.rename_mode !== 'tmdb_rename') {
    state.addition.rename_mode = ''
  }
  for (const plugin of props.plugins) {
    const key = plugin.plugin_key
    const defaultCfg = clone(plugin.default_task_config || {})
    const currentCfg: any = state.addition[key]
    if (!currentCfg || typeof currentCfg !== 'object' || Array.isArray(currentCfg)) {
      state.addition[key] = defaultCfg
      continue
    }
    for (const [k, v] of Object.entries(defaultCfg)) {
      if (!(k in currentCfg)) currentCfg[k] = clone(v)
    }
    for (const field of plugin.task_config_fields || []) {
      const fieldKey = String(field.key || '').trim()
      if (!fieldKey) continue
      if (fieldKey in currentCfg) continue
      if (field.default !== undefined) currentCfg[fieldKey] = clone(field.default)
    }
  }
}

export function sanitizeSuggestionQuery(value: string) {
  return String(value || '')
    .replace(/\((19|20)\d{2}\)/g, '')
    .trim()
}

export function driveTypeForAccountName(accounts: DriveAccountItem[], name: string | null | undefined) {
  const n = String(name || '').trim()
  if (!n) return null
  const found = accounts.find((x) => String(x.name) === n)
  return found ? String(found.drive_type || '').trim() || null : null
}

export function saveAccount(state: Pick<DriveDestination, 'account_choice' | 'quark_account_name'>, target: 'main' | 'quark') {
  return (target === 'quark' ? state.quark_account_name : state.account_choice) || null
}

export function savePath(state: Pick<DriveDestination, 'savepath' | 'quark_savepath'>, target: 'main' | 'quark') {
  return target === 'quark' ? state.quark_savepath : state.savepath
}
