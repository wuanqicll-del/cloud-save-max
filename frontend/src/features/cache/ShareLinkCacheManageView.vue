<script setup lang="ts">
import CloudIcon from '@/components/CloudIcon.vue'
import ShareLinkRows from './ShareLinkRows.vue'
import ActionMenu from '@/components/ActionMenu.vue'
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import {
  clearInvalidShareLinks,
  clearSharePreviewBatchMemoryCache,
  deleteInvalidShareLink,
  deleteSharePreviewBatchCacheItem,
  fetchInvalidShareLinksList,
  fetchSharePreviewBatchCacheList,
  purgeSharePreviewBatchCache,
} from '@/features/cache/shareLinks'
import { useIsMobile } from '@/composables/useIsMobile'
import { TASK_WRITE } from '@/constants/permissions'
import { useAuthStore } from '@/stores/auth'
import type { InvalidShareLinkListItem, SharePreviewBatchCacheListItem } from '@/features/cache/shareLinks'

const auth = useAuthStore()
const isMobile = useIsMobile()
const canWrite = computed(() => auth.permissions.includes(TASK_WRITE))

const activeTab = ref<'cache' | 'invalid'>('cache')

const cache = reactive({
  loading: false,
  items: [] as SharePreviewBatchCacheListItem[],
  total: 0,
  query: {
    page: 1,
    page_size: 20,
    q: '',
    drive_type: '',
    ok: 'all' as 'all' | 'ok' | 'fail',
    expired_only: false,
  },
})

const invalid = reactive({
  loading: false,
  items: [] as InvalidShareLinkListItem[],
  total: 0,
  query: {
    page: 1,
    page_size: 20,
    q: '',
    drive_type: '',
  },
})

const cacheOkParam = computed(() => {
  if (cache.query.ok === 'ok') return true
  if (cache.query.ok === 'fail') return false
  return undefined
})

async function loadCache() {
  cache.loading = true
  try {
    const data = await fetchSharePreviewBatchCacheList({
      page: cache.query.page,
      page_size: cache.query.page_size,
      q: cache.query.q || undefined,
      drive_type: cache.query.drive_type || undefined,
      ok: cacheOkParam.value,
      expired_only: cache.query.expired_only || undefined,
    })
    cache.items = data.items || []
    cache.total = data.total || 0
  } finally {
    cache.loading = false
  }
}

async function loadInvalid() {
  invalid.loading = true
  try {
    const data = await fetchInvalidShareLinksList({
      page: invalid.query.page,
      page_size: invalid.query.page_size,
      q: invalid.query.q || undefined,
      drive_type: invalid.query.drive_type || undefined,
    })
    invalid.items = data.items || []
    invalid.total = data.total || 0
  } finally {
    invalid.loading = false
  }
}

async function refreshActive() {
  if (activeTab.value === 'invalid') {
    await loadInvalid()
  } else {
    await loadCache()
  }
}

async function handleDeleteCacheItem(shareurl: string) {
  if (!canWrite.value) return
  const out = await deleteSharePreviewBatchCacheItem({ shareurl })
  ElMessage.success(`已删除 ${out.deleted || 0} 条`)
  await loadCache()
}

async function handleDeleteInvalidItem(shareurl: string) {
  if (!canWrite.value) return
  const out = await deleteInvalidShareLink({ shareurl })
  ElMessage.success(`已删除 ${out.deleted || 0} 条`)
  await loadInvalid()
}

async function handlePurgeExpired() {
  if (!canWrite.value) return
  const out = await purgeSharePreviewBatchCache({ expired_only: true, retention_seconds: 0 })
  ElMessage.success(`已清理 ${out.deleted || 0} 条过期缓存`)
  await loadCache()
}

async function handlePurgeRetention() {
  if (!canWrite.value) return
  const out = await purgeSharePreviewBatchCache({ expired_only: false, retention_seconds: 0 })
  ElMessage.success(`已清理 ${out.deleted || 0} 条历史缓存`)
  await loadCache()
}

async function handleClearMemoryCache() {
  if (!canWrite.value) return
  const out = await clearSharePreviewBatchMemoryCache()
  if (out.cleared) ElMessage.success('已清空进程内缓存（仅对当前后端进程生效）')
}

async function handleClearInvalidAll() {
  if (!canWrite.value) return
  await ElMessageBox.confirm('确认清空所有“永久异常 shareurl”？这会影响资源搜索/修复的失效过滤。', '清空确认', {
    type: 'warning',
    confirmButtonText: '清空',
    cancelButtonText: '取消',
  })
  const out = await clearInvalidShareLinks({})
  ElMessage.success(`已清空 ${out.deleted || 0} 条`)
  await loadInvalid()
}

