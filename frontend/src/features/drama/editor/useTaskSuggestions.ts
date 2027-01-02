import { validateShareLinksStream } from '@/features/search/shares'
import { fetchTaskSuggestions } from '@/features/search/resources'
import type { SuggestionFilter, TaskSuggestionItem } from '@/features/search/resources'
import { detectDriveTypeByUrl } from '@/features/drives/driveType'
import { sanitizeSuggestionQuery } from './dramaForm'
import type { DramaForm } from './dramaForm'
import type { useSharers } from './useSharers'

export type TaskSuggestionItemExt = TaskSuggestionItem & { verified?: boolean }

export type SearchProps = {
  visible: boolean
  state: Pick<DramaForm, 'taskname' | 'account_choice' | 'aggregate' | 'addition'>
  driveType: string | null
  sharers: ReturnType<typeof useSharers>
}

type FilterReason = SuggestionFilter | 'verification' | 'blocked' | 'preferred'
const filterLabels: Record<FilterReason, string> = {
  keyword: '关键词不符', account: '无可用账号', drive: '网盘不符', invalid: '已知失效',
  include: '筛选词不符', exclude: '命中排除词', date: '早于指定日期',
  verification: '验链未通过', blocked: '屏蔽分享者', preferred: '非优选分享者',
}

