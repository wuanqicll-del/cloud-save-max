<script setup lang="ts">
import CloudIcon from '@/components/CloudIcon.vue'
import CloudStats from '@/components/CloudStats.vue'
import PageHeading from '@/components/PageHeading.vue'
import { useIsMobile } from '@/composables/useIsMobile'
import { TASK_RUN, TASK_WRITE } from '@/constants/permissions'
import { useAuthStore } from '@/stores/auth'
import { getNextExecutions } from '@/utils/cron'

import DramaTaskDrawer from './editor/DramaTaskDrawer.vue'
import DramaTaskCard from './DramaTaskCard.vue'
import DramaListTools from './DramaListTools.vue'
import DramaRunDialogs from './DramaRunDialogs.vue'
import DramaScheduler from './DramaScheduler.vue'
import { useDramaCollection } from './useDramaCollection'
import { useDramaExecutions } from './useDramaExecutions'
import { useDramaList } from './useDramaList'
import { useDramaMaintenance } from './useDramaMaintenance'
import { useDramaTaskActions } from './useDramaTaskActions'

const auth = useAuthStore()
const canWrite = computed(() => auth.permissions.includes(TASK_WRITE))
const canRun = computed(() => auth.permissions.includes(TASK_RUN))
const isMobile = useIsMobile()
const tools = ref<InstanceType<typeof DramaListTools>>()
const scheduleOpen = ref(false)
const now = ref(new Date())
let refreshTimer: number | undefined

const {
  loading, tasks, historyRevision, accounts, scheduler, syncTasks, activePlugins, destination,
  loadData, refreshAggregateProgress, refreshPluginsIfNeeded, refreshSyncTasksIfNeeded,
} = useDramaList()
const {
  drawerVisible, currentTask, submitting, syncTasksLoading, openDrawer, submitTask,
  deleteDialog, openDeleteDialog, closeDeleteDialog, confirmDelete, handleToggle,
} = useDramaTaskActions(loadData, refreshPluginsIfNeeded, refreshSyncTasksIfNeeded)
const drawerTask = computed(() => tasks.value.find((task) => task.id === currentTask.value?.id))
const {
  stopCompletedSaving, syncSnapshotsSaving, syncingSnapshotId,
  confirmStopCompleted, handleSyncSavepathSnapshots, handleSyncSingleSnapshot,
} = useDramaMaintenance(loadData)
const {
  runLogDialog, runAllDialog, isAggregateRunning, isRunning, runningStage,
  handleRun, confirmRunAll, stopRunLogStream, stopRunAllStream,
} = useDramaExecutions(tasks, loadData)
const { filters, rows, tabs, stats, drives, resetFilters } = useDramaCollection(tasks, destination, runningStage)

const nextCheck = computed(() => {
  const setting = scheduler.value
  if (!setting?.enabled || setting.timezone !== Intl.DateTimeFormat().resolvedOptions().timeZone) return ''
  if (!/^\S+\s+\S+\s+\*\s+\*\s+\*$/.test(setting.crontab.trim())) return ''
  const next = getNextExecutions(setting.crontab, 1)[0]
  if (!next) return ''
  const day = next.toDateString() === now.value.toDateString() ? '' : '明天 '
  return day + next.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false })
})

function runFiltered() {
  if (runAllDialog.running) runAllDialog.visible = true
  else void confirmRunAll(rows.value.map((entry) => entry.task))
}

onMounted(() => {
  void loadData()
  refreshTimer = window.setInterval(() => {
    if (Math.floor(Date.now() / 60000) !== Math.floor(now.value.getTime() / 60000)) now.value = new Date()
    refreshAggregateProgress(isRunning)
  }, 2500)
})

onBeforeUnmount(() => window.clearInterval(refreshTimer))
</script>

