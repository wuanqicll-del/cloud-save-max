<script setup lang="ts">
import { ElMessage } from 'element-plus'

import { deleteTMDBCacheItem, refreshTMDBCache, setTMDBCacheTTL } from '@/features/cache/tmdb/api'
import type { TMDBCacheListItem } from '@/features/cache/tmdb/types'
import CacheDetailDrawer from './CacheDetailDrawer.vue'
import { fmtTime } from './cacheTime'

const props = defineProps<{
  canWrite: boolean
  isMobile: boolean
  loadList: () => Promise<void>
}>()
const details = useTemplateRef<InstanceType<typeof CacheDetailDrawer>>('details')

type TTLUnit = 'minute' | 'hour' | 'day'

function toSeconds(value: number, unit: TTLUnit) {
  const v = Math.max(1, Math.floor(Number(value || 0)))
  if (unit === 'minute') return v * 60
  if (unit === 'hour') return v * 60 * 60
  return v * 24 * 60 * 60
}

const ttlDialog = reactive({
  visible: false,
  submitting: false,
  mediaType: '' as 'movie' | 'tv',
  tmdbId: 0,
  value: 6,
  unit: 'hour' as TTLUnit,
})

const deleteDialog = reactive({
  visible: false,
  deleting: false,
  row: null as TMDBCacheListItem | null,
})

function openDrawer(row: TMDBCacheListItem) {
  return details.value?.openDrawer(row)
}

function openTTLDialog(row: TMDBCacheListItem) {
  if (!props.canWrite) return
  ttlDialog.mediaType = row.media_type as 'movie' | 'tv'
  ttlDialog.tmdbId = row.tmdb_id
  ttlDialog.value = 6
  ttlDialog.unit = 'hour'
  ttlDialog.visible = true
}

async function submitTTL() {
  if (!props.canWrite) return
  ttlDialog.submitting = true
  try {
    const seconds = toSeconds(ttlDialog.value, ttlDialog.unit)
    const out = await setTMDBCacheTTL({
      media_type: ttlDialog.mediaType,
      tmdb_id: ttlDialog.tmdbId,
      ttl_seconds: seconds,
    })
    if (!out.updated) {
      ElMessage.warning('未找到缓存条目（可能尚未写入缓存）')
      return
    }
    ElMessage.success('已更新 TTL')
    ttlDialog.visible = false
    await props.loadList()
    await details.value?.refreshIfCurrent(ttlDialog.mediaType, ttlDialog.tmdbId)
  } finally {
    ttlDialog.submitting = false
  }
}

async function refreshRow(row: TMDBCacheListItem) {
  if (!props.canWrite) return
  await refreshTMDBCache({ media_type: row.media_type, tmdb_id: row.tmdb_id, force: true, async_refresh: false })
  ElMessage.success('已刷新')
  await props.loadList()
  await details.value?.refreshIfCurrent(row.media_type, row.tmdb_id)
}

function openDeleteDialog(row: TMDBCacheListItem) {
  if (!props.canWrite) return
  deleteDialog.row = row
  deleteDialog.visible = true
}

function closeDeleteDialog() {
  if (deleteDialog.deleting) return
  deleteDialog.visible = false
  deleteDialog.row = null
}

async function confirmDelete() {
  if (!props.canWrite) return
  const row = deleteDialog.row
  if (!row) return

  deleteDialog.deleting = true
  try {
    const out = await deleteTMDBCacheItem({ media_type: row.media_type, tmdb_id: row.tmdb_id })
    ElMessage.success(`已删除 ${out.deleted}`)
    details.value?.closeIfCurrent(row)
    deleteDialog.deleting = false
    closeDeleteDialog()
    await props.loadList()
  } finally {
    deleteDialog.deleting = false
  }
}

defineExpose({ openDrawer, openTTLDialog, refreshRow, openDeleteDialog })
</script>

<template>
  <CacheDetailDrawer
    ref="details"
    :is-mobile="isMobile"
    :can-write="canWrite"
    @refresh="refreshRow"
    @ttl="openTTLDialog"
    @remove="openDeleteDialog"
  />

  <el-dialog v-model="ttlDialog.visible" title="设置 TTL" width="460px">
    <el-form label-position="top">
      <el-form-item label="目标">
        <div class="mini">{{ ttlDialog.mediaType }}:{{ ttlDialog.tmdbId }}</div>
      </el-form-item>
      <div class="ttl__row">
        <el-form-item label="数值">
          <el-input-number v-model="ttlDialog.value" :min="1" :max="3650" />
        </el-form-item>
        <el-form-item label="单位">
          <el-select v-model="ttlDialog.unit">
            <el-option label="分钟" value="minute" />
            <el-option label="小时" value="hour" />
            <el-option label="天" value="day" />
          </el-select>
        </el-form-item>
      </div>
    </el-form>
    <template #footer>
      <el-button @click="ttlDialog.visible = false">取消</el-button>
      <el-button type="primary" :loading="ttlDialog.submitting" :disabled="!canWrite" @click="submitTTL">保存</el-button>
    </template>
  </el-dialog>

  <el-dialog
    v-model="deleteDialog.visible"
    title="删除缓存"
    width="560px"
    :close-on-click-modal="false"
    @close="closeDeleteDialog"
  >
    <div v-if="deleteDialog.row" class="del">
      <el-alert type="warning" show-icon :closable="false" class="del__alert">
        <template #title>删除的是“TMDB 详情缓存”</template>
        <template #default>
          <div class="del__text">不影响 TMDB 配置；下次访问详情接口会重新写入缓存。</div>
        </template>
      </el-alert>

      <el-descriptions :column="1" border>
        <el-descriptions-item label="条目">
          <el-tag>{{ deleteDialog.row.media_type }}</el-tag>
          <span class="del__id">{{ deleteDialog.row.tmdb_id }}</span>
        </el-descriptions-item>
        <el-descriptions-item label="标题">
          <div class="del__title">
            <div>{{ deleteDialog.row.display_title || '-' }}</div>
            <div class="del__sub">{{ deleteDialog.row.original_title || '' }}</div>
          </div>
        </el-descriptions-item>
        <el-descriptions-item label="有效期">
          <div class="del__time">
            <div>获取时间：{{ fmtTime(deleteDialog.row.fetched_at || null) }}</div>
            <div>过期时间：{{ fmtTime(deleteDialog.row.expires_at || null) }}</div>
            <div>最近访问：{{ fmtTime(deleteDialog.row.last_accessed_at || null) }}</div>
          </div>
        </el-descriptions-item>
      </el-descriptions>
    </div>

    <template #footer>
      <el-button :disabled="deleteDialog.deleting" @click="closeDeleteDialog">取消</el-button>
      <el-button
        type="danger"
        :loading="deleteDialog.deleting"
        :disabled="!canWrite"
        @click="confirmDelete"
      >
        删除
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.mini {
  color: var(--el-text-color-secondary);
  font-size: 13px;
  line-height: 1.6;
}

.ttl__row {
  display: grid;
  grid-template-columns: 1fr 160px;
  gap: 12px;
}
.del__alert {
  margin-bottom: 12px;
}
.del__text {
  color: var(--el-text-color-regular);
}
.del__id {
  margin-left: 8px;
  font-weight: 600;
}
.del__title {
  overflow-wrap: anywhere;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.del__sub {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
.del__time {
  overflow-wrap: anywhere;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

@media (max-width: 767px) {
  .ttl__row {
    grid-template-columns: minmax(0, 1fr);
    gap: 0;
  }
}
</style>
