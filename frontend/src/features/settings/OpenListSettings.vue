<script setup lang="ts">
import { ElMessage } from 'element-plus'

import { fetchOpenListConfig, patchOpenListConfig, type AggregateDefaults, type OpenListConfig } from '@/features/openlist/api'
import OpenListPathInput from '@/features/openlist/OpenListPathInput.vue'

const props = defineProps<{ canWrite: boolean }>()

const AGGREGATE_DIRECTORY_FIELDS = [
  { key: 'quark', label: '资源盘目录头', placeholder: '资源盘在 OpenList 中的挂载路径' },
  { key: 'drive115', label: '115 目录头', placeholder: '例如：/115网盘' },
  { key: 'transit', label: '下载中转目录头', placeholder: '例如：/本地硬盘/下载' },
  { key: 'library_source', label: '入库源目录头', placeholder: '留空时跟随 115 上传目标' },
  { key: 'library_target', label: '入库目标目录头', placeholder: '例如：/媒体库' },
] as const

const AGGREGATE_DELETE_FIELDS = [
  { key: 'delete_download', label: '下载至中转后删除源文件' },
  { key: 'delete_upload', label: '从中转上传至 115 后删除源文件' },
  { key: 'delete_library', label: '同步至媒体库后删除源文件' },
] as const

const aggregateDefaults = reactive<AggregateDefaults>({
  quark: '',
  drive115: '',
  transit: '',
  library_source: '',
  library_target: '',
  delete_download: false,
  delete_upload: false,
  delete_library: false,
})

const openlist = reactive({
  loading: false,
  saving: false,
  url: '',
  hasToken: false,
  tokenInput: '',
  aggregateDefaultsLoaded: false,
})

function applyOpenListConfig(data: OpenListConfig) {
  openlist.url = String(data.url || '')
  openlist.hasToken = Boolean(data.has_token)
  openlist.aggregateDefaultsLoaded = Boolean(data.aggregate_defaults)
  if (data.aggregate_defaults) Object.assign(aggregateDefaults, data.aggregate_defaults)
}

async function refreshOpenList() {
  openlist.loading = true
  try {
    const data = await fetchOpenListConfig()
    applyOpenListConfig(data)
  } finally {
    openlist.loading = false
  }
}

async function saveOpenList() {
  if (!props.canWrite) return
  openlist.saving = true
  try {
    const payload: Parameters<typeof patchOpenListConfig>[0] = {
      url: openlist.url ? String(openlist.url).trim() : null,
    }
    const token = String(openlist.tokenInput || '').trim()
    if (token) payload.token = token
    if (openlist.aggregateDefaultsLoaded) payload.aggregate_defaults = { ...aggregateDefaults }
    const data = await patchOpenListConfig(payload)
    openlist.tokenInput = ''
    applyOpenListConfig(data)
    ElMessage.success('已保存')
  } finally {
    openlist.saving = false
  }
}

defineExpose({ load: refreshOpenList })
</script>

<template>
  <section class="manage-section">
    <header class="manage-title">
      <div>OpenList 配置</div>
      <div class="manage-actions">
        <el-button text :loading="openlist.loading" @click="refreshOpenList">刷新</el-button>
        <el-button type="primary" :loading="openlist.saving" :disabled="!canWrite || openlist.loading" @click="saveOpenList">保存</el-button>
      </div>
    </header>

    <el-form class="manage-form" label-position="top" :disabled="openlist.loading">
      <el-form-item label="服务地址">
        <el-input v-model="openlist.url" placeholder="例如：http://172.17.0.1:5244" />
      </el-form-item>
      <el-form-item label="Token（留空不修改）">
        <el-input
          v-model="openlist.tokenInput"
          type="password"
          show-password
          :placeholder="openlist.hasToken ? '已配置（留空不修改）' : '请输入 OpenList Token'"
        />
      </el-form-item>
      <template v-if="openlist.aggregateDefaultsLoaded">
        <div class="is-wide openlist-defaults">
          <strong>聚合同步默认设置</strong>
          <div class="page__hint">仅用于新建聚合任务。资源盘目录头后接资源盘保存路径，其余目录头后接 115 保存路径。入库源留空时跟随 115 上传目标。</div>
        </div>
        <el-form-item v-for="field in AGGREGATE_DIRECTORY_FIELDS" class="is-wide" :key="field.key" :label="field.label">
          <OpenListPathInput v-model="aggregateDefaults[field.key]" :placeholder="field.placeholder" :disabled="!canWrite || openlist.loading" />
        </el-form-item>
        <el-alert
          title="开启后，对应步骤确认复制成功时会删除源文件，请确认源端无需保留。三步可独立设置，默认关闭。"
          type="warning"
          :closable="false"
          class="is-wide"
        />
        <el-form-item v-for="field in AGGREGATE_DELETE_FIELDS" :key="field.key" :label="field.label">
          <el-switch v-model="aggregateDefaults[field.key]" :disabled="!canWrite" />
        </el-form-item>
      </template>
    </el-form>
  </section>
</template>

<style scoped>
.openlist-defaults {
  border-top: 1px solid var(--panel-border);
  padding-top: 16px;
}
</style>
