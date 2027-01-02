<script setup lang="ts">
import type { SyncMode, SyncStrategy } from './types'

defineProps<{ mode: SyncMode; compact?: boolean }>()
const strategy = defineModel<SyncStrategy>({ required: true })
</script>

<template>
  <section class="sync-strategy" aria-label="同步策略">
    <h3>同步策略</h3>
    <el-form-item :label="compact ? '覆盖已存在文件' : '覆盖模式'">
      <el-switch v-model="strategy.overwrite" />
    </el-form-item>
    <el-form-item v-if="!compact || mode === 'one_way'" :label="compact ? '删除目标端多余文件' : '单向删除多余文件'">
      <el-switch
        v-model="strategy.one_way_delete_extras"
        :disabled="mode === 'one_way' && strategy.delete_source_after_success && (compact || !strategy.one_way_delete_extras)"
      />
    </el-form-item>
    <el-form-item v-if="mode === 'one_way'" label="传输成功后删除源文件">
      <el-switch
        v-model="strategy.delete_source_after_success"
        :disabled="strategy.one_way_delete_extras && (compact || !strategy.delete_source_after_success)"
      />
    </el-form-item>
    <p v-if="mode === 'one_way'" :class="{ warning: strategy.delete_source_after_success }">仅在复制成功且目标文件与源文件大小一致时删除源文件，不可撤销。不能与删除目标端多余文件同时启用。</p>
    <el-form-item :label="compact ? '强制刷新（不使用缓存）' : '强制刷新目录'">
      <el-switch v-model="strategy.force_refresh" />
    </el-form-item>
  </section>
</template>

<style scoped>
.sync-strategy { margin-block: 18px 12px; }
.sync-strategy h3 { margin: 0 0 5px; color: var(--ink); font-size: 15px; }
.sync-strategy .el-form-item { margin: 0; min-height: 43px; display: flex; align-items: center; flex-wrap: nowrap; justify-content: space-between; gap: 12px; border-bottom: 1px solid var(--panel-border); }
.sync-strategy .el-form-item :deep(.el-form-item__label) { margin: 0; line-height: 1.5; height: auto; }
.sync-strategy :deep(.el-form-item__content) { flex: none; }
.sync-strategy p { margin: 6px 0; font-size: 12px; line-height: 1.6; color: var(--text-secondary); }
.sync-strategy .warning { color: var(--el-color-danger); }
</style>
