<script setup lang="ts">
import PageHeading from '@/components/PageHeading.vue'
import CloudIcon from '@/components/CloudIcon.vue'
import '@/styles/management.css'
import { ElMessage } from 'element-plus'

import { fetchNotificationConfig, updateNotificationConfig } from '@/features/notifications/api'
import NotificationChannelCard from './NotificationChannelCard.vue'
import NotificationChannelDrawer from './NotificationChannelDrawer.vue'
import { NOTIFY_WRITE } from '@/constants/permissions'
import { useAuthStore } from '@/stores/auth'
import type { NotificationChannelResult } from '@/features/notifications/api'
import AdvancedConfigDrawer from './AdvancedConfigDrawer.vue'
import NotificationFilters from './NotificationFilters.vue'
import NotificationTestDialog from './NotificationTestDialog.vue'
import { channels, type ChannelUpdate, type NotifyChannel } from './channels'
import { buildSaveData, ensureDefaultChannelEnabledMap, isChannelConfigured, normalizeConfig } from './notificationConfig'

defineProps<{ embedded?: boolean }>()

const auth = useAuthStore()
const canWrite = computed(() => auth.permissions.includes(NOTIFY_WRITE))

const loading = ref(false)
const saving = ref(false)

const defaultConfig = ref<Record<string, any>>({})
const configData = ref<Record<string, any>>({})

const lastTests = ref<Record<string, { ok: boolean; error?: string | null }>>({})

const channelDrawerVisible = ref(false)
const currentChannel = ref<NotifyChannel | null>(null)
const channelSubmitting = ref(false)

const advanced = useTemplateRef<InstanceType<typeof AdvancedConfigDrawer>>('advanced')
const testDialog = useTemplateRef<InstanceType<typeof NotificationTestDialog>>('testDialog')

function channelEnabled(channelId: string) {
  const map = (configData.value || {}).__channel_enabled
  if (!map || typeof map !== 'object' || Array.isArray(map)) return false
  return map[channelId] === true
}

function setChannelEnabled(channelId: string, value: boolean) {
  if (!configData.value.__channel_enabled || typeof configData.value.__channel_enabled !== 'object' || Array.isArray(configData.value.__channel_enabled)) {
    configData.value.__channel_enabled = {}
  }
  configData.value.__channel_enabled[channelId] = value
}

const configuredChannels = computed(() => new Set(
  channels.filter((channel) => isChannelConfigured(channel, configData.value)).map((channel) => channel.id),
))

const summary = computed(() => {
  const enabledCount = channels.filter((c) => channelEnabled(c.id)).length
  const lastFailed = Object.values(lastTests.value).filter((item) => item && item.ok === false).length
  return { total: channels.length, configured: configuredChannels.value.size, enabled: enabledCount, last_failed: lastFailed }
})

async function loadData() {
  loading.value = true
  try {
    const res = await fetchNotificationConfig()
    defaultConfig.value = res.default_config || {}
    configData.value = normalizeConfig({ ...(res.default_config || {}), ...(res.config || {}) })
    advanced.value?.syncText(configData.value)
    ensureDefaultChannelEnabledMap(configData.value)
  } finally {
    loading.value = false
  }
}

async function saveAll() {
  if (!canWrite.value) {
    ElMessage.error('权限不足')
    return
  }
  const saveData = buildSaveData(configData.value)
  saving.value = true
  try {
    await updateNotificationConfig({ config: saveData })
    ElMessage.success('已保存')
    await loadData()
  } catch (e: any) {
    ElMessage.error(e?.message || '保存失败')
  } finally {
    saving.value = false
  }
}

function updateLastTests(results: NotificationChannelResult[]) {
  for (const item of results) {
    lastTests.value[item.channel] = { ok: item.ok, error: item.error }
  }
}

function openChannelDrawer(channel: NotifyChannel) {
  currentChannel.value = channel
  channelDrawerVisible.value = true
}

async function handleToggleChannel(channel: NotifyChannel, value: boolean) {
  setChannelEnabled(channel.id, value)
  await saveAll()
}

async function handleSaveChannel(payload: ChannelUpdate) {
  if (!canWrite.value) return
  channelSubmitting.value = true
  try {
    setChannelEnabled(payload.channel_id, payload.enabled)
    for (const [key, value] of Object.entries(payload.config_patch || {})) {
      configData.value[key] = value
    }
    const saveData = buildSaveData(configData.value)
    await updateNotificationConfig({ config: saveData })
    ElMessage.success('已保存')
    channelDrawerVisible.value = false
    await loadData()
  } catch (e: any) {
    ElMessage.error(e?.message || '保存失败')
  } finally {
    channelSubmitting.value = false
  }
}

onMounted(loadData)
</script>

<template>
  <div class="shell-page" v-loading="loading">
    <PageHeading v-if="!embedded" title="通知配置" :count="summary.total">
      <template #actions>
        <el-button aria-label="刷新" @click="loadData">
          <CloudIcon name="sync" :size="17" /><span class="action-label">刷新</span>
        </el-button>
        <el-button :disabled="!canWrite" aria-label="高级配置" @click="advanced?.open()">
          <CloudIcon name="settings" :size="17" /><span class="action-label">高级配置</span>
        </el-button>
        <el-button type="primary" :disabled="!canWrite" aria-label="测试全部渠道" @click="testDialog?.open()">
          <CloudIcon name="bell" :size="17" /><span class="action-label">测试全部</span>
        </el-button>
      </template>
    </PageHeading>
    <header v-else class="manage-title">
      <span>通知配置 · {{ summary.total }} 个渠道</span>
      <div class="manage-actions">
        <el-button @click="loadData">刷新</el-button>
        <el-button :disabled="!canWrite" @click="advanced?.open()">高级配置</el-button>
        <el-button type="primary" :disabled="!canWrite" @click="testDialog?.open()">测试全部</el-button>
      </div>
    </header>

    <NotificationFilters v-model="configData" :can-write="canWrite" :saving="saving" @save="saveAll" />

    <section class="glass-panel manage-panel">
      <div class="manage-bar">
        <strong>通知渠道</strong>
        <div class="manage-summary">
          <span>已配置<strong>{{ summary.configured }}</strong></span>
          <span>启用<strong>{{ summary.enabled }}</strong></span>
          <span>测试失败<strong :class="{ 'has-error': summary.last_failed }">{{ summary.last_failed }}</strong></span>
        </div>
      </div>
      <NotificationChannelCard
        v-for="channel in channels"
        :key="channel.id"
        :channel="channel"
        :config="configData"
        :enabled="channelEnabled(channel.id)"
        :configured="configuredChannels.has(channel.id)"
        :can-write="canWrite"
        :last-result="lastTests[channel.id]"
        @configure="openChannelDrawer"
        @toggle="handleToggleChannel"
      />
    </section>

    <NotificationTestDialog ref="testDialog" :can-write="canWrite" @tested="updateLastTests" />

    <NotificationChannelDrawer
      v-model="channelDrawerVisible"
      :channel="currentChannel"
      :enabled="currentChannel ? channelEnabled(currentChannel.id) : true"
      :config="configData"
      :submitting="channelSubmitting"
      @save="handleSaveChannel"
    />

    <AdvancedConfigDrawer
      ref="advanced"
      v-model="configData"
      :can-write="canWrite"
      :default-config="defaultConfig"
      :load-data="loadData"
    />
  </div>
</template>

<style scoped>
.manage-bar {
  border-bottom: 1px solid var(--panel-border);
}
.manage-title {
  margin-bottom: 0;
}
</style>
