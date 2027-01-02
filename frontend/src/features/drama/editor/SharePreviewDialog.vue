<script setup lang="ts">
import CloudIcon from '@/components/CloudIcon.vue'
import PreviewOutcome from './PreviewOutcome.vue'
import type { SharePreviewItem } from '@/features/search/shares'
import type { TaskSuggestionItem } from '@/features/search/resources'
import { detectDriveTypeByUrl } from '@/features/drives/driveType'
import type { DramaForm } from './dramaForm'
import { saveAccount } from './dramaForm'
import { formatSize, formatTs } from '@/utils/fileDisplay'
import type { SharerCommand, useSharers } from './useSharers'
import { useSharePreviewCache } from './sharePreviewCache'
import { usePickerBack } from '@/plugins/mobileLayers'

const props = defineProps<{
  state: Pick<DramaForm,
    'aggregate' | 'account_choice' | 'quark_account_name' | 'shareurl' | 'taskname' | 'savepath' |
    'pattern' | 'replace' | 'ignore_extension' | 'addition' | 'tmdb_id' | 'tmdb_media_type'
  >
  taskUid?: string
  resourceDrive: string | null
  isMobile: boolean
  sharers: ReturnType<typeof useSharers>
}>()
const emit = defineEmits<{
  blocked: [name: string]
  preferred: [name: string, preferred: boolean]
}>()
const { state, sharers } = props
const { isSharerPreferred, isSharerBlocked } = sharers
const loadPreview = useSharePreviewCache(sharers.previewCacheMinutes)
usePickerBack()

const sharePicker = reactive({
  visible: false,
  loading: false,
  shareurl: '' as string,
  root_shareurl: '' as string,
  pdir_fid: null as string | null,
  stack: [] as Array<{ name: string; pdir_fid: string; parent?: { url: string; fid: string | null } }>,
  items: [] as SharePreviewItem[],
  sharerName: '' as string,
  isPreferredSharer: false,
  folderBlockReason: '' as string,
})

function previewSuggestion(item: TaskSuggestionItem) {
  const url = String(item.shareurl || '').trim()
  if (!url) return
  sharePicker.sharerName = (item.share_author_name || '').trim()
  sharePicker.isPreferredSharer = Boolean(item.is_preferred_sharer)
  nextTick(() => {
    openSharePicker(url)
  })
}

async function updateSharer(command: SharerCommand) {
  const name = sharePicker.sharerName
  if (!await sharers.update(name, command)) return
  if (command === 'prefer' || command === 'unprefer') {
    sharePicker.isPreferredSharer = command === 'prefer'
    emit('preferred', name, sharePicker.isPreferredSharer)
  } else if (command === 'block') {
    sharePicker.sharerName = ''
    emit('blocked', name)
  }
}

function sortUpdatedAt(a: any, b: any) {
  const av = Number(a?.updated_at) || 0
  const bv = Number(b?.updated_at) || 0
  return av - bv
}

function sortFileNameRe(a: any, b: any) {
  const an = String(a?.file_name_re || a?.file_name_saved || a?.file_name || a?.name || '').toLowerCase()
  const bn = String(b?.file_name_re || b?.file_name_saved || b?.file_name || b?.name || '').toLowerCase()
  return an.localeCompare(bn, undefined, { numeric: true })
}

