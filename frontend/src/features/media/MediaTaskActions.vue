<script setup lang="ts">
import { ElMessage } from 'element-plus'
import CloudIcon from '@/components/CloudIcon.vue'
import { DRIVE_ACCOUNT_READ, PLUGIN_READ, SYNC_READ } from '@/constants/permissions'
import { useAuthStore } from '@/stores/auth'
import TmdbChoices from './TmdbChoices.vue'
import type { DoubanListItem, TMDBBrief } from './types'
import { searchTMDB } from './api'
import { bestTitle, matchByYear, normalizeDoubanTitleForTMDBSearch } from './matching'
import DramaTaskDrawer from '@/features/drama/editor/DramaTaskDrawer.vue'
import { createTask, fetchTasks, updateTask } from '@/features/drama/api'
import { fetchSyncTasks } from '@/features/sync/api'
import { fetchDriveAccounts } from '@/features/drives/api'
import { fetchPlugins } from '@/features/plugins/api'
import type { DriveAccountItem } from '@/features/drives/types'
import type { PluginItem } from '@/features/plugins/api'
import type { SyncTaskItem } from '@/features/sync/types'
import type { TaskItem } from '@/features/drama/types'

const props = defineProps<{ configured: boolean; mediaType?: string }>()
const auth = useAuthStore()

const accounts = ref<DriveAccountItem[]>([])
const plugins = ref<PluginItem[]>([])

const activePlugins = computed(() => {
  return plugins.value.filter((item) => Boolean(item.installed) && Boolean(item.enabled))
})
const tasksCache = ref<TaskItem[]>([])
const tasksLoading = ref(false)
const syncTasks = ref<SyncTaskItem[]>([])

const taskDrawer = reactive({
  visible: false,
  submitting: false,
  currentTask: null as TaskItem | null,
  presetTaskname: '' as string,
  presetTmdb: null as { tmdb_id: number; tmdb_media_type: 'movie' | 'tv' } | null,
})

const existingTaskDialog = reactive({
  visible: false,
  count: 0,
  target: null as TaskItem | null,
  tmdb: null as { tmdb_id: number; tmdb_media_type: 'movie' | 'tv' } | null,
  presetTaskname: '' as string,
})

const tmdbPick = reactive({
  visible: false,
  loading: false,
  items: [] as TMDBBrief[],
  selectedId: 0,
  mediaType: '' as 'movie' | 'tv' | '',
  sourceTitle: '' as string,
  sourceYear: '' as string,
})

function candidateTitle(item: any, mediaType: any) {
  const mt = String(mediaType || '').toLowerCase() === 'movie' ? 'movie' : 'tv'
  return mt === 'movie' ? String(item?.title || '') : String(item?.name || '')
}

async function ensureTaskDepsLoaded() {
  if (tasksLoading.value) return
  tasksLoading.value = true
  try {
    const [acc, pls, ts] = await Promise.all([
      auth.permissions.includes(DRIVE_ACCOUNT_READ) ? fetchDriveAccounts() : [],
      auth.permissions.includes(PLUGIN_READ) ? fetchPlugins() : [],
      fetchTasks(),
    ])
    accounts.value = acc || []
    plugins.value = pls || []
    tasksCache.value = ts || []
  } finally {
    tasksLoading.value = false
  }
}

function pickLatestTask(items: TaskItem[]) {
  return [...items].sort((a, b) => String(b.updated_at || '').localeCompare(String(a.updated_at || '')))[0] || null
}

function findExistingDramaTasks(tmdb_id: number, tmdb_media_type: 'movie' | 'tv') {
  return (tasksCache.value || []).filter((t) => {
    if (!t || t.task_type !== 'drama') return false
    if (Number(t.tmdb_id) !== Number(tmdb_id)) return false
    return String(t.tmdb_media_type || '').toLowerCase() === tmdb_media_type
  })
}

async function loadSyncTasks() {
  if (!auth.permissions.includes(SYNC_READ)) {
    syncTasks.value = []
    return
  }
  try {
    syncTasks.value = (await fetchSyncTasks()) || []
  } catch {
    syncTasks.value = []
  }
}

async function openNewDramaTask(presetTaskname: string, tmdb_id: number, tmdb_media_type: 'movie' | 'tv') {
  await loadSyncTasks()
  taskDrawer.currentTask = null
  taskDrawer.presetTaskname = String(presetTaskname || '').trim()
  taskDrawer.presetTmdb = { tmdb_id, tmdb_media_type }
  taskDrawer.visible = true
}

