<script setup lang="ts">
import CloudIcon from '@/components/CloudIcon.vue'
import type { TagProps } from 'element-plus'

import type { PluginItem } from '@/features/plugins/api'

const props = defineProps<{
  plugin: PluginItem
  canWrite: boolean
}>()

const emit = defineEmits<{
  configure: [plugin: PluginItem]
  toggle: [plugin: PluginItem, enabled: boolean]
}>()

const runtimeTag = computed<TagProps['type']>(() => {
  if (props.plugin.runtime_status === 'active') return 'success'
  if (props.plugin.runtime_status === 'error') return 'danger'
  return 'info'
})

const configSummary = computed(() => {
  if (!props.plugin.config_fields?.length) return []
  return props.plugin.config_fields
    .map((field) => {
      const value = props.plugin.config?.[field.key]
      if (value === undefined || value === null || value === '') return null
      return `${field.label || field.key}: ${typeof value === 'boolean' ? (value ? '开启' : '关闭') : String(value)}`
    })
    .filter((item): item is string => Boolean(item))
    .slice(0, 3)
})
</script>

<template>
  <article class="manage-entry" @click="emit('configure', plugin)">
    <div class="manage-entry__identity">
      <span class="manage-entry__mark"><CloudIcon name="plugin" :size="20" /></span>
      <div class="manage-entry__text">
        <h3 class="manage-name" :title="plugin.plugin_key">{{ plugin.plugin_key }}</h3>
        <div class="manage-subtitle">{{ plugin.module_name }} · {{ plugin.source_type }}</div>
      </div>
    </div>
    <div class="manage-entry__summary manage-detail">
      <div v-for="summary in configSummary" :key="summary" :title="summary">{{ summary }}</div>
      <div v-if="plugin.last_error" class="has-error" :title="plugin.last_error">{{ plugin.last_error }}</div>
    </div>
    <div class="manage-state">
      <el-tag :type="plugin.enabled ? 'success' : 'info'" size="small">{{ plugin.enabled ? '启用' : '禁用' }}</el-tag>
      <el-tag :type="runtimeTag" size="small">{{ plugin.runtime_status || '未加载' }}</el-tag>
      <span class="manage-subtitle">优先级 {{ plugin.priority }}</span>
    </div>
    <div class="manage-actions">
      <el-switch
        v-if="canWrite"
        :aria-label="`启用 ${plugin.plugin_key}`"
        :model-value="plugin.enabled"
        @click.stop
        @change="emit('toggle', plugin, Boolean($event))"
      />
      <el-button type="primary" link @click.stop="emit('configure', plugin)">配置</el-button>
    </div>
  </article>
</template>
