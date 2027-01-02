<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { useIsMobile } from '@/composables/useIsMobile'
import { useEditorBack } from '@/plugins/mobileLayers'

import SyncEndpointFields from './SyncEndpointFields.vue'
import SyncPathPicker from './SyncPathPicker.vue'
import SyncStrategyFields from './SyncStrategyFields.vue'
import { createSyncDraft, prepareSyncDraft } from './syncForm'
import type { SyncTaskDraft } from './types'

const props = defineProps<{ taskname: string; canSyncWrite: boolean }>()
const emit = defineEmits<{ create: [draft: SyncTaskDraft] }>()
const visible = ref(false)
const isMobile = useIsMobile()
const form = ref(createSyncDraft('linked'))
const picker = ref<InstanceType<typeof SyncPathPicker>>()
useEditorBack(() => visible.value, form, () => false, 'dialog')

function open() {
  form.value = { ...createSyncDraft('linked'), name: props.taskname }
  visible.value = true
}

function setEndpointPath(endpoint: 'source' | 'target', path: string) {
  form.value[endpoint].path = path
}

function submit() {
  const result = prepareSyncDraft(form.value, 'linked')
  if ('message' in result) return ElMessage[result.level](result.message)
  emit('create', result.draft)
  visible.value = false
}

defineExpose({ open })
</script>

<template>
  <el-dialog v-model="visible" title="新建同步任务" width="min(560px, 94vw)" :fullscreen="isMobile" append-to-body>
    <el-form label-position="top" class="linked-sync-form">
      <el-form-item label="同步任务名称">
        <el-input v-model="form.name" placeholder="例如：媒体库同步" />
      </el-form-item>
      <el-form-item label="模式">
        <el-radio-group v-model="form.mode">
          <el-radio-button label="one_way">单向</el-radio-button>
          <el-radio-button label="two_way" disabled>双向</el-radio-button>
        </el-radio-group>
      </el-form-item>
      <SyncEndpointFields v-model="form.source" label="源端点" full-width @pick="picker?.open('source', form.source)" />
      <SyncEndpointFields v-model="form.target" label="目标端点" full-width @pick="picker?.open('target', form.target)" />
      <SyncStrategyFields v-model="form.strategy" :mode="form.mode" compact />
    </el-form>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :disabled="!canSyncWrite" @click="submit">创建并关联</el-button>
    </template>
  </el-dialog>
  <SyncPathPicker ref="picker" compact :is-mobile="isMobile" :task-name="form.name" @pick="setEndpointPath" />
</template>

<style scoped>
.linked-sync-form > .el-form-item :deep(.el-form-item__label) {
  font-weight: 500;
  color: var(--ink);
}
.linked-sync-form > .el-form-item { margin-bottom: 14px; }
</style>
