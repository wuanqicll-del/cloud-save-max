<script setup lang="ts">
import { ElMessage } from 'element-plus'

import CloudIcon from '@/components/CloudIcon.vue'
import { browseOpenList } from '@/features/openlist/api'
import { browseLocalSync } from '@/features/sync/api'
import type { SyncEndpoint } from './types'
import type { PathBrowseItem, PathBrowsePath } from '@/types/pathBrowse'
import { formatSize, formatTs } from '@/utils/fileDisplay'
import { useDirectoryBack } from '@/plugins/mobileLayers'

type Endpoint = 'source' | 'target'
const props = defineProps<{ taskName: string; isMobile?: boolean; compact?: boolean }>()
const emit = defineEmits<{ pick: [endpoint: Endpoint, path: string] }>()

const pathPicker = reactive({
  visible: false,
  loading: false,
  endpoint: 'source' as Endpoint,
  endpointType: 'openlist' as SyncEndpoint['type'],
  dirPath: '',
  exists: true,
  paths: [] as PathBrowsePath[],
  items: [] as PathBrowseItem[],
  sortBy: 'file_name' as 'file_name' | 'updated_at',
  sortOrder: 'asc' as 'asc' | 'desc',
})

const visibleItems = computed(() => props.compact ? pathPicker.items.filter((item) => item.is_dir) : pathPicker.items)
const currentPath = computed(() => {
  if (props.compact) return pathPicker.dirPath || '/'
  if (pathPicker.endpointType === 'openlist') return normalizeOpenListPath(pathPicker.dirPath)
  return pathPicker.dirPath ? `data/sync/${pathPicker.dirPath}` : 'data/sync'
})

function normalizeOpenListPath(value: string) {
  let p = String(value || '').trim()
  if (!p) return '/'
  if (!p.startsWith('/')) p = `/${p}`
  return p
}

function normalizeLocalRelative(value: string) {
  return String(value || '')
    .trim()
    .replace(/\\/g, '/')
    .replace(/^\/+/, '')
}

function sortPickerItems(by = pathPicker.sortBy, order = pathPicker.sortOrder) {
  pathPicker.sortBy = by
  pathPicker.sortOrder = order
  const direction = pathPicker.sortOrder === 'asc' ? 1 : -1
  pathPicker.items.sort((a, b) => {
    if (pathPicker.sortBy === 'updated_at') {
      const av = Number(a?.updated_at) || 0
      const bv = Number(b?.updated_at) || 0
      return (av - bv) * direction
    }
    const an = String(a?.name || '').toLowerCase()
    const bn = String(b?.name || '').toLowerCase()
    return an.localeCompare(bn) * direction
  })
}

function onPickerSortChange(payload: any) {
  const prop = String(payload?.prop || '')
  const order = String(payload?.order || '')
  if (prop !== 'name' && prop !== 'updated_at') return
  const by = prop === 'updated_at' ? 'updated_at' : 'file_name'
  if (order === 'ascending') sortPickerItems(by, 'asc')
  if (order === 'descending') sortPickerItems(by, 'desc')
}

function sanitizeFolderName(name: string) {
  return String(name || '')
    .trim()
    .replace(/[\\/]+/g, '_')
}

function browsePath(value: string) {
  const openList = pathPicker.endpointType === 'openlist'
  if (props.compact) return value || (openList ? '/' : '')
  return openList ? normalizeOpenListPath(value) : normalizeLocalRelative(value)
}

let requestVersion = 0

async function refreshPathPicker() {
  const version = ++requestVersion
  pathPicker.loading = true
  try {
    const openList = pathPicker.endpointType === 'openlist'
    const browse = openList ? browseOpenList : browseLocalSync
    const data = await browse({ path: browsePath(pathPicker.dirPath), max_items: 500 })
    if (version !== requestVersion || !pathPicker.visible) return
    pathPicker.dirPath = String(data.dir_path || (openList ? '/' : ''))
    pathPicker.exists = Boolean(data.exists)
    pathPicker.paths = data.paths || []
    pathPicker.items = data.items || []
    if (!props.compact) sortPickerItems()
  } catch (error: any) {
    if (version !== requestVersion || !pathPicker.visible) return
    pathPicker.paths = []
    pathPicker.items = []
    pathPicker.exists = false
    if (!props.compact) throw error
    ElMessage.error(error?.message || '加载路径失败')
  } finally {
    if (version === requestVersion) pathPicker.loading = false
  }
}

