import type { ComputedRef } from 'vue'
import { fetchTMDBDetail } from '@/features/media/api'
import { fetchTasks } from '@/features/drama/api'
import { mkdirDrive } from '@/features/drives/api'
import type { TaskItem } from '@/features/drama/types'
import { detectDriveTypeByUrl } from '@/features/drives/driveType'
import { normalizeCloud189ShareUrl } from '@/features/drives/cloud189Share'
import type { DramaEditorProps, DramaForm, DriveDestination } from './dramaForm'
import { driveTypeForAccountName, saveAccount, savePath } from './dramaForm'
import { categoryFromTmdb } from './tmdb'

function normalizeSavepath(value: string) {
  const s = String(value || '').trim()
  if (!s) return ''
  const normalized = `/${s}`.replace(/\/+/g, '/')
  return normalized.length > 1 ? normalized.replace(/\/+$/, '') : normalized
}

function cleanSavepathBase(savepath: string, taskname: string, fallbackCategory: string) {
  const p = normalizeSavepath(savepath)
  if (!p) return ''
  const name = String(taskname || '').trim()
  if (!name) return p
  // Preserve custom season-like folders unless the parent matches the previous title.
  const base = p.replace(/\/(?:S|Season\s*)\d{1,3}$/i, '')
  const parts = base.split('/').filter(Boolean)
  const last = String(parts.at(-1) || '')
  if (!last) return p
  const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  if (last === name || new RegExp(`^${escaped}\\s*\\(\\d{4}\\)$`).test(last)) {
    if (fallbackCategory && parts.at(-2) === fallbackCategory) return `/${parts.slice(0, -2).join('/')}`
    return normalizeSavepath(parts.slice(0, -1).join('/'))
  }
  return p
}

function existingTaskCategory(task: TaskItem) {
  const savepath = normalizeSavepath(task.savepath)
  if (savepath.includes('/动漫')) return '动漫'
  if (savepath.includes('/综艺')) return '综艺'
  const mt = String(task.tmdb_media_type || '').toLowerCase()
  if (mt === 'movie') return '电影'
  if (mt === 'tv') return '电视剧'
  return ''
}

function ensureCategorySegment(base: string, category: string) {
  const p = normalizeSavepath(base)
  const c = String(category || '').trim()
  if (!p || !c) return p
  const segs = p.split('/').filter(Boolean)
  if (segs.includes(c)) return p
  return normalizeSavepath(`${p}/${c}`)
}

function yearFromTmdbDetail(mt: string, detail: any) {
  const mediaType = String(mt || '').toLowerCase()
  const raw = mediaType === 'movie' ? String(detail?.release_date || '') : String(detail?.first_air_date || '')
  if (raw.length >= 4 && /^\d{4}/.test(raw)) return Number(raw.slice(0, 4))
  return null
}

function appendYearSuffix(name: string, year: number | null) {
  const n = String(name || '').trim()
  if (!n) return ''
  if (!year || !Number.isFinite(year) || year < 1900 || year > 2100) return n
  if (/\(\d{4}\)\s*$/.test(n)) return n
  return `${n}(${year})`
}

