<script setup lang="ts">
import { ElMessage } from 'element-plus'
import CloudIcon from '@/components/CloudIcon.vue'
import { useIsMobile } from '@/composables/useIsMobile'
import type { DoubanListItem, TMDBBrief } from './types'
import { fetchTMDBDetail, searchTMDB } from './api'
import { matchByYear, normalizeDoubanTitleForTMDBSearch, tmdbThumbnail } from './matching'

const props = defineProps<{ configured: boolean; mediaType?: string }>()
const isMobile = useIsMobile()

const detail = reactive({
  visible: false,
  loading: false,
  mediaType: '' as 'movie' | 'tv' | '',
  tmdbId: 0,
  data: {} as Record<string, any>,
  updateWeekdays: [] as number[],
})

async function openDetailByBrief(brief: TMDBBrief) {
  const mt = String(brief.media_type || '').trim().toLowerCase()
  if (mt !== 'movie' && mt !== 'tv') {
    ElMessage.warning('不支持的媒体类型')
    return
  }
  if (!brief.id) {
    ElMessage.warning('缺少 TMDB ID')
    return
  }
  detail.visible = true
  detail.loading = true
  detail.mediaType = mt
  detail.tmdbId = brief.id
  detail.data = {}
  detail.updateWeekdays = []
  try {
    const data = await fetchTMDBDetail(mt, brief.id)
    detail.data = data.data || {}
    detail.updateWeekdays = Array.isArray((data as any).update_weekdays) ? ((data as any).update_weekdays as any) : []
  } finally {
    detail.loading = false
  }
}

async function openDetailFromDouban(row: DoubanListItem) {
  if (!props.configured) {
    ElMessage.warning('未配置 TMDB API Key，无法获取 TMDB 详情')
    return
  }

  const mediaType = String(props.mediaType || '').trim().toLowerCase()
  const type = mediaType === 'movie' ? 'movie' : 'tv'
  const title = String(row.title || '').trim()
  const year = String(row.year || '').trim()
  if (!title) {
    ElMessage.warning('缺少标题')
    return
  }
  const searchTitle = normalizeDoubanTitleForTMDBSearch(title) || title

  detail.visible = true
  detail.loading = true
  detail.mediaType = type
  detail.tmdbId = 0
  detail.data = {}

  try {
    const data = await searchTMDB({ q: searchTitle, type: type, year: year || undefined, page: 1 })
    if (!data.configured) {
      ElMessage.warning('未配置 TMDB API Key')
      return
    }
    const list = data.items || []
    if (!list.length) {
      ElMessage.warning('未匹配到 TMDB 条目')
      return
    }
    await openDetailByBrief(matchByYear(list, type, year))
  } finally {
    detail.loading = false
  }
}

const detailTitle = computed(() => {
  const d = detail.data || {}
  if (detail.mediaType === 'movie') return String(d.title || d.original_title || '详情')
  if (detail.mediaType === 'tv') return String(d.name || d.original_name || '详情')
  return '详情'
})

const detailPoster = computed(() => tmdbThumbnail(detail.data?.poster_path))

const tvSeasons = computed(() => {
  const seasons = (detail.data as any)?.seasons
  if (!Array.isArray(seasons)) return []
  return seasons.filter((s: any) => typeof s === 'object' && s && Number(s.season_number) > 0)
})

const tvTotalEpisodes = computed(() => {
  const n = (detail.data as any)?.number_of_episodes
  if (typeof n === 'number') return n
  const sum = tvSeasons.value.reduce((acc: number, s: any) => acc + (Number(s.episode_count) || 0), 0)
  return sum || null
})

const tvLastEpisodeToAir = computed(() => {
  const last = (detail.data as any)?.last_episode_to_air
  if (!last || typeof last !== 'object') return null
  const seasonNumber = Number(last.season_number) || 0
  const episodeNumber = Number(last.episode_number) || 0
  if (seasonNumber <= 0 || episodeNumber <= 0) return null
  return {
    season_number: seasonNumber,
    episode_number: episodeNumber,
    name: String(last.name || ''),
    air_date: String(last.air_date || ''),
  }
})

