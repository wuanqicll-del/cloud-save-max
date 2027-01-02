<script setup lang="ts">
import { formatSize, formatTs } from '@/utils/fileDisplay'
import { filePercent } from './format'
import { statusText } from '@/features/tasks/status'
import type { useSyncExecutions } from './useSyncExecutions'
import { useSyncFileDisplay } from './useSyncFileDisplay'

type ExecutionState = ReturnType<typeof useSyncExecutions>
const props = defineProps<{
  isMobile: boolean
  canRun: boolean
  runLogDialog: ExecutionState['runLogDialog']
  runFileStats: ExecutionState['runFileStats']
}>()
const emit = defineEmits<{ closed: []; cancel: [] }>()
const runFileView = defineModel<'list' | 'tree'>('view', { required: true })
const {
  runFileEventsSorted, runFileTreeData, runFileTreeExpandedKeys,
  onRunFileTreeExpand, onRunFileTreeCollapse,
} = useSyncFileDisplay(props.runFileStats)

const dialogWidth = computed(() => (props.isMobile ? '100%' : 'min(900px, 94vw)'))
const dialogTop = computed(() => (props.isMobile ? '0' : '6vh'))
const counters = computed(() => [
  { label: '总文件', value: props.runFileStats.total_files },
  { label: '已同步', value: props.runFileStats.copied_files + props.runFileStats.deleted_files },
  { label: '已跳过', value: props.runFileStats.skipped_files },
  { label: '失败', value: props.runFileStats.failed_files },
])
const stageNames: Record<string, string> = {
  start: '准备', scan: '扫描文件', diff: '生成差异', apply: '执行同步', cleanup: '清理源文件', rescan: '刷新快照',
  error: '发生错误', aborting: '停止中', aborted: '已停止', sync_plugin_task_before: '插件前置', sync_plugin_run: '插件执行',
  sync_plugin_task_after: '插件收尾', sync_plugin_error: '插件异常',
}
function tagType(status: string) {
  if (status === 'success') return 'success'
  if (status === 'aborted' || status === 'skipped') return 'warning'
  if (status === 'failed') return 'danger'
  return 'info'
}

const runLogPre = ref<HTMLElement | null>(null)
watch(
  [() => props.runLogDialog.visible, () => props.runLogDialog.content],
  () => {
    if (!props.runLogDialog.visible) return
    nextTick(() => {
      const el = runLogPre.value
      if (el) el.scrollTop = el.scrollHeight
    })
  },
)
</script>