export function useSavePath(
  state: DriveDestination & Pick<DramaForm, 'shareurl' | 'taskname' | 'tmdb_id' | 'tmdb_media_type'>,
  props: Pick<DramaEditorProps, 'modelValue' | 'accounts'>,
  drivePathsLocked: ComputedRef<boolean>,
) {
  const shareAuto = reactive({
    timer: null as any,
    runId: 0,
    lastResolved: '' as string,
  })

  const autoFill = reactive({
    loading: false,
    text: '正在自动填写...',
    runId: 0,
  })

  const saveAuto = reactive({
    timer: null as any,
    applying: false,
    touched: false,
    lastApplied: '' as string,
    tasksLoading: false,
    tasks: null as TaskItem[] | null,
    tmdbDetailCache: {} as Record<string, any>,
  })

  function cancelAutoFill() {
    shareAuto.runId += 1
    if (shareAuto.timer) clearTimeout(shareAuto.timer)
    if (saveAuto.timer) clearTimeout(saveAuto.timer)
    shareAuto.timer = null
    saveAuto.timer = null
    autoFill.loading = false
  }

  function resetSavePath() {
    cancelAutoFill()
    shareAuto.lastResolved = String(state.shareurl || '').trim()
    saveAuto.touched = false
    saveAuto.lastApplied = ''
  }

  onBeforeUnmount(cancelAutoFill)

  function driveTypeForTask(task: TaskItem) {
    const byAccount = driveTypeForAccountName(props.accounts, task.account_name)
    if (byAccount) return byAccount
    const byUrl = detectDriveTypeByUrl(task.shareurl)
    return byUrl ? String(byUrl) : null
  }

  function currentDriveType() {
    if (state.account_choice) {
      return driveTypeForAccountName(props.accounts, state.account_choice)
    }
    return null
  }

  async function ensureTasksLoaded() {
    if (saveAuto.tasks) return saveAuto.tasks
    if (saveAuto.tasksLoading) return saveAuto.tasks || []
    saveAuto.tasksLoading = true
    try {
      const data = await fetchTasks()
      saveAuto.tasks = Array.isArray(data) ? data : []
      return saveAuto.tasks
    } catch {
      saveAuto.tasks = []
      return saveAuto.tasks
    } finally {
      saveAuto.tasksLoading = false
    }
  }

  async function getTmdbDetailForCurrent() {
    const id = Number(state.tmdb_id) || 0
    const mt = String(state.tmdb_media_type || '').toLowerCase()
    if (id <= 0 || (mt !== 'movie' && mt !== 'tv')) return null
    const key = `${mt}:${id}`
    if (saveAuto.tmdbDetailCache[key]) return saveAuto.tmdbDetailCache[key]
    try {
      const res = await fetchTMDBDetail(mt as any, id)
      const detail = (res as any)?.data || null
      saveAuto.tmdbDetailCache[key] = detail
      return detail
    } catch {
      saveAuto.tmdbDetailCache[key] = null
      return null
    }
  }

  async function autoFillSavepath(runId: number) {
    if (!props.modelValue) return
    if (runId !== shareAuto.runId) return
    if (saveAuto.touched) return
    const currentSave = String(state.savepath || '').trim()
    if (currentSave && currentSave !== saveAuto.lastApplied) return

    const dt = currentDriveType()
    if (!dt) return

    const all = await ensureTasksLoaded()
    if (runId !== shareAuto.runId) return

    const candidates = (all || []).filter((t) => driveTypeForTask(t) === dt && String(t.savepath || '').trim())
    if (!candidates.length) return

    const detail = await getTmdbDetailForCurrent()
    if (runId !== shareAuto.runId) return

    const mt = String(state.tmdb_media_type || '').toLowerCase()
    const category = categoryFromTmdb(mt, detail)
    const titleFromTmdb = String(detail?.name || detail?.title || '').trim()
    const baseNameSeg = String(state.taskname || '').trim() || titleFromTmdb
    const seasonCount = Number(detail?.number_of_seasons) || 0
    const needSeason = mt === 'tv' && seasonCount > 1

    let seasonSuffix = ''
    let year: number | null = yearFromTmdbDetail(mt, detail)
    if (needSeason && detail) {
      const seasons = Array.isArray(detail?.seasons) ? detail.seasons : []
      const validSeasons = seasons.filter((s: any) => s && Number(s.season_number) > 0)
      const last = validSeasons.slice(-1)[0]
      const sn = Number(last?.season_number) || 1
      seasonSuffix = `/Season ${sn}`
      const seasonAirDate = String(last?.air_date || '')
      if (seasonAirDate.length >= 4 && /^\d{4}/.test(seasonAirDate)) {
        year = Number(seasonAirDate.slice(0, 4))
      }
    }
    const nameSeg = appendYearSuffix(baseNameSeg, year)
    if (!nameSeg) return

    const filteredByCat = candidates.filter((t) => existingTaskCategory(t) === category)
    const pool = filteredByCat.length ? filteredByCat : candidates

    const counts = new Map<string, number>()
    const firstIdx = new Map<string, number>()
    for (let i = 0; i < pool.length; i += 1) {
      const t = pool[i]
      const fallbackCategory = filteredByCat.length ? '' : existingTaskCategory(t)
      const base = cleanSavepathBase(t.savepath, t.taskname, fallbackCategory)
      if (!base) continue
      counts.set(base, (counts.get(base) || 0) + 1)
      if (!firstIdx.has(base)) firstIdx.set(base, i)
    }
    const sorted = Array.from(counts.entries()).sort((a, b) => {
      if (b[1] !== a[1]) return b[1] - a[1]
      return (firstIdx.get(a[0]) || 0) - (firstIdx.get(b[0]) || 0)
    })
    const baseRoot = sorted[0]?.[0] || ''
    if (!baseRoot) return

    let root = ensureCategorySegment(baseRoot, category)
    root = normalizeSavepath(root)
    const suggested = normalizeSavepath(`${root}/${nameSeg}${seasonSuffix}`)

    saveAuto.applying = true
    try {
      state.savepath = suggested
      saveAuto.lastApplied = suggested
    } finally {
      saveAuto.applying = false
    }
  }

  async function createSaveDir(target: 'main' | 'quark') {
    if (drivePathsLocked.value) return
    const account_name = saveAccount(state, target)
    if (state.aggregate && !account_name) return ElMessage.warning('请先选择对应的网盘账号')
    const path = savePath(state, target).trim()
    if (!path) return ElMessage.warning('请先输入或选择保存路径')
    try {
      await mkdirDrive({ dir_path: path, account_name, shareurl: state.aggregate ? null : state.shareurl || null })
      ElMessage.success('目录已创建')
    } catch (e: any) {
      if (e?.message?.includes('已存在') || e?.message?.includes('exist')) {
        ElMessage.info('目录已存在')
      } else {
        ElMessage.error(e?.message || '创建失败')
      }
    }
  }

  function driveSavepathHint() {
    const name = String(state.taskname || '').trim()
    if (!name) return ''
    const id = Number(state.tmdb_id) || 0
    const mt = String(state.tmdb_media_type || '').toLowerCase()
    if (id <= 0 || (mt !== 'movie' && mt !== 'tv')) return name
    const key = `${mt}:${id}`
    const detail = saveAuto.tmdbDetailCache[key]
    if (!detail) return name
    if (mt === 'movie') return appendYearSuffix(name, yearFromTmdbDetail(mt, detail))
    const seasons = Array.isArray(detail?.seasons) ? detail.seasons : []
    const validSeasons = seasons.filter((s: any) => s && Number(s.season_number) > 0)
    const last = validSeasons.slice(-1)[0]
    const sn = Number(last?.season_number) || 1
    const seasonAirDate = String(last?.air_date || '')
    let year: number | null = null
    if (seasonAirDate.length >= 4 && /^\d{4}/.test(seasonAirDate)) {
      year = Number(seasonAirDate.slice(0, 4))
    } else {
      year = yearFromTmdbDetail(mt, detail)
    }
    const nameWithYear = appendYearSuffix(name, year)
    return `${nameWithYear}/Season ${sn}`
  }

  watch(
    () => state.savepath,
    (value) => {
      if (!props.modelValue) return
      if (saveAuto.applying) return
      const s = String(value || '').trim()
      if (!s) {
        saveAuto.touched = false
        saveAuto.lastApplied = ''
        return
      }
      if (s === saveAuto.lastApplied) return
      saveAuto.touched = true
    },
  )

  function watchAutoFill() {
    watch(
      () => state.shareurl,
      (value) => {
        if (!props.modelValue || state.aggregate) return
        const url = String(value || '').trim()
        if (!url) {
          autoFill.loading = false
          return
        }
        const normalized = normalizeCloud189ShareUrl(url)
        if (normalized?.url && normalized.url !== url) {
          state.shareurl = normalized.url
          return
        }
        if (url === shareAuto.lastResolved) return
        if (shareAuto.timer) clearTimeout(shareAuto.timer)
        shareAuto.runId += 1
        const runId = shareAuto.runId
        autoFill.runId = runId
        autoFill.loading = true
        autoFill.text = '正在自动填写保存路径...'
        shareAuto.timer = setTimeout(async () => {
          try {
            await autoFillSavepath(runId)
          } catch {
            if (autoFill.runId === runId) autoFill.loading = false
            return
          }
          if (autoFill.runId === runId) autoFill.loading = false
        }, 800)
      },
    )

    watch(
      () => [state.taskname, state.tmdb_id, state.tmdb_media_type, state.account_choice] as const,
      () => {
        if (!props.modelValue || state.aggregate) return
        if (!String(state.shareurl || '').trim()) return
        if (saveAuto.timer) clearTimeout(saveAuto.timer)
        const runId = shareAuto.runId
        saveAuto.timer = setTimeout(() => {
          autoFillSavepath(runId).catch(() => {
            return
          })
        }, 350)
      },
    )
  }

  return {
    autoFill, cancelAutoFill, resetSavePath, watchAutoFill, createSaveDir,
    loadHint: getTmdbDetailForCurrent, hint: computed(driveSavepathHint),
  }
}
