<script setup lang="ts">
import type { InvalidShareLinkListItem, SharePreviewBatchCacheListItem } from './shareLinks'

defineProps<{
  rows: (SharePreviewBatchCacheListItem | InvalidShareLinkListItem)[]
  loading: boolean
  isMobile: boolean
  canWrite: boolean
  invalid?: boolean
}>()
const emit = defineEmits<{ remove: [url: string] }>()
</script>

<template>
  <div v-if="isMobile" v-loading="loading">
    <details v-for="row in rows" :key="row.shareurl" class="manage-row manage-disclosure">
      <summary>
        <div>
          <strong class="manage-name">{{ row.shareurl }}</strong>
          <div class="manage-subtitle">{{ row.drive_type || '-' }} · 命中 {{ row.hit_count }} 次</div>
        </div>
        <el-tag v-if="'ok' in row" size="small" :type="row.ok ? 'success' : 'danger'">{{ row.ok ? '成功' : '失败' }}</el-tag>
      </summary>
      <div class="manage-detail">
        <span v-if="row.message">{{ row.message }}</span>
        <template v-if="'checked_at' in row">
          <span>检查时间：{{ row.checked_at || '-' }}</span>
          <span>过期时间：{{ row.expires_at || '-' }}</span>
        </template>
        <span v-else>更新时间：{{ row.updated_at || '-' }}</span>
        <el-button link type="danger" :disabled="!canWrite" @click="emit('remove', row.shareurl)">删除</el-button>
      </div>
    </details>
    <el-empty v-if="!loading && !rows.length" :image-size="60" description="暂无记录" />
  </div>
  <el-table v-else :data="rows" v-loading="loading" empty-text="暂无记录">
    <el-table-column label="分享链接" min-width="200">
      <template #default="{ row }">
        <div class="link-address" :title="row.shareurl">{{ row.shareurl }}</div>
        <div class="manage-subtitle">{{ row.drive_type || '-' }} · 命中 {{ row.hit_count }} 次</div>
      </template>
    </el-table-column>
    <el-table-column v-if="!invalid" label="结果" width="84">
      <template #default="{ row }">
        <el-tag :type="row.ok ? 'success' : 'danger'">{{ row.ok ? '成功' : '失败' }}</el-tag>
      </template>
    </el-table-column>
    <el-table-column
      prop="message"
      label="说明"
      min-width="125"
      :show-overflow-tooltip="{ appendTo: 'body', popperOptions: { strategy: 'fixed' } }"
    />
    <el-table-column v-if="invalid" prop="updated_at" label="更新时间" min-width="160" />
    <el-table-column v-else label="检查 / 过期时间" min-width="164">
      <template #default="{ row }">
        <div>{{ row.checked_at || '-' }}</div>
        <div class="manage-subtitle">{{ row.expires_at || '-' }}</div>
      </template>
    </el-table-column>
    <el-table-column label="操作" width="80" align="right" fixed="right">
      <template #default="{ row }">
        <el-button link type="danger" :disabled="!canWrite" @click="emit('remove', row.shareurl)">删除</el-button>
      </template>
    </el-table-column>
  </el-table>
</template>

<style scoped>
.link-address {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
summary > div {
  flex: 1;
}
.manage-detail .el-button {
  justify-self: end;
}
</style>
