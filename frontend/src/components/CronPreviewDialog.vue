<script setup lang="ts">
import { describeCrontab, getNextExecutions } from '@/utils/cron'

const visible = defineModel<boolean>({ required: true })
const props = defineProps<{ crontab?: string }>()
const nextTimes = computed(() => visible.value && props.crontab ? getNextExecutions(props.crontab, 5) : [])
</script>

<template>
  <el-dialog v-model="visible" title="执行计划预览" width="480px" :close-on-click-modal="true">
    <div v-if="crontab != null">
      <div style="margin-bottom: 16px;">
        <div style="font-weight: 600; margin-bottom: 8px;">执行规则</div>
        <div style="color: var(--el-text-color-regular);">{{ describeCrontab(crontab) || '无法解析' }}</div>
      </div>
      <div style="margin-bottom: 16px;">
        <div style="font-weight: 600; margin-bottom: 8px;">cron 表达式</div>
        <div style="font-family: monospace; color: var(--el-text-color-regular);">{{ crontab }}</div>
      </div>
      <div>
        <div style="font-weight: 600; margin-bottom: 8px;">接下来执行时间</div>
        <div v-if="nextTimes.length > 0">
          <div v-for="(time, idx) in nextTimes" :key="idx" style="color: var(--el-text-color-regular); padding: 4px 0;">
            {{ time.toLocaleString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', weekday: 'short' }) }}
          </div>
          <div style="color: var(--el-text-color-placeholder); padding: 4px 0;">...</div>
        </div>
        <div v-else style="color: var(--el-text-color-placeholder);">无法计算</div>
      </div>
    </div>
  </el-dialog>
</template>
