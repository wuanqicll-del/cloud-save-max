import { ElMessage, ElMessageBox } from 'element-plus'
import { showTaskNotice } from './notice'

import { stopCompletedDramaTasks, syncDramaSavepathSnapshots, syncSingleSavepathSnapshot } from '@/features/drama/api'
import type { TaskItem } from '@/features/drama/types'

export function useDramaMaintenance(loadData: () => Promise<void>) {
  const stopCompletedSaving = ref(false)
  const syncSnapshotsSaving = ref(false)
  const syncingSnapshotId = ref<number | null>(null)

  async function confirmStopCompleted() {
    try {
      await ElMessageBox.confirm(
        '确认停止所有已完结的追剧任务吗？仅处理已启用且关联 TMDB 剧集的任务。\n\n包括整剧完结、已取消，以及最新季大结局已播出且暂无下一集的任务。下一季开播后需手动重新启用。',
        '停止已完结任务',
        {
          type: 'warning',
          confirmButtonText: '停止',
          cancelButtonText: '取消',
        },
      )
    } catch {
      return
    }
    stopCompletedSaving.value = true
    try {
      const res = await stopCompletedDramaTasks()
      const checked = Number(res?.checked || 0)
      const matched = Number(res?.matched || 0)
      const stopped = Number(res?.stopped || 0)
      await showTaskNotice(`已检查 ${checked} 项，符合条件 ${matched} 项，已停止 ${stopped} 项。`, '停止结果', 'success')
      await loadData()
    } catch (e: any) {
      const msg = String(e?.response?.data?.message || e?.response?.data?.detail || e?.message || '停止失败')
      await showTaskNotice(msg, '停止失败', 'error')
    } finally {
      stopCompletedSaving.value = false
    }
  }

  async function handleSyncSavepathSnapshots() {
    try {
      await ElMessageBox.confirm(
        '将刷新所有追剧任务的保存路径快照，可能耗时较久，是否继续？',
        '同步保存路径快照',
        { type: 'warning', confirmButtonText: '继续', cancelButtonText: '取消' },
      )
    } catch {
      return
    }
    syncSnapshotsSaving.value = true
    try {
      const res: any = await syncDramaSavepathSnapshots()
      const checked = Number(res?.checked || 0)
      const synced = Number(res?.synced || 0)
      const skipped = Number(res?.skipped || 0)
      const failed = Number(res?.failed || 0)
      await showTaskNotice(`已检查 ${checked} 项，同步 ${synced} 项，跳过 ${skipped} 项，失败 ${failed} 项。`, '同步结果', failed ? 'warning' : 'success')
      await loadData()
    } catch (e: any) {
      const msg = String(e?.response?.data?.message || e?.response?.data?.detail || e?.message || '同步失败')
      await showTaskNotice(msg, '同步失败', 'error')
    } finally {
      syncSnapshotsSaving.value = false
    }
  }

  async function handleSyncSingleSnapshot(row: TaskItem) {
    syncingSnapshotId.value = row.id
    try {
      await syncSingleSavepathSnapshot(row.id)
      ElMessage.success('快照同步完成')
      await loadData()
    } catch (e: any) {
      const msg = String(e?.response?.data?.detail || e?.message || '同步失败')
      ElMessage.error(msg)
    } finally {
      syncingSnapshotId.value = null
    }
  }

  return {
    stopCompletedSaving, syncSnapshotsSaving, syncingSnapshotId,
    confirmStopCompleted, handleSyncSavepathSnapshots, handleSyncSingleSnapshot,
  }
}
