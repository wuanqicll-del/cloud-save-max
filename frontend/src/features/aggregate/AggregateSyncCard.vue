<script setup lang="ts">
import { ElMessage, ElMessageBox } from 'element-plus'
import CloudIcon from '@/components/CloudIcon.vue'
import { isRunning, isStopping, matchesExecution } from '@/features/sync/executionState'
import type { SyncTaskItem } from '@/features/sync/types'
import { cancelAggregateQueue, retryAggregateSync, setAggregateSyncEnabled } from './api'
import type { AggregateRole } from './types'
import { aggregateStages } from './aggregatePlan'
import AggregateResetButton from './AggregateResetButton.vue'
import { useBackStep } from '@/router/mobileBack'

const props = defineProps<{
  role: AggregateRole
  steps: (SyncTaskItem | undefined)[]
  canRun: boolean
  canWrite: boolean
  busy: boolean
}>()
const emit = defineEmits<{
  edit: [row: SyncTaskItem]
  log: [row: SyncTaskItem]
  stop: [row: SyncTaskItem]
  refresh: []
}>()
const expanded = ref(false)
useBackStep(() => expanded.value, () => { expanded.value = false })
const submitting = ref(false)
const stageLabels = { transfer: '转存', download: '下载', upload: '上传', library: '入库' }
const statusLabels: Record<string, string> = { running: '运行中', failed: '失败', success: '完成', aborted: '已停止', skipped: '跳过' }
const stageIndex = computed(() => ['download', 'upload', 'library'].indexOf(props.role.stage || ''))
const active = computed(() => {
  const { execution_id, status, queue_version } = props.role
  const step = props.steps[stageIndex.value]
  if (!step || status !== 'running' || queue_version || !execution_id) return
  if (matchesExecution(step.latest_execution, step.id, execution_id) && isRunning(step.latest_execution)) return step
})
const running = computed(() => props.role.status === 'running' || props.steps.some((s) => isRunning(s?.latest_execution)))
const stopping = computed(() => isStopping(active.value?.latest_execution))
const unavailable = computed(() => props.steps.some((s) => !s?.enabled))
const endpoints = computed(() => [props.steps[0]?.source.path, props.steps[2]?.target.path])
function stageStatus(i: number) {
  const step = props.steps[i]
  if (!step) return '未关联'
  if (!step.enabled) return '已停用'
  if (props.role.status && i > stageIndex.value) return '等待'
  if (i === stageIndex.value && props.role.status === 'failed') return '失败'
  if (i === stageIndex.value && props.role.status === 'waiting') return '待续接'
  if (i === stageIndex.value && props.role.status === 'running') {
    if (props.role.queue_version) return '排队中'
    const stats = active.value?.latest_execution?.stats
    return stats?.total_files ? `${stats.done_files || 0}/${stats.total_files}` : '执行中'
  }
  if (isRunning(step.latest_execution) && step !== active.value) return '其他任务使用中'
  return statusLabels[step.latest_execution?.status || ''] || '未执行'
}
const stateText = computed(() => {
  const role = props.role
  if (role.paused) return '已暂停'
  if (!role.enabled) return '追剧已停用'
  if (unavailable.value) return '阶段缺失或已停用'
  if (role.queue_version) return '排队中'
  if (role.stage === 'transfer' && !running.value) return '请在追剧任务中续接转存'
  if (role.stage && role.status) {
    const label = role.status === 'running' ? '中' : role.status === 'failed' ? '失败' : '待续接'
    return stageLabels[role.stage] + label
  }
  return running.value ? '阶段占用中' : '已启用'
})

async function toggle() {
  if (!props.role.paused) {
    if (!await ElMessageBox.confirm('暂停后，这个聚合追剧将跳过转存和后续同步。已保存的进度不会丢失。', '暂停聚合同步', { type: 'warning' }).catch(() => false)) return
  }
  submitting.value = true
  try {
    await setAggregateSyncEnabled(props.role.task_id, props.role.paused)
    emit('refresh')
  } finally { submitting.value = false }
}

async function stopQueue() {
  const { task_id, name, queue_version } = props.role
  if (!queue_version || submitting.value) return
  submitting.value = true
  try {
    if (!await ElMessageBox.confirm(`停止「${name}」本次排队？保留当前进度，下次执行时续接。`, '停止确认', { type: 'warning' }).catch(() => false)) return
    await cancelAggregateQueue(task_id, queue_version)
    ElMessage.success('已停止排队，进度已保留')
  } finally {
    submitting.value = false
    emit('refresh')
  }
}

