<script setup lang="ts">
import CloudIcon from '@/components/CloudIcon.vue'
import { isRunning, isStopping } from './executionState'
import { endpointText, filePercent, modeText } from './format'
import { statusText } from '@/features/tasks/status'
import { useBackStep } from '@/router/mobileBack'
import { formatTs } from '@/utils/fileDisplay'
import type { SyncTaskItem } from './types'

const props = defineProps<{ row: SyncTaskItem; canRun: boolean; canWrite: boolean; busy: boolean }>()
const emit = defineEmits<{
  edit: [task: SyncTaskItem]
  run: [task: SyncTaskItem]
  stop: [task: SyncTaskItem]
  history: [task: SyncTaskItem]
  delete: [task: SyncTaskItem]
}>()
const expanded = ref(false)
useBackStep(() => expanded.value, () => { expanded.value = false })
const execution = computed(() => props.row.latest_execution)
const running = computed(() => isRunning(execution.value))
const stopping = computed(() => isStopping(execution.value))
const status = computed(() => execution.value?.status === 'running' && !running.value ? 'unknown' : execution.value?.status)
const done = computed(() => Number(execution.value?.stats?.done_files) || 0)
const total = computed(() => Number(execution.value?.stats?.total_files) || 0)
const time = computed(() => formatTs(execution.value?.started_at))
const canEdit = computed(() => props.canWrite && !props.busy && !running.value)
const paths = computed(() => `${endpointText(props.row.source)} → ${endpointText(props.row.target)}`)
</script>

<template>
  <article class="sync-row" :data-state="status">
    <div class="sync-columns row-main">
      <button class="row-overview" type="button" :aria-expanded="expanded" :title="`${row.name} · ${paths}`" @click="expanded = !expanded">
        <span class="row-name">
          <span class="row-symbol" :class="{ inactive: !row.enabled }"><CloudIcon :name="row.mode === 'two_way' ? 'switch' : row.target.type === 'local' ? 'disk' : 'cloud'" :size="20" /></span>
          <span class="name-copy">
            <strong>{{ row.name }}</strong>
            <small><i :class="{ enabled: row.enabled }"></i>{{ row.enabled ? '启用' : '停用' }}<span class="mode"> · {{ modeText(row.mode) }}</span><span v-if="time" class="small-time"> · {{ time.slice(5, 16) }}</span></small>
          </span>
        </span>
        <span class="row-paths">
          <span><b>源</b>{{ row.source.path }}</span>
          <CloudIcon class="path-arrow" :name="row.mode === 'two_way' ? 'switch' : 'arrow'" :size="13" />
          <span><b>至</b>{{ row.target.path }}</span>
        </span>
      </button>
      <div class="row-progress">
        <template v-if="total > 0">
          <span class="meter" aria-hidden="true"><i :style="{ width: `${filePercent(done, total)}%` }"></i></span>
          <span class="file-count"><b>{{ done }}</b> / {{ total }}</span>
        </template>
        <span v-else>{{ execution && total === 0 && status === 'success' ? '0 文件' : '—' }}</span>
      </div>
      <span class="row-state">
        <span class="state-badge">
          <CloudIcon :name="running ? 'sync' : status === 'success' ? 'check' : status === 'failed' ? 'alert' : 'time'" :size="14" />
          {{ stopping ? '停止中' : statusText(status) }}
        </span>
        <small v-if="running && total > 0">{{ done }}/{{ total }}</small>
      </span>
      <time class="recent" :datetime="execution?.started_at" :title="time">{{ time.slice(5, 16) || '—' }}</time>
      <div class="row-actions">
        <button v-if="canRun" type="button" class="icon-button execute" :class="{ 'show-log': running }"
          :title="running ? '查看日志' : '执行'" :aria-label="`${running ? '查看日志' : '执行'}：${row.name}`"
          :disabled="busy && !running" @click="emit('run', row)">
          <CloudIcon :name="running ? 'logs' : 'play'" :size="16" />
        </button>
        <button v-if="canRun && running" type="button" class="icon-button stop" :disabled="stopping"
          :title="stopping ? '停止中' : '停止'" :aria-label="`停止：${row.name}`" @click="emit('stop', row)">
          <span></span>
        </button>
        <button type="button" class="icon-button more" :aria-expanded="expanded" :aria-label="`更多操作：${row.name}`"
          :title="expanded ? '收起' : '更多操作'" @click="expanded = !expanded"><CloudIcon :name="expanded ? 'down' : 'more'" :size="19" /></button>
      </div>
    </div>
    <div v-if="expanded" class="row-details">
      <div class="detail-copy">
        <strong>{{ row.name }}</strong>
        <span>源端点：{{ endpointText(row.source) }}</span>
        <span>目标端点：{{ endpointText(row.target) }}</span>
        <span>{{ row.enabled ? '已启用' : '已停用' }} · {{ modeText(row.mode) }}同步</span>
          <span>更新时间：{{ formatTs(row.updated_at) || '—' }} · 最近执行：{{ time || '—' }}</span>
        <span v-if="total > 0">文件进度：{{ done }} / {{ total }}</span>
        <span v-if="execution?.message && status === 'failed'" class="error-text">{{ execution.message }}</span>
      </div>
      <div class="detail-actions">
        <el-button v-if="canRun && running" class="mobile-log" size="small" type="primary" @click="emit('run', row)">查看日志</el-button>
        <el-button size="small" :disabled="!execution" @click="emit('history', row)">执行记录</el-button>
        <el-button v-if="canWrite" size="small" :disabled="!canEdit" @click="emit('edit', row)">编辑</el-button>
        <el-button v-if="canWrite && !row.aggregate_roles?.length" size="small" type="danger" plain :disabled="!canEdit" @click="emit('delete', row)">删除</el-button>
      </div>
    </div>
  </article>