async function openEditDramaTask(task: TaskItem) {
  await loadSyncTasks()
  taskDrawer.currentTask = task
  taskDrawer.presetTaskname = ''
  taskDrawer.presetTmdb = null
  taskDrawer.visible = true
}

function openExistingTaskDialog(target: TaskItem, count: number, tmdb: { tmdb_id: number; tmdb_media_type: 'movie' | 'tv' }, presetTaskname: string) {
  existingTaskDialog.count = Number(count) || 0
  existingTaskDialog.target = target
  existingTaskDialog.tmdb = tmdb
  existingTaskDialog.presetTaskname = String(presetTaskname || '').trim()
  existingTaskDialog.visible = true
}

function closeExistingTaskDialog() {
  existingTaskDialog.visible = false
  existingTaskDialog.count = 0
  existingTaskDialog.target = null
  existingTaskDialog.tmdb = null
  existingTaskDialog.presetTaskname = ''
}

function confirmEditExistingTask() {
  const target = existingTaskDialog.target
  closeExistingTaskDialog()
  if (target) openEditDramaTask(target)
}

function confirmCreateNewTask() {
  const tmdb = existingTaskDialog.tmdb
  const name = existingTaskDialog.presetTaskname
  closeExistingTaskDialog()
  if (tmdb) openNewDramaTask(name, tmdb.tmdb_id, tmdb.tmdb_media_type)
}

async function openTaskWithExistingChoice(tmdb: { tmdb_id: number; tmdb_media_type: 'movie' | 'tv' }, presetTaskname: string) {
  await ensureTaskDepsLoaded()
  const existed = findExistingDramaTasks(tmdb.tmdb_id, tmdb.tmdb_media_type)
  if (existed.length) {
    const target = pickLatestTask(existed)
    if (target) {
      openExistingTaskDialog(target, existed.length, tmdb, presetTaskname)
      return
    }
  }
  openNewDramaTask(presetTaskname, tmdb.tmdb_id, tmdb.tmdb_media_type)
}

async function oneClickAddFromTmdbRow(row: TMDBBrief) {
  const mt = String(row.media_type || '').trim().toLowerCase()
  if (mt !== 'movie' && mt !== 'tv') {
    ElMessage.warning('不支持的媒体类型')
    return
  }
  const tmdbId = Number((row as any).id) || 0
  if (tmdbId <= 0) {
    ElMessage.warning('缺少 TMDB ID')
    return
  }
  await openTaskWithExistingChoice({ tmdb_id: tmdbId, tmdb_media_type: mt }, bestTitle(row) || '')
}

async function showTmdbPickForDouban(row: DoubanListItem) {
  if (!props.configured) {
    ElMessage.warning('未配置 TMDB API Key，无法一键添加任务')
    return
  }
  const title = String(row.title || '').trim()
  const year = String(row.year || '').trim()
  if (!title) {
    ElMessage.warning('缺少标题')
    return
  }
  const searchTitle = normalizeDoubanTitleForTMDBSearch(title) || title
  const mediaType = String(props.mediaType || '').trim().toLowerCase()
  const type = mediaType === 'movie' ? 'movie' : 'tv'

  tmdbPick.visible = true
  tmdbPick.loading = true
  tmdbPick.items = []
  tmdbPick.selectedId = 0
  tmdbPick.mediaType = type
  tmdbPick.sourceTitle = title
  tmdbPick.sourceYear = year
  try {
    const data = await searchTMDB({ q: searchTitle, type: type, year: year || undefined, page: 1 })
    if (!data.configured) {
      ElMessage.warning('未配置 TMDB API Key')
      tmdbPick.visible = false
      return
    }
    const list = data.items || []
    tmdbPick.items = list
    if (list.length) {
      const picked = matchByYear(list, type, year)
      tmdbPick.selectedId = Number(picked.id) || 0
    }
  } finally {
    tmdbPick.loading = false
  }
}

async function confirmTmdbPick() {
  const id = Number(tmdbPick.selectedId) || 0
  if (id <= 0) return
  const item = (tmdbPick.items || []).find((x) => Number(x.id) === id) || null
  if (!item) return
  const mt = tmdbPick.mediaType
  if (mt !== 'movie' && mt !== 'tv') return
  tmdbPick.visible = false
  await openTaskWithExistingChoice({ tmdb_id: id, tmdb_media_type: mt }, candidateTitle(item, mt) || '')
}

