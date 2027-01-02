<script setup lang="ts">
import { ElMessage } from 'element-plus'
import CronPreviewDialog from '@/components/CronPreviewDialog.vue'
import { validateCrontab5, validateTimezone } from '@/utils/cron'
import { fetchDriveAccountProbeScheduler, patchDriveAccountProbeScheduler } from './api'

const props = defineProps<{ canWrite: boolean }>()
const open = defineModel<boolean>({ required: true })
const loaded = ref(false)

const probeScheduler = reactive({
  loading: false,
  saving: false,
  data: {
    enabled: true,
    crontab: '0 4 * * *',
    timezone: 'Asia/Shanghai',
    enabled_only: true,
  } as Record<string, any>,
})

const cronPreviewVisible = ref(false)

async function loadProbeScheduler() {
  loaded.value = false
  probeScheduler.loading = true
  try {
    probeScheduler.data = await fetchDriveAccountProbeScheduler()
    loaded.value = true
  } finally {
    probeScheduler.loading = false
  }
}

async function saveProbeScheduler() {
  if (!props.canWrite || !loaded.value) return
  const cronCheck = validateCrontab5(String(probeScheduler.data.crontab || ''))
  if (!cronCheck.ok) {
    ElMessage.error(cronCheck.message)
    return
  }
  const tzCheck = validateTimezone(String(probeScheduler.data.timezone || ''))
  if (!tzCheck.ok) {
    ElMessage.error(tzCheck.message)
    return
  }
  probeScheduler.data.crontab = cronCheck.normalized || probeScheduler.data.crontab
  probeScheduler.data.timezone = tzCheck.normalized || probeScheduler.data.timezone
  probeScheduler.saving = true
  try {
    probeScheduler.data = await patchDriveAccountProbeScheduler({
      enabled: Boolean(probeScheduler.data.enabled),
      crontab: String(probeScheduler.data.crontab || '').trim(),
      timezone: String(probeScheduler.data.timezone || '').trim(),
      enabled_only: Boolean(probeScheduler.data.enabled_only),
    })
    ElMessage.success('已保存')
    open.value = false
  } finally {
    probeScheduler.saving = false
  }
}

</script>

<template>
  <el-dialog v-model="open" title="自动探测与签到" width="440px" :close-on-click-modal="false" @open="loadProbeScheduler">
    <el-form v-loading="probeScheduler.loading" label-position="top" :disabled="!canWrite || !loaded || probeScheduler.saving">
      <el-form-item><el-switch v-model="probeScheduler.data.enabled" active-text="启用调度" inactive-text="暂停调度" /></el-form-item>
      <el-form-item label="执行时间（Cron）">
        <el-input v-model="probeScheduler.data.crontab" placeholder="0 4 * * *">
          <template #append><el-button @click="cronPreviewVisible = true">预览</el-button></template>
        </el-input>
      </el-form-item>
      <el-form-item label="时区"><el-input v-model="probeScheduler.data.timezone" placeholder="Asia/Shanghai" /></el-form-item>
      <el-switch v-model="probeScheduler.data.enabled_only" active-text="仅启用账号" inactive-text="全部账号" />
    </el-form>
    <template #footer>
      <el-button :loading="probeScheduler.loading" :disabled="probeScheduler.saving" @click="loadProbeScheduler">刷新</el-button>
      <el-button v-if="canWrite" type="primary" :loading="probeScheduler.saving" :disabled="!loaded" @click="saveProbeScheduler">保存</el-button>
    </template>
  </el-dialog>
  <CronPreviewDialog v-model="cronPreviewVisible" :crontab="probeScheduler.data.crontab" />
</template>
