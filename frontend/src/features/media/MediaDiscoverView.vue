<script setup lang="ts">
import { ElMessage } from 'element-plus'
import CloudIcon from '@/components/CloudIcon.vue'
import PageHeading from '@/components/PageHeading.vue'
import { useIsMobile } from '@/composables/useIsMobile'
import MediaDetailDrawer from './MediaDetailDrawer.vue'
import MediaTaskActions from './MediaTaskActions.vue'
import { bestTitle, tmdbThumbnail } from './matching'
import { fetchDoubanCategories, fetchDoubanList, searchTMDB } from '@/features/media/api'
import { TASK_WRITE } from '@/constants/permissions'
import { useAuthStore } from '@/stores/auth'
import type { DoubanCategory, DoubanListItem, TMDBBrief } from '@/features/media/types'
import { useBackStep } from '@/router/mobileBack'

const isMobile = useIsMobile()
const auth = useAuthStore()
const canWrite = computed(() => auth.permissions.includes(TASK_WRITE))
const details = ref<InstanceType<typeof MediaDetailDrawer>>()
const taskActions = ref<InstanceType<typeof MediaTaskActions>>()

const categories = ref<DoubanCategory[]>([])
const categoriesLoading = ref(false)

const filters = reactive({
  main: '',
  sub: '',
})

const listState = reactive({
  loading: false,
  start: 0,
  limit: 20,
  total: 0,
  tmdbConfigured: false,
  notice: '' as string | null,
  isMockData: null as boolean | null,
  mockReason: '' as string | null,
})

const items = ref<DoubanListItem[]>([])

const searchState = reactive({
  q: '',
  loading: false,
  configured: false,
  checked: false,
})
const searchItems = ref<TMDBBrief[]>([])
const searchPager = reactive({
  page: 1,
  totalPages: 0,
  totalResults: 0,
  pageSize: 20,
})

const viewMode = ref<'douban' | 'tmdb'>('douban')

const currentCategory = computed(() => categories.value.find((c) => c.key === filters.main) || null)
const subOptions = computed(() => currentCategory.value?.subs || [])