async function handleTaskSave(payload: any) {
  if (taskDrawer.submitting) return
  taskDrawer.submitting = true
  try {
    if (taskDrawer.currentTask?.id) {
      await updateTask(taskDrawer.currentTask.id, payload)
      ElMessage.success('任务已更新')
    } else {
      await createTask(payload)
      ElMessage.success('任务已创建')
    }
    taskDrawer.visible = false
    taskDrawer.currentTask = null
    taskDrawer.presetTaskname = ''
    taskDrawer.presetTmdb = null
    tasksCache.value = await fetchTasks()
  } finally {
    taskDrawer.submitting = false
  }
}

defineExpose({ oneClickAddFromTmdbRow, showTmdbPickForDouban })
</script>

<template>
  <el-dialog
    v-model="existingTaskDialog.visible" title="已存在追剧任务" width="min(500px, 94vw)"
    :close-on-click-modal="false" @close="closeExistingTaskDialog"
  >
    <p>该影视已关联 <strong>{{ existingTaskDialog.count }}</strong> 个追剧任务。可以修改最近更新的任务，也可以继续添加。</p>
    <div class="existing">
      <CloudIcon name="show" :size="22" />
      <div>
        <strong>{{ existingTaskDialog.target?.taskname }}</strong>
        <div class="existing__date">最近更新：{{ existingTaskDialog.target?.updated_at || '-' }}</div>
      </div>
    </div>
    <template #footer>
      <div class="task-options">
        <el-button text @click="closeExistingTaskDialog">取消</el-button>
        <el-button @click="confirmCreateNewTask">添加新任务</el-button>
        <el-button type="primary" @click="confirmEditExistingTask">修改已有任务</el-button>
      </div>
    </template>
  </el-dialog>

  <el-dialog v-model="tmdbPick.visible" title="选择 TMDB 条目" width="min(640px, 94vw)">
    <div v-loading="tmdbPick.loading" class="pick-list">
      <p>为《{{ tmdbPick.sourceTitle }}》{{ tmdbPick.sourceYear ? `（${tmdbPick.sourceYear}）` : '' }}选择对应的{{ tmdbPick.mediaType === 'movie' ? '电影' : '剧集' }}。</p>
      <TmdbChoices
        :items="tmdbPick.items" :selected-id="tmdbPick.selectedId" :media-type="tmdbPick.mediaType"
        @select="tmdbPick.selectedId = $event"
      />
      <p v-if="!tmdbPick.loading && !tmdbPick.items.length">未找到候选条目，可取消后改用顶部 TMDB 搜索。</p>
    </div>
    <template #footer>
      <el-button @click="tmdbPick.visible = false">取消</el-button>
      <el-button type="primary" :disabled="!tmdbPick.selectedId" @click="confirmTmdbPick">确定</el-button>
    </template>
  </el-dialog>

  <DramaTaskDrawer
    v-model="taskDrawer.visible"
    :task="taskDrawer.currentTask"
    :accounts="accounts"
    :plugins="activePlugins"
    :sync-tasks="syncTasks"
    :submitting="taskDrawer.submitting"
    :preset-taskname="taskDrawer.presetTaskname"
    :preset-tmdb="taskDrawer.presetTmdb"
    @save="handleTaskSave"
  />
</template>

<style scoped>
p { margin: 0 0 14px; color: var(--text-secondary); font-size: 14px; line-height: 1.7; overflow-wrap: anywhere; }
.pick-list { min-height: 114px; }
.existing { display: flex; align-items: center; gap: 12px; color: var(--accent); background: var(--tint); border-radius: 12px; padding: 15px; }
.existing > div { min-width: 0; overflow-wrap: anywhere; }
.existing strong { color: var(--ink); }
.existing__date { margin-top: 5px; font-size: 12px; color: var(--text-secondary); }
.task-options { display: flex; justify-content: flex-end; gap: 8px; }
.task-options :deep(.el-button) { margin: 0; }
@media (max-width: 470px) {
  .task-options { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); }
  .task-options :deep(.el-button) { width: 100%; padding-inline: 4px; }
  .task-options :deep(.el-button:first-child) { grid-area: 2 / 1 / 3 / -1; }
}
</style>
