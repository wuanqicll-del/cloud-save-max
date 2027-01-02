<script setup lang="ts">
import CloudIcon from '@/components/CloudIcon.vue'
import { browseDrive } from '@/features/drives/api'
import type { DriveBrowseItem } from '@/features/drives/types'
import type { DramaForm, DriveDestination } from './dramaForm'
import { saveAccount, savePath } from './dramaForm'
import { formatSize, formatTs } from '@/utils/fileDisplay'
import { useDirectoryBack } from '@/plugins/mobileLayers'

const props = defineProps<{
  state: DriveDestination & Pick<DramaForm, 'shareurl' | 'taskname'>
  locked: boolean
  isMobile: boolean
  loadHint: () => Promise<unknown>
  hint: string
}>()
const { state } = props

const drivePicker = reactive({
  visible: false,
  loading: false,
  target: 'main' as 'main' | 'quark',
  dirPath: '',
  pdir_fid: '' as string,
  drive_type: '' as string,
  paths: [] as Array<{ fid: string; name: string }>,
  items: [] as DriveBrowseItem[],
  sortBy: 'file_name' as 'file_name' | 'updated_at',
  sortOrder: 'asc' as 'asc' | 'desc',
  mobileSort: 'file_name:asc' as string,
})

function sortDriveList(by = drivePicker.sortBy, order = drivePicker.sortOrder) {
  drivePicker.sortBy = by
  drivePicker.sortOrder = order
  drivePicker.mobileSort = `${drivePicker.sortBy}:${drivePicker.sortOrder}`
  const direction = drivePicker.sortOrder === 'asc' ? 1 : -1
  drivePicker.items.sort((a, b) => {
    if (drivePicker.sortBy === 'updated_at') {
      const av = Number(a.updated_at) || 0
      const bv = Number(b.updated_at) || 0
      return (av - bv) * direction
    }
    const an = String(a.file_name || a.name || '').toLowerCase()
    const bn = String(b.file_name || b.name || '').toLowerCase()
    return an.localeCompare(bn) * direction
  })
}

function applyDriveMobileSort() {
  const [by, order] = String(drivePicker.mobileSort || '').split(':')
  if ((by === 'file_name' || by === 'updated_at') && (order === 'asc' || order === 'desc')) {
    sortDriveList(by, order)
  }
}

function onDriveSortChange(payload: any) {
  const prop = String(payload?.prop || '')
  const order = String(payload?.order || '')
  if (prop !== 'file_name' && prop !== 'updated_at') return
  if (order === 'ascending') sortDriveList(prop as any, 'asc')
  if (order === 'descending') sortDriveList(prop as any, 'desc')
}

function currentDrivePathLabel() {
  if (!drivePicker.paths.length) return '/'
  return `/${drivePicker.paths.map((x) => x.name).join('/')}`
}

let requestVersion = 0
useDirectoryBack(() => drivePicker.paths.length, driveGoBack)

async function browseDriveDir(dir_path: string) {
  const version = ++requestVersion
  drivePicker.loading = true
  const account_name = saveAccount(state, drivePicker.target)
  try {
    const data = await browseDrive({
      dir_path,
      account_name,
      shareurl: state.aggregate ? null : state.shareurl || null,
      max_items: 200,
    })
    if (version !== requestVersion || !drivePicker.visible) return
    drivePicker.dirPath = data.dir_path || dir_path
    drivePicker.pdir_fid = data.pdir_fid || (dir_path === '/' || dir_path === '0' ? '0' : drivePicker.pdir_fid)
    drivePicker.drive_type = data.drive_type || ''
    if (Array.isArray(data.paths) && data.paths.length) {
      drivePicker.paths = data.paths
    }
    drivePicker.items = data.exists ? data.items || [] : []
    sortDriveList(drivePicker.sortBy, drivePicker.sortOrder)
  } finally {
    if (version === requestVersion) drivePicker.loading = false
  }
}

