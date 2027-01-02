<script setup lang="ts">
import CloudIcon from '@/components/CloudIcon.vue'
import type { TagProps } from 'element-plus'
import type { NotifyChannel } from './channels'
import { hasValue } from './notificationConfig'

const props = defineProps<{
  channel: NotifyChannel
  config: Record<string, any>
  enabled: boolean
  canWrite: boolean
  configured: boolean
  lastResult?: { ok: boolean; error?: string | null } | null
}>()

const emit = defineEmits<{
  configure: [channel: NotifyChannel]
  toggle: [channel: NotifyChannel, enabled: boolean]
}>()

function maskValue(value: any) {
  const text = String(value ?? '').trim()
  if (!text) return ''
  if (text.length <= 6) return '******'
  return `${text.slice(0, 2)}******${text.slice(-2)}`
}

const configSummary = computed(() => {
  const keys = props.channel.summary_keys.length ? props.channel.summary_keys : props.channel.required_keys
  return keys
    .map((key) => {
      const value = props.config?.[key]
      if (!hasValue(value)) return null
      const shouldMask = /token|secret|password|_key$|key/i.test(key)
      return `${key}: ${shouldMask ? maskValue(value) : String(value)}`
    })
    .filter((item): item is string => Boolean(item))
    .slice(0, 3)
})

const statusTag = computed<TagProps['type']>(() => {
  if (!props.configured) return 'info'
  if (!props.enabled) return 'warning'
  return 'success'
})

const statusLabel = computed(() => {
  if (!props.configured) return '未配置'
  return props.enabled ? '已启用' : '已停用'
})
</script>

<template>
  <article class="manage-entry" @click="emit('configure', channel)">
    <div class="manage-entry__identity">
      <span class="manage-entry__mark" :class="{ 'is-idle': !configured }"><CloudIcon name="bell" :size="19" /></span>
      <div class="manage-entry__text">
        <h3 class="manage-name" :title="channel.title">{{ channel.title }}</h3>
        <div class="manage-subtitle">{{ channel.id }}</div>
      </div>
    </div>
    <div class="manage-entry__summary manage-detail">
      <div v-for="summary in configSummary" :key="summary" :title="summary">{{ summary }}</div>
      <div v-if="lastResult && !lastResult.ok && lastResult.error" class="has-error" :title="lastResult.error">{{ lastResult.error }}</div>
    </div>
    <div class="manage-state">
      <el-tag :type="statusTag" size="small">{{ statusLabel }}</el-tag>
      <el-tag v-if="lastResult" :type="lastResult.ok ? 'success' : 'danger'" size="small">
        {{ lastResult.ok ? '测试成功' : '测试失败' }}
      </el-tag>
    </div>
    <div class="manage-actions">
      <el-switch
        v-if="canWrite"
        :aria-label="`启用 ${channel.title}`"
        :model-value="enabled"
        :disabled="!configured"
        @click.stop
        @change="emit('toggle', channel, Boolean($event))"
      />
      <el-button type="primary" link @click.stop="emit('configure', channel)">配置</el-button>
    </div>
  </article>
</template>

<style scoped>
.manage-entry__mark.is-idle {
  background: var(--surface-soft);
  color: var(--muted);
}
</style>