<template>
  <div class="shell-page drama-page">
    <PageHeading title="追剧片库" :count="tasks.length">
      <template #meta>
        <button v-if="scheduler" class="schedule-summary" type="button" title="全局调度" @click="scheduleOpen = true">
          <CloudIcon name="time" :size="15" />
          <template v-if="nextCheck">下次检查 <b>{{ nextCheck }}</b></template>
          <template v-else>全局调度 <b>{{ scheduler.enabled ? '已启用' : '已暂停' }}</b></template>
        </button>
      </template>
      <template #actions>
        <Teleport to="#page-tools" defer :disabled="isMobile">
          <button type="button" class="icon-button search-trigger" title="搜索剧集 (/)" aria-label="搜索剧集"
            :aria-expanded="tools?.searchOpen" @click="tools?.toggleSearch()">
            <CloudIcon :name="tools?.searchOpen ? 'close' : 'search'" :size="21" />
          </button>
        </Teleport>
        <el-button v-if="canWrite" type="primary" class="add-drama" :loading="syncTasksLoading" aria-label="添加追剧" @click="openDrawer(null)">
          <CloudIcon v-if="!syncTasksLoading" name="plus" :size="19" /><span class="action-label">添加追剧</span>
        </el-button>
      </template>
    </PageHeading>

    <section class="drama-collection" :aria-busy="loading">
      <DramaListTools ref="tools" :filters="filters" :tabs="tabs" :drives="drives" @reset="resetFilters">
        <template #summary><CloudStats :items="stats" compact /></template>
        <template #actions="{ close }">
          <el-button :loading="loading" @click="close(); loadData()">刷新列表</el-button>
          <el-button v-if="scheduler" @click="close(); scheduleOpen = true">全局调度</el-button>
          <el-button v-if="canRun" @click="close(); runFiltered()">{{ runAllDialog.running ? '查看批量日志' : '执行全部' }}</el-button>
          <el-button v-if="canWrite" :loading="syncSnapshotsSaving" @click="close(); handleSyncSavepathSnapshots()">同步保存快照</el-button>
          <el-button v-if="canWrite" :loading="stopCompletedSaving" @click="close(); confirmStopCompleted()">停止已完结任务</el-button>
        </template>
      </DramaListTools>
      <div v-loading="loading && !rows.length" class="library-grid">
        <DramaTaskCard
          v-for="entry in rows" :key="entry.task.task_uid || entry.task.id" :entry="entry"
          :can-run="canRun" :can-write="canWrite" :revision="historyRevision"
          :opening="syncTasksLoading" :syncing="syncingSnapshotId === entry.task.id"
          @edit="openDrawer(entry.task)" @remove="openDeleteDialog(entry.task)" @run="handleRun(entry.task)"
          @toggle="handleToggle(entry.task, !entry.task.enabled)" @refresh="loadData" @snapshot="handleSyncSingleSnapshot(entry.task)"
        />
        <el-empty v-if="!loading && !rows.length" :image-size="86" :description="tasks.length ? '没有符合条件的任务' : '暂无追剧任务'">
          <el-button v-if="tasks.length" @click="resetFilters">重置筛选</el-button>
          <el-button v-else-if="canWrite" type="primary" :loading="syncTasksLoading" @click="openDrawer(null)">添加追剧</el-button>
        </el-empty>
      </div>
    </section>

    <DramaScheduler v-if="scheduler" v-model="scheduler" v-model:open="scheduleOpen" :can-write="canWrite" />
    <DramaTaskDrawer
      v-if="canWrite"
      v-model="drawerVisible"
      :task="currentTask"
      :accounts="accounts"
      :plugins="activePlugins"
      :sync-tasks="syncTasks"
      :submitting="submitting"
      :aggregate-progress="drawerTask?.aggregate_progress ?? null"
      :aggregate-running="drawerTask ? isAggregateRunning(drawerTask) : false"
      @save="submitTask"
      @sync-created="refreshSyncTasksIfNeeded"
    />

    <el-dialog
      v-model="deleteDialog.visible"
      title="删除任务"
      width="min(92vw, 520px)"
      :close-on-click-modal="false"
      :close-on-press-escape="!deleteDialog.loading"
      :show-close="!deleteDialog.loading"
      @close="closeDeleteDialog"
    >
      <div class="delete-notice">
        <div>确认删除任务 <strong>{{ deleteDialog.task?.taskname || '' }}</strong> 吗？</div>
        <p>将一并删除执行记录、进度、快照、待清理记录，以及仅此任务使用的同步任务、同步记录和 TMDB 缓存。此操作不可撤销。</p>
        <div>共用的同步任务和缓存会保留。不会删除网盘或本地文件、目录。</div>
      </div>
      <template #footer>
        <el-button :disabled="deleteDialog.loading" @click="closeDeleteDialog">取消</el-button>
        <el-button type="danger" :loading="deleteDialog.loading" @click="confirmDelete">删除</el-button>
      </template>
    </el-dialog>

    <DramaRunDialogs
      :is-mobile="isMobile"
      :run-log-dialog="runLogDialog"
      :run-all-dialog="runAllDialog"
      @stop="stopRunLogStream"
      @stop-all="stopRunAllStream"
    />
  </div>
</template>

<style scoped>
.schedule-summary {
  display: inline-flex; align-items: center; gap: 6px; border: 0; background: none; padding: 0;
  font: inherit; color: var(--text-secondary); white-space: nowrap;
}
.schedule-summary b { font-weight: 550; }
.schedule-summary:hover, .search-trigger[aria-expanded=true] { color: var(--accent); }
.add-drama { height: 40px; padding-inline: 16px; border-radius: 11px; margin: 0; }
.library-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 20px; min-height: 140px; align-items: start; }
.library-grid .el-empty { grid-column: 1 / -1; }
.delete-notice { line-height: 1.7; overflow-wrap: anywhere; }
.delete-notice p { margin: 10px 0; color: var(--text-secondary); }
@media (min-width: 1560px) { .library-grid { gap: 25px; } }
@media (max-width: 1230px) { .library-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
@media (max-width: 966px) { .library-grid { gap: 14px; } }
@media (max-width: 767px) {
  .drama-page { gap: 0; }
  .add-drama { width: 34px; height: 34px; padding: 0; border-radius: 50%; }
  .library-grid { gap: 10px 9px; }
}
@media (max-width: 629px) { .library-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 374px) { .library-grid { gap: 8px; } }
</style>
