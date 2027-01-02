<script setup lang="ts">
import TmdbChoices from '@/features/media/TmdbChoices.vue'
import { searchTMDB } from '@/features/media/api'
import type { TMDBBrief } from '@/features/media/types'
import { sanitizeSuggestionQuery } from './dramaForm'
import type { useTmdbLink } from './useTmdbLink'

const props = defineProps<{
  tmdbLink: ReturnType<typeof useTmdbLink>['tmdbLink']
  ensureTmdbLinkDetail: (id: number) => Promise<void>
  isMobile: boolean
  taskname: string
  mediaType: string | null
}>()
const emit = defineEmits<{ confirm: [] }>()
const { tmdbLink, ensureTmdbLinkDetail } = props

function tvTotalEpisodesFromDetail(detail: any) {
  const n = detail?.number_of_episodes
  if (typeof n === 'number' && n > 0) return n
  const seasons = Array.isArray(detail?.seasons) ? detail.seasons : []
  const sum = seasons
    .filter((s: any) => s && typeof s === 'object' && Number(s.season_number) > 0)
    .reduce((acc: number, s: any) => acc + (Number(s.episode_count) || 0), 0)
  return sum > 0 ? sum : null
}

function tvAiredEpisodesFromDetail(detail: any, total: number | null) {
  const status = String(detail?.status || '').toLowerCase()
  if (status === 'ended' && typeof total === 'number' && total > 0) return total
  const last = detail?.last_episode_to_air
  if (!last || typeof last !== 'object') return null
  const seasonNumber = Number(last.season_number) || 0
  const episodeNumber = Number(last.episode_number) || 0
  if (seasonNumber <= 0 || episodeNumber <= 0) return null

  const seasons = Array.isArray(detail?.seasons) ? detail.seasons : []
  const prev = seasons
    .filter((s: any) => s && typeof s === 'object' && Number(s.season_number) > 0 && Number(s.season_number) < seasonNumber)
    .reduce((acc: number, s: any) => acc + (Number(s.episode_count) || 0), 0)
  const aired = prev + episodeNumber
  return aired > 0 ? aired : null
}

function tvProgressTextFromDetail(detail: any) {
  const seasons = typeof detail?.number_of_seasons === 'number' ? detail.number_of_seasons : null
  const total = tvTotalEpisodesFromDetail(detail)
  const aired = tvAiredEpisodesFromDetail(detail, total)
  const last = detail?.last_episode_to_air
  const lastSeason = Number(last?.season_number) || 0
  const lastEp = Number(last?.episode_number) || 0

  const parts: string[] = []
  if (seasons != null) parts.push(`季数：${seasons}`)
  if (total != null) parts.push(`总集数：${total}`)
  if (aired != null && total != null) parts.push(`已播：${aired}/${total}`)
  else if (aired != null) parts.push(`已播：${aired}`)
  if (lastSeason > 0 && lastEp > 0) parts.push(`当前到 S${lastSeason}E${lastEp}`)
  return parts.join(' · ')
}

function tmdbLinkRowProgress(row: any) {
  if (tmdbLink.type !== 'tv') return ''
  const id = Number(row?.id) || 0
  if (id <= 0) return ''
  const detail = tmdbLink.detailsById[id]
  if (detail) return tvProgressTextFromDetail(detail)
  if (tmdbLink.loadingById[id]) return '进度：加载中'
  return ''
}

async function openTmdbLinkDialog() {
  tmdbLink.visible = true
  tmdbLink.loading = false
  tmdbLink.configured = true
  tmdbLink.items = []
  tmdbLink.selectedId = 0
  tmdbLink.detailsById = {}
  tmdbLink.loadingById = {}
  const mt = String(props.mediaType || '').toLowerCase()
  tmdbLink.type = mt === 'movie' ? 'movie' : 'tv'
  tmdbLink.q = sanitizeSuggestionQuery(props.taskname)
  tmdbLink.year = ''
  if (tmdbLink.q.trim()) {
    await runTmdbLinkSearch()
  }
}