</template>

<style scoped>
.sync-row {
  --state: var(--text-secondary);
  --fill: var(--muted);
  position: relative;
  min-width: 0;
  font-variant-numeric: tabular-nums;
}
.sync-row[data-state='success'] { --state: var(--el-color-success); --fill: #2cb994; }
.sync-row[data-state='running'] { --state: #216bdc; --fill: #4991f2; }
.sync-row[data-state='failed'] { --state: #d54236; --fill: #ef7b68; }
.sync-row[data-state='aborted'], .sync-row[data-state='skipped'] { --state: #a26514; --fill: #edb35c; }
html[data-theme='dark'] .sync-row[data-state='running'] { --state: #85b8ff; }
html[data-theme='dark'] .sync-row[data-state='failed'] { --state: #ff9289; }
html[data-theme='dark'] .sync-row[data-state='aborted'], html[data-theme='dark'] .sync-row[data-state='skipped'] { --state: #efbf74; }
.sync-row + .sync-row::before { content: ''; position: absolute; inset: 0 var(--list-pad) auto; border-top: 1px solid var(--panel-border); }
.row-main { min-height: 72px; padding-block: 11px; }
.row-overview {
  min-width: 0; display: grid; grid-column: span 2; grid-template-columns: subgrid; align-items: center;
  font: inherit; text-align: left; color: inherit; background: none; border: 0; padding: 0; cursor: pointer;
}
.row-name, .row-actions, .row-progress, .state-badge, .name-copy small { display: flex; align-items: center; }
.row-name { min-width: 0; gap: 12px; }
.row-symbol { display: grid; place-items: center; flex: 0 0 40px; height: 40px; border-radius: 12px; color: var(--accent); background: var(--tint); }
.row-symbol.inactive { color: var(--muted); background: var(--surface-soft); }
.name-copy { min-width: 0; display: grid; gap: 4px; }
.name-copy strong, .row-paths > span { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.name-copy strong { font-size: 15px; color: var(--ink); font-weight: 650; }
.name-copy small, .row-paths, .recent, .row-progress { font-size: 12px; color: var(--text-secondary); line-height: 1.5; }
.name-copy small { white-space: nowrap; overflow: hidden; gap: 5px; }
.name-copy i { width: 6px; height: 6px; border-radius: 50%; background: var(--muted); }
.name-copy .enabled { background: var(--el-color-success); }
.small-time, .path-arrow, .row-state small, .detail-actions .mobile-log { display: none; }
.row-paths { min-width: 0; display: grid; gap: 4px; }
.row-paths b { margin-right: 7px; color: var(--muted); font-size: 11px; font-weight: 500; }
.row-progress { gap: 9px; padding-right: 10px; min-width: 0; }
.meter { flex: 1; height: 5px; border-radius: 4px; background: var(--panel-border); overflow: hidden; mask-image: repeating-linear-gradient(to right, #000 0 calc(10% - 2px), transparent calc(10% - 2px) 10%); }
.meter i { display: block; height: 100%; background: var(--fill); transition: width .25s var(--island-ease); }
.file-count { overflow-wrap: anywhere; }
.file-count b { font-size: 14px; color: var(--ink); }
.state-badge { display: inline-flex; gap: 4px; padding: 4px 9px; border-radius: 8px; font-size: 12px; font-weight: 600; color: var(--state); background: color-mix(in srgb, var(--fill) 13%, transparent); }
.row-actions { justify-content: flex-end; gap: 4px; }
.row-actions .execute, .row-actions .stop { width: 31px; height: 31px; border-radius: 50%; border: 1px solid var(--panel-border); }
.row-actions .show-log { color: var(--state); background: color-mix(in srgb, var(--state) 9%, transparent); border-color: transparent; }
.row-actions .stop { border-color: transparent; color: var(--el-color-danger); background: var(--el-color-danger-light-9); }
.stop span { width: 10px; height: 10px; border-radius: 2px; background: currentColor; }
.row-actions .more { width: 29px; }
.row-actions button:disabled { cursor: not-allowed; opacity: .5; }
.row-details { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px; margin: 0 var(--list-pad) 12px; padding: 14px; border-radius: 12px; background: var(--surface-soft); }
.detail-copy { display: grid; gap: 3px; font-size: 13px; line-height: 1.6; color: var(--text-secondary); overflow-wrap: anywhere; }
.detail-copy strong { color: var(--ink); }
.error-text { color: var(--el-color-danger); }
.detail-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.detail-actions .el-button + .el-button { margin-left: 0; }
@media (hover: hover) {
  .row-main:hover { background: color-mix(in srgb, var(--tint) 25%, transparent); }
  .row-overview:hover strong, .execute:not(:disabled):hover { color: var(--accent); }
}
@container sync-list (max-width: 885px) {
  .recent { display: none; }
  .small-time { display: inline; }
  .row-symbol { display: none; }
  .row-progress { align-items: flex-start; flex-direction: column-reverse; gap: 4px; }
  .meter { flex: none; width: 80%; height: 4px; }
}
@media (max-width: 767px) {
  .row-main { min-height: 67px; padding-block: 9px; padding-right: 9px; }
  .row-overview { display: flex; flex-direction: column; align-items: stretch; gap: 5px; grid-column: 1; }
  .name-copy { display: flex; align-items: center; gap: 6px; }
  .name-copy strong { font-size: 14px; }
  .name-copy small { font-size: 10px; flex: none; gap: 3px; }
  .name-copy i { width: 5px; height: 5px; }
  .small-time, .row-symbol, .recent, .row-progress, .row-paths b, .state-badge :deep(svg), .row-actions .show-log { display: none; }
  .row-paths { align-items: center; grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr); gap: 3px; font-size: 11px; }
  .path-arrow { display: block; color: var(--muted); }
  .state-badge { font-size: 11px; padding: 4px 7px; border-radius: 6px; }
  .row-state small { display: block; max-width: 65px; margin-top: 2px; color: var(--state); text-align: center; font-size: 10px; overflow-wrap: anywhere; }
  .row-actions { gap: 2px; }
  .row-actions .execute, .row-actions .stop { width: 30px; height: 30px; }
  .row-actions .more { height: 40px; width: 30px; }
  .row-details { padding: 12px; }
  .detail-copy { font-size: 12px; }
  .detail-actions .mobile-log { display: inline-flex; }
}
@media (max-width: 370px) { .name-copy .mode { display: none; } }
</style>