function resetCacheFilters() {
  cache.query.q = ''
  cache.query.drive_type = ''
  cache.query.ok = 'all'
  cache.query.expired_only = false
  cache.query.page = 1
  loadCache()
}

function resetInvalidFilters() {
  invalid.query.q = ''
  invalid.query.drive_type = ''
  invalid.query.page = 1
  loadInvalid()
}

onMounted(async () => {
  await loadCache()
  await loadInvalid()
})

defineExpose({
  refresh: refreshActive,
  busy: computed(() => activeTab.value === 'invalid' ? invalid.loading : cache.loading),
})
</script>

<template>
  <el-tabs v-model="activeTab" class="glass-panel manage-panel manage-tabs">
    <el-tab-pane :label="`预览缓存 ${cache.total}`" name="cache">
      <div class="manage-bar">
        <div class="manage-filters">
          <el-input v-model="cache.query.q" clearable placeholder="搜索分享链接" @keyup.enter="loadCache" @clear="loadCache">
            <template #prefix><CloudIcon name="search" :size="16" /></template>
          </el-input>
          <el-input v-model="cache.query.drive_type" clearable placeholder="网盘类型" @keyup.enter="loadCache" @clear="loadCache" />
          <el-segmented
            v-model="cache.query.ok"
            :options="[
              { label: '全部', value: 'all' },
              { label: '成功', value: 'ok' },
              { label: '失败', value: 'fail' },
            ]"
            @change="loadCache"
          />
          <el-checkbox v-model="cache.query.expired_only" @change="loadCache">仅过期</el-checkbox>
        </div>
        <div class="manage-actions">
          <el-button type="primary" @click="loadCache">查询</el-button>
          <el-button text @click="resetCacheFilters">重置</el-button>
          <ActionMenu :disabled="!canWrite">
            <el-button :disabled="!canWrite">清理缓存<CloudIcon name="down" :size="15" /></el-button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item @click="handlePurgeExpired">清理过期</el-dropdown-item>
                <el-dropdown-item @click="handlePurgeRetention">清理历史</el-dropdown-item>
                <el-dropdown-item divided @click="handleClearMemoryCache">清空内存缓存</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </ActionMenu>
        </div>
      </div>
      <ShareLinkRows
        :rows="cache.items"
        :is-mobile="isMobile"
        :loading="cache.loading"
        :can-write="canWrite"
        @remove="handleDeleteCacheItem"
      />
      <div class="manage-pager">
        <el-pagination
          v-model:current-page="cache.query.page"
          v-model:page-size="cache.query.page_size"
          :size="isMobile ? 'small' : 'default'"
          :pager-count="isMobile ? 5 : 7"
          :layout="isMobile ? 'sizes, prev, pager, next' : 'total, sizes, prev, pager, next'"
          :total="cache.total"
          @change="loadCache"
        />
      </div>
    </el-tab-pane>

    <el-tab-pane :label="`永久异常 ${invalid.total}`" name="invalid">
      <div class="manage-bar">
        <div class="manage-filters">
          <el-input v-model="invalid.query.q" clearable placeholder="搜索分享链接" @keyup.enter="loadInvalid" @clear="loadInvalid">
            <template #prefix><CloudIcon name="search" :size="16" /></template>
          </el-input>
          <el-input v-model="invalid.query.drive_type" clearable placeholder="网盘类型" @keyup.enter="loadInvalid" @clear="loadInvalid" />
        </div>
        <div class="manage-actions">
          <el-button type="primary" @click="loadInvalid">查询</el-button>
          <el-button text @click="resetInvalidFilters">重置</el-button>
          <el-button type="danger" plain :disabled="!canWrite" @click="handleClearInvalidAll">清空全部</el-button>
        </div>
      </div>
      <ShareLinkRows
        invalid
        :rows="invalid.items"
        :is-mobile="isMobile"
        :loading="invalid.loading"
        :can-write="canWrite"
        @remove="handleDeleteInvalidItem"
      />
      <div class="manage-pager">
        <el-pagination
          v-model:current-page="invalid.query.page"
          v-model:page-size="invalid.query.page_size"
          :size="isMobile ? 'small' : 'default'"
          :pager-count="isMobile ? 5 : 7"
          :layout="isMobile ? 'sizes, prev, pager, next' : 'total, sizes, prev, pager, next'"
          :total="invalid.total"
          @change="loadInvalid"
        />
      </div>
    </el-tab-pane>
  </el-tabs>
</template>

<style scoped>
@media (max-width: 767px) {
  .manage-filters > .el-segmented {
    --el-segmented-padding: 2px;
    font-size: 12px;
  }
  .manage-filters .el-checkbox {
    justify-self: end;
  }
  .manage-actions {
    width: 100%;
  }
  .manage-actions > :last-child {
    margin-left: auto;
  }
}
</style>
