<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import { clearProxyImageCache, fetchProxyImageCacheStats, purgeProxyImageCache } from '@/features/cache/proxyImages'
import { TASK_WRITE } from '@/constants/permissions'
import { useAuthStore } from '@/stores/auth'
import type { ProxyImageCacheStats } from '@/features/cache/proxyImages'

const auth = useAuthStore()
const canWrite = computed(() => auth.permissions.includes(TASK_WRITE))

const loading = ref(false)
const stats = ref<ProxyImageCacheStats | null>(null)

function formatBytes(value: number) {
  const bytes = Number(value || 0)
  if (!bytes) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let num = bytes
  let idx = 0
  while (num >= 1024 && idx < units.length - 1) {
    num /= 1024
    idx += 1
  }
  return `${num.toFixed(idx === 0 ? 0 : 2)} ${units[idx]}`
}

async function loadData() {
  loading.value = true
  try {
    stats.value = await fetchProxyImageCacheStats()
  } finally {
    loading.value = false
  }
}

async function handlePurge() {
  if (!canWrite.value) return
  const out = await purgeProxyImageCache()
  ElMessage.success(`已清理 ${out.deleted_files || 0} 项（${formatBytes(out.deleted_bytes || 0)}）`)
  await loadData()
}

async function handleClear() {
  if (!canWrite.value) return
  await ElMessageBox.confirm('确认清空代理图片缓存目录？', '清空确认', {
    type: 'warning',
    confirmButtonText: '清空',
    cancelButtonText: '取消',
  })
  const out = await clearProxyImageCache()
  ElMessage.success(`已清空 ${out.deleted_files || 0} 项（${formatBytes(out.deleted_bytes || 0)}）`)
  await loadData()
}

onMounted(loadData)

defineExpose({ refresh: loadData, busy: loading })
</script>

<template>
  <section class="glass-panel manage-panel" v-loading="loading">
    <div class="manage-section">
      <header class="manage-title">
        <span>图片缓存</span>
        <el-tag v-if="stats" :type="stats.enabled ? 'success' : 'info'">{{ stats.enabled ? '已启用' : '已停用' }}</el-tag>
      </header>
      <template v-if="stats">
        <dl class="image-usage">
          <div><dt>已用空间</dt><dd>{{ formatBytes(stats.total_bytes) }}</dd></div>
          <div><dt>图片总数</dt><dd>{{ stats.total_files }}</dd></div>
          <div><dt>已过期</dt><dd>{{ stats.stale_files }}</dd></div>
        </dl>
        <el-progress
          v-if="stats.max_total_bytes > 0"
          :percentage="Math.min(100, stats.total_bytes / stats.max_total_bytes * 100)"
          :show-text="false"
          :stroke-width="6"
          color="var(--accent)"
        />
        <dl class="image-policy">
          <dt>容量上限</dt><dd>{{ formatBytes(stats.max_total_bytes) }}</dd>
          <dt>单张大小上限</dt><dd>{{ formatBytes(stats.max_file_bytes) }}</dd>
          <dt>有效期</dt><dd>{{ stats.ttl_seconds }} 秒</dd>
          <dt>缓存目录</dt><dd>{{ stats.cache_dir || '-' }}</dd>
        </dl>
      </template>
      <el-empty v-else-if="!loading" :image-size="64" description="暂无数据" />
      <div class="manage-actions">
        <el-button :disabled="!canWrite" @click="handlePurge">清理过期</el-button>
        <el-button type="danger" plain :disabled="!canWrite" @click="handleClear">一键清空</el-button>
      </div>
    </div>
  </section>
</template>

<style scoped>
.manage-section {
  max-width: 840px;
}
dl {
  display: grid;
  gap: 14px;
  font-size: 14px;
  margin: 0;
}
dt {
  color: var(--text-secondary);
}
dd {
  margin: 0;
  overflow-wrap: anywhere;
  font-variant-numeric: tabular-nums;
}
.image-usage {
  grid-template-columns: 1.5fr 1fr 1fr;
  margin-bottom: 16px;
  padding: 16px;
  border-radius: 12px;
  background: var(--tint);
  font-size: 13px;
}
.image-usage dd {
  margin-top: 6px;
  font-size: clamp(16px, 2.4vw, 24px);
  font-weight: 650;
  color: var(--accent);
}
.image-policy {
  margin-block: 24px;
  grid-template-columns: auto minmax(0, 1fr);
  column-gap: 32px;
}
@media (max-width: 420px) {
  .image-usage {
    padding: 12px;
    gap: 8px;
    font-size: 12px;
  }
}
</style>
