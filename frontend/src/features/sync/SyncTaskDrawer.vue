<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { PLUGIN_READ, TASK_READ } from '@/constants/permissions'

import { createSyncTask, updateSyncTask } from '@/features/sync/api'
import type { PluginItem } from '@/features/plugins/api'
import type { SyncTaskItem } from '@/features/sync/types'
import type { TaskItem } from '@/features/drama/types'

import { createSyncDraft, prepareSyncDraft } from './syncForm'
import SyncEndpointFields from './SyncEndpointFields.vue'
import SyncPathPicker from './SyncPathPicker.vue'
import SyncStrategyFields from './SyncStrategyFields.vue'
import { useEditorBack } from '@/plugins/mobileLayers'

const props = defineProps<{
  task: SyncTaskItem | null
  dramaTasks: TaskItem[]
  activePlugins: PluginItem[]
  canWrite: boolean
  isMobile: boolean
  reload: () => Promise<void>
}>()
const visible = defineModel<boolean>({ required: true })
const auth = useAuthStore()
const submitting = ref(false)
const picker = ref<InstanceType<typeof SyncPathPicker>>()
const editingManaged = computed(() => props.task?.aggregate_roles?.some((r) => r.managed) ?? false)

const dramaTransferData = computed(() =>
  props.dramaTasks.map((t) => ({
    key: t.task_uid,
    label: t.taskname,
    disabled: !t.enabled,
  })),
)

const drawer = reactive({
  ...createSyncDraft('standalone'),
  editing: false,
  id: 0,
  enabled: true,
  dramaTaskUids: [] as string[],
  addition: {} as Record<string, any>,
})

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value ?? {}))
}

watch(visible, (open) => {
  if (!open) return
  const row = props.task
  Object.assign(drawer, createSyncDraft('standalone', row))
  drawer.editing = !!row
  drawer.id = row?.id ?? 0
  drawer.enabled = row ? Boolean(row.enabled) : true
  drawer.dramaTaskUids = [...(row?.drama_task_uids || [])]
  syncDrawerAddition(row?.addition || {})
})

useEditorBack(() => visible.value, drawer, () => submitting.value)

function setEndpointPath(endpoint: 'source' | 'target', path: string) {
  drawer[endpoint].path = path
}

function syncDrawerAddition(value: any) {
  const base: any = value && typeof value === 'object' && !Array.isArray(value) ? clone(value) : {}
  for (const plugin of props.activePlugins) {
    const key = plugin.plugin_key
    const defaultCfg = clone(plugin.default_task_config || {})
    const currentCfg: any = base[key]
    if (!currentCfg || typeof currentCfg !== 'object' || Array.isArray(currentCfg)) {
      base[key] = defaultCfg
      continue
    }
    for (const [k, v] of Object.entries(defaultCfg)) {
      if (!(k in currentCfg)) currentCfg[k] = clone(v)
    }
    for (const field of plugin.task_config_fields || []) {
      const fieldKey = String((field as any).key || '').trim()
      if (!fieldKey) continue
      if (fieldKey in currentCfg) continue
      if ((field as any).default !== undefined) currentCfg[fieldKey] = clone((field as any).default)
    }
  }
  drawer.addition = base
}

