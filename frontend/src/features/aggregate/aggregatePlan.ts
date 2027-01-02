import type { AggregateDefaults } from '@/features/openlist/api'
import type { SyncStrategy } from '@/features/sync/types'

export const aggregatePathLabels = {
  quark: '资源盘来源',
  transit: '中转目录',
  drive115: '115 目录',
  library_source: '入库来源',
  library_target: '入库目标',
}

export type AggregatePathKey = keyof typeof aggregatePathLabels
export const aggregatePathKeys = Object.keys(aggregatePathLabels) as AggregatePathKey[]
type AggregatePaths = Record<AggregatePathKey, string>

export type AggregatePlan = {
  defaults: AggregateDefaults
  overrides: Partial<AggregatePaths>
  strategies: SyncStrategy[]
}

export const aggregateStages = [
  { label: '下载', source: 'quark', target: 'transit', cleanup: 'delete_download' },
  { label: '上传', source: 'transit', target: 'drive115', cleanup: 'delete_upload' },
  { label: '入库', source: 'library_source', target: 'library_target', cleanup: 'delete_library' },
] as const

export function aggregateStrategy(cleanup = false): SyncStrategy {
  return {
    overwrite: false,
    one_way_delete_extras: false,
    delete_source_after_success: cleanup,
    force_refresh: false,
    concurrency: 4,
    request_interval_seconds: 0,
    openlist_copy_batch_size: 10,
  }
}

function normalizePath(path: string) {
  const trimmed = path.trim()
  if (!trimmed.startsWith('/') || /[\\\x00-\x1f\x7f]/.test(trimmed)) return ''
  const segments = trimmed.split('/').filter(Boolean)
  if (segments.some((part) => part === '.' || part === '..')) return ''
  return `/${segments.join('/')}`
}

function joinPath(prefix: string, suffix: string) {
  const head = normalizePath(prefix)
  const tail = normalizePath(suffix)
  return head && tail && tail !== '/' ? normalizePath(`${head}/${tail}`) : ''
}

export function resolveAggregatePaths(plan: Pick<AggregatePlan, 'defaults' | 'overrides'>, savepath115: string, resourcePath: string) {
  const { defaults, overrides } = plan
  const paths = {} as AggregatePaths
  const inherited = {} as AggregatePaths
  for (const key of aggregatePathKeys) {
    inherited[key] = key === 'library_source' && !defaults.library_source.trim()
      ? paths.drive115
      : joinPath(defaults[key], key === 'quark' ? resourcePath : savepath115)
    const override = overrides[key]
    paths[key] = override === undefined ? inherited[key] : normalizePath(override)
  }
  return { paths, inherited }
}

export function aggregatePathError(paths: AggregatePaths) {
  for (const [index, key] of aggregatePathKeys.entries()) {
    const path = paths[key]
    if (!path || path === '/') return `请配置有效的${aggregatePathLabels[key]}：须为 OpenList 绝对路径，且不能是根目录。`
    for (const other of aggregatePathKeys.slice(0, index)) {
      const currentPath = path.toLowerCase()
      const otherPath = paths[other].toLowerCase()
      const canMatch = key === 'library_source' && other === 'drive115'
      if ((currentPath === otherPath && !canMatch) || currentPath.startsWith(`${otherPath}/`) || otherPath.startsWith(`${currentPath}/`)) {
        return `${aggregatePathLabels[key]}与${aggregatePathLabels[other]}冲突：目录不能相同或互相包含。`
      }
    }
  }
  return ''
}