const tvAiredEpisodes = computed(() => {
  const total = tvTotalEpisodes.value
  const status = String((detail.data as any)?.status || '').toLowerCase()
  if (status === 'ended' && typeof total === 'number' && total > 0) return total

  const last = tvLastEpisodeToAir.value
  if (!last) return null

  const prev = tvSeasons.value
    .filter((s: any) => Number(s.season_number) > 0 && Number(s.season_number) < last.season_number)
    .reduce((acc: number, s: any) => acc + (Number(s.episode_count) || 0), 0)
  const aired = prev + last.episode_number
  return aired > 0 ? aired : null
})

const tvProgressText = computed(() => {
  if (detail.mediaType !== 'tv') return ''
  const aired = tvAiredEpisodes.value
  const total = tvTotalEpisodes.value
  if (aired != null && total != null) return `已播：${aired}/${total}`
  if (aired != null) return `已播：${aired}`
  if (total != null) return `总集数：${total}`
  return ''
})

const tvUpdateText = computed(() => {
  if (detail.mediaType !== 'tv') return ''
  const days = Array.isArray(detail.updateWeekdays) ? detail.updateWeekdays : []
  const uniq = Array.from(new Set(days.map((x) => Number(x)).filter((x) => x >= 1 && x <= 7)))
  uniq.sort((a, b) => a - b)
  if (!uniq.length) return ''
  const map: Record<number, string> = { 1: '一', 2: '二', 3: '三', 4: '四', 5: '五', 6: '六', 7: '日' }
  const label = uniq.map((x) => map[x] || String(x)).join('、')
  return `周${label}更新`
})

const selectedBrief = computed<TMDBBrief | null>(() => {
  if (!detail.tmdbId || !detail.mediaType || !Object.keys(detail.data).length) return null
  return { ...detail.data, id: detail.tmdbId, media_type: detail.mediaType }
})

function closeDetail() {
  detail.visible = false
}

defineExpose({ openDetailByBrief, openDetailFromDouban })
</script>

<template>
  <el-drawer v-model="detail.visible" title="影视详情" :size="isMobile ? '100%' : '544px'">
    <div v-loading="detail.loading" class="detail">
      <template v-if="selectedBrief">
        <div class="detail__top">
          <div class="detail__poster">
            <CloudIcon name="film" :size="34" />
            <el-image v-if="detailPoster" :src="detailPoster" fit="cover" :alt="detailTitle">
              <template #error><span /></template>
            </el-image>
          </div>
          <div class="detail__meta">
            <div class="detail__type">
              <span>{{ detail.mediaType === 'movie' ? '电影' : '电视剧' }}</span>
              <strong v-if="detail.data.vote_average != null">★ {{ Number(detail.data.vote_average).toFixed(1) }}</strong>
            </div>
            <h2>{{ detailTitle }}</h2>
            <span>{{ detail.mediaType === 'movie' ? detail.data.release_date : detail.data.first_air_date }}</span>
            <span v-if="detail.data.genres?.length">{{ detail.data.genres.map((g: any) => g.name).filter(Boolean).join(' / ') }}</span>
            <span v-if="detail.mediaType === 'tv'" class="detail__totals">
              <span v-if="detail.data.number_of_seasons != null">共 {{ detail.data.number_of_seasons }} 季</span>
              <span v-if="tvTotalEpisodes != null">{{ tvTotalEpisodes }} 集</span>
            </span>
          </div>
        </div>
        <div v-if="detail.mediaType === 'tv' && (tvProgressText || tvUpdateText)" class="progress-summary">
          <div class="progress-summary__line">
            <strong v-if="tvProgressText">{{ tvProgressText }}</strong>
            <span v-if="tvLastEpisodeToAir">更新至 S{{ tvLastEpisodeToAir.season_number }}E{{ tvLastEpisodeToAir.episode_number }}</span>
            <span v-if="tvUpdateText" class="progress-summary__date"><CloudIcon name="time" :size="15" />{{ tvUpdateText }}</span>
          </div>
          <el-progress v-if="tvAiredEpisodes != null && tvTotalEpisodes" :percentage="Math.min(100, tvAiredEpisodes / tvTotalEpisodes * 100)" :show-text="false" :stroke-width="5" />
        </div>
        <section v-if="detail.data.overview">
          <h3>剧情简介</h3>
          <p>{{ detail.data.overview }}</p>
        </section>
        <section v-if="detail.mediaType === 'tv' && tvSeasons.length">
          <h3>分季信息</h3>
          <div v-for="season in tvSeasons" :key="season.season_number" class="season-row">
            <span class="season-row__number">S{{ String(season.season_number).padStart(2, '0') }}</span>
            <div>
              <strong>{{ season.name || `第 ${season.season_number} 季` }}</strong>
              <div v-if="season.air_date" class="season-row__date">{{ season.air_date }} 首播</div>
            </div>
            <span v-if="season.episode_count != null">{{ season.episode_count }} 集</span>
          </div>
        </section>
      </template>
      <el-empty v-else-if="!detail.loading" description="暂无 TMDB 详情" />
    </div>
    <template v-if="$slots.actions && selectedBrief && !detail.loading" #footer>
      <slot name="actions" :brief="selectedBrief" :close="closeDetail" />
    </template>
  </el-drawer>
