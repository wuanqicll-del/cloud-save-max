<script setup lang="ts">
import { ElMessage, ElMessageBox } from 'element-plus'

import { fetchTMDBCacheStatus, purgeTMDBCache, refreshLinkedTasks, refreshTMDBCache } from '@/features/cache/tmdb/api'
import type { TMDBCacheStatus } from '@/features/cache/tmdb/types'
import { fmtTime } from './cacheTime'

const props = defineProps<{ canWrite: boolean; loadList: () => Promise<void> }>()

const tools = reactive({
  refreshingLinked: false,
  purging: false,
  enabledOnly: true,
  maxItems: 200,
  force: true,
  retentionDays: 60,
})

const actionDialog = reactive({
  visible: false,
  icon: 'success' as 'success' | 'warning' | 'error' | 'info',
  title: '',
  subTitle: '',
  meta: {} as Record<string, any>,
})

function openActionDialog(payload: { icon: typeof actionDialog.icon; title: string; subTitle?: string; meta?: Record<string, any> }) {
  actionDialog.icon = payload.icon
  actionDialog.title = payload.title
  actionDialog.subTitle = payload.subTitle || ''
  actionDialog.meta = payload.meta || {}
  actionDialog.visible = true
}

const quick = reactive({
  mediaType: 'tv' as 'movie' | 'tv',
  tmdbId: null as number | null,
  loading: false,
  status: null as TMDBCacheStatus | null,
})

async function runRefreshLinkedTasks() {
  if (!props.canWrite) return
  tools.refreshingLinked = true
  try {
    const out = await refreshLinkedTasks({
      enabled_only: tools.enabledOnly,
      max_items: tools.maxItems,
      force: tools.force,
    })
    if (!out) {
      openActionDialog({ icon: 'warning', title: '刷新失败', subTitle: '接口返回为空' })
      return
    }
    if (!out.configured) {
      openActionDialog({ icon: 'warning', title: 'TMDB 未配置', subTitle: '请先在系统设置中配置 TMDB API Key' })
      return
    }
    openActionDialog({
      icon: 'success',
      title: '刷新完成',
      subTitle: `已刷新 ${out.refreshed}/${out.targets}`,
      meta: {
        enabled_only: Boolean(tools.enabledOnly),
        max_items: Number(tools.maxItems || 0),
        force: Boolean(tools.force),
        targets: Number(out.targets || 0),
        refreshed: Number(out.refreshed || 0),
      },
    })
    await props.loadList()
  } catch (e: any) {
    openActionDialog({ icon: 'error', title: '刷新失败', subTitle: e?.message || '执行失败' })
  } finally {
    tools.refreshingLinked = false
  }
}

async function runPurge() {
  if (!props.canWrite) return
  const confirmed = await ElMessageBox.confirm(`确认清理冷数据？保留天数：${tools.retentionDays}`, '清理缓存', {
    type: 'warning',
    confirmButtonText: '清理',
    cancelButtonText: '取消',
  }).catch(() => false)
  if (!confirmed) return
  tools.purging = true
  try {
    const out = await purgeTMDBCache({ retention_days: tools.retentionDays })
    openActionDialog({
      icon: 'success',
      title: '清理完成',
      subTitle: `已删除 ${out.deleted}`,
      meta: { retention_days: Number(tools.retentionDays || 0), deleted: Number(out.deleted || 0) },
    })
    await props.loadList()
  } catch (e: any) {
    openActionDialog({ icon: 'error', title: '清理失败', subTitle: e?.message || '清理失败' })
  } finally {
    tools.purging = false
  }
}

async function quickQuery() {
  if (!quick.tmdbId) return
  quick.loading = true
  try {
    quick.status = await fetchTMDBCacheStatus({ media_type: quick.mediaType, tmdb_id: quick.tmdbId })
  } finally {
    quick.loading = false
  }
}

async function quickRefresh() {
  if (!props.canWrite) return
  if (!quick.tmdbId) return
  quick.loading = true
  try {
    const out = await refreshTMDBCache({ media_type: quick.mediaType, tmdb_id: quick.tmdbId, force: true, async_refresh: false })
    quick.status = out.status
    ElMessage.success('已刷新')
    await props.loadList()
  } finally {
    quick.loading = false
  }
}

defineExpose({ purging: computed(() => tools.purging) })
</script>

