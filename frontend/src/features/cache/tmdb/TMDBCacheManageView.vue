<script setup lang="ts">
import CloudIcon from '@/components/CloudIcon.vue'
import ActionMenu from '@/components/ActionMenu.vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import { fetchTMDBCacheList, purgeUnlinkedTMDBCache } from '@/features/cache/tmdb/api'
import { TASK_WRITE } from '@/constants/permissions'
import { useAuthStore } from '@/stores/auth'
import { useIsMobile } from '@/composables/useIsMobile'
import type { TMDBCacheListItem } from '@/features/cache/tmdb/types'
import CacheEntryActions from './CacheEntryActions.vue'
import CacheScheduler from './CacheScheduler.vue'
import CacheTools from './CacheTools.vue'
import { fmtTime } from './cacheTime'

const auth = useAuthStore()
const canWrite = computed(() => auth.permissions.includes(TASK_WRITE))
const isMobile = useIsMobile()
const activeTab = ref<'list' | 'tools' | 'scheduler'>('list')

const scheduler = useTemplateRef<InstanceType<typeof CacheScheduler>>('scheduler')
const tools = useTemplateRef<InstanceType<typeof CacheTools>>('tools')
const entry = useTemplateRef<InstanceType<typeof CacheEntryActions>>('entry')

type MediaType = '' | 'movie' | 'tv'

const loadingAll = ref(false)
const purgingUnlinked = ref(false)

const query = reactive({
  mediaType: '' as MediaType,
  keyword: '',
  status: '',
  expiredOnly: false,
})

const list = reactive({
  loading: false,
  configured: false,
  page: 1,
  pageSize: 20,
  total: 0,
  items: [] as TMDBCacheListItem[],
})

async function loadList() {
  list.loading = true
  try {
    const data = await fetchTMDBCacheList({
      page: list.page,
      page_size: list.pageSize,
      media_type: query.mediaType || undefined,
      q: query.keyword || undefined,
      status: query.status || undefined,
      expired_only: query.expiredOnly || undefined,
    })
    list.configured = Boolean(data.configured)
    list.total = Number(data.total || 0)
    list.items = data.items || []
  } finally {
    list.loading = false
  }
}

async function refreshAll() {
  loadingAll.value = true
  try {
    await Promise.all([scheduler.value?.loadScheduler(), loadList()])
  } finally {
    loadingAll.value = false
  }
}

function resetFilters() {
  query.mediaType = ''
  query.keyword = ''
  query.status = ''
  query.expiredOnly = false
  list.page = 1
  loadList()
}

function onSearch() {
  list.page = 1
  loadList()
}

async function runUnlinkedPurge() {
  if (!canWrite.value || purgingUnlinked.value) return
  const confirmed = await ElMessageBox.confirm(
    '将删除所有语言中未被任何任务引用的缓存，包括未过期的缓存，不受当前筛选条件限制。已停用任务引用的缓存也会保留。',
    '清理未关联缓存？',
    { type: 'warning', confirmButtonText: '确认清理', cancelButtonText: '取消', confirmButtonClass: 'el-button--danger' },
  ).catch(() => false)
  if (!confirmed) return
  purgingUnlinked.value = true
  try {
    const { deleted } = await purgeUnlinkedTMDBCache()
    ElMessage.success(`已清理 ${deleted} 条未关联缓存`)
    list.page = 1
    await loadList()
  } finally {
    purgingUnlinked.value = false
  }
}

watch(
  () => [query.mediaType, query.expiredOnly],
  () => {
    list.page = 1
    loadList()
  },
)

onMounted(refreshAll)

defineExpose({ refresh: refreshAll, busy: loadingAll })
</script>