async function runTmdbLinkSearch() {
  const q = String(tmdbLink.q || '').trim()
  if (q.length < 1) return
  tmdbLink.loading = true
  try {
    const data = await searchTMDB({ q, type: tmdbLink.type, year: tmdbLink.year.trim() || undefined, page: 1 })
    tmdbLink.configured = Boolean(data.configured)
    if (!tmdbLink.configured) {
      ElMessage.warning('未配置 TMDB API Key')
      tmdbLink.items = []
      tmdbLink.selectedId = 0
      return
    }
    const list = data.items || []
    tmdbLink.items = list
    tmdbLink.detailsById = {}
    tmdbLink.loadingById = {}
    let picked: TMDBBrief | null = null
    const year = tmdbLink.year.trim()
    if (year) {
      const key = tmdbLink.type === 'movie' ? 'release_date' : 'first_air_date'
      picked = list.find((x: any) => String(x?.[key] || '').startsWith(year)) || null
    }
    picked = picked || list[0] || null
    tmdbLink.selectedId = Number(picked?.id) || 0
    const prefetch = list.slice(0, 6).map((x) => Number((x as any)?.id) || 0).filter((x) => x > 0)
    for (const id of prefetch) {
      ensureTmdbLinkDetail(id)
    }
  } catch (e: any) {
    ElMessage.error(e?.message || 'TMDB 搜索失败')
  } finally {
    tmdbLink.loading = false
  }
}

function selectMatch(id: number) {
  tmdbLink.selectedId = id
  if (id) ensureTmdbLinkDetail(id)
}

defineExpose({ open: openTmdbLinkDialog })
</script>

<template>
  <el-dialog v-model="tmdbLink.visible" title="关联 TMDB" :width="isMobile ? '94vw' : '680px'" append-to-body>
    <div v-loading="tmdbLink.loading" class="link-search">
      <div class="link-search__fields">
        <el-select v-model="tmdbLink.type" aria-label="影视类型">
          <el-option label="电视剧" value="tv" />
          <el-option label="电影" value="movie" />
        </el-select>
        <el-input v-model="tmdbLink.q" placeholder="关键词（默认使用任务名）" class="link-search__query" @keyup.enter="runTmdbLinkSearch" />
        <el-input v-model="tmdbLink.year" inputmode="numeric" placeholder="年份（可选）" @keyup.enter="runTmdbLinkSearch" />
        <el-button type="primary" :disabled="!tmdbLink.q.trim()" @click="runTmdbLinkSearch">搜索</el-button>
      </div>
      <div v-if="!tmdbLink.configured" class="drawer-form__hint">未配置 TMDB API Key。</div>
      <TmdbChoices v-else :items="tmdbLink.items" :selected-id="tmdbLink.selectedId" :media-type="tmdbLink.type" @select="selectMatch">
        <template #default="{ row }">
          <span v-if="tmdbLinkRowProgress(row)">{{ tmdbLinkRowProgress(row) }}</span>
        </template>
      </TmdbChoices>
      <div v-if="!tmdbLink.loading && tmdbLink.configured && !tmdbLink.items.length" class="drawer-form__hint">暂无结果。</div>
    </div>
    <template #footer>
      <el-button @click="tmdbLink.visible = false">取消</el-button>
      <el-button type="primary" :disabled="!tmdbLink.selectedId" @click="emit('confirm')">确定</el-button>
    </template>
  </el-dialog>
</template>

<style scoped src="./drawerFields.css"></style>

<style scoped>
.link-search { min-height: 110px; }
.link-search__fields { display: grid; grid-template-columns: 112px minmax(0, 1fr) 114px auto; gap: 8px; margin-bottom: 14px; }
@media (max-width: 767px) {
  .link-search__fields { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) auto; }
  .link-search__query { grid-area: 1 / 1 / 2 / -1; }
  .link-search__fields :deep(.el-button) { padding-inline: 11px; }
}
</style>
