<script setup lang="ts">
import CloudIcon from '@/components/CloudIcon.vue'
import type { SyncEndpoint } from './types'

defineProps<{ label: string; fullWidth?: boolean; locked?: boolean }>()
const endpoint = defineModel<SyncEndpoint>({ required: true })
const emit = defineEmits<{ pick: [] }>()
</script>

<template>
  <section class="sync-endpoint" :class="{ compact: fullWidth }" :aria-label="label">
    <header><CloudIcon :name="endpoint.type === 'local' ? 'disk' : 'cloud'" :size="16" />{{ label }}</header>
    <div class="endpoint-fields">
      <el-form-item label="类型">
        <el-select v-model="endpoint.type" :disabled="locked" :aria-label="`${label}类型`">
          <el-option label="OpenList" value="openlist" />
          <el-option label="本地" value="local" />
        </el-select>
      </el-form-item>
      <el-form-item label="路径">
        <el-input v-model="endpoint.path" :aria-label="`${label}路径`" :placeholder="endpoint.type === 'local' ? '相对 data/sync 的路径' : '例如：/媒体库/剧集'">
          <template #append><el-button :aria-label="`选择${label}路径`" @click="emit('pick')"><CloudIcon name="folder" :size="15" />选择</el-button></template>
        </el-input>
      </el-form-item>
    </div>
  </section>
</template>

<style scoped>
.sync-endpoint { min-width: 0; border-radius: 13px; background: var(--surface-soft); padding: 14px; }
.sync-endpoint + .sync-endpoint { margin-top: 10px; }
.sync-endpoint header { display: flex; align-items: center; gap: 7px; font-size: 14px; color: var(--accent); font-weight: 650; margin-bottom: 9px; }
.endpoint-fields { display: grid; grid-template-columns: 145px minmax(0, 1fr); gap: 10px; }
.compact .endpoint-fields { grid-template-columns: 118px minmax(0, 1fr); }
.endpoint-fields .el-form-item { margin: 0; min-width: 0; }
.endpoint-fields :deep(.el-form-item__label) { font-size: 12px; margin-bottom: 4px; color: var(--text-secondary); }
.endpoint-fields :deep(.el-input-group__append) { padding-inline: 12px; }
.endpoint-fields :deep(.el-input-group__append .el-button) { margin-inline: -12px; padding-inline: 12px; }
@media (max-width: 560px) {
  .sync-endpoint { padding: 10px 12px; }
  .endpoint-fields, .compact .endpoint-fields { grid-template-columns: minmax(0, 1fr); gap: 8px; }
  .endpoint-fields .el-form-item { display: grid; grid-template-columns: 36px minmax(0, 1fr); align-items: center; }
  .endpoint-fields :deep(.el-form-item__label) { margin-bottom: 0; }
}
</style>
