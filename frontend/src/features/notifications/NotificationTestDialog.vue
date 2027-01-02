<script setup lang="ts">
import { ElMessage } from 'element-plus'

import { sendNotificationTest } from '@/features/notifications/api'
import type { NotificationChannelResult } from '@/features/notifications/api'

const props = defineProps<{ canWrite: boolean }>()
const emit = defineEmits<{ tested: [results: NotificationChannelResult[]] }>()

const testing = ref(false)
const testDialogVisible = ref(false)
const testTitle = ref('测试通知')
const testContent = ref('这是一条测试消息。')
const testResults = ref<NotificationChannelResult[]>([])

function openTestDialog() {
  testResults.value = []
  testDialogVisible.value = true
}

async function handleSendTestAll() {
  if (!props.canWrite) {
    ElMessage.error('权限不足')
    return
  }
  testing.value = true
  try {
    const res = await sendNotificationTest({ title: testTitle.value, content: testContent.value })
    testResults.value = res.results || []
    emit('tested', testResults.value)
    if (!testResults.value.length) {
      ElMessage.warning('未匹配到可用渠道，请检查配置')
    } else {
      ElMessage.success('测试已触发')
    }
  } finally {
    testing.value = false
  }
}

defineExpose({ open: openTestDialog })
</script>

<template>
  <el-dialog v-model="testDialogVisible" title="发送测试通知" width="720px">
    <el-form label-position="top">
      <el-form-item label="标题">
        <el-input v-model="testTitle" :disabled="testing" />
      </el-form-item>
      <el-form-item label="内容">
        <el-input v-model="testContent" type="textarea" :rows="4" :disabled="testing" />
      </el-form-item>
    </el-form>

    <el-table v-if="testResults.length" :data="testResults" style="width: 100%">
      <el-table-column prop="channel" label="渠道" min-width="86" />
      <el-table-column prop="ok" label="结果" width="76">
        <template #default="{ row }">
          <el-tag :type="row.ok ? 'success' : 'danger'" size="small">{{ row.ok ? '成功' : '失败' }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="error" label="错误" />
    </el-table>

    <template #footer>
      <el-button @click="testDialogVisible = false">关闭</el-button>
      <el-button :loading="testing" type="primary" :disabled="!canWrite" @click="handleSendTestAll">发送</el-button>
    </template>
  </el-dialog>
</template>