async function open(endpoint: Endpoint, { type, path }: SyncEndpoint) {
  pathPicker.endpoint = endpoint
  pathPicker.endpointType = type
  pathPicker.paths = []
  pathPicker.items = []
  pathPicker.exists = true
  pathPicker.sortBy = 'file_name'
  pathPicker.sortOrder = 'asc'
  pathPicker.dirPath = browsePath(path)
  pathPicker.visible = true
  await refreshPathPicker()
}

defineExpose({ open })

async function enterPickerDir(item: PathBrowseItem) {
  if (!item.is_dir) return
  await pickCrumb(item.path)
}

async function pickCrumb(path: string) {
  pathPicker.dirPath = String(path || '')
  await refreshPathPicker()
}

function useCurrentPickerPath(withTaskname: boolean) {
  if (pathPicker.loading) return
  const base = browsePath(pathPicker.dirPath)
  if (!props.compact && pathPicker.endpointType === 'local' && !base) {
    ElMessage.warning('本地路径需要选择 data/sync 下的子目录')
    return
  }

  let finalPath = base
  if (withTaskname) {
    const n = sanitizeFolderName(props.taskName)
    if (n) finalPath = `${base}/${n}`.replace(/\/+/g, '/')
  }

  emit('pick', pathPicker.endpoint, finalPath)
  pathPicker.visible = false
}

async function pickerGoRoot() {
  pathPicker.dirPath = pathPicker.endpointType === 'openlist' ? '/' : ''
  await refreshPathPicker()
}

useDirectoryBack(() => browsePath(pathPicker.dirPath).split('/').filter(Boolean).length, pickerGoBack)

async function pickerGoBack() {
  if (pathPicker.endpointType === 'openlist') {
    const p = normalizeOpenListPath(pathPicker.dirPath)
    if (p === '/' || !p) {
      await pickerGoRoot()
      return
    }
    const segs = p.split('/').filter(Boolean)
    segs.pop()
    pathPicker.dirPath = segs.length ? `/${segs.join('/')}` : '/'
    await refreshPathPicker()
    return
  }
  const rel = normalizeLocalRelative(pathPicker.dirPath)
  if (!rel) {
    await pickerGoRoot()
    return
  }
  const segs = rel.split('/').filter(Boolean)
  segs.pop()
  pathPicker.dirPath = segs.join('/')
  await refreshPathPicker()
}
</script>

