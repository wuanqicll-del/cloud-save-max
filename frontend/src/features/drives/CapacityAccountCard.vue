<script setup lang="ts">
import DriveMark from '@/components/DriveMark.vue'
import type { DriveAccountItem } from './types'
import { driveLabel } from './labels'
import { formatBytes, formatDateTime, formatPercent } from './capacity'

const props = defineProps<{ account: DriveAccountItem; compact?: boolean }>()
const warning = computed(() => props.account.usage_ratio != null && props.account.usage_ratio >= props.account.capacity_warning_threshold / 100)
const status = computed(() => {
  const state = props.account.runtime_status
  if (state === 'active') return '正常'
  if (state === 'error') return '异常'
  return state || '未探测'
})
</script>

<template>
  <article class="glass-panel drive-card" :class="{ compact, warning }">
    <header>
      <DriveMark :type="account.drive_type" :size="compact ? 25 : 32" />
      <div class="identity">
        <div class="drive-title">
          <h3 :title="account.name">{{ account.name }}</h3>
          <span v-if="account.is_default" class="default-label">默认</span>
        </div>
        <div class="drive-meta">
          {{ account.profile?.drive_name || driveLabel(account.drive_type) }}
          <template v-if="account.profile?.nickname || account.profile?.username"> · {{ account.profile.nickname || account.profile.username }}</template>
        </div>
      </div>
      <span class="status-pill" :class="{ 'status-pill--success': account.enabled && account.runtime_status === 'active', 'status-pill--danger': account.runtime_status === 'error' }">
        {{ account.enabled ? status : '已禁用' }}
      </span>
    </header>
    <div v-if="account.usage_ratio != null" class="drive-usage">
      <div><span><b>{{ formatBytes(account.used_space) }}</b> / {{ formatBytes(account.total_space) }}</span><strong>{{ formatPercent(account.usage_ratio) }}</strong></div>
      <el-progress :percentage="Math.min(100, Math.max(0, account.usage_ratio * 100))" :stroke-width="6" :show-text="false" :status="warning ? 'exception' : undefined" />
    </div>
    <div v-else class="drive-empty">暂无容量数据</div>
    <footer>
      <time>{{ formatDateTime(account.profile_updated_at || account.last_checked_at) }}</time>
      <span>{{ warning ? '容量预警 · ' : '' }}阈值 {{ account.capacity_warning_threshold }}%</span>
    </footer>
    <div v-if="account.last_error" class="drive-error">{{ account.last_error }}</div>
    <div v-if="$slots.actions" class="drive-actions"><slot name="actions" /></div>
  </article>
</template>

<style scoped>
.drive-card { display: flex; flex-direction: column; padding: 19px; }
header, .drive-title, .drive-usage > div:first-child, footer, .drive-actions { display: flex; align-items: center; gap: 9px; }
.identity { min-width: 0; flex: 1; }
h3, .drive-meta { margin: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
h3 { font-size: 16px; font-weight: 650; }
.default-label { color: var(--accent); font-size: 11px; flex: none; }
.drive-meta, footer, .drive-empty, .drive-error { font-size: 12px; color: var(--text-secondary); }
.drive-usage { margin: 19px 0 9px; color: var(--text-secondary); font-size: 13px; }
.drive-usage > div:first-child, footer { flex-wrap: wrap; justify-content: space-between; }
.drive-usage b { color: var(--ink); font-size: 16px; }
.drive-usage strong { color: var(--accent); }
.drive-usage .el-progress { margin-top: 8px; }
.drive-empty { margin: 16px 0 8px; padding: 10px 0; background: var(--surface-soft); border-radius: 9px; text-align: center; }
.warning strong, .warning footer span, .drive-error { color: var(--el-color-danger); }
.drive-error { overflow-wrap: anywhere; margin-top: 6px; }
.drive-actions { border-top: 1px solid var(--el-border-color-lighter); padding-top: 10px; gap: 6px; margin-top: auto; }
.drive-card:has(.drive-actions) footer, .drive-error { margin-bottom: 12px; }
.drive-actions :deep(.el-button + .el-button) { margin: 0; }
.compact { padding: 13px; border-radius: 12px; box-shadow: none; }
.compact h3 { font-size: 14px; }
.compact .drive-usage { margin-top: 10px; }
@media (max-width: 767px) {
  .drive-card { padding: 14px; }
  .drive-usage { margin-top: 12px; }
  .compact { padding: 10px 0; border: none; border-top: 1px solid var(--panel-border); border-radius: 0; }
  .compact .drive-usage { margin: 5px 0; }
  .compact .drive-usage .el-progress { margin-top: 4px; }
  .compact .drive-usage b { font-size: 14px; }
}
</style>
