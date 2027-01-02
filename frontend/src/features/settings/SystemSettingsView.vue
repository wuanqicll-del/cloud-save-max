<script setup lang="ts">
import PageHeading from '@/components/PageHeading.vue'
import '@/styles/management.css'
import { TASK_WRITE } from '@/constants/permissions'
import { useAuthStore } from '@/stores/auth'
import MagicRuleSettings from './MagicRuleSettings.vue'
import SearchSourceSettings from './SearchSourceSettings.vue'
import TMDBSettings from './TMDBSettings.vue'
import OpenListSettings from './OpenListSettings.vue'
import SharerFilterSettings from './SharerFilterSettings.vue'
import FilterRuleSettings from './FilterRuleSettings.vue'
import TaskTemplateSettings from './TaskTemplateSettings.vue'

const auth = useAuthStore()
const canWrite = computed(() => auth.permissions.includes(TASK_WRITE))
const activeTab = ref('magic_regex')

const magicRules = useTemplateRef<InstanceType<typeof MagicRuleSettings>>('magicRules')
const searchSources = useTemplateRef<InstanceType<typeof SearchSourceSettings>>('searchSources')
const tmdb = useTemplateRef<InstanceType<typeof TMDBSettings>>('tmdb')
const openList = useTemplateRef<InstanceType<typeof OpenListSettings>>('openList')
const sharerFilter = useTemplateRef<InstanceType<typeof SharerFilterSettings>>('sharerFilter')
const filterRules = useTemplateRef<InstanceType<typeof FilterRuleSettings>>('filterRules')
const taskTemplates = useTemplateRef<InstanceType<typeof TaskTemplateSettings>>('taskTemplates')

onMounted(() => {
  magicRules.value?.load()
  searchSources.value?.load()
  tmdb.value?.load()
  openList.value?.load()
  sharerFilter.value?.load()
  filterRules.value?.load()
  taskTemplates.value?.load()
})
</script>

<template>
  <div class="shell-page">
    <PageHeading title="系统设置" />
    <el-tabs v-model="activeTab" class="glass-panel manage-panel manage-tabs settings-tabs">
      <el-tab-pane label="保存规则" name="magic_regex">
        <TaskTemplateSettings ref="taskTemplates" :can-write="canWrite" />
        <MagicRuleSettings ref="magicRules" :can-write="canWrite" />
        <FilterRuleSettings ref="filterRules" :can-write="canWrite" />
      </el-tab-pane>

      <el-tab-pane label="资源搜索" name="resource_search">
        <SearchSourceSettings ref="searchSources" :can-write="canWrite" />
        <SharerFilterSettings ref="sharerFilter" :can-write="canWrite" />
      </el-tab-pane>

      <el-tab-pane label="TMDB" name="tmdb">
        <TMDBSettings ref="tmdb" :can-write="canWrite" />
      </el-tab-pane>

      <el-tab-pane label="OpenList" name="openlist">
        <OpenListSettings ref="openList" :can-write="canWrite" />
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<style scoped>
.settings-tabs :deep(.form-item-hint),
.settings-tabs :deep(.drawer-form__hint),
.settings-tabs :deep(.page__hint:not(.el-alert)) {
  width: 100%;
  margin-top: 5px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-secondary);
  overflow-wrap: anywhere;
}
.settings-tabs :deep(.el-table__empty-block) {
  min-height: 48px;
}
.settings-tabs :deep(.el-table__empty-text) {
  line-height: 1.5;
  color: var(--muted);
  font-size: 13px;
}
.settings-tabs :deep(.el-table__inner-wrapper::before) {
  display: none;
}
.settings-tabs :deep(.el-table .cell) {
  padding-inline: 8px;
}
.settings-tabs :deep(.el-divider__text) {
  padding-inline: 8px;
}
@media (max-width: 375px) {
  .settings-tabs :deep(.el-tabs__header .el-tabs__item) {
    padding-inline: 6px;
  }
}
</style>