<template>
  <el-dialog v-model="pathPicker.visible" :title="compact ? '选择路径' : '选择目录'" :width="compact ? 'min(620px, 94vw)' : 'min(820px, 94vw)'"
    :top="isMobile ? '0' : '6vh'" :fullscreen="isMobile" append-to-body>
    <div class="picker-top">
      <el-tag type="info">{{ pathPicker.endpointType === 'openlist' ? 'OpenList' : '本地 data/sync' }}</el-tag>
      <el-tag v-if="!pathPicker.exists" type="danger">不存在</el-tag>
      <el-button v-if="pathPicker.paths.length" text @click="pickerGoBack">返回上级</el-button>
      <el-button :loading="pathPicker.loading" text @click="refreshPathPicker"><CloudIcon v-if="!pathPicker.loading" name="sync" :size="15" />刷新</el-button>
    </div>
    <nav class="crumbs" aria-label="目录路径">
      <button type="button" @click="pickerGoRoot">根目录</button>
      <template v-for="(p, idx) in pathPicker.paths" :key="p.path">
        <CloudIcon name="chevron" :size="12" />
        <button v-if="compact || idx < pathPicker.paths.length - 1" type="button" @click="pickCrumb(p.path)">{{ p.name }}</button>
        <span v-else>{{ p.name }}</span>
      </template>
    </nav>
    <el-table
      :data="visibleItems"
      v-loading="pathPicker.loading"
      size="small"
      :max-height="isMobile ? '48dvh' : compact ? 300 : 420"
      :empty-text="compact ? '当前目录没有子文件夹' : '此目录为空'"
      @row-click="!compact && enterPickerDir($event)"
      @row-dblclick="compact && enterPickerDir($event)"
      @sort-change="onPickerSortChange"
    >
      <el-table-column prop="name" :label="compact ? '文件夹名称' : '文件名'" :min-width="isMobile ? 118 : 225" :sortable="compact ? false : 'custom'">
        <template #default="{ row }">
          <button v-if="row.is_dir" type="button" class="picker-item folder" @click.stop="enterPickerDir(row)">
            <CloudIcon name="folder" :size="16" /><span>{{ row.name }}</span>
          </button>
          <span v-else class="picker-item"><CloudIcon name="logs" :size="15" /><span>{{ row.name }}<small v-if="isMobile"> · {{ formatSize(row.size) }}</small></span></span>
        </template>
      </el-table-column>
      <el-table-column v-if="!compact && !isMobile" label="大小" width="100">
        <template #default="{ row }">
          <span v-if="row.is_dir">-</span>
          <span v-else>{{ formatSize(row.size) }}</span>
        </template>
      </el-table-column>
      <el-table-column prop="updated_at" label="修改日期" :width="isMobile ? 108 : 155" :sortable="compact ? false : 'custom'">
        <template #default="{ row }">
          <span>{{ compact && !row.updated_at ? '—' : formatTs(row.updated_at) }}</span>
        </template>
      </el-table-column>
    </el-table>
    <template #footer>
      <div class="current-path">当前路径：{{ currentPath }}</div>
      <div class="pick-actions">
        <el-button v-if="compact" @click="pathPicker.visible = false">取消</el-button>
        <el-button type="primary" :disabled="pathPicker.loading" @click="useCurrentPickerPath(false)">{{ compact ? '使用此路径' : '使用当前文件夹' }}</el-button>
        <el-button v-if="!compact && taskName.trim()" class="pick-named" :title="`使用当前文件夹/${taskName.trim()}`" :disabled="pathPicker.loading" @click="useCurrentPickerPath(true)">
          <span>使用当前文件夹/{{ taskName.trim() }}</span>
        </el-button>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
.picker-top, .crumbs, .pick-actions, .picker-item { display: flex; align-items: center; gap: 7px; }
.picker-top, .crumbs, .pick-actions { flex-wrap: wrap; }
.picker-top .el-button { margin: 0; padding-inline: 8px; }
.picker-top .el-button:first-of-type { margin-left: auto; }
.crumbs { padding: 9px 12px; margin: 10px 0 12px; border-radius: 10px; color: var(--text-secondary); font-size: 13px; background: var(--surface-soft); overflow-wrap: anywhere; }
.crumbs button, button.picker-item { padding: 0; border: none; cursor: pointer; text-align: left; background: transparent; color: var(--accent); font: inherit; overflow-wrap: anywhere; }
.picker-item { padding-block: 6px; min-width: 0; }
button.picker-item { width: 100%; min-height: 36px; font-size: 13px; }
.picker-item :deep(svg) { flex: none; }
.picker-item span { color: var(--ink); min-width: 0; overflow-wrap: anywhere; }
.picker-item small { color: var(--text-secondary); }
.folder:hover span { color: var(--accent); }
.current-path { width: 100%; text-align: left; color: var(--text-secondary); font-size: 13px; line-height: 1.55; overflow-wrap: anywhere; margin-bottom: 12px; }
.pick-actions { justify-content: flex-end; }
.pick-actions .el-button + .el-button { margin: 0; }
.pick-named { max-width: 100%; }
.pick-named :deep(span) { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
@media (max-width: 520px) { .pick-named { width: 100%; } }
</style>
