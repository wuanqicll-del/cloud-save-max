<script setup lang="ts">
import { ElMessage } from 'element-plus'

import { updateNotificationConfig } from '@/features/notifications/api'
import { useIsMobile } from '@/composables/useIsMobile'
import { useEditorBack } from '@/plugins/mobileLayers'
import type { NotificationConfig } from '@/features/notifications/api'
import { ensureDefaultChannelEnabledMap, normalizeConfig } from './notificationConfig'

const props = defineProps<{
  canWrite: boolean
  defaultConfig: NotificationConfig['default_config']
  loadData: () => Promise<void>
}>()
const configData = defineModel<NotificationConfig['config']>({ required: true })

const isMobile = useIsMobile()
const globalDrawerVisible = ref(false)
const globalJsonText = ref('{}')
const globalSubmitting = ref(false)
useEditorBack(() => globalDrawerVisible.value, globalJsonText, () => globalSubmitting.value)

function syncText(config: NotificationConfig['config']) {
  globalJsonText.value = JSON.stringify(config, null, 2)
}

function open() {
  syncText(configData.value)
  globalDrawerVisible.value = true
}

async function saveGlobalFromDrawer() {
  if (!props.canWrite) return
  globalSubmitting.value = true
  try {
    const parsed = JSON.parse(globalJsonText.value || '{}')
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      throw new Error('JSON 必须是对象')
    }
    const config = normalizeConfig({ ...props.defaultConfig, ...parsed })
    ensureDefaultChannelEnabledMap(config)
    configData.value = config
    await updateNotificationConfig({ config })
    ElMessage.success('已保存')
    globalDrawerVisible.value = false
    await props.loadData()
  } catch (e: any) {
    ElMessage.error(e?.message || '保存失败')
  } finally {
    globalSubmitting.value = false
  }
}

defineExpose({ open, syncText })
</script>

<template>
  <el-drawer :model-value="globalDrawerVisible" title="高级通知配置（JSON）" :size="isMobile ? '100%' : '640px'" @close="globalDrawerVisible = false">
    <el-input v-model="globalJsonText" type="textarea" :rows="16" :disabled="!canWrite" aria-label="配置 JSON" />

    <template #footer>
      <el-button @click="globalDrawerVisible = false">取消</el-button>
      <el-button type="primary" :loading="globalSubmitting" :disabled="!canWrite" @click="saveGlobalFromDrawer">
        保存
      </el-button>
    </template>
  </el-drawer>
</template>
