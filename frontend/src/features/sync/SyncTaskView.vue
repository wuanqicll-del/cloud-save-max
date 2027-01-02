<script setup lang="ts">
import CloudIcon from '@/components/CloudIcon.vue'
import ActionMenu from '@/components/ActionMenu.vue'
import CloudStats from '@/components/CloudStats.vue'
import PageHeading from '@/components/PageHeading.vue'
import AggregateSyncCard from '@/features/aggregate/AggregateSyncCard.vue'
import { useIsMobile } from '@/composables/useIsMobile'
import { SYNC_RUN, SYNC_WRITE } from '@/constants/permissions'
import { useAuthStore } from '@/stores/auth'
import type { SyncTaskItem } from '@/features/sync/types'
import { formatTs } from '@/utils/fileDisplay'

import SyncRunDialog from './SyncRunDialog.vue'
import SyncTaskDrawer from './SyncTaskDrawer.vue'
import SyncTaskRow from './SyncTaskRow.vue'
import { statusText } from '@/features/tasks/status'
import { useSyncExecutions } from './useSyncExecutions'
import { useSyncStatusPolling, useSyncTasks } from './useSyncTasks'
import { useBackStep } from '@/router/mobileBack'

const auth = useAuthStore()
const canWrite = computed(() => auth.permissions.includes(SYNC_WRITE))
const canRun = computed(() => auth.permissions.includes(SYNC_RUN))
const isMobile = useIsMobile()
const {
  loading, taskIndex, dramaTasks, activePlugins, filters, filteredTasks, groups, totals, tabs,
  isDbRunning, hasRunning, refreshRunningStatuses, loadData, confirmStopTask, confirmDelete,
} = useSyncTasks()
const {
  history, showHistory, inspectExecution, runLogDialog, runFileStats, runFileView,
  runSync, cancelRunTask, onRunLogDialogClosed, anyTaskRunning, isStreaming,
} = useSyncExecutions(isDbRunning, loadData)
useSyncStatusPolling(hasRunning, refreshRunningStatuses, isStreaming)

const drawerVisible = ref(false)
const selected = ref<SyncTaskItem | null>(null)
const currentTask = computed(() => selected.value && (taskIndex.value.get(selected.value.id) ?? selected.value))
const stats = computed(() => [
  { label: '普通同步', value: totals.value.ordinary, unit: '项', icon: 'folder' },
  { label: '聚合同步', value: totals.value.aggregate, unit: '组', icon: 'plugin' },
  { label: '运行中', value: totals.value.running, unit: '项', icon: 'sync' },
])
const search = ref<HTMLInputElement>()
const searching = ref(false)
useBackStep(() => searching.value, toggleSearch)
const kindOptions = [
  { label: '全部类型', value: 'all' },
  { label: '普通同步', value: 'ordinary' },
  { label: '聚合同步', value: 'aggregate' },
]

function openEditor(row: SyncTaskItem | null) {
  selected.value = row
  drawerVisible.value = true
}

function toggleSearch() {
  searching.value = !searching.value
  if (searching.value) nextTick(() => search.value?.focus())
  else filters.keyword = ''
}

function resetFilters() {
  Object.assign(filters, { enabled: 'all', kind: 'all', keyword: '' })
}

onMounted(loadData)
</script>