export function useTaskSuggestions(props: SearchProps) {
  const { state } = props
  const { loadSharerFilterConfig, isSharerBlocked, isSharerPreferred } = props.sharers

  const taskSuggestions = reactive({
    visible: false,
    loading: false,
    receiving: false,
    verifying: 0,
    unchecked: 0,
    total: 0,
    filtered: {} as Partial<Record<FilterReason, number>>,
    runId: 0,
    items: [] as TaskSuggestionItemExt[],
    hideTimer: null as any,
    notice: '' as string,
    selectedItem: null as TaskSuggestionItemExt | null,
    _abortController: null as AbortController | null,
  })

  function countFiltered(reason: FilterReason, count: number) {
    if (count) taskSuggestions.filtered[reason] = (taskSuggestions.filtered[reason] || 0) + count
  }

  const suggestionSummary = computed(() => {
    const { total, filtered, items, verifying } = taskSuggestions
    const parts: string[] = []
    let remaining = total - items.length - verifying
    for (const key of Object.keys(filterLabels) as FilterReason[]) {
      const count = filtered[key] || 0
      if (count) parts.push(`${filterLabels[key]} ${count} 条`)
      remaining -= count
    }
    if (verifying) parts.push(`待验证 ${verifying} 条`)
    if (remaining > 0) parts.push(`未完成验证 ${remaining} 条`)
    if (taskSuggestions.unchecked) parts.push(`未验链 ${taskSuggestions.unchecked} 条`)
    return parts
  })

  function showSuggestions() {
    if (taskSuggestions.hideTimer) {
      clearTimeout(taskSuggestions.hideTimer)
      taskSuggestions.hideTimer = null
    }
    if (taskSuggestions._abortController && !taskSuggestions.loading) taskSuggestions.visible = true
  }

  function hideSuggestionsLater() {
    if (taskSuggestions.hideTimer) clearTimeout(taskSuggestions.hideTimer)
    taskSuggestions.hideTimer = setTimeout(() => {
      if (taskSuggestions.selectedItem) return
      taskSuggestions.visible = false
    }, 180)
  }

  function resetSuggestions() {
    taskSuggestions.runId += 1
    taskSuggestions.visible = false
    taskSuggestions.loading = false
    taskSuggestions.receiving = false
    taskSuggestions.verifying = 0
    taskSuggestions.unchecked = 0
    taskSuggestions.total = 0
    taskSuggestions.filtered = {}
    taskSuggestions.items = []
    taskSuggestions.notice = ''
    taskSuggestions.selectedItem = null
    taskSuggestions._abortController?.abort()
    taskSuggestions._abortController = null
    if (taskSuggestions.hideTimer) {
      clearTimeout(taskSuggestions.hideTimer)
      taskSuggestions.hideTimer = null
    }
  }

  function hideBlockedSuggestions(name: string) {
    const items = taskSuggestions.items
    taskSuggestions.items = items.filter((item) => item.share_author_name !== name)
    taskSuggestions.unchecked = taskSuggestions.items.filter((item) => !item.verified).length
    countFiltered('blocked', items.length - taskSuggestions.items.length)
  }

  async function verifySuggestions(runId: number, items: Map<string, TaskSuggestionItemExt>, signal: AbortSignal, ready: Promise<void>) {
    taskSuggestions.verifying += items.size
    try {
      await ready
      if (signal.aborted) return
      await validateShareLinksStream([...items.keys()], (row) => {
        if (runId !== taskSuggestions.runId) return
        const orig = items.get(row.shareurl)
        if (!orig) return
        items.delete(row.shareurl)
        taskSuggestions.verifying--
        if (!row.ok) {
          countFiltered('verification', 1)
          return
        }
        const filterSharer = !state.aggregate || detectDriveTypeByUrl(orig.shareurl) === 'quark'
        const author = filterSharer ? (row.share_author_name || '').trim() : ''
        if (!state.addition.show_blocked && author && isSharerBlocked(author)) {
          countFiltered('blocked', 1)
          return
        }
        orig.share_author_name = author || undefined
        const isPreferred = author ? isSharerPreferred(author) : false
        orig.is_preferred_sharer = isPreferred
        orig.is_blocked_sharer = author ? isSharerBlocked(author) : false
        if (filterSharer && state.addition.preferred_only && !isPreferred) {
          countFiltered('preferred', 1)
          return
        }
        orig.verified = row.verified
        if (!orig.verified) taskSuggestions.unchecked++
        taskSuggestions.items.push(orig)
      }, signal)
    } catch {
      if (!signal.aborted && runId === taskSuggestions.runId && items.size) taskSuggestions.notice = '验链中断，可重新搜索'
    } finally {
      if (runId === taskSuggestions.runId) taskSuggestions.verifying -= items.size
    }
  }

  async function searchSuggestions() {
    if (!props.visible || taskSuggestions.loading) return
    const q = sanitizeSuggestionQuery(state.taskname)
    if (q.length < 2) return
    if (!state.aggregate && !state.account_choice) {
      ElMessage.warning('请先选择使用的账号')
      return
    }
    if (state.aggregate && !props.driveType) return ElMessage.warning('请先选择资源账号')
    resetSuggestions()
    taskSuggestions.loading = true
    const runId = taskSuggestions.runId
    const controller = new AbortController()
    taskSuggestions._abortController = controller
    const seen = new Set<string>()
    let ready: Promise<void> | undefined
    try {
      const driveType = props.driveType
      const add = state.addition
      await fetchTaskSuggestions({
        q, drive_type: driveType, sf: add?.search_filter, se: add?.search_exclude, df: add?.search_date_from,
        sfm: add?.search_filter_mode, sem: add?.search_exclude_mode, show_blocked: add?.show_blocked,
      }, controller.signal, (batch) => {
        if (runId !== taskSuggestions.runId) return
        if (!batch.success) {
          taskSuggestions.visible = true
          taskSuggestions.notice = batch.message || '搜索未完成，请重试'
          return
        }
        if (taskSuggestions.loading) taskSuggestions.visible = true
        taskSuggestions.loading = false
        taskSuggestions.receiving = true
        if (batch.stats) {
          const { total, ...counts } = batch.stats
          taskSuggestions.total += total
          for (const key of Object.keys(counts) as SuggestionFilter[]) countFiltered(key, counts[key] ?? 0)
        }
        if (batch.stats && batch.message) taskSuggestions.notice = batch.message
        const fresh = new Map<string, TaskSuggestionItemExt>()
        for (const item of batch.data) {
          const url = item.shareurl?.trim()
          if (!url || seen.has(url)) continue
          seen.add(url)
          if (!batch.stats) taskSuggestions.total++
          if (state.aggregate && detectDriveTypeByUrl(url) !== driveType) {
            countFiltered('drive', 1)
            continue
          }
          fresh.set(url, item)
        }
        if (fresh.size) {
          ready ??= loadSharerFilterConfig()
          void verifySuggestions(runId, fresh, controller.signal, ready)
        }
      })
    } catch {
      if (!controller.signal.aborted && runId === taskSuggestions.runId) {
        if (taskSuggestions.loading) taskSuggestions.visible = true
        taskSuggestions.notice = '搜索未完成，请重试'
      }
    } finally {
      if (runId === taskSuggestions.runId) {
        taskSuggestions.loading = false
        taskSuggestions.receiving = false
      }
    }
  }

  watch(() => state.taskname, resetSuggestions)
  onBeforeUnmount(resetSuggestions)

  return {
    taskSuggestions, suggestionSummary, showSuggestions, hideSuggestionsLater,
    resetSuggestions, searchSuggestions, hideBlockedSuggestions,
  }
}