async function openDrivePicker(target: 'main' | 'quark') {
  if (props.locked) return
  if (state.aggregate && !saveAccount(state, target)) return ElMessage.warning('请先选择对应的网盘账号')
  drivePicker.target = target
  drivePicker.visible = true
  drivePicker.sortBy = 'file_name'
  drivePicker.sortOrder = 'asc'
  drivePicker.mobileSort = 'file_name:asc'
  drivePicker.paths = []
  drivePicker.pdir_fid = ''
  drivePicker.items = []
  const version = ++requestVersion
  await props.loadHint()
  if (version !== requestVersion || !drivePicker.visible) return
  await browseDriveDir(savePath(state, target) || '/')
}

async function refreshDrivePicker() {
  if (drivePicker.pdir_fid) {
    await browseDriveDir(drivePicker.pdir_fid)
    return
  }
  await browseDriveDir(savePath(state, drivePicker.target) || '/')
}

function driveNavigateTo(fid: string, name?: string, opts?: { sliceToIndex?: number }) {
  const targetFid = String(fid || '').trim() || '0'
  if (targetFid === '0' || targetFid === '/') {
    drivePicker.paths = []
    drivePicker.pdir_fid = '0'
    browseDriveDir('/')
    return
  }

  const sliceToIndex = opts?.sliceToIndex
  if (typeof sliceToIndex === 'number' && sliceToIndex >= 0) {
    drivePicker.paths = drivePicker.paths.slice(0, sliceToIndex + 1)
  } else {
    const idx = drivePicker.paths.findIndex((p) => String(p.fid) === targetFid)
    if (idx !== -1) {
      drivePicker.paths = drivePicker.paths.slice(0, idx + 1)
    } else if (name) {
      drivePicker.paths = [...drivePicker.paths, { fid: targetFid, name: String(name) }]
    }
  }
  drivePicker.pdir_fid = targetFid
  browseDriveDir(targetFid)
}

function enterDriveDir(item: DriveBrowseItem) {
  if (!item.is_dir) return
  driveNavigateTo(item.fid, String(item.file_name || item.name || ''))
}

function driveGoRoot() {
  driveNavigateTo('0')
}

function driveGoBack() {
  if (!drivePicker.paths.length) {
    driveGoRoot()
    return
  }
  drivePicker.paths = drivePicker.paths.slice(0, -1)
  const target = drivePicker.paths.at(-1)
  const fid = target?.fid || '0'
  drivePicker.pdir_fid = fid
  browseDriveDir(fid === '0' ? '/' : fid)
}

function useCurrentDrivePath(withTaskname: boolean) {
  if (props.locked) return
  const base = currentDrivePathLabel()
  const hint = withTaskname ? props.hint : ''
  const path = hint ? `${base}/${hint}`.replace(/\/+/g, '/') : base
  if (drivePicker.target === 'quark') {
    state.quark_savepath = path
  } else {
    state.savepath = path
  }
  drivePicker.visible = false
}

defineExpose({ open: openDrivePicker })
</script>