async function submitDrawer() {
  const result = prepareSyncDraft(drawer, 'standalone')
  if ('message' in result) {
    ElMessage[result.level](result.message)
    return
  }
  submitting.value = true
  try {
    const payload = {
      ...result.draft,
      enabled: Boolean(drawer.enabled),
      drama_task_uids: [...(drawer.dramaTaskUids || [])],
      addition: clone(drawer.addition || {}),
    }
    if (drawer.editing && drawer.id > 0) {
      await updateSyncTask(drawer.id, payload)
      ElMessage.success('已保存')
    } else {
      await createSyncTask(payload)
      ElMessage.success('已创建')
    }
    visible.value = false
    await props.reload()
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <el-drawer v-model="visible" :title="editingManaged ? `编辑阶段：${drawer.name}` : drawer.editing ? '编辑同步任务' : '新建同步任务'" :size="isMobile ? '100%' : 'min(780px, 95vw)'">
      <el-form class="sync-form" label-position="top">
        <el-alert v-if="editingManaged" type="info" :closable="false" title="中转目录由下载和上传共用。修改路径会覆盖本任务的默认值，可在聚合追剧中恢复。" />
        <div v-else class="sync-basics">
          <el-form-item label="任务名称">
            <el-input v-model="drawer.name" placeholder="例如：媒体库同步" />
          </el-form-item>
          <el-form-item label="启用">
            <el-switch v-model="drawer.enabled" />
          </el-form-item>
          <el-form-item label="模式">
            <el-radio-group v-model="drawer.mode">
              <el-radio-button label="one_way">单向</el-radio-button>
              <el-radio-button label="two_way" disabled>双向</el-radio-button>
            </el-radio-group>
          </el-form-item>
        </div>

        <SyncEndpointFields v-model="drawer.source" label="源端点" :full-width="isMobile" :locked="editingManaged"
          @pick="picker?.open('source', drawer.source)" />
        <SyncEndpointFields v-model="drawer.target" label="目标端点" :full-width="isMobile" :locked="editingManaged"
          @pick="picker?.open('target', drawer.target)" />

        <el-form-item v-if="!editingManaged && auth.permissions.includes(TASK_READ)" label="关联追剧任务" class="linked-dramas">
          <template v-if="isMobile">
            <el-select v-model="drawer.dramaTaskUids" multiple filterable clearable style="width: 100%" placeholder="选择追剧任务">
              <el-option v-for="t in dramaTasks" :key="t.task_uid" :label="t.taskname" :value="t.task_uid" :disabled="!t.enabled" />
            </el-select>
          </template>
          <template v-else>
            <el-transfer
              v-model="drawer.dramaTaskUids"
              :data="dramaTransferData"
              filterable
              filter-placeholder="搜索追剧任务"
              :titles="['可选', '已关联']"
            />
          </template>
        </el-form-item>

        <SyncStrategyFields v-model="drawer.strategy" :mode="drawer.mode" />
        <div class="sync-limits">
          <el-form-item label="本地间同步并发数">
            <el-input-number v-model="drawer.strategy.concurrency" :min="1" :max="32" />
          </el-form-item>
          <el-form-item label="请求间隔（秒）">
            <el-input-number v-model="drawer.strategy.request_interval_seconds" :min="0" :max="5" :step="0.1" />
          </el-form-item>
          <el-form-item label="OpenList 每批复制数">
            <el-input-number v-model="drawer.strategy.openlist_copy_batch_size" :min="1" :max="5000" :step="50" />
          </el-form-item>
        </div>

        <h3 v-if="auth.permissions.includes(PLUGIN_READ)">同步插件</h3>
        <div v-if="!activePlugins.length && auth.permissions.includes(PLUGIN_READ)" class="plugin-tip">暂无同步插件。</div>
        <div v-if="activePlugins.length" class="sync-plugins">
          <details v-for="plugin in activePlugins" :key="plugin.plugin_key">
            <summary>{{ plugin.plugin_key }}</summary>
            <el-form-item v-for="field in plugin.task_config_fields || []" :key="field.key" :label="field.label || field.key">
              <el-switch
                v-if="field.input_type === 'switch'"
                v-model="drawer.addition[plugin.plugin_key][field.key]"
                active-text="开启"
                inactive-text="关闭"
              />
              <el-input-number
                v-else-if="field.input_type === 'number'"
                v-model="drawer.addition[plugin.plugin_key][field.key]"
                style="width: 100%"
              />
              <el-input
                v-else-if="field.input_type === 'textarea'"
                v-model="drawer.addition[plugin.plugin_key][field.key]"
                type="textarea"
                :rows="field.secret ? 4 : 3"
                :placeholder="field.placeholder || ''"
              />
              <el-input
                v-else
                v-model="drawer.addition[plugin.plugin_key][field.key]"
                :type="field.input_type === 'password' ? 'password' : 'text'"
                :placeholder="field.placeholder || ''"
                :show-password="field.input_type === 'password'"
              />
              <div v-if="field.description" class="plugin-tip">
                {{ field.description }}
              </div>
            </el-form-item>
          </details>
        </div>
      </el-form>

      <template #footer>
        <el-button @click="visible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" :disabled="!canWrite" @click="submitDrawer">保存</el-button>
      </template>
  </el-drawer>
  <SyncPathPicker ref="picker" :is-mobile="isMobile" :task-name="drawer.name" @pick="setEndpointPath" />
</template>

<style scoped>
.sync-basics, .sync-limits { display: grid; grid-template-columns: minmax(0, 1fr) 60px auto; column-gap: 20px; }
.sync-basics > *, .sync-limits > * { min-width: 0; }
.sync-form > .el-alert { margin-bottom: 14px; }
.sync-limits { grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 0 12px; }
.sync-limits .el-input-number { width: 100%; }
.linked-dramas { margin-top: 18px; }
.linked-dramas :deep(.el-transfer) { display: flex; align-items: center; width: 100%; min-width: 0; }
.linked-dramas :deep(.el-transfer-panel) { flex: 1; min-width: 0; border-radius: 12px; }
.linked-dramas :deep(.el-transfer-panel__body) { height: 178px; }
.linked-dramas :deep(.el-transfer__buttons) { padding: 0 18px; }
.linked-dramas :deep(.el-transfer-panel__list.is-filterable) { height: 117px; }
.sync-form h3 { font-size: 15px; color: var(--ink); margin: 4px 0 12px; }
.sync-plugins { display: grid; gap: 8px; }
.sync-plugins details { background: var(--surface-soft); padding-inline: 14px; border-radius: 12px; overflow-wrap: anywhere; }
.sync-plugins summary { padding-block: 13px; cursor: pointer; font-size: 14px; color: var(--ink); font-weight: 600; }
.sync-plugins summary::marker { color: var(--accent); }
.plugin-tip { width: 100%; font-size: 12px; line-height: 1.6; color: var(--text-secondary); margin-top: 4px; }
@media (max-width: 580px) {
  .sync-basics { grid-template-columns: minmax(0, 1fr) auto; gap: 0 14px; }
  .sync-basics > :last-child { grid-column: 1 / -1; display: flex; align-items: center; }
  .sync-basics > :last-child :deep(.el-form-item__label) { margin: 0 12px 0 0; }
  .sync-limits { display: block; }
  .sync-limits .el-form-item { display: grid; align-items: center; grid-template-columns: minmax(0, 1fr) minmax(125px, 44%); gap: 8px; margin-bottom: 10px; }
  .sync-limits :deep(.el-form-item__label) { line-height: 1.45; height: auto; margin: 0; font-size: 13px; }
  .sync-form h3 { margin-top: 18px; }
}
</style>
