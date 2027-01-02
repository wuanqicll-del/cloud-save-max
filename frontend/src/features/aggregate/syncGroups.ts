import type { SyncTaskItem } from '@/features/sync/types'
import { aggregateStages } from './aggregatePlan'
import type { AggregateRole } from './types'

export function groupAggregateSteps(tasks: SyncTaskItem[]) {
  const groups = new Map<number, { role: AggregateRole; steps: (SyncTaskItem | undefined)[] }>()
  for (const task of tasks) {
    for (const role of task.aggregate_roles || []) {
      let group = groups.get(role.task_id)
      if (!group) {
        group = { role, steps: aggregateStages.map(() => undefined) }
        groups.set(role.task_id, group)
      }
      group.steps[role.index] = task
    }
  }
  return [...groups.values()]
}
