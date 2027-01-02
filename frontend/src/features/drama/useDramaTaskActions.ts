import { ElMessage } from 'element-plus'
import { showTaskNotice } from './notice'

import { createTask, deleteTask, setTaskStatus, updateTask } from '@/features/drama/api'
import type { TaskItem } from '@/features/drama/types'

function formatTaskSaveError(e: any): string | null {
  const status = Number(e?.response?.status || 0)
  const data = e?.response?.data

  const msg = String(data?.message || '').trim()
  if (msg) return msg

  const detail = data?.detail
  if (typeof detail === 'string' && detail.trim()) return detail.trim()

  if (status === 422 && Array.isArray(detail)) {
    const fieldMap: Record<string, string> = {
      taskname: '任务名称',
      shareurl: '分享链接',
      savepath: '保存路径（savepath）',
      task_type: '任务类型',
      tmdb_id: 'TMDB ID',
      tmdb_media_type: 'TMDB 类型',
      account_name: '账号',
    }
    const missing: string[] = []
    const issues: string[] = []
    for (const item of detail) {
      if (!item || typeof item !== 'object') continue
      const loc = Array.isArray((item as any).loc) ? (item as any).loc : []
      const fieldKey = String(loc.at(-1) || '').trim()
      const label = fieldMap[fieldKey] || fieldKey || '参数'
      const rawMsg = String((item as any).msg || '').trim()
      if (!rawMsg) continue
      if (rawMsg.toLowerCase().includes('field required')) {
        if (!missing.includes(label)) missing.push(label)
      } else {
        issues.push(`${label}：${rawMsg}`)
      }
    }
    if (missing.length) return `缺少：${missing.join('、')}`
    if (issues.length) return `保存失败：${issues.slice(0, 3).join('；')}`
    return '保存失败：参数校验异常'
  }

  const fallback = String(e?.message || '').trim()
  return fallback || '保存失败'
}

export function useDramaTaskActions(
  loadData: () => Promise<void>,
  refreshPluginsIfNeeded: () => Promise<void>,
  refreshSyncTasksIfNeeded: () => Promise<void>,
) {
  const submitting = ref(false)
  const syncTasksLoading = ref(false)
  const drawerVisible = ref(false)
  const currentTask = ref<TaskItem | null>(null)
  const deleteDialog = reactive({
    visible: false,
    loading: false,
    task: null as TaskItem | null,
  })

  async function openDrawer(row: TaskItem | null) {
    if (syncTasksLoading.value) return
    syncTasksLoading.value = true
    try {
      await Promise.all([refreshPluginsIfNeeded(), refreshSyncTasksIfNeeded()])
    } finally {
      syncTasksLoading.value = false
    }
    currentTask.value = row
    drawerVisible.value = true
  }

  async function submitTask(payload: Parameters<typeof createTask>[0]) {
    submitting.value = true
    try {
      if (currentTask.value) {
        await updateTask(currentTask.value.id, payload)
        await showTaskNotice('任务已更新', '保存成功', 'success')
      } else {
        await createTask(payload)
        await showTaskNotice('任务已创建', '保存成功', 'success')
      }
      drawerVisible.value = false
      await loadData()
    } catch (e: any) {
      const msg = formatTaskSaveError(e)
      if (msg) {
        await showTaskNotice(msg, '保存失败', 'error')
      }
    } finally {
      submitting.value = false
    }
  }

  async function handleToggle(row: TaskItem, enabled: boolean) {
    await setTaskStatus(row.id, enabled)
    ElMessage.success('状态已更新')
    await loadData()
  }

  function openDeleteDialog(row: TaskItem) {
    deleteDialog.task = row
    deleteDialog.visible = true
  }

  function closeDeleteDialog() {
    if (deleteDialog.loading) return
    deleteDialog.visible = false
    deleteDialog.task = null
  }

  async function confirmDelete() {
    const task = deleteDialog.task
    if (!task || deleteDialog.loading) return
    deleteDialog.loading = true
    try {
      await deleteTask(task.id)
      const name = String(task.taskname || '').trim()
      ElMessage({
        type: 'success',
        message: name ? `已删除任务：${name}` : '已删除任务',
        showClose: true,
        duration: 2200,
      })
      deleteDialog.visible = false
      deleteDialog.task = null
      await loadData()
    } finally {
      deleteDialog.loading = false
    }
  }

  return {
    drawerVisible, currentTask, submitting, syncTasksLoading, openDrawer, submitTask,
    deleteDialog, openDeleteDialog, closeDeleteDialog, confirmDelete, handleToggle,
  }
}