<template>
  <div class="shell-page sync-page">
    <PageHeading title="同步任务" :count="totals.ordinary + totals.aggregate">
      <template #meta>追剧完成后自动触发，也可手动执行</template>
      <template #actions>
        <button v-if="isMobile" type="button" class="icon-button" :aria-expanded="searching" aria-label="搜索同步任务" @click="toggleSearch">
          <CloudIcon :name="searching ? 'close' : 'search'" :size="21" />
        </button>
        <el-button v-else :loading="loading" @click="loadData"><CloudIcon v-if="!loading" name="sync" :size="16" />刷新</el-button>
        <el-button v-if="canWrite" type="primary" aria-label="新建同步任务" @click="openEditor(null)">
          <CloudIcon name="plus" :size="19" /><span class="action-label">新建同步任务</span>
        </el-button>
      </template>
    </PageHeading>
    <CloudStats :items="stats" />
    <section class="sync-list" aria-label="同步任务列表" :aria-busy="loading">
      <div class="list-tools">
        <div class="filter-tabs" role="group" aria-label="按启用状态筛选">
          <button v-for="tab in tabs" :key="tab.value" type="button" :aria-pressed="filters.enabled === tab.value" @click="filters.enabled = tab.value">
            {{ tab.label }}<small>{{ tab.count }}</small>
          </button>
        </div>
        <label v-show="!isMobile || searching || filters.keyword" class="sync-search">
          <CloudIcon name="search" :size="16" />
          <input ref="search" v-model="filters.keyword" type="search" placeholder="搜索名称或路径" aria-label="搜索名称或路径" @keydown.esc="filters.keyword = ''; searching = false" />
        </label>
        <div class="list-tools-end">
          <button v-if="isMobile" class="icon-button" :disabled="loading" type="button" aria-label="刷新任务" @click="loadData">
            <CloudIcon name="sync" :size="17" :class="{ 'is-loading': loading }" />
          </button>
          <ActionMenu placement="bottom-end" @command="filters.kind = $event">
            <button type="button" class="icon-button filter-button" :class="{ selected: filters.kind !== 'all' }" aria-label="按任务类型筛选" title="按任务类型筛选">
              <CloudIcon name="filter" :size="18" />
            </button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item v-for="opt in kindOptions" :key="opt.value" :command="opt.value">
                  <span class="kind-option">{{ opt.label }}<CloudIcon v-if="filters.kind === opt.value" name="check" :size="15" /></span>
                </el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </ActionMenu>
        </div>
      </div>
      <div v-loading="loading" class="sync-results">
        <AggregateSyncCard
          v-for="group in groups" :key="group.role.task_id" :role="group.role" :steps="group.steps"
          :can-run="canRun" :can-write="canWrite" :busy="anyTaskRunning()"
          @edit="openEditor" @stop="confirmStopTask" @log="showHistory" @refresh="refreshRunningStatuses"
        />
        <template v-if="filteredTasks.length">
          <div class="sync-columns list-head" aria-hidden="true">
            <span>任务名称</span><span>源与目标路径</span><span>文件进度</span><span>任务状态</span><span>最近执行</span><span>操作</span>
          </div>
          <SyncTaskRow
            v-for="row in filteredTasks" :key="row.uid" :row="row" :can-run="canRun" :can-write="canWrite"
            :busy="anyTaskRunning()" @edit="openEditor" @run="runSync" @stop="confirmStopTask" @history="showHistory" @delete="confirmDelete"
          />
        </template>
        <el-empty v-if="!loading && !groups.length && !filteredTasks.length" :image-size="86" :description="taskIndex.size ? '没有符合条件的任务' : '还没有同步任务'">
          <el-button v-if="taskIndex.size" @click="resetFilters">清除筛选</el-button>
          <el-button v-else-if="canWrite" type="primary" @click="openEditor(null)">新建同步任务</el-button>
        </el-empty>
      </div>
    </section>

    <el-dialog v-model="history.visible" :title="`执行记录：${history.task?.name || ''}`" width="min(640px, 94vw)" :fullscreen="isMobile">
      <el-table :data="history.rows" max-height="65vh" size="small" empty-text="暂无执行记录">
        <el-table-column label="开始时间" min-width="124"><template #default="{ row }">{{ formatTs(row.started_at) }}</template></el-table-column>
        <el-table-column label="状态" width="82"><template #default="{ row }">{{ statusText(row.status) }}</template></el-table-column>
        <el-table-column width="68"><template #default="{ row }"><el-button size="small" text type="primary" @click="inspectExecution(row)">日志</el-button></template></el-table-column>
      </el-table>
    </el-dialog>
    <SyncTaskDrawer v-if="canWrite" v-model="drawerVisible" :task="currentTask" :is-mobile="isMobile" :can-write="canWrite"
      :drama-tasks="dramaTasks" :active-plugins="activePlugins" :reload="loadData" />
    <SyncRunDialog v-model:view="runFileView" :run-log-dialog="runLogDialog" :run-file-stats="runFileStats"
      :is-mobile="isMobile" :can-run="canRun" @closed="onRunLogDialogClosed" @cancel="cancelRunTask" />
  </div>
</template>

