<script setup lang="ts">
import CloudIcon from '@/components/CloudIcon.vue'
import '@/styles/management.css'
import { computed, ref } from 'vue'

import { browseOpenList } from './api'
import { useIsMobile } from '@/composables/useIsMobile'
import { SYNC_READ } from '@/constants/permissions'
import { useAuthStore } from '@/stores/auth'
import type { PathBrowseResponse } from '@/types/pathBrowse'
import { useDirectoryBack } from '@/plugins/mobileLayers'

const model = defineModel<string>({ required: true })
const props = defineProps<{ disabled?: boolean; placeholder?: string }>()

const auth = useAuthStore()
const canBrowse = computed(() => auth.permissions.includes(SYNC_READ))
const isMobile = useIsMobile()
const visible = ref(false)
const loading = ref(false)
const path = ref('/')
const result = ref<PathBrowseResponse>()
const directories = computed(() => result.value?.items.filter((item) => item.is_dir) ?? [])
const crumbs = computed(() => result.value?.paths ?? [])
const error = ref(false)
let requestId = 0

async function loadDirectory(next: string, refresh = false) {
  const id = ++requestId
  loading.value = true
  error.value = false
  path.value = next
  result.value = undefined
  try {
    const data = await browseOpenList({ path: next, refresh, max_items: 500 })
    if (id !== requestId) return
    path.value = data.dir_path
    result.value = data
  } catch {
    if (id === requestId) error.value = true
  } finally {
    if (id === requestId) loading.value = false
  }
}

function openPicker() {
  if (props.disabled || !canBrowse.value) return
  const parts = model.value.trim().split(/[\\/]+/).filter(Boolean)
  const start = parts.includes('.') || parts.includes('..') ? '/' : `/${parts.join('/')}`
  visible.value = true
  void loadDirectory(start)
}

function parentDirectory() {
  return path.value.slice(0, path.value.lastIndexOf('/')) || '/'
}

useDirectoryBack(() => path.value.split('/').filter(Boolean).length, () => { void loadDirectory(parentDirectory()) })

function selectDirectory() {
  if (props.disabled || loading.value || !result.value?.exists) return
  model.value = result.value.dir_path
  visible.value = false
}
</script>

<template>
  <el-input v-model="model" :disabled="disabled" :placeholder="placeholder" clearable>
    <template #append>
      <el-button
        :disabled="disabled || !canBrowse"
        :title="canBrowse ? '浏览 OpenList 目录' : '需要同步任务查看权限，可手动输入路径'"
        @click="openPicker"
        aria-label="选择目录"
      >
        <CloudIcon name="folder" :size="17" />
        <span class="desktop-only">选择目录</span>
      </el-button>
    </template>
  </el-input>

  <el-dialog v-model="visible" title="选择 OpenList 目录" :width="640" :fullscreen="isMobile" append-to-body>
    <div class="manage-actions path-picker__toolbar">
      <el-button :loading="loading" @click="loadDirectory(path, true)"><CloudIcon v-if="!loading" name="sync" :size="15" />刷新</el-button>
      <el-button :disabled="loading || path === '/'" @click="loadDirectory('/')">根目录</el-button>
      <el-button :disabled="loading || path === '/'" @click="loadDirectory(parentDirectory())">返回上级</el-button>
    </div>
    <div class="path-picker__current">当前路径：{{ path }}</div>
    <el-breadcrumb v-if="crumbs.length" separator="/" class="path-picker__crumbs">
      <el-breadcrumb-item v-for="(crumb, index) in crumbs" :key="crumb.path">
        <a v-if="index !== crumbs.length - 1" href="#" @click.prevent="loadDirectory(crumb.path)">{{ crumb.name }}</a>
        <span v-else>{{ crumb.name }}</span>
      </el-breadcrumb-item>
    </el-breadcrumb>
    <el-alert v-if="error || result?.exists === false" title="无法读取此目录，可返回上级或手动输入路径。" type="warning" :closable="false" />
    <el-table
      v-else
      v-loading="loading"
      :data="directories"
      :height="isMobile ? '50vh' : 360"
      empty-text="没有子目录"
      size="small"
    >
      <el-table-column label="目录">
        <template #default="{ row }">
          <button type="button" class="path-picker__item" :disabled="loading" @click="loadDirectory(row.path)">
            <CloudIcon name="folder" :size="18" />
            <span>{{ row.name }}</span>
            <CloudIcon name="chevron" :size="15" />
          </button>
        </template>
      </el-table-column>
    </el-table>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :disabled="disabled || loading || !result?.exists" @click="selectDirectory">使用当前目录</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.path-picker__toolbar {
  gap: 8px;
}
.path-picker__current {
  margin: 14px 0;
  padding: 10px 12px;
  background: var(--surface-soft);
  border-radius: 9px;
  overflow-wrap: anywhere;
  color: var(--text-secondary);
  font-size: 13px;
}
.path-picker__crumbs {
  display: flex;
  flex-wrap: wrap;
  row-gap: 6px;
  margin-bottom: 10px;
  overflow-wrap: anywhere;
}
.path-picker__item {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 7px 0;
  border: 0;
  background: transparent;
  text-align: left;
  cursor: pointer;
  color: var(--accent);
}
.path-picker__item span {
  color: var(--ink);
  overflow-wrap: anywhere;
  font-size: 14px;
}
.path-picker__item:hover span {
  color: var(--accent);
}
</style>