<template>
  <el-dialog
    v-model="drivePicker.visible" :title="state.aggregate ? `选择${drivePicker.target === 'quark' ? '资源盘' : ' 115 '}保存目录` : '选择保存目录'"
    width="min(930px, 94vw)" :fullscreen="isMobile" append-to-body
  >
    <div class="directory-nav">
      <div class="directory-tools">
        <el-button :loading="drivePicker.loading" @click="refreshDrivePicker"><CloudIcon v-if="!drivePicker.loading" name="sync" :size="15" />刷新</el-button>
        <el-button @click="driveGoRoot">根目录</el-button>
        <el-button v-if="drivePicker.paths.length" @click="driveGoBack">返回上级</el-button>
      </div>
      <nav class="breadcrumbs" aria-label="网盘路径">
        <button type="button" @click="driveGoRoot"><CloudIcon name="folder" :size="16" />根目录</button>
        <template v-for="(item, idx) in drivePicker.paths" :key="item.fid">
          <CloudIcon name="chevron" :size="14" />
          <button v-if="idx !== drivePicker.paths.length - 1" type="button" @click="driveNavigateTo(item.fid, item.name, { sliceToIndex: idx })">{{ item.name }}</button>
          <span v-else aria-current="page">{{ item.name }}</span>
        </template>
      </nav>
    </div>
    <template v-if="isMobile">
      <div class="sort-line">
        <span>目录内容</span>
        <el-select v-model="drivePicker.mobileSort" size="small" aria-label="文件排序" @change="applyDriveMobileSort">
          <el-option label="文件名 ↑" value="file_name:asc" />
          <el-option label="文件名 ↓" value="file_name:desc" />
          <el-option label="修改日期 ↑" value="updated_at:asc" />
          <el-option label="修改日期 ↓" value="updated_at:desc" />
        </el-select>
      </div>
      <div v-loading="drivePicker.loading" class="folder-list">
        <button v-for="item in drivePicker.items" :key="item.fid" type="button" class="folder-entry" :disabled="!item.is_dir" @click="enterDriveDir(item)">
          <CloudIcon :name="item.is_dir ? 'folder' : 'logs'" :size="20" />
          <span class="folder-entry__body">
            <strong>{{ item.file_name || item.name }}</strong>
            <span class="folder-entry__meta">
              <span v-if="item.is_dir">{{ item.include_items != null ? `${item.include_items} 项` : '目录' }}</span>
              <span v-else>{{ formatSize(item.size) || '文件' }}</span>
              <span>{{ formatTs(item.updated_at) }}</span>
            </span>
          </span>
          <CloudIcon v-if="item.is_dir" name="chevron" :size="16" />
        </button>
        <div v-if="!drivePicker.loading && !drivePicker.items.length" class="folder-list__empty">目录为空</div>
      </div>
    </template>
    <el-table
      v-else :data="drivePicker.items" v-loading="drivePicker.loading" size="small" max-height="50vh"
      @row-click="enterDriveDir" @sort-change="onDriveSortChange"
    >
      <el-table-column prop="file_name" label="文件名" min-width="230" sortable="custom" show-overflow-tooltip>
        <template #default="{ row }">
          <span class="entry-name" :class="{ directory: row.is_dir }">
            <CloudIcon :name="row.is_dir ? 'folder' : 'logs'" :size="17" />{{ row.file_name || row.name }}
          </span>
        </template>
      </el-table-column>
      <el-table-column label="大小" width="130">
        <template #default="{ row }">
          <span v-if="row.is_dir">{{ row.include_items != null ? `${row.include_items}项` : '-' }}</span>
          <span v-else>{{ formatSize(row.size) }}</span>
        </template>
      </el-table-column>
      <el-table-column prop="updated_at" label="修改日期" width="170" sortable="custom">
        <template #default="{ row }">
          <span>{{ formatTs(row.updated_at) }}</span>
        </template>
      </el-table-column>
    </el-table>
    <template #footer>
      <div class="save-directory">
        <span>当前路径：{{ currentDrivePathLabel() }}</span>
        <div class="save-directory__actions">
          <el-button @click="useCurrentDrivePath(false)">当前文件夹</el-button>
          <el-button v-if="state.taskname.trim()" type="primary" @click="useCurrentDrivePath(true)">当前文件夹/{{ hint }}</el-button>
        </div>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped src="./folderEntries.css"></style>

<style scoped>
.directory-nav { display: grid; gap: 12px; padding-bottom: 12px; }
.directory-tools, .breadcrumbs, .save-directory__actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.directory-tools :deep(.el-button), .save-directory__actions :deep(.el-button) { margin: 0; }
.breadcrumbs { background: var(--surface-soft); padding: 9px 12px; color: var(--text-secondary); border-radius: 9px; gap: 4px; font-size: 13px; overflow-wrap: anywhere; }
.breadcrumbs button { display: inline-flex; align-items: center; gap: 6px; border: none; background: none; padding: 3px 0; color: var(--accent); font: inherit; text-align: left; cursor: pointer; }
.save-directory { display: grid; gap: 10px; width: 100%; }
.save-directory > span { text-align: left; color: var(--text-secondary); font-size: 12px; overflow-wrap: anywhere; }
.save-directory__actions { justify-content: flex-end; }
.save-directory__actions :deep(.el-button) { max-width: 100%; height: auto; min-height: 35px; white-space: normal; line-height: 1.4; overflow-wrap: anywhere; }
@media (max-width: 767px) {
  .save-directory__actions { display: grid; grid-template-columns: minmax(0, 1fr); }
  .save-directory__actions :deep(.el-button) { width: 100%; min-height: 40px; }
  .directory-tools :deep(.el-button) { padding-inline: 9px; font-size: 13px; }
}
</style>