function bestDoubanPoster(item: { pic?: { normal?: string | null } | null }) {
  const url = String(item.pic?.normal || '').trim()
  if (!url) return ''
  if (!/^https?:\/\//i.test(url)) return url
  return `/api/media/proxy-image?url=${encodeURIComponent(url)}`
}

async function loadCategories() {
  categoriesLoading.value = true
  try {
    const data = await fetchDoubanCategories()
    categories.value = data.categories || []
    if (!filters.main && categories.value.length) {
      filters.main = categories.value[0].key
      filters.sub = String(categories.value[0].subs?.[0]?.key || '')
    }
  } finally {
    categoriesLoading.value = false
  }
}

async function loadDoubanList() {
  if (!filters.main) return
  listState.loading = true
  try {
    const data = await fetchDoubanList({
      main_category: filters.main,
      sub_category: filters.sub,
      start: listState.start,
      limit: listState.limit,
    })
    items.value = data.items || []
    listState.total = Number(data.total) || 0
    listState.tmdbConfigured = Boolean(data.tmdb_configured)
    listState.notice = data.notice ?? null
    listState.isMockData = data.is_mock_data ?? null
    listState.mockReason = data.mock_reason ?? null
  } finally {
    listState.loading = false
  }
}

function onCategoryChange() {
  const subs = subOptions.value
  const has = subs.some((s) => s.key === filters.sub)
  if (!has) filters.sub = String(subs[0]?.key || '')
  listState.start = 0
  viewMode.value = 'douban'
  loadDoubanList()
}

function onPageChange(page: number) {
  listState.start = (page - 1) * listState.limit
  viewMode.value = 'douban'
  loadDoubanList()
}

const currentPage = computed(() => Math.floor(listState.start / listState.limit) + 1)

async function runSearch(page: number) {
  const q = String(searchState.q || '').trim()
  if (!q) return
  searchState.loading = true
  try {
    const data = await searchTMDB({ q, type: 'multi', page })
    searchState.configured = Boolean(data.configured)
    searchState.checked = true
    searchPager.page = Number(data.page) || page
    searchPager.totalPages = Number(data.total_pages) || 0
    searchPager.totalResults = Number(data.total_results) || 0
    searchItems.value = data.items || []
    if (!searchState.configured) {
      ElMessage.warning('未配置 TMDB API Key')
    }
  } catch (e: any) {
    searchState.checked = true
    ElMessage.error(e?.message || '搜索失败')
  } finally {
    searchState.loading = false
  }
}

async function doSearch() {
  const q = String(searchState.q || '').trim()
  if (!q) {
    viewMode.value = 'douban'
    searchItems.value = []
    searchPager.page = 1
    searchPager.totalPages = 0
    searchPager.totalResults = 0
    searchState.checked = false
    return
  }
  searchPager.page = 1
  await runSearch(1)
  viewMode.value = 'tmdb'
}

async function onSearchPageChange(page: number) {
  searchPager.page = page
  viewMode.value = 'tmdb'
  await runSearch(page)
}

const isTmdbMode = computed(() => viewMode.value === 'tmdb')
useBackStep(() => isTmdbMode.value, backToDiscovery)

onMounted(async () => {
  await loadCategories()
  await loadDoubanList()
})

const cards = computed(() => isTmdbMode.value
  ? searchItems.value.map((row) => ({
      key: `tmdb-${row.media_type}-${row.id ?? bestTitle(row)}`,
      title: bestTitle(row) || '未命名',
      subtitle: row.media_type === 'movie' ? row.release_date : row.first_air_date,
      poster: tmdbThumbnail(row.poster_path),
      score: row.vote_average,
      open: () => details.value?.openDetailByBrief(row),
      add: () => taskActions.value?.oneClickAddFromTmdbRow(row),
    }))
  : items.value.map((row) => ({
      key: `douban-${row.id}`,
      title: row.title,
      subtitle: row.card_subtitle,
      poster: bestDoubanPoster(row),
      score: row.rating?.value,
      open: () => details.value?.openDetailFromDouban(row),
      add: () => taskActions.value?.showTmdbPickForDouban(row),
    })))
const busy = computed(() => isTmdbMode.value ? searchState.loading : categoriesLoading.value || listState.loading)
const total = computed(() => isTmdbMode.value ? searchPager.totalResults : listState.total)
const canAdd = computed(() => isTmdbMode.value ? searchState.configured : listState.tmdbConfigured)

function backToDiscovery() {
  searchState.q = ''
  doSearch()
}
</script>

<template>
  <div class="shell-page discover">
    <PageHeading title="影视发现">
      <template #meta>
        <span class="discover__source">{{ isTmdbMode ? 'TMDB 搜索' : '豆瓣榜单' }}</span>
      </template>
      <template v-if="isTmdbMode" #actions>
        <el-button @click="backToDiscovery">
          <CloudIcon name="compass" :size="17" />返回榜单
        </el-button>
      </template>
    </PageHeading>

    <section class="cinema" aria-label="影视列表">
      <div class="cinema-top">
        <div v-if="isTmdbMode" class="result-summary" role="status">
          搜索结果 <span>{{ total }} 部</span>
        </div>
        <nav v-else class="rail categories" aria-label="榜单分类">
          <button
            v-for="category in categories" :key="category.key" type="button"
            :aria-pressed="filters.main === category.key" :disabled="categoriesLoading"
            @click="filters.main = category.key; onCategoryChange()"
          >{{ category.label }}</button>
        </nav>
        <form class="movie-search" role="search" @submit.prevent="doSearch">
          <el-input v-model="searchState.q" clearable placeholder="搜索 TMDB 电影、剧集" aria-label="搜索 TMDB 电影、剧集" @clear="backToDiscovery">
            <template #prefix><CloudIcon name="search" :size="17" /></template>
          </el-input>
          <el-button native-type="submit" type="primary" :loading="searchState.loading">搜索</el-button>
        </form>
      </div>
      <nav v-if="!isTmdbMode && subOptions.length" class="rail subcategories" aria-label="筛选地区或类型">
        <button
          v-for="sub in subOptions" :key="sub.key" type="button" :disabled="categoriesLoading"
          :aria-pressed="filters.sub === sub.key" @click="filters.sub = sub.key; onCategoryChange()"
        >{{ sub.label }}</button>
      </nav>
      <div v-if="isTmdbMode && searchState.checked && !searchState.configured" class="notice" role="status">未配置 TMDB，无法搜索。</div>
      <div v-else-if="!isTmdbMode && (listState.notice || listState.isMockData)" class="notice" role="status">
        <div v-if="listState.notice">{{ listState.notice }}</div>
        <div v-if="listState.isMockData">当前为模拟数据：{{ listState.mockReason || '豆瓣接口不可用' }}</div>
      </div>

      <div v-loading="busy" class="poster-grid" :aria-busy="busy">
        <article v-for="card in cards" :key="card.key" class="poster-card">
          <button type="button" class="poster-card__detail" :aria-label="`查看《${card.title}》详情`" @click="card.open">
            <span class="poster-card__cover">
              <span class="poster-card__placeholder"><CloudIcon name="film" :size="30" />暂无海报</span>
              <el-image v-if="card.poster" :src="card.poster" :alt="card.title" fit="cover" class="poster-card__img">
                <template #error><span /></template>
              </el-image>
              <span v-if="card.score != null" class="poster-card__rating"><span aria-hidden="true">★</span>{{ Number(card.score).toFixed(1) }}</span>
            </span>
            <span class="poster-card__title" :title="card.title">{{ card.title }}</span>
            <span class="poster-card__sub" :title="card.subtitle || ''">{{ card.subtitle }}</span>
          </button>
          <button
            v-if="canWrite" type="button" class="poster-card__add" :disabled="!canAdd"
            :aria-label="`一键添加任务：${card.title}`" :title="canAdd ? '一键添加任务' : '请先配置 TMDB'" @click="card.add"
          ><CloudIcon name="plus" :size="19" /></button>
        </article>
        <div v-if="!busy && !cards.length" class="empty" role="status">
          <CloudIcon name="film" :size="32" />
          {{ isTmdbMode ? '没有找到匹配的影视' : '暂无影视，试试其他分类' }}
        </div>
      </div>

      <div v-if="!isTmdbMode || total > 0" class="pager">
        <el-pagination
          background layout="prev, pager, next" :size="isMobile ? 'small' : 'default'" :pager-count="isMobile ? 5 : 7"
          :current-page="isTmdbMode ? searchPager.page : currentPage"
          :page-size="isTmdbMode ? searchPager.pageSize : listState.limit" :total="total"
          :disabled="isTmdbMode && searchState.loading" @current-change="isTmdbMode ? onSearchPageChange($event) : onPageChange($event)"
        />
      </div>
    </section>

    <MediaDetailDrawer ref="details" :configured="listState.tmdbConfigured" :media-type="currentCategory?.media_type">
      <template v-if="canWrite" #actions="{ brief, close }">
        <el-button type="primary" @click="close(); taskActions?.oneClickAddFromTmdbRow(brief)">
          <CloudIcon name="plus" :size="18" />添加追剧
        </el-button>
      </template>
    </MediaDetailDrawer>
    <MediaTaskActions ref="taskActions" :configured="listState.tmdbConfigured" :media-type="currentCategory?.media_type" />
  </div>
</template>

<style scoped>
.discover, .cinema, .poster-card, .rail { min-width: 0; }
.discover__source { display: inline-flex; gap: 9px; align-items: center; color: var(--text-secondary); font-size: 13px; }
.discover__source::before { content: ''; width: 7px; height: 7px; border-radius: 50%; background: var(--accent); box-shadow: 0 0 0 4px var(--tint); }
.cinema {
  --gutter: clamp(18px, 1.7vw, 28px);
  background: var(--panel-bg);
  border: 1px solid var(--panel-border);
  border-radius: var(--panel-radius);
  padding: 0 var(--gutter) var(--gutter);
}
.cinema-top { display: flex; align-items: center; justify-content: space-between; gap: 18px; border-bottom: 1px solid var(--panel-border); }
.rail { display: flex; align-items: center; overflow-x: auto; scrollbar-width: thin; scrollbar-color: var(--panel-border) transparent; }
.rail button, .poster-card button {
  appearance: none;
  margin: 0;
  border: 0;
  padding: 0;
  font: inherit;
  color: inherit;
  background: transparent;
  cursor: pointer;
}
.rail button { flex: none; position: relative; white-space: nowrap; }
.rail button:focus-visible { outline-offset: -2px; }
.categories { gap: 26px; color: var(--text-secondary); font-size: 15px; }
.categories button { padding: 22px 0; line-height: 22px; }
.categories button[aria-pressed=true] { font-weight: 650; color: var(--accent); }
.categories button[aria-pressed=true]::after { content: ''; position: absolute; inset: auto 0 0; height: 3px; background: currentColor; border-radius: 3px 3px 0 0; }
.subcategories { gap: 6px; padding-top: 16px; font-size: 13px; color: var(--text-secondary); }
.subcategories button { padding: 6px 14px; border-radius: 8px; }
.subcategories button[aria-pressed=true] { color: var(--accent); font-weight: 650; background: var(--tint); }
.movie-search { display: flex; flex: 0 1 342px; min-width: 255px; margin: 14px 0; gap: 8px; }
.movie-search :deep(.el-input) { min-width: 0; }
.result-summary { display: flex; align-items: center; gap: 8px; font-weight: 650; color: var(--ink); }
.result-summary span { font-weight: 500; font-size: 13px; color: var(--muted); }
.notice { color: var(--text-secondary); font-size: 13px; line-height: 1.6; overflow-wrap: anywhere; background: var(--surface-soft); padding: 8px 12px; margin-top: 14px; border-radius: 9px; }
.poster-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(152px, 1fr)); gap: 24px clamp(14px, 1.35vw, 24px); min-height: 180px; margin-top: 20px; }
.poster-card { position: relative; }
.poster-card .poster-card__detail { display: block; width: 100%; text-align: left; border-radius: 12px; }
.poster-card__cover {
  display: block;
  position: relative;
  aspect-ratio: 2 / 3;
  overflow: hidden;
  border-radius: 12px;
  background: linear-gradient(150deg, var(--tint), var(--surface-soft));
  box-shadow: inset 0 0 0 1px var(--panel-border);
}
.poster-card__placeholder, .empty { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 10px; font-size: 13px; color: var(--muted); }
.poster-card__placeholder, .poster-card__img { position: absolute; inset: 0; width: 100%; height: 100%; }
.poster-card__img { transition: transform .24s var(--island-ease); }
.poster-card__rating {
  display: flex;
  align-items: center;
  gap: 3px;
  position: absolute;
  bottom: 8px;
  left: 8px;
  padding: 3px 6px;
  background: rgba(12, 31, 36, .78);
  border-radius: 6px;
  font-size: 12px;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
  color: #fff;
}
.poster-card__rating span { color: #ffcf67; }
.poster-card .poster-card__add {
  display: grid;
  place-items: center;
  position: absolute;
  top: 8px;
  right: 8px;
  width: 33px;
  height: 33px;
  border-radius: 50%;
  background: rgba(12, 31, 36, .70);
  color: white;
  border: 1px solid rgba(255,255,255,.45);
  transition: background .18s var(--island-ease);
}
.poster-card .poster-card__add:disabled { opacity: .52; cursor: not-allowed; }
.poster-card__title, .poster-card__sub { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.poster-card__title { color: var(--ink); font-size: 15px; line-height: 1.4; font-weight: 650; margin-top: 10px; }
.poster-card__sub { color: var(--text-secondary); font-size: 12px; margin-top: 4px; line-height: 1.5; }
.empty { grid-column: 1 / -1; }
.pager { display: flex; justify-content: center; padding-top: 24px; }
@media (hover: hover) {
  .rail button:hover, .poster-card__detail:hover .poster-card__title { color: var(--accent); }
  .poster-card__detail:hover .poster-card__img { transform: scale(1.035); }
  .poster-card .poster-card__add:not(:disabled):hover { background: var(--accent); }
}
@media (max-width: 1140px) {
  .movie-search { flex: none; width: min(100%, 280px); }
  .categories { gap: 20px; }
  .poster-grid { grid-template-columns: repeat(auto-fill, minmax(128px, 1fr)); }
}
@media (max-width: 767px) {
  .cinema { padding: 0; border: none; background: transparent; }
  .cinema-top { display: grid; gap: 3px; grid-template-columns: minmax(0, 1fr); }
  .movie-search { grid-row: 1; width: 100%; min-width: 0; margin: 0; }
  .movie-search :deep(.el-button) { min-height: 38px; }
  .rail { scrollbar-width: none; }
  .categories { gap: 18px; font-size: 14px; }
  .categories button { padding: 12px 0; }
  .subcategories { gap: 4px; padding-top: 10px; }
  .subcategories button { padding: 6px 11px; }
  .result-summary { padding: 12px 0; }
  .poster-grid { grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 17px 10px; margin-top: 14px; }
  .poster-card__cover { border-radius: 10px; }
  .poster-card__title { margin-top: 7px; font-size: 14px; }
  .poster-card__sub { font-size: 11px; margin-top: 2px; }
  .poster-card .poster-card__add { top: 5px; right: 5px; width: 31px; height: 31px; }
  .poster-card__rating { bottom: 5px; left: 5px; font-size: 11px; padding: 2px 5px; }
  .pager :deep(.el-pagination) { --el-pagination-button-width: 25px; }
  .pager :deep(.el-pagination.is-background .el-pager li) { margin: 0 2px; }
}
@media (max-width: 510px) { .poster-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
@media (max-width: 359px) { .poster-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (prefers-reduced-motion: reduce) { .poster-card__img { transition: none; } }
</style>