<template>
  <div class="cache-tools">
    <section class="manage-section">
      <div class="manage-title">刷新任务关联缓存</div>
      <div class="manage-detail">从任务中提取已关联的 TMDB 条目并刷新其详情缓存。</div>
      <div class="tool-grid">
        <div class="tool-field tool-field--check">
          <el-checkbox v-model="tools.enabledOnly">仅启用任务</el-checkbox>
        </div>
        <div class="tool-field">
          <div class="tool-field__label">最多条目</div>
          <el-input-number v-model="tools.maxItems" :min="1" :max="2000" />
        </div>
        <div class="tool-field tool-field--check">
          <el-checkbox v-model="tools.force">强制刷新</el-checkbox>
        </div>
        <div class="tool-field tool-field--action">
          <el-button type="primary" :loading="tools.refreshingLinked" :disabled="!canWrite" @click="runRefreshLinkedTasks">执行</el-button>
        </div>
      </div>
    </section>

    <section class="manage-section">
      <div class="manage-title">清理冷数据</div>
      <div class="manage-detail">删除长期未访问的缓存条目（保留近 N 天）。</div>
      <div class="tool-grid">
        <div class="tool-field">
          <div class="tool-field__label">保留天数</div>
          <el-input-number v-model="tools.retentionDays" :min="1" :max="3650" />
        </div>
        <div class="tool-field tool-field--action">
          <el-button type="danger" :loading="tools.purging" :disabled="!canWrite" @click="runPurge">清理</el-button>
        </div>
      </div>
    </section>

    <section class="manage-section">
      <div class="manage-title">快速定位</div>
      <div class="manage-detail">用于排查单个条目的缓存状态，支持查询与强制刷新。</div>
      <div class="tool-grid">
        <div class="tool-field">
          <div class="tool-field__label">类型</div>
          <el-select v-model="quick.mediaType">
            <el-option label="tv" value="tv" />
            <el-option label="movie" value="movie" />
          </el-select>
        </div>
        <div class="tool-field">
          <div class="tool-field__label">TMDB ID</div>
          <el-input-number v-model="quick.tmdbId" :min="1" :step="1" />
        </div>
        <div class="tool-field tool-field--action">
          <el-button :loading="quick.loading" @click="quickQuery">查询</el-button>
          <el-button type="primary" :loading="quick.loading" :disabled="!canWrite" @click="quickRefresh">强制刷新</el-button>
        </div>
      </div>
      <div v-if="quick.status" class="manage-note">
        <div>{{ quick.status.configured ? '已配置' : '未配置' }} · {{ quick.status.exists ? '已有缓存' : '暂无缓存' }}</div>
        <div v-if="quick.status.display_title">标题：{{ quick.status.display_title }}（{{ quick.status.year || '-' }}）</div>
        <div v-if="quick.status.expires_at">过期时间：{{ fmtTime(quick.status.expires_at) }}</div>
        <div v-if="quick.status.last_error">最近错误：{{ quick.status.last_error }}</div>
      </div>
    </section>
  </div>

  <el-dialog v-model="actionDialog.visible" width="520px" :show-close="false" :close-on-click-modal="true">
    <el-result :icon="actionDialog.icon" :title="actionDialog.title" :sub-title="actionDialog.subTitle">
      <template #extra>
        <div v-if="Object.keys(actionDialog.meta || {}).length" class="action__meta">
          <el-descriptions :column="1" border>
            <el-descriptions-item v-for="(v, k) in actionDialog.meta" :key="k" :label="String(k)">{{ String(v) }}</el-descriptions-item>
          </el-descriptions>
        </div>
        <div class="action__actions">
          <el-button type="primary" @click="actionDialog.visible = false">知道了</el-button>
        </div>
      </template>
    </el-result>
  </el-dialog>
</template>

<style scoped>
.tool-grid {
  margin-top: 12px;
  display: flex;
  flex-wrap: wrap;
  gap: 14px 24px;
  align-items: flex-end;
}
.tool-field {
  display: grid;
  gap: 6px;
  min-width: 0;
}
.tool-field__label {
  color: var(--text-secondary);
  font-size: 13px;
}
.tool-field :deep(.el-select),
.tool-field :deep(.el-input-number) {
  width: 148px;
}
.tool-field--action {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.tool-field--action :deep(.el-button + .el-button) {
  margin-left: 0;
}
.action__meta {
  width: 100%;
  margin-top: 12px;
}
.action__actions {
  display: flex;
  justify-content: center;
  margin-top: 14px;
}
@media (max-width: 767px) {
  .tool-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 12px;
  }
  .tool-field :deep(.el-select),
  .tool-field :deep(.el-input-number) {
    width: 100%;
  }
  .tool-field--check {
    grid-row: 1;
  }
  .tool-field--action {
    justify-content: flex-end;
  }
  .tool-field--action:last-child:nth-child(3) {
    grid-column: 1 / -1;
  }
}
</style>
