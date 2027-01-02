<script setup lang="ts">
defineProps<{ title: string; count?: number }>()
</script>

<template>
  <header class="page-heading">
    <div class="page-heading__title">
      <img src="/favicon.svg?v=2" alt="" width="27" height="28" />
      <h1>{{ title }}</h1>
      <span v-if="count != null" class="page-count">{{ count }}</span>
      <div v-if="$slots.meta" class="page-heading__meta"><slot name="meta" /></div>
    </div>
    <div v-if="$slots.actions" class="page-heading__actions"><slot name="actions" /></div>
  </header>
</template>

<style scoped>
.page-heading, .page-heading__title, .page-heading__actions, .page-heading__meta {
  display: flex; align-items: center; gap: 12px; min-width: 0; flex-wrap: wrap;
}
.page-heading { justify-content: space-between; min-height: 43px; }
.page-heading__title img { display: none; }
h1 { font-size: 30px; line-height: 1.35; font-weight: 720; letter-spacing: -.4px; margin: 0; }
.page-count { border: 1px solid var(--el-border-color); border-radius: 7px; padding: 1px 7px; line-height: 22px; background: var(--surface-soft); color: var(--regular); font-size: 14px; font-weight: 600; }
.page-heading__meta { margin-left: 10px; font-size: 13px; color: var(--text-secondary); }
.page-heading__actions { margin-left: auto; justify-content: flex-end; gap: 10px; }
.page-heading__actions :deep(.el-button + .el-button) { margin-left: 0; }
.page-heading__actions :deep(.el-button--default), .page-heading__actions :deep(.el-button:not(.el-button--small)) { min-height: 40px; }
@media (max-width: 767px) {
  .page-heading { min-height: 56px; gap: 6px; }
  .page-heading__title { gap: 7px; }
  .page-heading__title img { display: block; }
  .page-heading__meta { display: none; }
  .page-count { font-size: 11px; padding: 0 5px; line-height: 18px; border-radius: 5px; }
  h1 { font-size: 23px; }
  .page-heading__actions { gap: 6px; }
  .page-heading__actions :deep(.el-button:not(.el-button--small)) { min-height: 34px; padding-inline: 11px; }
  .page-heading__actions :deep(.el-button:has(.action-label)) { width: 35px; padding: 0; }
  .page-heading__actions :deep(.action-label) { display: none; }
}
@media (max-width: 374px) {
  .page-heading__title img { width: 25px; height: 25px; }
  .page-heading__title { gap: 5px; }
  h1 { font-size: 19px; }
}
</style>