<style scoped>
.sync-page { min-width: 0; }
@media (max-width: 940px) { .sync-page :deep(.page-heading__meta) { display: none; } }
.sync-list {
  --list-pad: clamp(16px, 2vw, 28px);
  container: sync-list / inline-size;
  min-width: 0; background: var(--panel-bg); border: 1px solid var(--panel-border); border-radius: var(--panel-radius); overflow: hidden;
}
.list-tools, .filter-tabs, .filter-tabs button, .sync-search, .list-tools-end, .kind-option { display: flex; align-items: center; }
.list-tools { min-height: 69px; padding: 0 var(--list-pad); gap: 12px; border-bottom: 1px solid var(--panel-border); }
.filter-tabs { gap: clamp(16px, 2.2vw, 36px); height: 68px; margin-right: auto; }
.filter-tabs button {
  position: relative; gap: 7px; height: 100%; border: 0; background: none; cursor: pointer; padding: 0;
  font: inherit; font-size: 14px; white-space: nowrap; color: var(--text-secondary);
}
.filter-tabs small { font-size: 12px; line-height: 20px; padding: 0 7px; background: var(--surface-soft); border-radius: 6px; }
.filter-tabs button[aria-pressed='true'] { color: var(--accent); font-weight: 650; }
.filter-tabs button[aria-pressed='true'] small, .filter-button.selected { color: var(--accent); background: var(--tint); }
.filter-tabs button[aria-pressed='true']::after { content: ''; position: absolute; inset: auto 0 0; height: 3px; background: currentColor; border-radius: 4px 4px 0 0; }
.sync-search { gap: 8px; width: clamp(165px, 18vw, 265px); height: 36px; border: 1px solid var(--panel-border); border-radius: 10px; padding-inline: 11px; color: var(--muted); }
.sync-search:focus-within { border-color: var(--accent); }
.sync-search input { flex: 1; min-width: 0; border: 0; outline: 0; font: inherit; font-size: 13px; color: var(--ink); background: transparent; }
.sync-search input::placeholder { color: var(--muted); }
.filter-button { border: 1px solid var(--panel-border); }
.kind-option { min-width: 100px; justify-content: space-between; gap: 12px; }
.sync-results { min-height: 86px; }
.sync-list :deep(.sync-columns) {
  display: grid; align-items: center; padding-inline: var(--list-pad); gap: clamp(8px, 1.2vw, 18px);
  grid-template-columns: minmax(0, 1.32fr) minmax(0, 1.6fr) minmax(0, 1fr) minmax(82px, .68fr) minmax(86px, .75fr) 104px;
}
.list-head { min-height: 40px; font-size: 12px; color: var(--text-secondary); background: var(--surface-soft); border-bottom: 1px solid var(--panel-border); }
.list-head span:last-child { text-align: right; padding-right: 17px; }
@container sync-list (max-width: 885px) {
  .sync-list :deep(.sync-columns) { grid-template-columns: minmax(0, 1.25fr) minmax(0, 1.45fr) minmax(64px, .75fr) 80px 100px; gap: 8px; }
  .list-head span:nth-child(5) { display: none; }
}
@media (max-width: 767px) {
  .sync-list { --list-pad: var(--phone-edge); margin-inline: calc(-1 * var(--phone-edge)); border: 0; border-radius: 0; box-shadow: none; }
  .list-tools { padding-right: 8px; min-height: 45px; flex-wrap: wrap; gap: 0; }
  .filter-tabs { gap: clamp(9px, 3.6vw, 24px); height: 45px; }
  .filter-tabs button { font-size: 13px; gap: 4px; }
  .filter-tabs small, .filter-tabs button[aria-pressed='true'] small { background: none; padding: 0; font-size: 11px; }
  .filter-tabs button[aria-pressed='true']::after { height: 2px; }
  .filter-button { border: 0; }
  .sync-search { order: -1; width: 100%; margin: 3px 7px 2px 0; background: var(--surface-soft); }
  .sync-list :deep(.sync-columns) { grid-template-columns: minmax(0, 1fr) auto auto; gap: 8px; padding-right: 8px; }
  .sync-list .list-head { display: none; }
}
@media (max-width: 355px) {
  .filter-tabs button { font-size: 12px; }
  .list-tools-end .icon-button { width: 30px; }
}
</style>