async function retry() {
  const { task_id, reset_version } = props.role
  if (!reset_version || running.value || submitting.value) return
  submitting.value = true
  try {
    if (props.steps.some((s, i) => i >= stageIndex.value && (s?.strategy.delete_source_after_success || (i === 2 && s?.strategy.one_way_delete_extras)))) {
      if (!await ElMessageBox.confirm('后续步骤包含删除文件的策略，确定继续当前批次？', '重试聚合同步', { type: 'warning' }).catch(() => false)) return
    }
    await retryAggregateSync(task_id, reset_version)
    ElMessage.success('已提交当前批次重试')
  } finally {
    submitting.value = false
    emit('refresh')
  }
}
</script>

<template>
  <article class="sync-group">
    <div class="group-head">
      <button class="group-name" type="button" :title="role.name" :aria-expanded="expanded" @click="expanded = !expanded">
        <span class="group-icon"><CloudIcon name="plugin" :size="19" /></span>
        <span class="group-title"><strong>{{ role.name }}</strong><span>聚合同步</span></span>
      </button>
      <span class="group-state" :class="{ failed: role.status === 'failed', running: role.status === 'running', muted: role.paused || !role.enabled || unavailable }">{{ stateText }}</span>
      <div class="actions">
        <el-switch v-if="canWrite" :model-value="!role.paused" :disabled="running || submitting" :aria-label="`启用聚合同步：${role.name}`" @change="toggle" />
        <el-button v-if="role.queue_version && canRun" size="small" type="danger" :loading="submitting" @click="stopQueue">停止排队</el-button>
        <el-button v-else-if="active && canRun" size="small" type="danger" :disabled="stopping || submitting" @click="emit('stop', active)">{{ stopping ? '停止中' : '停止' }}</el-button>
        <el-button v-else-if="canRun && !running && role.reset_version && role.stage !== 'transfer'" size="small" type="primary"
          :loading="submitting" :disabled="busy || role.paused || !role.enabled || unavailable" @click="retry">重试</el-button>
        <button type="button" class="icon-button expand" :aria-expanded="expanded" :aria-label="`聚合同步详情：${role.name}`" :title="expanded ? '收起' : '详情'" @click="expanded = !expanded">
          <CloudIcon :name="expanded ? 'down' : 'more'" :size="19" />
        </button>
      </div>
    </div>
    <div class="group-route" :title="endpoints.join(' → ')">
      <CloudIcon name="folder" :size="14" />
      <span>{{ endpoints[0] || '未关联' }}</span><CloudIcon name="arrow" :size="14" /><span>{{ endpoints[1] || '未关联' }}</span>
    </div>
    <button class="pipeline" type="button" :aria-expanded="expanded" @click="expanded = !expanded">
      <span v-for="(step, i) in aggregateStages" :key="step.label" class="node"
        :class="role.status && i >= stageIndex ? (i === stageIndex ? role.status : '') : steps[i]?.latest_execution?.status">
        <span class="step-name"><i></i>{{ step.label }}</span>
        <small>{{ stageStatus(i) }}</small>
        <CloudIcon v-if="i < aggregateStages.length - 1" name="chevron" :size="13" />
      </span>
    </button>
    <div v-if="role.message && !running" class="group-note">{{ role.message }}</div>
    <el-collapse-transition>
      <div v-show="expanded" class="step-list">
        <div class="group-tools">
          <strong>{{ role.name }}</strong>
          <AggregateResetButton v-if="!running && canWrite" :task-id="role.task_id" :name="role.name"
            :version="role.reset_version" :disabled="submitting || busy" @refresh="emit('refresh')" />
        </div>
        <div v-for="(step, i) in steps" :key="i" class="step-detail">
          <div class="step-head">
            <b>{{ aggregateStages[i]?.label }}</b>
            <template v-if="step">
              <el-tag v-if="step.strategy.delete_source_after_success" type="warning" size="small">成功后删源</el-tag>
              <el-tag v-if="(step.aggregate_roles?.length || 0) > 1 || step.drama_task_uids?.length" type="info" size="small">共用</el-tag>
              <div class="actions">
                <el-button size="small" text bg :disabled="!step.latest_execution" @click="emit('log', step)">执行记录</el-button>
                <el-button v-if="canWrite" size="small" text bg :disabled="busy || running || !!role.status" @click="emit('edit', step)">编辑</el-button>
              </div>
            </template>
          </div>
          <template v-if="step">
            <div class="path">{{ step.source.type === 'local' ? '本地 · ' : '' }}{{ step.source.path }} → {{ step.target.type === 'local' ? '本地 · ' : '' }}{{ step.target.path }}</div>
            <div v-if="step.latest_execution" class="group-note">最近执行：{{ step.latest_execution.started_at.slice(0, 19).replace('T', ' ') }}<span v-if="step.latest_execution.status === 'failed'"> · {{ step.latest_execution.message }}</span></div>
          </template>
          <div v-else class="group-note">请在追剧任务中修复关联</div>
        </div>
      </div>
    </el-collapse-transition>
  </article>
