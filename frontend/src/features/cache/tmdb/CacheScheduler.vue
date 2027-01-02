<script setup lang="ts">
import { ElMessage } from 'element-plus'

import { fetchTMDBCacheScheduler, patchTMDBCacheScheduler } from '@/features/cache/tmdb/api'
import type { TMDBCacheSchedulerSetting } from '@/features/cache/tmdb/types'
import CronPreviewDialog from '@/components/CronPreviewDialog.vue'
import { validateCrontab5, validateTimezone } from '@/utils/cron'

const props = defineProps<{ canWrite: boolean }>()

const scheduler = reactive({
  loading: false,
  saving: false,
  data: {
    enabled: true,
    crontab: '0 */6 * * *',
    timezone: 'Asia/Shanghai',
    max_items_per_run: 200,
    only_refresh_linked_tasks: true,
    retention_days: 60,
  } as TMDBCacheSchedulerSetting,
})

const cronPreviewVisible = ref(false)

async function loadScheduler() {
  scheduler.loading = true
  try {
    scheduler.data = await fetchTMDBCacheScheduler()
  } finally {
    scheduler.loading = false
  }
}

async function saveScheduler() {
  if (!props.canWrite) return
  const cronCheck = validateCrontab5(String(scheduler.data.crontab || ''))
  if (!cronCheck.ok) {
    ElMessage.error(cronCheck.message)
    return
  }
  const tzCheck = validateTimezone(String(scheduler.data.timezone || ''))
  if (!tzCheck.ok) {
    ElMessage.error(tzCheck.message)
    return
  }
  scheduler.data.crontab = cronCheck.normalized || scheduler.data.crontab
  scheduler.data.timezone = tzCheck.normalized || scheduler.data.timezone
  scheduler.saving = true
  try {
    scheduler.data = await patchTMDBCacheScheduler({
      enabled: scheduler.data.enabled,
      crontab: scheduler.data.crontab,
      timezone: scheduler.data.timezone,
      max_items_per_run: scheduler.data.max_items_per_run,
      only_refresh_linked_tasks: scheduler.data.only_refresh_linked_tasks,
      retention_days: scheduler.data.retention_days,
    })
    ElMessage.success('已保存')
  } finally {
    scheduler.saving = false
  }
}

defineExpose({ loadScheduler })
</script>

<template>
  <section class="manage-section">
    <div class="manage-title">
      <span>定时刷新设置</span>
      <div class="manage-actions">
        <el-button text :loading="scheduler.loading" @click="loadScheduler">刷新</el-button>
        <el-button type="primary" :loading="scheduler.saving" :disabled="!canWrite" @click="saveScheduler">保存</el-button>
      </div>
    </div>

    <el-form class="manage-form" label-position="top" :disabled="scheduler.loading">
      <el-form-item label="启用定时刷新">
        <el-switch v-model="scheduler.data.enabled" :disabled="!canWrite" />
      </el-form-item>
      <el-form-item label="Cron 表达式">
        <el-input v-model="scheduler.data.crontab" placeholder="0 */6 * * *">
          <template #append>
            <el-button @click="cronPreviewVisible = true">预览</el-button>
          </template>
        </el-input>
      </el-form-item>
      <el-form-item label="时区">
        <el-input v-model="scheduler.data.timezone" placeholder="Asia/Shanghai" />
      </el-form-item>
      <el-form-item label="每次最多刷新条目">
        <el-input-number v-model="scheduler.data.max_items_per_run" :min="1" :max="2000" />
      </el-form-item>
      <el-form-item label="仅刷新任务关联条目">
        <el-switch v-model="scheduler.data.only_refresh_linked_tasks" :disabled="!canWrite" />
      </el-form-item>
      <el-form-item label="冷数据保留天数">
        <el-input-number v-model="scheduler.data.retention_days" :min="1" :max="3650" />
      </el-form-item>
    </el-form>
  </section>

  <CronPreviewDialog v-model="cronPreviewVisible" :crontab="scheduler.data.crontab" />
</template>
