<script setup lang="ts">
import CloudIcon from '@/components/CloudIcon.vue'
import TaskCover from '@/components/TaskCover.vue'
import AggregateResetButton from '@/features/aggregate/AggregateResetButton.vue'
import { formatTs } from '@/utils/fileDisplay'
import TaskRecentExecutions from './TaskRecentExecutions.vue'
import { progressTagText, progressTooltip } from './progress'
import type { DramaEntry } from './useDramaCollection'

const props = defineProps<{
  entry: DramaEntry
  canWrite: boolean
  canRun: boolean
  revision: number
  opening: boolean
  syncing: boolean
  runText: string
}>()
const emit = defineEmits<{
  close: []; run: []; edit: []; toggle: []; refresh: []; snapshot: []
}>()
const visible = ref(true)
const task = computed(() => props.entry.task)
const aggregate = computed(() => task.value.aggregate_progress)
const info = computed(() => progressTooltip(task.value))
const lastRun = computed(() => task.value.executions?.[0])
</script>

<template>
  <el-dialog v-model="visible" title="任务详情" width="min(92vw, 560px)" class="drama-detail-dialog"
    align-center append-to-body @closed="emit('close')">
    <div class="detail-summary">
      <div class="details-title">
        <TaskCover :task="task" class="detail-image" />
        <div>
          <strong>{{ task.taskname }}</strong>
          <span>{{ entry.subtitle }}</span>
        </div>
        <span class="detail-state"><CloudIcon :name="entry.state.icon" :size="15" />{{ entry.state.label }}</span>
      </div>
      <dl class="detail-rows">
        <dt>目标账号</dt><dd>{{ entry.account }}</dd>
        <dt>保存路径</dt><dd>{{ task.savepath || '—' }}</dd>
        <dt>已存 / 已播</dt><dd>{{ progressTagText(task) }}</dd>
        <dt>快照时间</dt><dd>{{ formatTs(info?.snapshot) || '—' }}<span v-if="info?.reason"> · {{ info.reason }}</span></dd>
        <template v-if="aggregate">
          <dt>聚合阶段</dt>
          <dd>
            <strong>{{ entry.aggregateText }}</strong>
            <AggregateResetButton v-if="!entry.running" :task-id="task.id" :name="task.taskname" :version="aggregate.reset_version" @refresh="emit('refresh')" />
            <div v-if="aggregate.message">{{ aggregate.message }}</div>
            <div v-if="aggregate.status !== 'running'">重试会继续当前批次；重置后下次追剧将重新核对进度。</div>
          </dd>
        </template>
      </dl>
    </div>
    <TaskRecentExecutions :task-id="task.id" :revision="revision" :status="aggregate?.status || lastRun?.status" />
    <template v-if="canRun || canWrite" #footer>
      <div class="detail-actions">
        <el-button v-if="canWrite" @click="emit('toggle')">{{ task.enabled ? '暂停追剧' : '启用追剧' }}</el-button>
        <el-button v-if="canWrite" :loading="syncing" @click="emit('snapshot')">同步快照</el-button>
        <el-button v-if="canWrite" :loading="opening" @click="emit('edit')">编辑</el-button>
        <el-button v-if="canRun" type="primary" :disabled="entry.running" @click="emit('run')">{{ runText }}</el-button>
      </div>
    </template>
  </el-dialog>
</template>

<style>
.el-dialog.drama-detail-dialog {
  display: flex;
  flex-direction: column;
  max-height: calc(100vh - 24px);
  max-height: calc(100dvh - 2 * max(12px, env(safe-area-inset-top), env(safe-area-inset-bottom)));
  overflow: hidden;
}
.drama-detail-dialog > .el-dialog__body {
  display: grid;
  grid-template-rows: minmax(0, max-content) minmax(min(128px, 28dvh), 1fr);
  min-height: 0;
  color: var(--regular);
  font-size: 13px;
}
</style>

<style scoped>
.detail-summary { overflow: auto; overscroll-behavior: contain; }
.details-title, .detail-state, .detail-actions { display: flex; align-items: center; gap: 8px; }
.details-title { background: var(--surface-soft); border-radius: 12px; padding: 10px; color: var(--text-secondary); }
.details-title strong { display: block; color: var(--ink); font-size: 16px; }
.detail-image { width: 76px; height: 55px; }
.detail-state { margin-left: auto; white-space: nowrap; gap: 4px; color: var(--ink); }
.detail-rows { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 8px 16px; margin: 18px 0 0; }
.detail-rows dt { color: var(--text-secondary); }
.detail-rows dd { margin: 0; }
.detail-rows .el-button { margin-left: 8px; }
.detail-actions { justify-content: flex-end; flex-wrap: wrap; }
.detail-actions .el-button { margin: 0; }
@media (max-width: 440px) {
  .detail-image { width: 52px; height: 43px; }
  .detail-state { font-size: 12px; }
  .detail-actions { width: 100%; display: grid; grid-template-columns: 1fr 1fr; }
  .detail-actions .el-button:only-child { grid-column: 1 / -1; }
}
</style>