function extractShareFid(url: string) {
  const mq = url.match(/(?:\?|&)fid=([^&#]+)/)
  if (mq?.[1] && !['0', 'root'].includes(String(mq[1]).trim())) return String(mq[1]).trim()
  const m1 = url.match(/#\/list\/share\/([a-zA-Z0-9]{6,64})/)
  if (m1?.[1]) return m1[1]
  const m2 = url.match(/\/([a-fA-F0-9]{32})-?[^/]*$/)
  if (m2?.[1]) return m2[1]
  return null
}

function isCloud139HashShareurl(shareurl: string) {
  return /^https?:\/\/(?:yun|caiyun)\.139\.com/i.test(String(shareurl || '').trim())
}

function getShareurl(shareurl: string, dir?: { fid?: string; name?: string }) {
  const raw = String(shareurl || '').trim()
  const fid = String(dir?.fid || '').trim()
  if (isCloud139HashShareurl(raw)) {
    const [head, fragment = ''] = raw.split('#', 2)
    if (fragment) {
      const [fragPath, fragQuery = ''] = fragment.split('?', 2)
      const parts = fragQuery
        .split('&')
        .map((x) => String(x || '').trim())
        .filter((x) => x && !x.startsWith('fid='))
      if (fid && !['0', 'root'].includes(fid)) parts.push(`fid=${encodeURIComponent(fid)}`)
      return `${head}#${parts.length ? `${fragPath}?${parts.join('&')}` : fragPath}`
    }
    let nextHead = head.replace(/([?&])fid=[^&#]*/g, '$1').replace(/[?&]+$/, '').replace('?&', '?')
    if (fid && !['0', 'root'].includes(fid)) {
      nextHead = `${nextHead}${nextHead.includes('?') ? '&' : '?'}fid=${encodeURIComponent(fid)}`
    }
    return nextHead
  }
  if (!fid || fid === '0') {
    const match = raw.match(/.*s\/[a-zA-Z0-9\-_]+(\?[^#]*)?/)
    return (match ? match[0] : raw.split('#')[0]).trim()
  }
  if (raw.includes(fid)) {
    const m = raw.match(new RegExp(`.*/${fid}[^/]*`))
    if (m?.[0]) return m[0]
  }
  if (raw.includes('#/list/share')) {
    return `${raw.split('#')[0]}#/list/share/${fid}`
  }
  return `${raw.split('#')[0]}#/list/share/${fid}`
}

async function openSharePicker(overrideUrl?: string) {
  const url = overrideUrl || state.shareurl.trim()
  if (!url) {
    ElMessage.warning('请先填写分享链接')
    return
  }
  if (state.aggregate) {
    const driveType = detectDriveTypeByUrl(url)
    if (!props.resourceDrive) return ElMessage.warning('请先选择资源账号')
    if (driveType !== props.resourceDrive) return ElMessage.warning('分享链接与所选资源网盘不匹配')
  }
  mobileSort.value = ''
  sharePicker.visible = true
  sharePicker.root_shareurl = getShareurl(url, { fid: '0' })
  sharePicker.shareurl = url
  sharePicker.sharerName = ''
  sharePicker.isPreferredSharer = false
  sharePicker.folderBlockReason = ''
  sharePicker.items = []
  const fid = extractShareFid(sharePicker.shareurl)
  sharePicker.stack = fid ? [{ name: '当前目录', pdir_fid: fid }] : []
  await refreshSharePicker(null)
}

let requestVersion = 0

async function refreshSharePicker(pdir_fid: string | null) {
  const version = ++requestVersion
  sharePicker.pdir_fid = pdir_fid
  sharePicker.folderBlockReason = ''
  try {
    const isQuark = detectDriveTypeByUrl(sharePicker.shareurl) === 'quark'
    const target = state.aggregate ? 'quark' : 'main'
    const result = loadPreview({
      shareurl: sharePicker.shareurl,
      account_name: saveAccount(state, target),
      primary_account_name: target === 'quark' ? saveAccount(state, 'main') : undefined,
      aggregate: state.aggregate || undefined,
      pdir_fid: pdir_fid ?? undefined,
      max_items: 200,
      taskname: state.taskname || undefined,
      pattern: state.pattern || undefined,
      replace: state.replace || undefined,
      savepath: target === 'quark' && !saveAccount(state, 'main') ? undefined : state.savepath || undefined,
      ignore_extension: state.ignore_extension,
      min_size: state.addition?.min_size || undefined,
      filter_words: state.addition?.filter_words || undefined,
      file_filter: state.addition?.file_filter || undefined,
      file_filter_mode: state.addition?.file_filter_mode || undefined,
      file_min_date: state.addition?.file_min_date || undefined,
      filename_min_date: state.addition?.filename_min_date || undefined,
      dir_min_date: state.addition?.dir_min_date || undefined,
      folder_filter: state.addition?.folder_filter || undefined,
      folder_exclude: state.addition?.folder_exclude || undefined,
      folder_filter_mode: state.addition?.folder_filter_mode || undefined,
      folder_exclude_mode: state.addition?.folder_exclude_mode || undefined,
      folder_priority: state.addition?.folder_priority || undefined,
      folder_priority_mode: state.addition?.folder_priority_mode || undefined,
      tmdb_id: state.tmdb_id ?? undefined,
      tmdb_media_type: state.tmdb_media_type || undefined,
      rename_mode: (state.addition as any)?.rename_mode || undefined,
      task_uid: props.taskUid || undefined,
    })
    sharePicker.loading = result instanceof Promise
    const data = result instanceof Promise ? await result : result
    if (version !== requestVersion || !sharePicker.visible) return
    sharePicker.folderBlockReason = String(data.folder_filter_reason || '').trim()
    sharePicker.items = data.items || []
    if (data.share_author_name && (!state.aggregate || isQuark)) {
      sharePicker.sharerName = data.share_author_name
      sharePicker.isPreferredSharer = isSharerPreferred(data.share_author_name)
    }
  } finally {
    if (version === requestVersion) sharePicker.loading = false
  }
}

function enterShareDir(item: SharePreviewItem) {
  if (!item.is_dir) return
  if (item.filtered_by_folder) {
    ElMessage.warning(item.filtered_by_folder)
    return
  }
  const parent = { url: sharePicker.shareurl, fid: sharePicker.pdir_fid }
  sharePicker.stack.push({ name: item.name, pdir_fid: item.fid, parent })
  sharePicker.shareurl = getShareurl(sharePicker.root_shareurl, { fid: item.fid, name: item.name })
  refreshSharePicker(item.fid)
}

function goShareBack() {
  const parent = sharePicker.stack.pop()?.parent
  sharePicker.shareurl = parent?.url ?? sharePicker.root_shareurl
  refreshSharePicker(parent?.fid ?? null)
}

function onShareRowClick(row: SharePreviewItem) {
  if (!row.is_dir) return
  enterShareDir(row)
}

function pickShareFolderCurrent() {
  if (sharePicker.folderBlockReason) {
    ElMessage.warning(sharePicker.folderBlockReason)
    return
  }
  const current = sharePicker.stack.at(-1)
  if (current?.pdir_fid && current?.name !== '当前目录') {
    state.shareurl = getShareurl(sharePicker.root_shareurl, { fid: current.pdir_fid, name: current.name })
    sharePicker.visible = false
    ElMessage.success('已选择分享文件夹')
    return
  }
  const fid = extractShareFid(sharePicker.shareurl)
  if (fid) {
    state.shareurl = sharePicker.shareurl
    sharePicker.visible = false
    ElMessage.success('已选择分享文件夹')
    return
  }
  if (sharePicker.items.length) {
    state.shareurl = sharePicker.root_shareurl
    sharePicker.visible = false
    ElMessage.success('已选择分享链接')
    return
  }
  ElMessage.warning('请先进入某个文件夹后再选择')
}

const mobileSort = ref('')
const mobileItems = computed(() => {
  const [key, direction] = (mobileSort.value || '').split(':')
  if (!key) return sharePicker.items
  const compare = key === 'time' ? sortUpdatedAt : sortFileNameRe
  return [...sharePicker.items].sort((a, b) => direction === 'asc' ? compare(a, b) : compare(b, a))
})

defineExpose({ open: openSharePicker, previewSuggestion })
</script>

<template>
  <el-dialog v-model="sharePicker.visible" title="选择需转存的文件夹" class="share-preview-dialog" width="min(1050px, 94vw)" :fullscreen="isMobile" append-to-body>
    <div class="preview-info">
      <div v-if="sharePicker.sharerName" class="sharer-tools">
        <span>分享者</span>
        <el-tag :type="sharePicker.isPreferredSharer ? 'success' : 'info'">{{ sharePicker.sharerName }}</el-tag>
        <el-button v-if="isSharerPreferred(sharePicker.sharerName)" size="small" type="info" plain @click="updateSharer('unprefer')">移除优选</el-button>
        <el-button v-else size="small" type="success" plain @click="updateSharer('prefer')">加入优选</el-button>
        <el-button v-if="isSharerBlocked(sharePicker.sharerName)" size="small" type="info" plain @click="updateSharer('unblock')">取消屏蔽</el-button>
        <el-button v-else size="small" type="danger" plain @click="updateSharer('block')">屏蔽</el-button>
      </div>
      <div class="preview-path">
        <CloudIcon name="folder" :size="16" />
        <span>/{{ sharePicker.stack.filter((x) => x.name !== '当前目录').map((x) => x.name).join('/') }}</span>
      </div>
      <el-alert
        v-if="sharePicker.folderBlockReason"
        :title="sharePicker.folderBlockReason"
        type="warning"
        :closable="false"
        show-icon
        style="margin-bottom: 6px"
      />
    </div>
    <template v-if="isMobile">
      <div class="sort-line">
        <span>转存预览</span>
        <el-select v-model="mobileSort" size="small" placeholder="原始顺序" clearable aria-label="预览排序">
          <el-option label="正则处理 ↑" value="rename:asc" />
          <el-option label="正则处理 ↓" value="rename:desc" />
          <el-option label="修改时间 ↑" value="time:asc" />
          <el-option label="修改时间 ↓" value="time:desc" />
        </el-select>
      </div>
      <div class="folder-list" v-loading="sharePicker.loading">
        <button v-for="row in mobileItems" :key="row.fid" type="button" class="folder-entry" :disabled="!row.is_dir" @click="onShareRowClick(row)">
          <CloudIcon :name="row.is_dir ? 'folder' : 'logs'" :size="20" />
          <span class="folder-entry__body">
            <strong>{{ row.file_name || row.name }}</strong>
            <span class="folder-entry__meta">
              <span v-if="row.is_dir">{{ (row.include_items ?? row.children_count) != null ? `${row.include_items ?? row.children_count} 项` : '目录' }}</span>
              <span v-else>{{ formatSize(row.size) || '文件' }}</span>
              <span>{{ formatTs(row.updated_at) }}</span>
            </span>
            <PreviewOutcome :row="row" />
          </span>
          <CloudIcon v-if="row.is_dir" name="chevron" :size="16" />
        </button>
        <div v-if="!sharePicker.loading && !mobileItems.length" class="folder-list__empty">目录为空</div>
      </div>
    </template>
    <el-table v-else :data="sharePicker.items" v-loading="sharePicker.loading" size="small" max-height="52vh" @row-click="onShareRowClick">
      <el-table-column label="名称" min-width="195" show-overflow-tooltip>
        <template #default="{ row }">
          <span class="entry-name" :class="{ directory: row.is_dir }">
            <CloudIcon :name="row.is_dir ? 'folder' : 'logs'" :size="17" />{{ row.file_name || row.name }}
          </span>
        </template>
      </el-table-column>
      <el-table-column label="大小" width="110" align="right">
        <template #default="{ row }">
          <span v-if="row.is_dir">{{ (row.include_items ?? row.children_count) != null ? `${row.include_items ?? row.children_count}项` : '-' }}</span>
          <span v-else>{{ formatSize(row.size) }}</span>
        </template>
      </el-table-column>
      <el-table-column label="正则处理" min-width="200" sortable :sort-method="sortFileNameRe" show-overflow-tooltip>
        <template #default="{ row }"><PreviewOutcome :row="row" /></template>
      </el-table-column>
      <el-table-column label="时间" width="150" sortable :sort-method="sortUpdatedAt">
        <template #default="{ row }">
          <span>{{ formatTs(row.updated_at) }}</span>
        </template>
      </el-table-column>
    </el-table>
    <template #footer>
      <el-button v-if="sharePicker.stack.length" @click="goShareBack">返回上级</el-button>
      <el-button type="primary" @click="pickShareFolderCurrent">使用当前文件夹</el-button>
    </template>
  </el-dialog>
</template>

<style scoped src="./folderEntries.css"></style>

<style>
.el-dialog.share-preview-dialog.is-fullscreen {
  display: flex;
  flex-direction: column;
  height: 100dvh;
  overflow: hidden;
  padding-bottom: calc(14px + env(safe-area-inset-bottom));
}
.share-preview-dialog.is-fullscreen > .el-dialog__body {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-rows: minmax(0, max-content) auto minmax(min(90px, 24dvh), 1fr);
}
</style>

<style scoped>
.preview-info, .folder-list { min-height: 0; overflow: auto; overscroll-behavior: contain; }
.sharer-tools, .preview-path { display: flex; align-items: center; gap: 8px; color: var(--text-secondary); font-size: 13px; margin-bottom: 10px; }
.sharer-tools { flex-wrap: wrap; }
.sharer-tools :deep(.el-button) { margin: 0; }
.sharer-tools :deep(.el-tag) { max-width: 100%; }
.sharer-tools :deep(.el-tag__content) { overflow: hidden; text-overflow: ellipsis; }
.preview-path { padding: 10px; border-radius: 9px; background: var(--surface-soft); overflow-wrap: anywhere; }
.preview-path :deep(svg) { flex: none; color: var(--accent); }
</style>
