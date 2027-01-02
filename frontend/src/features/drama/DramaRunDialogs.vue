<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { statusText } from '@/features/tasks/status'

import type { useDramaExecutions } from './useDramaExecutions'

type ExecutionState = ReturnType<typeof useDramaExecutions>
const props = defineProps<{
  isMobile: boolean
  runLogDialog: ExecutionState['runLogDialog']
  runAllDialog: ExecutionState['runAllDialog']
}>()
const emit = defineEmits<{ stop: []; stopAll: [] }>()

const runAllStats = computed(() => {
  const items = props.runAllDialog.items
  const stats: Record<string, number> = {
    pending: 0,
    syncing: 0,
    success: 0,
    failed: 0,
    skipped: 0,
    aborted: 0,
    unknown: 0,
  }
  for (const item of items) {
    const key = String(item.status || 'unknown')
    if (key === 'running') continue
    if (Object.prototype.hasOwnProperty.call(stats, key)) stats[key] += 1
    else stats.unknown += 1
  }
  return stats
})

function scrollToEnd(el: HTMLElement) {
  el.scrollTop = el.scrollHeight
}

const vLogScroll = {
  mounted: scrollToEnd,
  updated(el: HTMLElement, binding: { value: string; oldValue: string | null }) {
    if (binding.value !== binding.oldValue) scrollToEnd(el)
  },
}

async function copyRunAllLog() {
  const blocks = props.runAllDialog.items.map((item) => {
    const header = `===== ${item.taskname}（${item.status || 'unknown'}）=====`
    const stage = item.stage ? `阶段：${item.stage}\n` : ''
    const msg = item.message ? `结果：${item.message}\n` : ''
    const body = String(item.content || '').trimEnd()
    return `${header}\n${stage}${msg}${body}`.trimEnd()
  })
  const text = blocks.join('\n\n').trim()
  await copyLog(text)
}

async function copyLog(text: string) {
  if (!text) return
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text)
    } else {
      const textarea = document.createElement('textarea')
      textarea.value = text
      textarea.style.position = 'fixed'
      textarea.style.top = '0'
      textarea.style.left = '0'
      textarea.style.opacity = '0'
      document.body.appendChild(textarea)
      textarea.select()
      textarea.setSelectionRange(0, 99999)
      document.execCommand('copy')
      document.body.removeChild(textarea)
    }
    ElMessage.success('日志已复制')
  } catch {
    ElMessage.error('复制失败')
  }
}
</script>

<template>
  <el-dialog v-model="runLogDialog.visible" :title="runLogDialog.title" :width="isMobile ? '96vw' : '1100px'" :fullscreen="isMobile">
    <div class="run-toolbar">
      <el-tag v-if="runLogDialog.status" :type="runLogDialog.status === 'success' ? 'success' : ['running', 'syncing', 'aborted'].includes(runLogDialog.status) ? 'warning' : runLogDialog.status === 'skipped' ? 'info' : 'danger'">
        {{ runLogDialog.status === 'syncing' ? '后台同步中' : statusText(runLogDialog.status) }}
      </el-tag>
      <el-tag v-if="runLogDialog.stage" type="warning">阶段：{{ runLogDialog.stage }}</el-tag>
      <el-button v-if="runLogDialog.status === 'running'" style="margin-left: auto" @click="emit('stop')">停止读取</el-button>
      <el-button @click="copyLog(runLogDialog.content)">复制日志</el-button>
    </div>
    <pre v-log-scroll="runLogDialog.content" class="run-pre">{{ runLogDialog.content }}</pre>
  </el-dialog>

  <el-dialog v-model="runAllDialog.visible" :title="runAllDialog.title" :width="isMobile ? '96vw' : '1100px'" :fullscreen="isMobile">
    <div class="run-toolbar">
      <el-tag :type="runAllDialog.running || runAllStats.syncing ? 'warning' : 'info'">{{ runAllDialog.running ? '运行中' : runAllStats.syncing ? '后台同步中' : '批次结束' }}</el-tag>
      <el-tag v-if="runAllStats.syncing" type="warning">同步中：{{ runAllStats.syncing }}</el-tag>
      <el-tag v-if="runAllStats.success" type="success">成功：{{ runAllStats.success }}</el-tag>
      <el-tag v-if="runAllStats.failed" type="danger">失败：{{ runAllStats.failed }}</el-tag>
      <el-tag v-if="runAllStats.skipped" type="info">跳过：{{ runAllStats.skipped }}</el-tag>
      <el-tag v-if="runAllStats.aborted" type="warning">已中断：{{ runAllStats.aborted }}</el-tag>
      <el-tag v-if="runAllStats.pending" type="info">等待：{{ runAllStats.pending }}</el-tag>
      <el-tag v-if="runAllStats.unknown" type="danger">未知：{{ runAllStats.unknown }}</el-tag>
      <el-button v-if="runAllDialog.running" style="margin-left: auto" @click="emit('stopAll')">停止读取和后续任务</el-button>
      <el-button :disabled="!runAllDialog.items.length" @click="copyRunAllLog">复制全部日志</el-button>
    </div>

    <el-collapse v-model="runAllDialog.activeNames">
      <el-collapse-item v-for="item in runAllDialog.items" :key="item.taskId" :name="item.taskId">
        <template #title>
          <div style="display: flex; gap: 10px; align-items: center; flex-wrap: wrap">
            <el-tag
              v-if="item.status"
              :type="
                item.status === 'success'
                  ? 'success'
                  : item.status === 'running' || item.status === 'syncing'
                    ? 'warning'
                    : item.status === 'skipped'
                      ? 'info'
                      : item.status === 'pending'
                        ? 'info'
                        : item.status === 'aborted'
                          ? 'warning'
                          : 'danger'
              "
            >
              {{ item.status === 'syncing' ? '后台同步中' : item.status === 'aborted' ? '已中断' : statusText(item.status) }}
            </el-tag>
            <span style="font-weight: 600">{{ item.taskname }}</span>
            <span v-if="item.stage" style="font-size: 12px; color: var(--el-text-color-secondary)">阶段：{{ item.stage }}</span>
            <span v-if="item.message" style="font-size: 12px; color: var(--el-text-color-secondary)">{{ item.message }}</span>
          </div>
        </template>
          <pre v-log-scroll="item.content" class="run-pre run-all-pre">{{ item.content }}</pre>
      </el-collapse-item>
    </el-collapse>
  </el-dialog>
</template>

<style scoped>
.run-toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; margin-bottom: 14px; }
.run-toolbar .el-button { margin: 0; }
.run-pre {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  font-size: 12px;
  line-height: 1.65;
  color: var(--ink);
  background: var(--surface-soft);
  border: 1px solid var(--panel-border);
  border-radius: 12px;
  padding: 14px;
  max-height: 65vh;
  overflow: auto;
}
.run-all-pre { max-height: 45vh; }
</style>
