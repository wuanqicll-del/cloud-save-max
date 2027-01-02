<script setup lang="ts">
import { ElMessage } from 'element-plus'

import { updateTaskSchedulerSetting } from '@/features/drama/api'
import type { TaskSchedulerSetting } from '@/features/drama/types'
import CronPreviewDialog from '@/components/CronPreviewDialog.vue'
import { validateCrontab5, validateTimezone } from '@/utils/cron'

const props = defineProps<{ canWrite: boolean }>()
const scheduler = defineModel<TaskSchedulerSetting>({ required: true })
const open = defineModel<boolean>('open', { required: true })
const draft = ref({ ...scheduler.value })
const schedulerSaving = ref(false)
const cronPreviewVisible = ref(false)

watch(open, (visible) => {
  if (visible) draft.value = { ...scheduler.value }
})

async function saveScheduler() {
  if (!props.canWrite || schedulerSaving.value) return
  const cronCheck = validateCrontab5(draft.value.crontab)
  if (!cronCheck.ok) {
    ElMessage.error(cronCheck.message)
    return
  }
  const tzCheck = validateTimezone(draft.value.timezone)
  if (!tzCheck.ok) {
    ElMessage.error(tzCheck.message)
    return
  }
  schedulerSaving.value = true
  try {
    scheduler.value = await updateTaskSchedulerSetting({
      enabled: draft.value.enabled,
      crontab: cronCheck.normalized || draft.value.crontab,
      timezone: tzCheck.normalized || draft.value.timezone,
    })
    open.value = false
    ElMessage.success('调度已更新')
  } finally {
    schedulerSaving.value = false
  }
}
</script>

<template>
  <el-dialog v-model="open" title="全局调度" width="min(92vw, 470px)" :close-on-click-modal="false"
    :show-close="!schedulerSaving" :close-on-press-escape="!schedulerSaving">
    <el-form label-position="top" @submit.prevent>
      <el-form-item>
        <el-switch v-model="draft.enabled" :disabled="!canWrite" active-text="启用调度" inactive-text="暂停调度" />
      </el-form-item>
      <el-form-item label="执行计划（Cron）">
        <el-input v-model="draft.crontab" placeholder="*/15 * * * *" :readonly="!canWrite">
          <template #append><el-button @click="cronPreviewVisible = true">预览</el-button></template>
        </el-input>
      </el-form-item>
      <el-form-item label="调度时区">
        <el-input v-model="draft.timezone" placeholder="Asia/Shanghai" :readonly="!canWrite" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button :disabled="schedulerSaving" @click="open = false">{{ canWrite ? '取消' : '关闭' }}</el-button>
      <el-button v-if="canWrite" type="primary" :loading="schedulerSaving" @click="saveScheduler">保存调度</el-button>
    </template>
  </el-dialog>
  <CronPreviewDialog v-model="cronPreviewVisible" :crontab="draft.crontab" />
</template>