</template>

<style scoped>
.sync-group {
  display: grid; grid-template-columns: minmax(0, 1fr) minmax(290px, 1.1fr) auto; align-items: center;
  column-gap: 18px; row-gap: 5px; min-width: 0; padding: 15px var(--list-pad, 20px); border-bottom: 1px solid var(--panel-border);
}
.sync-group:last-child { border-bottom: 0; }
.group-head { display: contents; }
.group-name, .actions, .pipeline, .node, .group-route, .step-name, .step-head, .group-tools { display: flex; align-items: center; gap: 8px; }
.group-name, .pipeline { background: none; color: inherit; padding: 0; border: 0; cursor: pointer; font: inherit; text-align: left; min-width: 0; }
.group-name { grid-area: 1 / 1; padding-right: 2px; }
.group-icon { background: var(--tint); color: var(--accent); padding: 6px; display: grid; place-items: center; border-radius: 9px; }
.group-title { display: flex; align-items: center; gap: 8px; min-width: 0; }
.group-title strong, .group-route span { min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.group-title strong { font-size: 15px; font-weight: 650; color: var(--ink); }
.group-title span { white-space: nowrap; font-size: 11px; color: var(--accent); }
.group-route { grid-area: 2 / 1; gap: 5px; min-width: 0; font-size: 12px; color: var(--text-secondary); }
.group-route :deep(svg) { flex-shrink: 0; }
.group-state { grid-area: 2 / 3; justify-self: end; color: var(--accent); font-size: 12px; font-weight: 550; overflow-wrap: anywhere; }
.group-state.muted { color: var(--text-secondary); }
.group-head > .actions { grid-area: 1 / 3; }
.actions { margin-left: auto; flex-wrap: wrap; justify-content: flex-end; gap: 9px; }
.actions .el-button + .el-button { margin-left: 0; }
.actions .expand { width: 29px; height: 30px; }
.pipeline { grid-area: 1 / 2 / 3 / 3; gap: 10px; padding: 10px; background: var(--surface-soft); border-radius: 10px; }
.node { position: relative; flex: 1; justify-content: center; flex-wrap: wrap; gap: 5px; font-size: 13px; color: var(--text-secondary); }
.step-name { gap: 5px; color: var(--ink); font-weight: 550; }
.step-name i { width: 6px; height: 6px; border-radius: 50%; background: var(--muted); }
.success .step-name i { background: var(--accent); }
.failed .step-name i { background: var(--el-color-danger); }
.running .step-name i { background: #4991f2; }
.node :deep(svg) { position: absolute; right: -11px; color: var(--muted); }
.node small, .group-note { font-size: 12px; overflow-wrap: anywhere; }
.node.success { color: var(--accent); }
.failed { color: var(--el-color-danger); }
.running { color: #216bdc; }
html[data-theme='dark'] .running { color: #85b8ff; }
.sync-group > .group-note, .step-list { grid-column: 1 / -1; }
.group-note, .path { margin-top: 5px; color: var(--text-secondary); overflow-wrap: anywhere; line-height: 1.6; }
.step-list { margin-top: 6px; background: var(--surface-soft); border-radius: 12px; padding: 12px 15px; min-width: 0; }
.step-head, .group-tools { flex-wrap: wrap; overflow-wrap: anywhere; font-size: 13px; }
.group-tools { justify-content: space-between; }
.step-detail { margin-top: 11px; padding-top: 11px; border-top: 1px solid var(--panel-border); }
.path { font-size: 13px; }
@container sync-list (max-width: 920px) {
  .sync-group { grid-template-columns: minmax(0, 1fr) auto; gap: 6px 12px; }
  .group-head > .actions { grid-area: 1 / 2; }
  .group-state { grid-area: 2 / 2; }
  .pipeline { grid-area: 3 / 1 / 4 / -1; }
}
@media (max-width: 767px) {
  .sync-group { padding-block: 10px 12px; gap: 5px 8px; }
  .group-icon { display: none; }
  .group-title { gap: 6px; }
  .group-title strong { font-size: 14px; }
  .group-title span, .group-state, .group-route, .node small { font-size: 11px; }
  .actions { gap: 6px; }
  .group-state { max-width: 132px; text-align: right; }
  .pipeline { margin-top: 4px; padding: 8px; }
  .node { font-size: 12px; gap: 4px; }
  .step-list { padding: 10px; }
}
@media (max-width: 380px) { .node { flex-direction: column; gap: 2px; } .group-title span { display: none; } }
@media (prefers-reduced-motion: reduce) { .sync-group :deep(.el-collapse-transition) { transition: none !important; } }
</style>
