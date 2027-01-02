<script setup lang="ts">
import CloudIcon from '@/components/CloudIcon.vue'
import OpenListPathInput from '@/features/openlist/OpenListPathInput.vue'
import { aggregatePathKeys, aggregatePathLabels, aggregateStages } from '@/features/aggregate/aggregatePlan'
import type { useAggregatePlan } from './useAggregatePlan'

defineProps<{
  uids: string[]
  plan: ReturnType<typeof useAggregatePlan>['fields']
}>()
</script>

<template>
  <div class="drawer-form__section">
    <div class="drawer-form__section-title"><CloudIcon name="sync" :size="18" />聚合同步任务</div>
    <div class="drawer-form__hint">下载 → 上传 → 入库依次执行，前一步成功才会开始下一步。</div>
    <template v-if="plan.legacyAggregate">
      <div class="drawer-form__hint">此任务使用已有同步任务。保存其他设置不会更改这些阶段或它们的目录。</div>
      <el-form-item v-for="(step, index) in aggregateStages" :key="step.label" :label="`${index + 1}. ${step.label}`">
        <el-select v-model="uids[index]" :disabled="!plan.canSyncRead || !plan.canSyncWrite || plan.aggregateLocked" placeholder="选择现有同步任务" filterable style="width: 100%">
          <el-option v-if="uids[index] && !plan.availableSyncTasks.some((item) => item.uid === uids[index])" :label="`${uids[index]}（不可用）`" :value="uids[index]" disabled />
          <el-option
            v-for="item in plan.availableSyncTasks"
            :key="item.uid"
            :label="`${item.name}${item.enabled ? '' : '（已禁用）'}`"
            :value="item.uid"
            :disabled="!item.enabled || uids.some((uid, other) => other !== index && uid === item.uid)"
          />
        </el-select>
        <div v-if="plan.selectedAggregateTasks[index]" class="aggregate-path-preview">
          {{ plan.selectedAggregateTasks[index]?.source.path }} → {{ plan.selectedAggregateTasks[index]?.target.path }}
        </div>
      </el-form-item>
    </template>
    <template v-else>
      <div v-if="plan.aggregateDefaultsLoading" class="drawer-form__hint">正在加载 OpenList 聚合默认设置…</div>
      <div v-else-if="plan.aggregateDefaultsError" class="drawer-form__hint">
        {{ plan.aggregateDefaultsError }}
        <el-button size="small" text type="primary" @click="plan.loadAggregateDefaults">重试</el-button>
      </div>
      <template v-if="plan.aggregatePaths">
        <div v-if="!plan.canEditAggregatePlan" class="drawer-form__hint">{{ plan.aggregateLocked ? '任务运行中或待续接，暂不能更改聚合计划。' : '缺少同步任务写入权限，聚合计划只读。' }}</div>
        <el-alert v-if="plan.aggregatePathMessage" type="warning" :closable="false" :title="plan.aggregatePathMessage" />
        <el-form-item v-for="(step, index) in aggregateStages" :key="step.label" :label="`${index + 1}. ${step.label}`">
          <div class="aggregate-path-preview">{{ plan.aggregatePaths.paths[step.source] || '未配置' }} → {{ plan.aggregatePaths.paths[step.target] || '未配置' }}</div>
          <el-switch
            :model-value="plan.editedAggregateStrategies[index].delete_source_after_success"
            :disabled="!plan.canEditAggregatePlan || (plan.editedAggregateStrategies[index].one_way_delete_extras && !plan.editedAggregateStrategies[index].delete_source_after_success)"
            active-text="传输成功后删除源文件"
            @change="plan.updateAggregateStrategy(index, 'delete_source_after_success', Boolean($event))"
          />
        </el-form-item>
        <div class="drawer-form__hint">删除源文件不可撤销，仅在复制成功且文件大小一致时执行。</div>
        <el-button size="small" text type="primary" @click="plan.aggregateAdvanced = !plan.aggregateAdvanced">{{ plan.aggregateAdvanced ? '收起高级设置' : '展开高级设置' }}</el-button>
        <template v-if="plan.aggregateAdvanced">
          <el-form-item v-for="key in aggregatePathKeys" :key="key" :label="aggregatePathLabels[key]">
            <OpenListPathInput
              :model-value="plan.aggregateOverrides[key] ?? plan.aggregatePaths.inherited[key]"
              :disabled="!plan.canEditAggregatePlan"
              placeholder="OpenList 完整路径"
              @update:model-value="(path: string) => plan.updateAggregateOverride(key, path)"
            />
            <el-button size="small" text :disabled="!plan.canEditAggregatePlan || plan.aggregateOverrides[key] === undefined" @click="plan.updateAggregateOverride(key)">恢复默认</el-button>
          </el-form-item>
          <template v-for="(step, index) in aggregateStages" :key="step.label">
            <el-divider content-position="left">{{ step.label }}策略</el-divider>
            <el-form-item label="覆盖已存在文件">
              <el-switch :model-value="plan.editedAggregateStrategies[index].overwrite" :disabled="!plan.canEditAggregatePlan" @change="plan.updateAggregateStrategy(index, 'overwrite', Boolean($event))" />
            </el-form-item>
            <el-form-item label="强制刷新目录">
              <el-switch :model-value="plan.editedAggregateStrategies[index].force_refresh" :disabled="!plan.canEditAggregatePlan" @change="plan.updateAggregateStrategy(index, 'force_refresh', Boolean($event))" />
            </el-form-item>
            <el-form-item v-if="plan.editedAggregateStrategies[index].one_way_delete_extras" label="删除目标端多余文件">
              <el-switch :model-value="true" :disabled="!plan.canEditAggregatePlan" @change="plan.updateAggregateStrategy(index, 'one_way_delete_extras', Boolean($event))" />
            </el-form-item>
            <el-form-item label="请求间隔（秒）">
              <el-input-number :model-value="plan.editedAggregateStrategies[index].request_interval_seconds" :disabled="!plan.canEditAggregatePlan" :min="0" :max="5" :step="0.1" @change="(value) => { if (typeof value === 'number') plan.updateAggregateStrategy(index, 'request_interval_seconds', value) }" />
            </el-form-item>
            <el-form-item label="OpenList 复制批量大小">
              <el-input-number :model-value="plan.editedAggregateStrategies[index].openlist_copy_batch_size" :disabled="!plan.canEditAggregatePlan" :min="1" :max="5000" @change="(value) => { if (typeof value === 'number') plan.updateAggregateStrategy(index, 'openlist_copy_batch_size', value) }" />
            </el-form-item>
          </template>
        </template>
      </template>
    </template>
  </div>
</template>

<style scoped src="./drawerFields.css"></style>

<style scoped>
.drawer-form__hint + :deep(.el-form-item), .drawer-form__hint + :deep(.el-button) { margin-top: 12px; }
.aggregate-path-preview {
  width: 100%;
  margin: 3px 0 7px;
  border-radius: 8px;
  padding: 8px 10px;
  color: var(--text-secondary);
  background: var(--surface-soft);
  font-size: 12px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}
</style>
