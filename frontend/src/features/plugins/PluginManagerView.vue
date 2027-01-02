<script setup lang="ts">
import PageHeading from '@/components/PageHeading.vue'
import CloudIcon from '@/components/CloudIcon.vue'
import '@/styles/management.css'
import { ElMessage } from 'element-plus'

import PluginCard from '@/features/plugins/PluginCard.vue'
import PluginConfigDrawer from '@/features/plugins/PluginConfigDrawer.vue'
import {
  fetchPlugins,
  fetchSyncPlugins,
  refreshPlugins,
  refreshSyncPlugins,
  updatePlugin,
  updateSyncPlugin,
} from '@/features/plugins/api'
import { PLUGIN_WRITE } from '@/constants/permissions'
import { useAuthStore } from '@/stores/auth'
import type { PluginItem } from '@/features/plugins/api'

const auth = useAuthStore()
const canWrite = computed(() => auth.permissions.includes(PLUGIN_WRITE))

const loading = ref(false)
const submitting = ref(false)
const refreshing = ref(false)
const plugins = ref<PluginItem[]>([])
const drawerVisible = ref(false)
const currentPlugin = ref<PluginItem | null>(null)
const activeTab = ref<'task' | 'sync'>('task')
let listVersion = 0

const summary = computed(() => ({
  total: plugins.value.length,
  enabled: plugins.value.filter((item) => item.enabled).length,
  error: plugins.value.filter((item) => item.runtime_status === 'error').length,
}))

function pickApi() {
  if (activeTab.value === 'sync') {
    return { fetch: fetchSyncPlugins, refresh: refreshSyncPlugins, update: updateSyncPlugin }
  }
  return { fetch: fetchPlugins, refresh: refreshPlugins, update: updatePlugin }
}

async function loadPlugins(scan: boolean) {
  const version = ++listVersion
  loading.value = !scan
  refreshing.value = scan
  try {
    const api = pickApi()
    const rows = await (scan ? api.refresh() : api.fetch())
    if (version !== listVersion) return
    plugins.value = rows
    if (scan) ElMessage.success('插件扫描已刷新')
  } finally {
    if (version === listVersion) {
      loading.value = false
      refreshing.value = false
    }
  }
}

const loadData = () => loadPlugins(false)
const handleRefresh = () => loadPlugins(true)

function openEditDrawer(row: PluginItem) {
  if (!plugins.value.includes(row)) return
  currentPlugin.value = row
  drawerVisible.value = true
}

async function handleToggle(row: PluginItem, enabled: boolean) {
  if (!plugins.value.includes(row)) return
  const tab = activeTab.value
  await pickApi().update(row.plugin_key, { enabled })
  if (activeTab.value !== tab) return
  ElMessage.success('插件状态已更新')
  await loadData()
}

async function submitForm(payload: { enabled: boolean; priority: number; config: Record<string, any> }) {
  const selected = currentPlugin.value
  if (!selected || submitting.value) return
  submitting.value = true
  try {
    await pickApi().update(selected.plugin_key, payload)
    if (selected !== currentPlugin.value) return
    drawerVisible.value = false
    ElMessage.success('插件配置已更新')
    await loadData()
  } finally {
    submitting.value = false
  }
}

watch(
  activeTab,
  async () => {
    drawerVisible.value = false
    currentPlugin.value = null
    plugins.value = []
    await loadData()
  },
  { flush: 'sync' },
)

onMounted(loadData)
</script>

<template>
  <div class="shell-page" v-loading="loading">
    <PageHeading title="插件中心" :count="summary.total">
      <template #actions>
        <el-button aria-label="刷新列表" @click="loadData">
          <CloudIcon name="sync" :size="17" /><span class="action-label">刷新列表</span>
        </el-button>
        <el-button v-if="canWrite" :loading="refreshing" type="primary" aria-label="扫描插件" @click="handleRefresh">
          <CloudIcon v-if="!refreshing" name="search" :size="17" /><span class="action-label">扫描插件</span>
        </el-button>
      </template>
    </PageHeading>

    <section class="glass-panel manage-panel">
      <el-tabs v-model="activeTab" class="manage-tabs">
        <el-tab-pane name="task" label="追剧任务插件" />
        <el-tab-pane name="sync" label="同步任务插件" />
      </el-tabs>
      <div class="manage-bar">
        <div class="manage-summary">
          <span>已启用<strong>{{ summary.enabled }}</strong></span>
          <span>异常<strong :class="{ 'has-error': summary.error }">{{ summary.error }}</strong></span>
        </div>
      </div>
      <div v-if="plugins.length">
        <PluginCard
          v-for="plugin in plugins"
          :key="plugin.plugin_key"
          :plugin="plugin"
          :can-write="canWrite"
          @configure="openEditDrawer"
          @toggle="handleToggle"
        />
      </div>
      <el-empty v-else-if="!loading && !refreshing" :image-size="72" :description="canWrite ? '暂无插件，可扫描插件目录' : '暂无插件'" />
    </section>

    <PluginConfigDrawer
      v-model="drawerVisible"
      :plugin="currentPlugin"
      :submitting="submitting"
      @save="submitForm"
    />
  </div>
</template>

<style scoped>
.manage-bar {
  border-bottom: 1px solid var(--panel-border);
}
</style>
