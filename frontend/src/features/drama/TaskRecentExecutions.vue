<script setup lang="ts">
import { fetchTaskExecutions } from '@/features/drama/api'
import type { TaskExecutionItem } from '@/features/drama/types'
import { statusText } from '@/features/tasks/status'
import { formatTs } from '@/utils/fileDisplay'

const props = defineProps<{ taskId: number; revision: number; status?: string }>()
const rows = ref<TaskExecutionItem[]>()
const failed = ref(false)
const retry = ref(0)

watch(() => [props.taskId, props.revision, props.status, retry.value], async (_, __, onCleanup) => {
  const controller = new AbortController()
  onCleanup(() => controller.abort())
  failed.value = false
  try {
    const items = await fetchTaskExecutions(props.taskId, { signal: controller.signal })
    if (!controller.signal.aborted) rows.value = items
  } catch {
    if (!controller.signal.aborted) failed.value = true
  }
}, { immediate: true })
</script>

<template>
  <section class="task-history">
    <strong>最近执行</strong>
    <div v-if="failed" class="empty-copy">加载失败，<el-button link type="primary" @click="retry++">重试</el-button></div>
    <div v-else-if="!rows" class="empty-copy">正在加载…</div>
    <div v-else-if="rows.length" class="task-exec">
      <div v-for="exec in rows" :key="exec.id" class="task-exec__item">
        <div class="task-exec__meta">
          <span class="task-exec__status">{{ statusText(exec.status) }}</span>
          <time class="task-exec__time" :datetime="exec.started_at" :title="exec.started_at">{{ formatTs(exec.started_at) }}</time>
          <span class="task-exec__msg">{{ exec.message }}</span>
        </div>
        <pre v-if="exec.tree_summary" class="task-exec__tree">{{ exec.tree_summary }}</pre>
      </div>
    </div>
    <div v-else class="empty-copy">暂无执行记录。</div>
  </section>
</template>

<style scoped>
.task-history { display: flex; flex-direction: column; margin-top: 16px; min-width: 0; min-height: 0; }
.task-history > strong { display: block; margin-bottom: 8px; color: var(--ink); }
.task-exec, .empty-copy { height: 210px; min-height: 0; overflow: auto; overscroll-behavior: contain; }
.task-exec__msg { min-width: 0; overflow-wrap: anywhere; }
.task-exec {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.task-exec__item {
  flex: none;
  padding: 12px;
  border-radius: 10px;
  background: var(--panel-bg);
  border: 1px solid var(--panel-border);
}

.task-exec__meta {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.task-exec__status {
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.task-exec__tree {
  margin: 10px 0 0;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  font-size: 12px;
  color: var(--el-text-color-primary);
}
</style>
