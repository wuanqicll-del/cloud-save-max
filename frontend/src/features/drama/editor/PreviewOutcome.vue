<script setup lang="ts">
import type { SharePreviewItem } from '@/features/search/shares'

defineProps<{
  row: SharePreviewItem & {
    filtered_by_file_filter?: boolean
    filtered_by_file_date?: boolean
    filtered_by_search?: boolean
    priority_match?: boolean
  }
}>()
</script>

<template>
  <span v-if="row.skip_reason || row.file_name_saved" style="color: var(--el-color-danger)">× {{ row.skip_reason || '目标目录已存在' }}{{ row.file_name_saved ? `：${row.file_name_saved}` : '' }}</span>
  <span v-else-if="row.file_name_re" style="color: var(--el-color-success)">
    {{ row.file_name_re }}
    <span v-if="row.rename_note" style="color: var(--el-color-warning)">（{{ row.rename_note }}）</span>
  </span>
  <span v-else-if="row.rename_note" style="color: var(--el-color-warning)">! {{ row.rename_note }}</span>
  <span v-else-if="row.filtered_by_size" style="color: var(--el-color-danger)">× 低于最低档</span>
  <span v-else-if="row.filtered_by_keyword" style="color: var(--el-color-danger)">× 匹配过滤词</span>
  <span v-else-if="row.filtered_by_file_filter" style="color: var(--el-color-danger)">× 不包含筛选词</span>
  <span v-else-if="row.filtered_by_file_date" style="color: var(--el-color-danger)">× 早于文件时间过滤</span>
  <span v-else-if="row.filtered_by_filename_date" style="color: var(--el-color-danger)">× 文件名日期早于设定日期</span>
  <span v-else-if="row.filtered_by_folder" style="color: var(--el-color-danger)">× {{ row.filtered_by_folder }}</span>
  <span v-else-if="row.filtered_by_search" style="color: var(--el-color-danger)">× 不匹配筛选规则</span>
  <span v-else-if="row.dir && row.priority_match" style="color: var(--el-color-warning)">已锁定优先目录</span>
  <span v-else-if="row.dir"></span>
  <span v-else style="color: var(--el-color-warning)">未生成重命名结果</span>
</template>
