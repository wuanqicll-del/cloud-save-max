import { ElMessage } from 'element-plus'
import type { ComputedRef } from 'vue'
import { createSyncTask } from '@/features/sync/api'
import type { SyncTaskDraft, SyncTaskItem } from '@/features/sync/types'
import type { DramaEditorProps, DramaForm } from './dramaForm'

interface PendingSyncTask {
  tempUid: string
  draft: SyncTaskDraft
}

export function useSyncLinks(
  state: Pick<DramaForm, 'sync_task_uids' | 'aggregate'>,
  props: Pick<DramaEditorProps, 'task' | 'syncTasks'>,
  availableSyncTasks: ComputedRef<SyncTaskItem[]>,
) {
  let pendingUidCounter = 0
  const pendingSyncTasks = ref<PendingSyncTask[]>([])
  const removedSyncTaskUids = ref<string[]>([])

  const newSyncTasks = ref<SyncTaskItem[]>([])

  const sortedSyncTasks = computed(() => {
    const all: Array<{ uid: string; name: string; enabled?: boolean; drama_task_uids?: string[] }> = [...availableSyncTasks.value]
    const existingUids = new Set(all.map((x) => x.uid))
    for (const t of newSyncTasks.value) {
      if (!existingUids.has(t.uid)) {
        all.push(t)
      }
    }
    for (const p of pendingSyncTasks.value) {
      if (!existingUids.has(p.tempUid)) {
        all.push({ uid: p.tempUid, name: p.draft.name, enabled: true })
      }
    }
    return all.sort((a, b) => String(a.name || '').localeCompare(String(b.name || '')))
  })

  const syncNames = computed(() => {
    const names = new Map<string, string>()
    for (const task of sortedSyncTasks.value) {
      if (!names.has(task.uid)) names.set(task.uid, task.name)
    }
    return names
  })

  watch(() => props.syncTasks, (newVal) => {
    const existingUids = new Set((newVal || []).map((x: SyncTaskItem) => x.uid))
    const filtered = newSyncTasks.value.filter((t) => !existingUids.has(t.uid))
    if (filtered.length !== newSyncTasks.value.length) newSyncTasks.value = filtered
  }, { deep: true })

  function resetSyncLinks() {
    pendingSyncTasks.value = []
    pendingUidCounter = 0
    removedSyncTaskUids.value = []
    const taskUid = String(props.task?.task_uid || '').trim()
    const syncedUids = taskUid
      ? sortedSyncTasks.value
          .filter((it) => Array.isArray(it.drama_task_uids) && it.drama_task_uids.some((uid) => String(uid || '').trim() === taskUid))
          .map((it) => String(it.uid || '').trim())
          .filter(Boolean)
      : []
    state.sync_task_uids = [...new Set(syncedUids)]
  }

  function removeSyncTaskUid(uid: string) {
    state.sync_task_uids = state.sync_task_uids.filter((u) => u !== uid)
    if (uid.startsWith('__pending_')) {
      pendingSyncTasks.value = pendingSyncTasks.value.filter((p) => p.tempUid !== uid)
    } else {
      removedSyncTaskUids.value.push(uid)
    }
  }

  function stageSyncTask(draft: SyncTaskDraft) {
    pendingUidCounter++
    const tempUid = `__pending_${pendingUidCounter}__`
    pendingSyncTasks.value.push({ draft, tempUid })
    state.sync_task_uids.push(tempUid)
    ElMessage.success('已暂存，保存追剧任务后生效')
  }

  async function createPending(pending: PendingSyncTask[]) {
    try {
      for (const p of pending) {
        const result = await createSyncTask({
          ...p.draft,
          enabled: true,
          drama_task_uids: props.task?.task_uid ? [props.task.task_uid] : [],
        })
        if (!result?.uid) throw new Error('创建的同步任务未返回标识')
        state.sync_task_uids = state.sync_task_uids.map((uid) => uid === p.tempUid ? result.uid : uid)
        newSyncTasks.value.push(result)
        pendingSyncTasks.value = pendingSyncTasks.value.filter((task) => task.tempUid !== p.tempUid)
      }
    } catch (e: any) {
      ElMessage.error(e?.message || '创建同步任务失败')
      return false
    }
    return true
  }

  function savePendingSyncTasks() {
    const pending = state.aggregate ? [] : pendingSyncTasks.value.filter((task) => state.sync_task_uids.includes(task.tempUid))
    if (pending.length) return createPending(pending)
  }

  return { resetSyncLinks, syncNames, removedSyncTaskUids, stageSyncTask, removeSyncTaskUid, savePendingSyncTasks }
}
