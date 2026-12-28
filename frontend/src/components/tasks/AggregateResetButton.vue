<script setup lang="ts">
import { ElMessage, ElMessageBox } from 'element-plus'
import { resetAggregateProgress } from '@/api/syncTasks'
import { SYNC_WRITE } from '@/constants/permissions'
import { useAuthStore } from '@/stores/auth'

const props = defineProps<{ taskId: number; name: string; version?: string | null; disabled?: boolean }>()
const emit = defineEmits<{ refresh: [] }>()
const auth = useAuthStore()
const saving = ref(false)

async function reset() {
  const { taskId, name, version } = props
  if (!version || saving.value || props.disabled) return
  const confirmed = await ElMessageBox.confirm(
    `放弃《${name}》本批次的续接进度？已传文件、任务配置和历史记录都会保留。重置不会立即执行，也不会改变定时计划。下次执行追剧时将重新核对 115 进度。`,
    '重置聚合进度',
    { type: 'warning', confirmButtonText: '确认重置', cancelButtonText: '取消', confirmButtonClass: 'el-button--danger' },
  ).catch(() => false)
  if (!confirmed) return
  if (props.taskId !== taskId || props.version !== version || props.disabled) {
    ElMessage.warning('进度已变化，请刷新后重新确认')
    emit('refresh')
    return
  }
  saving.value = true
  try {
    await resetAggregateProgress(taskId, version)
    ElMessage.success('已重置。如需重新转存，请从追剧任务执行。')
  } catch {
    // The HTTP client presents the server's reason for refusing a reset.
  } finally {
    saving.value = false
    emit('refresh')
  }
}
</script>

<template>
  <el-button v-if="version && auth.permissions.includes(SYNC_WRITE)" size="small" text bg type="danger"
    :disabled="disabled" :loading="saving" @click.stop="reset">重置进度</el-button>
</template>
