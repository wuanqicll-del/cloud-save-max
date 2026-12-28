<script setup lang="ts">
import { ElMessage, ElMessageBox } from 'element-plus'
import { cancelAggregateQueue, retryAggregateSync, setAggregateSyncEnabled } from '@/api/syncTasks'
import type { AggregateRole, SyncTaskItem } from '@/types/syncTasks'
import { aggregateStages } from './aggregatePlan'
import AggregateResetButton from './AggregateResetButton.vue'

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
const submitting = ref(false)
const stageLabels = { transfer: '转存', download: '下载', upload: '上传', library: '入库' }
const statusLabels: Record<string, string> = { running: '运行中', failed: '失败', success: '完成', aborted: '已停止', skipped: '跳过' }
const active = computed(() => props.steps.find((s) => s?.latest_execution?.status === 'running' && !s.latest_execution.finished_at))
const running = computed(() => props.role.status === 'running' || Boolean(active.value))
const stopping = computed(() => active.value?.latest_execution?.stage === 'aborting' || !!active.value?.latest_execution?.cancel_requested_at)
const unavailable = computed(() => props.steps.some((s) => !s?.enabled))
const stageIndex = computed(() => ['download', 'upload', 'library'].indexOf(props.role.stage || ''))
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
  return ''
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
  <el-card class="sync-group" shadow="never">
    <div class="group-head">
      <strong>{{ role.name }}</strong>
      <el-tag size="small" effect="plain">聚合同步</el-tag>
      <el-tag v-if="stateText" size="small" :type="role.status === 'failed' ? 'danger' : running ? 'warning' : 'info'">{{ stateText }}</el-tag>
      <div class="actions">
        <el-switch v-if="canWrite" :model-value="!role.paused" :disabled="running || submitting" aria-label="启用聚合同步" @change="toggle" />
        <el-button v-if="role.queue_version && canRun" size="small" type="danger" :loading="submitting" @click="stopQueue">停止</el-button>
        <el-button v-else-if="active && canRun" size="small" type="danger" :disabled="stopping || submitting" @click="emit('stop', active)">{{ stopping ? '停止中' : '停止' }}</el-button>
        <el-button v-else-if="canRun && !running && role.reset_version && role.stage !== 'transfer'" size="small" type="primary"
          :loading="submitting" :disabled="busy || role.paused || !role.enabled || unavailable" @click="retry">重试</el-button>
        <AggregateResetButton v-if="!running && canWrite" :task-id="role.task_id" :name="role.name"
          :version="role.reset_version" :disabled="submitting || busy" @refresh="emit('refresh')" />
        <el-button size="small" text bg :aria-expanded="expanded" @click="expanded = !expanded">{{ expanded ? '收起' : '详情' }}</el-button>
      </div>
    </div>
    <div class="pipeline">
      <div v-for="(step, i) in aggregateStages" :key="step.label" class="node">
        <span>{{ step.label }}</span>
        <small :class="role.status && i >= stageIndex ? (i === stageIndex ? role.status : '') : steps[i]?.latest_execution?.status">{{ stageStatus(i) }}</small>
      </div>
    </div>
    <div v-if="role.message && !running" class="group-note">{{ role.message }}</div>
    <el-collapse-transition>
      <div v-show="expanded">
        <div v-for="(step, i) in steps" :key="i" class="step-detail">
          <div class="group-head">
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
  </el-card>
</template>

<style scoped>
.sync-group { min-width: 0; --el-card-padding: 14px; }
.group-head, .actions, .pipeline, .node { display: flex; align-items: center; gap: 8px; }
.group-head { flex-wrap: wrap; overflow-wrap: anywhere; font-size: 14px; }
.group-head strong { font-size: 15px; }
.actions { margin-left: auto; flex-wrap: wrap; justify-content: flex-end; }
.actions .el-button + .el-button { margin-left: 0; }
.pipeline { margin-top: 10px; padding: 9px; background: var(--el-fill-color-light); border-radius: 8px; }
.node { position: relative; flex: 1; justify-content: center; font-size: 13px; }
.node:not(:last-child)::after { content: '→'; position: absolute; right: -10px; color: var(--el-text-color-placeholder); }
.node small, .group-note { color: var(--el-text-color-secondary); font-size: 12px; }
.node .success { color: var(--el-color-success); }
.node .failed { color: var(--el-color-danger); }
.node .running { color: var(--el-color-primary); }
.step-detail { margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--el-border-color-lighter); }
.group-note, .path { margin-top: 6px; overflow-wrap: anywhere; }
.path { font-size: 13px; color: var(--el-text-color-regular); }
@media (max-width: 540px) { .node { flex-direction: column; gap: 3px; } .sync-group { --el-card-padding: 10px; } }
@media (prefers-reduced-motion: reduce) { .sync-group :deep(.el-collapse-transition) { transition: none !important; } }
</style>
