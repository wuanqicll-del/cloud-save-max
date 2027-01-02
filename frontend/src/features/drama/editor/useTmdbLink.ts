import { fetchTMDBDetail } from '@/features/media/api'
import { fetchTMDBConfig } from '@/features/settings/tmdb'
import type { TMDBBrief } from '@/features/media/types'
import type { DramaEditorProps, DramaForm } from './dramaForm'
import { clone } from './dramaForm'
import { applyTmdbAirDates, replaceSeasonToken } from './tmdb'

type ApplyDefaultTemplate = (id: number, detail: any) => Promise<void>

const weekOptions = [
  { label: '一', value: 1 },
  { label: '二', value: 2 },
  { label: '三', value: 3 },
  { label: '四', value: 4 },
  { label: '五', value: 5 },
  { label: '六', value: 6 },
  { label: '日', value: 7 },
]

function normalizeWeekdays(value: any) {
  const arr = Array.isArray(value) ? value : []
  const days = arr.map((x) => Number(x)).filter((x) => x >= 1 && x <= 7)
  return Array.from(new Set(days)).sort((a, b) => a - b)
}

export function useTmdbLink(
  state: Pick<DramaForm, 'tmdb_id' | 'tmdb_media_type' | 'replace' | 'addition' | 'runweek_mode' | 'runweek'>,
  props: Pick<DramaEditorProps, 'modelValue'>,
) {
  const manualRunweekBackup = ref([] as number[])
  const autoRunweekDays = ref([] as number[])

  const tmdbLink = reactive({
    visible: false,
    loading: false,
    configured: true,
    type: 'tv' as 'movie' | 'tv',
    q: '' as string,
    year: '' as string,
    items: [] as TMDBBrief[],
    selectedId: 0,
    detailsById: {} as Record<number, any>,
    loadingById: {} as Partial<Record<number, Promise<void>>>,
  })

  function tmdbBindLabel() {
    const id = Number(state.tmdb_id) || 0
    const mt = String(state.tmdb_media_type || '').toLowerCase()
    if (id > 0 && (mt === 'movie' || mt === 'tv')) return `${mt} #${id}`
    return ''
  }

  async function applyRunweekFromTmdbUpdateWeekdays(tmdbId: number, mediaType: 'movie' | 'tv') {
    if (!props.modelValue) return
    if (!tmdbLink.configured) return
    if (mediaType !== 'tv') return
    const id = Number(tmdbId) || 0
    if (id <= 0) return
    try {
      const res: any = await fetchTMDBDetail('tv', id)
      const days = normalizeWeekdays(res?.episode_weekdays || res?.update_weekdays)
      autoRunweekDays.value = days
    } catch {
      return
    }
  }

  async function ensureTmdbLinkDetail(id: number) {
    const tmdbId = Number(id) || 0
    if (tmdbId <= 0) return
    const { detailsById, loadingById } = tmdbLink
    if (detailsById[tmdbId]) return
    // Confirming a search result can race its detail prefetch.
    loadingById[tmdbId] ??= fetchTMDBDetail(tmdbLink.type, tmdbId)
      .then((data) => { detailsById[tmdbId] = data.data || {} })
      .finally(() => { delete loadingById[tmdbId] })
    return loadingById[tmdbId]
  }

  async function applyTmdbAirDatesForPreset(id: number, selectDefaultTemplate: ApplyDefaultTemplate) {
    try {
      const res = await fetchTMDBDetail('tv', id)
      if (Number(state.tmdb_id) !== id || !props.modelValue) return
      const detail = res?.data || {}
      applyTmdbAirDates(state, detail)
      await selectDefaultTemplate(id, detail)
    } catch {
      return
    }
  }

  async function confirmTmdbLink(selectDefaultTemplate: ApplyDefaultTemplate) {
    const id = Number(tmdbLink.selectedId) || 0
    if (id <= 0) return
    const linkedType = tmdbLink.type
    state.tmdb_id = id
    state.tmdb_media_type = linkedType
    if (tmdbLink.type === 'tv' && tmdbLink.configured && state.runweek_mode === 'auto') {
      await applyRunweekFromTmdbUpdateWeekdays(id, 'tv')
    }
    if (tmdbLink.type === 'tv') {
      await ensureTmdbLinkDetail(id)
      const detail = tmdbLink.detailsById[id]
      replaceSeasonToken(state, detail)
      applyTmdbAirDates(state, detail)
      await selectDefaultTemplate(id, detail)
    }
    tmdbLink.visible = false
  }

  function clearTmdbLink() {
    state.tmdb_id = null
    state.tmdb_media_type = null
    state.runweek_mode = 'manual'
    autoRunweekDays.value = []
    ElMessage.success('已解除关联')
  }

  const autoRunweekText = computed(() => {
    const days = autoRunweekDays.value || []
    if (!days.length) return ''
    const map = new Map(weekOptions.map((x) => [x.value, x.label] as const))
    return days.map((d) => `周${map.get(Number(d) as any) || d}`).join('、')
  })

  const autoRunweekDisabled = computed(() => {
    if (!tmdbLink.configured) return true
    const mt = String(state.tmdb_media_type || '').toLowerCase()
    const id = Number(state.tmdb_id) || 0
    return mt !== 'tv' || id <= 0
  })

  function resetSchedule() {
    manualRunweekBackup.value = clone(state.runweek || [])
    autoRunweekDays.value = []
  }

  async function refreshSchedule() {
    try {
      const cfg = await fetchTMDBConfig()
      tmdbLink.configured = Boolean(cfg?.has_api_key)
    } catch {
      tmdbLink.configured = false
    }

    if (!tmdbLink.configured && state.runweek_mode === 'auto') {
      state.runweek_mode = 'manual'
    }

    if (state.runweek_mode === 'auto') {
      const id = Number(state.tmdb_id) || 0
      const mt = String(state.tmdb_media_type || '').toLowerCase()
      if (id > 0 && mt === 'tv') {
        applyRunweekFromTmdbUpdateWeekdays(id, 'tv')
      }
    }
  }

  function watchSchedule() {
    watch(
      () => state.runweek_mode,
      (mode) => {
        if (!props.modelValue) return
        if (mode === 'auto') {
          manualRunweekBackup.value = clone(state.runweek || [])
          state.runweek = []
          const id = Number(state.tmdb_id) || 0
          const mt = String(state.tmdb_media_type || '').toLowerCase()
          if (id > 0 && mt === 'tv') applyRunweekFromTmdbUpdateWeekdays(id, 'tv')
          return
        }
        autoRunweekDays.value = []
        if (!state.runweek.length && manualRunweekBackup.value.length) {
          state.runweek = clone(manualRunweekBackup.value)
        }
      },
    )

    watch(
      () => [state.tmdb_id, state.tmdb_media_type, state.runweek_mode, tmdbLink.configured] as const,
      ([idRaw, mtRaw, mode, configured]) => {
        if (!props.modelValue) return
        if (mode !== 'auto') return
        if (!configured) return
        const id = Number(idRaw) || 0
        const mt = String(mtRaw || '').toLowerCase()
        if (id > 0 && mt === 'tv') applyRunweekFromTmdbUpdateWeekdays(id, 'tv')
      },
    )
  }

  return {
    tmdbLink, ensureTmdbLinkDetail, tmdbBindLabel, applyTmdbAirDatesForPreset, confirmTmdbLink, clearTmdbLink,
    resetSchedule, refreshSchedule, watchSchedule, weekOptions, autoRunweekText, autoRunweekDisabled,
  }
}