</template>

<style scoped>
.detail { display: grid; gap: 22px; min-height: 220px; align-content: start; color: var(--ink); overflow-wrap: anywhere; }
.detail__top { display: grid; grid-template-columns: minmax(88px, 31%) minmax(0, 1fr); gap: clamp(14px, 4vw, 22px); align-items: center; }
.detail__poster { position: relative; aspect-ratio: 2/3; border-radius: 14px; overflow: hidden; display: grid; place-items: center; background: var(--surface-soft); color: var(--muted); }
.detail__poster :deep(.el-image) { position: absolute; inset: 0; width: 100%; height: 100%; }
.detail__meta { display: flex; flex-direction: column; gap: 6px; font-size: 13px; color: var(--text-secondary); line-height: 1.55; }
h2, h3, p { margin: 0; }
h2 { color: var(--ink); font-size: clamp(20px, 5vw, 25px); line-height: 1.3; }
h3 { font-size: 16px; margin-bottom: 10px; }
p { white-space: pre-wrap; font-size: 14px; line-height: 1.9; color: var(--text-secondary); }
.detail__type, .detail__totals, .progress-summary__line, .progress-summary__date { display: flex; align-items: center; flex-wrap: wrap; gap: 6px 10px; }
.detail__type span, .season-row__number { font-weight: 650; background: var(--tint); color: var(--accent); border-radius: 6px; font-size: 12px; padding: 3px 8px; }
.detail__type strong { color: var(--el-color-warning); }
.progress-summary { display: grid; gap: 12px; border-radius: 12px; padding: 14px; background: var(--tint); font-size: 13px; }
.progress-summary strong, .progress-summary__date { color: var(--accent); }
.progress-summary__date { gap: 5px; }
.season-row { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 12px; align-items: center; border-top: 1px solid var(--panel-border); padding: 13px 0; font-size: 13px; font-variant-numeric: tabular-nums; }
.season-row__date { margin-top: 5px; color: var(--text-secondary); font-size: 12px; }
@media (max-width: 767px) {
  .detail__top { grid-template-columns: minmax(84px, 34%) minmax(0, 1fr); align-items: start; }
  .detail__meta { font-size: 12px; gap: 5px; }
  .detail { gap: 18px; }
}
</style>