<template>
  <el-dialog
    :model-value="runLogDialog.visible"
    :title="runLogDialog.title"
    :width="dialogWidth"
    :top="dialogTop"
    :fullscreen="isMobile"
    @close="emit('closed')"
  >
    <div class="run-summary">
      <el-tag :type="tagType(runLogDialog.status)">{{ statusText(runLogDialog.status || 'unknown') }}</el-tag>
      <span v-if="runLogDialog.stage">{{ stageNames[runLogDialog.stage] || runLogDialog.stage }}</span>
      <span v-if="runLogDialog.startedAt">{{ formatTs(runLogDialog.startedAt) }}</span>
      <el-button v-if="canRun && runLogDialog.status === 'running'" type="danger" plain size="small"
        :disabled="!runLogDialog.executionId || runLogDialog.stopping || runLogDialog.stage === 'aborting'" @click="emit('cancel')">
        {{ runLogDialog.stopping || runLogDialog.stage === 'aborting' ? '停止中' : '停止任务' }}
      </el-button>
      <span v-if="runLogDialog.message" class="run-result">结果：{{ runLogDialog.message }}</span>
    </div>

    <div class="run-stats">
      <div v-for="item in counters" :key="item.label"><span>{{ item.label }}</span><strong>{{ item.value }}</strong></div>
    </div>

    <div class="file-tools">
      <span>{{ runFileStats.done_files }} / {{ runFileStats.total_files }} 文件</span>
      <el-radio-group v-model="runFileView" size="small">
        <el-radio-button label="list">列表</el-radio-button>
        <el-radio-button label="tree">树形</el-radio-button>
      </el-radio-group>
    </div>
    <el-progress :percentage="filePercent(runFileStats.done_files, runFileStats.total_files)" :stroke-width="6" class="run-bar" />

    <div v-if="runFileView === 'list'">
      <el-table :data="runFileEventsSorted" size="small" :height="isMobile ? '38dvh' : 320" empty-text="暂无文件记录">
        <el-table-column label="状态" :width="isMobile ? 78 : 88">
          <template #default="{ row }">
            <el-tag :type="tagType(row.status)" size="small">{{ statusText(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="动作" :width="isMobile ? 56 : 74">
          <template #default="{ row }">
            <span :class="{ deletion: row.action === 'delete' }">{{ row.action === 'copy' ? '复制' : row.action === 'delete' ? '删除' : row.action || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column v-if="isMobile" label="文件与信息" min-width="117">
          <template #default="{ row }">
            <div class="mobile-file">{{ row.path }}<small v-if="row.size != null">{{ formatSize(row.size) }}</small><small v-if="row.message">{{ row.message }}</small></div>
          </template>
        </el-table-column>
        <el-table-column v-else prop="path" label="路径" min-width="180" show-overflow-tooltip />
        <el-table-column v-if="!isMobile" label="大小" width="100">
          <template #default="{ row }">
            <span>{{ row.size != null ? formatSize(row.size) : '-' }}</span>
          </template>
        </el-table-column>
        <el-table-column v-if="!isMobile" prop="message" label="信息" min-width="118" show-overflow-tooltip />
      </el-table>
    </div>
    <div v-else>
      <el-tree
        ref="runFileTreeRef"
        :data="runFileTreeData"
        node-key="key"
        :expand-on-click-node="false"
        :default-expanded-keys="runFileTreeExpandedKeys"
        class="run-tree"
        @node-expand="onRunFileTreeExpand"
        @node-collapse="onRunFileTreeCollapse"
      >
        <template #default="{ data }">
          <span class="tree-label">{{ data.label }}</span>
          <el-tag v-if="data.kind === 'file'" size="small" :type="tagType(data.status)">{{ statusText(data.status) }}</el-tag>
        </template>
      </el-tree>
    </div>

    <h3 class="raw-heading">原始日志</h3>
    <pre ref="runLogPre" class="raw-log">{{ runLogDialog.content || '' }}</pre>
  </el-dialog>
</template>

<style scoped>
.run-summary, .file-tools { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 12px; color: var(--text-secondary); font-size: 13px; overflow-wrap: anywhere; }
.run-summary .el-button { margin-left: auto; }
.run-result { width: 100%; line-height: 1.5; }
.run-stats { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); padding-block: 13px; margin: 14px 0; border-radius: 12px; background: var(--surface-soft); }
.run-stats div { display: grid; gap: 4px; padding-inline: clamp(10px, 2vw, 19px); font-size: 12px; color: var(--text-secondary); overflow-wrap: anywhere; }
.run-stats div + div { border-left: 1px solid var(--panel-border); }
.run-stats strong { font-size: 21px; color: var(--ink); font-variant-numeric: tabular-nums; }
.file-tools { justify-content: space-between; }
.run-bar { margin-block: 9px 12px; }
.deletion { color: var(--el-color-danger); }
.mobile-file { padding-block: 4px; overflow-wrap: anywhere; }
.mobile-file small { display: block; font-size: 11px; color: var(--text-secondary); }
.run-tree { overflow: auto; max-height: min(38dvh, 320px); }
.run-tree :deep(.el-tree-node__content) { height: auto; min-height: 34px; padding-block: 4px; }
.tree-label { white-space: normal; overflow-wrap: anywhere; margin-right: 8px; }
.raw-heading { font-size: 14px; margin: 15px 0 8px; }
.raw-log { height: 100px; margin: 0; overflow: auto; padding: 10px 12px; border-radius: 10px; font-size: 12px; line-height: 1.7; white-space: pre-wrap; overflow-wrap: anywhere; background: var(--surface-soft); }
@media (max-width: 420px) { .run-stats strong { font-size: 18px; } .run-summary { font-size: 12px; } }
</style>