<template>
  <section class="glass-panel manage-panel">
    <el-tabs v-model="activeTab" class="manage-tabs">
      <el-tab-pane :label="`缓存列表 ${list.total}`" name="list">
        <div class="manage-bar">
          <div class="manage-filters">
            <el-input v-model="query.keyword" clearable placeholder="搜索标题" @keyup.enter="onSearch">
              <template #prefix><CloudIcon name="search" :size="16" /></template>
            </el-input>
            <el-select v-model="query.mediaType" placeholder="全部类型" clearable>
              <el-option label="全部类型" value="" />
              <el-option label="电视剧" value="tv" />
              <el-option label="电影" value="movie" />
            </el-select>
            <el-input v-model="query.status" placeholder="状态（精确匹配）" clearable @keyup.enter="onSearch" />
            <el-checkbox v-model="query.expiredOnly">仅过期</el-checkbox>
          </div>
          <div class="manage-actions">
            <el-button type="primary" :loading="list.loading" @click="onSearch">查询</el-button>
            <el-button text :disabled="list.loading" @click="resetFilters">重置</el-button>
            <el-button v-if="canWrite" type="danger" plain :loading="purgingUnlinked" :disabled="list.loading || tools?.purging" @click="runUnlinkedPurge">
              清理未关联缓存
            </el-button>
          </div>
        </div>
        <el-alert v-if="!loadingAll && !list.configured" type="warning" :closable="false" title="TMDB 未配置，请先在系统设置中填写 API Key。" />

        <div v-if="isMobile" v-loading="list.loading">
          <div v-for="row in list.items" :key="`${row.media_type}-${row.tmdb_id}`" class="manage-row cache-row">
            <button type="button" class="cache-row__title" @click="entry?.openDrawer(row)">
              <strong class="manage-name">{{ row.display_title || row.original_title || '-' }}</strong>
              <span v-if="row.display_title && row.original_title && row.original_title !== row.display_title" class="manage-subtitle">{{ row.original_title }}</span>
              <span class="manage-subtitle">{{ row.media_type }} · {{ row.tmdb_id }}<template v-if="row.year"> · {{ row.year }}</template></span>
              <span class="manage-subtitle">到期 {{ fmtTime(row.expires_at) }}</span>
            </button>
            <div class="cache-row__state">
              <el-tag v-if="row.status" size="small" :type="row.fail_count ? 'danger' : 'info'">{{ row.status }}</el-tag>
              <span v-if="row.fail_count" class="manage-subtitle">失败 {{ row.fail_count }} 次</span>
            </div>
            <ActionMenu>
              <button type="button" class="icon-button" aria-label="缓存操作"><CloudIcon name="more" :size="18" /></button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item @click="entry?.openDrawer(row)">详情</el-dropdown-item>
                  <el-dropdown-item :disabled="!canWrite" @click="entry?.refreshRow(row)">刷新</el-dropdown-item>
                  <el-dropdown-item :disabled="!canWrite" @click="entry?.openTTLDialog(row)">设置 TTL</el-dropdown-item>
                  <el-dropdown-item :disabled="!canWrite" @click="entry?.openDeleteDialog(row)">删除</el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </ActionMenu>
          </div>
          <el-empty v-if="!list.loading && !list.items.length" description="暂无缓存" :image-size="64" />
        </div>
        <el-table v-else :data="list.items" v-loading="list.loading" empty-text="暂无缓存" @row-dblclick="entry?.openDrawer($event)">
          <el-table-column label="标题" min-width="170">
            <template #default="{ row }">
              <strong class="manage-name">{{ row.display_title || '-' }}<template v-if="row.year"> · {{ row.year }}</template></strong>
              <span v-if="row.original_title" class="manage-subtitle">{{ row.original_title }}</span>
            </template>
          </el-table-column>
          <el-table-column label="TMDB ID" min-width="100">
            <template #default="{ row }">
              <span>{{ row.tmdb_id }}</span>
              <div class="manage-subtitle">{{ row.media_type }}</div>
            </template>
          </el-table-column>
          <el-table-column label="状态" min-width="105">
            <template #default="{ row }">
              <span>{{ row.status || '-' }}</span>
              <div class="manage-subtitle">失败 {{ row.fail_count || 0 }} 次</div>
            </template>
          </el-table-column>
          <el-table-column label="过期时间" min-width="158">
            <template #default="{ row }">{{ fmtTime(row.expires_at) }}</template>
          </el-table-column>
          <el-table-column label="操作" width="206" fixed="right" align="right">
            <template #default="{ row }">
              <el-button link type="primary" @click="entry?.openDrawer(row)">详情</el-button>
              <el-button link :disabled="!canWrite" @click="entry?.refreshRow(row)">刷新</el-button>
              <el-button link :disabled="!canWrite" @click="entry?.openTTLDialog(row)">TTL</el-button>
              <el-button link type="danger" :disabled="!canWrite" @click="entry?.openDeleteDialog(row)">删除</el-button>
            </template>
          </el-table-column>
        </el-table>
        <div class="manage-pager">
          <el-pagination
            :size="isMobile ? 'small' : 'default'"
            :pager-count="isMobile ? 5 : 7"
            :layout="isMobile ? 'sizes, prev, pager, next' : 'total, sizes, prev, pager, next'"
            :page-size="list.pageSize"
            :page-sizes="[10, 20, 50, 100, 200]"
            :current-page="list.page"
            :total="list.total"
            @update:page-size="(v) => ((list.pageSize = v), (list.page = 1), loadList())"
            @update:current-page="(v) => ((list.page = v), loadList())"
          />
        </div>
      </el-tab-pane>

      <el-tab-pane label="工具" name="tools">
        <CacheTools ref="tools" :can-write="canWrite" :load-list="loadList" />
      </el-tab-pane>
      <el-tab-pane label="定时刷新" name="scheduler">
        <CacheScheduler ref="scheduler" :can-write="canWrite" />
      </el-tab-pane>
    </el-tabs>

    <CacheEntryActions ref="entry" :can-write="canWrite" :is-mobile="isMobile" :load-list="loadList" />
  </section>
</template>

<style scoped>
.cache-row {
  grid-template-columns: minmax(0, 1fr) auto auto;
  gap: 8px;
}
.cache-row__title {
  display: grid;
  gap: 3px;
  border: 0;
  background: transparent;
  padding: 0;
  text-align: left;
  cursor: pointer;
}
.cache-row__state {
  display: grid;
  justify-items: end;
  gap: 4px;
  max-width: 105px;
}
.cache-row__state .el-tag {
  white-space: normal;
  height: auto;
  max-width: 100%;
  overflow-wrap: anywhere;
  line-height: 1.5;
}
@media (max-width: 767px) {
  .manage-actions {
    width: 100%;
  }
  .manage-actions > .el-button--danger {
    margin-left: auto;
  }
}
</style>
